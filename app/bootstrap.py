"""Find a supported Python, build the .venv and install requirements.txt into it.

This is the one place that decides which Python runs the client and how its libraries are
installed, for Windows, Linux and macOS alike. It only uses the standard library and syntax
that Python 3.8 understands, so whatever Python the machine has can run it.

    python app/bootstrap.py

Exit code: 0 done, 3 no supported Python on this machine, 1 anything else.
"""
import hashlib
import logging
import os
import shutil
import subprocess
import sys

if __package__ in (None, ''):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import utils

_logger = logging.getLogger(__name__)

MIN_PYTHON = (3, 10)
MAX_PYTHON = (3, 14)
# PyKCS11 has no binary wheel for macOS on Python 3.10 and 3.11
MIN_PYTHON_MACOS = (3, 12)
EXIT_NO_PYTHON = 3

IS_WINDOWS = os.name == 'nt'
HASH_PATH = os.path.join(utils.python_venv_path, 'requirements.sha256')

_PROBE = (
    'import sys, venv, ensurepip, tkinter;'
    'print(sys.version_info[0], sys.version_info[1]);'
    'print(sys.executable)'
)


def _say(text):
    print(text, flush=True)


class NoSupportedPython(Exception):
    pass


def _supported(version):
    minimum = MIN_PYTHON_MACOS if sys.platform == 'darwin' else MIN_PYTHON
    return minimum <= version <= MAX_PYTHON


def _probe(command):
    """Return (version, executable) when `command` is a Python that can build the client's venv."""
    if IS_WINDOWS and 'windowsapps' in ' '.join(command).lower():
        return None  # the Microsoft Store shortcut, not a real Python
    try:
        result = subprocess.run(
            command + ['-c', _PROBE], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            universal_newlines=True, timeout=60,
        )
        lines = result.stdout.strip().splitlines()
        if result.returncode != 0 or len(lines) < 2:
            return None
        major, minor = (int(part) for part in lines[0].split())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not _supported((major, minor)):
        return None
    return (major, minor), lines[1].strip()


def _candidates():
    yield [sys.executable]
    for minor in range(MAX_PYTHON[1], MIN_PYTHON[1] - 1, -1):
        if IS_WINDOWS:
            yield ['py', '-3.%d' % minor]
            for root in (os.environ.get('LOCALAPPDATA', '') + r'\Programs\Python',
                         os.environ.get('ProgramFiles', 'C:\\Program Files')):
                yield [os.path.join(root, 'Python3%d' % minor, 'python.exe')]
        else:
            path = shutil.which('python3.%d' % minor)
            if path:
                yield [path]
    for name in ('python3', 'python'):
        path = shutil.which(name)
        if path:
            yield [path]


def find_python():
    """Return the path of the highest supported Python on this machine."""
    best = None
    seen = set()
    for command in _candidates():
        found = _probe(command)
        if not found or found[1].lower() in seen:
            continue
        seen.add(found[1].lower())
        if best is None or found[0] > best[0]:
            best = found
    if not best:
        raise NoSupportedPython(
            'Python %d.%d - %d.%d with tkinter was not found.' % (MIN_PYTHON + MAX_PYTHON))
    return best[1]


def requirements_hash():
    with open(utils.requirements_path, 'rb') as f:
        content = f.read().replace(b'\r\n', b'\n')
    return hashlib.sha256(content).hexdigest()


def requirements_installed():
    """True when the venv holds the libraries of the current requirements.txt."""
    try:
        with open(HASH_PATH) as f:
            return f.read().strip() == requirements_hash()
    except OSError:
        return False


def install_requirements(quiet=False):
    """Install requirements.txt into the venv from binary wheels only (no compiler needed)."""
    command = [
        utils.python_venv_exec_path, '-m', 'pip', 'install', '--disable-pip-version-check',
        '--only-binary', ':all:', '-r', utils.requirements_path,
    ]
    if quiet:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                universal_newlines=True)
        if result.returncode != 0:
            raise RuntimeError('Installing the libraries failed:\n' + result.stdout[-2000:])
    else:
        subprocess.check_call(command)
    with open(HASH_PATH, 'w') as f:
        f.write(requirements_hash())


def ensure_requirements():
    """Install the libraries when requirements.txt changed since they were installed.

    Returns True when something was installed."""
    if requirements_installed():
        return False
    _logger.info('Installing the libraries of requirements.txt')
    install_requirements(quiet=True)
    return True


def _venv_usable():
    try:
        result = subprocess.run(
            [utils.python_venv_exec_path, '-c', 'import sys; print(sys.version_info[0], sys.version_info[1])'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=60)
        return result.returncode == 0 and _supported(tuple(int(p) for p in result.stdout.split()))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def setup():
    """Create the data dir and the venv when missing, then install the libraries."""
    utils.ensure_data_dir()
    if os.path.exists(utils.python_venv_path) and not _venv_usable():
        _say('The Python environment is broken, creating it again...')
        shutil.rmtree(utils.python_venv_path)
    if not os.path.exists(utils.python_venv_exec_path):
        python = find_python()
        _say('Creating the Python environment with %s...' % python)
        subprocess.check_call([python, '-m', 'venv', utils.python_venv_path])
    if requirements_installed():
        _say('The libraries are up to date.')
        return
    _say('Installing the libraries, this can take a few minutes...')
    install_requirements()


def main():
    try:
        setup()
    except NoSupportedPython as e:
        _say(e)
        return EXIT_NO_PYTHON
    except Exception as e:
        _say('Installation failed: %s' % e)
        return 1
    _say('The Python environment is ready.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
