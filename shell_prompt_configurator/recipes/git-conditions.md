# Conditional git rendering

Which module answers which question, and what it costs you.

## The module map

| You want to know | Module | Key variables |
| --- | --- | --- |
| branch name | `git_branch` | `$branch`, `$remote_name`, `$remote_branch` |
| detached HEAD / tag | `git_commit` | `$hash`, `$tag` (`only_detached = true` by default) |
| mid-operation | `git_state` | `$state`, `$progress_current`, `$progress_total` |
| working tree contents | `git_status` | `$all_status` |
| position vs upstream | `git_status` | `$ahead_behind` |
| churn in the diff | `git_metrics` | `$added`, `$deleted` (disabled by default) |

`$all_status` is shorthand for, in order:

```
$conflicted$stashed$deleted$renamed$modified$typechanged$staged$untracked
```

Every one of those takes `${count}`. `$ahead_behind` picks exactly one of
`ahead` / `behind` / `diverged` / `up_to_date`, and `diverged` additionally gives you
`${ahead_count}` and `${behind_count}`.

Check any of it against a real repo instead of guessing:

```bash
./lab module git_status powerline --tag git sync
```

## Clean vs dirty

`git_status` renders nothing for a clean tree only if the empty parts sit inside a
conditional group. This is the difference between a tidy prompt and a stray pair of
brackets following you around:

```toml
# disappears when clean
format = "([\\[$all_status$ahead_behind\\]]($style) )"

# always renders - useful when you need the block's background colour to stay put
format = "[$all_status$ahead_behind ]($style)"
```

`up_to_date = ""` is what keeps the clean case silent. Set it to a glyph if you
would rather have a positive signal than an absence.

## Outdated - the part nobody tells you

**Starship never runs `git fetch`.** `$ahead_behind` compares `HEAD` against the
local remote-tracking ref, so it reports how stale you were the last time something
fetched. On a repo you have not fetched in a week, `behind` shows `0` and means
nothing.

Three honest ways out, in increasing order of intrusiveness:

1. **Report the staleness instead of hiding it.** This module prints the age of
   `.git/FETCH_HEAD` once it crosses four hours. You still do not know whether you are
   behind, but you know that you do not know.

   ```toml
   [custom.fetch_age]
   description = "hours since the last fetch, once it gets stale"
   require_repo = true
   # GNU `stat -c %Y` first, BSD `stat -f %m` as the fallback: Linux and macOS.
   when = 'f="$(git rev-parse --git-dir)/FETCH_HEAD"; [ -f "$f" ] && [ $(( ( $(date +%s) - $(stat -c %Y "$f" 2>/dev/null || stat -f %m "$f") ) / 3600 )) -ge 4 ]'
   command = 'printf "%dh" $(( ( $(date +%s) - $(f="$(git rev-parse --git-dir)/FETCH_HEAD"; stat -c %Y "$f" 2>/dev/null || stat -f %m "$f") ) / 3600 ))'
   format = "[ 󰭽 $output ](bold yellow)"
   ```

   The condition lives in `when`, because a custom module with empty output still
   renders its format.

2. **Fetch on a timer, outside the prompt.** A launchd agent or cron entry running
   `git fetch --all --prune` over your active repos. Note that `git maintenance start`
   is not a substitute: its prefetch task writes to `refs/prefetch/*`, so `@{u}` does
   not move and `ahead_behind` does not change.

3. **Fetch asynchronously from zsh.** A `precmd` hook that kicks off a detached fetch
   at most once every N minutes. Cheap to write, and it makes every prompt after the
   first one honest:

   ```zsh
   _lab_autofetch() {
     git rev-parse --is-inside-work-tree &>/dev/null || return
     local head="$(git rev-parse --git-dir)/FETCH_HEAD"
     local age=$(( $(date +%s) - $(stat -c %Y "$head" 2>/dev/null || stat -f %m "$head" 2>/dev/null || echo 0) ))
     (( age < 600 )) && return
     (git fetch --quiet --all --prune &> /dev/null &)
   }
   autoload -U add-zsh-hook && add-zsh-hook precmd _lab_autofetch
   ```

   GNU `stat -c %Y` runs first and BSD `stat -f %m` catches macOS, so the hook works on both.

Whichever you pick, the `stale` scenario in the lab reproduces it: a repo two commits
behind whose `FETCH_HEAD` is three days old.

```bash
lab preview mine --only behind stale diverged   # with the module in your draft
```

## Anything git does not expose

`custom` modules shell out. Two rules worth internalising:

- **Put the condition in `when`, not in the command.** A custom module whose command
  prints nothing still renders its `format`, which leaves a bare icon on every prompt.
  `when` returning non-zero is what suppresses the module.
- **`require_repo = true`** stops it running at all outside a work tree, which matters
  because this runs on every single prompt.

A ticket key lifted out of the branch name is the pattern:

```toml
[custom.jira]
require_repo = true
command = "git branch --show-current | grep -oE '[A-Z][A-Z0-9]+-[0-9]+' | head -1"
when    = "git branch --show-current | grep -qE '[A-Z][A-Z0-9]+-[0-9]+'"
format  = "[ $output]($style)"
```

Both the command and the condition run per prompt. Keep them under `command_timeout`
(default 500 ms), and remember you are paying that cost
on every `cd`.

## Cheap wins that are off by default

```toml
[git_status]
ignore_submodules = true   # skip submodule scanning in large monorepos

[git_metrics]
disabled = false           # +42 -7 next to the branch
```

`scan_timeout` (root level) caps how long starship spends detecting languages per
directory. Lowering it to ~30 ms is the single biggest speed-up in a big repo.
