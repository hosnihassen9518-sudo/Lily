from sqlalchemy import select
from app.models.device_lifecycle import DeviceModel, AppSetting
from app.models.smart_device import DeviceType
import json
import secrets
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from app.models.device import Device
from app.models.smart_device import DeviceProfile
from app.models.device_lifecycle import DeviceIdentity
from app.core.security import hash_password
from app.core.config import settings
from app.services.firmware_programs import PROFILES, REV_N, REV_N_PINS, program_for, seed_programs
from app.services.device_authorization import prepare_signing_key, public_pem, private_pem

def c_string(value: str) -> str:
    # Three-digit octal escapes preserve UTF-8 without invalid C surrogate escapes.
    return '"' + ''.join(('\\' + chr(byte)) if byte in (34, 92) else chr(byte) if 32 <= byte < 127 else '\\%03o' % byte for byte in value.encode('utf-8')) + '"'

def create_inventory(db, type_id: int, model_key: str, name: str | None = None, *, usb_mac: str | None = None):
    if name is not None and (not name.strip() or len(name.strip()) > 100):
        raise HTTPException(422, "Device name must contain 1 to 100 characters")
    model = db.scalar(select(DeviceModel).where(DeviceModel.key == model_key).with_for_update())
    dtype = db.get(DeviceType, type_id)
    if not model or not dtype or model.device_type_id != type_id:
        raise HTTPException(422, 'Select a supported model for this device type.')
    server_key = prepare_signing_key(db)
    device_key = ec.generate_private_key(ec.SECP256R1())
    secret = 'lily_' + secrets.token_urlsafe(32)
    for attempt in range(5):
        serial = 'LILY-' + secrets.token_hex(8).upper()
        try:
            with db.begin_nested():
                device = Device(serial_number=serial, name=name.strip() if name else None, secret_hash=hash_password(secret), model=model.name,
                                hardware_version=model.hardware_version, lifecycle_status='INVENTORY')
                db.add(device); db.flush()
                db.add(DeviceProfile(device_id=device.id, device_type_id=type_id, metadata_json={'model_key': model_key}))
                db.add(DeviceIdentity(device_id=device.id, receipt_public_key=public_pem(device_key.public_key())))
            break
        except IntegrityError:
            if attempt == 4:
                raise HTTPException(503, 'Could not allocate a unique serial; try again.')
    values = {
        'DEVICE_SERIAL': serial, 'DEVICE_SECRET': secret, 'DEVICE_MODEL': model.name,
        'DEVICE_TYPE_KEY': dtype.key, 'DEVICE_TYPE_NAME': dtype.name,
        'DEVICE_TYPE_AP_TAG': 'TEST-LIGHT' if dtype.key == 'test_light' else 'AUDIO-LIGHT',
        'BACKEND_HOST': settings.factory_backend_host, 'BACKEND_PORT': settings.factory_backend_port,
        'MQTT_HOST': settings.factory_mqtt_host, 'MQTT_PORT': settings.factory_mqtt_port,
        'FIRMWARE_VERSION': '0.8.0-' + dtype.key,
        'DEVICE_SERVER_PUBLIC_KEY': public_pem(server_key.public_key()),
        'DEVICE_RECEIPT_PRIVATE_KEY': private_pem(device_key),
    }
    pins = {'LED_PIN': 18} if dtype.key == 'test_light' else {'RGB_PIN': 4, 'I2S_BCLK_PIN': 12, 'I2S_LRC_PIN': 13, 'I2S_DOUT_PIN': 14, 'MIC_BCLK_PIN': 15, 'MIC_WS_PIN': 16, 'MIC_DATA_PIN': 17}
    program = program_for(db, model)
    profile = program.profile if program else None
    if profile == "lily_led_strip":
        pins.update(LED_COUNT=5, LILY_LED_STRIP=1)
    if profile in VARIANTS:
        pins = dict(REV_N_PINS, LILY_EXPECTED_PROFILE=REV_N[profile], LED_COUNT=5)
        values['FIRMWARE_VERSION'] = '2.1.0-' + profile
    if profile == 'lily_v2':
        pins = dict(RGB_PIN=18, LED_COUNT=5, I2S_BCLK_PIN=10, I2S_LRC_PIN=40, I2S_DOUT_PIN=15)
        pins['LILY_V2_CONFIG'] = 1
        values['FIRMWARE_VERSION'] = '2.0.0'
    values.update(pins)
    header = '#pragma once\n\n' + (f'// Build: pio run -d esp32_device -e {profile}\n' if profile == 'lily_v2' or profile in VARIANTS else '') + '\n'.join('#define ' + key + ' ' + (str(value) if isinstance(value, int) else c_string(value)) for key, value in values.items()) + '\n'
    from app.services.provisioning_archive import archive_config
    archive_config(db,device.id,{'serial_number':serial,'device_secret':secret,'filename':serial+'-device_config.h','config_header':header})
    if usb_mac is not None:
        from app.models.device_provisioning import UsbProvisioning
        db.add(UsbProvisioning(mac=usb_mac, device_id=device.id))
    db.commit()
    from app.api.devices import serialize_device
    return {'device': serialize_device(device, db), 'serial_number': serial, 'device_secret': secret,
            'filename': serial + '-device_config.h', 'config_header': header}

VARIANTS = {
    'lily_light': ('Lily Light (White)', ['power', 'light', 'brightness']),
    'lily_rgb_light': ('Lily RGB Light', ['power', 'light', 'brightness', 'rgb', 'animation']),
    'lily_sound_light': ('Lily Sound and Light', ['power', 'light', 'brightness', 'rgb', 'animation', 'audio', 'volume']),
}


def seed_models(db):
    seed_programs(db)
    for key, name, type_key, target in (
        *((key, name, 'lily_audio_light', 'esp32_device') for key, (name, _) in VARIANTS.items()),
        ('lily_v1', 'LILY-V1', 'lily_audio_light', 'esp32_device'),
        ('lily_v2', 'Lily Light + Speaker', 'lily_audio_light', 'esp32_device'),
        ('lily_test_light', 'Lily Test Light', 'test_light', 'esp32_test_light'),
        ('lily_led_strip', 'Lily Light', 'test_light', 'esp32_test_light'),
    ):
        dtype = db.scalar(select(DeviceType).where(DeviceType.key == type_key))
        if dtype is None:
            dtype = DeviceType(key=type_key, name=name)
            db.add(dtype); db.flush()
        if db.get(DeviceModel, key) is None:
            image = {'lily_v2': 'lily-speaker', 'lily_led_strip': 'lily-light'}.get(key)
            if key in VARIANTS:
                image = 'lily-speaker' if key == 'lily_sound_light' else 'lily-light'
            db.add(DeviceModel(key=key, name=name, device_type_id=dtype.id, firmware_target=target,
                               firmware_program_key=key if key in PROFILES else None,
                               hardware_version='Rev N' if key in VARIANTS else '1.0',
                               theme_key='kids' if image else None, image_key=image,
                               capabilities=VARIANTS[key][1] if key in VARIANTS else ["power", "light", "brightness", "rgb", "audio", "volume"] if key == 'lily_v2' else ["power", "light", "brightness", "rgb"] if key == "lily_led_strip" else None))
    if db.get(AppSetting, 'mobile_session_months') is None:
        db.add(AppSetting(key='mobile_session_months', value_json={'months': 3}))
    db.flush()
    catalog = db.scalars(select(DeviceModel)).all()
    for device in db.scalars(select(Device)):
        profile = db.get(DeviceProfile, device.id)
        if profile and (profile.metadata_json or {}).get('model_key'): continue
        matches = [model for model in catalog if device.model in (model.key, model.name)]
        if len(matches) != 1: continue
        model = matches[0]
        if profile is None:
            profile = DeviceProfile(device_id=device.id)
            db.add(profile)
        profile.device_type_id = model.device_type_id
        profile.metadata_json = {**(profile.metadata_json or {}), 'model_key':model.key}
    db.commit()
