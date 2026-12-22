"""shell-prompt-configurator: preview, compare and tweak Starship prompts against real git states."""

import os
from pathlib import Path

# Shipped with the package, read-only once installed with pipx.
ROOT = Path(__file__).resolve().parent
PRESETS_DIR = ROOT / "presets"
RECIPES_DIR = ROOT / "recipes"
BUNDLED_GLYPHNAMES = ROOT / "data" / "glyphnames.json"

# Yours: drafts and a refreshed glyph catalogue live outside the install.
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "shell-prompt-configurator"
DRAFTS_DIR = Path(os.environ.get("SHELL_PROMPT_CONFIGURATOR_DRAFTS", DATA_HOME / "drafts"))
USER_GLYPHNAMES = DATA_HOME / "glyphnames.json"

CACHE = Path(os.environ.get("SHELL_PROMPT_CONFIGURATOR_CACHE", Path.home() / ".cache" / "shell-prompt-configurator"))
FIXTURES = CACHE / "fixtures"
NOHOOKS = CACHE / "nohooks"

USER_CONFIG = Path(os.environ.get("STARSHIP_CONFIG_HOME", Path.home() / ".config")) / "starship.toml"

__version__ = "0.2.0"


def glyphnames() -> Path:
    """`lab icons --update` writes a newer copy to DATA_HOME, which then wins."""
    return USER_GLYPHNAMES if USER_GLYPHNAMES.exists() else BUNDLED_GLYPHNAMES
