import os
import shutil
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

    @pytest.fixture
    def stub_path(self, tmp_path):
        """A PATH of stubs: python3 is 3.10 (too old); tests add newer interpreters beside it."""
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        self.stub(bin_dir, "python3", 'case "$1" in --version) echo Python 3.10.12; exit 0;; esac\n'
                  'case "$2" in *version_info*) exit 1;; esac\nexit 0\n')
        for tool in ("git", "restic", "rsync"):
            self.stub(bin_dir, tool, "exit 0\n")
        for tool in ("id", "getent", "basename", "hostname", "cat", "ls"):
            real = shutil.which(tool)
            if real:
                (bin_dir / tool).symlink_to(real)
        return bin_dir

    @staticmethod
    def stub(bin_dir, name, body):
        path = bin_dir / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    @staticmethod
    def dry_run(bin_dir, tmp_path, *args):
        return subprocess.run(
            [shutil.which("bash"), str(BOOTSTRAP), "--dry-run", "--user", "no-such-account", "--dir",
             str(tmp_path / "d"), "--ref", "v0.0.1", *args],
            capture_output=True, text=True, env={"PATH": str(bin_dir)}, check=False)

    def test_a_newer_python_that_is_not_the_default_is_used(self, stub_path, tmp_path):
        self.stub(stub_path, "python3.11", 'case "$1" in --version) echo Python 3.11.9;; esac\nexit 0\n')
        result = self.dry_run(stub_path, tmp_path)
        assert result.returncode == 0, result.stderr
        assert f"(as no-such-account) PYTHON={stub_path}/python3.11 {tmp_path}/d/setup.sh --quiet" in result.stdout

    def test_it_stops_when_no_python_is_new_enough(self, stub_path, tmp_path):
        result = self.dry_run(stub_path, tmp_path)
        assert result.returncode != 0
        assert "Python 3.11 or newer is required" in result.stderr and "--python" in result.stderr

    def test_python_option_chooses_the_interpreter(self, stub_path, tmp_path):
        self.stub(stub_path, "python3.12", "exit 0\n")
        result = self.dry_run(stub_path, tmp_path, "--python", "python3.12")
        assert result.returncode == 0, result.stderr
        assert f"PYTHON={stub_path}/python3.12 {tmp_path}/d/setup.sh --quiet" in result.stdout

    def test_python_option_must_name_an_interpreter_that_is_new_enough(self, stub_path, tmp_path):
        assert "was not found" in self.dry_run(stub_path, tmp_path, "--python", "nonesuch").stderr
        result = self.dry_run(stub_path, tmp_path, "--python", "python3")
        assert result.returncode != 0 and "is not Python 3.11 or newer" in result.stderr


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


class TestInstallGuard:
    def test_units_of_another_install_are_not_overwritten(self, tmp_path):
        (tmp_path / "jabs-snapshot-agent.service").write_text("[Service]\nWorkingDirectory=/opt/other\n", encoding="utf-8")
        result = run(REPO_ROOT / "deploy" / "install.sh", "--name", "jabs-snapshot-agent", "--user", "nobody",
                     env={**os.environ, "JABS_UNIT_DIR": str(tmp_path)})
        assert result.returncode != 0 and "belongs to the install in /opt/other" in result.stderr
