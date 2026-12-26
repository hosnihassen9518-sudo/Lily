import pytest
from fastapi import HTTPException
from app.models.device_lifecycle import DeviceModel
from app.services.device_inventory import seed_models, create_inventory
from app.services.device_features import light_payload, schedule_action
from test_device_features import model_device


@pytest.mark.parametrize('key,rgb,music', [
    ('lily_light', False, False),
    ('lily_rgb_light', True, False),
    ('lily_sound_light', True, True),
])
def test_rev_n_models(db, owner, key, rgb, music):
    seed_models(db)
    model = db.get(DeviceModel, key)
    header = create_inventory(db, model.device_type_id, key)['config_header']
    for pin in ('RGB_PIN 10', 'LIGHT_TOUCH_PIN 3', 'MUSIC_TOUCH_PIN 4',
                'I2S_DOUT_PIN 21', 'I2S_BCLK_PIN 6', 'I2S_LRC_PIN 7'):
        assert '#define XIAO_' + pin in header
    assert ('audio' in model.capabilities) == music
    assert ('rgb' in model.capabilities) == rgb
    device, _ = model_device(db, owner, model.capabilities)
    assert light_payload(db, device, {'brightness': 33})['brightness'] == 33
    if rgb:
        for mode in ('solid', 'breathe', 'rainbow'):
            fields = {'animation': mode, 'r': 100}
            assert light_payload(db, device, fields)['animation'] == mode
            assert schedule_action(db, device, {'light': fields})['light']['animation'] == mode
    else:
        with pytest.raises(HTTPException):
            schedule_action(db, device, {'light': {'animation': 'rainbow'}})
    with pytest.raises(HTTPException):
        light_payload(db, device, {'animation': 'unknown'})
