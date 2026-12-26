import csv
from datetime import datetime, timedelta, timezone
from io import StringIO

from sqlalchemy import select

from app.core.security import hash_password
from app.models.access_control import AuditEvent
from app.models.user import User


AUDIT = '/api/v1/access/audit'


def test_sign_in_attempts_and_server_sign_out_share_the_journal(client, db, admin, owner):
    email = 'journal-operator@example.org'
    password = 'private-test-password'
    user = User(email=email, password_hash=hash_password(password), is_admin=True)
    db.add(user)
    db.commit()

    credentials = {'email': email, 'password': password}
    denied = client.post('/api/v1/auth/login', json={**credentials, 'password': 'wrong-password'})
    assert denied.status_code == 401
    login = client.post('/api/v1/auth/login', json=credentials)
    assert login.status_code == 200
    token = login.json()['access_token']
    headers = {'Authorization': f'Bearer {token}'}
    assert client.post('/api/v1/auth/logout', headers=headers).status_code == 200
    assert client.get('/api/v1/auth/me', headers=headers).status_code == 401

    logins = client.get(AUDIT, headers=admin, params={'username': email, 'action_type': 'Login'}).json()
    assert [event['result'] for event in logins] == ['success', 'denied']
    assert all(event['object_type'] == 'Session' for event in logins)
    assert logins[0]['after'] == {'session': 'active', 'channel': 'portal'}
    assert logins[1]['actor_id'] is None
    logout = client.get(AUDIT, headers=admin, params={'username': email, 'action_type': 'Logout'}).json()
    assert len(logout) == 1
    assert logout[0]['after'] == {'session': 'revoked'}
    serialized = str(logins + logout)
    assert password not in serialized and 'wrong-password' not in serialized and token not in serialized
    assert client.get(f'{AUDIT}/export.csv', headers=owner[1]).status_code == 403


def test_audit_filters_and_csv_share_safe_before_and_after_fields(client, db, admin):
    url = '/api/v1/admin/usb-flash-policy'
    assert client.patch(url, headers=admin, json={'allow_http': True}).status_code == 200
    assert client.patch(url, headers=admin, json={'allow_http': False}).status_code == 200
    filters = {
        'action_type': 'UPDATE', 'object_type': 'setting', 'affected_objects': 'usb_flash_policy',
        'description': 'update usb flash policy', 'username': 'admin', 'before': 'true', 'after': 'false',
        'result': 'success', 'from_time': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
        'to_time': (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    }
    response = client.get(AUDIT, params=filters, headers=admin)
    assert response.status_code == 200
    [result] = response.json()
    assert result['before'] == {'value_json': {'allow_http': True}}
    assert result['after'] == {'value_json': {'allow_http': False}}
    assert result['created_at'].endswith(('Z', '+00:00'))

    export = client.get(f'{AUDIT}/export.csv', headers=admin, params={**filters, 'limit': 1})
    assert export.status_code == 200
    assert 'attachment' in export.headers['content-disposition']
    [row] = list(csv.DictReader(StringIO(export.text)))
    assert row['Affected objects'] == 'usb_flash_policy'
    assert '"allow_http": true' in row['Before']
    assert '"allow_http": false' in row['After']

    db.add_all([
        AuditEvent(action='test.formula', target='  =2+2', result='success', details={'description': '+not-a-formula'}),
        AuditEvent(action='test.formula', target='second', result='success', details={'description': '+not-a-formula'}),
    ])
    db.commit()
    formula_filters = {'description': '+not-a-formula', 'limit': 1}
    [newest] = client.get(AUDIT, params=formula_filters, headers=admin).json()
    [older] = client.get(AUDIT, params={**formula_filters, 'before_id': newest['id']}, headers=admin).json()
    assert newest['target'] == 'second' and older['target'] == '  =2+2'
    export = client.get(f'{AUDIT}/export.csv', headers=admin, params=formula_filters)
    rows = list(csv.DictReader(StringIO(export.text)))
    assert len(rows) == 2
    assert rows[-1]['Affected objects'] == "'  =2+2"
    assert rows[-1]['Description'] == "'+not-a-formula"


def test_public_mobile_sessions_and_authenticated_reads_are_audited(client, db, admin):
    credentials = {'email': 'journal-mobile@example.org', 'password': 'private-mobile-password'}
    registration = client.post('/api/v1/auth/mobile/register', json=credentials)
    assert registration.status_code == 200
    login = client.post('/api/v1/auth/mobile/login', json=credentials)
    assert login.status_code == 200
    session = login.json()
    mobile_headers = {'Authorization': f"Bearer {session['access_token']}"}
    assert client.get('/api/v1/auth/me', headers=mobile_headers).status_code == 200
    assert client.post('/api/v1/auth/mobile/logout', json={'refresh_token': session['refresh_token']}).status_code == 200
    assert client.get('/api/v1/auth/me', headers=mobile_headers).status_code == 401
    events = client.get(AUDIT, headers=admin, params={'username': credentials['email']}).json()
    assert {'Login', 'Logout', 'Read', 'Register'}.issubset({event['action_type'] for event in events})
    assert session['refresh_token'] not in str(events)
    assert not db.scalars(select(AuditEvent).where(AuditEvent.target == session['refresh_token'])).first()
