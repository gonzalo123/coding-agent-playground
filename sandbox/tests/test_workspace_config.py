from pathlib import Path

import pytest
import yaml
from worker.services import WorkspaceConfigError, load_workspace_config

TASK_TRACKER = Path(__file__).parents[2] / "examples/task-tracker/.workspace.yaml"


def write(tmp_path, mutate):
    data = yaml.safe_load(TASK_TRACKER.read_text())
    mutate(data)
    p = tmp_path / ".workspace.yaml"
    p.write_text(yaml.safe_dump(data))
    return p


def test_task_tracker_config_is_valid():
    cfg = load_workspace_config(TASK_TRACKER)
    assert cfg.preview_port == 5173
    assert cfg.services["backend"].port == 8000
    assert len(cfg.setup) == 2 and "backend" in cfg.tests


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(version=2),
    lambda d: d.update(extra=1),
    lambda d: d["services"]["backend"].update(cwd="/abs"),
    lambda d: d["services"]["backend"].update(cwd="../x"),
    lambda d: d["services"]["backend"].update(port=80),
    lambda d: d["services"]["backend"].update(color="red"),
    lambda d: d["preview"].update(port=7000),
    lambda d: d["services"].pop("frontend"),
])
def test_invalid_configs(tmp_path, mutate):
    with pytest.raises(WorkspaceConfigError):
        load_workspace_config(write(tmp_path, mutate))


def test_missing_file(tmp_path):
    with pytest.raises(WorkspaceConfigError):
        load_workspace_config(tmp_path / "nope.yaml")
