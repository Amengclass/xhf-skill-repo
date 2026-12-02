#!/usr/bin/env node
/**
 * motion-to-pptx · bind beats to PPT animations
 *
 * Turns deck-plan + scene-spec + group-map into ppt-master's animations.json.
 * One beat becomes exactly one click; every other effect in that beat rides on
 * `with-previous`, so a presenter advances one narrative beat per click.
 *
 * Usage:
 *   node scripts/bind_animations.mjs \
 *     --scene handoff/scene-spec.json \
 *     --plan  handoff/deck-plan.json \
 *     --maps  handoff \
 *     --out   <ppt-project>/animations.json \
 *     --report handoff/bind-report.json \
 *     [--stagger 0.08] [--entrance 0.2] [--move 0.7] [--exit 0.25]
 *
 * Exit 1 when a unit is unbound, a page has no group map, or the contracts are
 * invalid. Inferred bindings are reported but do not fail.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import {
  coverageReport,
  loadGroupMaps,
  readJson,
  validateDeckPlan,
  validateGroupMap,
  validateSceneSpec,
} from './lib/contracts.mjs';

const args = process.argv.slice(2);
const get = (name, fallback = null) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};
const flag = (name) => args.includes(`--${name}`);

const scenePath = get('scene');
const planPath = get('plan');
const mapsDir = get('maps', 'handoff');
const outPath = get('out');
if (!scenePath || !planPath || !outPath) {
  console.error('usage: node scripts/bind_animations.mjs --scene <scene-spec> --plan <deck-plan> --maps <dir> --out <animations.json> [--report <file>]');
  process.exit(2);
}

const STAGGER = Number(get('stagger', 0.08));
const GAP = Number(get('gap', 0.02));
const D_ENTER = Number(get('entrance', 0.2));
const D_MOVE = Number(get('move', 0.7));
const D_EXIT = Number(get('exit', 0.25));
const D_DRAW = Number(get('draw', 0.5));
const D_PULSE = Number(get('pulse', 0.4));

const spec = readJson(resolve(scenePath));
const plan = readJson(resolve(planPath));

const specErrors = validateSceneSpec(spec);
const planErrors = validateDeckPlan(plan, spec);
if (specErrors.length || planErrors.length) {
  console.error('contract errors:');
  for (const e of [...specErrors, ...planErrors]) console.error(`  - ${e}`);
  process.exit(1);
}

const { maps, errors: mapErrors } = loadGroupMaps(resolve(mapsDir));
const hardErrors = [...mapErrors];
const warnings = [];

const beatById = new Map(spec.beats.map((b) => [b.id, b]));
const deck = plan.deck;
const round = (n) => Math.round(n * 10000) / 10000;

for (const id of coverageReport(plan, spec).unreferencedBeats) {
  warnings.push(`beat ${id} is not referenced by any unit, event or caption`);
}

// --- action -> effects ------------------------------------------------------
function moveEffects(beat, slide, group, slideIndex) {
  let from = beat.from;
  let to = beat.to;
  if (!Array.isArray(from) || !Array.isArray(to)) {
    warnings.push(`${slide}/${group}: move beat ${beat.id} has no from/to; using path_down`);
    return [{ effect: 'path_down', duration: D_MOVE }];
  }
  const dx = (to[0] - from[0]) * deck.canvasScale;
  const dy = (to[1] - from[1]) * deck.canvasScale;
  const relX = dx / deck.width;
  const relY = dy / deck.height;
  const pick =
    Math.abs(dy) >= 2 * Math.abs(dx) ? (dy >= 0 ? 'path_down' : 'path_up')
      : Math.abs(dx) >= 2 * Math.abs(dy) ? (dx >= 0 ? 'path_right' : 'path_left')
        : dx > 0 && dy > 0 ? 'path_diagonal_down_right'
          : dx > 0 && dy < 0 ? 'path_diagonal_up_right'
            : 'path_left'; // up-left / down-left have no preset

  // A preset moves exactly 25% of the canvas along its direction. Anything
  // else must be rewritten after export (see patch_motion_paths.py).
  const near = (v) => Math.abs(Math.abs(v) - 0.25) <= 0.03;
  const flat = (v) => Math.abs(v) <= 0.03;
  const presetOk = pick === 'path_down' || pick === 'path_up'
    ? near(relY) && flat(relX)
    : pick === 'path_left' || pick === 'path_right'
      ? near(relX) && flat(relY)
      : near(relX) && near(relY); // diagonal
  if (!presetOk) {
    customPaths.push({ slide, slideIndex, group, beat: beat.id, dx: round(relX), dy: round(relY), preset: pick });
  }
  return [{ effect: pick, duration: D_MOVE }];
}

function drawDirection(desired = 'down') {
  if (deck.target !== 'wps') return desired;
  // WPS renders wipe() mirrored relative to PowerPoint.
  return desired === 'down' ? 'up' : desired === 'up' ? 'down' : desired === 'left' ? 'right' : 'left';
}

function effectsFor(action, beat, slide, group, slideIndex, direction, duration) {
  switch (action) {
    case 'appear':
      return [{ effect: 'entrance_fade', duration: duration ?? D_ENTER }];
    case 'disappear':
      return [{ effect: 'exit_fade', duration: duration ?? D_EXIT }];
    case 'move': {
      const [move] = moveEffects(beat, slide, group, slideIndex);
      return [{ ...move, duration: duration ?? move.duration }];
    }
    case 'pulse':
      return [{ effect: 'emphasis_grow_shrink', duration: duration ?? D_PULSE, effect_options: { size: 108 } }];
    case 'draw':
      return [{ effect: 'entrance_wipe', duration: duration ?? D_DRAW, effect_options: { direction: drawDirection(direction) } }];
    case 'swap':
      return [
        { effect: 'exit_fade', duration: 0.15 },
        { effect: 'entrance_fade', duration: duration ?? D_ENTER },
      ];
    default:
      warnings.push(`${slide}/${group}: unknown action ${JSON.stringify(action)}; falling back to entrance_fade`);
      return [{ effect: 'entrance_fade', duration: duration ?? D_ENTER }];
  }
}

// --- build ------------------------------------------------------------------
const customPaths = [];
const slides = {};
const report = { slides: {}, customPaths, warnings, inferred: [] };

for (const [pageIndex, page] of plan.pages.entries()) {
  const errorsBeforePage = hardErrors.length;
  const map = maps.get(page.id);
  if (!map) {
    hardErrors.push(`no group-map for page ${page.id}`);
    continue;
  }
  const mapErrors = validateGroupMap(map);
  if (mapErrors.length) {
    hardErrors.push(...mapErrors.map((e) => `${page.id}: ${e}`));
    continue;
  }
  if (map.unbound.length) {
    hardErrors.push(`${page.id}: unbound units: ${map.unbound.join(', ')}`);
  }

  const binding = new Map();
  for (const b of map.bindings) {
    if (binding.has(b.unit)) hardErrors.push(`${page.id}: unit ${b.unit} bound twice`);
    binding.set(b.unit, b);
    if (b.confidence === 'inferred') {
      report.inferred.push({ page: page.id, unit: b.unit, group: b.group, reason: b.reason });
    }
  }

  const groups = new Set();
  for (const b of map.bindings) {
    if (groups.has(b.group)) hardErrors.push(`${page.id}: group ${b.group} is bound to more than one unit`);
    groups.add(b.group);
  }

  // Every animatable id must be bound.
  for (const unit of page.units) {
    if (!binding.has(unit.id)) hardErrors.push(`${page.id}: unit ${unit.id} has no binding`);
  }
  for (const cap of page.captions || []) {
    const id = cap.id || `cap-${cap.beat}`;
    if (!binding.has(id)) hardErrors.push(`${page.id}: caption ${id} has no binding`);
  }
  if (hardErrors.length > errorsBeforePage) continue;

  // Collect intents: what happens, at which beat.
  const intents = [];
  const unitOrder = new Map(page.units.map((u, i) => [u.id, i]));

  for (const unit of page.units) {
    const group = binding.get(unit.id).group;
    const entranceBeat = beatById.get(unit.beat);
    if (!unit.staticAtStart) {
      const declared = unit.action || entranceBeat.action;
      const action = declared === 'move' || declared === 'disappear'
        ? 'appear' // an object cannot start its life by moving away
        : declared;
      intents.push({
        beat: unit.beat,
        group,
        kind: 'unit',
        primary: unit.primary === true,
        unit,
        seq: unitOrder.get(unit.id),
        delay: unit.delay,
        effects: effectsFor(action, entranceBeat, page.id, group, pageIndex, unit.direction, unit.duration),
        caption: false,
      });
    }
    for (const event of unit.events || []) {
      const beat = beatById.get(event.beat);
      const action = event.action || beat.action;
      const pseudoBeat = event.from && event.to ? { ...beat, from: event.from, to: event.to } : beat;
      intents.push({
        beat: event.beat,
        group,
        kind: 'unit',
        primary: event.primary === true,
        unit,
        seq: unitOrder.get(unit.id) + 0.5,
        delay: event.delay,
        effects: effectsFor(action, pseudoBeat, page.id, group, pageIndex, event.direction, event.duration),
        caption: false,
      });
    }
  }

  // Captions: entrance at their beat, exit at the next caption's beat.
  const caps = (page.captions || []).map((c) => ({ ...c, id: c.id || `cap-${c.beat}` }));
  for (let i = 0; i < caps.length; i++) {
    const cap = caps[i];
    const group = binding.get(cap.id).group;
    const beat = beatById.get(cap.beat);
    intents.push({
      beat: cap.beat,
      group,
      kind: 'caption-in',
      unit: cap,
      seq: 1000 + i,
      effects: [{ effect: 'entrance_fade', duration: 0.15 }],
      caption: true,
    });
    if (i + 1 < caps.length) {
      intents.push({
        beat: caps[i + 1].beat,
        group,
        kind: 'caption-out',
        unit: cap,
        seq: 900 + i,
        effects: [{ effect: 'exit_fade', duration: 0.15 }],
        caption: true,
      });
    }
  }

  // Group intents by beat, ordered by time.
  const byBeat = new Map();
  for (const intent of intents) {
    if (!byBeat.has(intent.beat)) byBeat.set(intent.beat, []);
    byBeat.get(intent.beat).push(intent);
  }
  const beatOrder = [...byBeat.keys()].sort((a, b) => {
    const ba = beatById.get(a);
    const bb = beatById.get(b);
    return ba.start - bb.start || a.localeCompare(b);
  });

  const groupsOut = {};
  let order = 0;
  let clicks = 0;
  let effects = 0;

  for (const beatId of beatOrder) {
    const list = byBeat.get(beatId);
    // The beat's own on-click effect must come FIRST in the click group:
    // ppt-master turns every with-previous effect that sorts before the next
    // on-click into part of the previous click, which would make a caption
    // exit on the same click it entered.
    const unitIntents = list.filter((i) => i.kind === 'unit');
    const primary = list.find((i) => i.primary) || unitIntents[0] || list[0];
    const rank = (i) => (i === primary ? -1 : i.kind === 'caption-out' ? 0 : i.kind === 'unit' ? 1 : 2);
    list.sort((a, b) => rank(a) - rank(b) || a.seq - b.seq);

    let captionSlot = 0;

    // A unit's effects inside one beat are a sequence (appear -> move -> exit),
    // not a parallel burst: schedule each intent after the previous one ends.
    // An explicit `delay` from the deck plan wins and restarts the cursor.
    const chainStart = new Map();
    const chains = new Map();
    for (const intent of list) {
      if (intent.kind !== 'unit') continue;
      if (!chains.has(intent.group)) chains.set(intent.group, []);
      chains.get(intent.group).push(intent);
    }
    for (const chain of chains.values()) {
      let cursor = null;
      let lastEnd = null;
      for (const intent of chain) {
        if (intent.delay != null) {
          if (lastEnd != null && intent.delay + 1e-6 < lastEnd) {
            warnings.push(
              `${page.id}/${intent.group}: delay ${intent.delay}s starts before the previous effect ends ` +
              `at ${round(lastEnd)}s — the move will be cut short`,
            );
          }
          cursor = intent.delay;
        } else if (cursor == null) {
          cursor = 0;
        }
        chainStart.set(intent, cursor);
        const chainDuration = intent.effects.reduce((sum, e) => sum + e.duration, 0)
          + GAP * (intent.effects.length - 1);
        lastEnd = cursor + chainDuration;
        cursor = lastEnd + GAP;
      }
    }

    for (const intent of list) {
      const isPrimary = intent === primary;
      let base = 0;
      if (intent.kind === 'unit') base = chainStart.get(intent) ?? 0;
      else if (intent.kind === 'caption-in') base = 0.15 + STAGGER * captionSlot;
      let offset = 0;
      for (const [effectIndex, effect] of intent.effects.entries()) {
        order += 1;
        effects += 1;
        if (isPrimary && effectIndex === 0) clicks += 1;
        const trigger = isPrimary && effectIndex === 0 ? 'on-click' : 'with-previous';
        const delay = round(base + offset);
        offset += effect.duration + GAP;
        const entry = {
          effect: effect.effect,
          trigger,
          delay,
          duration: effect.duration,
          order,
        };
        if (effect.effect_options) entry.effect_options = effect.effect_options;
        (groupsOut[intent.group] ??= { effects: [] }).effects.push(entry);
      }
      if (intent.kind === 'caption-in') captionSlot += 1;
    }
  }

  slides[page.id] = { groups: groupsOut };
  report.slides[page.id] = {
    clicks,
    effects,
    groups: Object.keys(groupsOut).length,
    beats: beatOrder.length,
  };
}

if (hardErrors.length) {
  console.error('binding failed:');
  for (const e of hardErrors) console.error(`  - ${e}`);
  process.exit(1);
}

const animations = { version: 1, slides };
mkdirSync(dirname(resolve(outPath)), { recursive: true });
writeFileSync(resolve(outPath), `${JSON.stringify(animations, null, 2)}\n`, 'utf8');

const reportPath = get('report');
if (reportPath) {
  mkdirSync(dirname(resolve(reportPath)), { recursive: true });
  writeFileSync(resolve(reportPath), `${JSON.stringify(report, null, 2)}\n`, 'utf8');
}

if (!flag('quiet')) {
  console.log(`animations.json: ${resolve(outPath)}`);
  for (const [page, s] of Object.entries(report.slides)) {
    console.log(`  ${page}: ${s.beats} beats, ${s.clicks} clicks, ${s.effects} effects, ${s.groups} groups`);
  }
  if (report.inferred.length) console.log(`  inferred bindings: ${report.inferred.length} (see report)`);
  if (customPaths.length) {
    console.log(`  custom motion paths needed: ${customPaths.length} — patch after export:`);
    for (const c of customPaths) console.log(`    ${c.slide}/${c.group}: dx=${c.dx} dy=${c.dy} (preset ${c.preset})`);
  }
  if (warnings.length) {
    console.log('warnings:');
    for (const w of warnings) console.log(`  - ${w}`);
  }
  if (reportPath) console.log(`report: ${resolve(reportPath)}`);
}
