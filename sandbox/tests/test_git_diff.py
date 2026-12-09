import subprocess

import pytest
from worker.git_diff import compute_diff, init_repo


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / "keep.txt").write_text("one\ntwo\nthree\n")
    (app / "gone.txt").write_text("bye\n")
    (app / "node_modules").mkdir()
    (app / "node_modules" / "x.js").write_text("ignored")
    sha = init_repo(app, tmp_path / "base")
    return app, sha, tmp_path / "base"


def by_path(diff):
    return {f["path"]: f for f in diff["files"]}


def test_base_commit_saved_and_empty_diff(repo):
    app, sha, base_file = repo
    assert base_file.read_text().strip() == sha
    diff = compute_diff(app, sha)
    assert diff["files"] == [] and diff["patch"] == "" and diff["status"] == ""
    assert init_repo(app, base_file) == sha  # idempotent


def test_added_modified_deleted_binary_ignored(repo):
    app, sha, _ = repo
    (app / "new.txt").write_text("a\nb\n")
    (app / "keep.txt").write_text("one\nTWO\nthree\nfour\n")
    (app / "gone.txt").unlink()
    (app / "img.bin").write_bytes(b"\x00\x01\x02\xff")
    (app / "node_modules" / "y.js").write_text("ignored too")
    diff = compute_diff(app, sha)
    files = by_path(diff)
    assert set(files) == {"new.txt", "keep.txt", "gone.txt", "img.bin"}
    assert files["new.txt"] | {} == {"path": "new.txt", "status": "added", "added": 2,
                                     "removed": 0, "binary": False}
    assert (files["keep.txt"]["status"], files["keep.txt"]["added"],
            files["keep.txt"]["removed"]) == ("modified", 2, 1)
    assert files["gone.txt"]["status"] == "deleted" and files["gone.txt"]["removed"] == 1
    assert files["img.bin"]["binary"] is True and files["img.bin"]["added"] == 0
    assert diff["added"] == 4 and diff["removed"] == 2
    assert "+four" in diff["patch"] and diff["status"]


def test_diff_survives_commit_in_sandbox(repo):
    app, sha, _ = repo
    (app / "new.txt").write_text("x\n")
    (app / "keep.txt").write_text("changed\n")
    git(app, "add", "-A")
    git(app, "commit", "-m", "agent commit")
    assert set(by_path(compute_diff(app, sha))) == {"new.txt", "keep.txt"}
