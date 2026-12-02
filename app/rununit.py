"""Instance names of the manual run unit (`<base>-run@<job_id>.<flags>.service`).

systemctl cannot pass arguments, so the job and its options travel in the instance name: `<job_id>.<flags>`, where
flags are `dry`, `init` and `prune` joined by `-`, or `run` for none.
"""

import re
from typing import Optional

FLAGS = ("dry", "init", "prune")
_INSTANCE = re.compile(r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.(run|[a-z]+(?:-[a-z]+)*)$")


def instance_name(job_id: str, dry_run: bool = False, init: bool = False, prune: bool = False) -> str:
    chosen = [flag for flag, on in zip(FLAGS, (dry_run, init, prune)) if on]
    return f"{job_id}.{'-'.join(chosen) or 'run'}"


def parse_instance(text: str) -> Optional[dict]:
    """{'job_id', 'dry_run', 'init', 'prune'} for a valid instance name, else None."""
    match = _INSTANCE.fullmatch(text)
    if match is None:
        return None
    words = [] if match.group(2) == "run" else match.group(2).split("-")
    if any(word not in FLAGS for word in words) or len(set(words)) != len(words):
        return None
    return {"job_id": match.group(1), "dry_run": "dry" in words, "init": "init" in words, "prune": "prune" in words}
