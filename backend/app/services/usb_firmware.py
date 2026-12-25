"""Compile approved Lily targets in an isolated directory using archived credentials."""

import base64
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

from fastapi import HTTPException

from app.core.config import settings
from app.services.provisioning_archive import cipher
from app.services.firmware_programs import PROFILES, apply_variables, write_source


@dataclass(frozen=True)
class UsbBoardTarget:
    chip: str
    chip_id: int
    flash_size: int
    xiao: bool = False


DEFAULT_BOARD = 'esp32_s3'
XIAO_BOARD = 'xiao_esp32_c3'
XIAO_C6_BOARD = 'xiao_esp32_c6'
USB_BOARDS = {
    DEFAULT_BOARD: UsbBoardTarget('ESP32-S3', 9, 16 * 1024 * 1024),
    XIAO_BOARD: UsbBoardTarget('ESP32-C3', 5, 4 * 1024 * 1024, xiao=True),
    XIAO_C6_BOARD: UsbBoardTarget('ESP32-C6', 13, 4 * 1024 * 1024, xiao=True),
}
XIAO_ENVIRONMENTS = {
    XIAO_BOARD: {
        'lily_v2': 'seeed_xiao_esp32c3',
        'lily_led_strip': 'xiao_led_strip',
        'lily_gpio_light': 'xiao_gpio_light',
    },
    XIAO_C6_BOARD: {
        'lily_v2': 'seeed_xiao_esp32c6',
        'lily_led_strip': 'xiao_c6_led_strip',
        'lily_gpio_light': 'xiao_c6_gpio_light',
    },
}


def build_variables(profile_key, variables, board_type):
    profile = PROFILES[profile_key]
    defines = {name: spec[1] for name, spec in profile.variables.items()}
    defines.update(variables)
    if profile_key == 'lily_gpio_light':
        defines['LILY_LED_STRIP'] = None
    if board_type in XIAO_ENVIRONMENTS:
        defines['LILY_V2_CONFIG'] = None
        if profile_key != 'lily_v2':
            pin_key = 'XIAO_C6_LED_PIN' if board_type == XIAO_C6_BOARD else 'XIAO_LED_PIN'
            defines['LED_PIN'] = defines[pin_key]
    elif profile.factory_filesystem:
        defines['LILY_V2_CONFIG'] = 1
    return defines


def matches_board(package, board_type):
    # Existing staged packages without board metadata are for the original S3.
    return package.get('board_type', DEFAULT_BOARD) == board_type


def has_chip_header(image, chip_id):
    return len(image) >= 24 and image[0] == 0xe9 and int.from_bytes(image[12:14], 'little') == chip_id


_build_lock = Lock()


def require_builder():
    root = Path(settings.firmware_source_dir or '')
    if not settings.firmware_source_dir or not (root / 'firmware_shared' / 'library.json').is_file():
        raise HTTPException(503, 'This server has no Lily firmware build environment configured.')
    return root


def encode_segment(address, data):
    return {'address': address, 'data_base64': base64.b64encode(data).decode('ascii'),
            'sha256': hashlib.sha256(data).hexdigest()}


def build_package(model_key, serial, header, *, factory, profile_key, variables,
                  source_archive=None, partition_sha256=None, board_type=DEFAULT_BOARD):
    source = require_builder()
    profile = PROFILES[profile_key]
    board = USB_BOARDS[board_type]
    project_name = profile.project
    environment = XIAO_ENVIRONMENTS[board_type][profile_key] if board.xiao else profile.environment
    app_size = 0x200000 if board.xiao else profile.app_size
    fs_address, fs_size = (0x210000, 0x1e0000) if board.xiao else (0x610000, 0x9e0000)
    if board_type == XIAO_C6_BOARD and profile.factory_filesystem:
        app_size = 0x280000
        fs_address, fs_size = 0x290000, 0x160000
    if not _build_lock.acquire(blocking=False):
        raise HTTPException(503, 'A Lily firmware build is running. Try again when it finishes.')
    try:
        with TemporaryDirectory(prefix='lily-firmware-') as temporary:
            root = Path(temporary)
            project = root / project_name
            shutil.copytree(source / 'firmware_shared', root / 'firmware_shared',
                            ignore=shutil.ignore_patterns('.pio', 'tests', '*.local.h'))
            shutil.copytree(source / project_name, project, ignore=shutil.ignore_patterns(
                '.pio', 'device_config*.h', '__pycache__', 'data'))
            if source_archive is not None:
                # The server owns PlatformIO configuration, dependencies and the partition table.
                for folder in ('src', 'include', 'lib'):
                    if (project / folder).exists():
                        shutil.rmtree(project / folder)
                write_source(source_archive, project)
            (project / 'include').mkdir(exist_ok=True)
            defines = build_variables(profile_key, variables, board_type)
            (project / 'include' / 'device_config.h').write_text(apply_variables(header, defines), encoding='utf-8')
            command = [settings.firmware_pio, 'run', '-d', str(project), '-e', environment]
            # Compiler diagnostics may contain lines from the secret header.
            subprocess.run(command, check=True, timeout=600, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            build = project / '.pio' / 'build' / environment
            partitions = (build / 'partitions.bin').read_bytes()
            if len(partitions) != 0xc00:
                raise ValueError('Unexpected partition image size')
            partition_digest = hashlib.sha256(partitions.ljust(0x1000, b'\xff')).hexdigest()
            if not factory and partition_sha256 != partition_digest:
                raise HTTPException(409, 'The board partition layout does not match this firmware. No firmware was written.')
            app = (build / 'firmware.bin').read_bytes()
            if len(app) > app_size or not has_chip_header(app, board.chip_id) or serial.encode('ascii') + b'\0' not in app:
                raise ValueError('Firmware identity or size failed validation')
            segments = [encode_segment(0x10000, app)]
            if factory:
                bootloader = (build / 'bootloader.bin').read_bytes()
                if not has_chip_header(bootloader, board.chip_id) or bootloader[2] != 2 or len(bootloader) > 0x8000:
                    raise ValueError('Expected a DIO bootloader for the selected board')
                # Erased OTA metadata selects app0. Keep NVS and other regions erased.
                segments = [encode_segment(0, bootloader), encode_segment(0x8000, partitions), *segments]
                if profile.factory_filesystem:
                    (project / 'data').mkdir()
                    (project / 'data' / '.keep').touch()
                    subprocess.run([*command, '-t', 'buildfs'], check=True, timeout=120,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    filesystem = (build / 'littlefs.bin').read_bytes()
                    if len(filesystem) != fs_size:
                        raise ValueError('Unexpected factory LittleFS size')
                    segments.append(encode_segment(fs_address, filesystem))
            return {'serial_number': serial, 'model_key': model_key, 'chip': board.chip, 'board_type': board_type,
                    'firmware_profile': profile_key, 'flash_size': board.flash_size, 'partition_sha256': partition_digest, 'segments': segments}
    except (OSError, ValueError, subprocess.SubprocessError):
        raise HTTPException(503, 'The server could not build the firmware package. Check the source bundle, the selected build profile and the PlatformIO installation.') from None
    finally:
        _build_lock.release()


def seal_package(mac, package):
    nonce = secrets.token_bytes(12)
    return nonce + cipher().encrypt(nonce, json.dumps(package).encode(), f'usb:{mac}'.encode())


def open_package(mac, encrypted):
    from cryptography.exceptions import InvalidTag

    try:
        return json.loads(cipher().decrypt(encrypted[:12], encrypted[12:], f'usb:{mac}'.encode()))
    except (ValueError, InvalidTag):
        raise HTTPException(503, 'The saved firmware package cannot be decrypted. Restore the device signing key.') from None
