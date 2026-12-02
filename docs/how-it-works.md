# How it works

- **One restic repository per machine.** Jobs on the machine share it and are told apart by restic tags (by default the job's id), so retention (`forget --prune`) and restores can be scoped to one job.
- **No database.** Restic's snapshot index is the source of truth. The agent keeps a lock file per job and a small `data/state.json` (which schedule slots were served, each job's last result, when storage was last reported), both keyed by job id.
- **restic must be installed** and on `PATH` (or set `RESTIC_BIN` in `.env`). The agent never downloads it.
- **Local or remote repositories.** Anything restic accepts as `repo_path` works, including S3, B2, SFTP, REST servers and rclone remotes; the address forms are in `config/templates/full.yaml` and the credentials go in `.env`. The agent passes `repo_path` and the environment straight to restic, so free-space reporting and the service's write access (`deploy/install.sh`) apply to local paths only.
- **Scheduled by a systemd timer.** It starts a short-lived service every 5 minutes that runs `python -m app tick`; see [Scheduling](usage.md#scheduling).
- **Installed at a release tag.** The clone sits on a detached HEAD at a `vMAJOR.MINOR.PATCH` tag and only [`update`](updating.md) moves it.
