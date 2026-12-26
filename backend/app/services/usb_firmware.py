"""Compile approved Lily targets in an isolated directory using archived credentials."""

import base64
from dataclasses import dataclass
from errno import EACCES, ENOSPC, EROFS
import hashlib
import json
import re
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Lock

from fastapi import HTTPException

from app.core.config import settings
from app.services.provisioning_archive import cipher
from app.services.firmware_programs import (
    PROFILES, REV_N, REV_N_PINS, XIAO_GPIO_PINS, XIAO_C6_GPIO_PINS, apply_variables, write_source,
)


@dataclass(frozen=True)
class UsbBoardTarget:
    chip: str
    chip_id: int
    flash_size: int
    xiao: bool = False


DEFAULT_BOARD = 'esp32_s3'
XIAO_BOARD = 'xiao_esp32_c3'
XIAO_C6_BOARD = 'xiao_esp32_c6'
SUPERMINI_BOARD = 'esp32_c3_supermini'
USB_BOARDS = {
    DEFAULT_BOARD: UsbBoardTarget('ESP32-S3', 9, 16 * 1024 * 1024),
    XIAO_BOARD: UsbBoardTarget('ESP32-C3', 5, 4 * 1024 * 1024, xiao=True),
    SUPERMINI_BOARD: UsbBoardTarget('ESP32-C3', 5, 4 * 1024 * 1024, xiao=True),
    XIAO_C6_BOARD: UsbBoardTarget('ESP32-C6', 13, 4 * 1024 * 1024, xiao=True),
}
XIAO_ENVIRONMENTS = {
    XIAO_BOARD: {
        **{key: key for key in REV_N},
        'lily_v2': 'seeed_xiao_esp32c3',
        'lily_led_strip': 'xiao_led_strip',
        'lily_gpio_light': 'xiao_gpio_light',
    },
    SUPERMINI_BOARD: {
        'lily_v2': 'esp32_c3_supermini',
        'lily_led_strip': 'supermini_led_strip',
        'lily_gpio_light': 'supermini_gpio_light',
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
    if profile_key in REV_N:
        if board_type != XIAO_BOARD:
            raise HTTPException(422, 'Rev N requires the XIAO ESP32-C3.')
        defines.update(REV_N_PINS, LILY_V2_CONFIG=None, LILY_EXPECTED_PROFILE=REV_N[profile_key])
        return defines
    defines['LILY_EXPECTED_PROFILE'] = None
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


def program_compatibility(program, board_type):
    """Check that the program's outputs and inputs fit distinct exposed pins."""
    if program.profile in REV_N:
        return board_type == XIAO_BOARD
    values = build_variables(program.profile, program.variables, board_type)
    audio_pins = ('RGB_PIN', 'I2S_BCLK_PIN', 'I2S_LRC_PIN', 'I2S_DOUT_PIN', 'LIGHT_TOUCH_PIN', 'MUSIC_TOUCH_PIN')
    if board_type == DEFAULT_BOARD:
        exposed = {*range(0, 22), *range(38, 46), 47, 48}
        prefix = ''
    elif board_type == XIAO_C6_BOARD:
        exposed, prefix = XIAO_C6_GPIO_PINS, 'XIAO_C6_'
    else:
        exposed = XIAO_GPIO_PINS if board_type == XIAO_BOARD else {*range(0, 11), 20, 21}
        prefix = 'XIAO_'
    pins = [values[prefix + key] for key in audio_pins] if program.profile == 'lily_v2' else [values['LED_PIN']]
    return len(pins) == len(set(pins)) and exposed.issuperset(pins)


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


def report_platformio_diagnostics(output, source_paths, report):
    # Compiler output can include expanded macros or excerpts of device_config.h.
    # Emit only fixed diagnostic categories and recognized source locations.
    text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', output.decode('utf-8', errors='replace'))
    checks = (
        (r'no space left on device|errno 28|disk quota exceeded', 'Server storage is full or over quota.'),
        (r'permission denied|read-only file system|access is denied', 'PlatformIO encountered a filesystem permission error.'),
        (r'certificate verify failed|sslerror|tls handshake', 'A TLS check failed while fetching a build dependency.'),
        (r'connection (?:refused|reset|timed out)|could not resolve|temporary failure in name resolution|network is unreachable|failed to establish a new connection|readtimeout', 'A network error interrupted a build dependency download.'),
        (r'could not install|failed to download|unknownpackageerror|packageexception|httpclienterror|platformio downloader', 'PlatformIO could not download or install a build dependency.'),
        (r'no such file or directory|command not found|: not found\b|modulenotfounderror|is not recognized as', 'A required build tool, module, or source file is missing.'),
        (r'undefined reference|multiple definition|ld returned|linker script', 'The linker could not create the firmware image.'),
        (r'overflowed by|program size.*greater|region .* does not fit|partition.*overlap', 'The image exceeds its allocated space or the partition table overlaps.'),
        (r'\b(?:fatal )?error:', 'The compiler reported an error.'),
    )
    for pattern, message in checks:
        if re.search(pattern, text, flags=re.IGNORECASE):
            report(message)

    known_modules = {
        'bitstring', 'cryptography', 'elftools', 'esp_idf_size', 'intelhex', 'reedsolo',
        'rich', 'rich_click', 'serial', 'wheel', 'yaml',
    }
    known_tools = {
        'cc1plus', 'git', 'mklittlefs', 'package-postinstall.py',
        'riscv32-esp-elf-g++', 'riscv32-esp-elf-gcc',
        'xtensa-esp32s3-elf-g++', 'xtensa-esp32s3-elf-gcc',
    }
    for pattern, known, description in (
        (r"ModuleNotFoundError: No module named '([\w.]+)'", known_modules, 'Missing Python module'),
        (r"No such file or directory: '([^'\r\n]+)'", known_tools, 'Missing build tool or script'),
        (r'^.*?: ([\w.+-]+): not found$', known_tools, 'Missing build tool or script'),
    ):
        for name in sorted({Path(match).name for match in re.findall(pattern, text, re.MULTILINE)} & known):
            report(f'{description} {name}.')

    seen = set()
    for match in re.finditer(r'^([^:\r\n]+):(\d{1,7})(?::\d{1,7})?: (?:fatal )?error:', text, re.MULTILINE):
        path, line = match.groups()
        location = source_paths.get(path)
        if location and (location, line) not in seen:
            report(f'Compiler error at {location}:{line}.')
            seen.add((location, line))
            if len(seen) == 8:
                break


def run_platformio(command, *, timeout, report, project):
    with TemporaryFile() as output:
        try:
            subprocess.run(command, check=True, timeout=timeout, stdout=output, stderr=subprocess.STDOUT)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            if isinstance(exc, subprocess.TimeoutExpired):
                report(f'PlatformIO timed out after {timeout} seconds.')
            else:
                report(f'PlatformIO exited with code {exc.returncode}.')
            # Keep diagnostics bounded and do not forward raw compiler output.
            output.seek(max(0, output.tell() - 128 * 1024))
            paths = {}
            for root in (project, project.parent / 'firmware_shared'):
                for folder in ('src', 'include', 'lib'):
                    for path in (root / folder).rglob('*'):
                        if path.is_file() and not path.name.startswith('device_config'):
                            relative = path.relative_to(project.parent).as_posix()
                            paths[str(path)] = relative
                            paths[relative if root != project else path.relative_to(project).as_posix()] = relative
                            if root != project:
                                paths[f'../{relative}'] = relative
            report_platformio_diagnostics(output.read(128 * 1024), paths, report)
            raise
        except FileNotFoundError:
            report('The server could not start the configured PlatformIO executable.')
            raise


def build_package(model_key, serial, header, *, factory, profile_key, variables,
                  source_archive=None, partition_sha256=None, board_type=DEFAULT_BOARD, report=None):
    if report is None:
        report = lambda message: None
    report('Checking the server firmware build environment.')
    source = require_builder()
    profile = PROFILES[profile_key]
    board = USB_BOARDS[board_type]
    project_name = profile.project
    if profile_key in REV_N and board_type != XIAO_BOARD:
        raise HTTPException(422, 'Rev N requires the XIAO ESP32-C3.')
    environment = XIAO_ENVIRONMENTS[board_type][profile_key] if board.xiao else profile.environment
    app_size = 0x200000 if board.xiao else profile.app_size
    fs_address, fs_size = (0x210000, 0x1e0000) if board.xiao else (0x610000, 0x9e0000)
    if profile_key in REV_N:
        app_size = profile.app_size
        fs_address, fs_size = 0x310000, 0xe0000
    if board_type == XIAO_C6_BOARD and profile.factory_filesystem:
        app_size = 0x280000
        fs_address, fs_size = 0x290000, 0x160000
    if not _build_lock.acquire(blocking=False):
        raise HTTPException(503, 'A Lily firmware build is running. Try again when it finishes.')
    try:
        report(f'Preparing {project_name} with PlatformIO environment {environment}.')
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
                report("Staging the uploaded firmware source bundle.")
                write_source(source_archive, project)
            (project / 'include').mkdir(exist_ok=True)
            defines = build_variables(profile_key, variables, board_type)
            (project / 'include' / 'device_config.h').write_text(apply_variables(header, defines), encoding='utf-8')
            command = [settings.firmware_pio, 'run', '-d', str(project), '-e', environment]
            report('PlatformIO is resolving dependencies and compiling firmware.')
            run_platformio(command, timeout=600, report=report, project=project)
            report('Compilation finished. Checking the partition table and application image.')
            build = project / '.pio' / 'build' / environment
            partitions = (build / 'partitions.bin').read_bytes()
            if len(partitions) != 0xc00:
                report('The compiler produced a partition table of an unexpected size.')
                raise ValueError('Unexpected partition image size')
            partition_digest = hashlib.sha256(partitions.ljust(0x1000, b'\xff')).hexdigest()
            if not factory and partition_sha256 != partition_digest:
                raise HTTPException(409, 'The board partition layout does not match this firmware. No firmware was written.')
            app = (build / 'firmware.bin').read_bytes()
            if len(app) > app_size:
                report(f'The application image is {len(app)} bytes. Its partition holds {app_size} bytes.')
                raise ValueError('Firmware image exceeds its partition')
            if not has_chip_header(app, board.chip_id) or serial.encode('ascii') + b'\0' not in app:
                report('The application image is missing the expected chip header or factory identity.')
                raise ValueError('Firmware identity validation failed')
            segments = [encode_segment(0x10000, app)]
            if factory:
                bootloader = (build / 'bootloader.bin').read_bytes()
                if not has_chip_header(bootloader, board.chip_id) or bootloader[2] != 2 or len(bootloader) > 0x8000:
                    report('The bootloader image failed the chip, flash mode, or size check.')
                    raise ValueError('Expected a DIO bootloader for the selected board')
                # Erased OTA metadata selects app0. Keep NVS and other regions erased.
                segments = [encode_segment(0, bootloader), encode_segment(0x8000, partitions), *segments]
                if profile.factory_filesystem:
                    (project / 'data').mkdir()
                    (project / 'data' / '.keep').touch()
                    report('PlatformIO is building the factory LittleFS image.')
                    run_platformio([*command, '-t', 'buildfs'], timeout=120, report=report, project=project)
                    filesystem = (build / 'littlefs.bin').read_bytes()
                    if len(filesystem) != fs_size:
                        report(f'The LittleFS image is {len(filesystem)} bytes. Expected {fs_size} bytes.')
                        raise ValueError('Unexpected factory LittleFS size')
                    segments.append(encode_segment(fs_address, filesystem))
            report(f'Build verified with {len(segments)} flash regions.')
            return {'serial_number': serial, 'model_key': model_key, 'chip': board.chip, 'board_type': board_type,
                    'firmware_profile': profile_key, 'flash_size': board.flash_size, 'partition_sha256': partition_digest, 'segments': segments}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, OSError) and exc.errno in {EACCES, ENOSPC, EROFS}:
            report('Server storage is full or the build directory is not writable.')
        report('Firmware package preparation stopped before any USB writes.')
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
