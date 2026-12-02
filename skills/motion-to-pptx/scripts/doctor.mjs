#!/usr/bin/env node
/**
 * motion-to-pptx · doctor
 *
 * Checks the Bundle prerequisites: vendored skills, ppt-master attribution guard,
 * and the runtime tools the two upstream skills need.
 *
 * Usage:
 *   node scripts/doctor.mjs
 *   node scripts/doctor.mjs --json
 *
 * Exit code: 0 = no FAIL, 1 = at least one FAIL.
 * WARN never fails the run.
 */
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const SKILL_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const MOTION_DIR = join(SKILL_DIR, 'vendor', 'motion-showreel');
const PPT_DIR = join(SKILL_DIR, 'vendor', 'ppt-master');
const JSON_OUT = process.argv.includes('--json');

const results = [];
function record(level, id, message) {
  results.push({ level, id, message });
  if (!JSON_OUT) {
    const tag = level === 'ok' ? '[OK]  ' : level === 'warn' ? '[WARN]' : '[FAIL]';
    console.log(`${tag} ${id}: ${message}`);
  }
}

function checkFile(level, id, path, label) {
  if (existsSync(path)) {
    record('ok', id, label);
    return true;
  }
  record(level, id, `missing: ${path}`);
  return false;
}

function pathPythons() {
  const where = process.platform === 'win32' ? 'where' : 'which';
  const out = [];
  for (const name of ['python', 'python3']) {
    const res = spawnSync(where, [name], { encoding: 'utf8' });
    if (res.status === 0) {
      out.push(...(res.stdout || '').split(/\r?\n/).map((s) => s.trim()).filter(Boolean));
    }
  }
  return out;
}

function findPython(requirePackages = false) {
  const home = process.env.USERPROFILE || process.env.HOME || '';
  const candidates = [
    process.env.MTP_PYTHON ? { cmd: process.env.MTP_PYTHON, args: ['--version'] } : null,
    ...pathPythons().map((cmd) => ({ cmd, args: ['--version'] })),
    { cmd: 'python', args: ['--version'] },
    { cmd: 'python3', args: ['--version'] },
    { cmd: 'py', args: ['-3', '--version'] },
    home ? { cmd: join(home, 'miniconda3', 'python.exe'), args: ['--version'] } : null,
    home ? { cmd: join(home, 'anaconda3', 'python.exe'), args: ['--version'] } : null,
  ].filter(Boolean);

  for (const { cmd, args } of candidates) {
    const res = spawnSync(cmd, args, { encoding: 'utf8' });
    const out = (res.stdout || res.stderr || '').trim();
    if (res.status !== 0 || !/^Python\s+\d+\./i.test(out)) continue;
    if (requirePackages) {
      const probe = spawnSync(cmd, [...args.slice(0, -1), '-c', 'import PIL, numpy'], { encoding: 'utf8' });
      if (probe.status !== 0) continue;
    }
    return { cmd, args, version: out };
  }
  return null;
}

// --- Bundle layout ---------------------------------------------------------
const motionOk = checkFile('fail', 'vendor.motion-showreel', join(MOTION_DIR, 'SKILL.md'), 'motion-showreel skill present');
const pptOk = checkFile('fail', 'vendor.ppt-master', join(PPT_DIR, 'SKILL.md'), 'ppt-master skill present');

if (pptOk) {
  for (const name of ['LICENSE', 'SPONSORS.md', 'SPONSORS_CN.md']) {
    checkFile('fail', `vendor.ppt-master.${name}`, join(PPT_DIR, name), `${name} present`);
  }
}

checkFile('warn', 'vendor.licenses', join(SKILL_DIR, 'vendor', 'LICENSES'), 'vendored license texts present');

// --- ppt-master attribution guard -----------------------------------------
if (pptOk) {
  const guard = join(PPT_DIR, 'scripts', 'attribution_guard.py');
  if (!existsSync(guard)) {
    record('fail', 'guard.file', `missing: ${guard}`);
  } else {
    const py = findPython();
    if (!py) {
      record('fail', 'guard.python', 'no working python/python3 found (set MTP_PYTHON)');
    } else {
      const res = spawnSync(py.cmd, [...py.args.slice(0, -1), guard], { cwd: PPT_DIR, encoding: 'utf8' });
      if (res.status === 0) {
        record('ok', 'guard.integrity', `attribution guard passed (${py.cmd}, ${py.version})`);
      } else {
        const detail = (res.stdout || res.stderr || '').trim().split('\n').slice(-3).join(' ');
        record('fail', 'guard.integrity', `attribution guard failed (exit ${res.status}): ${detail}`);
      }
    }
  }
}

// --- Runtime tools ---------------------------------------------------------
const nodeMajor = Number(process.versions.node.split('.')[0]);
if (nodeMajor >= 18) {
  record('ok', 'runtime.node', `Node ${process.versions.node}`);
} else {
  record('fail', 'runtime.node', `Node ${process.versions.node}; motion-showreel requires 18+`);
}

const ffmpeg = spawnSync('ffmpeg', ['-version'], { encoding: 'utf8' });
if (ffmpeg.status === 0) {
  record('ok', 'runtime.ffmpeg', (ffmpeg.stdout || '').split('\n')[0].trim());
} else {
  record('warn', 'runtime.ffmpeg', 'ffmpeg not found; film export will fail (install ffmpeg)');
}

if (motionOk) {
  const scriptsDir = join(MOTION_DIR, 'scripts');
  const localPlaywright = join(scriptsDir, 'node_modules', 'playwright');
  if (existsSync(localPlaywright)) {
    record('ok', 'runtime.playwright', 'vendored scripts/node_modules/playwright present');
  } else {
    const probe = spawnSync(process.execPath, ['-e', "require.resolve('playwright')"], {
      cwd: existsSync(scriptsDir) ? scriptsDir : MOTION_DIR,
      encoding: 'utf8',
    });
    if (probe.status === 0) {
      record('ok', 'runtime.playwright', 'playwright resolvable');
    } else {
      record('warn', 'runtime.playwright', 'playwright not found; run motion-showreel scripts/setup.sh');
    }
  }
}

// --- T2 analyzer packages --------------------------------------------------
const pyForVerify = findPython(true);
if (!pyForVerify) {
  const anyPython = findPython();
  if (anyPython) {
    record('warn', 'runtime.pillow-numpy',
      `T2 analyzer needs Pillow and numpy for ${anyPython.cmd}; run: "${anyPython.cmd}" -m pip install pillow numpy`);
  } else {
    record('warn', 'runtime.python', 'no working python found; T1/T2 verification scripts cannot run (set MTP_PYTHON)');
  }
} else {
  record('ok', 'runtime.pillow-numpy', `Pillow/numpy available (${pyForVerify.cmd}, ${pyForVerify.version})`);
}

// --- Manifest --------------------------------------------------------------
const manifestPath = join(SKILL_DIR, 'manifest.json');
if (existsSync(manifestPath)) {
  try {
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
    const pending = (manifest.vendor?.skills || []).filter((s) => !s.ref || !s.checksum);
    if (pending.length) {
      record('warn', 'manifest.pins', `${pending.map((s) => s.name).join(', ')} has no pinned ref/checksum`);
    } else {
      record('ok', 'manifest.pins', 'all vendored skills pinned');
    }
  } catch (err) {
    record('fail', 'manifest.parse', `cannot parse manifest.json: ${err.message}`);
  }
} else {
  record('fail', 'manifest.file', `missing: ${manifestPath}`);
}

// --- Summary ---------------------------------------------------------------
const fails = results.filter((r) => r.level === 'fail').length;
const warns = results.filter((r) => r.level === 'warn').length;

if (JSON_OUT) {
  console.log(JSON.stringify({ ok: fails === 0, fails, warns, results }, null, 2));
} else {
  console.log(`\n${fails === 0 ? 'PASS' : 'FAIL'}: ${fails} fail, ${warns} warn`);
}

process.exit(fails === 0 ? 0 : 1);
