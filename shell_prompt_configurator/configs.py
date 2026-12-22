"""Resolving config names, installing them, and keeping timestamped backups."""

import re
import shutil
import time
import tomllib
from pathlib import Path

from . import DRAFTS_DIR, PRESETS_DIR, USER_CONFIG

BACKUP_GLOB = "starship.toml.lab-*.bak"

# Starting point for `lab new` and for the builder's "default" entry: starship's own
# module order, written out explicitly so there is something to drag around.
STARTER = r'''"$schema" = 'https://starship.rs/config-schema.json'

add_newline = true

format = """
$username\
$hostname\
$directory\
$git_branch\
$git_state\
$git_status\
$golang$nodejs$python$rust$java\
$docker_context$kubernetes\
$cmd_duration\
$line_break\
$jobs$character"""
'''

BASE_COLOURS = {"black", "red", "green", "yellow", "blue", "purple", "cyan", "white"}
KNOWN_COLOURS = BASE_COLOURS | {f"bright-{c}" for c in BASE_COLOURS} | {"prev_fg", "prev_bg", "none"}
ATTRIBUTES = {"bold", "italic", "underline", "dimmed", "inverted", "blink", "strikethrough", "hidden"}

STYLE_RE = re.compile(r"""(?:style\w*\s*=\s*|\]\()(['"]?)([^'"\)\n]*)\1[\)]?""")
PALETTE_KEY_RE = re.compile(r"^\s*([A-Za-z_][\w\-]*)\s*=")


def presets() -> list[Path]:
    return sorted(PRESETS_DIR.glob("*.toml"))


def drafts() -> list[Path]:
    return sorted(DRAFTS_DIR.glob("*.toml"))


def resolve(ref: str | None) -> Path | None:
    """None / 'default' -> starship built-in defaults. 'current' -> ~/.config/starship.toml."""
    if ref in (None, "default"):
        return None
    if ref == "current":
        if not USER_CONFIG.exists():
            raise FileNotFoundError(f"{USER_CONFIG} does not exist yet")
        return USER_CONFIG
    candidate = Path(ref).expanduser()
    if candidate.exists():
        return candidate.resolve()
    for base in (DRAFTS_DIR, PRESETS_DIR):
        hit = base / f"{ref}.toml"
        if hit.exists():
            return hit
    known = [p.stem for p in presets()] + [p.stem for p in drafts()]
    raise FileNotFoundError(f"no config '{ref}' (known: default, current, {', '.join(known)})")


def audit(text: str) -> list[str]:
    """Mistakes starship swallows in silence. The palette ones cost me an evening."""
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return [f"TOML parse error: {exc}"]

    lines = text.splitlines()
    problems = []
    header = next((i for i, ln in enumerate(lines) if ln.startswith("[palettes.")), None)
    decl = next((i for i, ln in enumerate(lines) if re.match(r"^palette\s*=", ln)), None)

    if header is not None and decl is None:
        problems.append("[palettes.*] exists but the root `palette = \"...\"` is missing, "
                        "so none of those colours are ever used")
    elif header is not None and decl > header:
        problems.append(f"line {decl + 1}: `palette = ...` sits after [palettes.*], so TOML reads it "
                        "as a key inside the table. Move it above the header or the whole "
                        "prompt renders colourless.")

    names = set(_palette_keys(lines, header)) | KNOWN_COLOURS | ATTRIBUTES
    for lineno, token in _style_tokens(lines):
        bare = token.split(":", 1)[-1]
        if not bare or bare in names or bare.startswith("#") or bare.isdigit():
            continue
        problems.append(f"line {lineno}: unknown colour '{bare}' - not a palette entry, "
                        "starship ignores the whole style")
    return problems


def _palette_keys(lines: list[str], header: int | None) -> list[str]:
    if header is None:
        return []
    keys = []
    for line in lines[header + 1:]:
        if line.startswith("["):
            break
        match = PALETTE_KEY_RE.match(line)
        if match:
            keys.append(match.group(1))
    return keys


def _style_tokens(lines: list[str]):
    for lineno, line in enumerate(lines, 1):
        if line.lstrip().startswith("#"):
            continue
        for _quote, value in STYLE_RE.findall(line):
            if "$" in value or "(" in value:
                continue
            for token in value.split():
                yield lineno, token


def label(path: Path | None) -> str:
    return "starship defaults" if path is None else path.stem


def new_draft(name: str, source: str | None) -> Path:
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    target = DRAFTS_DIR / f"{name}.toml"
    if target.exists():
        raise FileExistsError(target)
    src = resolve(source) if source else None
    if src is None:
        target.write_text(STARTER)
    else:
        shutil.copyfile(src, target)
    return target


def backups() -> list[Path]:
    return sorted(USER_CONFIG.parent.glob(BACKUP_GLOB), reverse=True)


def install(src: Path) -> tuple[Path, Path | None]:
    USER_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if USER_CONFIG.exists():
        if USER_CONFIG.read_bytes() == src.read_bytes():
            return USER_CONFIG, None
        backup = USER_CONFIG.parent / f"starship.toml.lab-{time.strftime('%Y%m%d-%H%M%S')}.bak"
        shutil.copyfile(USER_CONFIG, backup)
    shutil.copyfile(src, USER_CONFIG)
    return USER_CONFIG, backup


def restore(backup: Path) -> Path:
    shutil.copyfile(backup, USER_CONFIG)
    return USER_CONFIG
