# shell-prompt-configurator

A bench for tweaking a [Starship](https://starship.rs) prompt without pushing it to
your shell and hoping. It builds throwaway git repositories in every state a prompt
can react to - clean, dirty, mid-rebase, three commits behind, detached at a tag -
and renders your config against all of them by calling the real `starship` binary.
Nothing here simulates a prompt. What you see is what the binary prints.

Python standard library only. No dependencies and no build. The browser side is
three files of vanilla JS and CSS.

## Install

You need Python 3.11 or later, `git`, and [`starship`](https://starship.rs/guide/).
A [Nerd Font](https://www.nerdfonts.com/font-downloads) is optional, but most presets
use its glyphs. `node` is only for the JS tests.

```bash
pipx install git+https://github.com/szulawski/shell-prompt-configurator.git
lab doctor             # what is installed, what is missing, how to get it
lab serve              # click a prompt together in a browser
lab preview powerline
```

The package installs two commands, `lab` and `shell-prompt-configurator`. They are the same
program. Use `shell-prompt-configurator` if another tool already owns `lab` (the GitLab CLI does).

Your drafts go to `~/.local/share/shell-prompt-configurator/drafts` (`$XDG_DATA_HOME` is respected,
and `SHELL_PROMPT_CONFIGURATOR_DRAFTS` overrides it). Fixtures go to `~/.cache/shell-prompt-configurator`.

To work on the code, clone the repository and run `./lab` from the checkout. It needs
no install step.

It runs on macOS, Linux and WSL. `lab doctor` detects your OS, package manager
(Homebrew, apt, dnf, pacman, zypper, apk) and shell (zsh, bash, fish, PowerShell), and
prints install lines for that machine. Native Windows is not supported.

## The builder

`lab serve` opens a page on `127.0.0.1:9999`. Your prompt sits at the top, rendered by
the real binary. Below it, three numbered steps, because that is the actual order:

**1. Pick what you want to see.** Every starship module is described in the words you
would use looking at a prompt ("what changed", "cluster context", "how long that took")
with its module name next to it. Press **Add** and it goes into the prompt.

**2. Arrange them.** Top to bottom on this list is left to right in your terminal.
Move a segment, remove it, or open it to change colour, symbol and layout. `⌘Z` undoes
anything on the page.

**3. Read the config it wrote.** The TOML is the source of truth and lives in a drawer
at the bottom, along with the palette wells, the width slider and the state comparison.
Every edit is line-level, so your comments and formatting survive a round trip. Type in
it directly and the rest of the page follows.

Save a draft with `⌘S`. **Use this prompt** writes `~/.config/starship.toml` and
backs up the previous one. The server binds loopback and refuses any request whose
`Host` header is not localhost.

### Why is this segment blank?

The reason a prompt builder is worth having at all: a module that renders nothing looks
identical whether it is switched off, missing its tool, or simply has nothing to say
here. Each segment carries a status lamp checked against **your machine**:

| | |
| --- | --- |
| green | ready - the tool is installed and has something to report |
| orange | the tool is not on your PATH, with the install line for your package manager |
| amber | installed, but nothing to report - `kubectl` with no current context, `az` not logged in |

Twenty-one modules ship disabled in starship's own defaults, `kubernetes` among them.
Adding one of those writes `disabled = false` for you and says so. Each segment also
states when it appears at all - `golang` only inside a folder with `go.mod` and friends,
`git_status` only in a repository, `cmd_duration` only past its threshold. Those lines
come from `starship print-config`, not from a table I typed out, so they cannot drift
away from the binary you have installed.

## Commands

| | |
| --- | --- |
| `lab serve` | the browser builder |
| `lab preview <config>` | render one config across every scenario |
| `lab preview <config> --watch` | re-render on every save |
| `lab compare a b c` | the same scenario under several configs, stacked |
| `lab module git_status <config>` | one module across every scenario |
| `lab explain <config> --scenario polyglot` | starship's own breakdown |
| `lab states` | list the scenarios and their tags |
| `lab icons` | curated glyph sets |
| `lab icons kubernetes --verify` | search 12k glyph names, check the installed font |
| `lab expand <file> --write` | turn `{{nf:name}}` tokens into real glyphs |
| `lab lint <config>` | name every glyph, flag missing ones and silent config mistakes |
| `lab new mine --from powerline` | start a draft |
| `lab apply mine` | install to `~/.config/starship.toml`, backing up what was there |
| `lab restore` | list and roll back those backups |
| `lab shell <config>` | drop into your own shell inside a fixture |
| `lab doctor` | check starship, fonts, terminal font and shell wiring |
| `lab build` / `lab clean` | manage the fixture cache |

Narrow any rendering command with `--only clean mixed diverged` or
`--tag git sync`, and widen it with `--right` to include `right_format`.

## The scenarios

`lab states` prints them. The ones that matter:

- **git contents** - `clean`, `dirty`, `staged`, `untracked`, `mixed`
  (staged + modified + deleted + renamed + untracked all at once)
- **vs upstream** - `ahead`, `behind`, `diverged`, and `stale` (behind *and* last
  fetched three days ago)
- **in-flight** - `conflicted`, `rebasing`, `detached`, `tagged`, `stashed`
- **layout stress** - `longbranch`, `deep`, `readonly`, `narrow` (60 columns)
- **shell state** - `error` (exit 130), `slow` (9.5 s), `jobs` (3 running)
- **no repo** - `home`, `plain`

Fixtures live in `~/.cache/shell-prompt-configurator/fixtures`, are built once and reused, and use
a local bare remote so `ahead`/`behind` are real rather than faked. Your global git
hooks are disabled inside them, so a `gitleaks` pre-commit hook will not fire.

## Presets

| | |
| --- | --- |
| `minimal` | path, branch, one status glyph. Single line, no newline before it. |
| `underline` | coloured underlined sections, no background blocks, no separator glyphs. Survives any font. |
| `powerline` | background blocks with hard dividers, `prev_bg` chaining, character on line two. |
| `boxed` | `╭─ ... ╰─❯` with `$fill` pushing tooling and clock to the right edge. |

`lab compare minimal underline powerline boxed --only mixed` puts them side by
side in one screen.

## Three things worth knowing

**`palette = "..."` must come before `[palettes.*]`.** Put it after the table header
and TOML reads it as a key *inside* the table. The root palette is then unset, every
colour name fails to resolve, and starship renders the whole prompt with no colour at
all without saying a word about it. This ate an evening. `lab lint` now catches it,
along with any style referencing a palette entry that does not exist.

**Separators live inside modules, not in the root format.** Every block in
`powerline.toml` starts with `[](fg:prev_bg bg:own_colour)`. A module
that renders nothing then contributes no separator, and two neighbours sharing a
background get a separator whose foreground matches its background - an invisible
join. Details and the failure mode it avoids: `shell_prompt_configurator/recipes/sections-and-colors.md`.

**Starship never fetches.** `ahead`/`behind` compares against your local
remote-tracking refs, so on a repo you have not fetched in a week it reports zero and
means nothing. `recipes/git-conditions.md` has a `custom.fetch_age` module that reports the age of
`.git/FETCH_HEAD` rather than pretending. Options, including an async zsh `precmd` fetcher:
`shell_prompt_configurator/recipes/git-conditions.md`.

## Authoring with glyph names

Private-use-area characters get silently dropped by editors, clipboards and language
models. Write the name and expand it:

```toml
symbol = "{{nf:dev-git_branch}}"
```

```bash
lab expand mine --write
lab lint mine
```

Names come from `shell_prompt_configurator/data/glyphnames.json`, vendored from upstream Nerd Fonts (3.5.1) and
refreshable with `lab icons --update` (the fresh copy goes to `~/.local/share/shell-prompt-configurator`). `lab lint` reads the `cmap` table out of your
installed `.ttf` directly, so "the font has this glyph" is a fact, not a guess.

## Caveats

- `kubernetes`, `gcloud`, `azure` and `docker_context` read your **real** environment.
  Previews show your actual cluster context and subscription, and show nothing when
  you have no current context set. `azure` hits the network on a cold cache, and
  subscription names are long, so alias them with `[azure.subscription_aliases]`.
- The `--right` column uses the same east-asian-width rule as starship, so private-use
  Nerd Font glyphs count as one column. That matches what the terminal does with the
  cursor, whatever the font draws.
- Starship gives every module 500 ms (`command_timeout`) and silently drops the ones
  that overrun. On a loaded machine `java` and `dotnet` blink in and out of the preview
  for that reason alone. Raise it in your config if a segment keeps disappearing.
- The availability lamps are probed again each time the page gets focus, so a tool you
  install in another window turns green when you switch back.
- Install lines on Linux come from a hand-kept table of package names. Where a distro
  package is not known, the page offers the tool's own installer or Homebrew.

## Tests

```bash
python3 -m unittest discover -s tests -v   # Python + the JS suite
node tests/toml.test.mjs                   # the builder's TOML surgery on its own
```

What they actually assert: fixtures really are in the state they claim; every preset
renders every scenario without starship reporting a config error; every glyph in every
preset exists in the installed font; git statuses do not collapse into the same output;
the powerline chain leaves nothing behind outside a repo; the audit catches the palette
mistakes; every module the parts catalogue describes still exists in the installed
binary; the API rejects a non-loopback `Host` and cannot serve files outside `web/`;
and - the one that matters for the builder - **reordering the chain in the browser
produces a config that renders byte-identical output** to the one it started from.

The JS suite runs from Python too, so `python3 -m unittest` covers both. It skips
itself if `node` is not installed.
