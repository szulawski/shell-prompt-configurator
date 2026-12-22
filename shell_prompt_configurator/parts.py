"""What each prompt segment shows, when it shows up, and what it needs installed.

A starship module that renders nothing is indistinguishable from a module you
configured wrong. Three separate reasons produce the same blank output:

  1. the module is disabled in starship's own defaults
  2. the tool it reports on is not installed
  3. the tool is installed but has nothing to report here

This module names all three. The prose is hand-written; `disabled`, the symbol
and the detection rules are read out of `starship print-config` so they cannot
drift from the installed binary.
"""

import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import host, render

# Short, because the page re-reads it whenever the tab regains focus: a tool
# installed in another window should turn green without a server restart.
PROBE_TTL = 5.0


@dataclass(frozen=True)
class Need:
    """A binary the module shells out to, and its package name per manager.
    `any` is a full command that works on every OS (mise, rustup, an install script)."""
    binary: str
    brew: str = ""
    apt: str = ""
    dnf: str = ""
    pacman: str = ""
    any: str = ""

    def install(self, pm: str | None = None) -> str:
        pkgs = {k: v for k, v in vars(self).items() if k != "binary" and v}
        return host.install_hint(pkgs, pm)


def _docker_context_set() -> bool:
    """What starship reads, without shelling out to a docker CLI that can hang."""
    if os.environ.get("DOCKER_CONTEXT") or os.environ.get("DOCKER_HOST"):
        return True
    cfg = Path(os.environ.get("DOCKER_CONFIG", Path.home() / ".docker")) / "config.json"
    try:
        return json.loads(cfg.read_text()).get("currentContext", "default") != "default"
    except (OSError, ValueError):
        return False


@dataclass(frozen=True)
class Part:
    module: str
    title: str            # what it is, in the words of someone reading a prompt
    shows: str            # one sentence, present tense, about the output
    group: str
    needs: tuple[Need, ...] = ()
    check_cmd: tuple[str, ...] = ()   # must exit 0 and print something
    check_file: str = ""              # ...or this must exist
    check_env: tuple[str, ...] = ()   # ...or one of these must be set
    check_fn: Callable[[], bool] | None = None   # ...or this returns True
    unconfigured: str = ""            # what to do when the check fails
    appears: str = ""                 # overrides the generated detection line
    extra: dict = field(default_factory=dict)   # keys written alongside `disabled = false`


def _lang(module: str, title: str, shows: str, need: Need) -> Part:
    return Part(module, title, shows, "Languages and runtimes", (need,))


def _mise(binary: str, tool: str) -> Need:
    return Need(binary, any=f"mise use -g {tool}")

CATALOGUE: tuple[Part, ...] = (
    # ------------------------------------------------------------- where am I
    Part("directory", "current folder", "The path you are standing in, shortened to the last few segments.",
         "Where am I", appears="always"),
    Part("hostname", "machine name", "The host you are on. By default only over SSH, which is the point of it.",
         "Where am I", appears="over SSH, or always with `ssh_only = false`"),
    Part("username", "user name", "Who you are logged in as. Shown for root, over SSH, or when it is not your login user.",
         "Where am I", appears="as root, over SSH, or when $USER is not the login user"),
    Part("os", "operating system", "A logo for the OS you are on. Useful when you SSH into a zoo.", "Where am I"),
    Part("shell", "which shell", "zsh, bash, fish. Worth having only if you switch between them.", "Where am I"),
    Part("container", "inside a container", "Flags that this shell is in a container rather than on your machine.",
         "Where am I", appears="inside a container"),
    Part("shlvl", "nesting depth", "How many shells deep you are. Stops you exiting the wrong one.", "Where am I"),
    Part("localip", "local IP", "The machine's local IPv4 address, by default only over SSH.", "Where am I",
         appears="always when enabled, by default only over SSH"),

    # --------------------------------------------------------------------- git
    Part("git_branch", "branch name", "The branch you are on, or the ref when you are detached.",
         "Git", appears="in a git repository"),
    Part("git_status", "what changed", "Staged, modified, deleted, untracked, stashed and conflicted counts.",
         "Git", appears="in a git repository with something to report"),
    Part("git_state", "mid-operation", "REBASING, MERGING, BISECTING and how far through you are.",
         "Git", appears="during a rebase, merge, bisect, cherry-pick or revert"),
    Part("git_commit", "commit hash", "The short SHA, and the tag when you are sitting on one.",
         "Git", appears="when detached, or always with `only_detached = false`"),
    Part("git_metrics", "lines changed", "Added and deleted line counts for the working tree.",
         "Git", appears="in a git repository with uncommitted changes"),

    # ---------------------------------------------------------------- runtimes
    _lang("golang", "Go version", "The Go toolchain version this project resolves to.", _mise("go", "go@latest")),
    _lang("nodejs", "Node version", "The Node version on PATH, marked red when the project asks for another one.",
          _mise("node", "node@lts")),
    _lang("python", "Python version", "The interpreter version, plus the virtualenv name when one is active.",
          _mise("python3", "python@latest")),
    _lang("rust", "Rust version", "The rustc version for this project.",
          Need("rustc", any="curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh")),
    _lang("java", "Java version", "The JDK version this project resolves to.", _mise("java", "java@temurin-21")),
    _lang("ruby", "Ruby version", "The Ruby version this project resolves to.", _mise("ruby", "ruby@latest")),
    _lang("php", "PHP version", "The PHP version on PATH.",
          Need("php", brew="php", apt="php-cli", dnf="php-cli", pacman="php")),
    _lang("dotnet", "dotnet version", "The .NET SDK version for this project.",
          Need("dotnet", brew="--cask dotnet-sdk", pacman="dotnet-sdk")),
    _lang("deno", "Deno version", "The Deno version on PATH.",
          Need("deno", brew="deno", pacman="deno", any="curl -fsSL https://deno.land/install.sh | sh")),
    _lang("bun", "Bun version", "The Bun version on PATH.",
          Need("bun", brew="oven-sh/bun/bun", any="curl -fsSL https://bun.sh/install | bash")),
    _lang("zig", "Zig version", "The Zig version on PATH.", Need("zig", brew="zig", pacman="zig")),
    _lang("lua", "Lua version", "The Lua version on PATH.",
          Need("lua", brew="lua", apt="lua5.4", dnf="lua", pacman="lua")),
    _lang("elixir", "Elixir version", "Elixir and the Erlang/OTP release under it.",
          Need("elixir", brew="elixir", apt="elixir", dnf="elixir", pacman="elixir")),
    _lang("swift", "Swift version", "The Swift version on PATH.",
          Need("swift", any="xcode-select --install" if host.os_name() == "macos"
               else "swiftly, from https://www.swift.org/install/linux/")),
    _lang("kotlin", "Kotlin version", "The Kotlin compiler version.", Need("kotlinc", brew="kotlin", pacman="kotlin")),
    _lang("haskell", "GHC version", "The GHC version this project resolves to.",
          Need("ghc", any="curl --proto '=https' --tlsv1.2 -sSf https://get-ghcup.haskell.org | sh")),
    Part("buf", "Buf version", "The buf CLI version, for protobuf projects.", "Languages and runtimes",
         (Need("buf", brew="bufbuild/buf/buf"),)),
    Part("c", "C compiler", "The C compiler name and version, from cc, gcc or clang.", "Languages and runtimes",
         (Need("cc", apt="build-essential", dnf="gcc", pacman="gcc", any="xcode-select --install"),)),
    Part("cpp", "C++ compiler", "The C++ compiler name and version, from c++, g++ or clang++.", "Languages and runtimes",
         (Need("c++", apt="build-essential", dnf="gcc-c++", pacman="gcc", any="xcode-select --install"),)),
    Part("cmake", "CMake version", "The CMake version on PATH.", "Languages and runtimes",
         (Need("cmake", brew="cmake", apt="cmake", dnf="cmake", pacman="cmake"),)),
    Part("cobol", "COBOL version", "The GnuCOBOL compiler version.", "Languages and runtimes",
         (Need("cobc", brew="gnucobol", apt="gnucobol", dnf="gnucobol"),)),
    Part("crystal", "Crystal version", "The Crystal version on PATH.", "Languages and runtimes",
         (Need("crystal", brew="crystal", pacman="crystal"),)),
    Part("daml", "Daml SDK version", "The Daml SDK version.", "Languages and runtimes",
         (Need("daml", any="curl -sSL https://get.daml.com/ | sh"),)),
    Part("dart", "Dart version", "The Dart SDK version on PATH.", "Languages and runtimes",
         (Need("dart", brew="dart-sdk"),)),
    Part("elm", "Elm version", "The Elm compiler version.", "Languages and runtimes",
         (Need("elm", brew="elm", any="npm install -g elm"),)),
    Part("erlang", "Erlang/OTP version", "The Erlang/OTP version on PATH.", "Languages and runtimes",
         (Need("erl", brew="erlang", apt="erlang", dnf="erlang", pacman="erlang"),)),
    Part("fennel", "Fennel version", "The Fennel version on PATH.", "Languages and runtimes",
         (Need("fennel", brew="fennel", any="luarocks install fennel"),)),
    Part("fortran", "Fortran compiler", "The Fortran compiler name and version, from gfortran or flang.", "Languages and runtimes",
         (Need("gfortran", brew="gcc", apt="gfortran", dnf="gcc-gfortran", pacman="gcc-fortran"),)),
    Part("gleam", "Gleam version", "The Gleam version on PATH.", "Languages and runtimes",
         (Need("gleam", brew="gleam", pacman="gleam"),)),
    Part("gradle", "Gradle version", "The Gradle version, read from the project's Gradle wrapper.", "Languages and runtimes"),
    Part("haxe", "Haxe version", "The Haxe compiler version.", "Languages and runtimes",
         (Need("haxe", brew="haxe", apt="haxe", dnf="haxe", pacman="haxe"),)),
    Part("julia", "Julia version", "The Julia version on PATH.", "Languages and runtimes",
         (Need("julia", brew="julia", pacman="julia", any="curl -fsSL https://install.julialang.org | sh"),)),
    Part("maven", "Maven version", "The Apache Maven version.", "Languages and runtimes",
         (Need("mvn", brew="maven", apt="maven", dnf="maven", pacman="maven"),)),
    Part("meson", "Meson project", "The name of the Meson project whose developer environment you are in.", "Languages and runtimes",
         appears="inside a meson devenv shell"),
    Part("mojo", "Mojo version", "The Mojo version on PATH.", "Languages and runtimes",
         (Need("mojo", any="pip install mojo"),)),
    Part("nim", "Nim version", "The Nim compiler version.", "Languages and runtimes",
         (Need("nim", brew="nim", apt="nim", pacman="nim"),)),
    Part("ocaml", "OCaml version", "The OCaml version, plus the active opam switch.", "Languages and runtimes",
         (Need("ocaml", brew="ocaml", apt="ocaml", dnf="ocaml", pacman="ocaml"),)),
    Part("odin", "Odin version", "The Odin compiler version.", "Languages and runtimes",
         (Need("odin", brew="odin", pacman="odin"),)),
    Part("opa", "OPA version", "The Open Policy Agent version, for Rego policy files.", "Languages and runtimes",
         (Need("opa", brew="opa"),)),
    Part("perl", "Perl version", "The Perl version on PATH.", "Languages and runtimes",
         (Need("perl", brew="perl", apt="perl", dnf="perl", pacman="perl"),)),
    Part("purescript", "PureScript version", "The PureScript compiler version.", "Languages and runtimes",
         (Need("purs", brew="purescript", any="npm install -g purescript"),)),
    Part("quarto", "Quarto version", "The Quarto version on PATH.", "Languages and runtimes",
         (Need("quarto", brew="--cask quarto"),)),
    Part("raku", "Raku version", "The Raku version and the virtual machine it runs on.", "Languages and runtimes",
         (Need("raku", brew="rakudo", apt="rakudo", dnf="rakudo", pacman="rakudo"),)),
    Part("red", "Red version", "The Red language version.", "Languages and runtimes",
         (Need("red", any="download a binary from https://www.red-lang.org/p/download.html"),)),
    Part("rlang", "R version", "The R version on PATH.", "Languages and runtimes",
         (Need("R", brew="r", apt="r-base", dnf="R", pacman="r"),)),
    Part("scala", "Scala version", "The Scala compiler version.", "Languages and runtimes",
         (Need("scalac", brew="scala"),)),
    Part("solidity", "Solidity version", "The solc compiler version, for Solidity contracts.", "Languages and runtimes",
         (Need("solc", brew="solidity"),)),
    Part("typst", "Typst version", "The Typst version on PATH.", "Languages and runtimes",
         (Need("typst", brew="typst", pacman="typst", any="cargo install --locked typst-cli"),)),
    Part("vlang", "V version", "The V language version.", "Languages and runtimes",
         (Need("v", brew="vlang"),)),
    Part("xmake", "xmake version", "The xmake build tool version.", "Languages and runtimes",
         (Need("xmake", brew="xmake", pacman="xmake"),)),
    Part("package", "package version", "The version field out of package.json, Cargo.toml, pyproject.toml and friends. "
         "No tool needed, it reads the file.", "Languages and runtimes"),

    # ----------------------------------------------------------- cloud & infra
    Part("kubernetes", "cluster context", "Which cluster kubectl is pointed at, and the namespace.",
         "Cloud and infrastructure", (Need("kubectl", brew="kubectl", pacman="kubectl"),),
         check_cmd=("kubectl", "config", "current-context"),
         unconfigured="kubectl has no current context, so this renders blank. "
                      "Set one: kubectl config use-context <name>",
         appears="everywhere once enabled, or only in chosen folders via `detect_folders`"),
    Part("gcloud", "GCP project", "The active gcloud configuration, project and region.",
         "Cloud and infrastructure", (Need("gcloud", brew="--cask google-cloud-sdk"),),
         check_file="~/.config/gcloud/active_config",
         unconfigured="No active gcloud config. Run: gcloud init",
         appears="when ~/.config/gcloud/active_config exists"),
    Part("azure", "Azure subscription", "The subscription your az CLI is logged into. Names are long, alias them.",
         "Cloud and infrastructure", (Need("az", brew="azure-cli"),),
         check_file="~/.azure/azureProfile.json",
         unconfigured="Not logged in. Run: az login",
         appears="when ~/.azure/azureProfile.json has a subscription"),
    Part("aws", "AWS profile", "The active profile and region.",
         "Cloud and infrastructure", (Need("aws", brew="awscli"),),
         check_env=("AWS_PROFILE", "AWS_VAULT", "AWS_REGION", "AWS_DEFAULT_REGION"),
         check_file="~/.aws/credentials",
         unconfigured="No profile or region set. Export AWS_PROFILE or write ~/.aws/credentials",
         appears="when an AWS_* variable is set or ~/.aws/credentials exists"),
    Part("terraform", "Terraform workspace", "The workspace, and the version when you ask for it.",
         "Cloud and infrastructure", (Need("terraform", brew="hashicorp/tap/terraform", pacman="terraform"),)),
    Part("docker_context", "Docker context", "Which daemon docker talks to. Hidden when it is just `default`.",
         "Cloud and infrastructure", (Need("docker", brew="--cask docker", apt="docker.io", pacman="docker"),),
         check_fn=_docker_context_set,
         unconfigured="docker is on the default context, which starship hides. "
                      "Switch one: docker context use <name>",
         appears="in a folder with a Dockerfile or compose file, when the context is not `default`"),
    Part("pulumi", "Pulumi stack", "The selected stack for this project.",
         "Cloud and infrastructure",
         (Need("pulumi", brew="pulumi/tap/pulumi", any="curl -fsSL https://get.pulumi.com | sh"),)),
    Part("helm", "Helm version", "The helm client version.",
         "Cloud and infrastructure", (Need("helm", brew="helm", pacman="helm"),)),
    Part("vagrant", "Vagrant version", "The vagrant version.",
         "Cloud and infrastructure", (Need("vagrant", brew="--cask vagrant"),)),
    Part("nix_shell", "nix shell", "Whether you are inside a nix shell, and which kind.",
         "Cloud and infrastructure", (Need("nix", any="sh <(curl -L https://nixos.org/nix/install)"),)),
    Part("direnv", "direnv state", "Whether the .envrc here is loaded, denied or out of date.",
         "Cloud and infrastructure",
         (Need("direnv", brew="direnv", apt="direnv", dnf="direnv", pacman="direnv"),)),
    Part("nats", "NATS context", "The name of the current NATS CLI context.", "Cloud and infrastructure",
         (Need("nats", brew="nats-io/nats-tools/nats"),)),
    Part("openstack", "OpenStack cloud", "The current OpenStack cloud and project, from clouds.yaml.", "Cloud and infrastructure",
         appears="when OS_CLOUD is set"),

    # ------------------------------------------------------------- environments
    Part("conda", "conda env", "The name of the active conda environment.", "Environments",
         appears="when a conda environment is active"),
    Part("pixi", "pixi env", "The pixi version and the active pixi environment.", "Environments",
         (Need("pixi", brew="pixi", any="curl -fsSL https://pixi.sh/install.sh | sh"),)),
    Part("guix_shell", "guix shell", "A marker that you are inside a guix shell environment.", "Environments",
         appears="inside a guix shell"),
    Part("spack", "Spack env", "The name of the active Spack environment.", "Environments",
         appears="when a Spack environment is active"),
    Part("mise", "mise health", "Whether mise reports your tool setup as healthy.", "Environments",
         (Need("mise", brew="mise", any="curl https://mise.run | sh"),)),
    Part("singularity", "Singularity image", "The name of the Singularity image you are running in.", "Environments",
         appears="inside a Singularity container"),
    Part("netns", "network namespace", "The name of the Linux network namespace this shell is in.", "Environments",
         appears="inside a named network namespace"),

    # ---------------------------------------------------- other version control
    Part("fossil_branch", "Fossil branch", "The branch of the Fossil checkout you are in.", "Other version control",
         (Need("fossil", brew="fossil", apt="fossil", dnf="fossil", pacman="fossil"),), appears="inside a Fossil checkout"),
    Part("fossil_metrics", "Fossil lines changed", "Added and deleted line counts in the Fossil checkout.", "Other version control",
         (Need("fossil", brew="fossil", apt="fossil", dnf="fossil", pacman="fossil"),), appears="inside a Fossil checkout"),
    Part("hg_branch", "Mercurial branch", "The Mercurial branch you are on, plus the topic if set.", "Other version control",
         appears="inside a Mercurial repository"),
    Part("hg_state", "Mercurial mid-operation", "Whether a Mercurial merge, rebase, update or similar is in progress.", "Other version control",
         appears="inside a Mercurial repository"),
    Part("pijul_channel", "Pijul channel", "The Pijul channel you are on.", "Other version control",
         (Need("pijul", any="cargo install pijul --version '~1.0.0-beta'"),), appears="inside a Pijul repository"),
    Part("vcs", "version control", "Picks the first version control module that matches, from an ordered list.", "Other version control"),
    Part("vcsh", "vcsh repo", "The name of the vcsh repository you have entered.", "Other version control",
         appears="inside a vcsh repository session"),

    # --------------------------------------------------------- what just happened
    Part("cmd_duration", "how long that took", "The runtime of the last command once it crosses a threshold.",
         "What just happened", appears="when the last command ran longer than `min_time` (2s by default)"),
    Part("status", "exit code", "The exit status of the last command, with the signal name when it was killed.",
         "What just happened", appears="when the last command exited non-zero"),
    Part("jobs", "background jobs", "How many jobs the shell has suspended or running.",
         "What just happened", appears="when at least one background job exists"),
    Part("time", "clock", "The current time. Handy when you scroll back through a long session.",
         "What just happened"),
    Part("battery", "battery", "Charge level, but only when it is low enough to care about.",
         "What just happened", appears="below the thresholds you set (10% and 30% by default)"),
    Part("memory_usage", "memory in use", "System memory pressure. Cheap to read, noisy to look at.",
         "What just happened"),
    Part("sudo", "sudo is warm", "Flags that your sudo credentials are still cached.", "What just happened"),

    # ------------------------------------------------------------------- claude
    Part("claude_model", "Claude model", "Which model this Claude Code session is on.",
         "Claude Code", appears="only inside a Claude Code session"),
    Part("claude_cost", "session cost", "What this Claude Code session has cost so far.",
         "Claude Code", appears="only inside a Claude Code session"),
    Part("claude_context", "context used", "How much of the context window the session has burned.",
         "Claude Code", appears="only inside a Claude Code session"),

    # ------------------------------------------------------------------- layout
    Part("character", "the prompt symbol", "The thing you actually type after. Turns red when the last command failed.",
         "Layout", appears="always - keep it last"),
    Part("line_break", "line break", "Splits the prompt so your typing starts on a fresh line.",
         "Layout", appears="always"),
    Part("fill", "push to the right", "Pads with a repeated character, so whatever follows lands on the right edge.",
         "Layout", appears="always"),
)

BY_MODULE = {p.module: p for p in CATALOGUE}

GROUP_ORDER = (
    "Where am I",
    "Git",
    "Languages and runtimes",
    "Cloud and infrastructure",
    "Environments",
    "Other version control",
    "What just happened",
    "Claude Code",
    "Layout",
    "Everything else",
)


# --------------------------------------------------------------------- probing

_cache: dict = {}


def _binary_present(name: str) -> bool:
    return shutil.which(name) is not None


def _check_passes(part: Part) -> bool:
    if part.check_env and any(os.environ.get(v) for v in part.check_env):
        return True
    if part.check_file and Path(part.check_file).expanduser().exists():
        return True
    if part.check_fn and part.check_fn():
        return True
    if part.check_cmd:
        try:
            out = subprocess.run(part.check_cmd, capture_output=True, text=True, timeout=4)
            return out.returncode == 0 and bool(out.stdout.strip())
        except Exception:
            return False
    return not (part.check_env or part.check_file or part.check_fn)


def _status(part: Part) -> dict:
    missing = [n for n in part.needs if not _binary_present(n.binary)]
    if missing:
        return {"state": "install", "missing": [n.binary for n in missing]}
    if not _check_passes(part):
        return {"state": "configure", "missing": []}
    return {"state": "ready", "missing": []}


def probe(force: bool = False) -> dict[str, dict]:
    """Run every availability check in parallel. Cheap enough to redo on demand."""
    if not force and _cache.get("at", 0) + PROBE_TTL > time.monotonic():
        return _cache["by_module"]
    with ThreadPoolExecutor(max_workers=12) as pool:
        states = list(pool.map(_status, CATALOGUE))
    _cache["by_module"] = {p.module: s for p, s in zip(CATALOGUE, states)}
    _cache["at"] = time.monotonic()
    return _cache["by_module"]


# ------------------------------------------------------- starship's own defaults

def _detection(defaults: dict) -> str:
    files = list(defaults.get("detect_files") or [])
    folders = list(defaults.get("detect_folders") or [])
    exts = list(defaults.get("detect_extensions") or [])
    envs = list(defaults.get("detect_env_vars") or [])
    if not (files or folders or exts or envs):
        return ""
    bits = []
    if files:
        bits.append(_join(files[:4]) + _more(files, 4))
    if folders:
        bits.append(_join([f + "/" for f in folders[:3]]) + _more(folders, 3))
    if exts:
        bits.append("a " + _join([f".{e}" for e in exts[:4]], "or") + _more(exts, 4) + " file")
    line = "in a folder with " + _join(bits, "or")
    if envs:
        line += ", or when " + _join(envs, "or") + " is set"
    return line


def _join(items: list[str], word: str = "or") -> str:
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {word} " + items[-1]


def _more(items: list, shown: int) -> str:
    return f" (+{len(items) - shown} more)" if len(items) > shown else ""


def catalogue(known_modules: list[str] | None = None) -> list[dict]:
    """Every part, merged with starship's live defaults and this machine's state."""
    defaults = render.defaults()
    state = probe()
    out = []
    for part in CATALOGUE:
        d = defaults.get(part.module, {})
        out.append({
            "module": part.module,
            "title": part.title,
            "shows": part.shows,
            "group": part.group,
            "symbol": (d.get("symbol") or "").strip(),
            "disabledByDefault": bool(d.get("disabled")),
            "appears": part.appears or _detection(d) or "always",
            "needs": [{"binary": n.binary, "install": n.install()} for n in part.needs],
            "unconfigured": part.unconfigured,
            "extra": part.extra,
            **state.get(part.module, {"state": "ready", "missing": []}),
        })
    for name in known_modules or []:
        if name in BY_MODULE or name == "custom":
            continue
        d = defaults.get(name, {})
        out.append({
            "module": name,
            "title": name.replace("_", " "),
            "shows": "Not described here yet. See starship.rs/config for what it reports.",
            "group": "Everything else",
            "symbol": (d.get("symbol") or "").strip(),
            "disabledByDefault": bool(d.get("disabled")),
            "appears": _detection(d) or "see the starship docs",
            "needs": [], "unconfigured": "", "extra": {},
            "state": "unknown", "missing": [],
        })
    return out
