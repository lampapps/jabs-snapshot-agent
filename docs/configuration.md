# Configuration

`config/config.yaml` (from `config/config.example.yaml`) holds the settings shared by all jobs; `config/common_exclude.yaml` (from `config/common_exclude.example.yaml`) the exclude patterns every job shares; `config/jobs/*.yaml` can override retention, restic options, `repo_path` and `verify_after_backup` per job. `config/config.example.yaml` documents every global key, and `config/templates/job.yaml` lists every job setting with comments. Secrets live only in `.env`: `RESTIC_PASSWORD` or `RESTIC_PASSWORD_FILE`, cloud repository credentials (see `.env.example`), `JABS_SMTP_USERNAME` and `JABS_SMTP_PASSWORD`, `JABS_DASHBOARD_URL`, `JABS_AGENT_KEY`, `UPTIME_KUMA_URL`, `RESTIC_BIN`, `ENV_MODE`.

Blank values in YAML (`retention:`) mean "use the default". The [admin console](admin-console.md) edits and validates every file; `config` validates them all from the command line.

## Job identity

Every job file has a `job_id` (a UUID that `job new` and the console's New job write). It identifies the job on the dashboard, in the agent's state and lock file, and is the job's default restic tag; the file name and `job_name` are only labels, so you can rename both without losing history. Never edit or copy a `job_id`: a copied file needs its own (delete the line and run `job adopt`). The agent refuses a job file without a valid, unique id and says how to fix it.

## Tags

If a job sets no `tags:`, its snapshots are tagged with its `job_id`. A job that already has snapshots under another tag (jobs from before 0.6.0) keeps that tag by listing it in `tags:`; never change it afterwards, because snapshots with an old tag fall outside the job's retention.

## Uptime Kuma

An optional Uptime Kuma push monitor (`UPTIME_KUMA_URL` in `.env`) gets an `up` or `down` ping after each run (not on dry runs).
