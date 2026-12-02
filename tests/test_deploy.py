import os
import subprocess

import pytest

from .conftest import REPO_ROOT

BOOTSTRAP = REPO_ROOT / "deploy" / "bootstrap.sh"
SETUP = REPO_ROOT / "setup.sh"


def run(script, *args, **kwargs):
    return subprocess.run(["bash", str(script), *args], capture_output=True, text=True, check=False, **kwargs)


class TestBootstrap:
    def test_the_scripts_are_valid_bash(self):
        for script in (BOOTSTRAP, SETUP, REPO_ROOT / "deploy" / "install.sh"):
            assert subprocess.run(["bash", "-n", str(script)], check=False).returncode == 0

    def test_dry_run_shows_every_step_and_changes_nothing(self, tmp_path):
        target = tmp_path / "agent"
        result = run(BOOTSTRAP, "--dry-run", "--no-deps", "--user", "no-such-account", "--dir", str(target),
                     "--ref", "v0.0.1", "--install-units", "--read-all")
        assert result.returncode == 0, result.stderr
        out = result.stdout
        assert "+ useradd --system --create-home --shell /bin/bash no-such-account" in out
        assert f"clone --quiet --branch v0.0.1 https://github.com/lampapps/jabs-snapshot-agent.git {target}" in out
        assert f"+ (as no-such-account) {target}/setup.sh --quiet" in out
        assert f"+ {target}/deploy/install.sh --name jabs-snapshot-agent --wrapper-only" in out
        assert f"+ {target}/deploy/install.sh --name jabs-snapshot-agent --read-all" in out
        assert "jabs-snapshot-agent update" in out
        assert not target.exists()

    def test_the_timer_is_not_installed_unless_asked(self, tmp_path):
        result = run(BOOTSTRAP, "--dry-run", "--no-deps", "--user", "no-such-account", "--dir", str(tmp_path / "a"),
                     "--ref", "v0.0.1")
        assert "install.sh --name jabs-snapshot-agent --wrapper-only" in result.stdout
        assert "systemd units" not in result.stdout

    def test_the_name_changes_the_directory_and_the_command(self):
        result = run(BOOTSTRAP, "--dry-run", "--no-deps", "--user", "no-such-account", "--name", "jabs-snap-b",
                     "--ref", "v0.0.1")
        assert "/opt/jabs-snap-b" in result.stdout and "--name jabs-snap-b --wrapper-only" in result.stdout

    @pytest.mark.parametrize("args", [
        ["--user", "root"], ["--user", "Bad User"], ["--dir", "relative/dir"], ["--dir", "/opt/a b"],
        ["--name", "Bad_Name"], ["--ref", "a;b"], ["--read-all"], ["--bogus"]])
    def test_bad_arguments_are_refused(self, args):
        result = run(BOOTSTRAP, "--dry-run", *args)
        assert result.returncode != 0

    def test_it_must_run_as_root_unless_dry(self):
        if os.geteuid() == 0:
            pytest.skip("running as root")
        result = run(BOOTSTRAP, "--no-deps")
        assert result.returncode != 0 and "run as root" in result.stderr


class TestSetupScript:
    def test_it_refuses_to_run_as_root(self):
        if os.geteuid() != 0:
            pytest.skip("needs root")
        assert run(SETUP).returncode != 0

    def test_an_unknown_option_is_refused(self):
        result = run(SETUP, "--bogus")
        assert result.returncode == 2 and "Usage" in result.stderr

    def test_it_creates_no_job_file(self):
        text = SETUP.read_text()
        assert "jobs/example.yaml" not in text and "templates/" not in text

    def test_common_exclude_is_an_example_in_git_and_a_local_file_for_the_install(self):
        assert (REPO_ROOT / "config" / "common_exclude.example.yaml").exists()
        assert "copy_if_missing config/common_exclude.example.yaml config/common_exclude.yaml" in SETUP.read_text()
        ignored = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", "config/common_exclude.yaml"],
                                 check=False)
        assert ignored.returncode == 0
