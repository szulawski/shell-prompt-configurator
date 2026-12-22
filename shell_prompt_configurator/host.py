"""What machine this is: OS, package manager, shell, terminal. Drives every install hint."""

import os
import platform
import shutil
from functools import lru_cache
from pathlib import Path

# Order matters: on Linux a user who installed Homebrew chose it on purpose.
MANAGERS = ("brew", "apt", "dnf", "pacman", "zypper", "apk")
BINARIES = {"apt": "apt-get"}
INSTALL = {
    "brew": "brew install",
    "apt": "sudo apt install",
    "dnf": "sudo dnf install",
    "pacman": "sudo pacman -S",
    "zypper": "sudo zypper install",
    "apk": "sudo apk add",
}

HOME = Path.home()
XDG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))

# shell -> (rc file, line that wires starship in, marker to look for)
SHELLS = {
    "zsh": (HOME / ".zshrc", 'eval "$(starship init zsh)"', "starship init zsh"),
    "bash": (HOME / ".bashrc", 'eval "$(starship init bash)"', "starship init bash"),
    "fish": (XDG / "fish" / "config.fish", "starship init fish | source", "starship init fish"),
    "pwsh": (XDG / "powershell" / "Microsoft.PowerShell_profile.ps1",
             "Invoke-Expression (&starship init powershell)", "starship init powershell"),
}

# terminal config -> the line that names its font
TERMINAL_FONTS = {
    "ghostty": (XDG / "ghostty" / "config", "font-family"),
    "kitty": (XDG / "kitty" / "kitty.conf", "font_family"),
    "alacritty": (XDG / "alacritty" / "alacritty.toml", "family"),
}


@lru_cache(maxsize=1)
def os_name() -> str:
    system = platform.system()
    if system == "Darwin":
        return "macos"
    if system == "Linux":
        try:
            if "microsoft" in Path("/proc/version").read_text().lower():
                return "wsl"
        except OSError:
            pass
        return "linux"
    return system.lower()


@lru_cache(maxsize=1)
def distro() -> str:
    if os_name() == "macos":
        return f"macOS {platform.mac_ver()[0]}"
    try:
        return platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        return platform.system()


@lru_cache(maxsize=1)
def manager() -> str | None:
    if "SHELL_PROMPT_CONFIGURATOR_PM" in os.environ:  # override for testing hints, empty means none
        return os.environ["SHELL_PROMPT_CONFIGURATOR_PM"] or None
    return next((m for m in MANAGERS if shutil.which(BINARIES.get(m, m))), None)


def shell() -> str:
    name = Path(os.environ.get("SHELL") or "sh").name
    return "pwsh" if name in ("pwsh", "powershell") else name


def shell_binary() -> str:
    return os.environ.get("SHELL") or shutil.which("zsh") or shutil.which("bash") or "/bin/sh"


def install_hint(pkgs: dict[str, str], pm: str | None = None) -> str:
    """One install line for this machine. `pkgs` maps a manager to a package name;
    `any` is a full command that works everywhere. Homebrew is the fallback because
    it runs on Linux too."""
    pm = pm if pm is not None else manager()
    if pm and pkgs.get(pm):
        return f"{INSTALL[pm]} {pkgs[pm]}"
    if pkgs.get("any"):
        return pkgs["any"]
    if pkgs.get("brew"):
        return f"brew install {pkgs['brew']}" if pm == "brew" else f"with Homebrew: brew install {pkgs['brew']}"
    return ""


def summary() -> dict:
    return {"os": os_name(), "distro": distro(), "manager": manager(), "shell": shell()}


if __name__ == "__main__":
    print(summary())
