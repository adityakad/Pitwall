"""Vercel builds the website when `ignoreCommand` ends with 1 and skips it with 0. Any other code
fails the deployment, and git ends with 128 when the last deployed commit is not in the ten that
Vercel fetches."""

import json
import subprocess
from pathlib import Path

import pytest

COMMAND = json.loads((Path(__file__).parents[1] / "web/vercel.json").read_text())["ignoreCommand"]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "web").mkdir()
    commit(tmp_path, "web/page.tsx", "first")
    return tmp_path


def git(repo: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", *who, *args], cwd=repo, check=True, capture_output=True)
    return done.stdout.decode().strip()


def commit(repo: Path, file: str, message: str) -> str:
    (repo / file).write_text(message)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def ignored(repo: Path, deployed: str | None) -> int:
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin"}
    if deployed:
        env["VERCEL_GIT_PREVIOUS_SHA"] = deployed
    return subprocess.run(
        ["sh", "-c", COMMAND], cwd=repo / "web", env=env, capture_output=True
    ).returncode


def test_the_website_is_built_when_it_changed_since_the_last_deployment(repo: Path):
    deployed = git(repo, "rev-parse", "HEAD")
    commit(repo, "web/page.tsx", "a new page")
    commit(repo, "README.md", "a word about it")
    assert ignored(repo, deployed) == 1
    assert ignored(repo, None) == 0  # the last commit alone changed nothing in web/


def test_the_website_is_skipped_when_told_to(repo: Path):
    deployed = git(repo, "rev-parse", "HEAD")
    commit(repo, "web/page.tsx", "half a page\n\n[skip deploy]")
    assert ignored(repo, deployed) == 0


def test_the_website_is_built_when_the_last_deployment_is_out_of_reach(repo: Path):
    commit(repo, "README.md", "after many commits")
    assert ignored(repo, "0123456789012345678901234567890123456789") == 1
