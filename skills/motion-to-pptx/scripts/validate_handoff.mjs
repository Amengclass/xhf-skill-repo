#!/usr/bin/env node
/**
 * motion-to-pptx · validate the handoff contracts before authoring
 *
 * Usage:
 *   node scripts/validate_handoff.mjs --scene handoff/scene-spec.json \
 *     [--plan handoff/deck-plan.json] [--maps handoff] \
 *     [--facts handoff/film-facts.json] [--strict]
 *
 * --facts adds a shot-level fidelity audit: every film shot must have beats,
 * and a long shot must not be collapsed into a single beat.
 *
 * Checks scene-spec on its own, deck-plan against the scene-spec, and each
 * group-map on its own. Cross-page binding completeness is checked by
 * bind_animations.mjs (it also needs the deck-plan).
 */
import { resolve } from 'node:path';
import {
  coverageReport,
  loadGroupMaps,
  readJson,
  validateDeckPlan,
  validateGroupMap,
  validateSceneSpec,
} from './lib/contracts.mjs';

const args = process.argv.slice(2);
const get = (name) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : null;
};
const STRICT = args.includes('--strict');

const scenePath = get('scene');
if (!scenePath) {
  console.error('usage: node scripts/validate_handoff.mjs --scene <scene-spec> [--plan <deck-plan>] [--maps <dir>]');
  process.exit(2);
}

let errors = [];
let spec = null;

try {
  spec = readJson(resolve(scenePath));
  errors.push(...validateSceneSpec(spec));
} catch (err) {
  errors.push(`scene-spec: ${err.message}`);
}

const planPath = get('plan');
const warnings = [];
let plan = null;
if (planPath && spec) {
  try {
    plan = readJson(resolve(planPath));
    errors.push(...validateDeckPlan(plan, spec));
    const coverage = coverageReport(plan, spec);
    for (const id of coverage.unreferencedBeats) {
      const line = `beat ${id} is not referenced by any unit, event or caption`;
      (STRICT ? errors : warnings).push(line);
    }
  } catch (err) {
    errors.push(`deck-plan: ${err.message}`);
  }
}

// --- fidelity audit against the film's own shot list ------------------------
const factsPath = get('facts');
const fidelityRows = [];
if (factsPath && spec) {
  try {
    const facts = readJson(resolve(factsPath));
    const shots = facts.timelineFacts?.shots || [];
    if (!shots.length) warnings.push('facts: timelineFacts.shots is empty; cannot audit beat coverage');
    for (const shot of shots) {
      const duration = shot.end - shot.start;
      const covered = spec.beats.filter((b) => b.start < shot.end && b.end > shot.start);
      fidelityRows.push({ id: shot.id, start: shot.start, end: shot.end, duration, beats: covered.length });
      const exempt = /open|reset|outro|hold|title/i.test(shot.id);
      const hard = duration >= 5 && covered.length < 3;
      const line = !covered.length
        ? `shot ${shot.id} (${shot.start}-${shot.end}s) has no beat — the film has visible changes there`
        : duration >= 5 && covered.length < 3
          ? `shot ${shot.id} (${shot.start}-${shot.end}s, ${duration.toFixed(1)}s) has only ${covered.length} beat(s) — ` +
            'a long shot usually contains repeated or staggered actions; give each repetition its own beat'
          : duration >= 2.5 && covered.length === 1
            ? `shot ${shot.id} (${shot.start}-${shot.end}s, ${duration.toFixed(1)}s) has only 1 beat — ` +
              'check whether it collapsed several visible changes'
            : null;
      if (line && !(exempt && !hard)) (STRICT && hard ? errors : warnings).push(line);
    }
  } catch (err) {
    errors.push(`facts: ${err.message}`);
  }
}

// --- click cadence and transient moves --------------------------------------
if (spec) {
  const ordered = [...(spec.beats || [])].sort((a, b) => a.start - b.start || a.end - b.end);
  const rapidByScene = new Map();
  for (let i = 1; i < ordered.length; i++) {
    const prev = ordered[i - 1];
    const cur = ordered[i];
    if (prev.scene === cur.scene && cur.start - prev.start < 0.35) {
      if (!rapidByScene.has(cur.scene)) rapidByScene.set(cur.scene, []);
      rapidByScene.get(cur.scene).push(`${prev.id}->${cur.id}`);
    }
  }
  for (const [scene, pairs] of rapidByScene) {
    (STRICT ? errors : warnings).push(
      `scene ${scene}: ${pairs.length} beat pair(s) start <0.35s apart (${pairs.slice(0, 4).join(', ')}${pairs.length > 4 ? '…' : ''}) — ` +
      'a presenter cannot click that fast; merge the burst into one beat and stagger it with delay');
  }

  const moves = new Set();
  const disappears = new Set();
  for (const beat of spec.beats || []) {
    if (beat.action === 'move') moves.add(beat.target);
    if (beat.action === 'disappear') disappears.add(beat.target);
  }
  const neverExits = [...moves].filter((t) => !disappears.has(t));
  if (neverExits.length) {
    warnings.push(
      `${neverExits.length} move target(s) never disappear (${neverExits.slice(0, 5).join(', ')}${neverExits.length > 5 ? '…' : ''}) — ` +
      'if they are transient copies, add a disappear beat; otherwise ignore this line');
  }
}
// --- stages must not be split across pages ---------------------------------
if (plan && spec) {
  const pageOfScene = new Map();
  for (const [index, page] of (plan.pages || []).entries()) {
    for (const sceneId of page.sourceScenes || []) pageOfScene.set(sceneId, index + 1);
  }
  const stagePages = new Map();
  if ((spec.scenes || []).length >= 3 && !(spec.scenes || []).some((s) => s.stage)) {
    warnings.push(
      'scene-spec declares no `stage` — plan_deck will make one page per scene. ' +
      'Group scenes that share the same persistent canvas under one stage to keep objects alive across shots.');
  }
  for (const scene of spec.scenes || []) {
    if (!scene.stage) continue;
    const page = pageOfScene.get(scene.id);
    if (!page) continue;
    if (!stagePages.has(scene.stage)) stagePages.set(scene.stage, new Set());
    stagePages.get(scene.stage).add(page);
  }
  for (const [stage, used] of stagePages) {
    if (used.size > 1) {
      (STRICT ? errors : warnings).push(
        `stage ${stage} is split across pages ${[...used].join(', ')} — objects on the same stage should share one page`);
    }
  }
}

const mapsDir = get('maps');
if (mapsDir) {
  const { maps, errors: mapErrors } = loadGroupMaps(resolve(mapsDir));
  errors.push(...mapErrors);
  for (const [page, map] of maps) {
    errors.push(...validateGroupMap(map).map((e) => `${page}: ${e}`));
    if (map.unbound.length) errors.push(`${page}: unbound units: ${map.unbound.join(', ')}`);
  }
}

if (fidelityRows.length) {
  console.log('shot coverage (film shot -> beats):');
  for (const row of fidelityRows) {
    console.log(`  ${row.id.padEnd(10)} ${String(row.start).padStart(5)}-${String(row.end).padEnd(5)}s  ${row.duration.toFixed(1)}s  ${row.beats} beat(s)`);
  }
}
if (warnings.length) {
  console.error(`WARN: ${warnings.length} fidelity/coverage problem(s)`);
  for (const w of warnings) console.error(`  - ${w}`);
  console.error('  (an intentionally dropped effect must be listed in scene-spec.unsupported)');
}
if (errors.length) {
  console.error(`FAIL: ${errors.length} problem(s)`);
  for (const e of errors) console.error(`  - ${e}`);
  process.exit(1);
}
console.log('PASS: handoff contracts are valid');
