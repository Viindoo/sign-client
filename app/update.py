import os
import re
import shutil
import zipfile

import requests
import logging

import version
from app import datafiles, utils

_logger = logging.getLogger(__name__)

UPDATE_URL = 'https://api.github.com/repos/Viindoo/sign-client/releases/latest'
EXCLUDE_IN_BACKUP_RESTORE = ['data_dir', '.venv', '.git', '__pycache__']
REQUEST_TIMEOUT = 15  # seconds, GitHub must never keep a check waiting for long

# The release notes of a required update contain this marker alone on a line (see README, "Releasing").
REQUIRED_MARKER_RE = re.compile(r'^[ \t]*\[[ \t]*required[-_ \t]?update[ \t]*\][ \t\r]*$', re.IGNORECASE | re.MULTILINE)
REQUIRED_FILE = 'required_update.json'  # the window process tells the API process through it

_VERSION_RE = re.compile(r'^v?(\d+(?:\.\d+)*)$')


def parse_version(text):
    """Return the numbers of a version ('v0.10.0' -> (0, 10, 0)), or None when it is not one."""
    match = _VERSION_RE.match((text or '').strip())
    return tuple(int(part) for part in match.group(1).split('.')) if match else None


def is_newer(candidate, current):
    """True when the version `candidate` is higher than `current`, comparing the numbers (0.10.0 > 0.2.0)."""
    new, old = parse_version(candidate), parse_version(current)
    if new is None or old is None:
        return False
    size = max(len(new), len(old))
    return new + (0,) * (size - len(new)) > old + (0,) * (size - len(old))


def is_required(release_notes):
    """True when the maintainers marked the release as a required update."""
    return bool(REQUIRED_MARKER_RE.search(release_notes or ''))


def required_update():
    """The version of the required update this client has not installed yet, else None.

    The window process remembers it after each check and the API process refuses to sign
    while there is one. A check that fails never sets it, and installing the version ends it."""
    data = datafiles.read(REQUIRED_FILE)
    required = data.get('version') if isinstance(data, dict) else None
    return required if isinstance(required, str) and is_newer(required, version.__version__) else None


def _remember_required(required_version):
    if required_version:
        if required_update() != required_version:
            datafiles.write(REQUIRED_FILE, {'version': required_version})
    else:
        datafiles.remove(REQUIRED_FILE)


class Updater:
    def __init__(self, data=None):
        data = data or {}
        self.update_url = data.get('update_url', UPDATE_URL)

    def get_updating_data(self):
        """Return (True, release data) when a newer release exists, else (False, {})."""
        try:
            res = requests.get(self.update_url, timeout=REQUEST_TIMEOUT, headers={'Accept': 'application/vnd.github+json'})
            res.raise_for_status()
            release = res.json()
            latest = release.get('tag_name') if parse_version(release.get('tag_name')) else release['name']
            if parse_version(latest) is None:
                raise ValueError(f'the latest release has no version number: {latest!r}')
            notes = release.get('body') or ''
            if is_newer(latest, version.__version__):
                return True, {
                    'version': latest.strip().lstrip('v'),
                    'description': notes,
                    'download_link': release['zipball_url'],
                    'required': is_required(notes),
                }
            return False, {}
        except (requests.RequestException, ValueError, KeyError, AttributeError) as e:
            _logger.error('cannot get the updating information: %s', e)
            raise

    def check(self):
        """get_updating_data, then remember whether the update found is a required one.

        Nothing is remembered when the check fails: offline never blocks signing."""
        available, data = self.get_updating_data()
        _remember_required(data['version'] if available and data['required'] else None)
        return available, data

    @classmethod
    def _delete(cls, path):
        if os.path.isfile(path):
            os.remove(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)

    @classmethod
    def _download_file(cls, download_link, file_name):
        res = requests.get(download_link, stream=True)
        res.raise_for_status()
        with open(os.path.join(utils.data_dir_path, file_name), mode='wb') as f:
            for chunk in res.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

    @classmethod
    def _backup_file(cls, backup_path):
        if os.path.exists(backup_path):
            cls._delete(backup_path)
        os.mkdir(backup_path)

        excluded = set()
        for root, dirs, files in os.walk(utils.application_path):
            for f in files + dirs:
                if f in EXCLUDE_IN_BACKUP_RESTORE:
                    excluded.add(os.path.join(root, f))
                    continue
                src = os.path.join(root, f)
                if any(os.path.commonpath([src, exclude]) == exclude for exclude in excluded):
                    continue
                dst = os.path.join(backup_path, os.path.relpath(root, utils.application_path), f)
                dst_dir = os.path.dirname(dst)
                if not os.path.exists(dst_dir):
                    os.makedirs(dst_dir)
                os.rename(src, dst)

    @classmethod
    def _install_file(cls, file_zip):
        extract_dir = installer_dir = os.path.join(utils.data_dir_path, os.path.splitext(os.path.basename(file_zip))[0])
        if os.path.exists(extract_dir):
            for f in os.listdir(extract_dir):
                cls._delete(os.path.join(extract_dir, f))

        with zipfile.ZipFile(file_zip, 'r') as f:
            f.extractall(extract_dir)

        for d in os.listdir(extract_dir):
            installer_dir = os.path.join(extract_dir, d)
            break

        excluded = set()
        for root, dirs, files in os.walk(installer_dir):
            for f in files + dirs:
                if f in EXCLUDE_IN_BACKUP_RESTORE:
                    excluded.add(os.path.join(root, f))
                    continue
                src = os.path.join(root, f)
                if any(os.path.commonpath([src, exclude]) == exclude for exclude in excluded):
                    continue
                dst = os.path.join(utils.application_path, os.path.relpath(src, installer_dir))
                dst_dir = os.path.dirname(dst)
                if not os.path.exists(dst_dir):
                    os.makedirs(dst_dir)
                os.rename(src, dst)

        try:
            cls._delete(extract_dir)
        except Exception:
            pass

    @classmethod
    def _restore_file(cls, backup_path):
        for f in os.listdir(backup_path):
            os.rename(os.path.join(backup_path, f), os.path.join(utils.application_path, f))
        cls._delete(backup_path)

    def update(self, updating_data, callback):
        """
        :param updating_data: response from http request
        :param callback: callback function
        """
        # update to new version
        update_file = os.path.join(utils.data_dir_path, f'update_{updating_data["version"]}.zip')
        callback('Updating: 10%')

        if not os.path.exists(update_file):
            self._download_file(updating_data['download_link'], update_file)
            callback('Updating: 40%')
        callback('Updating: 60%')
        backup_path = os.path.join(utils.data_dir_path, f'backup_{version.__version__}')
        self._backup_file(backup_path)
        try:
            self._install_file(update_file)
        except Exception as e:
            self._restore_file(backup_path)
            raise e
        finally:
            self._delete(backup_path)
        # the libraries of a new requirements.txt are installed when the app starts again
        callback('Updating: 100%')
