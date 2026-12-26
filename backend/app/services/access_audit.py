from app.models.access_control import AuditEvent


USB_FLASH_ACTIONS = tuple(f'inventory.usb_flash.{mode}' for mode in ('blank', 'keep', 'reset', 'replace'))


def audit(db, actor_id, action, target, result="success", *, details=None):
    # Deliberately no arbitrary request payloads; only identifiers and action names.
    db.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            target=str(target)[:160],
            result=result,
            details=details or {},
        )
    )
