from app.models.access_control import AuditEvent


USB_FLASH_ACTIONS = tuple(f'inventory.usb_flash.{mode}' for mode in ('blank', 'keep', 'reset', 'replace'))


def audit(db, actor_id, action, target, result="success", *, details=None):
    from app.services.audit_capture import active_audit

    context = active_audit.get()
    details = dict(details or {})
    if context is not None and context.actor_id == actor_id and context.username:
        details.setdefault('username', context.username)
    db.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            target=str(target)[:160],
            result=result,
            details=details,
        )
    )


def audit_command(db, actor_id, device, command, delivered, *, before=None, requested=None):
    audit(db, actor_id, 'devices.command', device.id, 'success' if delivered else 'failed', details={
        'action_type': 'Command',
        'object_type': 'Device',
        'affected_objects': f'{device.id} · {device.serial_number}',
        'before': before,
        'after': {'requested': requested} if requested is not None else None,
        'description': command + (' sent to broker' if delivered else ' could not be sent to broker'),
    })
