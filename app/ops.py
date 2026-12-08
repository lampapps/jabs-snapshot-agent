"""Operations shared by the command line and the admin console, so both behave the same."""

import json
import logging
import os
import posixpath
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import portalocker

from . import config, restic, runner, schedule, search, settings, state, storage
from .config import Config, ConfigError

logger = logging.getLogger(__name__)


def credentials() -> tuple:
    password, password_file = settings.restic_password()
    if not password and not password_file:
        raise ConfigError("neither RESTIC_PASSWORD nor RESTIC_PASSWORD_FILE is set (put one in .env)")
    return password, password_file


def repo_path(cfg: Config, repo: Optional[str] = None) -> str:
    """The repository to work on: `repo` when given (one of repo_choices), else the global repo_path."""
    chosen = repo or cfg.repo_path
    if not chosen:
        raise ConfigError(f"no repo_path in {settings.CONFIG_PATH}")
    return chosen


def repo_choices(cfg: Config) -> list:
    """Every repository the config knows, as (label, repo_path): the global one and each job's own."""
    jobs, _ = config.load_jobs(cfg)
    names: dict = {}
    for job in jobs:
        names.setdefault(job.repo_path, []).append(job.name)
    if cfg.repo_path:
        names.setdefault(cfg.repo_path, [])
    return [(f"{path}  ({', '.join(users)})" if users else path, path) for path, users in names.items()]


# ---------------------------------------------------------------- repository

def init_repository(cfg: Config) -> bool:
    """Create the repository unless it exists; True when it was created."""
    repo, (password, password_file) = repo_path(cfg), credentials()
    global_args = restic.global_args_from(cfg.restic_options)
    if restic.repo_exists(repo, password, password_file, global_args=global_args):
        return False
    restic.init_repo(repo, password, password_file, global_args=global_args)
    return True


def check_label(deep: bool = False, subset: Optional[str] = None) -> str:
    deep = deep or bool(subset)
    return (f"partial data check (subset={subset})" if subset else "full data check" if deep
            else "quick check (metadata only)")


def check_repository(cfg: Config, deep: bool = False, subset: Optional[str] = None) -> None:
    """Verify the repository; raises ResticError when it is damaged."""
    repo, (password, password_file) = repo_path(cfg), credentials()
    restic.check(repo, password, password_file, read_data=(deep or bool(subset)) and not subset,
                 read_data_subset=subset, global_args=restic.global_args_from(cfg.restic_options))


def snapshot_list(cfg: Config, job: Optional[str] = None, repo: Optional[str] = None) -> list:
    """Snapshots of a repository, or only of one job (given as its id, name or file)."""
    repo, (password, password_file) = repo_path(cfg, repo), credentials()
    tags = config.find_job(job, cfg).tags if job else None
    return restic.list_snapshots(repo, tags=tags, password=password, password_file=password_file,
                                 global_args=restic.global_args_from(cfg.restic_options))


def snapshot_fields(snap: dict) -> tuple:
    """(short id, time, host, tags, paths) of a snapshot as display text."""
    stamp = (snap.get("time") or "")[:19].replace("T", " ")
    return (snap.get("short_id", snap.get("id", "")[:8]), stamp, snap.get("hostname", ""),
            ",".join(snap.get("tags") or []) or "-", " ".join(snap.get("paths") or []))


def snapshot_files(cfg: Config, snapshot: str, path: Optional[str] = None) -> list:
    repo, (password, password_file) = repo_path(cfg), credentials()
    entries = restic.list_files(repo, snapshot, path=path, password=password, password_file=password_file,
                                global_args=restic.global_args_from(cfg.restic_options))
    return [entry["path"] for entry in entries if entry.get("path")]


def browse_dir(cfg: Config, snapshot: str, path: str = "/", repo: Optional[str] = None) -> list:
    """Direct children of a directory in a snapshot as {"name", "path", "type", "size"}, directories first."""
    repo, (password, password_file) = repo_path(cfg, repo), credentials()
    entries = restic.list_files(repo, snapshot, path=path, password=password, password_file=password_file,
                                global_args=restic.global_args_from(cfg.restic_options))
    parent = path.rstrip("/") or "/"
    children = [e for e in entries if e.get("path") and e["path"] != parent
                and (posixpath.dirname(e["path"]) or "/") == parent]
    children.sort(key=lambda e: (e.get("type") != "dir", e.get("name", "").lower()))
    return [{"name": e.get("name", ""), "path": e["path"], "type": e.get("type", "file"), "size": e.get("size", 0)}
            for e in children]


def search_snapshot(cfg: Config, snapshot: str, query: str, repo: Optional[str] = None) -> list:
    """Paths in one snapshot matching a partial case-insensitive name, as {"path", "type"}."""
    repo, (password, password_file) = repo_path(cfg, repo), credentials()
    results = restic.find(repo, search.build_pattern(query), snapshot_id=snapshot, password=password,
                          password_file=password_file, global_args=restic.global_args_from(cfg.restic_options))
    seen: set = set()
    matches = []
    for entry in results:
        for match in entry.get("matches", []):
            path = match.get("path")
            if path and path not in seen:
                seen.add(path)
                matches.append({"path": path, "type": match.get("type", "file")})
    return matches


def find_matches(cfg: Config, query: str) -> list:
    repo, (password, password_file) = repo_path(cfg), credentials()
    return search.find_paths(repo, query, password, password_file, restic.global_args_from(cfg.restic_options))


def restore_snapshot(cfg: Config, snapshot: str, target: str, path=None, repo: Optional[str] = None) -> None:
    """Restore a snapshot, or the given path / list of paths, into the directory `target`."""
    repo, (password, password_file) = repo_path(cfg, repo), credentials()
    restic.restore(repo, snapshot, target, include_path=path, password=password, password_file=password_file,
                   global_args=restic.global_args_from(cfg.restic_options))


# ---------------------------------------------------------------- jobs

def format_when(ts: Optional[float]) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "-"


def format_last(last: Optional[dict]) -> str:
    """'ok 2027-01-15 03:00' / 'FAILED ...' / '-' for a job's recorded last run."""
    if not last:
        return "-"
    return f"{'ok' if last.get('success') else 'FAILED'} {format_when(last.get('finished_at'))}"


def job_lock_info(job_id: str) -> Optional[dict]:
    """The holder's details when the job is running right now, else None. Probes only while a lock file exists."""
    path = runner.lock_path(job_id)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "a+", encoding="utf-8") as handle:
            try:
                portalocker.lock(handle, portalocker.LOCK_EX | portalocker.LOCK_NB)
            except portalocker.exceptions.LockException:
                handle.seek(0)
                try:
                    return json.load(handle) or {}
                except ValueError:
                    return {}
            portalocker.unlock(handle)
    except OSError:
        return None
    return None


def running_job_ids() -> list:
    """Ids of the jobs running right now on this machine, from their lock files (works with a broken config)."""
    if not settings.LOCK_DIR.is_dir():
        return []
    return sorted(path.stem for path in settings.LOCK_DIR.glob("*.lock") if job_lock_info(path.stem) is not None)


def jobs_overview(cfg: Config, now: Optional[datetime] = None) -> tuple:
    """([{job, next, last, running}], errors) for every job file; `next` is a datetime or None."""
    jobs, errors = config.load_jobs(cfg)
    data = state.read()
    now = now or schedule.local_now()
    rows = [{"job": job, "next": schedule.next_run(job, now),
             "last": data.get("jobs", {}).get(job.job_id, {}).get("last_run"), "running": job_lock_info(job.job_id)}
            for job in jobs]
    return rows, errors


JOB_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
TEMPLATES_DIR = Path("templates")
DEFAULT_TEMPLATE = "full"
_TEMPLATE_LINE = re.compile(r"^#\s*Template:\s*(.+?)\s*$")
_JOB_ID_LINE = re.compile(r"^job_id\s*:\s*[\"']?([^\"'#\s]*)[\"']?\s*(#.*)?$", re.MULTILINE)
_ID_COMMENT = "# Identifies this job on the dashboard and in the agent's state. Never edit or copy it."


def list_templates() -> list:
    """[{name, description, path}] for each config/templates/*.yaml, by name. The description is the file's
    `# Template: ...` line (the file name when it has none)."""
    folder = settings.CONFIG_DIR / TEMPLATES_DIR
    found = []
    for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        description = path.stem
        try:
            for line in path.read_text(encoding="utf-8").splitlines()[:15]:
                match = _TEMPLATE_LINE.match(line)
                if match:
                    description = match.group(1)
                    break
        except OSError:
            continue
        found.append({"name": path.stem, "description": description, "path": path})
    return found


def new_job(name: str, template: str = DEFAULT_TEMPLATE) -> Path:
    """Create config/jobs/NAME.yaml from a template (by name, see list_templates), with a fresh job id."""
    if not JOB_NAME_PATTERN.match(name):
        raise ValueError("a job name uses letters, digits, '.', '_' and '-' (up to 64 characters)")
    target = settings.JOBS_DIR / f"{name}.yaml"
    if target.exists():
        raise ValueError(f"{target.name} already exists")
    templates = {entry["name"]: entry["path"] for entry in list_templates()}
    if template not in templates:
        available = ", ".join(sorted(templates)) or "none"
        raise ValueError(f"unknown template '{template}' in {settings.CONFIG_DIR / TEMPLATES_DIR} (available: {available})")
    text = templates[template].read_text(encoding="utf-8").replace('"example"', f'"{name}"')
    text = text.replace(config.NIL_JOB_ID, str(uuid.uuid4()))
    settings.JOBS_DIR.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def adopt_job(path: Path) -> Optional[str]:
    """Give a job file a job_id if it has none (or only the template's placeholder); returns the new id, or None
    when it already has one. The rest of the file, comments included, is left as it is."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    new_id = str(uuid.uuid4())
    match = _JOB_ID_LINE.search(text)
    if match:
        if match.group(1) not in ("", config.NIL_JOB_ID):
            return None
        text = text[:match.start()] + f'job_id: "{new_id}"' + text[match.end():]
    else:
        lines = text.splitlines(keepends=True)
        at = next((i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith("#")), len(lines))
        if at and not lines[at - 1].strip():
            at -= 1   # keep a comment block that precedes the first setting together with it
        lines[at:at] = [f"{_ID_COMMENT}\n", f'job_id: "{new_id}"\n', "\n"]
        text = "".join(lines)
    path.write_text(text, encoding="utf-8")
    return new_id


def adopt_jobs(files: Optional[list] = None) -> list:
    """Run adopt_job on the given files (default: every job file); returns [(path, new id)] for those changed."""
    changed = []
    for path in [Path(f) for f in files] if files else config.job_files():
        new_id = adopt_job(path)
        if new_id:
            changed.append((path, new_id))
    return changed


def delete_job(job: config.Job) -> None:
    """Delete a job's file from config/jobs and forget its schedule state. Snapshots in the repository are kept.

    Refuses to delete a file outside the jobs directory, or a job that is running.
    """
    path = Path(job.path).resolve()
    if path.parent != settings.JOBS_DIR.resolve() or path.suffix not in (".yaml", ".yml"):
        raise ConfigError(f"{job.path} is not a file in {settings.JOBS_DIR}; delete it by hand")
    if job_lock_info(job.job_id) is not None:
        raise ConfigError(f"'{job.name}' is running; wait for it to finish")
    path.unlink()
    try:
        with state.transaction() as data:
            data.get("jobs", {}).pop(job.job_id, None)
    except (OSError, portalocker.exceptions.LockException) as exc:
        logger.warning("deleted %s but could not clear its schedule state: %s", path.name, exc)


def reset_state() -> int:
    """Delete lock files and the schedule state; returns how many files went. The repository is never touched."""
    removed = 0
    for path in [*settings.LOCK_DIR.glob("*.lock"), *settings.STATE_PATH.parent.glob("state.*")]:
        path.unlink()
        removed += 1
    if settings.LOCK_DIR.is_dir() and not any(settings.LOCK_DIR.iterdir()):
        shutil.rmtree(settings.LOCK_DIR, ignore_errors=True)
    return removed


def writable_paths(cfg: Config) -> list:
    """Directories the agent must be able to write; deploy/install.sh turns them into ReadWritePaths."""
    jobs, _ = config.load_jobs(cfg)
    wanted = {str(settings.DATA_DIR)}
    for repo in {job.repo_path for job in jobs} | ({cfg.repo_path} if cfg.repo_path else set()):
        if storage.is_local_repo(repo):
            wanted.add(repo)
    # Folders that hooks write to (their `output` file's folder, `dir` or `writable`); a hook cannot write anywhere
    # else in the hardened unit.
    for job in jobs:
        for hook in job.pre_backup + job.post_backup:
            if hook.output:
                wanted.add(os.path.dirname(hook.output))
            if hook.dir:
                wanted.add(hook.dir.rstrip("/") or "/")
            wanted |= {folder.rstrip("/") or "/" for folder in hook.writable}
    caches = {cfg.restic_options.cache_dir} | {job.restic_options.cache_dir for job in jobs}
    wanted |= {path for path in caches if path}
    if not any(job.restic_options.no_cache for job in jobs) and not cfg.restic_options.no_cache:
        wanted.add(str(Path.home() / ".cache" / "restic"))
    return sorted(wanted)


def storage_samples(cfg: Config) -> list:
    """Measure storage now (volume, repository size and each job's source size)."""
    jobs, _ = config.load_jobs(cfg)
    repo_paths = sorted({job.repo_path for job in jobs} or ({cfg.repo_path} if cfg.repo_path else set()))
    samples = storage.collect_scheduled(cfg, repo_paths, force=True)
    if cfg.storage.source_size:
        samples += [s for s in (storage.source_size_sample(cfg, job) for job in jobs) if s]
    return samples
