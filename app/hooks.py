"""Run a job's pre_backup and post_backup commands.

A hook is an argument list run without a shell, as the service user, with a minimal environment: the settings in
.env (passwords, SMTP login) are not passed on. Nothing here raises; a hook that cannot run is a failed hook.
"""

import logging
import os
import shlex
import signal
import subprocess
import tempfile
import time
from typing import Callable, Optional

from .config import Hook

OUTPUT_TAIL_BYTES = 4000
MESSAGE_TAIL_CHARS = 500
POLL_INTERVAL_S = 0.5
KILL_GRACE_S = 5
KEPT_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ")

logger = logging.getLogger(__name__)


def hook_env(job_id: str, job_name: str, phase: str, dry_run: bool, result: str = "") -> dict:
    """The environment a hook runs in; `result` (ok, failed or stopped) is only known to post hooks."""
    env = {key: os.environ[key] for key in KEPT_ENV if key in os.environ}
    env.update({"JABS_JOB_ID": job_id, "JABS_JOB_NAME": job_name, "JABS_HOOK": phase,
                "JABS_DRY_RUN": "1" if dry_run else "0"})
    if result:
        env["JABS_RESULT"] = result
    return env


def run_hooks(hooks: list, phase: str, env: dict, log: logging.Logger | logging.LoggerAdapter, dry_run: bool = False,
              should_stop: Optional[Callable[[], bool]] = None) -> Optional[str]:
    """Run `hooks` in order; return the first failure that counts, else None.

    A hook with on_failure "ignore" only logs a warning. In the "pre" phase a failure ends the sequence, so the caller
    must not go on with the job. In the "post" phase every hook runs and the failure is only to be reported. A stop
    request kills the running hook and ends the sequence without a failure.
    """
    first_error: Optional[str] = None
    for number, hook in enumerate(hooks, 1):
        label = f"{phase}_backup command {number} ({shlex.join(hook.command)})"
        if dry_run and not hook.run_on_dry_run:
            log.info("Skipping %s: dry run", label)
            continue
        log.info("Running %s", label)
        error = _run_one(hook, env, log, should_stop)
        if should_stop and should_stop():
            return first_error
        if error is None:
            continue
        message = f"{label} {error}"
        if hook.on_failure == "ignore":
            log.warning("%s (ignored)", message)
            continue
        log.error("%s", message)
        if phase == "pre":
            return message
        first_error = first_error or message
    return first_error


def _run_one(hook: Hook, env: dict, log: logging.Logger | logging.LoggerAdapter,
             should_stop: Optional[Callable[[], bool]]) -> Optional[str]:
    """Run one hook; return why it failed, or None when it succeeded or was stopped."""
    # The command's stderr (and its stdout, unless `output` takes that) goes to a file, not a pipe, so a flood of
    # output can never stall it or fill memory; only the tail is read back.
    if hook.dir:
        env = {**env, "JABS_HOOK_DIR": hook.dir.rstrip("/") or "/"}
    captured = tempfile.TemporaryFile()
    stdout, partial = captured, None
    # strftime codes in the file name (e.g. %Y-%m-%d) are expanded at run time; the folder never has any.
    target = time.strftime(hook.output) if hook.output else None
    try:
        if hook.dir:
            os.makedirs(hook.dir, exist_ok=True)
        if target:
            folder = os.path.dirname(target)
            os.makedirs(folder, exist_ok=True)
            handle, partial = tempfile.mkstemp(dir=folder, prefix=".jabs-hook-")
            stdout = os.fdopen(handle, "wb")
        try:
            proc = subprocess.Popen(hook.command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=captured, env=env,
                                    start_new_session=True)
        except OSError as exc:
            return f"could not start: {exc}"
        finally:
            if stdout is not captured:
                stdout.close()
        outcome = _wait(proc, hook.timeout, should_stop)
        tail = _tail(captured)
        for line in tail.splitlines():
            log.info("  | %s", line)
        if outcome == "stopped":
            return None
        if outcome == "timeout":
            return f"timed out after {hook.timeout}s" + _detail(tail)
        if outcome != 0:
            return f"exited with status {outcome}" + _detail(tail)
        if target:
            os.replace(partial, target)
            partial = None
        return None
    except OSError as exc:
        return f"failed: {exc}"
    finally:
        captured.close()
        if partial:
            try:
                os.unlink(partial)
            except OSError:
                pass


def _wait(proc: subprocess.Popen, timeout: int, should_stop: Optional[Callable[[], bool]]):
    """The exit status, or "timeout" / "stopped" after the process group was killed."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return proc.wait(timeout=POLL_INTERVAL_S)
        except subprocess.TimeoutExpired:
            pass
        if should_stop and should_stop():
            _kill(proc)
            return "stopped"
        if time.monotonic() >= deadline:
            _kill(proc)
            return "timeout"


def _kill(proc: subprocess.Popen) -> None:
    """Terminate the hook and anything it started, then kill what is left."""
    for sig, grace in ((signal.SIGTERM, KILL_GRACE_S), (signal.SIGKILL, None)):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            proc.wait(timeout=grace)
            return
        except subprocess.TimeoutExpired:
            continue


def _tail(handle) -> str:
    size = handle.seek(0, os.SEEK_END)
    handle.seek(max(0, size - OUTPUT_TAIL_BYTES))
    return handle.read().decode("utf-8", errors="replace").strip()


def _detail(tail: str) -> str:
    return f": {tail[-MESSAGE_TAIL_CHARS:]}" if tail else ""
