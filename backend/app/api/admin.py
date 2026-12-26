from app.services.access_sessions import can_manage_device, can_access_home
import hashlib
import secrets
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_admin, get_current_user
from app.db.session import get_db
from app.models.device import Device
from app.models.music import Music
from app.models.home import Home, Room
from app.models.smart_device import DeviceTelemetry, DeviceType
from app.models.user import User
from app.models.access_control import ServicePrincipal
from app.schemas.admin import ActiveUpdate
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError
from app.models.device_lifecycle import AppSetting, DeviceModel, DeviceOperation, FirmwareProgram
from app.services.device_features import (
    FEATURES,
    model_capabilities,
    validate_capabilities,
)
from app.services.firmware_programs import (
    MAX_ARCHIVE_BYTES, PROFILES, bundled_source, program_for, serialize_profile, serialize_program,
    validate_archive, validate_variables,
)
from app.services.print_design import read_photo, read_stl


class ModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9_\-]+$")
    name: str = Field(min_length=1, max_length=80)
    device_type_id: int
    hardware_version: str = Field(default="1.0", min_length=1, max_length=50)
    firmware_target: str | None = None
    firmware_program_key: str | None = Field(default=None, max_length=80, pattern=r"^[a-z0-9_-]+$")
    capabilities: list[str] | None = None
    theme_key: str | None = Field(default=None, pattern=r"^(kids|gaming)$")
    image_key: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9-]+$")


class ModelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    hardware_version: str | None = Field(default=None, min_length=1, max_length=50)
    device_type_id: int | None = None
    firmware_target: str | None = None
    firmware_program_key: str | None = Field(default=None, max_length=80, pattern=r"^[a-z0-9_-]+$")
    capabilities: list[str] | None = None
    theme_key: str | None = Field(default=None, pattern=r"^(kids|gaming)$")
    image_key: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9-]+$")


def serialize_model(db, model):
    return {
        **{
            key: getattr(model, key)
            for key in (
                "key",
                "name",
                "device_type_id",
                "hardware_version",
                "firmware_target",
                "firmware_program_key",
                "theme_key",
                "image_key",
                "print_design_filename",
            )
        },
        "capabilities": model_capabilities(db, model),
    }


def program_target(db, key):
    program = db.get(FirmwareProgram, key)
    if program is None:
        raise HTTPException(422, 'Select an existing firmware program.')
    return PROFILES[program.profile].project


def validate_model(db, dtype_id, target):
    dtype = db.get(DeviceType, dtype_id)
    if not dtype:
        raise HTTPException(422, "Unknown device type")
    expected = {"lily_audio_light": "esp32_device", "test_light": "esp32_test_light"}
    if target not in expected.values() or (
        dtype.key in expected and target != expected[dtype.key]
    ):
        raise HTTPException(422, "Firmware target does not match device type")


def model_in_use(db, model):
    from app.models.smart_device import DeviceProfile

    return any(
        (p.metadata_json or {}).get("model_key") == model.key
        for p in db.scalars(select(DeviceProfile))
    ) or bool(
        db.scalar(
            select(Device.id).where(Device.model.in_([model.key, model.name])).limit(1)
        )
    )


class InventoryCreate(BaseModel):
    device_type_id: int
    model_key: str
    name: str | None = None


class SessionPolicy(BaseModel):
    months: int = Field(strict=True, ge=1, le=12)


router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


class FirmwareDetails(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    key: str = Field(pattern=r'^[a-z0-9_-]+$', max_length=80)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default='', max_length=500)
    profile: Literal['lily_led_strip', 'lily_gpio_light', 'lily_v2', 'lily_light', 'lily_rgb_light', 'lily_sound_light']
    variables: dict[str, StrictInt] = Field(default_factory=dict)
    revision: int | None = Field(default=None, ge=1)


@router.get('/firmware-programs')
def firmware_programs(db: Session = Depends(get_db)):
    return {
        'profiles': [serialize_profile(key, profile) for key, profile in PROFILES.items()],
        'programs': [serialize_program(program) for program in
                     db.scalars(select(FirmwareProgram).order_by(FirmwareProgram.name, FirmwareProgram.key))],
    }


@router.get('/firmware-programs/{key}/source')
def firmware_program_source(key: str, db: Session = Depends(get_db)):
    program = db.get(FirmwareProgram, key)
    if program is None:
        raise HTTPException(404, 'Firmware program not found.')
    source = program.archive
    if source is None:
        from app.services.usb_firmware import require_builder

        source = bundled_source(program, require_builder())
    return Response(
        source, media_type='application/zip',
        headers={'Content-Disposition': f'attachment; filename="{program.key}.zip"', 'Cache-Control': 'no-store'},
    )


@router.put('/firmware-programs/{key}')
def publish_firmware_program(
    key: str, details: str = Form(max_length=8192), archive: UploadFile | None = File(default=None),
    actor: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    from app.services.access_audit import audit

    if actor._access.auth_method != 'portal':
        raise HTTPException(403, 'Firmware publishing requires a portal session.')
    try:
        payload = FirmwareDetails.model_validate_json(details)
    except ValidationError:
        raise HTTPException(422, 'Check the program name, key, build profile and integer variables.') from None
    if key != payload.key:
        raise HTTPException(422, 'Program key does not match the request.')
    variables = validate_variables(PROFILES[payload.profile], payload.variables)
    data = archive.file.read(MAX_ARCHIVE_BYTES + 1) if archive is not None else None
    files = validate_archive(data) if data is not None else None
    program = db.scalar(select(FirmwareProgram).where(FirmwareProgram.key == key).with_for_update())
    if program is None:
        if payload.revision is not None:
            raise HTTPException(409, 'Reload the firmware library and retry.')
        program = FirmwareProgram(key=key, profile=payload.profile, revision=1, source_files=[])
        db.add(program)
    else:
        if payload.revision != program.revision:
            raise HTTPException(409, 'This program has changed. Reopen it before saving.')
        if payload.profile != program.profile:
            raise HTTPException(422, 'Create a new program to use a different build profile.')
        program.revision += 1
    program.name = payload.name
    program.description = payload.description
    program.variables = variables
    if data is not None:
        program.archive = data
        program.source_files = files
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'A program with this key already exists.') from None
    audit(db, actor.id, 'firmware.publish', f'{key}:{program.revision}')
    db.commit()
    return serialize_program(program)


@router.get("/device-models")
def device_models(device_type_id: int | None = None, db: Session = Depends(get_db)):
    query = select(DeviceModel)
    if device_type_id is not None:
        query = query.where(DeviceModel.device_type_id == device_type_id)
    return [serialize_model(db, m) for m in db.scalars(query)]


@router.put("/device-models/{key}/print-design")
def save_print_design(
    key: str,
    stl: UploadFile | None = File(default=None),
    image: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
):
    if stl is None and image is None:
        raise HTTPException(422, "Choose an STL file or a product image.")
    design = read_stl(stl) if stl is not None else None
    photo = read_photo(image) if image is not None else None
    model = db.scalar(select(DeviceModel).where(DeviceModel.key == key).with_for_update())
    if model is None:
        raise HTTPException(404, "Model not found")
    if model.print_design_filename is None and (design is None or photo is None):
        raise HTTPException(422, "Attach both an STL file and a product image.")
    if design is not None:
        model.print_design_filename, model.print_design_stl = design
    if photo is not None:
        model.print_design_image = photo
    db.commit()
    return {"print_design_filename": model.print_design_filename}


@router.get("/device-models/{key}/print-design/{asset}")
def print_design_asset(
    key: str, asset: Literal["stl", "image"], db: Session = Depends(get_db)
):
    contents = DeviceModel.print_design_stl if asset == "stl" else DeviceModel.print_design_image
    row = db.execute(
        select(DeviceModel.print_design_filename, contents).where(DeviceModel.key == key)
    ).one_or_none()
    if row is None or row[1] is None:
        raise HTTPException(404, "Print design not found.")
    filename, data = row
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if asset == "stl":
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return Response(data, media_type="model/stl" if asset == "stl" else "image/webp", headers=headers)


@router.get("/device-features")
def device_features():
    return FEATURES


@router.post("/device-models")
def create_model(payload: ModelCreate, db: Session = Depends(get_db)):
    if db.get(DeviceModel, payload.key):
        raise HTTPException(409, "Model key already exists")
    values = payload.model_dump()
    if payload.firmware_program_key:
        values['firmware_target'] = program_target(db, payload.firmware_program_key)
    validate_model(db, payload.device_type_id, values['firmware_target'])
    values["capabilities"] = validate_capabilities(payload.capabilities)
    model = DeviceModel(**values)
    db.add(model)
    db.commit()
    return serialize_model(db, model)


@router.patch("/device-models/{key}")
def update_model(key: str, payload: ModelUpdate, db: Session = Depends(get_db)):
    model = db.scalar(
        select(DeviceModel).where(DeviceModel.key == key).with_for_update()
    )
    if not model:
        raise HTTPException(404, "Model not found")
    values = payload.model_dump(exclude_unset=True)
    if any(value is None for field, value in values.items()
           if field not in {'capabilities', 'theme_key', 'image_key', 'firmware_program_key'}):
        raise HTTPException(422, "Model fields cannot be null")
    program_key = values.get('firmware_program_key', model.firmware_program_key)
    if 'firmware_program_key' in values and not program_key and model.firmware_program_key:
        raise HTTPException(422, 'Choose a firmware program for this product.')
    if program_key:
        target = program_target(db, program_key)
        if 'firmware_target' in values and 'firmware_program_key' not in values and target != values['firmware_target']:
            raise HTTPException(422, 'Firmware target must match the linked program.')
        values['firmware_target'] = target
    if model_in_use(db, model) and any(
        field in values and values[field] != getattr(model, field)
        for field in ("device_type_id", "hardware_version", "firmware_target")
    ):
        raise HTTPException(
            409, "Factory associations cannot change for a model in use"
        )
    validate_model(
        db,
        values.get("device_type_id", model.device_type_id),
        values.get("firmware_target", model.firmware_target),
    )
    if "capabilities" in values:
        values["capabilities"] = validate_capabilities(values["capabilities"])
    from app.services.device_features import associated_model
    from app.models.smart_device import DeviceProfile

    linked_devices = []
    for device in db.scalars(
        select(Device).order_by(Device.id).with_for_update()
    ).all():
        linked = associated_model(db, device)
        if linked is None or linked.key != model.key:
            continue
        linked_devices.append(device)
        profile = db.get(DeviceProfile, device.id)
        if profile is None:
            profile = DeviceProfile(
                device_id=device.id, device_type_id=model.device_type_id
            )
            db.add(profile)
        profile.metadata_json = {
            **(profile.metadata_json or {}),
            "model_key": model.key,
        }
    for field, value in values.items():
        setattr(model, field, value)
    pending = []
    if "capabilities" in values:
        from app.services.feature_schedule_sync import mark_pending, flush_pending

        for device in linked_devices:
            mark_pending(db, device)
            if not flush_pending(db, device):
                pending.append(device.id)
    db.commit()
    return {**serialize_model(db, model), "schedule_sync_pending": pending}


@router.delete("/device-models/{key}")
def delete_model(key: str, db: Session = Depends(get_db)):
    model = db.scalar(
        select(DeviceModel).where(DeviceModel.key == key).with_for_update()
    )
    if not model:
        raise HTTPException(404, "Model not found")
    if model_in_use(db, model):
        raise HTTPException(409, "Model is in use")
    db.delete(model)
    db.commit()
    return {"ok": True}


@router.get("/device-factory-public-key")
def factory_public_key(db: Session = Depends(get_db)):
    from app.services.device_authorization import prepare_signing_key, public_pem

    return {"public_key": public_pem(prepare_signing_key(db).public_key())}


@router.post("/device-inventory")
def generated_inventory(
    payload: InventoryCreate,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.services.device_inventory import create_inventory

    result = create_inventory(db, payload.device_type_id, payload.model_key, name=payload.name)
    if "inventory.export_secrets" not in actor._access.permissions:
        result = {
            k: v
            for k, v in result.items()
            if k not in {"device_secret", "config_header"}
        }
    return result


class UsbBoard(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mac: str = Field(pattern=r'^(?:[0-9A-Fa-f]{12}|[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})$')
    serial_number: str | None = Field(default=None, pattern=r'^LILY-[A-F0-9]{16}$')

    @property
    def board_mac(self):
        return self.mac.replace(':', '').lower()


class UsbPackageRequest(UsbBoard):
    mode: Literal['blank', 'keep', 'reset', 'replace']
    board_type: Literal['esp32_s3', 'xiao_esp32_c3', 'xiao_esp32_c6', 'esp32_c3_supermini'] = 'esp32_s3'
    chip: str = Field(max_length=80)
    flash_size: int
    model_key: str | None = Field(default=None, max_length=80)
    partition_sha256: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    resume: bool = False
    replace_flash: bool = False
    diagnostic_id: UUID | None = None
    program_key: str | None = Field(default=None, max_length=80)
    program_revision: int | None = Field(default=None, ge=1)


class UsbComplete(UsbBoard):
    mode: Literal['blank', 'keep', 'reset', 'replace']
    completion_token: str = Field(pattern=r'^[a-f0-9]{64}$')


class UsbFlashPolicy(BaseModel):
    allow_http: bool = Field(strict=True)


def allow_http_flashing(db):
    policy = db.get(AppSetting, 'usb_flash_policy')
    return policy is None or policy.value_json['allow_http']


@router.get('/usb-flash-policy', response_model=UsbFlashPolicy)
def usb_flash_policy(db: Session = Depends(get_db)):
    return {'allow_http': allow_http_flashing(db)}


@router.patch('/usb-flash-policy', response_model=UsbFlashPolicy)
def update_usb_flash_policy(payload: UsbFlashPolicy, db: Session = Depends(get_db)):
    from app.services.rbac import lock_security

    lock_security(db)
    policy = db.get(AppSetting, 'usb_flash_policy')
    if policy is None:
        policy = AppSetting(key='usb_flash_policy')
        db.add(policy)
    policy.value_json = payload.model_dump()
    db.commit()
    return payload


def require_usb_transport(request: Request, db: Session = Depends(get_db)):
    from app.services.rate_limits import is_https

    if not allow_http_flashing(db) and not is_https(request):
        raise HTTPException(403, 'USB flashing over HTTP is disabled in Settings. Open Lily over HTTPS.')


def require_usb_access(actor, *extra):
    access = actor._access
    if access.auth_method != 'portal' or not {'inventory.change', 'inventory.export_secrets', *extra}.issubset(access.permissions):
        raise HTTPException(403, 'USB flashing requires portal inventory permissions.')


def usb_device(db, actor, board):
    from app.models.device_provisioning import UsbProvisioning

    device = db.scalar(select(Device).where(Device.serial_number == board.serial_number).with_for_update())
    if not can_manage_device(db, actor, device, 'inventory.change'):
        raise HTTPException(404, 'Device not found in accessible inventory.')
    binding = db.get(UsbProvisioning, board.board_mac)
    if (binding and binding.device_id != device.id) or db.scalar(
        select(UsbProvisioning.mac).where(UsbProvisioning.device_id == device.id, UsbProvisioning.mac != board.board_mac)
    ):
        raise HTTPException(409, 'This USB board does not match the inventory identity.')
    return device, binding


@router.get('/usb-flash/models', dependencies=[Depends(require_usb_transport)])
def usb_flash_models(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_usb_access(actor)
    return [{'key': model.key, 'name': model.name, 'firmware_profile': profile,
             'firmware_program_key': model.firmware_program_key, 'firmware_target': model.firmware_target} for model, profile in db.execute(
        select(DeviceModel, FirmwareProgram.profile)
        .join(FirmwareProgram, DeviceModel.firmware_program_key == FirmwareProgram.key)
        .order_by(DeviceModel.name)
    )]


@router.get('/usb-flash/programs', dependencies=[Depends(require_usb_transport)])
def usb_flash_programs(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.firmware_programs import serialize_program
    from app.services.usb_firmware import USB_BOARDS, program_compatibility

    require_usb_access(actor)
    return [
        {**serialize_program(program), 'supported_boards': [
            board for board in USB_BOARDS if program_compatibility(program, board)
        ]}
        for program in db.scalars(select(FirmwareProgram).order_by(FirmwareProgram.name, FirmwareProgram.key))
    ]


def usb_program_matches(package, payload, model):
    if not payload.program_key:
        return
    if package.get('program_key') is None and model and model.firmware_program_key == payload.program_key:
        return  # Older staged packages lack selected-program metadata.
    if (package.get('program_key') != payload.program_key or
            package.get('program_revision') != payload.program_revision):
        raise HTTPException(409, 'Use the program and revision saved for this pending flash.')


def installed_usb_program(db, device):
    from app.models.access_control import AuditEvent
    from app.services.access_audit import USB_FLASH_ACTIONS

    latest = db.scalar(select(AuditEvent).where(
        AuditEvent.target == str(device.id), AuditEvent.result == 'success',
        AuditEvent.action.in_(USB_FLASH_ACTIONS),
        AuditEvent.details['serial_number'].as_string() == device.serial_number,
    ).order_by(AuditEvent.id.desc()).limit(1))
    return latest.details if latest else None


@router.get('/usb-flash/devices/{serial_number}', dependencies=[Depends(require_usb_transport)])
def usb_flash_device(serial_number: str, mac: str = Query(...), actor: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    from app.services.device_features import associated_model
    from app.services.usb_firmware import open_package

    require_usb_access(actor)
    try:
        board = UsbBoard(mac=mac, serial_number=serial_number)
    except ValueError:
        raise HTTPException(422, 'Invalid USB board identity.') from None
    device, binding = usb_device(db, actor, board)
    model = associated_model(db, device)
    program = program_for(db, model)

    staged = open_package(board.board_mac, binding.pending_package) if (
        binding and binding.pending_mode == 'blank' and binding.pending_package
    ) else None
    return {'serial_number': device.serial_number, 'model_key': model.key if model else None,
            'firmware_version': device.firmware_version,
            'installed': installed_usb_program(db, device),
            'firmware_profile': staged.get('firmware_profile') if staged else program.profile if program else None,
            'name': model.name if model else device.model, 'owned': device.owner_id is not None,
            'firmware_target': model.firmware_target if model else None,
            'factory_pending': staged is not None,
            **({key: staged.get(key) for key in ('board_type', 'program_key', 'program_revision', 'replace_flash')} if staged else {})}


@router.get('/usb-flash/recovery/{mac}', dependencies=[Depends(require_usb_transport)])
def usb_flash_recovery(mac: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.device_provisioning import UsbProvisioning
    from app.services.usb_firmware import open_package

    require_usb_access(actor)
    try:
        board = UsbBoard(mac=mac)
    except ValueError:
        raise HTTPException(422, 'Invalid USB board identity.') from None
    binding = db.get(UsbProvisioning, board.board_mac)
    if not binding or binding.pending_mode not in {'keep', 'reset', 'replace'} or not binding.pending_package:
        return None
    device = db.get(Device, binding.device_id)
    if not can_manage_device(db, actor, device, 'inventory.change'):
        raise HTTPException(404, 'Device not found in accessible inventory.')
    package = open_package(board.board_mac, binding.pending_package)
    return {'serial_number': device.serial_number, 'model_key': package['model_key'], 'name': device.name or device.model,
            'mode': binding.pending_mode, 'partition_sha256': package['partition_sha256'],
            'previous_partition_sha256': package.get('previous_partition_sha256'),
            'firmware_profile': package.get('firmware_profile') or package['model_key'],
            'board_type': package.get('board_type', 'esp32_s3'), 'program_key': package.get('program_key'),
            'program_revision': package.get('program_revision')}


@router.get('/usb-flash/factory/{mac}', dependencies=[Depends(require_usb_transport)])
def usb_flash_factory_status(mac: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.device_provisioning import UsbProvisioning
    from app.services.device_features import associated_model
    from app.services.usb_firmware import open_package

    require_usb_access(actor, 'inventory.create')
    try:
        board = UsbBoard(mac=mac)
    except ValueError:
        raise HTTPException(422, 'Invalid USB board identity.') from None
    binding = db.get(UsbProvisioning, board.board_mac)
    if not binding:
        return {'status': 'available'}
    device = db.get(Device, binding.device_id)
    if (not can_manage_device(db, actor, device, 'inventory.change') or device.owner_id is not None
            or device.lifecycle_status != 'INVENTORY' or binding.completed_token_hash
            or binding.pending_mode not in {None, 'blank'}):
        return {'status': 'blocked'}
    model = associated_model(db, device)
    if not model:
        return {'status': 'blocked'}
    details = {'model_key': model.key, 'name': model.name}
    if not binding.pending_package:
        return {'status': 'available', **details}
    package = open_package(board.board_mac, binding.pending_package)
    return {
        'status': 'prepared', **details, 'factory_pending': True,
        'firmware_profile': package.get('firmware_profile') or model.key,
        'board_type': package.get('board_type', 'esp32_s3'),
        'replace_flash': package.get('replace_flash', False),
        'program_key': package.get('program_key'), 'program_revision': package.get('program_revision'),
    }


@router.get('/usb-flash/build-log/{diagnostic_id}', dependencies=[Depends(require_usb_transport)])
def usb_flash_build_log(diagnostic_id: UUID, response: Response, after: int = Query(default=0, ge=0),
                        actor: User = Depends(get_current_user)):
    from app.services.usb_build_log import build_log_entries

    require_usb_access(actor)
    response.headers['Cache-Control'] = 'no-store'
    return {'entries': build_log_entries(actor.id, diagnostic_id, after)}


@router.post('/usb-flash/package', dependencies=[Depends(require_usb_transport)])
def usb_flash_package(payload: UsbPackageRequest, response: Response,
                      actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.api.device_operations import require_cleanup_complete, require_mutable
    from app.models.device_provisioning import UsbProvisioning
    from app.services.device_authorization import prepare_signing_key
    from app.services.device_features import associated_model
    from app.services.device_inventory import create_inventory
    from app.services.provisioning_archive import stored_config
    from app.services.rbac import lock_security
    from app.services.usb_build_log import begin_build_log
    from app.services.usb_firmware import USB_BOARDS, build_package, matches_board, open_package, program_compatibility, require_builder, seal_package

    require_usb_access(actor, *(['inventory.create'] if payload.mode == 'blank' else []))
    report = begin_build_log(actor.id, payload.diagnostic_id)
    report(f'USB package request received for {payload.board_type} ({payload.mode}).')
    response.headers['Cache-Control'] = 'no-store'
    target = USB_BOARDS[payload.board_type]
    if payload.chip != target.chip or payload.flash_size != target.flash_size:
        raise HTTPException(422, 'Detected chip or flash size does not match the selected board.')
    if payload.replace_flash and (payload.mode != 'blank' or payload.resume):
        raise HTTPException(422, 'Flash replacement is only available when preparing a factory package.')
    if bool(payload.program_key) != (payload.program_revision is not None):
        raise HTTPException(422, 'Select a firmware program and revision together.')
    selected_program = db.get(FirmwareProgram, payload.program_key) if payload.program_key and not payload.resume else None
    if payload.program_key and not payload.resume and (not selected_program or selected_program.revision != payload.program_revision):
        raise HTTPException(409, 'The selected program changed. Reload the program list.')
    if selected_program and not program_compatibility(selected_program, payload.board_type):
        raise HTTPException(422, 'The selected program wiring is incompatible with this board.')
    mac = payload.board_mac
    if payload.mode == 'blank':
        if payload.serial_number or payload.partition_sha256:
            raise HTTPException(422, 'Factory provisioning requires the blank board workflow.')
        if not payload.resume:
            prepare_signing_key(db)
        lock_security(db)
        binding = db.get(UsbProvisioning, mac)
        if binding:
            device = db.get(Device, binding.device_id)
            if not can_manage_device(db, actor, device, 'inventory.change'):
                raise HTTPException(404, 'Device not found in accessible inventory.')
            model = associated_model(db, device)
            if device.owner_id is not None or device.lifecycle_status != 'INVENTORY':
                raise HTTPException(409, 'This USB board is already in use. Use the existing Lily workflow.')
            if payload.model_key and (not model or model.key != payload.model_key):
                raise HTTPException(409, 'This board already has a different model assigned.')
            if payload.replace_flash and binding.completed_token_hash:
                raise HTTPException(409, 'This USB board has already been provisioned. Use the existing Lily workflow.')
            if binding.pending_package and binding.pending_mode != 'blank':
                raise HTTPException(409, 'This board has a pending update. Resume the existing Lily update.')
            if binding.pending_package:
                package = open_package(mac, binding.pending_package)
                if not matches_board(package, payload.board_type):
                    raise HTTPException(409, 'The saved factory package is for a different board type.')
                if payload.replace_flash and not package.get('replace_flash'):
                    raise HTTPException(409, 'A factory package already exists. Reconnect to resume it.')
                usb_program_matches(package, payload, model)
                db.commit()
                report('Using the saved factory package.')
                return package
            if payload.resume:
                raise HTTPException(409, 'No pending factory package exists for this board.')
        else:
            if payload.resume:
                raise HTTPException(409, 'No pending factory package exists for this board.')
            model = db.get(DeviceModel, payload.model_key) if payload.model_key else None
            default_program = program_for(db, model)
            if default_program is None:
                raise HTTPException(422, 'Choose a supported Lily model.')
            if selected_program and model.firmware_target != PROFILES[selected_program.profile].project:
                raise HTTPException(422, 'The selected program does not match the product type.')
            if not selected_program and not program_compatibility(default_program, payload.board_type):
                raise HTTPException(422, 'The selected program wiring is incompatible with this board.')
            require_builder()
            result = create_inventory(db, model.device_type_id, model.key, usb_mac=mac)
            device = db.get(Device, result['device']['id'])
    else:
        if not payload.serial_number or not payload.partition_sha256:
            raise HTTPException(422, 'An existing Lily needs its detected serial and partition layout.')
        device, binding = usb_device(db, actor, payload)
        if binding and binding.pending_package and binding.pending_mode == 'blank':
            raise HTTPException(409, 'Resume the pending factory flash for this board.')
        require_mutable(device)
        require_cleanup_complete(db, device)
        if payload.mode in {'reset', 'replace'}:
            require_usb_access(actor, 'devices.delete')
            if device.owner_id is not None or device.lifecycle_status != 'INVENTORY':
                raise HTTPException(409, 'Complete the device reset before flashing.')
        model = associated_model(db, device)
        if payload.model_key and (not model or model.key != payload.model_key):
            raise HTTPException(409, 'Firmware model does not match inventory.')
        if binding and binding.pending_package:
            if binding.pending_mode != payload.mode:
                raise HTTPException(409, 'Resume the prepared update before changing the update mode.')
            saved = open_package(mac, binding.pending_package)
            if (not model or saved['model_key'] != model.key or (saved.get('previous_partition_sha256') or saved['partition_sha256']) != payload.partition_sha256
                    or not matches_board(saved, payload.board_type)):
                raise HTTPException(409, 'The saved update does not match this model and partition layout.')
            usb_program_matches(saved, payload, model)
            report('Using the saved update package.')
            return saved
        if payload.resume:
            raise HTTPException(409, 'No pending update exists for this USB board.')
    program = (selected_program or program_for(db, model)) if model else None
    if program is None:
        raise HTTPException(422, 'Assign a firmware program to this product before flashing.')
    if selected_program and model.firmware_target != PROFILES[program.profile].project:
        raise HTTPException(422, 'The selected program does not match the product type.')
    if not program_compatibility(program, payload.board_type):
        raise HTTPException(422, 'The selected program wiring is incompatible with this board.')
    serial, key, device_id = device.serial_number, model.key, device.id
    program_key, revision = program.key, program.revision
    report(f'Using firmware program {program_key}, revision {revision}, with profile {program.profile}.')
    archived = stored_config(db, device_id)
    profile, variables, archive = program.profile, program.variables, program.archive
    db.commit()
    package = build_package(
        key, serial, archived['config_header'], factory=payload.mode in {'blank', 'replace'},
        partition_sha256=payload.partition_sha256, profile_key=profile,
        variables=variables, source_archive=archive, board_type=payload.board_type, report=report,
    )
    lock_security(db)
    current_product = db.get(DeviceModel, key, populate_existing=True)
    if not current_product:
        raise HTTPException(409, 'The product changed during the build. Try flashing again.')
    current_program_key = program_key if selected_program else current_product.firmware_program_key
    current_program = db.get(FirmwareProgram, current_program_key, populate_existing=True) if current_program_key else None
    if (not current_program or current_program.key != program_key or current_program.revision != revision
            or (selected_program and current_product.firmware_target != PROFILES[profile].project)):
        raise HTTPException(409, 'The product firmware changed during the build. Try flashing again.')
    package.update(program_key=program_key, program_revision=revision, program_name=current_program.name,
                   firmware_profile=profile, board_type=payload.board_type,
                   completion_token=secrets.token_hex(32))
    if payload.replace_flash or payload.mode == 'replace':
        package['replace_flash'] = True
    if payload.mode == 'replace':
        package['previous_partition_sha256'] = payload.partition_sha256
    if payload.mode == 'blank':
        binding = db.get(UsbProvisioning, mac)
        device = db.get(Device, device_id)
        current_model = associated_model(db, device) if device else None
        if (not binding or binding.device_id != device_id or not current_model or current_model.key != key
                or device.owner_id is not None or device.lifecycle_status != 'INVENTORY'
                or (payload.replace_flash and binding.completed_token_hash)):
            raise HTTPException(409, 'The pending factory device changed during the build.')
        if binding.pending_package:
            if binding.pending_mode != 'blank':
                raise HTTPException(409, 'This board has a pending update. Resume the existing Lily update.')
            saved = open_package(mac, binding.pending_package)
            if payload.replace_flash and not saved.get('replace_flash'):
                raise HTTPException(409, 'A factory package already exists. Reconnect to resume it.')
            if not matches_board(saved, payload.board_type):
                raise HTTPException(409, 'The saved factory package is for a different board type.')
            usb_program_matches(saved, payload, current_model)
            db.commit()
            return saved
        binding.pending_package = seal_package(mac, package)
        binding.pending_mode = 'blank'
        db.commit()
    else:
        current, binding = usb_device(db, actor, payload)
        require_mutable(current)
        require_cleanup_complete(db, current)
        current_model = associated_model(db, current)
        if not current_model or current_model.key != key or (payload.mode in {'reset', 'replace'} and (current.owner_id is not None or current.lifecycle_status != 'INVENTORY')):
            raise HTTPException(409, 'The inventory device changed during the firmware build.')
        if binding and binding.pending_package:
            raise HTTPException(409, 'A different request prepared this board. Reconnect to resume it.')
        if not binding:
            binding = UsbProvisioning(mac=mac, device_id=device_id)
            db.add(binding)
        binding.pending_package = seal_package(mac, package)
        binding.pending_mode = payload.mode
        db.commit()
    report('Firmware package staged and ready for USB verification.')
    return package


@router.post('/usb-flash/reset', dependencies=[Depends(require_usb_transport)])
def usb_flash_reset(payload: UsbBoard, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.api.device_operations import require_cleanup_complete, request_device_reset

    require_usb_access(actor, 'devices.delete')
    device, binding = usb_device(db, actor, payload)
    if binding and binding.pending_package:
        raise HTTPException(409, 'Finish the pending flash before resetting this device.')
    if device.owner_id is None and device.lifecycle_status == 'INVENTORY':
        require_cleanup_complete(db, device)
        operation = db.scalar(select(DeviceOperation).where(
            DeviceOperation.device_id == device.id, DeviceOperation.status == 'completed'
        ).order_by(DeviceOperation.completed_at.desc()).limit(1))
        if operation:
            return {'status': 'completed', 'operation_id': operation.id}
        raise HTTPException(409, 'This device is already unpaired. Use Keep identity and settings to update it.')
    return request_device_reset(db, device, actor)


@router.post('/usb-flash/complete', dependencies=[Depends(require_usb_transport)])
def usb_flash_complete(payload: UsbComplete, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.access_audit import audit
    from app.services.rbac import lock_security
    from app.services.usb_firmware import open_package

    permission = {'blank': ('inventory.create',), 'reset': ('devices.delete',), 'replace': ('devices.delete',), 'keep': ()}[payload.mode]
    require_usb_access(actor, *permission)
    lock_security(db)
    device, binding = usb_device(db, actor, payload)
    token_hash = hashlib.sha256(f'{payload.mode}:{payload.completion_token}'.encode()).hexdigest()
    if binding and not binding.pending_package and secrets.compare_digest(binding.completed_token_hash or '', token_hash):
        db.commit()
        return {'status': 'completed'}
    if not binding or not binding.pending_package or binding.pending_mode != payload.mode:
        raise HTTPException(409, 'No matching flash is registered for this USB board.')
    package = open_package(payload.board_mac, binding.pending_package)
    if not secrets.compare_digest(package['completion_token'], payload.completion_token):
        raise HTTPException(409, 'This confirmation belongs to a different flash attempt.')
    binding.pending_package = None
    binding.pending_mode = None
    binding.completed_token_hash = token_hash
    board_mac = ':'.join(payload.board_mac[i:i + 2] for i in range(0, 12, 2))
    program_fields = ('program_key', 'program_name', 'program_revision', 'firmware_profile')
    previous = installed_usb_program(db, device)
    current = {key: package.get(key) for key in program_fields}
    audit(db, actor.id, 'inventory.usb_flash.' + payload.mode, device.id, details={
        **current,
        'board_mac': board_mac,
        'board_type': package.get('board_type', 'esp32_s3'),
        'serial_number': device.serial_number,
        'erase_flash': bool(package.get('replace_flash')),
        'object_type': 'USB board',
        'action_type': 'Flash',
        'before': {key: previous.get(key) for key in program_fields} if previous else None,
        'after': current,
    })
    db.commit()
    return {'status': 'completed'}


@router.get("/mobile-session-policy")
def session_policy(db: Session = Depends(get_db)):
    from app.services.mobile_sessions import months_policy

    return {"months": months_policy(db)}


@router.patch("/mobile-session-policy")
def update_session_policy(payload: SessionPolicy, db: Session = Depends(get_db)):
    from app.models.device_lifecycle import AppSetting

    row = db.get(AppSetting, "mobile_session_months")
    if row is None:
        row = AppSetting(key="mobile_session_months", value_json={})
        db.add(row)
    row.value_json = {"months": payload.months}
    db.commit()
    return row.value_json


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    return {
        "users": db.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(False), User.id.not_in(select(ServicePrincipal.user_id)))),
        "devices_total": db.scalar(select(func.count()).select_from(Device)),
        "devices_online": db.scalar(
            select(func.count()).select_from(Device).where(Device.is_online == True)
        ),
        "devices_inventory": db.scalar(
            select(func.count()).select_from(Device).where(Device.owner_id == None)
        ),
        "music_tracks": db.scalar(select(func.count()).select_from(Music)),
        "homes": db.scalar(select(func.count()).select_from(Home)),
        "rooms": db.scalar(select(func.count()).select_from(Room)),
        "device_types": db.scalar(select(func.count()).select_from(DeviceType)),
        "telemetry_points": db.scalar(
            select(func.count()).select_from(DeviceTelemetry)
        ),
    }


@router.get("/users")
def users(db: Session = Depends(get_db)):
    from app.models.access_control import ServicePrincipal
    rows = db.scalars(select(User).where(User.is_admin.is_(False), User.id.not_in(select(ServicePrincipal.user_id))).order_by(User.created_at.desc())).all()
    return [
        {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "active": user.is_active,
            "admin": user.is_admin,
            "created_at": user.created_at,
        }
        for user in rows
    ]


@router.patch("/users/{user_id}/active")
def set_user_active(
    user_id: int,
    payload: ActiveUpdate,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.models.access_control import ServicePrincipal
    from app.services.rbac import lock_security, revoke_principal_sessions
    from app.services.access_audit import audit
    lock_security(db)
    target = db.get(User, user_id)
    if not target or target.is_admin or db.get(ServicePrincipal, user_id):
        raise HTTPException(404, "User not found")
    target.is_active = payload.active
    revoke_principal_sessions(db, user_id)
    audit(db, actor.id, "users.change", user_id)
    db.commit()
    return {"ok": True}


@router.get("/homes")
def homes(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Home).order_by(Home.created_at.desc())).all()
    result = []
    for home in rows:
        if not can_access_home(actor, home):
            continue
        owner = db.get(User, home.owner_id)
        room_count = (
            db.scalar(
                select(func.count()).select_from(Room).where(Room.home_id == home.id)
            )
            or 0
        )
        from app.models.smart_device import DeviceProfile

        device_count = (
            db.scalar(
                select(func.count())
                .select_from(DeviceProfile)
                .where(DeviceProfile.home_id == home.id)
            )
            or 0
        )
        result.append(
            {
                "id": home.id,
                "name": home.name,
                "timezone": home.timezone,
                "owner_id": home.owner_id,
                "owner_email": owner.email if owner else None,
                "rooms": room_count,
                "devices": device_count,
                "created_at": home.created_at,
            }
        )
    return result


@router.get("/device-inventory/{device_id}/credentials")
def inventory_credentials(
    device_id: int,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not can_manage_device(
        db, actor, db.get(Device, device_id), "inventory.export_secrets"
    ):
        raise HTTPException(404, "Device not found")
    from app.services.provisioning_archive import stored_config
    from fastapi.responses import JSONResponse

    data = stored_config(db, device_id)
    return JSONResponse(
        {
            "serial_number": data["serial_number"],
            "device_secret": data["device_secret"],
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/device-inventory/{device_id}/config")
def inventory_config(
    device_id: int,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not can_manage_device(
        db, actor, db.get(Device, device_id), "inventory.export_secrets"
    ):
        raise HTTPException(404, "Device not found")
    from app.services.provisioning_archive import stored_config
    from fastapi.responses import Response

    data = stored_config(db, device_id)
    return Response(
        data["config_header"],
        media_type="text/plain",
        headers={
            "Content-Disposition": 'attachment; filename="' + data["filename"] + '"',
            "Cache-Control": "no-store",
        },
    )


EXPORT_FIELDS = [
    "id",
    "serial_number",
    "name",
    "model",
    "hardware_version",
    "status",
    "owner_id",
    "device_type",
    "home_id",
    "room_id",
    "firmware_version",
    "online",
    "last_seen",
    "last_connected_at",
    "last_disconnected_at",
    "activated_at",
    "created_at",
    "wifi_rssi",
    "free_heap",
    "free_storage",
    "light_enabled",
    "brightness",
    "color_r",
    "color_g",
    "color_b",
    "audio_loaded",
    "audio_playing",
    "volume",
]


@router.get("/devices/export.csv")
def export_devices(
    fields: str | None = None,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    import csv, io
    from app.api.devices import serialize_device
    from app.services.provisioning_archive import stored_config
    from fastapi.responses import Response

    columns = fields.split(",") if fields is not None else EXPORT_FIELDS
    if (
        not columns
        or len(columns) != len(set(columns))
        or any(c not in EXPORT_FIELDS + ["device_secret"] for c in columns)
    ):
        raise HTTPException(422, "Select valid, distinct export fields.")
    if (
        "device_secret" in columns
        and "inventory.export_secrets" not in actor._access.permissions
    ):
        raise HTTPException(403, "Secret export permission required")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    for d in db.scalars(select(Device).order_by(Device.id)):
        if not can_manage_device(db, actor, d):
            continue
        data = serialize_device(d, db)
        row = {c: getattr(d, c, None) for c in EXPORT_FIELDS}
        row.update(
            status=data["status"],
            online=data["online"],
            device_type=data["smart_home"]["device_type_name"],
            home_id=data["smart_home"]["home_id"],
            room_id=data["smart_home"]["room_id"],
            light_enabled=d.light_on,
        )
        if "device_secret" in columns:
            try:
                row["device_secret"] = stored_config(db, d.id)["device_secret"]
            except HTTPException as error:
                if error.status_code != 409:
                    raise
                row["device_secret"] = ""
        values = []
        for c in columns:
            value = row.get(c)
            if isinstance(value, str) and value.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                value = "'" + value
            values.append(value)
        writer.writerow(values)
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="lily-devices.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/device-inventory/{device_id}/resync")
def resync_device(
    device_id: int,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.api.device_operations import (
        locked_device,
        require_mutable,
        device_generation,
    )
    from app.api.schedules import sync_device_schedule
    from app.services.mqtt_service import mqtt_service

    device = locked_device(db, device_id=device_id)
    if not can_manage_device(db, actor, device, "inventory.change"):
        raise HTTPException(404, "Device not found")
    require_mutable(device)
    if not device.is_online:
        raise HTTPException(409, "Device is offline. Reconnect it before resyncing.")
    if not sync_device_schedule(db, device):
        raise HTTPException(503, "Broker unavailable. Schedules were not resent.")
    sent = mqtt_service.publish_command(
        device.serial_number,
        {"type": "status_request"},
        generation=device_generation(db, device),
    )
    if not sent:
        raise HTTPException(503, "Broker unavailable. Resync was not sent.")
    db.commit()
    return {
        "ok": True,
        "detail": "State refresh requested and schedules resent. Credentials unchanged.",
    }


@router.get("/inventory")
def inventory_list(db: Session = Depends(get_db)):
    from app.api.devices import serialize_device

    return [
        serialize_device(d, db)
        for d in db.scalars(
            select(Device).where(Device.owner_id.is_(None)).order_by(Device.id)
        )
    ]
