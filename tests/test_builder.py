"""Checks for the browser builder: colour translation, config auditing, the HTTP
API, and proof that the chain editor's rewrite renders identically."""

import http.client
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shell_prompt_configurator import ROOT, ansi, configs, fixtures, parts, render, server  # noqa: E402

NODE = shutil.which("node")
TESTS = Path(__file__).resolve().parent
PRESETS = configs.presets()


class TestParts(unittest.TestCase):
    """The catalogue is hand-written prose about a moving target. Keep it honest."""

    @classmethod
    def setUpClass(cls):
        cls.known = set(render.list_modules())
        cls.defaults = render.defaults()

    def test_every_described_module_still_exists_in_starship(self):
        unknown = sorted(p.module for p in parts.CATALOGUE if p.module not in self.known)
        self.assertEqual(unknown, [], "renamed or removed upstream")

    def test_every_part_is_in_a_declared_group(self):
        for part in parts.CATALOGUE:
            self.assertIn(part.group, parts.GROUP_ORDER, part.module)

    def test_prose_fields_are_filled_in(self):
        for part in parts.CATALOGUE:
            with self.subTest(module=part.module):
                self.assertTrue(part.title and part.shows.endswith("."), part.module)
                for need in part.needs:
                    for pm in ("brew", "apt", "dnf", "pacman", "zypper", "apk"):
                        self.assertTrue(need.install(pm), f"{part.module}: no way to get {need.binary} with {pm}")

    def test_a_configure_check_always_says_how_to_fix_it(self):
        for part in parts.CATALOGUE:
            if part.check_cmd or part.check_file or part.check_env or part.check_fn:
                self.assertTrue(part.unconfigured, part.module)

    def test_disabled_flag_is_read_from_the_binary_not_guessed(self):
        catalogue = {p["module"]: p for p in parts.catalogue()}
        self.assertTrue(catalogue["kubernetes"]["disabledByDefault"])
        self.assertFalse(catalogue["directory"]["disabledByDefault"])

    def test_detection_prose_names_the_files_starship_looks_for(self):
        line = parts._detection(self.defaults["golang"])
        self.assertIn("go.mod", line)

    def test_probe_reports_a_state_for_every_part(self):
        states = parts.probe()
        self.assertEqual(set(states), {p.module for p in parts.CATALOGUE})
        self.assertTrue(all(s["state"] in ("ready", "install", "configure") for s in states.values()))

    def test_catalogue_covers_every_module_the_binary_offers(self):
        listed = {p["module"] for p in parts.catalogue(sorted(self.known))}
        self.assertTrue(self.known <= listed, sorted(self.known - listed))


class TestPageWiring(unittest.TestCase):
    """Every element app.js reaches for has to exist in the markup."""

    def test_no_selector_points_at_a_missing_element(self):
        html = (ROOT / "web" / "index.html").read_text()
        js = (ROOT / "web" / "app.js").read_text()
        have = set(re.findall(r'id="([^"]+)"', html))
        want = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)"\)', js))
        self.assertEqual(sorted(want - have), [])

    def test_no_element_is_declared_and_never_used(self):
        html = (ROOT / "web" / "index.html").read_text()
        js = (ROOT / "web" / "app.js").read_text()
        have = set(re.findall(r'id="([^"]+)"', html))
        want = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)"\)', js))
        self.assertEqual(sorted(have - want), [])


class TestAnsi(unittest.TestCase):
    def test_truecolor_foreground_and_background(self):
        html = ansi.to_html("\x1b[48;2;92;184;92;38;2;16;20;24mmain\x1b[0m")
        self.assertIn("color:#101418", html)
        self.assertIn("background:#5cb85c", html)
        self.assertIn(">main<", html)

    def test_attributes_map_to_css(self):
        html = ansi.to_html("\x1b[1;4;3;2;38;5;33mx\x1b[0m")
        for expected in ("font-weight:700", "text-decoration:underline", "font-style:italic", "opacity:.62"):
            self.assertIn(expected, html)

    def test_xterm_256_cube_and_greyscale(self):
        self.assertEqual(ansi.xterm(33), "#0087ff")
        self.assertEqual(ansi.xterm(255), "#eeeeee")
        self.assertEqual(ansi.xterm(1), ansi.BASE[1])

    def test_markup_in_the_prompt_is_escaped(self):
        self.assertIn("&lt;script&gt;", ansi.to_html("<script>"))

    def test_reset_closes_the_previous_colour(self):
        html = ansi.to_html("\x1b[31mred\x1b[0mplain")
        self.assertTrue(html.endswith("<span>plain</span>"))


class TestAudit(unittest.TestCase):
    def test_every_preset_is_clean(self):
        for preset in PRESETS:
            with self.subTest(preset=preset.stem):
                self.assertEqual(configs.audit(preset.read_text()), [])

    def test_palette_declared_after_its_table_is_caught(self):
        problems = configs.audit('[palettes.lab]\nc_git = "#98c379"\n\npalette = "lab"\n')
        self.assertTrue(any("sits after [palettes.*]" in p for p in problems), problems)

    def test_palette_table_without_a_root_declaration_is_caught(self):
        problems = configs.audit('[palettes.lab]\nc_git = "#98c379"\n')
        self.assertTrue(any("never used" in p or "ever used" in p for p in problems), problems)

    def test_unknown_colour_name_is_caught(self):
        text = 'palette = "lab"\n\n[palettes.lab]\nc_git = "#98c379"\n\n[git_branch]\nstyle = "bold c_gitt"\n'
        problems = configs.audit(text)
        self.assertTrue(any("c_gitt" in p for p in problems), problems)

    def test_known_names_and_hex_do_not_trip_it(self):
        text = ('palette = "lab"\n\n[palettes.lab]\nc_git = "#98c379"\n\n'
                '[git_branch]\nstyle = "bold underline fg:c_git bg:#101418"\n'
                '[git_status]\nstyle = "fg:prev_bg bg:bright-red"\n')
        self.assertEqual(configs.audit(text), [])

    def test_broken_toml_reports_a_parse_error_and_stops(self):
        problems = configs.audit("format = [1,")
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("TOML parse error"))


@unittest.skipUnless(NODE, "node is not installed")
class TestChainEditor(unittest.TestCase):
    def test_js_unit_suite_passes(self):
        proc = subprocess.run([NODE, str(TESTS / "toml.test.mjs")],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    # Under load `java -version` and friends blow past starship's 500 ms
    # command_timeout and the module silently vanishes from one render but not the
    # other. Both sides get the same generous budget so the comparison stays strict.
    PRELUDE = "command_timeout = 5000\n"

    def _staged(self, text: str) -> Path:
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as handle:
            handle.write(self.PRELUDE + text)
            return Path(handle.name)

    def test_rewritten_chain_renders_identically(self):
        """Reordering in the browser must not change a single glyph of the output."""
        self._renders_identically()

    def test_hover_markers_are_invisible_and_tag_every_segment(self):
        """The markers must vanish from the output and survive into the HTML."""
        self._renders_identically("--marked", strip=lambda s: ansi.MARK.sub("", s))
        rewritten = subprocess.run(
            [NODE, str(TESTS / "chain_roundtrip.mjs"), str(PRESETS[0]), "--marked"],
            capture_output=True, text=True, check=True).stdout
        path = Path(tempfile.mkstemp(suffix=".toml")[1])
        path.write_text(rewritten)
        try:
            out = render.prompt(path, fixtures.path_for(fixtures.BY_NAME["mixed"]), width=110)
        finally:
            path.unlink(missing_ok=True)
        self.assertIn('data-seg="', ansi.to_html(out))
        self.assertNotRegex(ansi.to_html(out), "[\u2060\u2063\u2064\u200b\u200c]")

    def _renders_identically(self, *flags, strip=lambda s: s):
        scenarios = [fixtures.BY_NAME[n] for n in ("clean", "mixed", "plain", "polyglot")]
        # A cold first call (helm, java) can outrun even 5 s and blank one side only.
        # An empty config means the default format, which runs every module once.
        warm = self._staged("")
        for scenario in scenarios:
            render.prompt(warm, fixtures.path_for(scenario), width=110)
        warm.unlink(missing_ok=True)
        for preset in PRESETS:
            rewritten = subprocess.run(
                [NODE, str(TESTS / "chain_roundtrip.mjs"), str(preset), *flags],
                capture_output=True, text=True, check=True).stdout
            candidate = self._staged(rewritten)
            original = self._staged(preset.read_text())
            try:
                for scenario in scenarios:
                    with self.subTest(preset=preset.stem, scenario=scenario.name):
                        path = fixtures.path_for(scenario)
                        args = dict(scenario.args)
                        args.setdefault("width", 110)
                        self.assertEqual(strip(render.prompt(candidate, path, **args)),
                                         render.prompt(original, path, **args))
            finally:
                candidate.unlink(missing_ok=True)
                original.unlink(missing_ok=True)


class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def call(self, method, path, payload=None, host=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json", **(headers or {})}
        if host:
            headers["Host"] = host
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        return response.status, raw

    def test_bootstrap_describes_the_lab(self):
        status, raw = self.call("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(len(data["scenarios"]), len(fixtures.SCENARIOS))
        self.assertIn("powerline", data["curated"])
        self.assertIn("directory", data["modules"])

    def test_render_returns_coloured_html(self):
        toml = configs.resolve("powerline").read_text()
        status, raw = self.call("POST", "/api/render",
                                {"toml": toml, "scenarios": ["clean"], "width": 100})
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(data["problems"], [])
        self.assertIn("background:", data["results"][0]["html"])

    def test_broken_toml_comes_back_as_a_fatal_not_a_500(self):
        status, raw = self.call("POST", "/api/render", {"toml": "format = [1,", "scenarios": ["clean"]})
        self.assertEqual(status, 200)
        self.assertIn("TOML parse error", json.loads(raw)["fatal"])

    def test_static_files_cannot_escape_the_web_directory(self):
        status, _ = self.call("GET", "/static/../shell_prompt_configurator/cli.py")
        self.assertEqual(status, 404)

    def test_cross_site_post_cannot_reach_the_api(self):
        """A page on another site must not render or install a config with [custom] commands."""
        payload = {"toml": "add_newline = false\n", "scenarios": ["clean"]}
        simple, _ = self.call("POST", "/api/render", payload, headers={"Content-Type": "text/plain"})
        foreign, _ = self.call("POST", "/api/apply", payload, headers={"Origin": "https://evil.example.com"})
        own, _ = self.call("POST", "/api/render", payload, headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual((simple, foreign, own), (403, 403, 200))

    def test_non_loopback_host_header_is_rejected(self):
        status, _ = self.call("GET", "/api/bootstrap", host="evil.example.com")
        self.assertEqual(status, 403)

    def test_unknown_scenario_is_ignored_rather_than_fatal(self):
        status, raw = self.call("POST", "/api/render",
                                {"toml": "add_newline = false\n", "scenarios": ["nope", "clean"]})
        self.assertEqual(status, 200)
        self.assertEqual([r["scenario"] for r in json.loads(raw)["results"]], ["clean"])


if __name__ == "__main__":
    unittest.main()
