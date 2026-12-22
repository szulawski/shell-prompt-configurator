"""Stdlib-only checks. Run with: python3 -m unittest discover -s tests -v"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shell_prompt_configurator import configs, fixtures, fontcheck, host, icons, render  # noqa: E402

PRESETS = configs.presets()


class TestGlyphs(unittest.TestCase):
    def test_curated_names_resolve(self):
        missing = [n for names in icons.CURATED.values() for n in names if not icons.get(n)]
        self.assertEqual(missing, [], "curated glyph names must exist in glyphnames.json")

    def test_no_unexpanded_tokens(self):
        for preset in PRESETS:
            with self.subTest(preset=preset.name):
                self.assertNotIn("{{nf:", preset.read_text())

    def test_every_preset_glyph_is_in_the_font(self):
        fonts = fontcheck.find_fonts("nerdfont")
        if not fonts:
            self.skipTest("no Nerd Font installed")
        cps = fontcheck.codepoints(str(fonts[0]))
        for preset in PRESETS:
            for ch in preset.read_text():
                if ord(ch) > 0x2000 and not ch.isspace():
                    with self.subTest(preset=preset.name, ch=hex(ord(ch))):
                        self.assertIn(ord(ch), cps)


class TestFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = {name: fixtures.ensure(name) for name in fixtures.BUILDERS}

    def porcelain(self, name):
        out = subprocess.run(
            ["git", "-c", f"core.hooksPath={fixtures.NOHOOKS}", "-C", str(self.paths[name]),
             "status", "-sb"],
            capture_output=True, text=True,
        )
        return out.stdout

    def test_clean_is_clean(self):
        self.assertEqual(self.porcelain("clean").strip(), "## main")

    def test_sync_states(self):
        self.assertIn("[ahead 2]", self.porcelain("ahead"))
        self.assertIn("[behind 3]", self.porcelain("behind"))
        self.assertIn("[ahead 1, behind 2]", self.porcelain("diverged"))

    def test_mixed_covers_every_status_letter(self):
        body = self.porcelain("mixed")
        for marker in (" M ", "D  ", "R  ", "A  ", "?? "):
            self.assertIn(marker, body)

    def test_conflict_and_rebase(self):
        self.assertIn("UU", self.porcelain("conflicted"))
        self.assertTrue((self.paths["rebasing"] / ".git" / "rebase-merge").exists()
                        or (self.paths["rebasing"] / ".git" / "rebase-apply").exists())

    def test_stale_fetch_head_is_old(self):
        head = self.paths["stale"] / ".git" / "FETCH_HEAD"
        self.assertTrue(head.exists())
        import time
        self.assertGreater(time.time() - head.stat().st_mtime, 2 * 24 * 3600)


class TestRendering(unittest.TestCase):
    def test_every_preset_renders_every_scenario(self):
        for preset in PRESETS:
            for scenario in fixtures.SCENARIOS:
                with self.subTest(preset=preset.stem, scenario=scenario.name):
                    args = dict(scenario.args)
                    args.setdefault("width", 110)
                    out = render.prompt(preset, fixtures.path_for(scenario), **args)
                    self.assertNotIn("\x1b[31m!", out, "starship reported a config error")

    def test_git_status_glyphs_differ_per_state(self):
        seen = {}
        for name in ("clean", "dirty", "staged", "untracked", "ahead", "behind", "diverged"):
            out = render.module("git_status", configs.resolve("powerline"),
                                fixtures.path_for(fixtures.BY_NAME[name]))
            # the preset's leading powerline separator is decoration, not status
            seen[name] = render.strip_ansi(out).replace("", "").strip()
        self.assertEqual(seen["clean"], "")
        distinct = {v for k, v in seen.items() if k != "clean"}
        self.assertEqual(len(distinct), 6, f"states collapsed into the same output: {seen}")

    def test_powerline_leaves_no_orphan_separator(self):
        """Outside a repo the git separator must not appear on its own."""
        out = render.strip_ansi(render.prompt(configs.resolve("powerline"),
                                              fixtures.path_for(fixtures.BY_NAME["plain"])))
        self.assertNotIn("", out, "git branch symbol leaked outside a repo")


class TestHost(unittest.TestCase):
    def test_install_hint_prefers_the_native_manager(self):
        self.assertEqual(host.install_hint({"brew": "kubectl", "pacman": "kubectl"}, "pacman"),
                         "sudo pacman -S kubectl")

    def test_cross_platform_command_beats_homebrew_fallback(self):
        self.assertEqual(host.install_hint({"brew": "go", "any": "mise use -g go@latest"}, "apt"),
                         "mise use -g go@latest")

    def test_homebrew_is_the_last_resort_and_says_so(self):
        self.assertEqual(host.install_hint({"brew": "--cask docker"}, "brew"), "brew install --cask docker")
        self.assertTrue(host.install_hint({"brew": "helm"}, "apt").startswith("with Homebrew"))


class TestExpand(unittest.TestCase):
    def test_token_regex_matches_the_documented_shape(self):
        pattern = re.compile(r"\{\{nf:([a-zA-Z0-9_\-]+)\}\}")
        self.assertEqual(pattern.findall("{{nf:dev-git_branch}} x {{nf:md-home}}"),
                         ["dev-git_branch", "md-home"])


if __name__ == "__main__":
    unittest.main()
