import os
import platform
import sys

# Add parent directory to path to import app
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import bootstrap, utils


def create_desktop_app():
    """Create the Applications menu entry of the current user"""
    print('Creating the Applications menu entry...')
    icon_path = utils.get_abs_path('../app/assets/icon.ico')
    if not os.path.exists(icon_path):
        print('Warning: Icon file not found at app/assets/icon.ico')
        icon_path = ''

    desktop_content = f"""[Desktop Entry]
Version=1.0
Name=Viindoo Sign Client
Exec="{utils.python_venv_exec_path}" "{utils.get_abs_path('../main.py')}"
Icon={icon_path}
Terminal=false
Type=Application
Categories=Utility;
"""
    applications_dir = os.path.expanduser('~/.local/share/applications')
    os.makedirs(applications_dir, exist_ok=True)
    desktop_file = os.path.join(applications_dir, 'viin_sign.desktop')
    with open(desktop_file, 'w') as file:
        file.write(desktop_content)
    os.chmod(desktop_file, 0o644)


def main():
    """Main installation function"""
    print("=== Viindoo Sign Client - Linux Python Installer ===")
    print(f"Running on: {platform.system()} {platform.release()}")
    print()

    result = bootstrap.main()
    if result:
        sys.exit(result)
    create_desktop_app()
    print()
    print("=== Installation completed successfully! ===")
    print("You can now run Viindoo Sign Client from the Applications menu or with ./bin.sh")


if __name__ == "__main__":
    main()
