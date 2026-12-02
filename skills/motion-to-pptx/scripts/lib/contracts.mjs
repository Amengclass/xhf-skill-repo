/**
 * motion-to-pptx · contract helpers
 *
 * Dependency-free readers and validators for the three handoff contracts.
 * They check the fields the pipeline actually relies on; they are not a full
 * JSON Schema implementation.
 */
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

export const ACTIONS = ['appear', 'disappear', 'move', 'pulse', 'draw', 'swap'];
export const ROLES = ['title', 'legend', 'panel', 'block', 'dot', 'ring', 'line', 'label', 'caption', 'other'];

const SLUG = /^[a-z0-9-]+$/;
const PAGE_ID = /^[0-9]{2}_[a-z0-9-]+$/;

export function readJson(path) {
  return JSON.parse(readFileSync(path, 'utf8'));
}

export function slug(value) {
  return String(value)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'unit';
}

function push(errors, condition, message) {
  if (!condition) errors.push(message);
}

function isNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

export function validateSceneSpec(spec) {
  const errors = [];
  if (!spec || typeof spec !== 'object') return ['scene-spec: not an object'];
  push(errors, spec.version === 1, 'scene-spec: version must be 1');
  push(errors, spec.source && typeof spec.source.project === 'string', 'scene-spec: source.project is required');

  const c = spec.canvas || {};
  push(errors, isNumber(c.width) && c.width > 0, 'scene-spec: canvas.width must be > 0');
  push(errors, isNumber(c.height) && c.height > 0, 'scene-spec: canvas.height must be > 0');
  push(errors, isNumber(c.fps) && c.fps > 0, 'scene-spec: canvas.fps must be > 0');
  push(errors, isNumber(c.duration) && c.duration > 0, 'scene-spec: canvas.duration must be > 0');

  if (!spec.style || typeof spec.style !== 'object') {
    errors.push('scene-spec: style is required');
  } else {
    push(errors, spec.style.palette && typeof spec.style.palette === 'object', 'scene-spec: style.palette is required');
    push(errors, spec.style.fonts && typeof spec.style.fonts === 'object', 'scene-spec: style.fonts is required');
  }

  const sceneIds = new Set();
  for (const [i, scene] of (spec.scenes || []).entries()) {
    const at = `scene-spec: scenes[${i}]`;
    push(errors, scene && typeof scene.id === 'string' && SLUG.test(scene.id), `${at}.id must match ${SLUG}`);
    push(errors, isNumber(scene?.start) && scene.start >= 0, `${at}.start must be >= 0`);
    push(errors, isNumber(scene?.end) && scene.end >= scene.start, `${at}.end must be >= start`);
    if (scene?.stage !== undefined) {
      push(errors, typeof scene.stage === 'string' && SLUG.test(scene.stage), `${at}.stage must match ${SLUG}`);
    }
    if (scene?.id) sceneIds.add(scene.id);
  }
  push(errors, sceneIds.size > 0, 'scene-spec: scenes must not be empty');

  const beatIds = new Set();
  for (const [i, beat] of (spec.beats || []).entries()) {
    const at = `scene-spec: beats[${i}]`;
    push(errors, beat && typeof beat.id === 'string' && SLUG.test(beat.id), `${at}.id must match ${SLUG}`);
    push(errors, sceneIds.has(beat?.scene), `${at}.scene references unknown scene ${JSON.stringify(beat?.scene)}`);
    push(errors, isNumber(beat?.start) && beat.start >= 0, `${at}.start must be >= 0`);
    push(errors, isNumber(beat?.end) && beat.end >= beat.start, `${at}.end must be >= start`);
    push(errors, ACTIONS.includes(beat?.action), `${at}.action must be one of ${ACTIONS.join('/')}`);
    push(errors, typeof beat?.target === 'string' && beat.target.length > 0, `${at}.target is required`);
    if (beat?.action === 'move') {
      push(errors, Array.isArray(beat.from) && beat.from.length === 2, `${at}.from is required for move`);
      push(errors, Array.isArray(beat.to) && beat.to.length === 2, `${at}.to is required for move`);
    }
    if (beat?.id) beatIds.add(beat.id);
  }
  push(errors, beatIds.size > 0, 'scene-spec: beats must not be empty');
  push(errors, Array.isArray(spec.unsupported), 'scene-spec: unsupported must be an array');
  return errors;
}

export function validateDeckPlan(plan, sceneSpec) {  const errors = [];
  if (!plan || typeof plan !== 'object') return ['deck-plan: not an object'];
  push(errors, plan.version === 1, 'deck-plan: version must be 1');
  push(errors, typeof plan.source === 'string', 'deck-plan: source is required');

  const d = plan.deck || {};
  push(errors, isNumber(d.width) && d.width > 0, 'deck-plan: deck.width must be > 0');
  push(errors, isNumber(d.height) && d.height > 0, 'deck-plan: deck.height must be > 0');
  push(errors, d.target === 'wps' || d.target === 'pptx', 'deck-plan: deck.target must be wps or pptx');
  push(errors, isNumber(d.canvasScale) && d.canvasScale > 0, 'deck-plan: deck.canvasScale must be > 0');

  const sceneIds = new Set((sceneSpec?.scenes || []).map((s) => s.id));
  const beatIds = new Set((sceneSpec?.beats || []).map((b) => b.id));
  const pageIds = new Set();
  const unitIds = new Set();

  for (const [i, page] of (plan.pages || []).entries()) {
    const at = `deck-plan: pages[${i}]`;
    push(errors, page && typeof page.id === 'string' && PAGE_ID.test(page.id), `${at}.id must match ${PAGE_ID}`);
    if (page?.id) {
      push(errors, !pageIds.has(page.id), `${at}.id is duplicated: ${page.id}`);
      pageIds.add(page.id);
    }
    for (const scene of page?.sourceScenes || []) {
      push(errors, sceneIds.has(scene), `${at}.sourceScenes references unknown scene ${JSON.stringify(scene)}`);
    }
    push(errors, (page?.sourceScenes || []).length > 0, `${at}.sourceScenes must not be empty`);

    const captionIds = new Set();
    for (const [j, cap] of (page?.captions || []).entries()) {
      const cat = `${at}.captions[${j}]`;
      push(errors, beatIds.has(cap?.beat), `${cat}.beat references unknown beat ${JSON.stringify(cap?.beat)}`);
      push(errors, typeof cap?.text === 'string' && cap.text.length > 0, `${cat}.text is required`);
      const id = cap?.id || `cap-${cap?.beat}`;
      push(errors, SLUG.test(id), `${cat}.id must match ${SLUG}`);
      push(errors, !captionIds.has(id), `${cat}.id is duplicated: ${id}`);
      captionIds.add(id);
    }

    const localUnits = new Set();
    for (const [j, unit] of (page?.units || []).entries()) {
      const ut = `${at}.units[${j}]`;
      push(errors, unit && typeof unit.id === 'string' && SLUG.test(unit.id), `${ut}.id must match ${SLUG}`);
      push(errors, ROLES.includes(unit?.role), `${ut}.role must be one of ${ROLES.join('/')}`);
      push(errors, beatIds.has(unit?.beat), `${ut}.beat references unknown beat ${JSON.stringify(unit?.beat)}`);
      if (unit?.id) {
        push(errors, !localUnits.has(unit.id), `${ut}.id is duplicated in this page: ${unit.id}`);
        push(errors, !unitIds.has(unit.id), `${ut}.id is duplicated across the deck: ${unit.id}`);
        localUnits.add(unit.id);
        unitIds.add(unit.id);
      }
      if (unit?.id && captionIds.has(unit.id)) {
        errors.push(`${ut}.id collides with a caption id: ${unit.id}`);
      }
      for (const [k, event] of (unit?.events || []).entries()) {
        const ev = `${ut}.events[${k}]`;
        push(errors, beatIds.has(event?.beat), `${ev}.beat references unknown beat ${JSON.stringify(event?.beat)}`);
        if (event?.action) push(errors, ACTIONS.includes(event.action), `${ev}.action must be one of ${ACTIONS.join('/')}`);
        if (event?.action === 'move' || event?.from || event?.to) {
          push(errors, Array.isArray(event?.from) && event.from.length === 2, `${ev}.from is required for move`);
          push(errors, Array.isArray(event?.to) && event.to.length === 2, `${ev}.to is required for move`);
        }
      }
    }
    push(errors, (page?.units || []).length > 0, `${at}.units must not be empty`);
  }
  push(errors, pageIds.size > 0, 'deck-plan: pages must not be empty');

  // A scene that no page claims would vanish without a trace.
  const referencedScenes = new Set();
  for (const page of plan.pages || []) {
    for (const scene of page.sourceScenes || []) referencedScenes.add(scene);
  }
  for (const scene of sceneSpec?.scenes || []) {
    push(errors, referencedScenes.has(scene.id), `deck-plan: scene ${scene.id} is not assigned to any page`);
  }
  return errors;
}

/**
 * Report beats and scenes that the deck plan never references.
 * Unreferenced beats are a warning: the agent may have intentionally dropped
 * an unsupported effect, but it must be said out loud (hard rule 1).
 */
export function coverageReport(plan, sceneSpec) {
  const scenes = new Set();
  const beats = new Set();
  for (const page of plan?.pages || []) {
    for (const scene of page.sourceScenes || []) scenes.add(scene);
    for (const unit of page.units || []) {
      if (unit.beat) beats.add(unit.beat);
      for (const event of unit.events || []) if (event.beat) beats.add(event.beat);
    }
    for (const cap of page.captions || []) if (cap.beat) beats.add(cap.beat);
  }
  return {
    unreferencedScenes: (sceneSpec?.scenes || []).map((s) => s.id).filter((id) => !scenes.has(id)),
    unreferencedBeats: (sceneSpec?.beats || []).map((b) => b.id).filter((id) => !beats.has(id)),
  };
}

export function validateGroupMap(map) {
  const errors = [];
  if (!map || typeof map !== 'object') return ['group-map: not an object'];
  push(errors, map.version === 1, 'group-map: version must be 1');
  push(errors, typeof map.page === 'string' && PAGE_ID.test(map.page), `group-map: page must match ${PAGE_ID}`);
  push(errors, Array.isArray(map.bindings), 'group-map: bindings must be an array');
  push(errors, Array.isArray(map.unbound), 'group-map: unbound must be an array');
  const seen = new Set();
  for (const [i, b] of (map.bindings || []).entries()) {
    const at = `group-map: bindings[${i}]`;
    push(errors, typeof b?.unit === 'string' && b.unit.length > 0, `${at}.unit is required`);
    push(errors, typeof b?.group === 'string' && b.group.length > 0, `${at}.group is required`);
    push(errors, b?.confidence === 'contract' || b?.confidence === 'inferred', `${at}.confidence must be contract or inferred`);
    if (b?.confidence === 'inferred') push(errors, typeof b?.reason === 'string' && b.reason.length > 0, `${at}.reason is required for inferred bindings`);
    if (b?.unit) {
      push(errors, !seen.has(b.unit), `${at}.unit is bound twice: ${b.unit}`);
      seen.add(b.unit);
    }
  }
  return errors;
}

/** Load every `group-map*.json` in a directory, keyed by page id. */
export function loadGroupMaps(dir) {
  const maps = new Map();
  const errors = [];
  if (!existsSync(dir)) return { maps, errors: [`group-map directory not found: ${dir}`] };
  const files = readdirSync(dir).filter((f) => /^group-map.*\.json$/i.test(f)).sort();
  for (const file of files) {
    const path = join(dir, file);
    let map;
    try {
      map = readJson(path);
    } catch (err) {
      errors.push(`${file}: ${err.message}`);
      continue;
    }
    const problems = validateGroupMap(map);
    if (problems.length) {
      errors.push(...problems.map((p) => `${file}: ${p}`));
      continue;
    }
    if (maps.has(map.page)) errors.push(`${file}: duplicate group-map for page ${map.page}`);
    maps.set(map.page, { ...map, _file: file });
  }
  if (files.length === 0) errors.push(`no group-map*.json in ${dir}`);
  return { maps, errors };
}
