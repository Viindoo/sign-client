import os

def get_abs_path(relative_path):
    return os.path.abspath(os.path.join(os.path.dirname(__file__), relative_path))

application_path = get_abs_path('..')
requirements_path = os.path.join(application_path, 'requirements.txt')
data_dir_path = os.path.join(application_path, 'data_dir')
python_venv_path = os.path.join(application_path, '.venv')
if os.name == 'posix':
    python_venv_exec_path = os.path.join(python_venv_path, 'bin', 'python')
else:
    python_venv_exec_path = os.path.join(python_venv_path, 'Scripts', 'python.exe')
log_path = os.path.join(data_dir_path, 'log.txt')

def create_file(path):
    with open(path, 'w') as f:
        f.write('')


def ensure_data_dir():
    """Create data_dir and its log file. On posix only the owner can use data_dir, because it holds
    the websites allowed to sign. On Windows data_dir is in the user's own install folder under
    %LOCALAPPDATA%, which other users cannot write, so no ACL change is needed."""
    os.makedirs(data_dir_path, mode=0o700, exist_ok=True)
    if os.name == 'posix':
        try:
            os.chmod(data_dir_path, 0o700)
        except OSError:
            pass  # not our directory: origins.py then trusts nothing in it
    if not os.path.exists(log_path):
        create_file(log_path)
