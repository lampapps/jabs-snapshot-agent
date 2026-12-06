# Admin console

`jabs-snapshot-agent` (or `.venv/bin/python -m app admin`) opens a full-screen console for the person administering the agent: everything the [commands](usage.md#commands) do, plus running jobs. Switch tabs with `1` to `6` or the mouse; the footer lists the keys for the current tab; `r` refreshes and `q` quits. It starts even when `config.yaml` is broken, so you can fix it there.

| Tab | What you can do |
| --- | --- |
| 1 Jobs | Each job's schedule, next run, last result and whether it is running now. **Dry run** (`d`) or **Back up now** (`b`) runs the job in a window that streams restic's output, with a Stop button (interrupts so the run cleans up). Options: create the repository first, prune afterwards. Edit a job file (`e`), create one by choosing a template (`n`), give old job files an id (`i`) or delete one (`x`: you type its name to confirm; its snapshots stay in the repository) |
| 2 Repository | Snapshots of any repository the config or a job uses (`p`), filter by job, browse a snapshot as a tree, search it, mark files and folders and restore them into a directory you name (`b`, see below), list a snapshot's files, restore a snapshot or one path, find a file across all snapshots, check the repository (quick, sample or deep) and create it |
| 3 Files | Check `config.yaml`, `.env`, `common_exclude.yaml` and every job file, and edit any of them in your system editor (`$VISUAL`, `$EDITOR`, else the system default such as nano). A file is validated when you leave the editor: edit again, revert or keep. The agent reads its files at the start of every run, so a valid edit applies at the next tick; if the directories the sandboxed service may write change, it offers to reinstall the units |
| 4 Diagnostics | Run the tick now, send a test mail, measure storage, test the dashboard link (sends one heartbeat), show the schedule state, list the writable directories, reset the schedule state (typed confirmation) |
| 5 Service | State of the service and timer; start (runs a tick now), stop, enable or disable the timer, install the units the first time or reinstall them with the options already in use (all through `sudo`), update to the newest release, follow the journal |
| 6 Docs | Read the install's Markdown files (the README and this `docs` directory); links between documents work and `b` goes back |

## Running jobs

A run started from the console is the same job run the timer starts, so it takes the same job lock (a job that is already running is refused), reports to the dashboard and emails on failure. A dry run is still reported to the dashboard, marked `[DRY RUN]`. When the run unit is installed (`deploy/install.sh`), the console starts the run as a service with `sudo systemctl start`, so it has the same privileges as the timer (including `--read-all`); the window then shows the run's journal, and Stop asks systemd to stop it (an interrupt, so it cleans up). That run belongs to systemd, so closing the console does not stop it. Without the run unit, a run is a child of the console with this account's own permissions, and closing the console stops it.

## Browsing and restoring

On the Repository tab, `p` chooses the repository (the global `repo_path` and every job's own `repo_path`; all use the password from `.env`), then select a snapshot and press `b`. The browser shows the snapshot as a tree that loads one folder at a time. `/` searches the snapshot by part of a name (case-insensitive, `*` and `?` work); Enter on a match opens it in the tree. `x` marks or unmarks the highlighted file or folder, and `o` restores everything marked into a directory you name (default `~/restore-<snapshot>`, never the original location; the filesystem root is refused). Each item keeps its full path below that directory. While another repository is selected, the command-line based actions (list, restore, find, check, init) are refused so they cannot hit the wrong repository; use the browser instead.

## Who may run it

Run it as the user that owns the install; it refuses to start as root when the install belongs to someone else, because root-owned state files would stop the service from writing its own data. The installed `jabs-snapshot-agent` command does this for you. Units are found by their working directory; if that fails, pass `--unit jabs-snapshot-agent`. Administrative actions are recorded in the journal as `jabs-admin`; passwords are never logged. It needs the `textual` package, installed by `./setup.sh`.
