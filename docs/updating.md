# Updating

An install follows release tags. Updates are never installed on their own: once a day (`update.check` in `config.yaml`, on by default) the tick asks the repository whether a newer tag exists and the Service tab and `config` mention it. You decide when to install it:

```bash
jabs-snapshot-agent update --check      # what is installed, what is the latest release
jabs-snapshot-agent update              # asks, then installs the newest release
```

or press `v` (Update) in the console's Service tab. An update:

1. refuses if a tracked file has local changes, if a job is running, or if the clone is on a branch (a development copy; `--force` overrides the last two);
2. fetches the tags and checks out the newest one, printing the commit messages in between (each starts with its version);
3. runs `setup.sh` again (dependencies, missing config files, job ids) and validates your configuration with the new code;
4. goes back to the previous version if step 3 fails, so a bad release leaves the install as it was;
5. reinstalls the systemd units and the command through `sudo deploy/install.sh` when files under `deploy/` changed, keeping the user and `--read-all` already in use (`--no-units` skips this).

The timer needs no restart: every tick starts a fresh process with the new code. A console that is open keeps running the old version until you reopen it. `update --to vX.Y.Z` installs a specific release, including an older one to go back. Your `config/`, `.env` and `data/` are untracked and never touched.

## The first update by hand

Older versions cannot update themselves, so the first update to a version that has this command is done by hand. If you edited `config/common_exclude.yaml` while it was still tracked, copy it aside first (it is now a local file made from `config/common_exclude.example.yaml`):

```bash
cp config/common_exclude.yaml /tmp/common_exclude.yaml && git checkout -- . && git fetch --tags && git checkout --detach vX.Y.Z
cp /tmp/common_exclude.yaml config/common_exclude.yaml && ./setup.sh
```
