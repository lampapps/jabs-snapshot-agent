#!/bin/sh
# JABS wrapper for @APP_DIR@ (written by deploy/install.sh; edit the template, not this file)
# No arguments: open the admin console. Otherwise: python -m app ARGS. Always runs as the install's owner.
APP_DIR="@APP_DIR@"
OWNER="@OWNER@"

if [ "$(id -un)" != "$OWNER" ]; then
    exec sudo -u "$OWNER" -H -- "$0" "$@"
fi
cd "$APP_DIR" || exit 1
[ $# -gt 0 ] || set -- admin
exec "$APP_DIR/.venv/bin/python" -m app "$@"
