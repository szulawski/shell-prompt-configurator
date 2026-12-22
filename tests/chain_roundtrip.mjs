/* Rewrite a config's root format through the builder's chain code and print it.
 * With --marked, also plant the hover markers. Used by test_builder.py to prove
 * both rewrites are render-identical. */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const { markChain, parseChain, rootFormat, writeChain } = await import(join(here, "..", "shell_prompt_configurator", "web", "toml.js"));

const text = readFileSync(process.argv[2], "utf8");
process.stdout.write(process.argv.includes("--marked")
  ? markChain(text)
  : writeChain(text, parseChain(rootFormat(text))));
