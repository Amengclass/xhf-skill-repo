#!/usr/bin/env node
/**
 * motion-to-pptx · self-test
 *
 * Runs the handoff pipeline on examples/minimal in a temp directory and
 * compares the output with the checked-in golden files. This is the regression
 * net for the contracts, the planner and the animation binder.
 *
 * Usage:
 *   node scripts/self-test.mjs [--keep]
 *
 * Exit 0 = PASS. It does not export a PPTX (that needs ppt-master's checker
 * and a real authored page set); it stops at animations.json.
 */
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const SKILL_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const EXAMPLE = join(SKILL_DIR, 'examples', 'minimal');
const KEEP = process.argv.includes('--keep');
const work = mkdtempSync(join(tmpdir(), 'mtp-selftest-'));

const failures = [];
function check(condition, message) {
  if (condition) {
    console.log(`  ok   ${message}`);
  } else {
    console.log(`  FAIL ${message}`);
    failures.push(message);
  }
}

function run(script, args) {
  const res = spawnSync(process.execPath, [join(SKILL_DIR, 'scripts', script), ...args], {
    cwd: work,
    encoding: 'utf8',
  });
  return res;
}

function read(path) {
  return JSON.parse(readFileSync(path, 'utf8'));
}

function findPython() {
  const home = process.env.USERPROFILE || process.env.HOME || '';
  const where = process.platform === 'win32' ? 'where' : 'which';
  const candidates = [];
  if (process.env.MTP_PYTHON) candidates.push(process.env.MTP_PYTHON);
  for (const name of ['python', 'python3']) {
    const res = spawnSync(where, [name], { encoding: 'utf8' });
    if (res.status === 0) {
      candidates.push(...(res.stdout || '').split(/\r?\n/).map((s) => s.trim()).filter(Boolean));
    }
  }
  candidates.push('python', 'python3');
  if (home) candidates.push(join(home, 'miniconda3', 'python.exe'), join(home, 'anaconda3', 'python.exe'));
  for (const cmd of candidates) {
    const res = spawnSync(cmd, ['-c', 'import sys; print(sys.version_info[0])'], { encoding: 'utf8' });
    if (res.status === 0 && (res.stdout || '').trim() === '3') return cmd;
  }
  return null;
}

function withoutSource(value) {
  const copy = JSON.parse(JSON.stringify(value));
  delete copy.source;
  return copy;
}

function sameJson(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

try {
  console.log(`self-test workdir: ${work}`);
  for (const name of ['scene-spec.json', 'deck-plan.json', 'expected']) {
    cpSync(join(EXAMPLE, name), join(work, name), { recursive: true });
  }
  for (const name of ['01_open', '02_flow', '03_outro']) {
    cpSync(join(EXAMPLE, `group-map.${name}.json`), join(work, `group-map.${name}.json`));
  }

  console.log('\n[1] inspect inputs');
  check(existsSync(join(work, 'scene-spec.json')), 'scene-spec present');
  check(existsSync(join(work, 'deck-plan.json')), 'deck-plan present');

  console.log('\n[2] plan_deck reproduces the golden deck-plan');
  const planRes = run('plan_deck.mjs', ['--scene', 'scene-spec.json', '--out', 'deck-plan.generated.json']);
  check(planRes.status === 0, `plan_deck exits 0${planRes.status ? `: ${planRes.stderr.trim()}` : ''}`);
  if (planRes.status === 0) {
    const generated = withoutSource(read(join(work, 'deck-plan.generated.json')));
    const golden = withoutSource(read(join(work, 'deck-plan.json')));
    check(sameJson(generated, golden), 'generated deck-plan matches the checked-in one');
  }

  console.log('\n[3] validate_handoff accepts the trio');
  const valRes = run('validate_handoff.mjs', [
    '--scene', 'scene-spec.json',
    '--plan', 'deck-plan.json',
    '--maps', '.',
    '--strict',
  ]);
  check(valRes.status === 0, `validate_handoff --strict exits 0${valRes.status ? `: ${valRes.stderr.trim()}` : ''}`);

  console.log('\n[4] bind_animations reproduces the golden animations.json');
  const bindRes = run('bind_animations.mjs', [
    '--scene', 'scene-spec.json',
    '--plan', 'deck-plan.json',
    '--maps', '.',
    '--out', 'animations.generated.json',
    '--report', 'bind-report.generated.json',
    '--quiet',
  ]);
  check(bindRes.status === 0, `bind_animations exits 0${bindRes.status ? `: ${bindRes.stderr.trim()}` : ''}`);
  if (bindRes.status === 0) {
    const generated = read(join(work, 'animations.generated.json'));
    const golden = read(join(work, 'expected', 'animations.json'));
    check(sameJson(generated, golden), 'generated animations.json matches the golden file');
  }

  console.log('\n[5] a unit\'s effects are sequential inside one beat');
  if (bindRes.status === 0) {
    const anim = read(join(work, 'animations.generated.json'));
    const problems = [];
    for (const [slide, cfg] of Object.entries(anim.slides)) {
      const rows = [];
      for (const [g, v] of Object.entries(cfg.groups || {})) {
        for (const e of v.effects) rows.push({ g, ...e });
      }
      rows.sort((a, b) => a.order - b.order);
      let segment = [];
      const flush = () => {
        const byGroup = new Map();
        for (const r of segment) {
          if (!byGroup.has(r.g)) byGroup.set(r.g, []);
          byGroup.get(r.g).push(r);
        }
        for (const [g, effects] of byGroup) {
          for (let i = 1; i < effects.length; i++) {
            const prevEnd = effects[i - 1].delay + effects[i - 1].duration;
            if (effects[i].delay + 1e-6 < prevEnd) {
              problems.push(
                `${slide}/${g}: ${effects[i].effect}@${effects[i].delay}s starts before ` +
                `${effects[i - 1].effect} ends at ${prevEnd.toFixed(2)}s`,
              );
            }
          }
        }
        segment = [];
      };
      for (const r of rows) {
        if (r.trigger === 'on-click') flush();
        segment.push(r);
      }
      flush();
    }
    check(
      problems.length === 0,
      `no unit's effect cuts the previous one${problems.length ? `: ${problems.join('; ')}` : ''}`,
    );
  }

  console.log('\n[6] known failure: an unbound unit stops the run');
  const badDir = join(work, 'bad');
  mkdirSync(badDir, { recursive: true });
  cpSync(join(work, 'scene-spec.json'), join(badDir, 'scene-spec.json'));
  cpSync(join(work, 'deck-plan.json'), join(badDir, 'deck-plan.json'));
  for (const name of ['01_open', '02_flow', '03_outro']) {
    cpSync(join(work, `group-map.${name}.json`), join(badDir, `group-map.${name}.json`));
  }
  const badMap = read(join(badDir, 'group-map.02_flow.json'));
  badMap.bindings = badMap.bindings.filter((b) => b.unit !== 'u-block-a0');
  badMap.unbound = ['u-block-a0'];
  const { writeFileSync } = await import('node:fs');
  writeFileSync(join(badDir, 'group-map.02_flow.json'), `${JSON.stringify(badMap, null, 2)}\n`);
  const badRes = spawnSync(process.execPath, [join(SKILL_DIR, 'scripts', 'bind_animations.mjs'),
    '--scene', 'scene-spec.json', '--plan', 'deck-plan.json', '--maps', '.',
    '--out', 'bad.json', '--quiet'], { cwd: badDir, encoding: 'utf8' });
  check(badRes.status === 1, 'unbound unit makes bind_animations exit 1');

  console.log('\n[7] check_timing accepts the golden animations');
  const py = findPython();
  if (!py) {
    console.log('  SKIP no python 3 found');
  } else {
    const animName = existsSync(join(work, 'animations.generated.json'))
      ? 'animations.generated.json'
      : join('expected', 'animations.json');
    const t1 = spawnSync(py, [
      join(SKILL_DIR, 'scripts', 'check_timing.py'),
      '--animations', animName,
      '--plan', 'deck-plan.json',
      '--scene', 'scene-spec.json',
    ], { cwd: work, encoding: 'utf8' });
    check(t1.status === 0, `check_timing exits 0${t1.status ? `: ${(t1.stdout || t1.stderr).trim().split('\n').slice(-3).join(' ')}` : ''}`);

    console.log('\n[8] check_timing rejects an exit that cuts a move');
    const anim = read(join(work, animName));
    let cut = false;
    for (const cfg of Object.values(anim.slides)) {
      for (const value of Object.values(cfg.groups || {})) {
        const path = value.effects.find((e) => e.effect.startsWith('path_'));
        const exit = value.effects.find((e) => e.effect.startsWith('exit_'));
        if (path && exit) {
          // Put the exit into the move's own click group and start it early:
          // this is the "move stops halfway, then it jumps" shape.
          exit.trigger = 'with-previous';
          exit.order = path.order + 0.5;
          exit.delay = path.delay + 0.1;
          cut = true;
          break;
        }
      }
      if (cut) break;
    }
    if (!cut) {
      console.log('  SKIP no group with both a move and an exit');
    } else {
      const broken = join(work, 'animations.cut.json');
      const { writeFileSync } = await import('node:fs');
      writeFileSync(broken, `${JSON.stringify(anim, null, 2)}\n`);
      const t1bad = spawnSync(py, [
        join(SKILL_DIR, 'scripts', 'check_timing.py'),
        '--animations', broken,
        '--plan', 'deck-plan.json',
        '--scene', 'scene-spec.json',
      ], { cwd: work, encoding: 'utf8' });
      check(t1bad.status === 1, 'exit before the move ends makes check_timing exit 1');
    }
  }

  const { writeFileSync: writeJson } = await import('node:fs');

  console.log('\n[9] validate_handoff rejects a long shot collapsed into one beat');
  const facts = {
    timelineFacts: { shots: [{ id: 'long-shot', start: 0.4, end: 6.9 }] },
  };
  const factsPath = join(work, 'facts-long.json');
  writeJson(factsPath, `${JSON.stringify(facts, null, 2)}\n`);
  const audit = spawnSync(process.execPath, [
    join(SKILL_DIR, 'scripts', 'validate_handoff.mjs'),
    '--scene', 'scene-spec.json', '--plan', 'deck-plan.json',
    '--facts', factsPath, '--strict',
  ], { cwd: work, encoding: 'utf8' });
  check(audit.status === 1, 'a 6.5s shot with 2 beats fails the strict fidelity audit');

  console.log('\n[10] scenes sharing a stage merge into one page');
  const staged = read(join(work, 'scene-spec.json'));
  for (const scene of staged.scenes) {
    scene.stage = scene.id === 'outro' ? 'stage-b' : 'stage-a';
  }
  const stagedPath = join(work, 'scene-staged.json');
  writeJson(stagedPath, `${JSON.stringify(staged, null, 2)}\n`);
  const stagedPlan = spawnSync(process.execPath, [
    join(SKILL_DIR, 'scripts', 'plan_deck.mjs'),
    '--scene', stagedPath, '--out', 'deck-staged.json',
  ], { cwd: work, encoding: 'utf8' });
  check(stagedPlan.status === 0, `plan_deck accepts stages${stagedPlan.status ? `: ${stagedPlan.stderr.trim()}` : ''}`);
  if (stagedPlan.status === 0) {
    const dp = read(join(work, 'deck-staged.json'));
    check(dp.pages.length === 2, `open+flow share one page (got ${dp.pages.length} pages)`);
    check(
      (dp.pages[0].sourceScenes || []).join(',') === 'open,flow',
      `first page covers both scenes (${(dp.pages[0].sourceScenes || []).join(',')})`,
    );
  }
} finally {
  if (KEEP) console.log(`\nkept: ${work}`);
  else rmSync(work, { recursive: true, force: true });
}

if (failures.length) {
  console.error(`\nFAIL: ${failures.length} check(s)`);
  for (const f of failures) console.error(`  - ${f}`);
  process.exit(1);
}
console.log('\nPASS: self-test');
