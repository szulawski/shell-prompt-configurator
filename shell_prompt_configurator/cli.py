import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from . import DRAFTS_DIR, PRESETS_DIR, RECIPES_DIR, USER_CONFIG, USER_GLYPHNAMES, __version__, glyphnames
from . import configs, fixtures, fontcheck, host, icons, render

DIM = "\x1b[2m"
BOLD = "\x1b[1m"
RESET = "\x1b[0m"
CYAN = "\x1b[36m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
RED = "\x1b[31m"

GLYPHNAMES_URL = "https://raw.githubusercontent.com/ryanoasis/nerd-fonts/master/glyphnames.json"


def hdr(text: str) -> str:
    return f"{BOLD}{text}{RESET}"


def err(text: str) -> None:
    print(f"{RED}error:{RESET} {text}", file=sys.stderr)


# --------------------------------------------------------------------------- preview

def render_scenario(config, scenario, *, width, right, shell, rebuild=False):
    path = fixtures.path_for(scenario, force=rebuild)
    args = dict(scenario.args)
    args.setdefault("width", width)
    left = render.prompt(config, path, shell=shell, **args)
    out = left.rstrip("\n")
    if right:
        rp = render.right_prompt(config, path, shell=shell, **args).rstrip("\n")
        if rp:
            lines = out.split("\n")
            pad = max(1, args["width"] - render.visible_width(lines[-1]) - render.visible_width(rp))
            lines[-1] = lines[-1] + " " * pad + rp
            out = "\n".join(lines)
    return out


def show_block(title: str, body: str, note: str = "") -> None:
    suffix = f"  {DIM}{note}{RESET}" if note else ""
    print(f"{CYAN}▸ {title}{RESET}{suffix}")
    for line in body.split("\n"):
        print(f"  {line}")
    print()


def cmd_preview(a) -> int:
    config = configs.resolve(a.config)
    scenarios = fixtures.select(a.only, a.tag)
    if a.watch:
        return watch_loop(a, config, scenarios)
    print(f"{hdr('config')}: {configs.label(config)}   {DIM}{config or 'built-in'}{RESET}")
    print(f"{hdr('scenarios')}: {len(scenarios)}   {DIM}width={a.width}{RESET}\n")
    for s in scenarios:
        try:
            body = render_scenario(config, s, width=a.width, right=a.right, shell=a.shell,
                                   rebuild=a.rebuild)
        except Exception as exc:  # noqa: BLE001 - a broken preset must not kill the run
            body = f"{RED}{exc}{RESET}"
        show_block(s.name, body, s.desc)
    return 0


def watch_loop(a, config, scenarios) -> int:
    if config is None:
        err("--watch needs a real file, not the built-in defaults")
        return 2
    last = 0.0
    print(f"{DIM}watching {config} - Ctrl-C to stop{RESET}")
    try:
        while True:
            stamp = config.stat().st_mtime
            if stamp != last:
                last = stamp
                sys.stdout.write("\x1b[2J\x1b[H")
                print(f"{hdr(configs.label(config))}  {DIM}{time.strftime('%H:%M:%S')}{RESET}\n")
                for s in scenarios:
                    try:
                        body = render_scenario(config, s, width=a.width, right=a.right, shell=a.shell)
                    except Exception as exc:  # noqa: BLE001
                        body = f"{RED}{exc}{RESET}"
                    show_block(s.name, body, s.desc)
            time.sleep(0.4)
    except KeyboardInterrupt:
        print()
        return 0


def cmd_compare(a) -> int:
    resolved = [(ref, configs.resolve(ref)) for ref in a.configs]
    scenarios = fixtures.select(a.only, a.tag)
    width_label = max(len(ref) for ref, _ in resolved)
    for s in scenarios:
        print(f"{CYAN}▸ {s.name}{RESET}  {DIM}{s.desc}{RESET}")
        for ref, cfg in resolved:
            try:
                body = render_scenario(cfg, s, width=a.width, right=a.right, shell=a.shell)
            except Exception as exc:  # noqa: BLE001
                body = f"{RED}{exc}{RESET}"
            lines = body.split("\n")
            print(f"  {DIM}{ref.ljust(width_label)}{RESET}  {lines[0]}")
            for extra in lines[1:]:
                print(f"  {' ' * width_label}  {extra}")
        print()
    return 0


def cmd_module(a) -> int:
    config = configs.resolve(a.config)
    scenarios = fixtures.select(a.only, a.tag)
    print(f"{hdr('module')}: {a.name}   {hdr('config')}: {configs.label(config)}\n")
    for s in scenarios:
        path = fixtures.path_for(s)
        args = dict(s.args)
        args.setdefault("width", a.width)
        try:
            out = render.module(a.name, config, path, shell=a.shell, **args).rstrip("\n")
        except Exception as exc:  # noqa: BLE001
            out = f"{RED}{exc}{RESET}"
        marker = out if out.strip() else f"{DIM}(empty){RESET}"
        print(f"  {s.name.ljust(12)} {marker}")
    print()
    return 0


def cmd_explain(a) -> int:
    config = configs.resolve(a.config)
    s = fixtures.BY_NAME[a.scenario]
    args = dict(s.args)
    args.setdefault("width", a.width)
    print(render.explain(config, fixtures.path_for(s), **args))
    return 0


def cmd_states(a) -> int:
    print(hdr("scenarios"))
    for s in fixtures.SCENARIOS:
        tags = ",".join(s.tags)
        print(f"  {s.name.ljust(12)} {DIM}[{tags}]{RESET} {s.desc}")
    print(f"\n{hdr('tags')}: {', '.join(fixtures.ALL_TAGS)}")
    return 0


# --------------------------------------------------------------------------- icons

def print_glyph_row(name: str, entry: dict, font: str | None) -> None:
    cp = int(entry["code"], 16)
    mark = ""
    if font:
        mark = f" {GREEN}✓{RESET}" if fontcheck.has(font, cp) else f" {RED}✗ missing{RESET}"
    print(f"  {entry['char']}  {DIM}U+{entry['code'].upper():<6}{RESET} {name}{mark}")


def cmd_icons(a) -> int:
    if a.update:
        USER_GLYPHNAMES.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(GLYPHNAMES_URL, timeout=30) as resp:
            USER_GLYPHNAMES.write_bytes(resp.read())
        icons.catalogue.cache_clear()
        icons.metadata.cache_clear()
        print(f"updated {USER_GLYPHNAMES} -> Nerd Fonts {icons.metadata().get('version')}")
        return 0

    font = None
    if a.font or a.verify:
        candidates = fontcheck.find_fonts(a.font or "nerdfont")
        if not candidates:
            err(f"no installed font matching '{a.font or 'nerdfont'}'")
            return 2
        font = str(candidates[0])
        print(f"{DIM}verifying against {Path(font).name}{RESET}\n")

    if a.groups:
        print(hdr("glyph groups"))
        for prefix, count in icons.group_counts().items():
            print(f"  {prefix.ljust(14)} {str(count).rjust(6)}  {DIM}{icons.GROUPS.get(prefix, '')}{RESET}")
        meta = icons.metadata()
        print(f"\n{DIM}Nerd Fonts {meta.get('version')} ({meta.get('date', '')[:10]}){RESET}")
        return 0

    if a.curated or (not a.query and not a.group):
        keys = [a.curated] if a.curated and a.curated != "all" else list(icons.CURATED)
        for section in keys:
            if section not in icons.CURATED:
                err(f"unknown curated set '{section}' ({', '.join(icons.CURATED)})")
                return 2
            print(hdr(section))
            for name in icons.CURATED[section]:
                entry = icons.get(name)
                if not entry:
                    print(f"  {RED}?{RESET}  {DIM}{name} not in glyphnames.json{RESET}")
                    continue
                print_glyph_row(name, entry, font)
            print()
        print(f"{DIM}search everything: lab icons <query> | groups: lab icons --groups{RESET}")
        return 0

    hits = icons.search(a.query or "", a.group, limit=a.limit)
    if not hits:
        print("no matches")
        return 1
    for name, entry in hits:
        print_glyph_row(name, entry, font)
    print(f"\n{DIM}{len(hits)} glyph(s){RESET}")
    return 0


# --------------------------------------------------------------------------- configs

def cmd_expand(a) -> int:
    """Replace {{nf:glyph-name}} tokens with the real character.

    Lets you write a config with names instead of pasting glyphs your editor,
    clipboard or an LLM may silently mangle.
    """
    import re as _re

    target = Path(a.file).expanduser()
    if not target.exists():
        target = configs.resolve(a.file)
    text = target.read_text()
    unknown: list[str] = []

    def repl(m):
        name = m.group(1)
        entry = icons.get(name)
        if entry is None:
            unknown.append(name)
            return m.group(0)
        return entry["char"]

    out = _re.sub(r"\{\{nf:([a-zA-Z0-9_\-]+)\}\}", repl, text)
    if unknown:
        for name in sorted(set(unknown)):
            err(f"unknown glyph name: {name}")
        return 2
    if a.write:
        target.write_text(out)
        print(f"expanded {target}")
    else:
        sys.stdout.write(out)
    return 0


def cmd_lint(a) -> int:
    """Name every non-ASCII glyph in a config and check the font actually has it."""
    config = configs.resolve(a.config)
    if config is None:
        err("nothing to lint - 'default' has no file")
        return 2
    fonts = fontcheck.find_fonts(a.font or "nerdfont")
    if not fonts:
        err(f"no installed font matching '{a.font or 'nerdfont'}'")
        return 2
    font = str(fonts[0])
    by_code = {int(e["code"], 16): n for n, e in icons.catalogue().items()}

    seen: dict[int, list[int]] = {}
    for lineno, line in enumerate(config.read_text().splitlines(), 1):
        for ch in line:
            if ord(ch) > 0x7E and not ch.isspace():
                seen.setdefault(ord(ch), []).append(lineno)

    print(f"{hdr(config.name)}  {DIM}vs {Path(font).name}{RESET}\n")
    missing = 0
    for cp, lines in sorted(seen.items()):
        present = fontcheck.has(font, cp)
        name = by_code.get(cp)
        if name is None:
            try:
                import unicodedata
                name = unicodedata.name(chr(cp)).lower()
            except ValueError:
                name = f"{DIM}unnamed (not a Nerd Fonts glyph){RESET}"
        mark = f"{GREEN}✓{RESET}" if present else f"{RED}✗{RESET}"
        if not present:
            missing += 1
        where = ",".join(str(n) for n in sorted(set(lines))[:6])
        print(f"  {mark} {chr(cp)}  {DIM}U+{cp:04X}{RESET} {name.ljust(34)} {DIM}line {where}{RESET}")

    problems = configs.audit(config.read_text())
    for problem in problems:
        print(f"  {YELLOW}!{RESET} {problem}")

    print()
    if missing:
        print(f"{RED}{missing} glyph(s) missing from the font - they will show as tofu{RESET}")
        return 1
    if problems:
        print(f"{YELLOW}{len(problems)} config problem(s) starship will not tell you about{RESET}")
        return 1
    print(f"{GREEN}all {len(seen)} glyph(s) present, no config problems{RESET}")
    return 0


def cmd_serve(a) -> int:
    from . import server
    server.serve(port=a.port, open_browser=not a.no_open)
    return 0


def cmd_presets(a) -> int:
    print(hdr("presets") + f" {DIM}{PRESETS_DIR}{RESET}")
    for p in configs.presets():
        first = next((ln[2:].strip() for ln in p.read_text().splitlines() if ln.startswith("# ")), "")
        print(f"  {p.stem.ljust(14)} {DIM}{first}{RESET}")
    drafts = configs.drafts()
    print(f"\n{hdr('drafts')} {DIM}{DRAFTS_DIR}{RESET}")
    if drafts:
        for p in drafts:
            print(f"  {p.stem}")
    else:
        print(f"  {DIM}(none yet - lab new <name> --from powerline){RESET}")
    recipes = sorted(RECIPES_DIR.glob("*.md"))
    if recipes:
        print(f"\n{hdr('recipes')}")
        for r in recipes:
            print(f"  {r.stem}")
    return 0


def cmd_new(a) -> int:
    try:
        target = configs.new_draft(a.name, a.source)
    except FileExistsError as exc:
        err(f"{exc} already exists")
        return 2
    print(f"created {target}")
    print(f"{DIM}lab preview {a.name} --watch{RESET}")
    return 0


def cmd_apply(a) -> int:
    src = configs.resolve(a.config)
    if src is None:
        err("nothing to install - 'default' means no config file")
        return 2
    target, backup = configs.install(src)
    print(f"installed {src} -> {target}")
    if backup:
        print(f"{DIM}previous config backed up to {backup}{RESET}")
    print(f"{DIM}open a new shell, or run: exec {host.shell()}{RESET}")
    return 0


def cmd_restore(a) -> int:
    available = configs.backups()
    if not available:
        print("no lab backups found")
        return 1
    if a.list or not a.which:
        for i, b in enumerate(available):
            print(f"  [{i}] {b.name}  {DIM}{time.ctime(b.stat().st_mtime)}{RESET}")
        print(f"\n{DIM}lab restore <index|filename>{RESET}")
        return 0
    pick = available[int(a.which)] if a.which.isdigit() else Path(a.which).expanduser()
    if not pick.exists():
        err(f"{pick} not found")
        return 2
    print(f"restored {pick} -> {configs.restore(pick)}")
    return 0


# --------------------------------------------------------------------------- housekeeping

def cmd_doctor(a) -> int:
    ok = True

    def line(good, label, detail=""):
        nonlocal ok
        ok = ok and good
        mark = f"{GREEN}✓{RESET}" if good else f"{YELLOW}!{RESET}"
        print(f"  {mark} {label.ljust(26)} {DIM}{detail}{RESET}")

    pm = host.manager()
    sh = host.shell()
    print(hdr("shell-prompt-configurator doctor"))
    print(f"  {DIM}{host.distro()}, shell {sh}, package manager {pm or 'none found'}{RESET}\n")
    try:
        line(True, "starship", render.version())
    except render.StarshipMissing:
        line(False, "starship", host.install_hint(
            {"brew": "starship", "pacman": "starship", "apk": "starship",
             "any": "curl -sS https://starship.rs/install.sh | sh"}, pm))

    line(USER_CONFIG.exists(), "user config", str(USER_CONFIG) if USER_CONFIG.exists() else "not created yet")

    if sh in host.SHELLS:
        rc, init, marker = host.SHELLS[sh]
        body = rc.read_text() if rc.exists() else ""
        line(marker in body, f"{sh} init", f"{rc}: {init}")
        theme = next((ln for ln in body.splitlines() if ln.startswith("ZSH_THEME=")), None)
        if sh == "zsh" and theme:
            line(body.find(marker) > body.find(theme), "init after oh-my-zsh",
                 f"{theme.strip()} is overridden by starship")
    else:
        line(False, f"{sh} init", "not checked - see https://starship.rs/guide/#step-2-set-up-your-shell-to-use-starship")

    nerd = fontcheck.find_fonts("nerdfont")
    font_hint = host.install_hint({"brew": "--cask font-hack-nerd-font", "pacman": "ttf-hack-nerd",
                                   "any": "download one from https://www.nerdfonts.com/font-downloads"}, pm)
    line(bool(nerd), "nerd font installed", f"{len(nerd)} file(s), e.g. {nerd[0].name}" if nerd else font_hint)
    if nerd:
        cps = fontcheck.codepoints(str(nerd[0]))
        line(0xE0B0 in cps, "powerline glyphs", "U+E0B0 present" if 0xE0B0 in cps else "missing")
        line(0xF09B in cps or 0xE702 in cps, "devicons", "git/github glyphs present")

    line(glyphnames().exists(), "glyph catalogue", f"Nerd Fonts {icons.metadata().get('version')}")

    for term, (cfg, key) in host.TERMINAL_FONTS.items():
        if cfg.exists():
            font_line = next((ln for ln in cfg.read_text().splitlines()
                              if ln.strip().startswith(key)), "")
            line("nerd" in font_line.lower(), f"{term} font", font_line.strip() or f"set {key} to a Nerd Font")
    term = os.environ.get("TERM_PROGRAM") or os.environ.get("TERM") or "unknown"
    print(f"\n  {DIM}terminal: {term}{RESET}")

    built = [p.name for p in fixtures.FIXTURES.glob("*")
             if p.is_dir() and p.name in fixtures.BUILDERS] if fixtures.FIXTURES.exists() else []
    print(f"  {DIM}fixtures built: {len(built)}/{len(fixtures.BUILDERS)} in {fixtures.FIXTURES}{RESET}")
    return 0 if ok else 1


def cmd_build(a) -> int:
    for name in sorted(fixtures.BUILDERS):
        path = fixtures.ensure(name, force=a.force)
        print(f"  {GREEN}✓{RESET} {name.ljust(12)} {DIM}{path}{RESET}")
    return 0


def cmd_clean(a) -> int:
    fixtures.clean_all()
    print(f"removed {fixtures.FIXTURES}")
    return 0


def cmd_shell(a) -> int:
    """Drop into your own shell inside a fixture, with the chosen config."""
    config = configs.resolve(a.config)
    s = fixtures.BY_NAME[a.scenario]
    path = fixtures.path_for(s)
    env = dict(os.environ)
    if config:
        env["STARSHIP_CONFIG"] = str(config)
    print(f"{DIM}{host.shell()} in {path} with {configs.label(config)} - exit to come back{RESET}")
    return subprocess.call([host.shell_binary()], cwd=path, env=env)


# --------------------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lab", description="Preview and tweak Starship prompts against real git states.")
    p.add_argument("--version", action="version", version=f"shell-prompt-configurator {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def scenario_flags(sp):
        sp.add_argument("--only", nargs="+", metavar="NAME", help="scenarios to render")
        sp.add_argument("--tag", nargs="+", metavar="TAG", help=f"tags: {', '.join(fixtures.ALL_TAGS)}")
        sp.add_argument("--width", type=int, default=110, help="terminal width passed to starship")
        sp.add_argument("--right", action="store_true", help="also render right_format")
        sp.add_argument("--shell", default=None, help="set STARSHIP_SHELL (shows raw %%{..%%} escapes)")

    sp = sub.add_parser("preview", help="render one config across every git state")
    sp.add_argument("config", nargs="?", default="default", help="preset/draft name, path, 'current' or 'default'")
    scenario_flags(sp)
    sp.add_argument("--watch", action="store_true", help="re-render on save")
    sp.add_argument("--rebuild", action="store_true", help="rebuild fixtures first")
    sp.set_defaults(func=cmd_preview)

    sp = sub.add_parser("compare", help="render several configs side by side")
    sp.add_argument("configs", nargs="+")
    scenario_flags(sp)
    sp.set_defaults(func=cmd_compare)

    sp = sub.add_parser("module", help="render a single module across states")
    sp.add_argument("name")
    sp.add_argument("config", nargs="?", default="default")
    scenario_flags(sp)
    sp.set_defaults(func=cmd_module)

    sp = sub.add_parser("explain", help="starship explain for one scenario")
    sp.add_argument("config", nargs="?", default="default")
    sp.add_argument("--scenario", default="polyglot")
    sp.add_argument("--width", type=int, default=110)
    sp.set_defaults(func=cmd_explain)

    sp = sub.add_parser("states", help="list scenarios")
    sp.set_defaults(func=cmd_states)

    sp = sub.add_parser("icons", help="browse Nerd Fonts glyphs")
    sp.add_argument("query", nargs="?")
    sp.add_argument("--group", help="restrict to a prefix, e.g. dev, md, oct, pl")
    sp.add_argument("--groups", action="store_true", help="list prefixes and counts")
    sp.add_argument("--curated", nargs="?", const="all", help=f"curated sets: {', '.join(icons.CURATED)}")
    sp.add_argument("--limit", type=int, default=60)
    sp.add_argument("--verify", action="store_true", help="check glyphs against the installed font")
    sp.add_argument("--font", help="font name fragment to verify against")
    sp.add_argument("--update", action="store_true", help="refresh glyphnames.json from upstream")
    sp.set_defaults(func=cmd_icons)

    sp = sub.add_parser("expand", help="replace {{nf:glyph-name}} tokens with real glyphs")
    sp.add_argument("file")
    sp.add_argument("--write", action="store_true", help="rewrite the file in place")
    sp.set_defaults(func=cmd_expand)

    sp = sub.add_parser("lint", help="name every glyph in a config and check the font has it")
    sp.add_argument("config")
    sp.add_argument("--font", help="font name fragment to check against")
    sp.set_defaults(func=cmd_lint)

    sp = sub.add_parser("serve", help="open the click-together builder in a browser")
    sp.add_argument("--port", type=int, default=9999)
    sp.add_argument("--no-open", action="store_true", help="do not launch a browser")
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("presets", help="list presets, drafts and recipes")
    sp.set_defaults(func=cmd_presets)

    sp = sub.add_parser("new", help="start a draft config")
    sp.add_argument("name")
    sp.add_argument("--from", dest="source", help="preset to copy")
    sp.set_defaults(func=cmd_new)

    sp = sub.add_parser("apply", help="install a config to ~/.config/starship.toml (with backup)")
    sp.add_argument("config")
    sp.set_defaults(func=cmd_apply)

    sp = sub.add_parser("restore", help="restore a previous ~/.config/starship.toml")
    sp.add_argument("which", nargs="?")
    sp.add_argument("--list", action="store_true")
    sp.set_defaults(func=cmd_restore)

    sp = sub.add_parser("shell", help="your shell inside a fixture with a given config")
    sp.add_argument("config", nargs="?", default="current")
    sp.add_argument("--scenario", default="mixed")
    sp.set_defaults(func=cmd_shell)

    sp = sub.add_parser("build", help="build all fixtures up front")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_build)

    sp = sub.add_parser("doctor", help="check starship, fonts, shell wiring")
    sp.set_defaults(func=cmd_doctor)

    sp = sub.add_parser("clean", help="delete cached fixtures")
    sp.set_defaults(func=cmd_clean)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, KeyError, render.StarshipMissing) as exc:
        err(str(exc))
        return 2
    except KeyboardInterrupt:
        return 130
