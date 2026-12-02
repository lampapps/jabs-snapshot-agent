# Usage

## Scheduling

Each job lists schedules as 5-field cron expressions (`schedules: [{cron: "0 3 * * *", enabled: true}]`). They are evaluated by the agent, and no cron daemon is involved.

- The agent remembers, per job and expression, the latest scheduled time it has served. A newer slot is due.
- **A missed run happens once at the next tick**, for example after the machine was off or while another backup was still running. Several missed slots still mean one run.
- A job seen for the first time only gets a baseline, so installing never starts a surprise backup.
- A failed backup is not retried until its next slot.
- Several schedules of one job that are due together run it once.
- Jobs run one after another within a tick, and a job already running (a manual `run`) is skipped.

The tick every 5 minutes means a job starts up to 5 minutes after its scheduled time. For tighter timing change `OnCalendar` in `deploy/agent.timer` (for example `minutely`) and run `deploy/install.sh` again.

## Commands

Run as `jabs-snapshot-agent <command>` (or `.venv/bin/python -m app <command>` from the install directory).

| Command | Purpose |
| --- | --- |
| `config` | Validate `config.yaml` and the job files; shows whether the dashboard is in use |
| `admin [--unit NAME]` | Open the interactive [admin console](admin-console.md) |
| `tick` | Run what is due, report to the dashboard (the timer does this) |
| `run JOB [--init] [--prune] [--dry-run]` | Run one job now (JOB is its id, name, file name or path); `--dry-run` still reports to the dashboard |
| `init-repo` | Create the repository if it does not exist |
| `check [--deep] [--subset 5%]` | Verify the repository; metadata only unless `--deep` or `--subset` (slow, reads data) |
| `snapshots [--job JOB]` | List snapshots, or one job's (id or name) |
| `ls SNAPSHOT [PATH]` | List the files in a snapshot |
| `restore SNAPSHOT TARGET [--path P]` | Restore a snapshot, or one path of it, into TARGET |
| `find [QUERY]` | Search all snapshots for a file by partial, case-insensitive name |
| `jobs` | Each job's next scheduled run and last result |
| `job new NAME` | Create `config/jobs/NAME.yaml` from the `full` template with a new job id and its schedule disabled (the console's New job lets you choose any template) |
| `job adopt [FILE ...]` | Give job files that have no `job_id` one (every file in `config/jobs` by default); needed once after upgrading from 0.5 |
| `testmail` | Send a test email with the SMTP settings |
| `report-storage [--print]` | Measure and report storage now |
| `reset --yes` | Delete lock files and the schedule state (never the repository or your config) |
| `paths` | Print the directories the agent must be able to write |
| `update [--check] [--to TAG] [--yes] [--force] [--no-units]` | Install the newest release (a `vMAJOR.MINOR.PATCH` git tag), or only check for one; see [Updating](updating.md). Works even when the config is broken |

A cheap `restic check` (metadata only) runs after every backup unless `verify_after_backup: false`. A failing check is reported and emailed but does not fail the backup.

## Restoring and finding files

```bash
jabs-snapshot-agent snapshots --job docs
jabs-snapshot-agent ls SNAPSHOT_ID /home/jim/docs
jabs-snapshot-agent restore SNAPSHOT_ID /tmp/restore --path /home/jim/docs/report.txt
jabs-snapshot-agent find report
```
