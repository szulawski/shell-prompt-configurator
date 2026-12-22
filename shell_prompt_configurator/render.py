"""Invoke the real `starship` binary so previews are truthful, not simulated."""

import os
import re
import shutil
import subprocess
import tomllib
import unicodedata
from pathlib import Path

from . import CACHE

ANSI_RE = re.compile(r"\x1b\[[0-9;:?]*[a-zA-Z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
ZSH_ESCAPES = re.compile(r"%[{}]")
BASH_ESCAPES = re.compile(r"\\[\[\]]")

# A path that will never exist -> starship falls back to its built-in defaults.
NO_CONFIG = CACHE / "__no_such_config__.toml"


class StarshipMissing(RuntimeError):
    pass


def binary() -> str:
    exe = shutil.which("starship")
    if not exe:
        raise StarshipMissing("`starship` not found on PATH - see https://starship.rs/guide/")
    return exe


def version() -> str:
    out = subprocess.run([binary(), "--version"], capture_output=True, text=True, timeout=10)
    return out.stdout.strip().splitlines()[0] if out.stdout else "unknown"


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def strip_shell_escapes(text: str) -> str:
    return BASH_ESCAPES.sub("", ZSH_ESCAPES.sub("", text))


def visible_width(text: str) -> int:
    width = 0
    for ch in strip_ansi(strip_shell_escapes(text)):
        if unicodedata.combining(ch) or ch in "\r\n" or unicodedata.category(ch) == "Cf":
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def _env(config: Path | None, shell: str | None) -> dict:
    env = dict(os.environ)
    env["STARSHIP_CONFIG"] = str(config) if config else str(NO_CONFIG)
    env["STARSHIP_CACHE"] = str(CACHE / "starship-cache")
    env["STARSHIP_LOG"] = "error"
    env.setdefault("TERM", "xterm-256color")
    env.pop("STARSHIP_SESSION_KEY", None)
    # Without STARSHIP_SHELL starship emits plain ANSI instead of %{..%} / \[..\]
    env.pop("STARSHIP_SHELL", None)
    if shell:
        env["STARSHIP_SHELL"] = shell
    return env


def _args(path: Path, status: int, cmd_duration: int, jobs: int, width: int, keymap: str) -> list[str]:
    return [
        "--path", str(path),
        "--logical-path", str(path),
        "--status", str(status),
        "--cmd-duration", str(cmd_duration),
        "--jobs", str(jobs),
        "--terminal-width", str(width),
        "--keymap", keymap,
    ]


def _run(subcmd: list[str], config, path, *, status=0, cmd_duration=0, jobs=0,
         width=120, keymap="viins", shell=None, timeout=25) -> str:
    cmd = [binary(), *subcmd, *_args(Path(path), status, cmd_duration, jobs, width, keymap)]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=_env(config, shell), timeout=timeout)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"starship {' '.join(subcmd)} failed ({proc.returncode}): {detail}")
    if proc.stderr.strip():
        # config errors are reported on stderr while the prompt still renders
        return proc.stdout + f"\n\x1b[31m! {proc.stderr.strip()}\x1b[0m"
    return proc.stdout


ERROR_MARKER = "\x1b[31m! "


def split_error(out: str) -> tuple[str, str]:
    """Separate the rendered prompt from the config error _run appended to it."""
    if ERROR_MARKER not in out:
        return out, ""
    body, _, msg = out.partition(ERROR_MARKER)
    return body.rstrip("\n"), msg.replace("\x1b[0m", "").strip()


def prompt(config, path, **kw) -> str:
    return _run(["prompt"], config, path, **kw)


def right_prompt(config, path, **kw) -> str:
    return _run(["prompt", "--right"], config, path, **kw)


def module(name: str, config, path, **kw) -> str:
    return _run(["module", name], config, path, **kw)


def explain(config, path, **kw) -> str:
    return _run(["explain"], config, path, **kw)


_DEFAULTS: dict = {}


def defaults() -> dict:
    """Starship's built-in config, straight from the binary. Cached for the process."""
    if not _DEFAULTS:
        env = _env(None, None)
        out = subprocess.run([binary(), "print-config"], capture_output=True, text=True,
                             env=env, timeout=20)
        _DEFAULTS.update(tomllib.loads(out.stdout) if out.returncode == 0 else {})
    return _DEFAULTS


def list_modules() -> list[str]:
    out = subprocess.run([binary(), "module", "--list"], capture_output=True, text=True, timeout=15)
    names = []
    for line in out.stdout.splitlines():
        line = line.strip()
        if line.isidentifier():  # skips headings and the '------' separator
            names.append(line)
    return names
