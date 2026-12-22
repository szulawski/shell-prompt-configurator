/* Line-level TOML surgery.
 *
 * Deliberately not a parser. Every edit rewrites the smallest possible span of
 * lines so comments, blank lines and hand formatting survive a round trip - the
 * config the user reads is the config the user wrote.
 */

export const ATTRS = ["bold", "italic", "underline", "dimmed", "inverted", "blink", "strikethrough"];
export const BASE_COLOURS = ["black", "red", "green", "yellow", "blue", "purple", "cyan", "white"];

const MODULE_RE = /\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*/g;

export function sections(ls) {
  const out = [{ name: "", header: -1, from: 0, to: ls.length }];
  let inString = false;
  ls.forEach((line, i) => {
    if (!inString) {
      const m = /^\s*\[\[?([^\[\]]+)\]\]?\s*$/.exec(line);
      if (m) out.push({ name: m[1].trim(), header: i, from: i + 1, to: ls.length });
    }
    if (((line.match(/"""/g) || []).length) % 2) inString = !inString;
  });
  for (let i = 0; i < out.length - 1; i++) out[i].to = out[i + 1].header;
  return out;
}

export const sectionNamed = (ls, name) => sections(ls).find((s) => s.name === name);

export function findKey(ls, sec, key) {
  const esc = key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`^\\s*(?:"${esc}"|${esc})\\s*=`);
  for (let i = Math.max(sec.from, 0); i < sec.to; i++) {
    if (!re.test(ls[i])) continue;
    let end = i;
    const rhs = ls[i].slice(ls[i].indexOf("=") + 1);
    const trip = /^\s*("""|''')/.exec(rhs);
    if (trip) {
      const q = trip[1];
      if (!rhs.slice(rhs.indexOf(q) + 3).includes(q)) {
        end = i + 1;
        while (end < sec.to && !ls[end].includes(q)) end++;
      }
    }
    return { start: i, end };
  }
  return null;
}

export function rawValue(ls, loc) {
  const chunk = ls.slice(loc.start, loc.end + 1).join("\n");
  return chunk.slice(chunk.indexOf("=") + 1).trim();
}

export function unquote(raw) {
  if (/^("""|''')/.test(raw)) return raw.slice(3, -3);
  if (/^["']/.test(raw)) return raw.slice(1, -1);
  return raw;
}

/** Resolve a multi-line basic string to the value TOML actually yields. */
export const logical = (s) => s.replace(/^\n/, "").replace(/\\\n[ \t]*/g, "");

export const quote = (s) => JSON.stringify(String(s));

export function getValue(toml, table, key) {
  const ls = toml.split("\n");
  const sec = sectionNamed(ls, table);
  if (!sec) return null;
  const loc = findKey(ls, sec, key);
  return loc ? unquote(rawValue(ls, loc)) : null;
}

/** Replace, insert (literal) or delete (null) a key. `literal` is written verbatim. */
export function setKey(toml, table, key, literal) {
  const ls = toml.split("\n");
  const sec = sectionNamed(ls, table);
  if (!sec) {
    if (literal === null) return toml;
    return [...ls, "", `[${table}]`, `${key} = ${literal}`].join("\n");
  }
  const loc = findKey(ls, sec, key);
  if (loc) {
    if (literal === null) ls.splice(loc.start, loc.end - loc.start + 1);
    else ls.splice(loc.start, loc.end - loc.start + 1, `${key} = ${literal}`);
  } else if (literal !== null) {
    ls.splice(sec.from, 0, `${key} = ${literal}`);
  }
  return ls.join("\n");
}

export function parseChain(fmt) {
  const items = [];
  let last = 0, m;
  MODULE_RE.lastIndex = 0;
  while ((m = MODULE_RE.exec(fmt))) {
    if (m.index > last) items.push({ type: "literal", text: fmt.slice(last, m.index) });
    items.push({ type: "module", text: m[0] });
    last = m.index + m[0].length;
  }
  if (last < fmt.length) items.push({ type: "literal", text: fmt.slice(last) });
  return items.filter((i) => i.text !== "");
}

/** One module per line, joined by line-ending backslashes - the shape presets use.
 *  Whitespace before a trailing `\` survives, whitespace after it does not. */
export function buildFormat(items) {
  const rows = [];
  for (const item of items) {
    if (item.type === "module" || rows.length === 0) rows.push(item.text);
    else rows[rows.length - 1] += item.text;
  }
  return '"""\n' + rows.join("\\\n") + '"""';
}

export function rootFormat(toml) {
  const ls = toml.split("\n");
  const loc = findKey(ls, sections(ls)[0], "format");
  return loc ? logical(unquote(rawValue(ls, loc))) : "";
}

export function writeChain(toml, items) {
  const ls = toml.split("\n");
  const loc = findKey(ls, sections(ls)[0], "format");
  const replacement = `format = ${buildFormat(items)}`.split("\n");
  if (loc) ls.splice(loc.start, loc.end - loc.start + 1, ...replacement);
  else ls.unshift(...replacement);
  return ls.join("\n");
}

export function paletteKeys(toml) {
  const ls = toml.split("\n");
  const rootSec = sections(ls)[0];
  const decl = findKey(ls, rootSec, "palette");
  if (!decl) return [];
  const name = unquote(rawValue(ls, decl));
  const sec = sectionNamed(ls, `palettes.${name}`);
  if (!sec) return [];
  const out = [];
  for (let i = sec.from; i < sec.to; i++) {
    const m = /^\s*([A-Za-z_][\w-]*)\s*=\s*["']([^"']*)["']/.exec(ls[i]);
    if (m) out.push({ key: m[1], value: m[2], line: i });
  }
  return out;
}

export function paletteName(toml) {
  const ls = toml.split("\n");
  const decl = findKey(ls, sections(ls)[0], "palette");
  return decl ? unquote(rawValue(ls, decl)) : null;
}

export function parseStyle(value) {
  const out = { fg: "", bg: "", attrs: new Set() };
  for (const token of (value || "").split(/\s+/).filter(Boolean)) {
    if (token.startsWith("fg:")) out.fg = token.slice(3);
    else if (token.startsWith("bg:")) out.bg = token.slice(3);
    else if (ATTRS.includes(token)) out.attrs.add(token);
    else out.fg = token;
  }
  return out;
}

export function styleString(style) {
  const parts = ATTRS.filter((a) => style.attrs.has(a));
  if (style.fg) parts.push("fg:" + style.fg);
  if (style.bg) parts.push("bg:" + style.bg);
  return parts.join(" ");
}

/** Module tables: everything except palettes and array-of-table sub-entries. */
export function moduleNames(toml) {
  const seen = new Set();
  for (const sec of sections(toml.split("\n"))) {
    if (!sec.name || sec.name.startsWith("palettes")) continue;
    if (sec.name.includes(".") && !sec.name.startsWith("custom.")) continue;
    seen.add(sec.name);
  }
  return [...seen].sort();
}

/* Invisible markers around every module so the server can tag which span of the
 * rendered prompt came from which chain item. All are Unicode format characters
 * (zero width), so starship's width maths and $fill come out the same.
 * Layout: U+2063, the chain index in binary (U+200B = 0, U+200C = 1), U+2060,
 * the module, then U+2064. */
export function markChain(toml) {
  const items = parseChain(rootFormat(toml));
  if (!items.length) return toml;
  const open = (i) => "⁣" + [...i.toString(2)].map((b) => (b === "1" ? "‌" : "​")).join("") + "⁠";
  return writeChain(toml, items.flatMap((item, i) => (item.type === "module"
    ? [{ type: "literal", text: open(i) }, item, { type: "literal", text: "⁤" }]
    : [item])));
}
