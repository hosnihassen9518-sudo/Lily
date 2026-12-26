"""Build profiles and validated source bundles for the firmware library."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
import json
import re
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from fastapi import HTTPException

from app.models.device_lifecycle import DeviceModel, FirmwareProgram


MAX_ARCHIVE_BYTES = 16 * 1024 * 1024
MAX_EXPANDED_BYTES = 48 * 1024 * 1024
HEARTBEAT = ('Heartbeat interval (ms)', 30000, 1000, 60000)
LED_COUNT = ('LED count', 5, 1, 1024)


@dataclass(frozen=True)
class BuildProfile:
    name: str
    description: str
    project: str
    environment: str
    app_size: int
    variables: dict[str, tuple[str, int, int, int]]
    factory_filesystem: bool = False


def gpio(label, default):
    return label, default, 0, 48


def xiao_gpio(label, default):
    return f'XIAO {label}', default, 0, 21


XIAO_LED = {'XIAO_LED_PIN': xiao_gpio('LED GPIO', 4)}
XIAO_AUDIO = {
    'XIAO_RGB_PIN': xiao_gpio('RGB GPIO', 4),
    'XIAO_I2S_BCLK_PIN': xiao_gpio('I²S clock GPIO', 6),
    'XIAO_I2S_LRC_PIN': xiao_gpio('I²S word select GPIO', 7),
    'XIAO_I2S_DOUT_PIN': xiao_gpio('I²S data GPIO', 10),
    'XIAO_LIGHT_TOUCH_PIN': xiao_gpio('Light button GPIO', 3),
    'XIAO_MUSIC_TOUCH_PIN': xiao_gpio('Music button GPIO', 5),
}
XIAO_GPIO_PINS = {2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 21}


def xiao_c6_gpio(label, default):
    return f'XIAO C6 {label}', default, 0, 23


XIAO_C6_LED = {'XIAO_C6_LED_PIN': xiao_c6_gpio('LED GPIO', 2)}
XIAO_C6_AUDIO = {
    'XIAO_C6_RGB_PIN': xiao_c6_gpio('RGB GPIO', 2),
    'XIAO_C6_I2S_BCLK_PIN': xiao_c6_gpio('I²S clock GPIO', 22),
    'XIAO_C6_I2S_LRC_PIN': xiao_c6_gpio('I²S word select GPIO', 23),
    'XIAO_C6_I2S_DOUT_PIN': xiao_c6_gpio('I²S data GPIO', 18),
    'XIAO_C6_LIGHT_TOUCH_PIN': xiao_c6_gpio('Light button GPIO', 21),
    'XIAO_C6_MUSIC_TOUCH_PIN': xiao_c6_gpio('Music button GPIO', 0),
}
XIAO_C6_GPIO_PINS = {0, 1, 2, 16, 17, 18, 19, 20, 21, 22, 23}


REV_N = {'lily_light': 1, 'lily_rgb_light': 2, 'lily_sound_light': 3}
REV_N_PINS = {
    'XIAO_RGB_PIN': 10, 'XIAO_LIGHT_TOUCH_PIN': 3, 'XIAO_MUSIC_TOUCH_PIN': 4,
    'XIAO_I2S_BCLK_PIN': 6, 'XIAO_I2S_LRC_PIN': 7, 'XIAO_I2S_DOUT_PIN': 21,
}


def rev_n_profile(key, name, description):
    return BuildProfile(name, description, 'esp32_device', key, 0x300000,
                        {'LED_COUNT': LED_COUNT, 'LILY_HEARTBEAT_MS': HEARTBEAT},
                        factory_filesystem=True)


PROFILES = {
    'lily_light': rev_n_profile('lily_light', 'Lily Light',
        'White light from addressable LEDs. Tap to switch on or off and hold to dim.'),
    'lily_rgb_light': rev_n_profile('lily_rgb_light', 'Lily RGB Light',
        'Adjust brightness, choose a color and schedule solid, breathing or rainbow lighting.'),
    'lily_sound_light': rev_n_profile('lily_sound_light', 'Lily Sound and Light',
        'RGB lighting with local MP3 playback and a separate music touch button.'),

    'lily_led_strip': BuildProfile(
        'RGB Light', 'RGB lighting and schedules', 'esp32_test_light', 'led_strip', 0x330000,
        {'LED_PIN': gpio('LED GPIO', 18), 'LED_COUNT': LED_COUNT, 'LILY_HEARTBEAT_MS': HEARTBEAT, **XIAO_LED, **XIAO_C6_LED},
    ),
    'lily_gpio_light': BuildProfile(
        'GPIO Light', 'On/off control for a regular LED', 'esp32_test_light', 'gpio_light', 0x330000,
        {'LED_PIN': gpio('LED GPIO', 18), 'LILY_HEARTBEAT_MS': HEARTBEAT,
         'LILY_ENABLE_SCHEDULES': ('Scheduling (0 = off, 1 = on)', 0, 0, 1), **XIAO_LED, **XIAO_C6_LED},
    ),
    'lily_v2': BuildProfile(
        'Light + Music', 'RGB lighting, music, schedules and touch buttons', 'esp32_device', 'lily_v2', 0x300000,
        {'RGB_PIN': gpio('RGB GPIO', 18), 'LED_COUNT': LED_COUNT, 'LILY_HEARTBEAT_MS': HEARTBEAT,
         'LIGHT_TOUCH_PIN': gpio('Light button GPIO', 5), 'MUSIC_TOUCH_PIN': gpio('Music button GPIO', 6),
         'I2S_BCLK_PIN': gpio('I²S clock GPIO', 10), 'I2S_LRC_PIN': gpio('I²S word select GPIO', 40),
         'I2S_DOUT_PIN': gpio('I²S data GPIO', 15), **XIAO_AUDIO, **XIAO_C6_AUDIO},
        factory_filesystem=True,
    ),
}


def seed_programs(db):
    for key in ('lily_led_strip', 'lily_v2', *REV_N):
        profile = PROFILES[key]
        if db.get(FirmwareProgram, key) is None:
            db.add(FirmwareProgram(key=key, name=profile.name, description=profile.description, profile=key))
            db.flush()
            # Preserve the USB firmware of existing factory products on upgrade.
            model = db.get(DeviceModel, key)
            if model and model.firmware_program_key is None:
                model.firmware_program_key = key
    for key, name, description, schedules in (
        ('lily_normal_light', 'Normal Light', 'On/off control for a regular LED', 0),
        ('lily_scheduled_light', 'Light + Schedule', 'On/off control with scheduled actions', 1),
    ):
        if db.get(FirmwareProgram, key) is None:
            db.add(FirmwareProgram(key=key, name=name, description=description, profile='lily_gpio_light',
                                   variables={'LILY_ENABLE_SCHEDULES': schedules}))


def program_for(db, model):
    return db.get(FirmwareProgram, model.firmware_program_key) if model and model.firmware_program_key else None


def serialize_profile(key, profile):
    return {
        'key': key, 'name': profile.name, 'project': profile.project,
        'variables': [
            {'key': name, 'label': label, 'default': default, 'min': minimum, 'max': maximum}
            for name, (label, default, minimum, maximum) in profile.variables.items()
        ],
    }


def serialize_program(program):
    profile = PROFILES[program.profile]
    return {
        'key': program.key, 'name': program.name, 'description': program.description,
        'profile': program.profile, 'firmware_target': profile.project,
        'revision': program.revision, 'source_files': program.source_files,
        'variables': program.variables,
    }


def validate_variables(profile, variables):
    if len(variables) > 40:
        raise HTTPException(422, 'Use at most 40 firmware variables.')
    for name, value in variables.items():
        bounds = profile.variables.get(name)
        if bounds is None:
            if not re.fullmatch(r'LILY_USER_[A-Z][A-Z0-9_]{0,47}', name):
                raise HTTPException(422, 'Custom variables must use the LILY_USER_ prefix and uppercase names.')
            minimum, maximum = -(2 ** 31), 2 ** 31 - 1
        else:
            _, _, minimum, maximum = bounds
        if name.startswith('XIAO_') and name in profile.variables:
            exposed = XIAO_C6_GPIO_PINS if name.startswith('XIAO_C6_') else XIAO_GPIO_PINS
            if value not in exposed:
                raise HTTPException(422, f'{name} must be a GPIO exposed on the selected XIAO model.')
        if not minimum <= value <= maximum:
            raise HTTPException(422, f'{name} must be between {minimum} and {maximum}.')
    return variables


def source_members(archive):
    """Check all paths and expansion limits before reading source from a ZIP."""
    entries = archive.infolist()
    if len(entries) > 1024 or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
        raise HTTPException(422, 'The ZIP exceeds 1,024 entries or 48 MiB expanded.')
    names = set()
    for entry in entries:
        name = entry.filename.rstrip('/')
        parts = name.split('/')
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if (len(name) > 240 or any(not re.fullmatch(r'[A-Za-z0-9_. +@-]+', part) or part in {'.', '..'}
                                   for part in parts)
                or mode not in {0, stat.S_IFREG, stat.S_IFDIR}
                or entry.flag_bits & 1 or name.casefold() in names
                or any(part.casefold() in {'.git', '.pio', '.env'} for part in parts)
                or any(part.lower().startswith('device_config') and not part.lower().endswith('.example.h')
                       for part in parts)):
            raise HTTPException(422, 'The ZIP contains an unsafe path, duplicate, or generated factory config.')
        names.add(name.casefold())
    return [entry for entry in entries if not entry.is_dir()]


SOURCE_SUFFIXES = {'.c', '.cpp', '.cc', '.cxx', '.h', '.hpp', '.hh', '.hxx', '.inc', '.ipp', '.tpp', '.s', '.inl'}


def compiled_source(name):
    path = PurePosixPath(name)
    return path.suffix.lower() in SOURCE_SUFFIXES and (
        (len(path.parts) >= 2 and path.parts[0] in {'src', 'include'})
        or (len(path.parts) >= 4 and path.parts[0] == 'lib' and path.parts[2] == 'src')
    )


def validate_archive(data):
    if len(data) > MAX_ARCHIVE_BYTES:
        raise HTTPException(413, 'The firmware ZIP must be 16 MiB or smaller.')
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = source_members(archive)
            if not any(item.filename.startswith('src/') and compiled_source(item.filename)
                       and PurePosixPath(item.filename).suffix in {'.c', '.cc', '.cpp', '.cxx'}
                       for item in members):
                raise HTTPException(422, 'Put the PlatformIO project src/ folder at the root of the ZIP.')
            if archive.testzip() is not None:
                raise HTTPException(422, 'The firmware ZIP is corrupt.')
            return sorted(item.filename for item in members)
    except (BadZipFile, NotImplementedError, OSError, RuntimeError, EOFError, ValueError):
        raise HTTPException(422, 'Upload a readable firmware ZIP archive.') from None


def bundled_source(program, root):
    """Export the bundled project and shared library without local build files or device secrets."""
    profile = PROFILES[program.profile]
    project = root / profile.project
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        ini = (project / 'platformio.ini').read_text(encoding='utf-8')
        ini = ini.replace('symlink://../firmware_shared', 'symlink://firmware_shared')
        default_env = f'default_envs = {profile.environment}'
        ini, matches = re.subn(r'^default_envs[ \t]*=.*$', default_env, ini, flags=re.MULTILINE)
        if not matches:
            ini = f'[platformio]\n{default_env}\n\n' + ini
        archive.writestr('platformio.ini', ini)
        for folder in ('src', 'include'):
            for path in sorted((project / folder).rglob('*')):
                if not path.is_file() or not compiled_source(path.relative_to(project).as_posix()):
                    continue
                name = path.relative_to(project).as_posix()
                if path.name.startswith('device_config'):
                    if path.name != 'device_config.example.h':
                        continue
                    defaults = {key: spec[1] for key, spec in profile.variables.items()}
                    defaults.update(program.variables)
                    archive.writestr(name, apply_variables(path.read_text(encoding='utf-8'), defaults))
                elif not path.name.endswith('.local.h'):
                    archive.write(path, name)
        for file in sorted(project.glob('*.csv')):
            archive.write(file, file.name)
        shared = root / 'firmware_shared'
        for folder in ('src', 'include'):
            for path in sorted((shared / folder).rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(root).as_posix())
        archive.write(shared / 'library.json', 'firmware_shared/library.json')
        archive.writestr('lily-program.json', json.dumps({
            'program': program.key, 'profile': program.profile, 'environment': profile.environment,
            'variables': program.variables,
        }, indent=2))
    return buffer.getvalue()


def write_source(data, project: Path):
    with ZipFile(BytesIO(data)) as archive:
        for entry in source_members(archive):
            if compiled_source(entry.filename):
                destination = project / entry.filename
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.read(entry))


def apply_variables(header, variables):
    for name, value in variables.items():
        header = re.sub(rf'^#define {name}(?:[ \t].*)?$', '', header, flags=re.MULTILINE)
        if value is not None:
            header += f'\n#define {name} {value}'
    return header + '\n'
