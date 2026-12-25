"""Build profiles and validated source bundles for the firmware library."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import BadZipFile, ZipFile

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


PROFILES = {
    'lily_led_strip': BuildProfile(
        'RGB Light', 'RGB lighting and schedules', 'esp32_test_light', 'led_strip', 0x330000,
        {'LED_PIN': gpio('LED GPIO', 18), 'LED_COUNT': LED_COUNT, 'LILY_HEARTBEAT_MS': HEARTBEAT},
    ),
    'lily_v2': BuildProfile(
        'Light + Music', 'RGB lighting, music, schedules and touch buttons', 'esp32_device', 'lily_v2', 0x300000,
        {'RGB_PIN': gpio('RGB GPIO', 18), 'LED_COUNT': LED_COUNT, 'LILY_HEARTBEAT_MS': HEARTBEAT,
         'LIGHT_TOUCH_PIN': gpio('Light button GPIO', 5), 'MUSIC_TOUCH_PIN': gpio('Music button GPIO', 6),
         'I2S_BCLK_PIN': gpio('I²S clock GPIO', 10), 'I2S_LRC_PIN': gpio('I²S word select GPIO', 40),
         'I2S_DOUT_PIN': gpio('I²S data GPIO', 15)},
        factory_filesystem=True,
    ),
}


def seed_programs(db):
    for key, profile in PROFILES.items():
        if db.get(FirmwareProgram, key) is None:
            db.add(FirmwareProgram(key=key, name=profile.name, description=profile.description, profile=key))
            db.flush()
            # Preserve the USB firmware of existing factory products on upgrade.
            model = db.get(DeviceModel, key)
            if model and model.firmware_program_key is None:
                model.firmware_program_key = key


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
        header += f'\n#define {name} {value}'
    return header + '\n'
