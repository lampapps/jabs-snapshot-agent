import pytest

from app import rununit

JOB_ID = "12345678-1234-4234-8234-123456789abc"


class TestInstanceNames:
    @pytest.mark.parametrize("flags, name", [
        ({}, f"{JOB_ID}.run"),
        ({"dry_run": True}, f"{JOB_ID}.dry"),
        ({"init": True, "prune": True}, f"{JOB_ID}.init-prune"),
        ({"dry_run": True, "init": True, "prune": True}, f"{JOB_ID}.dry-init-prune"),
    ])
    def test_round_trip(self, flags, name):
        assert rununit.instance_name(JOB_ID, **flags) == name
        parsed = rununit.parse_instance(name)
        assert parsed == {"job_id": JOB_ID, "dry_run": flags.get("dry_run", False), "init": flags.get("init", False),
                          "prune": flags.get("prune", False)}

    @pytest.mark.parametrize("bad", [
        "", "run", JOB_ID, f"{JOB_ID}.", f"{JOB_ID}.fast", f"{JOB_ID}.dry-dry", f"{JOB_ID}.dry;id", f"{JOB_ID}.DRY",
        f"{JOB_ID}.dry-run", f"{JOB_ID.upper()}.run", "../x.run", f"{JOB_ID}.run.service", f" {JOB_ID}.run",
        f"{JOB_ID}.run\n",
    ])
    def test_anything_else_is_refused(self, bad):
        assert rununit.parse_instance(bad) is None
