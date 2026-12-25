"""Short-lived, administrator-owned messages for USB firmware builds."""

from collections import deque
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

_MAX_LOGS = 64
_MAX_ENTRIES = 80
_TTL_SECONDS = 20 * 60
_logs = {}
_lock = Lock()


def begin_build_log(actor_id, diagnostic_id):
    if diagnostic_id is None:
        return lambda message: None

    key = (actor_id, diagnostic_id)
    now = monotonic()
    with _lock:
        for expired in [item for item, (started, _) in _logs.items() if now - started > _TTL_SECONDS]:
            del _logs[expired]
        # Refresh this key without extending the life of earlier callbacks for it.
        _logs.pop(key, None)
        if len(_logs) >= _MAX_LOGS:
            del _logs[next(iter(_logs))]
        entries = deque(maxlen=_MAX_ENTRIES)
        _logs[key] = (now, entries)

    def report(message):
        with _lock:
            index = entries[-1]['index'] + 1 if entries else 1
            entries.append({'index': index, 'message': message, 'timestamp': datetime.now(timezone.utc).isoformat()})

    return report


def build_log_entries(actor_id, diagnostic_id, after):
    with _lock:
        record = _logs.get((actor_id, diagnostic_id))
        if record is None or monotonic() - record[0] > _TTL_SECONDS:
            return []
        return [entry for entry in record[1] if entry['index'] > after]
