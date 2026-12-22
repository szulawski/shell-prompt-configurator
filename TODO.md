# TODO

## Lab

- [x] `custom.fetch_age` is BSD-only (`stat -f %m`). Now GNU `stat -c %Y` first, BSD fallback.
- [x] ~~`--right` column maths: read the font's `hmtx` table.~~ Dropped. The terminal
      grid decides columns, not glyph advance width, and starship itself counts with
      `unicode-width`. Matching starship is the correct target, and it already does.
- [x] Builder page has no undo. `⌘Z` now walks back a stack of committed configs.
- [x] All 104 modules are described, with install lines per package manager.
      Linux package names for the long tail are unverified on real distros.
- [x] Availability lamps re-probe on window focus (TTL 5 s), no reload needed.
- [x] `docker context show` probe replaced by reading `~/.docker/config.json` and
      `DOCKER_CONTEXT`/`DOCKER_HOST`, which is what starship reads anyway.
- [x] Install hints detect OS and package manager (brew, apt, dnf, pacman, zypper, apk).
