#!/bin/bash

# Viindoo Sign Client - macOS Installation Script
# Uses the Python 3.12 - 3.14 of the system when there is one, installs Python 3.13 otherwise.

set -e  # Exit on any error

cd "$(dirname "$0")"

echo "=== Viindoo Sign Client - macOS Installer ==="
echo ""

if [[ "$OSTYPE" != "darwin"* ]]; then
    echo "Error: This script is designed for macOS only."
    exit 1
fi

# Print the name of an installed Python 3.12 - 3.14 that can show the window, and nothing when there is none
find_python() {
    for name in python3.14 python3.13 python3.12; do
        if command -v "$name" &>/dev/null && "$name" -c "import venv, ensurepip, tkinter" &>/dev/null; then
            echo "$name"
            return
        fi
    done
}

PYTHON="$(find_python)"

if [ -z "$PYTHON" ]; then
    if ! command -v brew &>/dev/null; then
        echo "Installing Homebrew..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
        if [[ -f "/opt/homebrew/bin/brew" ]]; then
            eval "$(/opt/homebrew/bin/brew shellenv)"
        elif [[ -f "/usr/local/bin/brew" ]]; then
            eval "$(/usr/local/bin/brew shellenv)"
        fi
    fi
    echo "Installing Python 3.13..."
    brew install python@3.13 python-tk@3.13
    PYTHON="$(brew --prefix python@3.13)/bin/python3.13"
fi

echo "Using $("$PYTHON" --version)"
"$PYTHON" macos_installer.py

echo ""
echo "For more information, visit: https://github.com/Viindoo/sign-client"
