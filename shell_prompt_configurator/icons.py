"""Nerd Fonts glyph catalogue, backed by the upstream glyphnames.json (v3.5.1).

Names and codepoints are not invented here - they come from the file vendored in
data/glyphnames.json, refreshable with `lab icons --update`.
"""

import json
from functools import lru_cache

from . import glyphnames

GROUPS = {
    "cod": "Codicons (VS Code)",
    "custom": "Nerd Fonts custom",
    "dev": "Devicons (languages, tools)",
    "extra": "Extra / Pomicons",
    "fa": "Font Awesome",
    "fae": "Font Awesome Extension",
    "iec": "IEC power symbols",
    "indent": "Indentation markers",
    "indentation": "Indentation markers",
    "linux": "Font Logos (distros)",
    "md": "Material Design Icons",
    "oct": "Octicons (GitHub)",
    "pl": "Powerline separators",
    "ple": "Powerline Extra separators",
    "pom": "Pomicons",
    "seti": "Seti-UI file types",
    "weather": "Weather",
}

# Hand-picked shortlist of glyphs that actually earn a place in a prompt.
# Every entry is a real key in glyphnames.json - `lab icons --verify` proves it.
CURATED: dict[str, list[str]] = {
    "powerline": [
        "pl-left_hard_divider", "pl-left_soft_divider",
        "pl-right_hard_divider", "pl-right_soft_divider",
        "ple-left_half_circle_thick", "ple-right_half_circle_thick",
        "ple-lower_left_triangle", "ple-upper_left_triangle",
        "ple-forwardslash_separator", "ple-backslash_separator",
        "ple-flame_thick", "ple-ice_waveform",
        "ple-honeycomb", "ple-trapezoid_top_bottom",
    ],
    "git": [
        "dev-git", "dev-git_branch", "dev-git_commit", "dev-git_merge", "dev-git_pull_request",
        "oct-git_branch", "oct-git_commit", "oct-git_merge", "oct-git_pull_request",
        "oct-git_compare", "oct-repo", "oct-repo_forked", "oct-tag",
        "cod-source_control", "cod-git_stash", "cod-git_merge",
        "fa-code_branch", "fa-code_fork",
        "md-source_branch", "md-source_merge", "md-source_pull",
        "md-arrow_up", "md-arrow_down", "md-arrow_up_down",
    ],
    "status": [
        "oct-check", "oct-x", "oct-alert", "oct-question", "oct-dot_fill",
        "cod-check", "cod-error", "cod-warning", "cod-info", "cod-debug",
        "fa-check", "fa-times", "fa-exclamation_triangle", "fa-lock", "fa-unlock",
        "md-check_circle", "md-close_circle", "md-alert_circle",
        "md-lock", "md-lock_open_variant", "md-timer_outline", "md-clock_outline",
    ],
    "os": [
        "dev-apple", "dev-linux", "dev-windows", "dev-ubuntu", "dev-debian",
        "linux-apple", "linux-debian", "linux-ubuntu", "linux-alpine", "linux-fedora",
        "linux-archlinux", "linux-tux",
        "fa-apple", "fa-linux", "fa-windows",
    ],
    "lang": [
        "dev-go", "dev-python", "dev-nodejs_small", "dev-rust", "dev-java",
        "dev-ruby", "dev-php", "dev-dotnet", "dev-swift", "dev-terminal",
        "seti-go", "seti-python", "seti-javascript", "seti-typescript", "seti-rust",
        "seti-json", "seti-yml", "seti-markdown", "seti-shell", "seti-makefile",
        "md-language_go", "md-language_python", "md-language_typescript",
    ],
    "cloud": [
        "dev-docker", "dev-kubernetes", "dev-aws", "dev-azure", "dev-googlecloud",
        "dev-terraform", "dev-jenkins", "dev-github_badge", "dev-gitlab",
        "md-kubernetes", "md-docker", "md-microsoft_azure", "md-google_cloud",
        "md-aws", "md-cloud_outline", "md-server", "md-database",
        "oct-server", "oct-cloud", "oct-container",
        "seti-docker", "seti-terraform", "dev-helm",
    ],
    "dir": [
        "oct-file_directory", "oct-home", "oct-file_submodule",
        "cod-folder", "cod-folder_opened", "cod-home", "cod-root_folder",
        "fa-folder", "fa-folder_open", "fa-home",
        "md-folder", "md-folder_open", "md-home", "md-briefcase_outline",
        "seti-folder",
    ],
    "shell": [
        "cod-terminal", "cod-terminal_bash", "cod-terminal_powershell", "cod-terminal_cmd",
        "dev-terminal", "md-console", "md-console_line",
        "fa-user", "fa-users", "oct-person", "md-account",
        "md-flash", "md-battery", "md-battery_charging", "md-memory",
    ],
    "arrows": [
        "cod-arrow_right", "cod-arrow_small_right", "cod-chevron_right",
        "fa-angle_right", "fa-angle_double_right", "fa-long_arrow_right",
        "md-chevron_right", "md-chevron_double_right", "md-arrow_right_thin",
        "oct-arrow_right", "oct-chevron_right",
    ],
}


@lru_cache(maxsize=1)
def catalogue() -> dict[str, dict]:
    raw = json.loads(glyphnames().read_text())
    raw.pop("METADATA", None)
    return raw


@lru_cache(maxsize=1)
def metadata() -> dict:
    return json.loads(glyphnames().read_text()).get("METADATA", {})


def get(name: str) -> dict | None:
    return catalogue().get(name)


def group_of(name: str) -> str:
    return name.split("-", 1)[0] if "-" in name else "other"


def search(query: str, group: str | None = None, limit: int = 0) -> list[tuple[str, dict]]:
    q = query.lower().replace("-", "_") if query else ""
    hits = []
    for name, entry in catalogue().items():
        if group and group_of(name) != group:
            continue
        if q and q not in name.lower().replace("-", "_"):
            continue
        hits.append((name, entry))
    hits.sort(key=lambda kv: (len(kv[0]), kv[0]))
    return hits[:limit] if limit else hits


def group_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in catalogue():
        counts[group_of(name)] = counts.get(group_of(name), 0) + 1
    return dict(sorted(counts.items()))
