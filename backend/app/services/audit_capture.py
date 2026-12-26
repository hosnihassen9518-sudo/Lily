"""Capture request actions and allowlisted state changes for the audit journal."""

from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, time
from logging import getLogger
import re

from sqlalchemy import and_, event, inspect, select
from sqlalchemy.orm import Session

from app.models.access_control import AuditEvent
from app.services.access_audit import audit
from app.services.firmware_programs import PROFILES


logger = getLogger(__name__)
active_audit = ContextVar('lily_audit', default=None)

# Explicit allowlist. Newly added columns, token hashes and binary files are
# excluded until reviewed. JSON columns have their own field allowlists below.
OBJECTS = {
    'users': ('User', 'email first_name last_name is_active is_admin'),
    'devices': ('Device', 'serial_number name model hardware_version firmware_version lifecycle_status owner_id light_on brightness color_r color_g color_b audio_loaded audio_playing volume'),
    'device_models': ('Product', 'name device_type_id hardware_version firmware_target firmware_program_key capabilities theme_key image_key print_design_filename'),
    'device_types': ('Device type', 'key name description'),
    'device_type_capabilities': ('Device type capability', 'device_type_id capability'),
    'device_profiles': ('Device profile', 'device_type_id home_id room_id metadata_json'),
    'device_states': ('Device state', 'state'),
    'homes': ('Home', 'owner_id name timezone'),
    'rooms': ('Room', 'home_id name icon'),
    'schedules': ('Schedule', 'device_id user_id name time_of_day days_of_week action enabled'),
    'music': ('Music', 'owner_id title description filesize enabled'),
    'firmware_programs': ('Firmware program', 'name description profile revision source_files variables'),
    'app_settings': ('Setting', 'value_json'),
    'access_roles': ('Role', 'name audience predefined permissions revision'),
    'access_role_assignments': ('Role assignment', 'user_id role_key'),
    'access_grant_ceilings': ('Delegation', 'permissions'),
    'access_service_principals': ('Service account', 'issuer_id name'),
    'access_api_credentials': ('API credential', 'user_id name expires_at revoked_at rate_limit'),
    'access_sessions': ('Session', 'user_id auth_method revoked_at'),
    'mobile_sessions': ('Mobile session', 'user_id revoked_at'),
    'device_telemetry': ('Device telemetry', 'device_id metric recorded_at'),
    'device_identities': ('Device identity', 'generation protocol_version'),
    'device_operations': ('Device operation', 'device_id kind status completed_at broker_cleanup_pending'),
    'usb_provisioning': ('USB board', 'device_id pending_mode'),
}

JSON_FIELDS = {
    'metadata_json': {'model_key'},
    'variables': {key for profile in PROFILES.values() for key in profile.variables},
    'state': {'power', 'light', 'light_on', 'brightness', 'rgb', 'color', 'r', 'g', 'b', 'volume', 'audio', 'current_track_title', 'audio_playing', 'audio_loaded', 'playing', 'enabled'},
    'action': {'type', 'power', 'light', 'light_on', 'brightness', 'rgb', 'color', 'r', 'g', 'b', 'volume', 'audio', 'enabled', 'track_id', 'action', 'value'},
    'value_json': {'allow_http', 'months', 'login_ip', 'login_account', 'public_auth', 'exchange_ip',
                   'exchange_credential', 'session', 'api_principal', 'sensitive', 'light_controls'},
}
METHOD_TYPES = {'GET': 'Read', 'HEAD': 'Read', 'POST': 'Execute', 'PATCH': 'Update', 'PUT': 'Update', 'DELETE': 'Delete'}
ROUTE_OBJECTS = {
    'auth': 'Session', 'api': 'API credential', 'users': 'User', 'administrators': 'User',
    'devices': 'Device', 'device-types': 'Device type', 'device-models': 'Product',
    'homes': 'Home', 'rooms': 'Room', 'schedules': 'Schedule', 'music': 'Music',
    'roles': 'Role', 'api-roles': 'Role', 'firmware-programs': 'Firmware program',
    'usb-flash': 'USB board', 'audit': 'Audit log', 'widgets': 'Widget',
    'rate-limits': 'Setting', 'mobile-session-policy': 'Setting', 'sessions': 'Session',
}
IDENTIFIERS = {'id', 'key', 'mac', 'identifier', 'serial_number', 'device_id', 'home_id', 'room_id',
               'schedule_id', 'user_id', 'model_key', 'operation_id', 'track_id', 'session_id', 'role_key', 'music_id'}


@dataclass
class RequestAudit:
    request: object
    actor_id: int | None = None
    username: str | None = None
    bind: object = None
    committed: bool = False
    recorded_denial: bool = False

    @property
    def route(self):
        return getattr(self.request.scope.get('route'), 'path', None)

    @property
    def description(self):
        endpoint = self.request.scope.get('endpoint')
        if endpoint:
            return endpoint.__name__.replace('_', ' ').capitalize()
        return 'Platform request'

    @property
    def object_type(self):
        parts = (part for part in self.route.split('/')[3:] if part not in {'admin', 'access'})
        collection = next(parts, 'platform')
        return ROUTE_OBJECTS.get(collection, collection.replace('-', ' ').title())

    def identify(self, db, actor=None, username=None):
        self.bind = db.get_bind()
        if actor is not None:
            self.actor_id, self.username = actor.id, actor.email
        elif username:
            self.username = username


def _safe_value(value, key):
    if isinstance(value, dict):
        return {name: _safe_value(item, key) for name, item in value.items() if name in JSON_FIELDS.get(key, set())}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item, key) for item in value[:256]]
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, str):
        return value[:1024]
    return value if value is None or isinstance(value, (int, float, bool)) else None


def _fields(mapper):
    return [mapper.local_table.c[key] for key in OBJECTS[mapper.local_table.name][1].split()]


def _fetch(connection, mapper, identity, *, lock=False):
    fields = _fields(mapper)
    criteria = and_(*(column == value for column, value in zip(mapper.primary_key, identity)))
    statement = select(*fields).where(criteria)
    row = connection.execute(statement.with_for_update() if lock else statement).mappings().one_or_none()
    return {key: _safe_value(value, key) for key, value in row.items()} if row is not None else None


def _change_row(context, mapper, identity, before, after):
    if before == after:
        return None
    kind = 'Create' if before is None else 'Delete' if after is None else 'Update'
    table = mapper.local_table.name
    target = '/'.join(str(value) for value in identity)[:160]
    return {
        'actor_id': context.actor_id,
        'action': f'{table}.{kind.lower()}',
        'target': target,
        'result': 'success',
        'details': {
            'username': context.username,
            'object_type': OBJECTS[table][0],
            'action_type': kind,
            'description': context.description,
            'before': before,
            'after': after,
        },
    }


def _write_rows(session, context, rows):
    if rows:
        session.connection().execute(AuditEvent.__table__.insert(), rows)
        session.info['audit_pending'] = context


@event.listens_for(Session, 'before_flush')
def collect_changes(session, flush_context, instances):
    context = active_audit.get()
    if context is None:
        return
    changes = []
    for obj in (*session.new, *session.dirty, *session.deleted):
        if isinstance(obj, AuditEvent) and obj in session.new:
            session.info['audit_pending'] = context
            continue
        state = inspect(obj)
        mapper = state.mapper
        if mapper.local_table.name not in OBJECTS:
            continue
        if obj in session.new and mapper.local_table.name in {'access_sessions', 'mobile_sessions'}:
            continue
        deleted = obj in session.deleted
        if state.persistent and not deleted and not any(
            state.attrs[field.key].history.has_changes() for field in _fields(mapper)
        ):
            continue
        before = _fetch(session.connection(), mapper, state.identity, lock=True) if state.identity else None
        changes.append((state, deleted, before))
    session.info['audit_flush'] = changes


@event.listens_for(Session, 'after_flush_postexec')
def write_changes(session, flush_context):
    context = active_audit.get()
    changes = session.info.pop('audit_flush', ())
    if context is None:
        return
    rows = []
    for state, deleted, before in changes:
        if state.identity:
            after = None if deleted else _fetch(session.connection(), state.mapper, state.identity)
            row = _change_row(context, state.mapper, state.identity, before, after)
            if row:
                rows.append(row)
    _write_rows(session, context, rows)


@event.listens_for(Session, 'do_orm_execute', retval=True)
def write_bulk_changes(execution):
    context = active_audit.get()
    mapper = execution.bind_mapper
    if (context is None or mapper is None or mapper.local_table.name not in OBJECTS
            or not (execution.is_update or execution.is_delete) or isinstance(execution.parameters, list)):
        return None
    connection = execution.session.connection()
    fields = _fields(mapper)
    statement = select(*mapper.primary_key, *fields).with_for_update()
    if execution.statement.whereclause is not None:
        statement = statement.where(execution.statement.whereclause)
    selected = connection.execute(statement, execution.parameters or {})
    before = [
        (tuple(row[:len(mapper.primary_key)]),
         {field.key: _safe_value(value, field.key) for field, value in zip(fields, row[len(mapper.primary_key):])})
        for row in selected
    ]
    result = execution.invoke_statement()
    rows = []
    for identity, old in before:
        after = None if execution.is_delete else _fetch(connection, mapper, identity)
        row = _change_row(context, mapper, identity, old, after)
        if row:
            rows.append(row)
    _write_rows(execution.session, context, rows)
    return result


@event.listens_for(Session, 'after_commit')
def mark_recorded(session):
    if not session.in_nested_transaction():
        context = session.info.pop('audit_pending', None)
        if context is not None:
            context.committed = True


@event.listens_for(Session, 'after_soft_rollback')
def discard_changes(session, previous_transaction):
    session.info.pop('audit_flush', None)
    if previous_transaction.parent is None:
        session.info.pop('audit_pending', None)


async def capture_request(request, call_next):
    if not request.url.path.startswith('/api/v1/') or request.method == 'OPTIONS':
        return await call_next(request)
    context = RequestAudit(request)
    reset = active_audit.set(context)
    response = None
    try:
        response = await call_next(request)
        return response
    finally:
        try:
            status = response.status_code if response is not None else 500
            if context.bind is not None and context.route and (not context.committed or (status >= 400 and not context.recorded_denial)):
                db = getattr(request.state, 'access_db', None)
                if db is not None and status >= 400:
                    db.rollback()
                params = [
                    str(value) for key, value in request.path_params.items()
                    if key in IDENTIFIERS and re.fullmatch(r'[\w.:-]{1,120}', str(value))
                ]
                with Session(bind=context.bind) as journal:
                    audit(
                        journal, context.actor_id, request.method + ' ' + context.route, ':'.join(params),
                        'success' if status < 400 else 'denied' if status < 500 else 'failed',
                        details={
                            'username': context.username,
                            'action_type': (
                                'Login' if context.route.endswith('/login') else 'Logout' if context.route.endswith('/logout')
                                else METHOD_TYPES.get(request.method, 'Execute')
                            ),
                            'object_type': context.object_type,
                            'affected_objects': ':'.join(params) or context.route,
                            'description': f'{context.description} (HTTP {status})',
                        },
                    )
                    journal.commit()
        except Exception:
            logger.exception('Could not write platform audit event')
        finally:
            active_audit.reset(reset)
