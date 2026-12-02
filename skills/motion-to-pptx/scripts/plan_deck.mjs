#!/usr/bin/env node
/**
 * motion-to-pptx · draft a deck plan from a scene spec
 *
 * This is a scaffolding step, not a design decision. It produces a valid
 * deck-plan.json skeleton: one page per STAGE (consecutive scenes that share
 * `stage`), one unit per animated target, captions from beat captions, later
 * actions as unit events. Scenes without `stage` fall back to one page each.
 * The executing agent then adjusts page breaks, roles, ids and static layers.
 *
 * Usage:
 *   node scripts/plan_deck.mjs --scene handoff/scene-spec.json --out handoff/deck-plan.json \
 *     [--target wps|pptx] [--width 1280] [--height 720]
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { readJson, slug, validateDeckPlan, validateSceneSpec } from './lib/contracts.mjs';

const args = process.argv.slice(2);
const get = (name, fallback = null) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};

const scenePath = get('scene');
if (!scenePath) {
  console.error('usage: node scripts/plan_deck.mjs --scene <scene-spec.json> --out <deck-plan.json> [--target wps|pptx]');
  process.exit(2);
}
const OUT = resolve(get('out', 'handoff/deck-plan.json'));
const TARGET = get('target', 'wps');
const WIDTH = Number(get('width', 1280));
const HEIGHT = Number(get('height', 720));

const spec = readJson(resolve(scenePath));
const specErrors = validateSceneSpec(spec);
if (specErrors.length) {
  console.error('scene-spec is not valid:');
  for (const e of specErrors) console.error(`  - ${e}`);
  process.exit(1);
}

const beats = [...spec.beats].sort((a, b) => a.start - b.start || a.end - b.end);
const beatsByScene = new Map();
for (const beat of beats) {
  if (!beatsByScene.has(beat.scene)) beatsByScene.set(beat.scene, []);
  beatsByScene.get(beat.scene).push(beat);
}

const usedUnitIds = new Set();
function unitIdFor(target, pageIndex) {
  const base = `u-${slug(target)}`;
  if (!usedUnitIds.has(base)) {
    usedUnitIds.add(base);
    return base;
  }
  const scoped = `p${String(pageIndex).padStart(2, '0')}-${base.slice(2)}`;
  let id = scoped;
  let n = 2;
  while (usedUnitIds.has(id)) id = `${scoped}-${n++}`;
  usedUnitIds.add(id);
  return id;
}

function roleFor(target) {
  const t = String(target).toLowerCase();
  if (/caption|subtitle|sub-?line/.test(t)) return 'caption';
  if (/title|heading|kicker/.test(t)) return 'title';
  if (/legend|key|note/.test(t)) return 'legend';
  if (/dot|ball|token/.test(t)) return 'dot';
  if (/ring|halo|pulse/.test(t)) return 'ring';
  if (/line|arrow|edge|link|path/.test(t)) return 'line';
  if (/block|slot|cell|tile|card/.test(t)) return 'block';
  if (/panel|board|band|track|lanes?|frame/.test(t)) return 'panel';
  if (/label|text|tag|badge/.test(t)) return 'label';
  return 'other';
}

function customPath(beat) {
  const [x0, y0] = beat.from;
  const [x1, y1] = beat.to;
  const dx = x1 - x0;
  const dy = y1 - y0;
  if (Math.abs(dx) < 2 && Math.abs(dy) < 2) return false;
  if (Math.abs(dy) >= 2 * Math.abs(dx)) return false; // up/down preset
  if (Math.abs(dx) >= 2 * Math.abs(dy)) return false; // left/right preset
  return !(dx > 0 && dy !== 0); // down-right / up-right have presets; left diagonals do not
}

// --- build pages ------------------------------------------------------------
// A page is a STAGE, not a shot. Consecutive scenes that share `stage` stay on
// one page so objects keep living across shots (the film does not reset them).
// Without `stage`, each scene is its own stage (the old one-page-per-scene
// behaviour).
const orderedScenes = [...spec.scenes].sort((a, b) => a.start - b.start);
const groups = [];
for (const scene of orderedScenes) {
  const key = scene.stage || scene.id;
  const last = groups[groups.length - 1];
  if (last && last.key === key) last.scenes.push(scene);
  else groups.push({ key, scenes: [scene] });
}

const pages = [];
let pendingScenes = [];

for (const group of groups) {
  const groupBeats = group.scenes
    .flatMap((s) => beatsByScene.get(s.id) || [])
    .sort((a, b) => a.start - b.start || a.end - b.end);
  if (!groupBeats.length) {
    pendingScenes.push(...group.scenes.map((s) => s.id));
    continue;
  }

  const pageIndex = pages.length + 1;
  const pageId = `${String(pageIndex).padStart(2, '0')}_${slug(group.key)}`;
  const units = [];
  const unitByTarget = new Map();
  const state = new Map(); // target -> visible
  const primaryByBeat = new Set();
  const captions = [];
  let lastCaption = null;
  let needsCustomPath = false;

  for (const beat of groupBeats) {
    const target = beat.target;
    let unit = unitByTarget.get(target);

    if (!unit) {
      // An object whose first beat is a move or a pulse is already on screen
      // when the page opens; it must not get an entrance animation.
      const alreadyVisible = beat.action === 'move' || beat.action === 'pulse';
      unit = {
        id: unitIdFor(target, pageIndex),
        role: roleFor(target),
        beat: beat.id,
        action: alreadyVisible ? undefined : beat.action,
        staticAtStart: alreadyVisible,
        events: [],
      };
      if (!primaryByBeat.has(beat.id)) {
        unit.primary = true;
        primaryByBeat.add(beat.id);
      }
      if (alreadyVisible) {
        const event = { beat: beat.id, action: beat.action };
        if (beat.action === 'move') {
          event.from = beat.from;
          event.to = beat.to;
          if (customPath(beat)) needsCustomPath = true;
        }
        unit.events.push(event);
      }
      unitByTarget.set(target, unit);
      units.push(unit);
      state.set(target, beat.action === 'disappear' ? false : true);
    } else {
      const visible = state.get(target);
      const event = { beat: beat.id, action: beat.action };
      if (beat.action === 'move') {
        event.from = beat.from;
        event.to = beat.to;
        if (customPath(beat)) needsCustomPath = true;
      }
      if (beat.action === 'appear' && visible) continue; // already on screen
      unit.events.push(event);
      state.set(target, beat.action === 'disappear' ? false : true);
    }

    if (beat.caption && beat.caption !== lastCaption) {
      captions.push({
        id: `cap-${beat.id}`,
        beat: beat.id,
        text: beat.caption,
      });
      lastCaption = beat.caption;
    }
  }

  for (const unit of units) if (!unit.events.length) delete unit.events;

  pages.push({
    id: pageId,
    sourceScenes: [...pendingScenes, ...group.scenes.map((s) => s.id)],
    title: group.scenes.find((s) => s.title)?.title || group.key,
    units,
    ...(captions.length ? { captions } : {}),
    constraints: {
      usesUngroupedStaticPrimitives: true,
      usesCustomMotionPath: needsCustomPath,
      notes:
        'Draft from plan_deck.mjs: panel/band/slot backplates must be authored as root-level primitives, ' +
        'not top-level <g>, so unit bounds stay pairwise disjoint.',
    },
  });
  pendingScenes = [];
}

if (pendingScenes.length) {
  if (pages.length) {
    // Scenes without beats simply extend the page they follow.
    pages[pages.length - 1].sourceScenes.push(...pendingScenes);
  } else {
    console.error('no scene has any beat; cannot draft a deck plan');
    process.exit(1);
  }
}

const plan = {
  version: 1,
  source: scenePath.replace(/\\/g, '/'),
  deck: {
    width: WIDTH,
    height: HEIGHT,
    target: TARGET,
    canvasScale: WIDTH / spec.canvas.width,
    notes: `film ${spec.canvas.width}x${spec.canvas.height} -> deck ${WIDTH}x${HEIGHT}`,
  },
  pages,
};

const errors = validateDeckPlan(plan, spec);
if (errors.length) {
  console.error('generated deck-plan is not valid (this is a bug in plan_deck.mjs):');
  for (const e of errors) console.error(`  - ${e}`);
  process.exit(1);
}

mkdirSync(dirname(OUT), { recursive: true });
writeFileSync(OUT, `${JSON.stringify(plan, null, 2)}\n`, 'utf8');

console.log(`deck-plan draft: ${OUT}`);
for (const page of pages) {
  const caps = page.captions?.length || 0;
  console.log(`  ${page.id}: ${page.units.length} units, ${caps} captions, scenes=${page.sourceScenes.join(',')}`);
}
console.log('\nNext: review page breaks, roles and unit ids; add static layers and overlap notes by hand.');
