"""Small JSON files in data_dir that the window process and the API process share.

The API runs in its own process, so what the window knows (the websites the user allowed, a
required update) reaches it through these files. On posix a file that another user could have
written is ignored, so nobody else can allow a website to sign."""
import json
import logging
import os
import tempfile

from app import utils

_logger = logging.getLogger(__name__)

_untrusted_logged = set()


def path(name):
    return os.path.join(utils.data_dir_path, name)


def _trusted(file_path):
    """On Windows data_dir is in the user's own folder, which other users cannot write."""
    if os.name != 'posix':
        return True
    try:
        for checked in (file_path, os.path.dirname(file_path)):
            info = os.stat(checked)
            if info.st_uid != os.getuid() or info.st_mode & 0o022:
                if checked not in _untrusted_logged:
                    _untrusted_logged.add(checked)
                    _logger.warning('%s is writable by other users, its content is ignored', checked)
                return False
    except OSError:
        return False
    return True


def read(name):
    """The JSON content of the file, None when it is missing, unreadable or not trusted."""
    file_path = path(name)
    if not os.path.exists(file_path) or not _trusted(file_path):
        return None
    try:
        with open(file_path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write(name, data):
    utils.ensure_data_dir()
    fd, tmp = tempfile.mkstemp(dir=utils.data_dir_path, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, sort_keys=True)
        os.replace(tmp, path(name))
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def remove(name):
    try:
        os.remove(path(name))
    except FileNotFoundError:
        pass
