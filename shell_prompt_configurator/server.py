"""The click-together prompt builder behind `lab serve`.

Bound to loopback only. Renders exactly the way every other command here does:
the posted TOML is written to a scratch file and handed to the real starship
binary, then its ANSI output is translated to HTML. Nothing is simulated.
"""

import json
import mimetypes
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import CACHE, DRAFTS_DIR, ROOT, __version__
from . import ansi, configs, fixtures, fontcheck, host, icons, parts, render

WEB = ROOT / "web"
SCRATCH = CACHE / "builder"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]", "::1")
MAX_BODY = 2 << 20


def _scratch() -> Path:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    return SCRATCH / f"candidate-{threading.get_ident()}.toml"


def _glyph(name: str) -> dict:
    entry = icons.get(name) or {}
    code = entry.get("code")
    return {"name": name, "code": code, "char": chr(int(code, 16)) if code else ""}


def bootstrap() -> dict:
    return {
        "version": __version__,
        "starship": render.version(),
        "host": host.summary(),
        "fonts": fontcheck.families("nerd"),
        "presets": [p.stem for p in configs.presets()],
        "drafts": [p.stem for p in configs.drafts()],
        "scenarios": [{"name": s.name, "desc": s.desc, "tags": list(s.tags)} for s in fixtures.SCENARIOS],
        "tags": fixtures.ALL_TAGS,
        "modules": render.list_modules(),
        "curated": {group: [_glyph(n) for n in names] for group, names in icons.CURATED.items()},
        "glyphCount": len(icons.catalogue()),
        "nerdFontsVersion": icons.metadata().get("version", "?"),
    }


def render_many(toml_text: str, names: list[str], width: int, right: bool) -> dict:
    problems = configs.audit(toml_text)
    if any(p.startswith("TOML parse error") for p in problems):
        return {"fatal": problems[0], "problems": problems, "results": []}

    path = _scratch()
    path.write_text(toml_text)
    results = []
    for name in names:
        scenario = fixtures.BY_NAME.get(name)
        if scenario is None:
            continue
        cwd = fixtures.path_for(scenario)
        args = dict(scenario.args)
        args.setdefault("width", width)
        try:
            body, problem = render.split_error(render.prompt(path, cwd, **args))
            item = {
                "scenario": name,
                "desc": scenario.desc,
                "html": ansi.to_html(body.rstrip("\n")),
                "error": problem,
                "width": args["width"],
            }
            if right:
                rp, _ = render.split_error(render.right_prompt(path, cwd, **args))
                item["rightHtml"] = ansi.to_html(rp.rstrip("\n"))
                item["rightPad"] = max(1, args["width"] - render.visible_width(body.split("\n")[-1])
                                       - render.visible_width(rp))
            results.append(item)
        except Exception as exc:  # a broken config must not take the page down
            results.append({"scenario": name, "desc": scenario.desc, "html": "", "error": str(exc)})
    return {"problems": problems, "results": results}


class Handler(BaseHTTPRequestHandler):
    server_version = f"shell-prompt-configurator/{__version__}"

    def log_message(self, *_args):
        pass

    # ----------------------------------------------------------------- plumbing

    def _guard(self) -> bool:
        name = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if name not in LOCAL_HOSTS:
            self._send(403, b"forbidden", "text/plain")
            return False
        return True

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload, code: int = 200) -> None:
        self._send(code, json.dumps(payload).encode(), "application/json; charset=utf-8")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("payload too large")
        return json.loads(self.rfile.read(length) or b"{}")

    def _file(self, name: str) -> None:
        target = (WEB / name).resolve()
        if not target.is_file() or WEB.resolve() not in target.parents:
            self._send(404, b"not found", "text/plain")
            return
        ctype, _ = mimetypes.guess_type(target.name)
        self._send(200, target.read_bytes(), f"{ctype or 'application/octet-stream'}; charset=utf-8")

    # ----------------------------------------------------------------- routes

    def do_GET(self):
        if not self._guard():
            return
        route = urlparse(self.path)
        query = parse_qs(route.query)
        try:
            if route.path in ("/", "/index.html"):
                return self._file("index.html")
            if route.path.startswith("/static/"):
                return self._file(route.path[len("/static/"):])
            if route.path == "/api/bootstrap":
                return self._json(bootstrap())
            if route.path == "/api/parts":
                return self._json(parts.catalogue(render.list_modules()))
            if route.path == "/api/config":
                ref = (query.get("ref") or ["default"])[0]
                path = configs.resolve(ref)
                text = path.read_text() if path else configs.STARTER
                return self._json({"name": ref, "toml": text, "path": str(path) if path else None})
            if route.path == "/api/icons":
                hits = icons.search((query.get("q") or [""])[0],
                                    (query.get("group") or [None])[0],
                                    int((query.get("limit") or ["120"])[0]))
                return self._json([_glyph(n) for n, _e in hits])
        except Exception as exc:
            return self._json({"error": str(exc)}, 400)
        self._send(404, b"not found", "text/plain")

    def _same_origin(self) -> bool:
        """Any web page can POST to loopback, and /api/render runs `[custom.*]` commands.
        A JSON content type forces a CORS preflight, which this server never answers,
        and a foreign Origin is refused outright."""
        origin = self.headers.get("Origin")
        json_body = (self.headers.get("Content-Type") or "").startswith("application/json")
        if not json_body or (origin and origin != f"http://{self.headers.get('Host')}"):
            self._send(403, b"forbidden", "text/plain")
            return False
        return True

    def do_POST(self):
        if not self._guard() or not self._same_origin():
            return
        route = urlparse(self.path)
        try:
            body = self._body()
            if route.path == "/api/render":
                return self._json(render_many(body.get("toml", ""),
                                              body.get("scenarios") or ["clean"],
                                              int(body.get("width") or 110),
                                              bool(body.get("right"))))
            if route.path == "/api/save":
                name = "".join(c for c in body.get("name", "") if c.isalnum() or c in "-_")
                if not name:
                    return self._json({"error": "name must be alphanumeric"}, 400)
                DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
                target = DRAFTS_DIR / f"{name}.toml"
                target.write_text(body.get("toml", ""))
                return self._json({"path": str(target), "name": name})
            if route.path == "/api/apply":
                staged = _scratch()
                staged.write_text(body.get("toml", ""))
                installed, backup = configs.install(staged)
                return self._json({"installed": str(installed),
                                   "backup": str(backup) if backup else None})
        except Exception as exc:
            return self._json({"error": str(exc)}, 400)
        self._send(404, b"not found", "text/plain")


def serve(port: int = 9999, open_browser: bool = True) -> None:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"shell-prompt-configurator builder on {url}  (ctrl-c to stop)")
    if open_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
