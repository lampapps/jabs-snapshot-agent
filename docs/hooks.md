# Commands before and after a job

A job can run commands before the backup (`pre_backup`) and after it (`post_backup`): mount a share, dump a database, write a summary of the machine into a folder the job backs up, then unmount or tell something it is done. They are set per job in `config/jobs/NAME.yaml` and nowhere else: not globally, and never from the dashboard.

```yaml
pre_backup:
  - command: ["/opt/jabs-snapshot-agent/hooks/sysinfo.sh"]
    dir: "/opt/jabs-snapshot-agent/data/sysinfo"   # the script writes here (JABS_HOOK_DIR)
    timeout: 120
  - command: ["dpkg", "--get-selections"]          # or a plain command ...
    output: "/opt/jabs-snapshot-agent/data/sysinfo/packages.txt"   # ... whose stdout goes to a file
post_backup:
  - command: ["/usr/local/bin/after-backup.sh"]
    on_failure: ignore
```

| Key | Meaning |
| --- | --- |
| `command` | The program and its arguments, as a list. Required. The program is an absolute path (usually a script) or a bare name found on `PATH`; `./x.sh` is refused. |
| `timeout` | Seconds before the command and everything it started are killed. Default 300. |
| `on_failure` | `abort` (default) or `ignore`. |
| `output` | Absolute file that receives the command's stdout. It is replaced only when the command succeeds, and its folder is created if needed. The file name (not the folder) may hold `strftime` date codes, e.g. `packages-%Y-%m-%d.txt`, expanded when the hook runs; old files are not deleted (see [Keeping the newest files](#keeping-the-newest-files)). |
| `dir` | Absolute working folder for the command: created if needed, added to the unit's writable directories and passed as `JABS_HOOK_DIR`. Use it for any command that writes files, so the folder is set once. |
| `writable` | Absolute folders the command writes to itself, beyond `dir` and `output`. They are added to the unit's writable directories. |
| `run_on_dry_run` | Run on a dry run too. Default `false`: a dry run skips the commands. |

## How it runs

- Commands run in order, **without a shell**, as the service user. For pipes or `&&` write `["sh", "-c", "a | b"]` or put them in a script.
- **Pre** commands run after the job's lock is taken and the dashboard shows the stage "Running pre-backup commands". A failing command (non-zero exit, timeout, cannot start) stops the job before restic runs; the run is reported as failed to the dashboard and email, and later pre commands are skipped. With `on_failure: ignore` the failure is only a warning in the log.
- **Post** commands run after the backup, check and prune, whatever the result, while the job lock is still held. All of them run. A failure is logged and emailed (as an error) but never changes the backup's result, the dashboard record or the Uptime Kuma ping. A job that fails in a pre command still runs its post commands, so they can undo what the pre commands did.
- The output of a command (the last 4 KB) is written to the journal, indented with `|`.
- The environment is minimal: `PATH`, `HOME`, `USER`, `LOGNAME`, `LANG`, `LC_ALL`, `TZ` and these. The secrets in `.env` (restic password, SMTP login, agent key) are not passed on.

| Variable | Value |
| --- | --- |
| `JABS_JOB_ID`, `JABS_JOB_NAME` | The job's id and display name |
| `JABS_HOOK` | `pre` or `post` |
| `JABS_DRY_RUN` | `1` on a dry run, else `0` |
| `JABS_HOOK_DIR` | The hook's `dir`, when set |
| `JABS_RESULT` | Post only: `ok` or `failed` |

## Privileges and the hardened service

The service and the run unit are hardened (see [Installing](install.md)): `NoNewPrivileges` means **`sudo` does not work inside a command**, and `ProtectSystem=strict` means a command can write only to the folders listed by `python -m app paths` (the agent's `data/`, local repositories and the restic cache). The folder of every `output`, every `dir` and every `writable` entry is added to that list, so run `sudo deploy/install.sh` after adding or changing one. A script that needs to write elsewhere, or to run as root, belongs in a separate root-owned timer or service that writes into `data/`.

Files the service user cannot read (crontabs of other users, `/etc/crypttab`, `/etc/netplan`) can be read by a job when the units were installed with `--read-all`; the commands themselves get the same capability.

## Example: reference files for restoring or upgrading the OS

The `system-config` [template](configuration.md#job-templates) backs up only the files you would look at to rebuild or upgrade a machine (`fstab`, `crypttab`, hosts, netplan, apt sources, ssh and systemd settings, cron, ...) instead of all of `/etc`. Its pre command runs [hooks/sysinfo.sh](../hooks/sysinfo.sh), which writes what is not a file (installed packages, disk layout and UUIDs, mounts, network, enabled services and timers) to `data/sysinfo/`, which the job also backs up. Copy the script and edit it to add or remove parts. To read a file back, for example the old `fstab`:

```bash
restic -r REPO dump latest /etc/fstab --tag JOB_TAG
```

## Keeping the newest files

A hook that writes a new, dated file on every run (a database dump, say) needs something to delete the old ones. [hooks/prune-old-files.sh](../hooks/prune-old-files.sh) is a `post_backup` command that keeps the newest N files matching a pattern:

```yaml
post_backup:
  - command: ["/opt/jabs-snapshot-agent/hooks/prune-old-files.sh", "dump-*.sql.gz", "14"]   # pattern, number to keep
    dir: "/srv/dumps"                                                                       # the folder to prune
    on_failure: ignore
```

The folder is the hook's `dir`; it can also be given as the first argument (`DIR PATTERN KEEP`). The script looks only at matching files directly in that folder, orders them by modification time, and deletes nothing unless the job succeeded (`JABS_RESULT` is `ok`), so a run of failures never costs you the good copies. The folder must be writable for the unit, which `dir` takes care of.
