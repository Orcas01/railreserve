#!/bin/bash
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    echo "Install RailReserve in .venv first. See the setup steps in README.md."
    exit 1
fi
exec .venv/bin/python -m flask --app app connect-gmail
