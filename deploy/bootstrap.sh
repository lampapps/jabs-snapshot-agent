#!/usr/bin/env bash
# One-command install of the JABS snapshot agent on a host: the account, prerequisites, a clone at the latest
# release tag, the virtual environment, and the command that opens the admin console. Run as root, safe to re-run.
#
#   sudo bash bootstrap.sh [--user NAME] [--dir DIR] [--name NAME] [--ref TAG] [--yes] [--no-deps]
#                          [--no-password] [--no-sudo-group] [--install-units [--read-all]]
#                          [--python CMD] [--dry-run]
#
# Python 3.11 or newer is looked up as python3, then python3.14 ... python3.11, so a newer interpreter that is
# installed but not the default is used; --python CMD chooses one explicitly.
# It never starts a backup and never installs the timer unless you pass --install-units: configure first
# (the console's Service tab, or `sudo DIR/deploy/install.sh`, installs it afterwards).
# Other JABS agents on the same host share only the account and its groups; every directory, unit and command
# is named after the agent, so installs do not collide. To reuse this script for another agent, change only
# the block below.
set -euo pipefail

# ---- this agent's identity -------------------------------------------------------------------------------
NAME=jabs-snapshot-agent
REPO_URL=https://github.com/lampapps/jabs-snapshot-agent.git
APT_PACKAGES_TOOLS=(git restic)   # command -> apt package, same name; python is handled separately
# ----------------------------------------------------------------------------------------------------------

SVC_USER=jabs
DIR=""
REF=""
YES=0
DEPS=1
PASSWORD=1
SUDO_GROUP=1
INSTALL_UNITS=0
READ_ALL=0
DRY=0
PYTHON_CMD=""   # interpreter handed to setup.sh (--python, else found by find_python); empty = setup.sh's python3

die() { echo "error: $*" >&2; exit 1; }
say() { echo "==> $*"; }

usage() {
    echo "Usage: sudo bash bootstrap.sh [--user NAME] [--dir DIR] [--name NAME] [--ref TAG] [--yes] [--no-deps]" >&2
    echo "                            [--no-password] [--no-sudo-group] [--install-units [--read-all]]" >&2
    echo "                            [--python CMD] [--dry-run]" >&2
    exit 2
}

while (($#)); do
    case "$1" in
        --user) [[ $# -ge 2 ]] || usage; SVC_USER=$2; shift 2 ;;
        --dir) [[ $# -ge 2 ]] || usage; DIR=$2; shift 2 ;;
        --name) [[ $# -ge 2 ]] || usage; NAME=$2; shift 2 ;;
        --ref) [[ $# -ge 2 ]] || usage; REF=$2; shift 2 ;;
        --yes) YES=1; shift ;;
        --no-deps) DEPS=0; shift ;;
        --no-password) PASSWORD=0; shift ;;
        --no-sudo-group) SUDO_GROUP=0; shift ;;
        --install-units) INSTALL_UNITS=1; shift ;;
        --read-all) READ_ALL=1; shift ;;
        --python) [[ $# -ge 2 ]] || usage; PYTHON_CMD=$2; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        -h|--help) usage ;;
        *) usage ;;
    esac
done

[[ $SVC_USER =~ ^[a-z_][a-z0-9_-]*$ && $SVC_USER != root ]] || die "--user must be a lowercase account name other than root"
[[ $NAME =~ ^[a-z][a-z0-9-]*$ ]] || die "--name must be lowercase letters, digits and dashes"
DIR=${DIR:-/opt/$NAME}
[[ $DIR =~ ^/[A-Za-z0-9_./-]*[A-Za-z0-9_-]$ ]] || die "--dir must be an absolute path of letters, digits and _ . / -"
[[ -z $REF || $REF =~ ^[A-Za-z0-9._/-]+$ ]] || die "unsupported characters in --ref"
((! READ_ALL || INSTALL_UNITS)) || die "--read-all only applies together with --install-units"
if [[ -n $PYTHON_CMD ]]; then
    PYTHON_CMD=$(command -v "$PYTHON_CMD" 2>/dev/null) || die "--python: $PYTHON_CMD was not found"
fi
((DRY)) || [[ $EUID -eq 0 ]] || die "run as root: sudo bash $0 ..."
cd /

run() {  # run a command, or only show it with --dry-run
    if ((DRY)); then echo "+ $*"; else "$@"; fi
}

have_tty() { ( : </dev/tty ) 2>/dev/null; }

confirm() {  # confirm QUESTION: yes with --yes, else ask on the terminal
    ((YES)) && return 0
    have_tty || die "$1 needs a confirmation but there is no terminal; run again with --yes"
    local answer
    read -r -p "$1 [y/N] " answer </dev/tty
    [[ $answer == [yY]* ]]
}

as_user() {  # as_user CMD...: run as the service account with its own HOME
    local home
    home=$(getent passwd "$SVC_USER" | cut -d: -f6)
    runuser -u "$SVC_USER" -- env HOME="${home:-/}" "$@"
}

python_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; }

find_python() {  # set PYTHON_CMD to the first Python 3.11+ on PATH: python3, then the newest versioned one
    local cand path
    for cand in python3 python3.14 python3.13 python3.12 python3.11; do
        path=$(command -v "$cand" 2>/dev/null) || continue
        if python_ok "$path"; then PYTHON_CMD=$path; return 0; fi
    done
    return 1
}

ensure_dependencies() {
    local packages=() tool
    for tool in "${APT_PACKAGES_TOOLS[@]}"; do
        command -v "$tool" >/dev/null 2>&1 || packages+=("$tool")
    done
    if [[ -n $PYTHON_CMD ]]; then
        python_ok "$PYTHON_CMD" || die "--python: $PYTHON_CMD is not Python 3.11 or newer ($("$PYTHON_CMD" --version 2>&1))"
    elif ! find_python; then
        if command -v python3 >/dev/null 2>&1; then
            die "Python 3.11 or newer is required ($(python3 --version 2>&1) is the default and no python3.11 or newer is on PATH); install one, or use --python CMD"
        fi
        packages+=(python3 python3-venv)
    fi
    if [[ -n $PYTHON_CMD ]]; then
        say "using $PYTHON_CMD ($("$PYTHON_CMD" --version 2>&1))"
        "$PYTHON_CMD" -c 'import ensurepip, venv' 2>/dev/null || packages+=("$(basename "$PYTHON_CMD")-venv")
    fi
    ((${#packages[@]})) || { say "prerequisites present"; return; }
    command -v apt-get >/dev/null 2>&1 \
        || die "missing: ${packages[*]}. Install them with your package manager and run this again."
    say "missing prerequisites: ${packages[*]}"
    if ((DRY)); then echo "+ apt-get install -y ${packages[*]}"; return; fi
    confirm "Install ${packages[*]} with apt-get?" || die "prerequisites are required"
    apt-get update -qq
    apt-get install -y "${packages[@]}"
}

ensure_user() {
    if id "$SVC_USER" >/dev/null 2>&1; then
        say "account $SVC_USER exists"
    else
        say "creating account $SVC_USER"
        run useradd --system --create-home --shell /bin/bash "$SVC_USER"
    fi
    # systemd-journal lets the console show the run's output; sudo lets it start run units (it asks for the password).
    getent group systemd-journal >/dev/null && run usermod -aG systemd-journal "$SVC_USER"
    if ((SUDO_GROUP)) && getent group sudo >/dev/null; then
        run usermod -aG sudo "$SVC_USER"
    fi
}

ensure_password() {
    ((PASSWORD && ! DRY)) || return 0
    local state
    state=$(passwd -S "$SVC_USER" | awk '{print $2}')
    [[ $state == P ]] && return 0
    if have_tty; then
        say "set a password for $SVC_USER (the console asks for it when it uses sudo)"
        passwd "$SVC_USER" </dev/tty
    else
        echo "warning: $SVC_USER has no password; set one with: sudo passwd $SVC_USER" >&2
    fi
}

latest_tag() {
    git ls-remote --tags --refs "$REPO_URL" 'v*' 2>/dev/null | sed 's|.*refs/tags/||' \
        | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -n 1
}

ensure_clone() {
    if [[ -d $DIR/.git ]]; then
        [[ $(stat -c %U "$DIR") == "$SVC_USER" ]] || die "$DIR is not owned by $SVC_USER"
        say "$DIR is already a clone; to move to a newer release run: $NAME update"
        return
    fi
    if [[ -e $DIR ]] && [[ -n $(ls -A "$DIR" 2>/dev/null) ]]; then
        die "$DIR exists and is not empty; choose another --dir"
    fi
    local ref=$REF
    if [[ -z $ref ]] && command -v git >/dev/null 2>&1; then
        ref=$(latest_tag || true)
        [[ -n $ref ]] || { echo "warning: no release tag found at $REPO_URL; using the main branch" >&2; ref=main; }
    fi
    ref=${ref:-"<latest release tag>"}
    say "cloning $REPO_URL ($ref) into $DIR"
    run install -d -o "$SVC_USER" -g "$SVC_USER" -m 0755 "$DIR"
    run as_user git -c advice.detachedHead=false clone --quiet --branch "$ref" "$REPO_URL" "$DIR"
}

((DEPS)) && ensure_dependencies
ensure_user
ensure_password
ensure_clone

say "setting up the virtual environment and the config files"
if ((DRY)); then
    echo "+ (as $SVC_USER) ${PYTHON_CMD:+PYTHON=$PYTHON_CMD }$DIR/setup.sh --quiet"
else
    as_user env PYTHON="$PYTHON_CMD" bash -c 'cd "$1" && ./setup.sh --quiet' _ "$DIR"
fi
say "installing the command /usr/local/bin/$NAME"
run "$DIR/deploy/install.sh" --name "$NAME" --wrapper-only
if ((INSTALL_UNITS)); then
    say "installing the systemd units"
    flags=()
    ((READ_ALL)) && flags+=(--read-all)
    run "$DIR/deploy/install.sh" --name "$NAME" ${flags[@]+"${flags[@]}"}
fi

cat <<EOF

Done. Next:
  1. Run:  $NAME          (opens the admin console as $SVC_USER; works from any admin account)
  2. Files tab: edit .env (restic password, optional dashboard URL and key) and config.yaml (repo_path, retention, email).
  3. Jobs tab: create or edit a job; Repository tab: create the repository; Jobs tab: dry-run the job.
  4. Service tab: install the timer$( ((INSTALL_UNITS)) && echo " (already done)" ). Or: sudo $DIR/deploy/install.sh [--read-all]
Later, to move to a newer release: $NAME update
EOF
