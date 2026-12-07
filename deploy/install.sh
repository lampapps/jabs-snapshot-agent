#!/usr/bin/env bash
# Installs the systemd service and timer that run the snapshot agent every 5 minutes, the template unit
# (NAME-run@.service) the admin console starts for manual runs with the same privileges as the timer, and the
# command NAME in /usr/local/bin that opens the admin console (as the install's owner) or runs `python -m app ARGS`.
# Run after ./setup.sh, from any directory:
#   sudo deploy/install.sh [--user NAME] [--name UNIT] [--read-all | --no-read-all] [--no-start]
#                          [--bin-dir DIR] [--no-wrapper | --wrapper-only]
# Preview without touching the system:   deploy/install.sh --render-only DIR
#
# Run again at any time: without --user and --read-all the choices of the installed units are kept, so an update
# or a changed repo_path never drops them. The first install defaults to the user that owns this directory.
# --user NAME     run as this user. root is allowed.
# --read-all      let a non-root user read files it does not own (CAP_DAC_READ_SEARCH);
#                 needed to back up system directories or other users' homes. --no-read-all removes it.
# --wrapper-only  install only the command (deploy/bootstrap.sh does this before the config exists).
# JABS_UNIT_DIR overrides /etc/systemd/system (for tests).
set -euo pipefail

APP_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$APP_DIR"

SERVICE_USER=
NAME=jabs-snapshot-agent
START=1
READ_ALL=
RENDER_ONLY=""
WRAPPER=1
WRAPPER_ONLY=0
BIN_DIR=/usr/local/bin
UNIT_DIR=${JABS_UNIT_DIR:-/etc/systemd/system}
RW=""

usage() {
    echo "Usage: sudo $0 [--user NAME] [--name UNIT] [--read-all | --no-read-all] [--no-start] [--bin-dir DIR] [--no-wrapper | --wrapper-only]   |   $0 --render-only DIR" >&2
    exit 2
}

while (($#)); do
    case "$1" in
        --user) [[ $# -ge 2 ]] || usage; SERVICE_USER=$2; shift 2 ;;
        --name) [[ $# -ge 2 ]] || usage; NAME=$2; shift 2 ;;
        --read-all) READ_ALL=1; shift ;;
        --no-read-all) READ_ALL=0; shift ;;
        --no-start) START=0; shift ;;
        --bin-dir) [[ $# -ge 2 ]] || usage; BIN_DIR=$2; shift 2 ;;
        --no-wrapper) WRAPPER=0; shift ;;
        --wrapper-only) WRAPPER_ONLY=1; shift ;;
        --render-only) [[ $# -ge 2 ]] || usage; RENDER_ONLY=$2; shift 2 ;;
        *) usage ;;
    esac
done

die() { echo "error: $*" >&2; exit 1; }

[[ $NAME =~ ^[a-z][a-z0-9-]*$ ]] || die "unit name must be lowercase letters, digits and dashes"
[[ $APP_DIR =~ ^[A-Za-z0-9_./-]+$ ]] || die "app directory path has unsupported characters: $APP_DIR"
[[ $BIN_DIR =~ ^/[A-Za-z0-9_./-]*$ ]] || die "unsupported characters in --bin-dir"
((WRAPPER_ONLY && WRAPPER == 0)) && die "--wrapper-only and --no-wrapper contradict each other"

OWNER=$(stat -c %U "$APP_DIR")
CAPS=""

render() {  # render SRC DEST
    sed -e "s|@USER@|$SERVICE_USER|g" -e "s|@OWNER@|$OWNER|g" -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@NAME@|$NAME|g" \
        -e "s|@RW_PATHS@|$RW|g" -e "s|@CAPS@|$CAPS|g" "$1" > "$2"
}

# The command is ours to replace only if it points at this directory; never overwrite another program or install.
install_wrapper() {
    local target=$BIN_DIR/$NAME tmp=""
    if [[ -e $target ]] && ! grep -qF -e "# JABS wrapper for $APP_DIR (" -e "$APP_DIR/.venv/bin/python" "$target"; then
        die "$target exists and is not the command of this install; use --name, --bin-dir or --no-wrapper"
    fi
    tmp=$(mktemp)
    render "$APP_DIR/deploy/command.sh" "$tmp"
    install -m 0755 -o root -g root "$tmp" "$target"
    rm -f "$tmp"
    echo "Installed $target"
}

if ((WRAPPER_ONLY)); then
    [[ $EUID -eq 0 ]] || die "run with sudo"
    id "$OWNER" >/dev/null 2>&1 || die "user $OWNER does not exist"
    SERVICE_USER=$OWNER
    install_wrapper
    exit 0
fi

# What an earlier install chose, so running this script again (after an update) keeps it.
USER_GIVEN=0
[[ -n $SERVICE_USER ]] && USER_GIVEN=1
INSTALLED_UNIT=$UNIT_DIR/$NAME.service
if [[ -r $INSTALLED_UNIT ]]; then
    if [[ -z $SERVICE_USER ]]; then
        SERVICE_USER=$(sed -n 's/^User=//p' "$INSTALLED_UNIT" | head -n 1)
        [[ -z $SERVICE_USER ]] || { USER_GIVEN=1; echo "Keeping user $SERVICE_USER from the installed unit."; }
    fi
    if [[ -z $READ_ALL ]] && grep -q '^AmbientCapabilities=.*CAP_DAC_READ_SEARCH' "$INSTALLED_UNIT"; then
        READ_ALL=1
        echo "Keeping --read-all from the installed unit (--no-read-all removes it)."
    fi
fi
READ_ALL=${READ_ALL:-0}
SERVICE_USER=${SERVICE_USER:-$OWNER}
if ((! USER_GIVEN)) && [[ $SERVICE_USER == root ]]; then
    die "this directory is owned by root; pass --user NAME (the account that should run the agent)"
fi
[[ $SERVICE_USER =~ ^[a-z_][a-z0-9_-]*$ ]] || die "unusual user name: $SERVICE_USER"
if [[ $SERVICE_USER == root ]]; then
    echo "warning: the agent will run as root; backups can read everything and restic runs with full privileges." >&2
    READ_ALL=0   # root needs no extra capability
fi

CAPS=""
if ((READ_ALL)); then
    CAPS='AmbientCapabilities=CAP_DAC_READ_SEARCH\nCapabilityBoundingSet=CAP_DAC_READ_SEARCH'
fi

# Directories the agent writes to, as the service user sees them (data dir, local repo, restic cache).
rw_paths() {
    local listed out="" path
    if [[ -n $RENDER_ONLY ]]; then
        listed=$(JABS_HOME="$APP_DIR" "$APP_DIR/.venv/bin/python" -m app paths) \
            || die "could not work out the writable paths (is config/config.yaml valid?)"
    else
        listed=$(runuser -u "$SERVICE_USER" -- "$APP_DIR/.venv/bin/python" -m app paths) \
            || die "could not work out the writable paths (is config/config.yaml valid?)"
    fi
    while IFS= read -r path; do
        [[ -n $path ]] || continue
        [[ $path =~ ^/[A-Za-z0-9_./-]*$ ]] || die "writable path has unsupported characters: $path"
        if [[ $path == "$APP_DIR/data" ]]; then out+=" $path"; else out+=" -$path"; fi
    done <<< "$listed"
    printf '%s' "${out# }"
}

UNITS=("$NAME.service:agent.service" "$NAME.timer:agent.timer" "$NAME-run@.service:agent-run@.service")

if [[ -n $RENDER_ONLY ]]; then
    [[ -x $APP_DIR/.venv/bin/python ]] || die "no .venv found; run ./setup.sh first"
    RW=$(rw_paths)
    mkdir -p "$RENDER_ONLY"
    for pair in "${UNITS[@]}"; do
        render "$APP_DIR/deploy/${pair#*:}" "$RENDER_ONLY/${pair%%:*}"
    done
    render "$APP_DIR/deploy/command.sh" "$RENDER_ONLY/$NAME.command"
    echo "Rendered units into $RENDER_ONLY"
    exit 0
fi

# Never take over the units of another install (for example a development clone next to production).
if [[ -r $INSTALLED_UNIT ]]; then
    OTHER=$(sed -n 's/^WorkingDirectory=//p' "$INSTALLED_UNIT" | head -n 1)
    [[ -z $OTHER || $OTHER == "$APP_DIR" ]] \
        || die "$INSTALLED_UNIT belongs to the install in $OTHER, not $APP_DIR; use --name to give this install its own units"
fi

[[ $EUID -eq 0 ]] || die "run with sudo"
id "$SERVICE_USER" >/dev/null 2>&1 || die "user $SERVICE_USER does not exist"
[[ -x $APP_DIR/.venv/bin/python ]] || die "no .venv found; run ./setup.sh first"
[[ -f $APP_DIR/config/config.yaml ]] || die "config/config.yaml missing; run ./setup.sh first"

# Files created under sudo end up root-owned and unreadable by the service user.
mkdir -p "$APP_DIR/data"
chown -R "$SERVICE_USER": "$APP_DIR/data"
for entry in .env config/config.yaml config/common_exclude.yaml config/jobs; do
    [[ -e $APP_DIR/$entry ]] && chown -R "$SERVICE_USER": "$APP_DIR/$entry"
done
runuser -u "$SERVICE_USER" -- "$APP_DIR/.venv/bin/python" -m app config \
    || die "config check failed as $SERVICE_USER (fix config or file ownership)"

RW=$(rw_paths)
tmp=$(mktemp)
trap 'rm -f "${tmp:-}"' EXIT
for pair in "${UNITS[@]}"; do
    render "$APP_DIR/deploy/${pair#*:}" "$tmp"
    install -m 0644 -o root -g root "$tmp" "$UNIT_DIR/${pair%%:*}"
    echo "Installed $UNIT_DIR/${pair%%:*}"
done
systemctl daemon-reload

if ((START)); then
    systemctl enable --now "$NAME.timer"
else
    systemctl enable "$NAME.timer"
fi

((WRAPPER)) && install_wrapper

# The old scheduler ran from cron; leaving that entry in place would run jobs twice.
for who in "$SERVICE_USER" root; do
    if crontab -l -u "$who" 2>/dev/null | grep -q "scheduler.py"; then
        echo "warning: $who's crontab still has a scheduler.py entry; remove it (crontab -e -u $who) now that the timer runs the agent." >&2
    fi
done

cat <<EOF

Done.
  Status:  systemctl status $NAME.timer
  Logs:    journalctl -u $NAME -f
  Timer:   systemctl list-timers $NAME.timer
  Run now: sudo systemctl start $NAME
  Console: $NAME            (any command: $NAME jobs, $NAME update --check)
  Re-run this script after changing repo_path or restic cache settings (it sets what the agent may write).
EOF
