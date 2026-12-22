/* The builder. Three moves: pick a segment, arrange it, look at the terminal.
 *
 * The TOML in the drawer stays the single source of truth - every control here
 * rewrites lines in it and then asks the server to render the result. Nothing
 * on this page guesses what starship would print.
 */

import {
  ATTRS, BASE_COLOURS, getValue, setKey, markChain, parseChain, rootFormat, writeChain,
  paletteKeys, paletteName, parseStyle, styleString,
} from "./toml.js";

const $ = (sel) => document.querySelector(sel);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};

const state = {
  boot: null,
  parts: [],
  byModule: {},
  toml: "",
  scenario: "mixed",
  compare: new Set(),
  open: null,
  lastField: null,
  glyphSet: null,
};

const moduleOf = (token) => token.replace(/^\$\{?/, "").replace(/\}$/, "");
const inChain = () => new Set(chain().filter((i) => i.type === "module").map((i) => moduleOf(i.text)));
const chain = () => parseChain(rootFormat(state.toml));
const partFor = (module) => state.byModule[module];

function say(message, tone) {
  const node = $("#status");
  node.textContent = message || "";
  node.dataset.tone = tone || "";
}

/* -------------------------------------------------------------- committing */

let timer = null;
const history = [];

function commit(toml, { flash = false, remember = true } = {}) {
  if (remember && state.toml && state.toml !== toml) history.push(state.toml);
  state.toml = toml;
  $("#toml").value = toml;
  draw();
  clearTimeout(timer);
  timer = setTimeout(() => preview(flash), 200);
}

function draw() {
  drawBin();
  drawChain();
  drawPalette();
}

/* ------------------------------------------------------------- 1. the bin */

function drawBin() {
  const query = $("#binSearch").value.trim().toLowerCase();
  const present = inChain();
  const wanted = state.parts.filter((p) => !query
    || p.module.includes(query)
    || p.title.toLowerCase().includes(query)
    || p.shows.toLowerCase().includes(query));

  const groups = new Map();
  for (const part of wanted) {
    if (!groups.has(part.group)) groups.set(part.group, []);
    groups.get(part.group).push(part);
  }

  const bin = $("#bin");
  bin.replaceChildren();
  if (!wanted.length) {
    bin.append(el("p", "chain-empty", `Nothing matches "${query}".`));
    return;
  }
  for (const [name, parts] of groups) {
    const box = el("details", "group");
    box.open = Boolean(query) || name === "Where am I" || name === "Git";
    const head = el("summary");
    head.append(el("span", null, name), el("em", null, `${parts.length}`));
    box.append(head);
    for (const part of parts) box.append(partRow(part, present.has(part.module)));
    bin.append(box);
  }
}

function partRow(part, already) {
  const row = el("article", "part");
  row.dataset.module = part.module;
  row.dataset.in = already ? "yes" : "no";

  const lamp = el("span", "lamp");
  lamp.dataset.state = part.state;
  lamp.title = lampTitle(part);

  const name = el("p", "part-name", part.title);
  name.append(el("code", null, part.module));

  const add = el("button", "btn part-add", "Add");
  add.onclick = () => addModule(part);

  row.append(lamp, name, add, el("p", "part-shows", part.shows));
  if (part.appears && part.appears !== "always") row.append(el("p", "part-when", `Shows up ${part.appears}`));
  const fix = fixLine(part);
  if (fix) row.append(fix);
  return row;
}

function lampTitle(part) {
  return { ready: "ready to use on this machine",
    install: "needs a tool you do not have",
    configure: "the tool is installed but has nothing to report",
    unknown: "not checked" }[part.state];
}

function fixLine(part) {
  if (part.state === "install") {
    const need = part.needs.find((n) => part.missing.includes(n.binary)) || part.needs[0];
    const box = el("p", "part-fix");
    box.dataset.state = "install";
    box.append(document.createTextNode(`Renders nothing until ${need.binary} is on your PATH. `));
    box.append(el("code", null, need.install));
    return box;
  }
  if (part.state === "configure" && part.unconfigured) {
    const box = el("p", "part-fix");
    box.dataset.state = "configure";
    const [text, command] = splitCommand(part.unconfigured);
    box.append(document.createTextNode(text));
    if (command) box.append(el("code", null, command));
    return box;
  }
  return null;
}

/** "…Set one: kubectl config use-context <name>" -> prose plus the command. */
function splitCommand(line) {
  const at = line.lastIndexOf(": ");
  return at === -1 ? [line, ""] : [line.slice(0, at + 2), line.slice(at + 2)];
}

function addModule(part) {
  const items = chain();
  const token = "$" + part.module;
  if (items.some((i) => i.text === token)) return;
  const stop = items.findIndex((i) => i.text === "$character");
  items.splice(stop === -1 ? items.length : stop, 0, { type: "module", text: token });

  let toml = writeChain(state.toml, items);
  if (part.disabledByDefault) toml = setKey(toml, part.module, "disabled", "false");
  for (const [key, value] of Object.entries(part.extra || {})) {
    toml = setKey(toml, part.module, key, JSON.stringify(value));
  }
  commit(toml, { flash: true });

  const notes = [`Added ${part.title}.`];
  if (part.disabledByDefault) notes.push("Starship ships this one off, so the config now sets disabled = false.");
  if (part.state === "install") notes.push(`It stays blank until you install ${part.missing.join(", ")}.`);
  if (part.state === "configure") notes.push("It stays blank here - the note in the list says why.");
  say(notes.join(" "), part.state === "ready" ? "" : "bad");
}

/* ----------------------------------------------------------- 2. the chain */

function drawChain() {
  const items = chain();
  const list = $("#chainList");
  list.replaceChildren();
  $("#chainEmpty").hidden = items.length > 0;

  let position = 0;
  items.forEach((item, index) => {
    const row = el("li", "seg");
    row.dataset.index = index;
    if (item.type === "literal") row.classList.add("seg-literal");
    else {
      row.onmouseenter = () => highlight(index);
      row.onmouseleave = () => highlight(null);
    }
    row.append(el("span", "seg-num", item.type === "module" ? String(++position) : "·"));

    const lamp = el("span", "lamp");
    const part = item.type === "module" ? partFor(moduleOf(item.text)) : null;
    lamp.dataset.state = part ? part.state : "unknown";
    if (item.type === "literal") lamp.style.visibility = "hidden";
    row.append(lamp);

    row.append(item.type === "module" ? moduleTitle(item, part, index) : literalTitle(item, index, items));
    row.append(tools(item, index, items));

    if (part && (part.state === "install" || part.state === "configure")) {
      const warn = el("p", "seg-warn", part.state === "install"
        ? `Blank until you install ${part.missing.join(", ")}.`
        : splitCommand(part.unconfigured)[0] + splitCommand(part.unconfigured)[1]);
      warn.dataset.state = part.state;
      row.append(warn);
    }
    if (state.open === index && item.type === "module") row.append(editor(moduleOf(item.text)));
    list.append(row);
  });
}

function moduleTitle(item, part, index) {
  const box = el("button", "seg-title", part ? part.title : moduleOf(item.text));
  box.type = "button";
  box.title = "Change colour, symbol and layout";
  box.setAttribute("aria-expanded", String(state.open === index));
  box.onclick = () => toggleEditor(index);
  box.append(el("code", null, item.text));
  return box;
}

function toggleEditor(index) {
  state.open = state.open === index ? null : index;
  drawChain();
}

/** Tie a chain row to its piece of the rendered prompt, in both directions. */
function highlight(index) {
  const screen = $("#screen");
  screen.querySelectorAll(".hl").forEach((node) => node.classList.remove("hl"));
  const hits = index == null ? [] : screen.querySelectorAll(`[data-seg="${index}"]`);
  hits.forEach((node) => node.classList.add("hl"));
  screen.classList.toggle("focus", hits.length > 0);
  for (const row of $("#chainList").children) row.classList.toggle("hl", row.dataset.index === String(index));

  const item = index == null ? null : chain()[index];
  const part = item && partFor(moduleOf(item.text));
  $("#hoverNote").textContent = item && !hits.length
    ? `${part ? part.title : moduleOf(item.text)} shows nothing in this repo state.` : "";
}

function literalTitle(item, index, items) {
  const box = el("label", "seg-title", "text");
  const input = document.createElement("input");
  input.type = "text";
  input.value = item.text;
  input.setAttribute("aria-label", "literal text in the prompt");
  input.onchange = () => {
    const next = [...items];
    next[index] = { type: "literal", text: input.value };
    commit(writeChain(state.toml, next.filter((i) => i.text !== "")));
  };
  box.append(input);
  return box;
}

function tools(item, index, items) {
  const box = el("div", "seg-tools");
  const move = (delta) => {
    const next = [...items];
    const [moved] = next.splice(index, 1);
    next.splice(index + delta, 0, moved);
    state.open = null;
    commit(writeChain(state.toml, next));
  };
  const button = (glyph, label, action, disabled) => {
    const node = el("button", null, glyph);
    node.title = label;
    node.setAttribute("aria-label", label);
    node.disabled = Boolean(disabled);
    node.onclick = action;
    return node;
  };
  box.append(button("↑", "Move earlier", () => move(-1), index === 0));
  box.append(button("↓", "Move later", () => move(1), index === items.length - 1));
  if (item.type === "module") {
    const edit = button("Edit", "Change colour, symbol and layout", () => toggleEditor(index));
    edit.setAttribute("aria-pressed", String(state.open === index));
    box.append(edit);
  }
  const remove = button("×", "Remove from the prompt", () => {
    state.open = null;
    commit(writeChain(state.toml, items.filter((_, i) => i !== index)));
  });
  remove.classList.add("seg-remove");
  box.append(remove);
  return box;
}

/* --------------------------------------------------- the inline style strip */

function colourSelect(value, onPick) {
  const node = document.createElement("select");
  const add = (v, label) => {
    const option = new Option(label ?? (v || "unset"), v);
    option.selected = v === value;
    node.append(option);
  };
  add("");
  for (const { key } of paletteKeys(state.toml)) add(key);
  for (const c of BASE_COLOURS) add(c);
  add("prev_bg", "prev_bg (the block before)");
  add("prev_fg", "prev_fg");
  if (value && ![...node.options].some((o) => o.value === value)) add(value);
  node.onchange = () => onPick(node.value);
  return node;
}

function labelled(text, control, wide) {
  const box = el("label", "field" + (wide ? " field-wide" : ""));
  box.append(el("span", null, text), control);
  return box;
}

function editor(module) {
  const box = el("div", "seg-edit");
  const style = parseStyle(getValue(state.toml, module, "style") || "");
  const write = (key, literal) => commit(setKey(state.toml, module, key, literal));
  const restyle = () => write("style", JSON.stringify(styleString(style)));

  box.append(labelled("Text colour", colourSelect(style.fg, (v) => { style.fg = v; restyle(); })));
  box.append(labelled("Background", colourSelect(style.bg, (v) => { style.bg = v; restyle(); })));

  const attrs = el("div", "attrs");
  for (const attr of ATTRS.slice(0, 4)) {
    const wrap = el("label", "check");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = style.attrs.has(attr);
    input.onchange = () => { input.checked ? style.attrs.add(attr) : style.attrs.delete(attr); restyle(); };
    wrap.append(input, document.createTextNode(attr));
    attrs.append(wrap);
  }
  box.append(labelled("Emphasis", attrs));

  const part = partFor(module) || {};
  box.append(labelled("Symbol", withGlyphs(textField(
    getValue(state.toml, module, "symbol") ?? part.symbol ?? "",
    (v) => write("symbol", v === "" ? null : JSON.stringify(v)),
  ))));

  box.append(labelled("Layout", textField(
    getValue(state.toml, module, "format") ?? "",
    (v) => write("format", v === "" ? null : JSON.stringify(v)),
  ), true));

  const note = el("p", "hint",
    `$symbol, $style and the module's own variables are substituted. Leave empty for starship's default.`);
  note.classList.add("field-wide");
  box.append(note);
  return box;
}

function textField(value, onChange) {
  const input = document.createElement("input");
  input.type = "text";
  input.value = value;
  input.onfocus = () => { state.lastField = input; };
  input.onchange = () => onChange(input.value);
  return input;
}

function withGlyphs(input) {
  const row = el("div", "row");
  const pick = el("button", "btn btn-ghost", "Glyphs");
  pick.type = "button";
  pick.onclick = () => { state.lastField = input; openGlyphs(); };
  row.append(input, pick);
  return row;
}

/* -------------------------------------------------------------- 3. drawer */

function drawPalette() {
  const box = $("#palette");
  box.replaceChildren();
  const keys = paletteKeys(state.toml);
  const name = paletteName(state.toml);
  $("#paletteHint").textContent = keys.length
    ? `Palette "${name}". Change one here and every segment using it repaints.`
    : "This config uses plain colour names. Add a [palettes.*] table to name your own.";
  for (const entry of keys) {
    const row = el("div", "swatch");
    const well = document.createElement("input");
    well.type = "color";
    well.value = /^#[0-9a-f]{6}$/i.test(entry.value) ? entry.value : "#888888";
    well.setAttribute("aria-label", entry.key);
    well.onchange = () => {
      const lines = state.toml.split("\n");
      lines[entry.line] = lines[entry.line].replace(/["'][^"']*["']/, `"${well.value}"`);
      commit(lines.join("\n"));
    };
    row.append(well, el("code", null, entry.key));
    box.append(row);
  }
}

/* -------------------------------------------------------------- rendering */

async function preview(flash) {
  const scenarios = [state.scenario, ...state.compare].filter((s, i, a) => a.indexOf(s) === i);
  const body = {
    toml: markChain(state.toml),
    scenarios,
    width: Number($("#width").value),
    right: $("#rightFmt").checked,
  };
  let data;
  try {
    data = await (await fetch("/api/render", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    })).json();
  } catch (err) {
    return say(`Cannot reach the lab server: ${err.message}`, "bad");
  }

  const problems = $("#problems");
  problems.replaceChildren();
  for (const line of data.problems || []) problems.append(el("p", "problem", line));
  if (data.fatal) {
    $("#screen").textContent = "";
    return;
  }

  const main = data.results.find((r) => r.scenario === state.scenario);
  const screen = $("#screen");
  if (main) {
    // Server-built markup: every character went through Python's html.escape().
    screen.innerHTML = main.html || "<span class='screen-wait'>this config prints nothing here</span>";
    $("#stateNote").textContent = main.error ? `starship says: ${main.error}` : "";
    if (flash && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      screen.classList.remove("flash");
      void screen.offsetWidth;
      screen.classList.add("flash");
    }
  }

  const compare = $("#compare");
  compare.replaceChildren();
  for (const result of data.results) {
    if (result.scenario === state.scenario) continue;
    compare.append(el("p", "compare-name", `${result.scenario}: ${result.desc}`));
    const row = el("div", "compare-row");
    row.innerHTML = result.html || "";
    compare.append(row);
  }
  $("#drawerHint").textContent = `(${state.toml.split("\n").length} lines)`;
}

/* --------------------------------------------------------------- glyphs */

function openGlyphs() {
  $("#glyphs").showModal();
  if (!$("#glyphGrid").childElementCount) showGlyphSet(Object.keys(state.boot.curated)[0]);
}

function drawGlyphSets() {
  const box = $("#glyphSets");
  box.replaceChildren();
  for (const name of Object.keys(state.boot.curated)) {
    const button = el("button", null, name);
    button.type = "button";
    button.setAttribute("aria-pressed", String(state.glyphSet === name));
    button.onclick = () => showGlyphSet(name);
    box.append(button);
  }
}

function showGlyphSet(name) {
  state.glyphSet = name;
  drawGlyphSets();
  showGlyphs(state.boot.curated[name]);
}

function showGlyphs(list) {
  const grid = $("#glyphGrid");
  grid.replaceChildren();
  for (const glyph of list) {
    const button = el("button", null, glyph.char);
    button.type = "button";
    button.title = glyph.name;
    button.onclick = () => insertGlyph(glyph.char);
    grid.append(button);
  }
}

function insertGlyph(char) {
  const field = state.lastField;
  if (!field) return say("Open a segment and click into Symbol first", "bad");
  const at = field.selectionStart ?? field.value.length;
  field.value = field.value.slice(0, at) + char + field.value.slice(field.selectionEnd ?? at);
  field.dispatchEvent(new Event("change"));
  $("#glyphs").close();
}

/* ---------------------------------------------------------------- wiring */

async function loadConfig(ref) {
  const data = await (await fetch(`/api/config?ref=${encodeURIComponent(ref)}`)).json();
  if (data.error) return say(data.error, "bad");
  state.open = null;
  commit(data.toml);
  say(`Loaded ${ref}`);
}

function drawStatePicker() {
  const pick = $("#statePick");
  for (const scenario of state.boot.scenarios) {
    pick.append(new Option(`${scenario.name}: ${scenario.desc}`, scenario.name));
  }
  pick.value = state.boot.scenarios.some((s) => s.name === "mixed") ? "mixed" : state.boot.scenarios[0].name;
  state.scenario = pick.value;
  pick.onchange = () => { state.scenario = pick.value; preview(); };

  const bar = $("#compareBar");
  for (const scenario of state.boot.scenarios) {
    const button = el("button", null, scenario.name);
    button.type = "button";
    button.title = scenario.desc;
    button.setAttribute("aria-pressed", "false");
    button.onclick = () => {
      state.compare.has(scenario.name) ? state.compare.delete(scenario.name)
        : state.compare.add(scenario.name);
      button.setAttribute("aria-pressed", String(state.compare.has(scenario.name)));
      preview();
    };
    bar.append(button);
  }
}

function bindChrome() {
  const refs = $("#configRef");
  refs.append(new Option("starship defaults", "default"), new Option("your current prompt", "current"));
  for (const name of state.boot.presets) refs.append(new Option(`preset: ${name}`, name));
  for (const name of state.boot.drafts) refs.append(new Option(`draft: ${name}`, name));
  refs.onchange = () => loadConfig(refs.value);

  const fonts = $("#fontPick");
  for (const family of state.boot.fonts) fonts.append(new Option(family, family));
  if (!state.boot.fonts.length) fonts.append(new Option("no Nerd Font found", ""));
  fonts.onchange = () => {
    document.documentElement.style.setProperty("--term-font", `"${fonts.value}", ui-monospace, monospace`);
  };
  fonts.onchange();

  $("#termBg").oninput = (event) =>
    document.documentElement.style.setProperty("--term-bg", event.target.value);

  $("#binSearch").oninput = drawBin;

  const segAt = (event) => event.target.closest?.("[data-seg]")?.dataset.seg;
  $("#screen").onmouseover = (event) => highlight(segAt(event) ?? null);
  $("#screen").onmouseleave = () => highlight(null);
  $("#screen").onclick = (event) => {
    const index = segAt(event);
    if (index == null) return;
    state.open = null;
    toggleEditor(Number(index));
    document.querySelector(`#chainList [data-index="${index}"]`)?.scrollIntoView({ block: "center" });
  };
  $("#toml").onchange = (event) => commit(event.target.value);
  $("#width").oninput = (event) => { $("#widthOut").textContent = event.target.value; };
  $("#width").onchange = () => preview();
  $("#rightFmt").onchange = () => preview();

  $("#addText").onclick = () => {
    const items = chain();
    const stop = items.findIndex((i) => i.text === "$character");
    items.splice(stop === -1 ? items.length : stop, 0, { type: "literal", text: " " });
    commit(writeChain(state.toml, items));
  };

  $("#glyphSearch").oninput = async (event) => {
    const query = event.target.value.trim();
    if (query.length < 2) return showGlyphSet(state.glyphSet);
    showGlyphs(await (await fetch(`/api/icons?q=${encodeURIComponent(query)}&limit=180`)).json());
  };

  $("#save").onclick = async () => {
    const name = prompt("Save this draft as", "mine");
    if (!name) return;
    const data = await post("/api/save", { name, toml: state.toml });
    say(data.error ? data.error : `Saved to ${data.path}`, data.error ? "bad" : "");
  };

  $("#apply").onclick = async () => {
    if (!confirm("Write this to ~/.config/starship.toml? The current one is backed up.")) return;
    const data = await post("/api/apply", { toml: state.toml });
    say(data.error ? data.error
      : `Installed to ${data.installed}${data.backup ? `, previous one kept at ${data.backup}` : ""}`,
    data.error ? "bad" : "");
  };

  document.addEventListener("keydown", (event) => {
    if (!(event.metaKey || event.ctrlKey)) return;
    if (event.key === "s") {
      event.preventDefault();
      $("#save").click();
    }
    if (event.key === "z" && event.target.id !== "toml") {
      event.preventDefault();
      if (!history.length) return say("Nothing left to undo");
      state.open = null;
      commit(history.pop(), { remember: false });
      say(`Undone. ${history.length} step${history.length === 1 ? "" : "s"} back available`);
    }
  });
}

const post = async (url, body) => (await fetch(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
})).json();

async function loadParts() {
  state.parts = await (await fetch("/api/parts")).json();
  state.byModule = Object.fromEntries(state.parts.map((p) => [p.module, p]));
}

async function boot() {
  state.boot = await (await fetch("/api/bootstrap")).json();
  await loadParts();
  const { distro, manager, shell } = state.boot.host;
  $("#version").textContent =
    `${state.boot.starship}, ${state.parts.length} segments, ${distro}, ${shell}${manager ? `, ${manager}` : ""}`;
  // Coming back from a terminal where you just installed something: re-probe.
  window.addEventListener("focus", () => loadParts().then(draw).catch(() => {}));
  bindChrome();
  drawStatePicker();
  drawGlyphSets();
  await loadConfig("default");
}

boot().catch((err) => say(err.message, "bad"));
