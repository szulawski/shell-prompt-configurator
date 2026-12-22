/* Unit checks for the builder's TOML surgery. Run: node tests/toml.test.mjs */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const {
  getValue, setKey, parseChain, buildFormat, rootFormat, writeChain,
  paletteKeys, paletteName, parseStyle, styleString, moduleNames,
} = await import(join(here, "..", "shell_prompt_configurator", "web", "toml.js"));

let passed = 0;
function check(name, fn) {
  fn();
  passed++;
  console.log(`  ok  ${name}`);
}

const SAMPLE = `"$schema" = 'https://starship.rs/config-schema.json'
add_newline = true

format = """
$directory\\
$git_branch \\
$git_status\\
$line_break\\
$character"""

palette = "lab"

[palettes.lab]
c_dir = "#61afef"
c_git = "#98c379"

# a comment that must survive
[directory]
style = "bold underline c_dir"
format = "[$path]($style) "

[git_branch]
symbol = "b "
style = "fg:c_git bold"
`;

check("root format resolves line-ending backslashes", () => {
  assert.equal(rootFormat(SAMPLE), "$directory$git_branch $git_status$line_break$character");
});

check("whitespace before a trailing backslash is preserved", () => {
  const items = parseChain(rootFormat(SAMPLE));
  const literals = items.filter((i) => i.type === "literal").map((i) => i.text);
  assert.deepEqual(literals, [" "]);
});

check("chain round-trips through parse and build", () => {
  const items = parseChain(rootFormat(SAMPLE));
  const rebuilt = writeChain(SAMPLE, items);
  assert.equal(rootFormat(rebuilt), rootFormat(SAMPLE));
});

check("reordering only touches the format block", () => {
  const items = parseChain(rootFormat(SAMPLE));
  const [branch] = items.splice(1, 1);
  items.splice(0, 0, branch);
  const rebuilt = writeChain(SAMPLE, items);
  assert.match(rebuilt, /# a comment that must survive/);
  assert.equal(getValue(rebuilt, "git_branch", "symbol"), "b ");
  assert.match(rootFormat(rebuilt), /^\$git_branch\$directory/);
});

check("values are read out of the right table", () => {
  assert.equal(getValue(SAMPLE, "directory", "style"), "bold underline c_dir");
  assert.equal(getValue(SAMPLE, "git_branch", "style"), "fg:c_git bold");
  assert.equal(getValue(SAMPLE, "nosuch", "style"), null);
});

check("setKey replaces, inserts and deletes in place", () => {
  const replaced = setKey(SAMPLE, "directory", "style", '"bold red"');
  assert.equal(getValue(replaced, "directory", "style"), "bold red");
  assert.equal(replaced.split("\n").length, SAMPLE.split("\n").length);

  const inserted = setKey(SAMPLE, "git_branch", "disabled", "true");
  assert.equal(getValue(inserted, "git_branch", "disabled"), "true");

  const deleted = setKey(inserted, "git_branch", "disabled", null);
  assert.equal(getValue(deleted, "git_branch", "disabled"), null);

  const fresh = setKey(SAMPLE, "cmd_duration", "min_time", "1500");
  assert.equal(getValue(fresh, "cmd_duration", "min_time"), "1500");
});

check("palette is read from the table the root declaration points at", () => {
  assert.equal(paletteName(SAMPLE), "lab");
  assert.deepEqual(paletteKeys(SAMPLE).map((e) => e.key), ["c_dir", "c_git"]);
});

check("style tokens survive a parse and rebuild", () => {
  const style = parseStyle("bold underline fg:c_git bg:c_dir");
  assert.equal(style.fg, "c_git");
  assert.equal(style.bg, "c_dir");
  assert.deepEqual([...style.attrs].sort(), ["bold", "underline"]);
  assert.equal(styleString(style), "bold underline fg:c_git bg:c_dir");
  assert.equal(parseStyle("red").fg, "red");
});

check("module tables exclude the palette", () => {
  assert.deepEqual(moduleNames(SAMPLE), ["directory", "git_branch"]);
});

check("array-of-table sub-entries are not treated as modules", () => {
  const withContexts = SAMPLE + '\n[[kubernetes.contexts]]\ncontext_pattern = ".*prod.*"\n';
  assert.ok(!moduleNames(withContexts).includes("kubernetes.contexts"));
});

check("custom modules are addressable", () => {
  const withCustom = SAMPLE + '\n[custom.jira]\nstyle = "c_git"\n';
  assert.ok(moduleNames(withCustom).includes("custom.jira"));
  assert.equal(getValue(withCustom, "custom.jira", "style"), "c_git");
});

check("every shipped preset round-trips its chain unchanged", () => {
  const presets = ["minimal", "underline", "powerline", "boxed"];
  for (const name of presets) {
    const text = readFileSync(join(here, "..", "shell_prompt_configurator", "presets", `${name}.toml`), "utf8");
    const before = rootFormat(text);
    const after = rootFormat(writeChain(text, parseChain(before)));
    assert.equal(after, before, `${name} chain changed on round trip`);
  }
});

console.log(`\n${passed} passed`);
