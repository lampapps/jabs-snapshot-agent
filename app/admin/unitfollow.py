"""Follow one run of a systemd unit: print its journal until it ends, then exit with its result.

The console starts the unit itself (that needs sudo and a terminal) and runs this as a child:
`python -m app.admin.unitfollow UNIT PREVIOUS_INVOCATION_ID`. It needs no privileges beyond reading the journal.
"""

import subprocess
import sys
import time

from . import service

POLL_S = 1
START_WAIT_S = 20
RUNNING = ("activating", "active", "reloading", "deactivating")
NO_OUTPUT_HINT = ("No journal output was visible to this user. Join the systemd-journal group, or read it with: "
                  "sudo journalctl _SYSTEMD_INVOCATION_ID={invocation}")


def wait_for_invocation(unit: str, previous: str) -> str:
    """The id of the run that started after `previous`, or '' if none did within START_WAIT_S."""
    deadline = time.monotonic() + START_WAIT_S
    while time.monotonic() < deadline:
        current = service.unit_state(unit).get("InvocationID", "")
        if current and current != previous:
            return current
        time.sleep(POLL_S / 2)
    return ""


def exit_code(state: dict) -> int:
    if state.get("Result") == "success":
        return 0
    try:
        return int(state.get("ExecMainStatus") or 0) or 1
    except ValueError:
        return 1


def _journal(invocation: str, *extra: str) -> list:
    return ["journalctl", f"_SYSTEMD_INVOCATION_ID={invocation}", "-o", "cat", "--no-pager", *extra]


def _has_output(invocation: str) -> bool:
    try:
        shown = subprocess.run(_journal(invocation, "-n", "1"), capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(shown.stdout.strip())


def main(argv: list) -> int:
    if len(argv) != 2:
        print("usage: python -m app.admin.unitfollow UNIT PREVIOUS_INVOCATION_ID", file=sys.stderr)
        return 2
    unit, previous = argv[0], ("" if argv[1] == "-" else argv[1])
    invocation = wait_for_invocation(unit, previous)
    if not invocation:
        print(f"{unit} did not start; check `systemctl status {unit}`")
        return 1
    try:
        follower = subprocess.Popen(_journal(invocation, "-f", "-n", "all"))  # pylint: disable=consider-using-with
    except OSError as exc:
        print(f"cannot run journalctl: {exc}")
        return 1
    try:
        while service.unit_state(unit).get("ActiveState") in RUNNING:
            time.sleep(POLL_S)
        time.sleep(POLL_S)  # let the last lines reach the journal
    finally:
        follower.terminate()
        follower.wait()
    if not _has_output(invocation):
        print(NO_OUTPUT_HINT.format(invocation=invocation))
    return exit_code(service.unit_state(unit))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
