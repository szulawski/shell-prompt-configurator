# Coloured sections: backgrounds, underlines, separators

## Style syntax

A style string is a space-separated bag of tokens, evaluated left to right:

```
"bold underline fg:#4c8bf5 bg:c_git"
```

- colours: `red`, `bright-red`, `#4c8bf5`, `1`–`255` (ANSI 256)
- prefixes: `fg:` (default if omitted), `bg:`
- attributes: `bold`, `italic`, `underline`, `dimmed`, `inverted`, `blink`, `strikethrough`
- `none` clears everything before it
- `prev_fg` / `prev_bg` resolve to the previous rendered segment's colours

Named palettes keep hex codes in one place:

```toml
[palettes.lab]
c_git = "#5cb85c"

palette = "lab"
```

Palette names are usable anywhere a colour is: `"fg:c_git"`, `"bold c_git"`.

## Underline sections

No separator glyphs, no font risk, works over ssh into anything:

```toml
[directory]
style = "bold underline #5aa9e6"
```

Underline is drawn across the styled text only, so the padding you put *outside*
the `[...]($style)` brackets stays unlined. That is the whole trick:

```toml
format = "[$path]($style) "     # underline stops before the space
format = "[$path ]($style)"     # underline runs under the trailing space too
```

See `presets/underline.toml`.

## Background blocks and the orphan-separator problem

The naive powerline puts separators in the root `format`:

```toml
format = "$directory[](fg:c_dir bg:c_git)$git_branch"
```

Leave the repo and `git_branch` renders nothing, but the arrow is still there -
a green triangle floating on the terminal background.

Fix: **every module carries its own leading separator, coloured `fg:prev_bg`.**

```toml
[directory]
format = "[](fg:prev_bg bg:c_dir)[ $path ]($style)"

[git_branch]
format = "[](fg:prev_bg bg:c_git)[ $symbol $branch]($style)"
```

Two things fall out of this for free:

- a module that renders nothing contributes no separator
- two adjacent modules sharing a background produce a separator whose foreground
  equals its background, i.e. an invisible join - which is exactly what you want
  between `$golang` and `$nodejs`

Open the chain with a half circle and close it with `fg:prev_bg`:

```toml
format = """
[](fg:c_os)\
$os$directory$git_branch$git_status\
[](fg:prev_bg)\
$line_break$character"""
```

`presets/powerline.toml` is built this way. Prove the
empty case rather than trusting it:

```bash
./lab preview powerline --only plain home
```

## Separator glyphs

```bash
./lab icons --curated powerline --verify
```

The ones worth knowing:

| Glyph name | Codepoint | Shape |
| --- | --- | --- |
| `pl-left_hard_divider` | U+E0B0 | filled right-pointing triangle |
| `pl-left_soft_divider` | U+E0B1 | thin right-pointing chevron |
| `pl-right_hard_divider` | U+E0B2 | filled left-pointing triangle |
| `ple-left_half_circle_thick` | U+E0B6 | filled left cap |
| `ple-right_half_circle_thick` | U+E0B4 | filled right cap |
| `ple-flame_thick` | U+E0C0 | flame |
| `ple-honeycomb` | U+E0CC | hexagon |

Soft dividers (`E0B1`) are drawn in the *text* colour on the *same* background, so
they separate items inside one block rather than between blocks.

## Two-line layouts

`$line_break` splits the prompt; `$fill` stretches to push everything after it to the
right edge of the terminal.

```toml
format = """
[╭─](c_line)$directory$git_branch\
$fill\
$cmd_duration$time\
$line_break\
[╰─](c_line)$character"""

[fill]
symbol = "─"
style = "c_line"
```

Box-drawing characters (`╭ ╰ ─ │`) are ordinary Unicode, not Nerd Fonts glyphs, so
they render in any monospace font. `presets/boxed.toml`.

`right_format` is a separate thing: it renders on the same line as the *last* line of
the prompt, flush right, and zsh redraws it independently. Use it for information you
do not want shifting the cursor position - clock, exit status, duration.

## Authoring with glyph names

Pasting private-use-area characters through editors, clipboards and LLMs loses them
silently. Write the name instead and expand it:

```toml
symbol = "{{nf:dev-git_branch}}"
```

```bash
lab expand mine --write
lab lint mine            # every glyph named + checked against the font
```

(Do not run `expand --write` on this file - it would replace the example above.)

## Speed

Colours are free. Modules are not.

```bash
starship timings                # per-module cost in the current directory
./lab explain powerline --scenario polyglot
```

`scan_timeout` (root, default 30 ms) caps per-directory language detection.
`command_timeout` (default 500 ms) caps anything that shells out - every `custom`
module, plus `azure`, `gcloud` and `kubernetes`.
