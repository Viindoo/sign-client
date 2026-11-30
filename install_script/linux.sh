#!/bin/bash

# Viindoo Sign Client - Linux Installation Script
# Uses the Python 3 of the system when it is 3.10 - 3.14, installs Python 3.12 otherwise.

set -e  # Exit on any error

cd "$(dirname "$0")"

echo "=== Viindoo Sign Client - Linux Installer ==="
echo ""

# Print the name of an installed Python 3.10 - 3.14, and nothing when there is none
find_python() {
    for name in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
        if command -v "$name" &>/dev/null && "$name" -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 14) else 1)" &>/dev/null; then
            echo "$name"
            return
        fi
    done
}

# Succeed when the Python can build a venv and show the window
python_is_complete() {
    "$1" -c "import venv, ensurepip, tkinter" &>/dev/null
}

PYTHON="$(find_python)"

if [ -z "$PYTHON" ] || ! python_is_complete "$PYTHON"; then
    if ! command -v apt-get &>/dev/null; then
        echo "Error: this script supports Ubuntu/Debian."
        echo "Install Python 3.10 - 3.14 with venv and tkinter, then run this script again."
        exit 1
    fi
    if [ -z "$PYTHON" ]; then
        # No suitable Python: take 3.12 from the distribution, or from the deadsnakes PPA
        sudo apt-get update
        if ! apt-cache show python3.12 &>/dev/null; then
            sudo apt-get install -y software-properties-common
            sudo add-apt-repository -y ppa:deadsnakes/ppa
            sudo apt-get update
        fi
        PYTHON=python3.12
        sudo apt-get install -y python3.12 python3.12-venv python3.12-tk
    else
        PKG_PREFIX="python$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
        sudo apt-get update
        sudo apt-get install -y "$PKG_PREFIX-venv" "$PKG_PREFIX-tk" 2>/dev/null \
            || sudo apt-get install -y python3-venv python3-tk
    fi
fi

echo "Using $("$PYTHON" --version)"
"$PYTHON" linux_installer.py

echo ""
echo "For more information, visit: https://github.com/Viindoo/sign-client"
