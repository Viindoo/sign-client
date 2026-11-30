"""Websites (browser origins) the user allows to use the digital signatures of this machine.

The API runs in its own process and the window in the main process, so they share small JSON
files in data_dir: the allowed origins, the origin waiting for the user's answer and the origins
the user declined recently. Any website can make the client ask, so the asking is bounded: one
question at a time, and no new question about an origin the user just declined.
"""
import json
import logging
import os
import re
import tempfile
import time

from app import utils

_logger = logging.getLogger(__name__)

ALLOWED_FILE = 'allowed_origins.json'
PENDING_FILE = 'pending_origins.json'
DECLINED_FILE = 'declined_origins.json'

PENDING_SECONDS = 5 * 60  # a question nobody answered is dropped
DECLINED_SECONDS = 10 * 60  # no new question about an origin the user declined

# what request_access answers
ALLOWED, QUEUED, BUSY, DECLINED, INVALID = 'allowed', 'queued', 'busy', 'declined', 'invalid'

_ORIGIN_RE = re.compile(r'^https?://[^/\s?#]+$')
_untrusted_logged = set()


def _now():
    return time.time()


def normalize(origin):
    """Return the origin in its canonical form, or None when it is not an http(s) origin."""
    origin = (origin or '').strip().lower().rstrip('/')
    return origin if _ORIGIN_RE.match(origin) else None


def _path(name):
    return os.path.join(utils.data_dir_path, name)


def _trusted(path):
    """On posix a file that another user could have written must not allow anybody to sign.

    On Windows data_dir is in the user's own folder, which other users cannot write."""
    if os.name != 'posix':
        return True
    try:
        for checked in (path, os.path.dirname(path)):
            info = os.stat(checked)
            if info.st_uid != os.getuid() or info.st_mode & 0o022:
                if checked not in _untrusted_logged:
                    _untrusted_logged.add(checked)
                    _logger.warning('%s is writable by other users, the allowed websites are ignored', checked)
                return False
    except OSError:
        return False
    return True


def _read(name):
    path = _path(name)
    if not os.path.exists(path) or not _trusted(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(name, data):
    utils.ensure_data_dir()
    fd, tmp = tempfile.mkstemp(dir=utils.data_dir_path, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, sort_keys=True)
        os.replace(tmp, _path(name))
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def allowed():
    data = _read(ALLOWED_FILE)
    return sorted({item for item in data if isinstance(item, str)}) if isinstance(data, list) else []


def _times(name, lifetime):
    """The {origin: time} of a file, without the entries older than the lifetime."""
    data = _read(name)
    if not isinstance(data, dict):
        return {}
    return {o: t for o, t in data.items()
            if isinstance(o, str) and isinstance(t, (int, float)) and _now() - t < lifetime}


def pending():
    return sorted(_times(PENDING_FILE, PENDING_SECONDS))


def is_allowed(origin):
    return normalize(origin) in allowed()


def request_access(origin):
    """A website asked to use the client: remember it so the window can ask the user.

    Returns what the website is told: QUEUED (the window asks now), BUSY (the window is already
    asking about another website), DECLINED (the user said no a moment ago), ALLOWED or INVALID."""
    origin = normalize(origin)
    if not origin:
        return INVALID
    if origin in allowed():
        return ALLOWED
    if origin in _times(DECLINED_FILE, DECLINED_SECONDS):
        return DECLINED
    waiting = _times(PENDING_FILE, PENDING_SECONDS)
    if origin in waiting:
        return QUEUED
    if waiting:
        return BUSY
    _write(PENDING_FILE, {origin: _now()})
    return QUEUED


def allow(origin):
    origin = normalize(origin)
    if origin:
        _write(ALLOWED_FILE, sorted(set(allowed() + [origin])))
        _forget_pending(origin)


def _forget_pending(origin):
    _write(PENDING_FILE, {o: t for o, t in _times(PENDING_FILE, PENDING_SECONDS).items() if o != origin})


def dismiss(origin):
    """The user declined: forget the question and do not ask again for a while."""
    origin = normalize(origin)
    if not origin:
        return
    _forget_pending(origin)
    _write(DECLINED_FILE, dict(_times(DECLINED_FILE, DECLINED_SECONDS), **{origin: _now()}))


def remove(origin):
    _write(ALLOWED_FILE, [o for o in allowed() if o != normalize(origin)])


def review_pending(ask):
    """Ask the user about the waiting origin: ask(origin) returns True to allow it."""
    for origin in pending():
        if ask(origin):
            allow(origin)
        else:
            dismiss(origin)
