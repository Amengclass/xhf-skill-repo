#!/usr/bin/env node
/**
 * motion-to-pptx · inspect a motion-showreel project
 *
 * Reads a film project without changing it and writes the facts Stage 2 needs:
 * canvas, fps, duration, shot table, palette, fonts, holds/drops.
 *
 * Usage:
 *   node scripts/inspect_film.mjs <film-project> [--out handoff/film-facts.json] [--json]
 *
 * It never renders, never opens a browser and never writes inside the film
 * project. The output is a fact sheet for the agent; it is NOT a scene-spec.
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const args = process.argv.slice(2);
const JSON_ONLY = args.includes('--json');
const projectArg = args.find((a) => !a.startsWith('--'));
if (!projectArg) {
  console.error('usage: node scripts/inspect_film.mjs <film-project> [--out <file>] [--json]');
  process.exit(2);
}
const PROJECT = resolve(projectArg);
const outIndex = args.indexOf('--out');
const OUT = outIndex >= 0 ? resolve(args[outIndex + 1]) : resolve('handoff/film-facts.json');

const facts = {
  project: PROJECT,
  entry: null,
  timeline: null,
  canvas: { width: null, height: null, fps: null, duration: null, source: [] },
  timelineFacts: { bpm: null, beat: null, loop: null, holds: [], drops: [], shots: [] },
  palette: {},
  fonts: {},
  hashes: {},
  warnings: [],
};

const warn = (message) => facts.warnings.push(message);

function readIf(path) {
  return existsSync(path) ? readFileSync(path, 'utf8') : null;
}

// --- build.sh: FPS / SIZE / DUR / AUDIO ------------------------------------
const buildSh = readIf(join(PROJECT, 'build.sh'));
if (buildSh) {
  const pick = (name) => {
    const m = buildSh.match(new RegExp(`^\\s*${name}=\\$\\{${name}:-([^}\\s]+)\\}|^\\s*${name}=([^\\s#]+)`, 'm'));
    return m ? (m[1] || m[2]) : null;
  };
  const fps = pick('FPS');
  const size = pick('SIZE');
  if (fps) {
    facts.canvas.fps = Number(fps);
    facts.canvas.source.push('build.sh:FPS');
  }
  if (size && /^\d+x\d+$/.test(size)) {
    const [w, h] = size.split('x').map(Number);
    facts.canvas.width = w;
    facts.canvas.height = h;
    facts.canvas.source.push('build.sh:SIZE');
  }
  const audio = pick('AUDIO');
  if (audio) facts.audio = audio;
} else {
  warn('build.sh not found; fps/size must be read from index.html or asked');
}

// --- timeline.js -----------------------------------------------------------
const timelinePath = join(PROJECT, 'timeline.js');
if (existsSync(timelinePath)) {
  facts.timeline = 'timeline.js';
  let mod = null;
  try {
    mod = await import(`${pathToFileURL(timelinePath).href}?v=${Date.now()}`);
  } catch (err) {
    warn(`timeline.js cannot be imported (${err.message}); falling back to text scan`);
    const text = readFileSync(timelinePath, 'utf8');
    const shots = extractArrayLiteral(text, 'SHOTS');
    if (shots) {
      try {
        facts.timelineFacts.shots = JSON.parse(shots);
      } catch {
        warn('SHOTS literal could not be parsed as JSON; read it manually');
      }
    }
    const num = (name) => {
      const m = text.match(new RegExp(`export\\s+const\\s+${name}\\s*=\\s*([0-9.]+)`));
      return m ? Number(m[1]) : null;
    };
    for (const name of ['DUR', 'BPM', 'BEAT']) {
      const value = num(name);
      if (value != null) {
        if (name === 'DUR') facts.canvas.duration = value;
        else facts.timelineFacts[name.toLowerCase()] = value;
      }
    }
    facts.timelineFacts.loop = /export\s+const\s+LOOP\s*=\s*true/.test(text);
  }

  if (mod) {
    const value = (name) => (mod[name] === undefined ? null : mod[name]);
    if (typeof mod.DUR === 'number') facts.canvas.duration = mod.DUR;
    if (typeof mod.BPM === 'number') facts.timelineFacts.bpm = mod.BPM;
    if (typeof mod.BEAT === 'number') facts.timelineFacts.beat = mod.BEAT;
    if (typeof mod.LOOP === 'boolean') facts.timelineFacts.loop = mod.LOOP;
    if (Array.isArray(mod.HOLDS)) facts.timelineFacts.holds = mod.HOLDS;
    if (Array.isArray(mod.DROPS)) facts.timelineFacts.drops = mod.DROPS;
    if (Array.isArray(mod.SHOTS)) {
      facts.timelineFacts.shots = mod.SHOTS.map((shot) => ({
        id: shot.id ?? null,
        start: shot.t0 ?? shot.start ?? null,
        end: shot.t1 ?? shot.end ?? null,
        label: shot.label ?? shot.title ?? null,
      }));
    }
    for (const key of Object.keys(mod)) {
      if (['DUR', 'BPM', 'BEAT', 'LOOP', 'HOLDS', 'DROPS', 'SHOTS', 'CUES', 'b', 'revealOn'].includes(key)) continue;
      if (Array.isArray(mod[key]) && mod[key].length && typeof mod[key][0] === 'object') {
        // Keep a shallow view of any extra event table (CAPTIONS, EVENTS, ...).
        facts.timelineFacts[key] = mod[key];
      }
    }
  }
  if (!facts.timelineFacts.shots.length) warn('no SHOTS found in timeline.js; shot table must be authored from the film');
  const shots = facts.timelineFacts.shots.filter((s) => typeof s.start === 'number' && typeof s.end === 'number');
  for (let i = 1; i < shots.length; i++) {
    if (shots[i].start < shots[i - 1].start) warn(`SHOTS is not in time order at index ${i} (${shots[i].id || '?'})`);
  }
} else if (existsSync(join(PROJECT, 'index.html'))) {
  warn('timeline.js not found; single-file film — extract time constants from index.html');
}

// --- index.html -------------------------------------------------------------
const indexPath = join(PROJECT, 'index.html');
if (existsSync(indexPath)) {
  facts.entry = 'index.html';
  const html = readFileSync(indexPath, 'utf8');
  const css = html.match(/<style[^>]*>([\s\S]*?)<\/style>/i);
  const cssText = css ? css[1] : '';
  for (const m of cssText.matchAll(/--([a-zA-Z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})\b/g)) {
    facts.palette[m[1]] = m[2].toUpperCase();
  }
  for (const m of cssText.matchAll(/font-family\s*:\s*([^;}]+)/g)) {
    const stack = m[1].trim();
    const key = /mono|Menlo|Consolas|JetBrains|SFMono/i.test(stack) ? 'mono' : 'sans';
    if (!facts.fonts[key]) facts.fonts[key] = stack;
  }
  // Named palette objects are common in motion-showreel projects.
  // `PAL_WARM`, `PAL`, `BASE`, `COLORS` — keep each set separately, then merge
  // first-wins so scene-spec can pick the variant it needs.
  for (const m of html.matchAll(/(?:const|var|let)\s+((?:PAL|PALETTE|COLORS|BASE)\w*)\s*=\s*\{([\s\S]*?)\}/g)) {
    const set = {};
    for (const p of m[2].matchAll(/([a-zA-Z0-9_]+)\s*:\s*'(#[0-9a-fA-F]{6})'/g)) {
      set[p[1]] = p[2].toUpperCase();
    }
    if (Object.keys(set).length) {
      facts.paletteSets ??= {};
      facts.paletteSets[m[1]] = set;
      for (const [k, v] of Object.entries(set)) facts.palette[k] ??= v;
    }
  }
  // Named font stacks (`const CJK = '"Microsoft YaHei", ...'`).
  for (const line of html.split(/\r?\n/)) {
    const m = line.match(/(?:const|var|let)\s+([A-Z][A-Z0-9_]*)\s*=\s*(['"])(.*)\2\s*;?\s*$/i);
    if (!m || !/(serif|monospace)/i.test(m[3])) continue;
    facts.fonts[m[1].toLowerCase()] ??= m[3];
  }
} else {
  warn('index.html not found; the entry page must be identified by hand');
}

// --- brief.md ---------------------------------------------------------------
const brief = readIf(join(PROJECT, 'brief.md'));
if (brief) {
  const block = brief.match(/Reel Read:?\s*\n([\s\S]*?)(?:\n#{2,}\s|\n```\s*$|$)/);
  if (block) {
    const style = block[1].match(/^\s*style:\s*(.+)$/m);
    const signals = block[1].match(/^\s*signals:\s*(.+)$/m);
    facts.filmBrief = {
      style: style ? style[1].trim() : null,
      signals: signals ? signals[1].trim() : null,
    };
  }
  const forbidden = brief.match(/forbidden:\s*\[([^\]]*)\]/);
  if (forbidden) facts.filmBrief = { ...(facts.filmBrief || {}), forbidden: forbidden[1].trim() };
}

for (const [key, value] of Object.entries(facts.canvas)) {
  if (key !== 'source' && value == null) warn(`canvas.${key} unresolved`);
}

// --- write ------------------------------------------------------------------
mkdirSync(dirname(OUT), { recursive: true });
writeFileSync(OUT, `${JSON.stringify(facts, null, 2)}\n`, 'utf8');

if (JSON_ONLY) {
  console.log(JSON.stringify(facts, null, 2));
} else {
  const c = facts.canvas;
  console.log(`film: ${PROJECT}`);
  console.log(`canvas: ${c.width ?? '?'}x${c.height ?? '?'} @ ${c.fps ?? '?'}fps, ${c.duration ?? '?'}s`);
  console.log(`shots: ${facts.timelineFacts.shots.length}`);
  for (const shot of facts.timelineFacts.shots) {
    console.log(`  ${String(shot.id ?? '-').padEnd(14)} ${shot.start}-${shot.end}s`);
  }
  const palette = Object.entries(facts.palette);
  if (palette.length) console.log(`palette: ${palette.map(([k, v]) => `${k}=${v}`).join(' ')}`);
  const fonts = Object.entries(facts.fonts);
  if (fonts.length) console.log(`fonts: ${fonts.map(([k, v]) => `${k}: ${v}`).join(' | ')}`);
  if (facts.warnings.length) {
    console.log('warnings:');
    for (const w of facts.warnings) console.log(`  - ${w}`);
  }
  console.log(`\nwritten: ${OUT}`);
}

/** Return a balanced `[...]` literal assigned to `name`, as text. */
function extractArrayLiteral(text, name) {
  const start = text.search(new RegExp(`(?:export\\s+const|const|var|let)\\s+${name}\\s*=\\s*\\[`));
  if (start < 0) return null;
  const open = text.indexOf('[', start);
  let depth = 0;
  let inString = null;
  for (let i = open; i < text.length; i++) {
    const ch = text[i];
    if (inString) {
      if (ch === '\\') i++;
      else if (ch === inString) inString = null;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === '`') inString = ch;
    else if (ch === '[') depth++;
    else if (ch === ']' && --depth === 0) return text.slice(open, i + 1);
  }
  return null;
}
