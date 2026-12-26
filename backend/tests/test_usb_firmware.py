import pytest

from app.models.device_lifecycle import DeviceModel
from app.models.device_provisioning import UsbProvisioning
from app.services.device_inventory import seed_models


USB = '/api/v1/admin/usb-flash'
BOARD = {'chip': 'ESP32-S3', 'flash_size': 16 * 1024 * 1024, 'mac': '12:34:56:78:90:AB'}


def test_factory_package_retries_keep_one_identity(client, db, admin, owner, monkeypatch):
    from app.services import usb_firmware

    seed_models(db)
    builds = []

    def build(model_key, serial, header, *, factory, partition_sha256, profile_key, variables, source_archive, board_type, report):
        assert f'#define DEVICE_SERIAL "{serial}"' in header
        builds.append(serial)
        return {'serial_number': serial, 'model_key': model_key, 'segments': []}

    monkeypatch.setattr(usb_firmware, 'require_builder', lambda: None)
    monkeypatch.setattr(usb_firmware, 'build_package', build)
    payload = {**BOARD, 'mode': 'blank', 'model_key': 'lily_v2'}
    assert client.post(f'{USB}/package', json=payload, headers=owner[1]).status_code == 403
    assert client.post(f'{USB}/package', json={**payload, 'resume': True}, headers=admin).status_code == 409
    first = client.post(f'{USB}/package', json=payload, headers=admin)
    assert first.status_code == 200, first.text
    assert first.headers['cache-control'] == 'no-store'
    retry = client.post(f'{USB}/package', json={**payload, 'resume': True}, headers=admin)
    assert retry.json() == first.json()
    serial = first.json()['serial_number']
    assert builds == [serial]
    binding = db.get(UsbProvisioning, '1234567890ab')
    assert binding.pending_package and serial.encode() not in binding.pending_package
    lookup = client.get(f'{USB}/devices/{serial}', params={'mac': BOARD['mac']}, headers=admin)
    assert lookup.json()['model_key'] == 'lily_v2'
    assert client.get(f'{USB}/devices/{serial}', params={'mac': '1234567890ac'}, headers=admin).status_code == 409
    completion = {'serial_number': serial, 'mac': BOARD['mac'], 'mode': 'blank',
                  'completion_token': first.json()['completion_token']}
    assert client.post(f'{USB}/complete', json={**completion, 'mode': 'keep'}, headers=admin).status_code == 409
    done = client.post(f'{USB}/complete', json=completion, headers=admin)
    assert done.status_code == 200
    assert client.post(f'{USB}/complete', json=completion, headers=admin).status_code == 200
    db.refresh(binding)
    assert binding.pending_package is None


def test_failed_build_exposes_incremental_diagnostics_to_the_requesting_admin(client, db, admin, owner, monkeypatch):
    from uuid import uuid4

    from fastapi import HTTPException

    from app.models.user import User
    from app.services import usb_firmware
    from app.services.access_sessions import issue_session
    from app.services.rbac import assign_roles

    seed_models(db)
    diagnostic_id = uuid4()
    log_url = f'{USB}/build-log/{diagnostic_id}'

    def fail_build(*args, report, **kwargs):
        report('PlatformIO exited with code 1.')
        raise HTTPException(503, 'The server could not build the firmware package.')

    monkeypatch.setattr(usb_firmware, 'require_builder', lambda: None)
    monkeypatch.setattr(usb_firmware, 'build_package', fail_build)
    assert client.get(log_url, headers=admin).json() == {'entries': []}
    failure = client.post(f'{USB}/package', headers=admin, json={
        **BOARD, 'mode': 'blank', 'model_key': 'lily_v2', 'diagnostic_id': str(diagnostic_id),
    })
    assert failure.status_code == 503
    entries = client.get(log_url, headers=admin).json()['entries']
    assert entries[0]['message'] == 'USB package request received for esp32_s3 (blank).'
    assert entries[-1]['message'] == 'PlatformIO exited with code 1.'
    assert client.get(log_url, params={'after': entries[-2]['index']}, headers=admin).json() == {
        'entries': entries[-1:],
    }
    assert client.get(log_url, headers=owner[1]).status_code == 403
    assert client.get(log_url).status_code == 401
    other = User(email='other-admin@test.org', password_hash='unused', is_admin=True, is_active=True)
    db.add(other)
    db.commit()
    assign_roles(db, other.id, ['superuser'])
    db.commit()
    other_admin = {'Authorization': 'Bearer ' + issue_session(db, other)['access_token']}
    assert client.get(log_url, headers=other_admin).json() == {'entries': []}


def test_platformio_reports_source_location_without_raw_compiler_output(tmp_path, monkeypatch):
    import subprocess

    from app.services.usb_firmware import run_platformio

    project = tmp_path / 'esp32_device'
    (project / 'src').mkdir(parents=True)
    (project / 'src' / 'main.cpp').touch()
    (project / 'include').mkdir()
    (project / 'include' / 'device_config.h').touch()

    def fail(command, **kwargs):
        kwargs['stdout'].write(
            b'src/main.cpp:42:1: fatal error: missing.hpp: No such file or directory\n'
            b'include/device_config.h:7:1: error: private-device-credential\n'
            b"ModuleNotFoundError: No module named 'intelhex'\n"
            b"ModuleNotFoundError: No module named 'private_device_credential'\n"
            b"FileNotFoundError: [Errno 2] No such file or directory: 'package-postinstall.py'\n"
            b'sh: 1: riscv32-esp-elf-g++: not found\n'
        )
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(subprocess, 'run', fail)
    entries = []
    with pytest.raises(subprocess.CalledProcessError):
        run_platformio(['pio', 'run'], timeout=600, report=entries.append, project=project)

    assert entries == [
        'PlatformIO exited with code 1.',
        'A required build tool, module, or source file is missing.',
        'The compiler reported an error.',
        'Missing Python module intelhex.',
        'Missing build tool or script package-postinstall.py.',
        'Missing build tool or script riscv32-esp-elf-g++.',
        'Compiler error at esp32_device/src/main.cpp:42.',
    ]


def test_kids_models_have_distinct_catalog_images(client, db, admin):
    seed_models(db)
    light = db.get(DeviceModel, 'lily_led_strip')
    speaker = db.get(DeviceModel, 'lily_v2')
    assert (light.theme_key, light.image_key) == ('kids', 'lily-light')
    assert (speaker.theme_key, speaker.image_key) == ('kids', 'lily-speaker')
    assert 'audio' not in light.capabilities
    assert 'audio' in speaker.capabilities
    models = client.get(f'{USB}/models', headers=admin)
    assert models.status_code == 200
    assert {entry['key'] for entry in models.json()} == {
        'lily_led_strip', 'lily_v2', 'lily_light', 'lily_rgb_light', 'lily_sound_light',
    }


def test_admin_reset_keeps_serial_and_waits_for_device_receipt(client, db, owner, admin):
    from app.models.device import Device
    from app.models.device_lifecycle import DeviceIdentity
    from app.services.device_inventory import create_inventory

    seed_models(db)
    model = db.get(DeviceModel, 'lily_v2')
    inventory = create_inventory(db, model.device_type_id, model.key)
    device = db.get(Device, inventory['device']['id'])
    serial = device.serial_number
    request = {'serial_number': serial, 'mac': BOARD['mac']}
    assert client.post(f'{USB}/reset', json=request, headers=admin).status_code == 409
    device.owner_id = owner[0].id
    device.lifecycle_status = 'ACTIVE'
    db.get(DeviceIdentity, device.id).protocol_version = 1
    db.commit()
    assert client.post(f'{USB}/reset', json=request, headers=owner[1]).status_code == 403
    reset = client.post(f'{USB}/reset', json=request, headers=admin)
    assert reset.status_code == 200, reset.text
    assert reset.json()['status'] == 'pending'
    assert client.post(f'{USB}/reset', json=request, headers=admin).json() == reset.json()
    db.refresh(device)
    assert device.owner_id == owner[0].id
    assert device.serial_number == serial
    assert client.post(f'{USB}/package', json={**BOARD, 'mode': 'reset', 'serial_number': serial,
                                              'partition_sha256': 'a' * 64}, headers=admin).status_code == 409


def test_interrupted_update_reuses_staged_image_and_identity(client, db, admin, monkeypatch):
    from app.services import usb_firmware
    from app.services.device_inventory import create_inventory

    seed_models(db)
    model = db.get(DeviceModel, 'lily_v2')
    serial = create_inventory(db, model.device_type_id, model.key)['serial_number']
    digest = 'a' * 64
    payload = {**BOARD, 'mode': 'keep', 'serial_number': serial, 'partition_sha256': digest}
    calls = []

    def build(model_key, serial, header, *, factory, partition_sha256, profile_key, variables, source_archive, board_type, report):
        assert not factory
        calls.append(serial)
        return {'serial_number': serial, 'model_key': model_key, 'partition_sha256': partition_sha256,
                'segments': [{'address': 0x10000}]}

    monkeypatch.setattr(usb_firmware, 'build_package', build)
    assert client.post(f'{USB}/package', json={**payload, 'resume': True}, headers=admin).status_code == 409
    first = client.post(f'{USB}/package', json=payload, headers=admin)
    assert first.status_code == 200, first.text
    recovery = client.get(f"{USB}/recovery/{BOARD['mac']}", headers=admin)
    assert recovery.json()['partition_sha256'] == digest
    assert recovery.json()['serial_number'] == serial
    assert client.post(f'{USB}/package', json={**payload, 'resume': True, 'partition_sha256': 'b' * 64}, headers=admin).status_code == 409
    assert client.post(f'{USB}/package', json={**payload, 'resume': True}, headers=admin).json() == first.json()
    assert calls == [serial]
    confirmation = {'mode': 'keep', 'serial_number': serial, 'mac': BOARD['mac'],
                    'completion_token': first.json()['completion_token']}
    assert client.post(f'{USB}/complete', json={**confirmation, 'completion_token': '0' * 64}, headers=admin).status_code == 409
    assert client.post(f'{USB}/complete', json=confirmation, headers=admin).status_code == 200
    assert client.get(f"{USB}/recovery/{BOARD['mac']}", headers=admin).json() is None


def test_http_flashing_can_be_disabled_and_checks_proxy_trust(client, db, admin, owner, monkeypatch):
    from app.services.rate_limits import settings

    policy = '/api/v1/admin/usb-flash-policy'
    assert client.get(policy, headers=admin).json() == {'allow_http': True}
    assert client.get(f'{USB}/models', headers=admin).status_code == 200
    assert client.patch(policy, json={'allow_http': False}, headers=owner[1]).status_code == 403
    assert client.patch(policy, json={'allow_http': False}, headers=admin).json() == {'allow_http': False}

    requests = [
        ('GET', 'models', None),
        ('GET', 'devices/LILY-CHECK?mac=1234567890ab', None),
        ('GET', 'factory/1234567890ab', None),
        ('GET', 'recovery/1234567890ab', None),
        ('POST', 'package', {**BOARD, 'mode': 'blank', 'model_key': 'lily_v2'}),
        ('POST', 'reset', {'mac': BOARD['mac'], 'serial_number': 'LILY-CHECK'}),
        ('POST', 'complete', {'mac': BOARD['mac'], 'serial_number': 'LILY-CHECK',
                              'mode': 'blank', 'completion_token': 'a' * 64}),
    ]
    for method, route, payload in requests:
        blocked = client.request(method, f'{USB}/{route}', headers=admin, json=payload)
        assert blocked.status_code == 403
        assert 'over HTTP is disabled' in blocked.json()['detail']

    assert client.get(f'https://testserver{USB}/models', headers=admin).status_code == 200
    forwarded = {**admin, 'X-Forwarded-Proto': 'https'}
    assert client.get(f'{USB}/models', headers=forwarded).status_code == 403
    monkeypatch.setattr(settings, 'trusted_proxy_ips', ' testclient ')
    assert client.get(f'{USB}/models', headers=forwarded).status_code == 200
    assert client.patch(policy, json={'allow_http': True}, headers=admin).json() == {'allow_http': True}
    assert client.get(f'{USB}/models', headers=admin).status_code == 200


@pytest.mark.parametrize(('board_type', 'chip'), [('xiao_esp32_c3', 'ESP32-C3'), ('xiao_esp32_c6', 'ESP32-C6')])
def test_xiao_uses_board_specific_package_and_cannot_resume_as_s3(client, db, admin, monkeypatch, board_type, chip):
    from app.services import usb_firmware

    seed_models(db)
    built = []

    def build(model_key, serial, header, *, factory, partition_sha256, profile_key, variables, source_archive, board_type, report):
        built.append(board_type)
        return {'serial_number': serial, 'model_key': model_key, 'board_type': board_type, 'segments': []}

    monkeypatch.setattr(usb_firmware, 'require_builder', lambda: None)
    monkeypatch.setattr(usb_firmware, 'build_package', build)
    xiao = {**BOARD, 'board_type': board_type, 'chip': chip, 'flash_size': 4 * 1024 * 1024,
            'mode': 'blank', 'model_key': 'lily_v2'}
    assert client.post(f'{USB}/package', json={**xiao, 'flash_size': BOARD['flash_size']}, headers=admin).status_code == 422
    first = client.post(f'{USB}/package', json=xiao, headers=admin)
    assert first.status_code == 200, first.text
    assert built == [board_type]
    assert client.post(f'{USB}/package', json={**xiao, 'resume': True}, headers=admin).json() == first.json()
    mismatch = {'mode': 'blank', 'model_key': 'lily_v2', 'resume': True, **BOARD}
    assert client.post(f'{USB}/package', json=mismatch, headers=admin).status_code == 409


def test_xiao_uses_its_own_pin_defaults_and_drops_s3_factory_build_flags():
    from app.services.usb_firmware import build_variables, XIAO_BOARD, XIAO_C6_BOARD

    audio = build_variables('lily_v2', {'RGB_PIN': 18, 'XIAO_RGB_PIN': 5}, XIAO_BOARD)
    assert audio['XIAO_RGB_PIN'] == 5
    assert audio['XIAO_I2S_LRC_PIN'] == 7
    assert audio['LILY_V2_CONFIG'] is None
    light = build_variables('lily_gpio_light', {'LED_PIN': 18}, XIAO_BOARD)
    assert light['LED_PIN'] == 4
    assert light['LILY_LED_STRIP'] is None
    c6 = build_variables('lily_gpio_light', {'LED_PIN': 18, 'XIAO_LED_PIN': 4}, XIAO_C6_BOARD)
    assert c6['LED_PIN'] == 2


def test_unrecognized_factory_flash_requires_explicit_replacement_and_cannot_reprovision(client, db, admin, owner, monkeypatch):
    from app.services import usb_firmware

    seed_models(db)
    monkeypatch.setattr(usb_firmware, 'require_builder', lambda: None)
    monkeypatch.setattr(usb_firmware, 'build_package', lambda key, serial, header, **kwargs: {
        'serial_number': serial, 'model_key': key, 'firmware_profile': 'lily_v2', 'segments': [],
    })
    status_url = f"{USB}/factory/{BOARD['mac']}"
    payload = {**BOARD, 'mode': 'blank', 'model_key': 'lily_v2', 'replace_flash': True}
    assert client.get(status_url, headers=owner[1]).status_code == 403
    assert client.get(status_url, headers=admin).json() == {'status': 'available'}
    assert client.post(f'{USB}/package', json={**payload, 'resume': True}, headers=admin).status_code == 422
    staged = client.post(f'{USB}/package', json=payload, headers=admin)
    assert staged.status_code == 200, staged.text
    package = staged.json()
    assert package['replace_flash'] is True
    lookup = client.get(status_url, headers=admin).json()
    assert (lookup['status'], lookup['model_key'], lookup['replace_flash']) == ('prepared', 'lily_v2', True)
    assert 'completion_token' not in lookup
    resumed = client.post(f'{USB}/package', json={**payload, 'resume': True, 'replace_flash': False}, headers=admin)
    assert resumed.json() == package
    completion = {'serial_number': package['serial_number'], 'mac': BOARD['mac'], 'mode': 'blank',
                  'completion_token': package['completion_token']}
    assert client.post(f'{USB}/complete', json=completion, headers=admin).status_code == 200
    assert client.get(status_url, headers=admin).json() == {'status': 'blocked'}
    assert client.post(f'{USB}/package', json=payload, headers=admin).status_code == 409


def test_guided_catalog_signed_package_and_audit(client, db, admin, owner, monkeypatch):
    from app.models.device import Device
    from app.services import usb_firmware

    seed_models(db)
    programs = {entry['key']: entry for entry in client.get(f'{USB}/programs', headers=admin).json()}
    assert len(programs) >= 4
    assert usb_firmware.SUPERMINI_BOARD in programs['lily_normal_light']['supported_boards']
    assert client.get(f'{USB}/programs', headers=owner[1]).status_code == 403

    builds = []

    def build(model_key, serial, header, *, factory, partition_sha256, profile_key, variables, source_archive, board_type, report):
        builds.append((factory, partition_sha256, board_type, variables.get('LILY_ENABLE_SCHEDULES')))
        return {'model_key': model_key, 'serial_number': serial, 'partition_sha256': 'b' * 64, 'segments': []}

    monkeypatch.setattr(usb_firmware, 'require_builder', lambda: None)
    monkeypatch.setattr(usb_firmware, 'build_package', build)
    payload = {'chip': 'ESP32-C3', 'flash_size': 4 * 1024 * 1024, 'mac': BOARD['mac'],
               'mode': 'blank', 'board_type': usb_firmware.SUPERMINI_BOARD, 'model_key': 'lily_led_strip',
               'program_key': 'lily_scheduled_light', 'program_revision': 1}
    package = client.post(f'{USB}/package', json=payload, headers=admin)
    assert package.status_code == 200, package.text
    package = package.json()
    assert builds == [(True, None, usb_firmware.SUPERMINI_BOARD, 1)]
    assert package['program_revision'] == 1
    assert db.get(DeviceModel, 'lily_led_strip').firmware_program_key == 'lily_led_strip'
    pending = client.get(f"{USB}/factory/{BOARD['mac']}", headers=admin).json()
    assert pending['program_key'] == 'lily_scheduled_light'
    other = {**payload, 'program_key': 'lily_normal_light', 'resume': True}
    assert client.post(f'{USB}/package', json=other, headers=admin).status_code == 409
    complete = {'mac': BOARD['mac'], 'mode': 'blank', 'serial_number': package['serial_number'],
                'completion_token': package['completion_token']}
    for _ in range(2):
        assert client.post(f'{USB}/complete', headers=admin, json=complete).status_code == 200
    audit = client.get('/api/v1/access/audit?category=usb', headers=admin).json()
    assert len(audit) == 1
    assert audit[0]['actor_email']
    assert audit[0]['details']['board_mac'] == BOARD['mac'].lower()
    assert audit[0]['details']['program_revision'] == 1

    replacement = {**payload, 'mode': 'replace', 'serial_number': package['serial_number'],
                   'partition_sha256': 'b' * 64, 'program_key': 'lily_normal_light'}
    device = db.get(Device, db.get(UsbProvisioning, '1234567890ab').device_id)
    device.owner_id = owner[0].id
    db.commit()
    assert client.post(f'{USB}/package', json=replacement, headers=admin).status_code == 409
    device.owner_id = None
    db.commit()
    replaced = client.post(f'{USB}/package', json=replacement, headers=admin)
    assert replaced.status_code == 200, replaced.text
    replaced = replaced.json()
    assert replaced['replace_flash'] is True
    assert builds[-1] == (True, 'b' * 64, usb_firmware.SUPERMINI_BOARD, 0)
    recovery = client.get(f"{USB}/recovery/{BOARD['mac']}", headers=admin).json()
    assert recovery['mode'] == 'replace'
    assert recovery['previous_partition_sha256'] == 'b' * 64
    resumed = client.post(f'{USB}/package', json={**replacement, 'resume': True}, headers=admin)
    assert resumed.json() == replaced
    assert client.post(f'{USB}/complete', headers=admin, json={
        **complete, 'mode': 'replace', 'completion_token': replaced['completion_token'],
    }).status_code == 200
    installed = client.get(f"{USB}/devices/{package['serial_number']}", params={'mac': BOARD['mac']}, headers=admin).json()
    assert installed['installed']['program_key'] == 'lily_normal_light'
