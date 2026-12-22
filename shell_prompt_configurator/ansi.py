"""Turn starship's ANSI output into HTML for the browser builder.

Only SGR is interpreted. Cursor movement and OSC sequences are dropped, which is
correct for a prompt: starship emits colour and nothing else.
"""

import re
from html import escape

from .render import strip_shell_escapes

SGR = re.compile(r"\x1b\[([0-9;:]*)m")
# Segment markers planted by markChain() in web/toml.js: start + index bits, or end.
MARK = re.compile("\u2063([\u200b\u200c]+)\u2060|\u2064")
TOKEN = re.compile(f"{SGR.pattern}|{MARK.pattern}")
BITS = str.maketrans("\u200b\u200c", "01")
NON_SGR = re.compile(r"\x1b\[[0-9;:?]*[a-ln-zA-Z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")

BASE = ["#282c34", "#e06c75", "#98c379", "#e5c07b", "#61afef", "#c678dd", "#56b6c2", "#abb2bf"]
BRIGHT = ["#5c6370", "#ff7b86", "#b5e890", "#ffd57f", "#7ec7ff", "#e4a6ff", "#6ee0ec", "#ffffff"]
CUBE = (0, 95, 135, 175, 215, 255)


def xterm(n: int) -> str:
    if n < 8:
        return BASE[n]
    if n < 16:
        return BRIGHT[n - 8]
    if n < 232:
        n -= 16
        return "#%02x%02x%02x" % (CUBE[n // 36], CUBE[(n // 6) % 6], CUBE[n % 6])
    g = 8 + (n - 232) * 10
    return "#%02x%02x%02x" % (g, g, g)


class _State:
    __slots__ = ("fg", "bg", "bold", "dim", "italic", "underline", "reverse", "strike")

    def __init__(self):
        self.reset()

    def reset(self):
        self.fg = self.bg = None
        self.bold = self.dim = self.italic = self.underline = self.reverse = self.strike = False

    def apply(self, params: str) -> None:
        codes = [int(p) for p in params.replace(":", ";").split(";") if p.isdigit()] or [0]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == 0:
                self.reset()
            elif c == 1:
                self.bold = True
            elif c == 2:
                self.dim = True
            elif c == 3:
                self.italic = True
            elif c == 4:
                self.underline = True
            elif c == 7:
                self.reverse = True
            elif c == 9:
                self.strike = True
            elif c == 22:
                self.bold = self.dim = False
            elif c == 23:
                self.italic = False
            elif c == 24:
                self.underline = False
            elif c == 27:
                self.reverse = False
            elif c == 29:
                self.strike = False
            elif 30 <= c <= 37:
                self.fg = BASE[c - 30]
            elif 90 <= c <= 97:
                self.fg = BRIGHT[c - 90]
            elif 40 <= c <= 47:
                self.bg = BASE[c - 40]
            elif 100 <= c <= 107:
                self.bg = BRIGHT[c - 100]
            elif c == 39:
                self.fg = None
            elif c == 49:
                self.bg = None
            elif c in (38, 48):
                colour, consumed = self._extended(codes, i)
                if consumed:
                    if c == 38:
                        self.fg = colour
                    else:
                        self.bg = colour
                    i += consumed
            i += 1

    @staticmethod
    def _extended(codes: list[int], i: int) -> tuple[str | None, int]:
        if i + 1 < len(codes) and codes[i + 1] == 5 and i + 2 < len(codes):
            return xterm(codes[i + 2]), 2
        if i + 1 < len(codes) and codes[i + 1] == 2 and i + 4 < len(codes):
            return "#%02x%02x%02x" % tuple(min(255, v) for v in codes[i + 2:i + 5]), 4
        return None, 0

    def css(self) -> str:
        fg, bg = (self.bg, self.fg) if self.reverse else (self.fg, self.bg)
        decl = []
        if fg:
            decl.append(f"color:{fg}")
        if bg:
            decl.append(f"background:{bg}")
        if self.bold:
            decl.append("font-weight:700")
        if self.dim:
            decl.append("opacity:.62")
        if self.italic:
            decl.append("font-style:italic")
        deco = " ".join(x for x in ("underline" if self.underline else "",
                                    "line-through" if self.strike else "") if x)
        if deco:
            decl.append(f"text-decoration:{deco}")
        return ";".join(decl)


def to_html(text: str) -> str:
    """ANSI -> a run of <span>s. Whitespace is preserved by the page's CSS."""
    text = NON_SGR.sub("", strip_shell_escapes(text))
    state, out, pos, seg = _State(), [], 0, None
    for match in TOKEN.finditer(text):
        chunk = text[pos:match.start()]
        if chunk:
            out.append(_span(chunk, state, seg))
        sgr, bits = match.group(1), match.group(2)
        if sgr is not None:
            state.apply(sgr)
        else:
            seg = int(bits.translate(BITS), 2) if bits else None
        pos = match.end()
    if text[pos:]:
        out.append(_span(text[pos:], state, seg))
    return "".join(out)


def _span(chunk: str, state: _State, seg: int | None = None) -> str:
    body = escape(chunk).replace("\n", "<br>")
    css = state.css()
    attrs = (f' style="{css}"' if css else "") + (f' data-seg="{seg}"' if seg is not None else "")
    return f"<span{attrs}>{body}</span>"
