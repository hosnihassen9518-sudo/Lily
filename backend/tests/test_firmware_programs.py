from io import BytesIO
import json
from zipfile import ZipFile

from app.models.device_lifecycle import DeviceModel, FirmwareProgram
from app.services.device_inventory import seed_models


PROGRAMS = '/api/v1/admin/firmware-programs'
MODELS = '/api/v1/admin/device-models'
USB = '/api/v1/admin/usb-flash'


def zip_bytes(files):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        for path, contents in files.items():
            archive.writestr(path, contents)
    return stream.getvalue()


def publish(client, admin, details, archive=None):
    files = {'archive': ('firmware.zip', archive, 'application/zip')} if archive is not None else None
    return client.put(f"{PROGRAMS}/{details['key']}", headers=admin, data={'details': json.dumps(details)}, files=files)


def test_uploaded_program_is_shared_by_products_and_flashes_with_product_identity(client, db, admin, monkeypatch):
    from app.services import usb_firmware

    seed_models(db)
    program = {'key': 'kids_music', 'name': 'Kids music', 'profile': 'lily_v2',
               'variables': {'LILY_HEARTBEAT_MS': 15000, 'RGB_PIN': 20, 'LILY_USER_GAIN': 4}}
    source = {'src/main.cpp': '#include "device_config.h"', 'lib/Gain/src/Gain.h': '#pragma once',
              'platformio.ini': '[env:my_local_env]'}
    bundle = zip_bytes(source)
    result = publish(client, admin, program, bundle)
    assert result.status_code == 200, result.text
    assert result.json()['source_files'] == sorted(source)
    assert client.get(f'{PROGRAMS}/kids_music/source', headers=admin).content == bundle

    for key in ('bear', 'rabbit'):
        response = client.post(MODELS, headers=admin, json={
            'key': key, 'name': key.title(), 'firmware_program_key': 'kids_music',
            'device_type_id': db.get(DeviceModel, 'lily_v2').device_type_id,
        })
        assert response.status_code == 200, response.text
        assert response.json()['firmware_target'] == 'esp32_device'
        assert response.json()['firmware_program_key'] == 'kids_music'
    mismatch = client.patch(f'{MODELS}/bear', headers=admin, json={'firmware_program_key': 'lily_led_strip'})
    assert mismatch.status_code == 422
    catalog = client.get(f'{USB}/models', headers=admin).json()
    assert {row['key'] for row in catalog if row['firmware_profile'] == 'lily_v2'} == {'bear', 'rabbit', 'lily_v2'}

    edit = {**program, 'revision': 1, 'variables': {**program['variables'], 'LILY_HEARTBEAT_MS': 20000}}
    assert publish(client, admin, edit).json()['revision'] == 2
    assert publish(client, admin, edit).status_code == 409

    def build(model_key, serial, header, *, factory, partition_sha256, profile_key, variables, source_archive, board_type, report):
        assert factory and model_key == 'bear' and profile_key == 'lily_v2'
        assert f'#define DEVICE_SERIAL "{serial}"' in header
        assert '#define DEVICE_MODEL "Bear"' in header
        assert variables == edit['variables'] and source_archive == bundle
        return {'model_key': model_key, 'serial_number': serial, 'firmware_profile': profile_key, 'segments': []}

    monkeypatch.setattr(usb_firmware, 'require_builder', lambda: None)
    monkeypatch.setattr(usb_firmware, 'build_package', build)
    response = client.post(f'{USB}/package', headers=admin, json={
        'chip': 'ESP32-S3', 'flash_size': 16 * 1024 * 1024, 'mac': '1234567890ab',
        'mode': 'blank', 'model_key': 'bear',
    })
    assert response.status_code == 200, response.text
    assert response.json()['firmware_profile'] == 'lily_v2'


def test_upload_requires_publisher_and_valid_source(client, db, admin, owner, tmp_path):
    from app.services.firmware_programs import apply_variables, write_source

    seed_models(db)
    details = {'key': 'custom_rgb', 'name': 'Custom RGB', 'profile': 'lily_led_strip'}
    bundle = zip_bytes({'src/main.cpp': '// source', 'platformio.ini': '// local config',
                        'lib/MyLib/src/library.cpp': '// library', 'extra_script.py': '# local script'})
    assert publish(client, owner[1], details, bundle).status_code == 403
    assert publish(client, admin, details, zip_bytes({'../src/main.cpp': '// bad'})).status_code == 422
    assert publish(client, admin, details, zip_bytes({'src/main.cpp': '', 'include/device_config.h': ''})).status_code == 422
    assert publish(client, admin, {**details, 'variables': {'DEVICE_SECRET': 1}}, bundle).status_code == 422
    assert publish(client, admin, {**details, 'variables': {'LED_PIN': 99}}, bundle).status_code == 422
    assert db.get(FirmwareProgram, 'custom_rgb') is None

    write_source(bundle, tmp_path)
    assert (tmp_path / 'src/main.cpp').is_file()
    assert (tmp_path / 'lib/MyLib/src/library.cpp').is_file()
    assert not (tmp_path / 'extra_script.py').exists()
    assert not (tmp_path / 'platformio.ini').exists()
    header = apply_variables('#define LED_PIN 18\n#define DEVICE_SERIAL "LILY-EXAMPLE"\n', {'LED_PIN': 24})
    assert header.count('#define LED_PIN') == 1
    assert '#define LED_PIN 24' in header
    assert '#define DEVICE_SERIAL "LILY-EXAMPLE"' in header


def test_bundled_gpio_variants_are_seeded_and_downloadable(client, db, admin, monkeypatch):
    from pathlib import Path

    from app.services.usb_firmware import settings

    monkeypatch.setattr(settings, 'firmware_source_dir', str(Path(__file__).resolve().parents[2]))
    seed_models(db)
    seed_models(db)
    programs = {program['key']: program for program in client.get(PROGRAMS, headers=admin).json()['programs']}
    for key, schedules in (('lily_normal_light', 0), ('lily_scheduled_light', 1)):
        assert programs[key]['profile'] == 'lily_gpio_light'
        assert programs[key]['variables'] == {'LILY_ENABLE_SCHEDULES': schedules}
        response = client.get(f'{PROGRAMS}/{key}/source', headers=admin)
        assert response.status_code == 200, response.text
        with ZipFile(BytesIO(response.content)) as bundle:
            assert 'src/main.cpp' in bundle.namelist()
            assert 'firmware_shared/library.json' in bundle.namelist()
            assert 'include/device_config_old.h' not in bundle.namelist()
            assert f'#define LILY_ENABLE_SCHEDULES {schedules}' in bundle.read('include/device_config.example.h').decode()
            assert json.loads(bundle.read('lily-program.json'))['environment'] == 'gpio_light'

    product = db.get(DeviceModel, 'lily_led_strip')
    response = client.patch(f'{MODELS}/{product.key}', headers=admin, json={'firmware_program_key': 'lily_normal_light'})
    assert response.status_code == 200, response.text
    models = client.get(f'{USB}/models', headers=admin).json()
    assert any(model['key'] == product.key and model['firmware_profile'] == 'lily_gpio_light' for model in models)


def test_rev_n_library_and_source_downloads(client, db, admin, monkeypatch):
    from pathlib import Path
    from app.services.usb_firmware import settings, USB_BOARDS, program_compatibility, XIAO_BOARD

    monkeypatch.setattr(settings, 'firmware_source_dir', str(Path(__file__).resolve().parents[2]))
    seed_models(db)
    seed_models(db)
    catalog = client.get(PROGRAMS, headers=admin).json()['programs']
    for key in ('lily_light', 'lily_rgb_light', 'lily_sound_light'):
        entries = [item for item in catalog if item['key'] == key]
        assert len(entries) == 1
        assert entries[0]['description'] and entries[0]['profile'] == key
        assert db.get(DeviceModel, key).firmware_program_key == key
        program = db.get(FirmwareProgram, key)
        assert [b for b in USB_BOARDS if program_compatibility(program, b)] == [XIAO_BOARD]
        response = client.get(f'{PROGRAMS}/{key}/source', headers=admin)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as bundle:
            assert f'default_envs = {key}' in bundle.read('platformio.ini').decode()
            assert 'partitions_rev_n.csv' in bundle.namelist()
            assert 'include/light_control.h' in bundle.namelist()
