#!/usr/bin/env node
/**
 * motion-to-pptx · scaffold group-map files from a deck plan
 *
 * The id contract makes binding mechanical: a unit's group id should equal the
 * unit id. This writes one `group-map.<page>.json` per page so the author only
 * reviews it. With --svg-dir it checks the authored SVG and marks any missing
 * id as unbound, which is the failure bind_animations.mjs refuses to guess.
 *
 * Usage:
 *   node scripts/scaffold_group_map.mjs --plan handoff/deck-plan.json --out handoff
 *   node scripts/scaffold_group_map.mjs --plan handoff/deck-plan.json --svg-dir <project>/svg_output
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { readJson } from './lib/contracts.mjs';

const args = process.argv.slice(2);
const get = (name, fallback = null) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};

const planPath = get('plan');
if (!planPath) {
  console.error('usage: node scripts/scaffold_group_map.mjs --plan <deck-plan.json> --out <dir> [--svg-dir <svg_output>]');
  process.exit(2);
}
const OUT_DIR = resolve(get('out', 'handoff'));
const SVG_DIR = get('svg-dir') ? resolve(get('svg-dir')) : null;

const plan = readJson(resolve(planPath));

/** Collect ids of top-level <g> children of the SVG root. */
function topLevelGroupIds(svgText) {
  const svg = svgText.replace(/<!--[\s\S]*?-->/g, '');
  const skip = new Set(['defs', 'title', 'desc', 'metadata', 'style']);
  const ids = [];
  const stack = [];
  const tokenRe = /<(\/?)([A-Za-z][\w:.-]*)([^>]*?)(\/?)>/g;
  for (const m of svg.matchAll(tokenRe)) {
    const [, closing, tag, attrs, selfClose] = m;
    if (closing) {
      stack.pop();
      continue;
    }
    const insideSkipped = stack.some((t) => skip.has(t));
    // stack == ['svg'] means this element is a direct child of the root.
    if (!insideSkipped && stack.length === 1 && tag === 'g') {
      const id = attrs.match(/\bid="([^"]+)"/);
      if (id) ids.push(id[1]);
    }
    if (!selfClose) stack.push(tag);
  }
  return ids;
}

mkdirSync(OUT_DIR, { recursive: true });
let totalUnbound = 0;

for (const page of plan.pages) {
  const ids = new Set();
  if (SVG_DIR) {
    const svgPath = join(SVG_DIR, `${page.id}.svg`);
    if (!existsSync(svgPath)) {
      console.error(`missing SVG for page ${page.id}: ${svgPath}`);
      process.exit(1);
    }
    for (const id of topLevelGroupIds(readFileSync(svgPath, 'utf8'))) ids.add(id);
  }

  const bindings = [];
  const unbound = [];
  const animatable = [
    ...page.units.map((u) => u.id),
    ...(page.captions || []).map((c) => c.id || `cap-${c.beat}`),
  ];

  for (const unit of animatable) {
    if (SVG_DIR && !ids.has(unit)) {
      unbound.push(unit);
      continue;
    }
    bindings.push({ unit, group: unit, confidence: 'contract' });
  }

  // Top-level groups that no plan entry claims are worth a look, not an error.
  const extra = SVG_DIR ? [...ids].filter((id) => !animatable.includes(id)) : [];

  const map = { version: 1, page: page.id, bindings, unbound };
  const file = join(OUT_DIR, `group-map.${page.id}.json`);
  writeFileSync(file, `${JSON.stringify(map, null, 2)}\n`, 'utf8');
  console.log(`${page.id}: ${bindings.length} contract binding(s), ${unbound.length} unbound -> ${file}`);
  if (extra.length) console.log(`  note: unclaimed top-level groups: ${extra.join(', ')}`);
  totalUnbound += unbound.length;
}

if (totalUnbound) {
  console.error(`\n${totalUnbound} id(s) missing from the SVG. Fix authoring or the deck plan; do not hand-edit these away.`);
  process.exit(1);
}
