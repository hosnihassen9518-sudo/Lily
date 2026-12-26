from app.services.access_sessions import (
    can_access_device,
    can_access_home,
    can_manage_device,
)
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Literal
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.security import (
    hash_password,
    verify_password,
    create_pairing_token,
    decode_token,
)
from app.db.session import get_db
from app.models.device import Device
from app.models.user import User
from app.models.home import Home
from app.models.smart_device import (
    DeviceProfile,
    DeviceType,
    DeviceTypeCapability,
    DeviceState,
)
from app.schemas.admin import DisabledUpdate
from app.schemas.device import (
    DeviceActivate,
    DeviceClaim,
    DeviceCreate,
    DeviceModelChange,
    DeviceRename,
    LightCommand,
    VolumeCommand,
)
from app.services.mqtt_service import mqtt_service
from app.services.device_features import (
    associated_model,
    effective_capabilities,
    require_features,
    light_payload,
)

from app.services.access_audit import audit_command

router = APIRouter(prefix="/devices", tags=["devices"])
from app.api.device_operations import locked_device, current_identity


def ensure_smart_profile(db: Session, device: Device, user_id: int):
    home = db.scalar(select(Home).where(Home.owner_id == user_id).order_by(Home.id))
    if not home:
        home = Home(owner_id=user_id, name="My Home", timezone="Europe/Paris")
        db.add(home)
        db.flush()

    profile = db.get(DeviceProfile, device.id)
    if not profile:
        dtype = db.scalar(
            select(DeviceType).where(DeviceType.key == "lily_audio_light")
        )
        profile = DeviceProfile(
            device_id=device.id,
            home_id=home.id,
            device_type_id=dtype.id if dtype else None,
        )
        db.add(profile)
    elif profile.home_id is None:
        profile.home_id = home.id
    return profile


def serialize_device(device: Device, db: Session | None = None):
    from app.api.device_operations import device_generation

    if device.lifecycle_status == "RESET_PENDING":
        display_status = "RESET_PENDING"
    elif device.lifecycle_status == "DISABLED":
        display_status = "DISABLED"
    elif device.owner_id is None:
        display_status = "INVENTORY"
    elif device.is_online:
        display_status = "ONLINE"
    else:
        display_status = "OFFLINE"

    smart_home = {
        "home_id": None,
        "room_id": None,
        "device_type_id": None,
        "device_type_key": None,
        "device_type_name": None,
        "capabilities": [],
    }
    generic_state = {}
    if db is not None:
        state_row = db.get(DeviceState, device.id)
        if state_row:
            generic_state = state_row.state or {}
        profile = db.get(DeviceProfile, device.id)
        if profile:
            smart_home["home_id"] = profile.home_id
            smart_home["room_id"] = profile.room_id
            smart_home["device_type_id"] = profile.device_type_id
            if profile.device_type_id:
                dtype = db.get(DeviceType, profile.device_type_id)
                if dtype:
                    smart_home["device_type_key"] = dtype.key
                    smart_home["device_type_name"] = dtype.name
                    smart_home["capabilities"] = list(
                        db.scalars(
                            select(DeviceTypeCapability.capability).where(
                                DeviceTypeCapability.device_type_id == dtype.id
                            )
                        ).all()
                    )

    if db is not None:
        model = associated_model(db, device)
        smart_home["model_key"] = model.key if model else None
        smart_home["model_name"] = model.name if model else None
        smart_home["theme_key"] = model.theme_key if model else None
        smart_home["image_key"] = model.image_key if model else None
        smart_home["capabilities"] = effective_capabilities(db, device)

    return {
        "id": device.id,
        "generation": device_generation(db, device) if db is not None else None,
        "serial_number": device.serial_number,
        "name": device.name,
        "model": device.model,
        "status": display_status,
        "online": device.is_online,
        "last_seen": device.last_seen,
        "last_connected_at": device.last_connected_at,
        "last_disconnected_at": device.last_disconnected_at,
        "firmware_version": device.firmware_version,
        "wifi_rssi": device.wifi_rssi,
        "free_storage": device.free_storage,
        "light": {
            "enabled": device.light_on,
            "brightness": device.brightness,
            "r": device.color_r,
            "g": device.color_g,
            "b": device.color_b,
        },
        "audio": {
            "loaded": device.audio_loaded,
            "playing": device.audio_playing,
            "volume": device.volume,
        },
        "smart_home": smart_home,
        "generic_state": generic_state,
    }


@router.post("/pairing-session")
def create_pairing_session(
    user: User = Depends(get_current_user),
):
    return {
        "pairing_token": create_pairing_token(
            user.id, parent_session_id=user._access.session_id
        ),
        "expires_in_seconds": 600,
    }


@router.get("")
def my_devices(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    devices = db.scalars(select(Device)).all()

    return [serialize_device(d, db) for d in devices if can_access_device(db, user, d)]


@router.patch("/{device_id}")
def rename_device(
    device_id: int,
    payload: DeviceRename,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)
    if not device or not can_access_device(db, user, device):
        raise HTTPException(status_code=404, detail="Device not found")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Device name cannot be empty")
    from app.api.device_operations import require_mutable

    require_mutable(device)
    device.name = name
    db.commit()
    db.refresh(device)
    return serialize_device(device, db)


@router.post("/claim")
def claim_device(
    payload: DeviceClaim,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = db.scalar(
        select(Device)
        .where(Device.serial_number == payload.serial_number)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if not device:
        raise HTTPException(
            status_code=404,
            detail="Device not found",
        )

    from app.api.device_operations import require_cleanup_complete

    require_cleanup_complete(db, device)
    if device.lifecycle_status == "RESET_PENDING":
        raise HTTPException(409, "Device reset pending")
    if device.lifecycle_status == "DISABLED":
        raise HTTPException(
            status_code=403,
            detail="Device disabled",
        )

    if device.owner_id and not can_access_device(db, user, device):
        raise HTTPException(
            status_code=409,
            detail="Device already assigned",
        )

    from app.models.device_lifecycle import DeviceIdentity

    identity = current_identity(db, device.id)
    if device.owner_id is None and identity and identity.receipt_public_key:
        raise HTTPException(
            409, "Use Bluetooth provisioning to claim this managed device."
        )

    device.owner_id = user.id
    device.name = payload.name or device.name

    if not device.activated_at:
        device.activated_at = datetime.now(timezone.utc)

    ensure_smart_profile(db, device, user.id)
    db.commit()
    db.refresh(device)
    return serialize_device(device, db)


@router.post("/activate")
def activate_device(
    payload: DeviceActivate,
    db: Session = Depends(get_db),
):
    device = db.scalar(
        select(Device)
        .where(Device.serial_number == payload.serial_number)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if not device or not verify_password(
        payload.device_secret,
        device.secret_hash,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid device credentials",
        )

    from app.api.device_operations import require_cleanup_complete

    require_cleanup_complete(db, device)
    if device.lifecycle_status == "RESET_PENDING":
        raise HTTPException(409, "Device reset pending")
    if device.lifecycle_status == "DISABLED":
        raise HTTPException(
            status_code=403,
            detail="Device disabled",
        )

    try:
        pairing = decode_token(payload.pairing_token)
        if pairing.get("type") != "device_pairing":
            raise ValueError("Wrong token type")
        pairing_user_id = int(pairing["sub"])
        from app.models.access_control import AccessSession
        from app.models.device_lifecycle import MobileSession
        from app.services.mobile_sessions import utc

        parent = (
            db.get(AccessSession, pairing.get("sid")) if pairing.get("sid") else None
        )
        if (
            not parent
            or parent.user_id != pairing_user_id
            or parent.revoked_at
            or utc(parent.expires_at) <= datetime.now(timezone.utc)
            or "devices.change" not in parent.permissions
            or parent.auth_method not in ("portal", "mobile")
        ):
            raise ValueError("Pairing parent revoked")
        if parent.auth_method == "mobile":
            mobile = db.get(MobileSession, parent.id)
            if (
                not mobile
                or mobile.revoked_at
                or utc(mobile.expires_at) <= datetime.now(timezone.utc)
            ):
                raise ValueError("Mobile parent revoked")
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired pairing token",
        )

    if device.owner_id is not None and device.owner_id != pairing_user_id:
        raise HTTPException(
            status_code=409,
            detail="Device is already associated with another user",
        )

    user = db.get(User, pairing_user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=404,
            detail="Pairing user not found",
        )

    if device.owner_id is None:
        from app.models.device_lifecycle import DeviceIdentity

        identity = current_identity(db, device.id)
        if identity:
            identity.generation += 1
    device.owner_id = pairing_user_id
    device.lifecycle_status = "ACTIVE"
    device.firmware_version = payload.firmware_version or device.firmware_version
    device.last_seen = datetime.now(timezone.utc)

    if not device.activated_at:
        device.activated_at = datetime.now(timezone.utc)

    factory_profile = db.get(DeviceProfile, device.id)
    factory_type = factory_profile.device_type_id if factory_profile else None
    profile = ensure_smart_profile(db, device, pairing_user_id)
    if payload.device_type_key:
        requested_type = db.scalar(
            select(DeviceType).where(DeviceType.key == payload.device_type_key)
        )
        if not requested_type:
            raise HTTPException(422, "Unknown device type")
        if factory_type and factory_type != requested_type.id:
            raise HTTPException(409, "Firmware type does not match factory inventory")
        if requested_type:
            profile.device_type_id = requested_type.id
    db.commit()
    db.refresh(device)

    from app.models.device_lifecycle import DeviceIdentity

    identity = current_identity(db, device.id)
    return {
        "generation": identity.generation if identity else 0,
        "id": device.id,
        "serial_number": device.serial_number,
        "owner_id": device.owner_id,
        "home_id": profile.home_id,
        "device_type_id": profile.device_type_id,
        "mqtt": {
            "topics": {
                "command": f"devices/{device.serial_number}/command",
                "status": f"devices/{device.serial_number}/status",
                "heartbeat": f"devices/{device.serial_number}/heartbeat",
                "state": f"devices/{device.serial_number}/state",
                "schedule": f"devices/{device.serial_number}/schedule",
            },
        },
    }


@router.put("/{device_id}/light")
def set_light(
    device_id: int,
    payload: LightCommand,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)

    if not device or not can_access_device(db, user, device):
        raise HTTPException(
            status_code=404,
            detail="Device not found",
        )

    from app.api.device_operations import require_mutable

    require_mutable(device)
    fields = payload.model_dump(exclude_unset=True)
    if any(value is None for value in fields.values()):
        raise HTTPException(422, "Light fields cannot be null")
    command = light_payload(db, device, fields)
    device.light_on = command["enabled"]
    device.brightness = command["brightness"]
    device.color_r = command["r"]
    device.color_g = command["g"]
    device.color_b = command["b"]
    from app.api.device_operations import device_generation

    delivered = mqtt_service.publish_command(
        device.serial_number,
        {
            "type": "light",
            "payload": command,
        },
        generation=device_generation(db, device),
    )

    db.commit()
    return {
        "device": serialize_device(device, db),
        "mqtt_published": delivered,
    }


class CatalogAudioCommand(BaseModel):
    music_id: int
    mode: Literal['auto', 'stream'] = 'auto'


@router.post('/{device_id}/audio/catalog')
def audio_catalog(device_id: int, payload: CatalogAudioCommand,
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.music import Music
    from app.api.device_operations import require_mutable, device_generation
    from app.services.audio_catalog import media_token
    from pathlib import Path
    device = locked_device(db, device_id=device_id)
    if not device or not can_access_device(db, user, device):
        raise HTTPException(404, 'Device not found')
    require_mutable(device)
    require_features(db, device, 'audio')
    if not (device.firmware_version or '').startswith('2.'):
        raise HTTPException(409, 'Upgrade Lily firmware to v2 before using catalog Wi-Fi playback')
    if 'music.export' not in user._access.permissions:
        raise HTTPException(403, 'Permission required: music.export')
    track = db.get(Music, payload.music_id)
    if not track or not track.enabled or (track.owner_id is not None and track.owner_id != user.id):
        raise HTTPException(404, 'Music not found')
    if track.owner_id is not None and device.owner_id != track.owner_id:
        raise HTTPException(403, 'Private files can only play on your own devices')
    if not Path(track.storage_path).is_file():
        raise HTTPException(410, 'Music file missing from storage')
    generation = device_generation(db, device)
    token = media_token(device, generation, track.id)
    command = {'type': 'audio_catalog', 'payload': {
        'path': f'/api/v1/music/{track.id}/device.mp3?token={token}',
        'size': track.filesize, 'sha256': track.checksum_sha256,
        'title': track.title, 'mode': payload.mode,
    }}
    delivered = mqtt_service.publish_command(device.serial_number, command, generation=generation)
    audit_command(db, user.id, device, 'Play catalog audio', delivered,
                  requested={'track_id': track.id, 'mode': payload.mode})
    db.commit()
    return {'ok': True, 'mqtt_published': delivered}


@router.post("/{device_id}/audio/play")
def audio_play(
    device_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)

    if not device or not can_access_device(db, user, device):
        raise HTTPException(
            status_code=404,
            detail="Device not found",
        )

    from app.api.device_operations import require_mutable

    require_mutable(device)
    require_features(db, device, "audio")
    from app.api.device_operations import device_generation

    delivered = mqtt_service.publish_command(
        device.serial_number,
        {"type": "audio_play"},
        generation=device_generation(db, device),
    )

    audit_command(db, user.id, device, 'Play audio', delivered,
                  before={'audio_playing': device.audio_playing}, requested={'audio_playing': True})
    db.commit()
    return {"ok": True, "mqtt_published": delivered}


@router.post("/{device_id}/audio/stop")
def audio_stop(
    device_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)

    if not device or not can_access_device(db, user, device):
        raise HTTPException(
            status_code=404,
            detail="Device not found",
        )

    from app.api.device_operations import require_mutable

    require_mutable(device)
    require_features(db, device, "audio")
    from app.api.device_operations import device_generation

    delivered = mqtt_service.publish_command(
        device.serial_number,
        {"type": "audio_stop"},
        generation=device_generation(db, device),
    )

    audit_command(db, user.id, device, 'Stop audio', delivered,
                  before={'audio_playing': device.audio_playing}, requested={'audio_playing': False})
    db.commit()
    return {"ok": True, "mqtt_published": delivered}


@router.put("/{device_id}/audio/volume")
def set_volume(
    device_id: int,
    payload: VolumeCommand,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)

    if not device or not can_access_device(db, user, device):
        raise HTTPException(
            status_code=404,
            detail="Device not found",
        )

    from app.api.device_operations import require_mutable

    require_mutable(device)
    require_features(db, device, "volume")
    device.volume = payload.volume
    from app.api.device_operations import device_generation

    delivered = mqtt_service.publish_command(
        device.serial_number,
        {
            "type": "volume",
            "payload": {"volume": payload.volume},
        },
        generation=device_generation(db, device),
    )

    db.commit()
    return {
        "ok": True,
        "mqtt_published": delivered,
    }


@router.post("/admin")
def admin_create_device(
    payload: DeviceCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.scalar(
        select(Device)
        .where(Device.serial_number == payload.serial_number)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Serial already exists",
        )

    device = Device(
        serial_number=payload.serial_number,
        secret_hash=hash_password(payload.device_secret),
        model=payload.model,
        hardware_version=payload.hardware_version,
        lifecycle_status="INVENTORY",
    )

    db.add(device)
    db.commit()
    db.refresh(device)

    return serialize_device(device, db)


@router.get("/admin/all")
def admin_list_devices(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    devices = db.scalars(select(Device).order_by(Device.id.desc())).all()

    return [serialize_device(d, db) for d in devices if can_manage_device(db, admin, d)]


@router.patch("/admin/{device_id}/disabled")
def admin_set_device_disabled(
    device_id: int,
    payload: DisabledUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)
    if not can_manage_device(db, admin, device, "inventory.change"):
        raise HTTPException(status_code=404, detail="Device not found")

    if device.lifecycle_status == "RESET_PENDING":
        raise HTTPException(
            409, "Finish the device reset before changing inventory state"
        )

    device.lifecycle_status = "DISABLED" if payload.disabled else "ACTIVE"
    if payload.disabled:
        device.is_online = False

    db.commit()
    db.refresh(device)
    return serialize_device(device, db)


@router.delete("/admin/{device_id}")
def admin_delete_device(
    device_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = locked_device(db, device_id=device_id)
    if not can_manage_device(db, admin, device, "inventory.change"):
        raise HTTPException(status_code=404, detail="Device not found")

    if device.lifecycle_status == "RESET_PENDING":
        raise HTTPException(
            409, "Finish the device reset before changing inventory state"
        )

    from sqlalchemy import delete
    from app.models.device_provisioning import DeviceProvisioning
    from app.models.device_lifecycle import DeviceIdentity, DeviceOperation
    from app.models.smart_device import DeviceTelemetry
    from app.models.schedule import Schedule

    for model in (
        DeviceProvisioning,
        Schedule,
        DeviceProfile,
        DeviceState,
        DeviceTelemetry,
        DeviceIdentity,
        DeviceOperation,
    ):
        db.execute(delete(model).where(model.device_id == device.id))
    db.delete(device)
    db.commit()
    return {"ok": True}


@router.patch("/admin/{device_id}/model")
def admin_change_device_model(device_id: int, payload: DeviceModelChange,
                              admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    from app.models.device_lifecycle import DeviceModel
    from app.api.device_operations import require_mutable
    from app.services.access_audit import audit
    device = locked_device(db, device_id=device_id)
    if not can_manage_device(db, admin, device, "inventory.change"):
        raise HTTPException(404, "Device not found")
    require_mutable(device)
    target = db.get(DeviceModel, payload.model_key)
    if not target:
        raise HTTPException(422, "Unknown device model")
    previous = associated_model(db, device)
    strip_audio_upgrade = previous and previous.key == 'lily_led_strip' and target.key == 'lily_v2'
    if not previous or (target.firmware_target != previous.firmware_target and not strip_audio_upgrade) or target.hardware_version != device.hardware_version:
        raise HTTPException(409, "Model must use compatible firmware and hardware")
    profile = db.get(DeviceProfile, device.id)
    if not profile:
        profile = DeviceProfile(device_id=device.id)
        db.add(profile)
    profile.device_type_id = target.device_type_id
    profile.metadata_json = {**(profile.metadata_json or {}), "model_key": target.key}
    device.model = target.name
    audit(db, admin.id, "devices.model_change", device.id)
    db.commit()
    return serialize_device(device, db)
