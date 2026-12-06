# JABS Snapshot Agent

A JABS (Just Another Backup Script) agent that runs [restic](https://restic.net/) backups on a schedule, emails failures, and can report to a JABS dashboard.

- **TUI admin console, command line and config files only.** There is no GUI on the agent; monitoring lives on the dashboard.
- **Runs standalone.** Without a dashboard it backs up, prunes, checks and emails exactly the same. The dashboard is optional.
- **Scheduled by a systemd timer**, not cron. A timer runs `python -m app tick` every 5 minutes; the tick decides which jobs are due.

## Requirements

- Python 3.11 or newer with `python3-venv`
- `git`, to install and update
- [restic](https://restic.readthedocs.io/en/stable/020_installation.html)
- systemd, for the timer (without it, run `python -m app tick` from anything that can run a command every few minutes)
- Optional: a JABS dashboard (`dashboardv2`) to report to; it must be 0.5.0 or newer (the agent talks to its `/api/v2/` endpoints and identifies jobs by id)

## Install

On a Debian or Ubuntu host, download the script, read it, and run it as root. It asks before it installs anything:

```bash
curl -fsSLO https://raw.githubusercontent.com/lampapps/jabs-snapshot-agent/main/deploy/bootstrap.sh
less bootstrap.sh
sudo bash bootstrap.sh
```

It installs the prerequisites, creates the `jabs` account, clones the newest release into `/opt/jabs-snapshot-agent`, sets up the virtual environment and installs the `jabs-snapshot-agent` command. Then, from any administrator account:

```bash
jabs-snapshot-agent
```

opens the admin console: edit `.env` and `config.yaml` (Files tab), add a job (Jobs tab), create the repository (Repository tab), dry-run the job, and install the timer (Service tab, `i`). [Installing](docs/install.md) has the steps, the script's options, and a manual install.

To move to a newer release later: `jabs-snapshot-agent update` (see [Updating](docs/updating.md)).

## Documentation

| Topic | What it covers |
| --- | --- |
| [Installing](docs/install.md) | The bootstrap script, configure and start, manual install, `deploy/install.sh`, running as a dedicated user |
| [Updating](docs/updating.md) | Release tags, the `update` command, what an update checks and undoes |
| [Configuration](docs/configuration.md) | Config files, secrets, job identity, tags |
| [Commands before and after a job](docs/hooks.md) | `pre_backup` and `post_backup`, the system-config template |
| [Usage](docs/usage.md) | Scheduling, every command, restoring and finding files |
| [Admin console](docs/admin-console.md) | The six tabs, running jobs, who may run it |
| [How it works](docs/how-it-works.md) | Repository, state, remote repositories |
| [Dashboard integration](docs/dashboard.md) | What is reported to the JABS dashboard |
| [Logs and troubleshooting](docs/troubleshooting.md) | Reading the journal, common problems |

## Development

```bash
./setup.sh --dev
.venv/bin/python -m pytest -q
```

The tests that use a real restic repository are skipped when restic is not installed. See [AGENTS.md](AGENTS.md) for the layout and conventions.

## License

MIT, see [LICENSE.md](LICENSE.md).
