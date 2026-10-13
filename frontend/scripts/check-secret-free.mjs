// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

// Secret canary (SPEC §17 / I6-SEC-01): the production build and source must
// be free of embedded bearer tokens and API keys. Run after `npm run build`.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

const patterns = [
  { name: "embedded bearer token", re: /["'](?:token|bearer)["']\s*:\s*["'][A-Za-z0-9_-]{32,}["']/i },
  { name: "hardcoded bearer header", re: /\bBearer\s+[A-Za-z0-9_-]{32,}\b/ },
  { name: "API key (sk- prefix)", re: /\bsk-[A-Za-z0-9]{20,}\b/ },
];

function walk(dir, acc = []) {
  if (!existsSync(dir)) return acc;
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    const st = statSync(path);
    if (st.isDirectory()) {
      if (name === "node_modules") continue;
      walk(path, acc);
    } else if (/\.(js|mjs|cjs|html|css|json|map)$/.test(name)) {
      acc.push(path);
    }
  }
  return acc;
}

const files = [...walk(join(root, "dist")), ...walk(join(root, "src"))];
const violations = [];
for (const file of files) {
  const text = readFileSync(file, "utf-8");
  for (const { name, re } of patterns) {
    if (re.test(text)) violations.push(`${file}: ${name}`);
  }
}

if (violations.length > 0) {
  for (const v of violations) console.error(v);
  console.error(`secret canary: ${violations.length} violation(s)`);
  process.exit(1);
}
console.log("secret canary OK");
