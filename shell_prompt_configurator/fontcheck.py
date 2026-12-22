"""Minimal TrueType cmap reader - answers 'does my installed font have this glyph?'

Parses only what is needed: the table directory and cmap subtable formats 4 and 12.
No third-party dependency, no font rendering.
"""

import struct
from functools import lru_cache
from pathlib import Path

FONT_DIRS = [
    Path.home() / "Library" / "Fonts",
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts"),
    Path.home() / ".local" / "share" / "fonts",
    Path.home() / ".fonts",
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
]


def find_fonts(pattern: str = "nerd") -> list[Path]:
    hits = []
    for d in FONT_DIRS:
        if not d.is_dir():
            continue
        for ext in ("*.ttf", "*.otf"):
            # Linux packages put fonts in subfolders (/usr/share/fonts/TTF/...)
            hits.extend(p for p in d.rglob(ext) if pattern.lower() in p.name.lower())
    return sorted(hits)


def _tables(data: bytes) -> dict[str, tuple[int, int]]:
    if data[:4] == b"ttcf":
        (offset,) = struct.unpack(">I", data[12:16])
    else:
        offset = 0
    num_tables = struct.unpack(">H", data[offset + 4: offset + 6])[0]
    out = {}
    pos = offset + 12
    for _ in range(num_tables):
        tag, _checksum, off, length = struct.unpack(">4sIII", data[pos: pos + 16])
        out[tag.decode("latin-1")] = (off, length)
        pos += 16
    return out


def _parse_format4(data: bytes, off: int) -> set[int]:
    seg_x2 = struct.unpack(">H", data[off + 6: off + 8])[0]
    seg = seg_x2 // 2
    ends = struct.unpack(f">{seg}H", data[off + 14: off + 14 + seg_x2])
    starts_off = off + 14 + seg_x2 + 2
    starts = struct.unpack(f">{seg}H", data[starts_off: starts_off + seg_x2])
    deltas_off = starts_off + seg_x2
    deltas = struct.unpack(f">{seg}h", data[deltas_off: deltas_off + seg_x2])
    ranges_off = deltas_off + seg_x2
    ranges = struct.unpack(f">{seg}H", data[ranges_off: ranges_off + seg_x2])

    codes: set[int] = set()
    for i in range(seg):
        if starts[i] > ends[i] or starts[i] == 0xFFFF:
            continue
        for cp in range(starts[i], ends[i] + 1):
            if ranges[i] == 0:
                gid = (cp + deltas[i]) & 0xFFFF
            else:
                idx = ranges_off + i * 2 + ranges[i] + (cp - starts[i]) * 2
                if idx + 2 > len(data):
                    continue
                gid = struct.unpack(">H", data[idx: idx + 2])[0]
                if gid:
                    gid = (gid + deltas[i]) & 0xFFFF
            if gid:
                codes.add(cp)
    return codes


def _parse_format12(data: bytes, off: int) -> set[int]:
    n_groups = struct.unpack(">I", data[off + 12: off + 16])[0]
    codes: set[int] = set()
    pos = off + 16
    for _ in range(n_groups):
        start, end, _gid = struct.unpack(">III", data[pos: pos + 12])
        if end - start < 0x20000:
            codes.update(range(start, end + 1))
        pos += 12
    return codes


@lru_cache(maxsize=8)
def codepoints(font_path: str) -> frozenset[int]:
    data = Path(font_path).read_bytes()
    off, _len = _tables(data)["cmap"]
    n = struct.unpack(">H", data[off + 2: off + 4])[0]
    subtables = []
    for i in range(n):
        pid, eid, sub_off = struct.unpack(">HHI", data[off + 4 + i * 8: off + 12 + i * 8])
        subtables.append((pid, eid, off + sub_off))

    codes: set[int] = set()
    for _pid, _eid, sub in subtables:
        fmt = struct.unpack(">H", data[sub: sub + 2])[0]
        if fmt == 4:
            codes |= _parse_format4(data, sub)
        elif fmt == 12:
            codes |= _parse_format12(data, sub)
    return frozenset(codes)


def has(font_path: str, codepoint: int) -> bool:
    return codepoint in codepoints(font_path)


@lru_cache(maxsize=64)
def family(font_path: str) -> str:
    """The CSS-usable family name, read out of the `name` table (nameID 1)."""
    data = Path(font_path).read_bytes()
    entry = _tables(data).get("name")
    if not entry:
        return Path(font_path).stem
    off = entry[0]
    count, string_off = struct.unpack(">HH", data[off + 2: off + 6])
    best = None
    for i in range(count):
        pid, eid, _lid, nid, length, str_pos = struct.unpack(">6H", data[off + 6 + i * 12: off + 18 + i * 12])
        if nid != 1:
            continue
        start = off + string_off + str_pos
        raw = data[start: start + length]
        try:
            name = raw.decode("utf-16-be" if pid == 3 else "latin-1").strip("\x00").strip()
        except UnicodeDecodeError:
            continue
        if name and (best is None or pid == 3):
            best = name
    return best or Path(font_path).stem


def families(pattern: str = "nerd") -> list[str]:
    seen = {}
    for path in find_fonts(pattern):
        try:
            seen.setdefault(family(str(path)), None)
        except (struct.error, OSError):
            continue
    return sorted(seen)
