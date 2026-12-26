"""Shared filters and presentation for the audit table and its CSV export."""

import csv
from datetime import datetime, timezone
from io import StringIO
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import String, case, cast, func, or_, select

from app.models.access_control import AuditEvent
from app.models.user import User
from app.services.access_audit import USB_FLASH_ACTIONS


class AuditFilters(BaseModel):
    category: Literal['usb'] | None = None
    affected_objects: str | None = Field(default=None, max_length=160)
    object_type: str | None = Field(default=None, max_length=100)
    action_type: str | None = Field(default=None, max_length=100)
    username: str | None = Field(default=None, max_length=320)
    description: str | None = Field(default=None, max_length=240)
    before: str | None = Field(default=None, max_length=240)
    after: str | None = Field(default=None, max_length=240)
    result: str | None = Field(default=None, max_length=16)
    from_time: datetime | None = None
    to_time: datetime | None = None


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def audit_query(filters):
    details = AuditEvent.details
    action = AuditEvent.action
    is_usb = action.in_(USB_FLASH_ACTIONS)
    username = func.coalesce(details['username'].as_string(), User.email, cast(AuditEvent.actor_id, String), 'System')
    object_type = func.coalesce(
        details['object_type'].as_string(),
        case(
            (is_usb, 'USB board'),
            (or_(action.startswith('auth.'), action.startswith('sessions.'), action.contains('/auth/')), 'Session'),
            (or_(action.startswith('users.'), action.contains('/users')), 'User'),
            (or_(action.contains('_roles.'), action.startswith('roles.')), 'Role'),
            (or_(action.startswith('devices.'), action.contains('/devices')), 'Device'),
            (or_(action.startswith('firmware.'), action.contains('/firmware-programs')), 'Firmware program'),
            (or_(action.startswith('settings.'), action.contains('/rate-limits')), 'Setting'),
            else_='Platform',
        ),
    )
    action_type = func.coalesce(
        details['action_type'].as_string(),
        case(
            (is_usb, 'Flash'),
            (or_(action.endswith('.login'), action.endswith('/login')), 'Login'),
            (or_(action.endswith('.logout'), action.endswith('/logout')), 'Logout'),
            (or_(action.endswith('.create'), action.endswith('.publish')), 'Create'),
            (or_(action.endswith('.change'), action.startswith('PATCH '), action.startswith('PUT ')), 'Update'),
            (or_(action.endswith('.delete'), action.startswith('DELETE ')), 'Delete'),
            (or_(action.startswith('GET '), action.startswith('HEAD ')), 'Read'),
            else_='Execute',
        ),
    )
    affected = func.coalesce(details['affected_objects'].as_string(), AuditEvent.target)
    description = func.coalesce(
        details['description'].as_string(),
        case((action == 'inventory.usb_flash.blank', 'Install factory firmware'),
             (action == 'inventory.usb_flash.keep', 'Deploy firmware and keep settings'),
             (action == 'inventory.usb_flash.reset', 'Reset and deploy firmware'),
             (action == 'inventory.usb_flash.replace', 'Erase and replace firmware'),
             else_=action),
    )
    statement = select(AuditEvent, username, object_type, action_type, affected, description).outerjoin(
        User, User.id == AuditEvent.actor_id,
    )
    if filters.category == 'usb':
        statement = statement.where(is_usb)
    if filters.from_time and filters.to_time and utc(filters.from_time) > utc(filters.to_time):
        raise HTTPException(422, 'Start time must be earlier than end time.')
    if filters.from_time:
        statement = statement.where(AuditEvent.created_at >= utc(filters.from_time))
    if filters.to_time:
        statement = statement.where(AuditEvent.created_at <= utc(filters.to_time))
    for value, field in (
        (filters.username, username),
        (filters.object_type, object_type),
        (filters.action_type, action_type),
        (filters.description, description),
        (filters.before, cast(details['before'], String)),
        (filters.after, cast(details['after'], String)),
        (filters.result, AuditEvent.result),
    ):
        if value and value.strip():
            statement = statement.where(field.icontains(value.strip(), autoescape=True))
    if filters.affected_objects and filters.affected_objects.strip():
        term = filters.affected_objects.strip()
        statement = statement.where(or_(
            affected.icontains(term, autoescape=True),
            details['board_mac'].as_string().icontains(term, autoescape=True),
            details['serial_number'].as_string().icontains(term, autoescape=True),
            details['board_type'].as_string().icontains(term, autoescape=True),
        ))
    return statement.order_by(AuditEvent.id.desc())


def audit_row(row):
    event, username, object_type, action_type, affected, description = row
    details = event.details or {}
    return {
        'id': event.id,
        'actor_id': event.actor_id,
        'actor_email': None if username == 'System' or username.isdecimal() else username,
        'username': username,
        'action': event.action,
        'action_type': action_type,
        'object_type': object_type,
        'target': event.target,
        'affected_objects': affected,
        'description': description,
        'before': details.get('before'),
        'after': details.get('after'),
        'result': event.result,
        'created_at': utc(event.created_at),
        'details': details if event.action in USB_FLASH_ACTIONS else {},
    }


def csv_cell(value):
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    text = str(value)
    if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')):
        return "'" + text
    return text


def audit_csv(rows):
    columns = (
        ('Time (UTC)', 'created_at'), ('Username', 'username'), ('Type of action', 'action_type'),
        ('Type of object', 'object_type'), ('Affected objects', 'affected_objects'),
        ('Before', 'before'), ('After', 'after'), ('Description', 'description'), ('Result', 'result'),
    )
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow([header for header, _ in columns])
    yield output.getvalue()
    for row in rows:
        record = audit_row(row)
        if record['details']:
            metadata = record['details']
            board = [record['affected_objects'], metadata.get('serial_number'), metadata.get('board_mac'), metadata.get('board_type')]
            record['affected_objects'] = ' · '.join(part for part in board if part)
            if record['after'] is None:
                record['after'] = {key: metadata[key] for key in ('program_key', 'program_name', 'program_revision') if key in metadata} or None
        output.seek(0)
        output.truncate()
        writer.writerow([csv_cell(record[key]) for _, key in columns])
        yield output.getvalue()
