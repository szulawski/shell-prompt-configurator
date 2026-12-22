"""Throwaway git repositories, one per prompt-relevant state.

Everything is built locally under ~/.cache/shell-prompt-configurator - no network, no remotes
you do not own. Global hooks (gitleaks etc.) are disabled inside fixtures.
"""

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import FIXTURES, NOHOOKS

MANIFEST = FIXTURES / "_manifest"  # kept outside the repos so it never shows up as untracked


def _git(root: Path, *args: str, check=True) -> subprocess.CompletedProcess:
    cmd = [
        "git",
        "-c", f"core.hooksPath={NOHOOKS}",
        "-c", "commit.gpgsign=false",
        "-c", "tag.gpgsign=false",
        "-c", "user.name=Shell Prompt Configurator",
        "-c", "user.email=lab@example.invalid",
        "-c", "init.defaultBranch=main",
        "-c", "advice.detachedHead=false",
        "-c", "protocol.file.allow=always",
        "-C", str(root),
        *args,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _seed(root: Path) -> None:
    """A repo with one commit and a couple of tracked files."""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _write(root / "README.md", "# fixture\n")
    _write(root / "src" / "app.py", "def main():\n    return 0\n")
    _write(root / "keep.txt", "keep\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")


def _with_upstream(root: Path, ahead: int, behind: int) -> Path:
    """Clone from a local bare remote, then desync it. Returns the work tree."""
    bare = root / "origin.git"
    seed = root / "_seed"
    work = root / "work"
    _seed(seed)
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(bare)], check=True,
                   capture_output=True, text=True)
    subprocess.run(["git", "-c", f"core.hooksPath={NOHOOKS}", "clone", "-q", str(bare), str(work)],
                   check=True, capture_output=True, text=True)

    for i in range(behind):
        _write(seed / f"remote-{i}.txt", f"remote {i}\n")
        _git(seed, "add", "-A")
        _git(seed, "commit", "-q", "-m", f"remote commit {i}")
    if behind:
        _git(seed, "push", "-q", str(bare), "main")

    for i in range(ahead):
        _write(work / f"local-{i}.txt", f"local {i}\n")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", f"local commit {i}")

    _git(work, "fetch", "-q", "origin")
    shutil.rmtree(seed, ignore_errors=True)
    return work


# --------------------------------------------------------------------------- builders
# Each builder receives the fixture root and returns the path the prompt renders for.

def b_plain(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _write(root / "notes.txt", "no git here\n")
    return root


def b_clean(root: Path) -> Path:
    _seed(root)
    return root


def b_dirty(root: Path) -> Path:
    _seed(root)
    _write(root / "README.md", "# fixture\n\nedited without staging\n")
    return root


def b_untracked(root: Path) -> Path:
    _seed(root)
    _write(root / "scratch.log", "untracked\n")
    return root


def b_staged(root: Path) -> Path:
    _seed(root)
    _write(root / "src" / "app.py", "def main():\n    return 1\n")
    _git(root, "add", "-A")
    return root


def b_mixed(root: Path) -> Path:
    _seed(root)
    _write(root / "staged.txt", "staged\n")
    _git(root, "add", "staged.txt")
    _write(root / "README.md", "# fixture\n\nmodified\n")
    _git(root, "rm", "-q", "keep.txt")
    _git(root, "mv", "src/app.py", "src/main.py")
    _write(root / "untracked.tmp", "untracked\n")
    return root


def b_ahead(root: Path) -> Path:
    return _with_upstream(root, ahead=2, behind=0)


def b_behind(root: Path) -> Path:
    return _with_upstream(root, ahead=0, behind=3)


def b_diverged(root: Path) -> Path:
    return _with_upstream(root, ahead=1, behind=2)


def b_stale(root: Path) -> Path:
    """Behind upstream *and* last fetched three days ago - the honest 'outdated'."""
    work = _with_upstream(root, ahead=0, behind=2)
    fetch_head = work / ".git" / "FETCH_HEAD"
    if fetch_head.exists():
        old = time.time() - 3 * 24 * 3600
        os.utime(fetch_head, (old, old))
    return work


def b_stashed(root: Path) -> Path:
    _seed(root)
    _write(root / "README.md", "# fixture\n\nwip\n")
    _git(root, "stash", "push", "-q", "-m", "wip")
    return root


def b_conflicted(root: Path) -> Path:
    _seed(root)
    _git(root, "checkout", "-q", "-b", "feature")
    _write(root / "README.md", "# fixture\n\nfeature side\n")
    _git(root, "commit", "-q", "-am", "feature change")
    _git(root, "checkout", "-q", "main")
    _write(root / "README.md", "# fixture\n\nmain side\n")
    _git(root, "commit", "-q", "-am", "main change")
    _git(root, "merge", "feature", check=False)
    return root


def b_rebasing(root: Path) -> Path:
    _seed(root)
    _git(root, "checkout", "-q", "-b", "feature")
    _write(root / "README.md", "# fixture\n\nfeature side\n")
    _git(root, "commit", "-q", "-am", "feature change")
    _git(root, "checkout", "-q", "main")
    _write(root / "README.md", "# fixture\n\nmain side\n")
    _git(root, "commit", "-q", "-am", "main change")
    _git(root, "checkout", "-q", "feature")
    _git(root, "rebase", "main", check=False)
    return root


def b_detached(root: Path) -> Path:
    _seed(root)
    _write(root / "second.txt", "second\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "second")
    head = _git(root, "rev-parse", "HEAD~1").stdout.strip()
    _git(root, "checkout", "-q", head)
    return root


def b_tagged(root: Path) -> Path:
    _seed(root)
    _git(root, "tag", "-a", "v1.2.3", "-m", "release 1.2.3")
    _git(root, "checkout", "-q", "v1.2.3")
    return root


def b_longbranch(root: Path) -> Path:
    _seed(root)
    _git(root, "checkout", "-q", "-b", "feature/ABC-1234-rework-the-onboarding-flow-for-new-accounts")
    return root


def b_deep(root: Path) -> Path:
    _seed(root)
    deep = root / "services" / "platform" / "backstage" / "packages" / "hub" / "src" / "plugins"
    _write(deep / "index.ts", "export {};\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "deep tree")
    return deep


def b_polyglot(root: Path) -> Path:
    _seed(root)
    _write(root / "go.mod", "module example.com/facade\n\ngo 1.23\n")
    _write(root / "package.json", '{\n  "name": "devportal",\n  "version": "1.4.0"\n}\n')
    _write(root / "pyproject.toml", '[project]\nname = "tooling"\nversion = "0.3.0"\n')
    _write(root / "Dockerfile", "FROM alpine:3.20\n")
    _write(root / "main.tf", 'terraform {\n  required_version = ">= 1.6"\n}\n')
    _write(root / "Chart.yaml", "apiVersion: v2\nname: demo\nversion: 0.1.0\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "polyglot")
    return root


def b_readonly(root: Path) -> Path:
    _seed(root)
    ro = root / "locked"
    ro.mkdir(exist_ok=True)
    _write(ro / "file.txt", "x\n")
    ro.chmod(0o500)
    return ro


BUILDERS = {
    "plain": b_plain,
    "clean": b_clean,
    "dirty": b_dirty,
    "untracked": b_untracked,
    "staged": b_staged,
    "mixed": b_mixed,
    "ahead": b_ahead,
    "behind": b_behind,
    "diverged": b_diverged,
    "stale": b_stale,
    "stashed": b_stashed,
    "conflicted": b_conflicted,
    "rebasing": b_rebasing,
    "detached": b_detached,
    "tagged": b_tagged,
    "longbranch": b_longbranch,
    "deep": b_deep,
    "polyglot": b_polyglot,
    "readonly": b_readonly,
}


# --------------------------------------------------------------------------- scenarios

@dataclass(frozen=True)
class Scenario:
    name: str
    desc: str
    fixture: str | None            # None -> $HOME
    args: dict = field(default_factory=dict)
    tags: tuple = ()


SCENARIOS: list[Scenario] = [
    Scenario("home", "home directory, no repo", None, {}, ("basic",)),
    Scenario("plain", "plain directory, no git", "plain", {}, ("basic",)),
    Scenario("clean", "git repo, clean tree", "clean", {}, ("basic", "git")),
    Scenario("dirty", "tracked file modified", "dirty", {}, ("git",)),
    Scenario("untracked", "untracked file only", "untracked", {}, ("git",)),
    Scenario("staged", "changes staged", "staged", {}, ("git",)),
    Scenario("mixed", "staged + modified + deleted + renamed + untracked", "mixed", {}, ("git",)),
    Scenario("ahead", "2 commits ahead of upstream", "ahead", {}, ("git", "sync")),
    Scenario("behind", "3 commits behind upstream (outdated)", "behind", {}, ("git", "sync")),
    Scenario("diverged", "1 ahead / 2 behind", "diverged", {}, ("git", "sync")),
    Scenario("stale", "behind upstream, last fetched 3 days ago", "stale", {}, ("git", "sync")),
    Scenario("stashed", "stash entry present", "stashed", {}, ("git",)),
    Scenario("conflicted", "merge conflict in progress", "conflicted", {}, ("git", "state")),
    Scenario("rebasing", "rebase in progress", "rebasing", {}, ("git", "state")),
    Scenario("detached", "detached HEAD", "detached", {}, ("git", "state")),
    Scenario("tagged", "detached at tag v1.2.3", "tagged", {}, ("git", "state")),
    Scenario("longbranch", "very long branch name", "longbranch", {}, ("git", "layout")),
    Scenario("deep", "deeply nested path", "deep", {}, ("layout",)),
    Scenario("readonly", "read-only directory", "readonly", {}, ("layout",)),
    Scenario("polyglot", "go + node + python + terraform + docker + helm", "polyglot", {}, ("lang",)),
    Scenario("error", "last command exited 130", "clean", {"status": 130}, ("shell",)),
    Scenario("slow", "last command took 9.5s", "clean", {"cmd_duration": 9500}, ("shell",)),
    Scenario("jobs", "3 background jobs", "clean", {"jobs": 3}, ("shell",)),
    Scenario("narrow", "60-column terminal", "deep", {"width": 60}, ("layout",)),
]

BY_NAME = {s.name: s for s in SCENARIOS}
ALL_TAGS = sorted({t for s in SCENARIOS for t in s.tags})


def ensure(fixture: str, force: bool = False) -> Path:
    """Build (or reuse) a fixture and return the path the prompt should render for."""
    if fixture not in BUILDERS:
        raise KeyError(f"unknown fixture: {fixture}")
    NOHOOKS.mkdir(parents=True, exist_ok=True)
    MANIFEST.mkdir(parents=True, exist_ok=True)
    root = FIXTURES / fixture
    marker = MANIFEST / fixture
    if marker.exists() and root.exists() and not force:
        return Path(marker.read_text().strip())
    _purge(root)
    root.mkdir(parents=True, exist_ok=True)
    target = BUILDERS[fixture](root)
    marker.write_text(str(target))
    return target


def path_for(scenario: Scenario, force: bool = False) -> Path:
    if scenario.fixture is None:
        return Path.home()
    return ensure(scenario.fixture, force=force)


def _purge(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        if p.is_dir():
            try:
                p.chmod(0o700)
            except OSError:
                pass
    shutil.rmtree(root, ignore_errors=True)


def clean_all() -> None:
    for child in (FIXTURES.exists() and FIXTURES.iterdir() or []):
        _purge(child)
    shutil.rmtree(FIXTURES, ignore_errors=True)


def select(names: list[str] | None, tags: list[str] | None) -> list[Scenario]:
    if names:
        missing = [n for n in names if n not in BY_NAME]
        if missing:
            raise KeyError(f"unknown scenario(s): {', '.join(missing)}")
        return [BY_NAME[n] for n in names]
    if tags:
        return [s for s in SCENARIOS if set(tags) & set(s.tags)]
    return list(SCENARIOS)
