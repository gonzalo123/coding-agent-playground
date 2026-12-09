from pathlib import Path, PurePosixPath

import yaml

WORKSPACE = Path(__file__).resolve().parents[2] / ".workspace.yaml"


def check(cfg: dict) -> None:
    assert set(cfg) == {"version", "setup", "services", "preview", "tests"}
    assert cfg["version"] == 1 and not isinstance(cfg["version"], bool)
    assert isinstance(cfg["setup"], list) and cfg["setup"]
    assert all(isinstance(c, str) for c in cfg["setup"])
    services = cfg["services"]
    assert set(services) == {"backend", "frontend"}
    for svc in services.values():
        assert set(svc) == {"cwd", "command", "port"}
        assert isinstance(svc["cwd"], str) and isinstance(svc["command"], str)
        cwd = PurePosixPath(svc["cwd"])
        assert not cwd.is_absolute() and ".." not in cwd.parts
        assert isinstance(svc["port"], int) and 1024 <= svc["port"] <= 65535
    assert set(cfg["preview"]) == {"port"}
    assert cfg["preview"]["port"] in {s["port"] for s in services.values()}
    assert set(cfg["tests"]) == {"backend", "frontend"}
    assert all(isinstance(c, str) for c in cfg["tests"].values())


def test_workspace_yaml():
    check(yaml.safe_load(WORKSPACE.read_text()))


def _bad(**changes):
    cfg = yaml.safe_load(WORKSPACE.read_text())
    cfg.update(changes)
    return cfg


def test_rejects_unknown_key():
    try:
        check(_bad(extra=1))
    except AssertionError:
        return
    raise RuntimeError("unknown key accepted")


def test_rejects_absolute_cwd():
    cfg = _bad()
    cfg["services"]["backend"]["cwd"] = "/abs"
    try:
        check(cfg)
    except AssertionError:
        return
    raise RuntimeError("absolute cwd accepted")


def test_rejects_version_2():
    try:
        check(_bad(version=2))
    except AssertionError:
        return
    raise RuntimeError("version 2 accepted")
