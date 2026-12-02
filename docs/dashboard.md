# Dashboard integration (optional)

Set `JABS_DASHBOARD_URL` and `JABS_AGENT_KEY` in `.env` (register the agent on the dashboard host with `.venv/bin/python -m app agent add NAME`). Leave them empty, or set `dashboard.enabled: false` in `config.yaml`, to run standalone; `jabs-snapshot-agent config` says which mode is active.

What the dashboard receives:

- **Events** for every run (start, stages, progress about every 5 seconds, completion, check result, snapshots removed by pruning) and a heartbeat on every tick. Every event carries the job's `job_id` (also its `target_id`: a snapshot job has one target) and the labels `job_name`/`target_label`, so renaming a job changes only the label shown. Every request carries the machine's **hostname** (`hostname:` in `config.yaml`, else the system name) so jobs on different machines with the same name stay apart.
- **Jobs** on every tick: each job's schedules (disabled ones too, marked as such), paths (as its source) and repository (as its destination), which the Agents page lists for each job. A password embedded in a repository URL (`rest:https://user:password@host/`) is removed before sending.
- **Storage** (`storage:` in `config.yaml`): free and used space of the volume holding a local repository (every 15 minutes), the repository's size (every 12 hours; `restic stats` can be slow on big repositories), and the size of each job's latest snapshot after each backup (`source_size: false` turns it off).

Dashboard problems are logged and never change a backup's result.
