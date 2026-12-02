#!/usr/bin/env python3
"""
motion-to-pptx · T2 playback analysis (numbers only, no vision)

Reads the screenshots taken by verify_play.ps1 -Schedule and the deck's own
contract files, then measures where each moving group actually is on screen:

  * finds the slide rectangle inside the WPS window (letterbox detection);
  * maps SVG/deck coordinates onto that rectangle;
  * tracks each group by its dominant fill colour across the beat's shots;
  * projects the object's centroid on the planned move vector -> progress;
  * flags stuck / jump / backwards / missing / early-exit / wrong-end.

The output is JSON plus a plain-text table. A text-only model can read it;
images are only for humans.

Usage:
    python scripts/analyze_play.py \
        --samples qa/beats/samples.json --plan handoff/deck-plan.json \
        --animations handoff/animations.json --svg-dir project/svg_output \
        --maps handoff --out qa/motion-report.json

Requires: Python 3.9+, Pillow, numpy. Exit 0 when no FAIL, 1 on FAIL.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image


# --------------------------------------------------------------------------
# contract helpers
# --------------------------------------------------------------------------

def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8-sig'))


def parse_bounds(text: str | None):
    if not text:
        return None
    parts = re.split(r'[\s,]+', text.strip())
    try:
        values = [float(p) for p in parts[:4]]
    except ValueError:
        return None
    return values if len(values) == 4 else None


def parse_color(value: str | None):
    if not value:
        return None
    value = value.strip()
    if value.startswith('#'):
        h = value[1:]
        if len(h) == 3:
            h = ''.join(c * 2 for c in h)
        if len(h) != 6:
            return None
        try:
            return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return None
    m = re.match(r'rgba?\(([^)]+)\)', value)
    if m:
        nums = [float(x) for x in re.split(r'[,\s/]+', m.group(1)) if x]
        if len(nums) >= 3:
            return tuple(int(max(0, min(255, n))) for n in nums[:3])
    return None


def style_fill(el: ET.Element):
    style = el.get('style') or ''
    m = re.search(r'(?:^|;)\s*fill\s*:\s*([^;]+)', style)
    return m.group(1).strip() if m else None


def style_stroke(el: ET.Element):
    style = el.get('style') or ''
    m = re.search(r'(?:^|;)\s*stroke\s*:\s*([^;]+)', style)
    return m.group(1).strip() if m else None


def element_color(el: ET.Element):
    """(colour, weight) for a drawn element; fill wins, stroke is a fallback."""
    fill_raw = el.get('fill') or style_fill(el)
    fill = parse_color(fill_raw)
    if fill is not None and (fill_raw or '').strip().lower() != 'none':
        return fill, element_weight(el)
    stroke_raw = el.get('stroke') or style_stroke(el)
    stroke = parse_color(stroke_raw)
    if stroke is not None and (stroke_raw or '').strip().lower() != 'none':
        # Outline only: roughly half the area of the filled shape.
        return stroke, element_weight(el) * 0.5
    return None, 0.0


def element_weight(el: ET.Element) -> float:
    def num(name, default=0.0):
        raw = el.get(name)
        if raw is None:
            return default
        m = re.match(r'-?[\d.]+', raw)
        return float(m.group(0)) if m else default

    tag = el.tag.split('}')[-1]
    if tag == 'rect':
        return max(1.0, num('width') * num('height'))
    if tag == 'circle':
        r = num('r')
        return max(1.0, math.pi * r * r)
    if tag == 'ellipse':
        return max(1.0, math.pi * num('rx') * num('ry'))
    if tag in ('path', 'polygon', 'polyline'):
        return 400.0
    if tag in ('text', 'tspan'):
        return 1.0
    return 50.0


def group_appearance(svg_path: Path) -> dict[str, dict]:
    """id -> {bounds, fill, low_contrast, palette}."""
    out: dict[str, dict] = {}
    try:
        root = ET.parse(svg_path).getroot()
    except (OSError, ET.ParseError):
        return out

    def walk(el: ET.Element, top: bool = False):
        if el.tag.split('}')[-1] == 'g' and el.get('id'):
            bounds = parse_bounds(el.get('data-pptx-bounds'))
            if bounds:
                weights: dict[tuple[int, int, int], float] = {}
                for node in el.iter():
                    if node is el:
                        continue
                    color, weight = element_color(node)
                    if color is None:
                        continue
                    weights[color] = weights.get(color, 0.0) + weight
                ranked = sorted(weights.items(), key=lambda kv: kv[1], reverse=True)
                usable = next((c for c, _ in ranked if min(c) <= 225), None)
                low = usable is None
                fill = usable if usable is not None else (ranked[0][0] if ranked else None)
                out[el.get('id')] = {
                    'bounds': bounds,
                    'fill': fill,
                    'low_contrast': low,
                    'palette': [list(c) for c, _ in ranked[:4]],
                }
        for child in list(el):
            walk(child)

    walk(root)
    return out


def kind_of(effect: str) -> str:
    if effect.startswith('entrance_'):
        return 'entrance'
    if effect.startswith('exit_'):
        return 'exit'
    if effect.startswith('path_'):
        return 'path'
    if effect.startswith('emphasis_'):
        return 'emphasis'
    return 'other'


def click_groups(animations: dict) -> dict[str, list[list[dict]]]:
    """slide id -> list of click groups (each a list of effect rows)."""
    out = {}
    for slide_id, cfg in (animations.get('slides') or {}).items():
        rows = []
        for group, value in (cfg.get('groups') or {}).items():
            for e in value.get('effects') or []:
                rows.append({'group': group, **e})
        rows.sort(key=lambda r: r.get('order', 0))
        groups: list[list[dict]] = []
        for r in rows:
            if r.get('trigger') == 'on-click' or not groups:
                groups.append([])
            groups[-1].append(r)
        out[slide_id] = groups
    return out


# --------------------------------------------------------------------------
# image work
# --------------------------------------------------------------------------

def slide_rect(img: Image.Image) -> tuple[int, int, int, int]:
    """Content rectangle inside the window, ignoring uniform black bars."""
    a = np.asarray(img.convert('RGB'))
    h, w, _ = a.shape
    row_black = a.max(axis=2).max(axis=1) < 16
    col_black = a.max(axis=2).max(axis=0) < 16

    top = 0
    while top < h and row_black[top] and top < h * 0.15:
        top += 1
    bottom = h
    while bottom > top and row_black[bottom - 1] and bottom > h * 0.85:
        bottom -= 1
    left = 0
    while left < w and col_black[left] and left < w * 0.15:
        left += 1
    right = w
    while right > left and col_black[right - 1] and right > w * 0.85:
        right -= 1

    rw, rh = right - left, bottom - top
    if rw < 16 or rh < 16:
        return 0, 0, w, h
    # A believable 16:9-ish frame; otherwise fall back to the full image.
    if not (1.45 <= rw / rh <= 2.0):
        return 0, 0, w, h
    return left, top, right, bottom


def color_mask(crop: np.ndarray, color, tol: int) -> np.ndarray:
    target = np.array(color, dtype=np.int16)
    diff = np.abs(crop.astype(np.int16) - target[None, None, :])
    return diff.max(axis=2) <= tol


def blobs(mask: np.ndarray, cell: int = 6, min_frac: float = 0.18) -> list[dict]:
    """Connected components on a coarse grid (numpy only, no scipy)."""
    h, w = mask.shape
    gh, gw = h // cell, w // cell
    if gh < 2 or gw < 2:
        return []
    grid = mask[:gh * cell, :gw * cell].reshape(gh, cell, gw, cell).mean(axis=(1, 3)) >= min_frac
    seen = np.zeros_like(grid, dtype=bool)
    out = []
    for y0, x0 in zip(*np.nonzero(grid)):
        if seen[y0, x0]:
            continue
        stack = [(int(y0), int(x0))]
        seen[y0, x0] = True
        cells = []
        while stack:
            y, x = stack.pop()
            cells.append((y, x))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < gh and 0 <= nx < gw and grid[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        ys = [c[0] for c in cells]
        xs = [c[1] for c in cells]
        y1, y2 = min(ys) * cell, (max(ys) + 1) * cell
        x1, x2 = min(xs) * cell, (max(xs) + 1) * cell
        sub = mask[y1:y2, x1:x2]
        yy, xx = np.nonzero(sub)
        if len(yy) == 0:
            continue
        out.append({
            'x': float(x1 + xx.mean()),
            'y': float(y1 + yy.mean()),
            'area': int(sub.sum()),
            'bbox': [int(x1), int(y1), int(x2), int(y2)],
        })
    return out


def pick_blob(candidates: list[dict], previous, expected_area: float, start_xy):
    if not candidates:
        return None
    pool = candidates
    if expected_area > 0:
        biggest = max(c['area'] for c in candidates)
        # A target shape is one large component. Same-colour dashes, ticks or
        # text fragments along the corridor are far smaller and can sit closer
        # to the previous centroid, so distance alone would lock onto them.
        # Only filter when a shape-sized component actually exists.
        if biggest >= expected_area * 0.4:
            shaped = [c for c in candidates if c['area'] >= expected_area * 0.25]
            if shaped:
                pool = shaped
    if previous is not None:
        pool = sorted(pool, key=lambda b: (b['x'] - previous[0]) ** 2 + (b['y'] - previous[1]) ** 2)[:3]
    elif start_xy is not None:
        pool = sorted(pool, key=lambda b: (b['x'] - start_xy[0]) ** 2 + (b['y'] - start_xy[1]) ** 2)[:3]

    def score(b):
        area_pen = abs(math.log(max(b['area'], 1) / max(expected_area, 1))) if expected_area > 0 else 0
        ref = previous or start_xy
        dist = math.dist((b['x'], b['y']), ref) if ref else 0
        return area_pen + dist / max(50.0, expected_area ** 0.5 * 4)

    return min(pool, key=score)


# --------------------------------------------------------------------------
# analysis
# --------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--samples', required=True)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--animations', default=None)
    ap.add_argument('--svg-dir', default=None)
    ap.add_argument('--maps', default=None, help='directory with group-map.*.json')
    ap.add_argument('--out', default=None)
    ap.add_argument('--merge', default=None,
                    help='previous motion-report.json; keep its beats for slides this run did not sample')
    ap.add_argument('--tol', type=int, default=60)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    try:
        samples = load(Path(args.samples))
        plan = load(Path(args.plan))
        animations = load(Path(args.animations)) if args.animations else None
    except (OSError, json.JSONDecodeError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2

    deck = plan.get('deck') or {}
    deck_w = float(deck.get('width') or 1280)
    deck_h = float(deck.get('height') or 720)
    scale = float(deck.get('canvasScale') or 1)
    pages = {page['id']: page for page in plan.get('pages') or []}

    svg_dir = Path(args.svg_dir) if args.svg_dir else None
    appearances: dict[str, dict[str, dict]] = {}
    if svg_dir and svg_dir.is_dir():
        for svg in svg_dir.glob('*.svg'):
            appearances[svg.stem] = group_appearance(svg)

    groups_by_slide = click_groups(animations) if animations else {}

    # unit -> group, from the same group maps the binder used
    unit_group: dict[tuple[str, str], str] = {}
    if args.maps:
        for map_path in Path(args.maps).glob('group-map.*.json'):
            try:
                m = load(map_path)
            except (OSError, json.JSONDecodeError):
                continue
            for b in m.get('bindings') or []:
                if b.get('unit') and b.get('group'):
                    unit_group[(m.get('page'), b['unit'])] = b['group']

    report_beats = []
    issues_all = []
    counts = {'PASS': 0, 'WARN': 0, 'FAIL': 0, 'SKIP': 0}

    for beat in samples.get('beats') or []:
        if beat.get('kind') == 'transition' or not beat.get('beat'):
            continue
        slide_id = beat['slide']
        beat_id = beat['beat']
        page = pages.get(slide_id) or {}
        app = appearances.get(slide_id, {})
        units = {u['id']: u for u in page.get('units') or []}

        # effects that belong to this click group
        group_effects: dict[str, list[dict]] = {}
        slide_groups = groups_by_slide.get(slide_id) or []
        # beat index inside the slide comes from the schedule file's beatIndex;
        # samples.json is written from it, so read it back when present.
        inner = beat.get('beatIndex')
        if inner is None:
            inner = 0
            seen = 0
            for row in samples['beats']:
                if row['slide'] != slide_id:
                    continue
                if row is beat:
                    inner = seen
                    break
                seen += 1
        if inner < len(slide_groups):
            for r in slide_groups[inner]:
                group_effects.setdefault(r['group'], []).append(r)

        checks = []
        beat_issues = []

        for uid, unit in units.items():
            relevant = [e for e in unit.get('events') or [] if e.get('beat') == beat_id]
            enters = unit.get('beat') == beat_id and not unit.get('staticAtStart')
            if not enters and not relevant:
                continue
            group = unit_group.get((slide_id, uid), uid)
            meta = app.get(group) or app.get(uid)
            check = {
                'unit': uid,
                'group': group,
                'kind': 'move' if any(e.get('action') == 'move' for e in relevant) else
                        'appear' if enters else
                        next((e.get('action') for e in relevant), 'other'),
                'samples': [],
                'flags': [],
                'notes': [],
            }

            if meta is None or meta.get('fill') is None:
                check['flags'].append('unverifiable')
                check['notes'].append('no SVG group geometry/colour for this unit')
                checks.append(check)
                continue
            if meta.get('low_contrast'):
                check['flags'].append('low-contrast')
                check['notes'].append('every fill is near-white; this group cannot be tracked by colour')

            bx, by, bw, bh = meta['bounds']
            start_xy = (bx + bw / 2.0, by + bh / 2.0)

            move_event = next((e for e in relevant if e.get('action') == 'move'), None)
            delta = None
            if move_event and isinstance(move_event.get('from'), list) and isinstance(move_event.get('to'), list):
                dx = (move_event['to'][0] - move_event['from'][0]) * scale
                dy = (move_event['to'][1] - move_event['from'][1]) * scale
                if math.hypot(dx, dy) >= 8:
                    delta = (dx, dy)
            elif not relevant and enters:
                delta = None

            effects = group_effects.get(group) or []
            path_eff = next((e for e in effects if kind_of(e['effect']) == 'path'), None)
            entrance_eff = next((e for e in effects if kind_of(e['effect']) == 'entrance'), None)
            exit_eff = next((e for e in effects if kind_of(e['effect']) == 'exit'), None)
            p0 = float(path_eff.get('delay', 0)) if path_eff else None
            p1 = p0 + float(path_eff.get('duration', 0)) if path_eff else None

            # screen mapping from the first image
            first_shot = (beat.get('shots') or [None])[0]
            if not first_shot:
                check['flags'].append('no-captures')
                checks.append(check)
                continue
            img0 = Image.open(Path(args.samples).parent / first_shot['file'])
            rect = slide_rect(img0)
            rx0, ry0, rx1, ry1 = rect
            sx = (rx1 - rx0) / deck_w
            sy = (ry1 - ry0) / deck_h

            # search corridor around the planned segment
            if delta:
                end_xy = (start_xy[0] + delta[0], start_xy[1] + delta[1])
            else:
                end_xy = start_xy
            margin_x = bw * 0.6 + 30
            margin_y = bh * 0.6 + 30
            cx0 = max(0, int((min(start_xy[0], end_xy[0]) - margin_x) * sx + rx0))
            cx1 = min(img0.width, int((max(start_xy[0], end_xy[0]) + margin_x) * sx + rx0))
            cy0 = max(0, int((min(start_xy[1], end_xy[1]) - margin_y) * sy + ry0))
            cy1 = min(img0.height, int((max(start_xy[1], end_xy[1]) + margin_y) * sy + ry0))
            if cx1 <= cx0 or cy1 <= cy0:
                check['flags'].append('bad-geometry')
                checks.append(check)
                continue

            expected_area = (bw * sx) * (bh * sy) * 0.55
            previous = None
            absent_streak = 0
            found_any = False

            for shot in beat.get('shots') or []:
                path = Path(args.samples).parent / shot['file']
                try:
                    img = Image.open(path).convert('RGB')
                except OSError:
                    check['samples'].append({'ms': shot['offsetMs'], 'state': 'image-missing'})
                    continue
                crop = np.asarray(img.crop((cx0, cy0, cx1, cy1)))
                mask = color_mask(crop, meta['fill'], args.tol)
                area = int(mask.sum())
                threshold = max(24, expected_area * 0.0015)
                faded = False
                if area < threshold:
                    # A shape caught mid-fade is a blend of its colour and the
                    # white slide; a stricter mask misses it entirely. Retry
                    # with a looser tolerance before calling it absent.
                    loose = color_mask(crop, meta['fill'], min(150, max(90, args.tol * 2)))
                    if int(loose.sum()) >= threshold:
                        mask, area, faded = loose, int(loose.sum()), True
                if area < threshold:
                    check['samples'].append({'ms': shot['offsetMs'], 'state': 'absent'})
                    absent_streak += 1
                    continue
                candidates = blobs(mask)
                if not candidates:
                    # Thin lines and text break the coarse grid; fall back to
                    # the centroid of all matching pixels in the corridor.
                    yy, xx = np.nonzero(mask)
                    if len(yy) >= max(30, expected_area * 0.002):
                        candidates = [{
                            'x': float(xx.mean()), 'y': float(yy.mean()),
                            'area': int(mask.sum()),
                            'bbox': [int(xx.min()), int(yy.min()), int(xx.max()), int(yy.max())],
                        }]
                expected = expected_area
                chosen = pick_blob(candidates, previous,
                                   expected, ((start_xy[0] * sx + rx0) - cx0, (start_xy[1] * sy + ry0) - cy0))
                if chosen is None:
                    check['samples'].append({'ms': shot['offsetMs'], 'state': 'absent'})
                    absent_streak += 1
                    continue
                found_any = True
                absent_streak = 0
                abs_pos = (chosen['x'] + cx0, chosen['y'] + cy0)
                # pick_blob works on crop-local coordinates; keep the previous
                # point in the same frame. Storing abs_pos here would compare
                # crop-local blobs against image-absolute coordinates and pick
                # the wrong same-colour object on any page with several.
                previous = (chosen['x'], chosen['y'])
                entry = {'ms': shot['offsetMs'], 'state': 'found'}
                if faded:
                    entry['faded'] = True
                if delta:
                    start_px = (start_xy[0] * sx + rx0, start_xy[1] * sy + ry0)
                    d_px = (delta[0] * sx, delta[1] * sy)
                    denom = d_px[0] ** 2 + d_px[1] ** 2
                    progress = ((abs_pos[0] - start_px[0]) * d_px[0] +
                                (abs_pos[1] - start_px[1]) * d_px[1]) / denom if denom else 0.0
                    entry['progress'] = round(progress, 3)
                    entry['px'] = [round(abs_pos[0]), round(abs_pos[1])]
                check['samples'].append(entry)

            # --- verdict for a move --------------------------------------
            if delta and path_eff:
                def expected_progress(ms: float) -> float:
                    t = ms / 1000.0
                    if t <= p0:
                        return 0.0
                    if t >= p1:
                        return 1.0
                    return (t - p0) / (p1 - p0) if p1 > p0 else 1.0

                p_samples = [s for s in check['samples'] if s.get('state') == 'found' and 'progress' in s]
                # Position only means something while the move is on screen.
                # After p1 the object may exit (exit_fade starts later in the
                # same beat) and another shape of the same colour may appear
                # elsewhere; judging those samples invents stuck/backwards
                # failures. Keep a small window for capture lag.
                horizon = (p1 + 0.2) * 1000
                move_samples = [s for s in p_samples if s['ms'] <= horizon]
                if not p_samples:
                    check['flags'].append('never-found')
                    check['notes'].append('moving object never matched its colour')
                else:
                    final = (move_samples or p_samples)[-1]
                    if final['ms'] >= (p1 - 0.1) * 1000:
                        if final['progress'] < 0.75:
                            check['flags'].append('stuck')
                            check['notes'].append(
                                f"at {final['ms']}ms the object had covered only "
                                f"{final['progress'] * 100:.0f}% of the planned move "
                                f"(the move ends at {p1 * 1000:.0f}ms)")
                        elif final['progress'] > 1.3:
                            check['flags'].append('overshoot')
                            check['notes'].append(
                                f"final position is {final['progress'] * 100:.0f}% of the planned delta")
                    for a, b in zip(move_samples, move_samples[1:]):
                        dp = b['progress'] - a['progress']
                        if dp < -0.2:
                            check['flags'].append('backwards')
                            check['notes'].append(
                                f"progress went from {a['progress']:.2f} to {b['progress']:.2f} "
                                f"between {a['ms']}ms and {b['ms']}ms")
                        else:
                            # Compare with the linear path, not with the previous
                            # sample: a normal linear move also takes big steps.
                            ahead = b['progress'] - expected_progress(b['ms'])
                            if dp > 0.45 and ahead > 0.45:
                                check['flags'].append('jump')
                                check['notes'].append(
                                    f"progress jumped {a['progress']:.2f} -> {b['progress']:.2f} "
                                    f"in {b['ms'] - a['ms']}ms (linear expected "
                                    f"{expected_progress(b['ms']):.2f})")
                    mid = [s for s in move_samples if p0 * 1000 + 0.15 * (p1 - p0) * 1000 <= s['ms']
                           <= p1 * 1000 - 0.05 * (p1 - p0) * 1000]
                    if mid and all(s['progress'] < 0.03 for s in mid):
                        check['flags'].append('late-start')
                        check['notes'].append('object had not moved by the middle of the move')
                    # The object may only vanish after its move has finished.
                    for s in check['samples']:
                        if s.get('state') == 'absent' and s['ms'] < p1 * 1000 - 40:
                            if any(f['ms'] < s['ms'] for f in p_samples):
                                check['flags'].append('early-exit')
                                check['notes'].append(
                                    f"object was gone at {s['ms']}ms but the move ends at {p1 * 1000:.0f}ms")
                                break

            # --- presence for an entrance --------------------------------
            if (enters or any(e.get('action') in ('appear', 'draw') for e in relevant)) and not delta:
                ent_delay = float(unit.get('delay') or
                                  (next((e for e in effects if kind_of(e['effect']) == 'entrance'), {})
                                   .get('delay', 0)) or 0)
                exit_eff = next((e for e in effects if kind_of(e['effect']) == 'exit'), None)
                exit_end = (float(exit_eff.get('delay', 0)) + float(exit_eff.get('duration', 0))
                            if exit_eff else None)
                window = [s for s in check['samples']
                          if s['ms'] / 1000.0 >= ent_delay + 0.02 and
                          (exit_end is None or s['ms'] / 1000.0 <= exit_end)]
                if not window:
                    window = list(check['samples'])
                seen = [s for s in window if s.get('state') == 'found']
                check['visibleWindow'] = [round(ent_delay, 2), round(exit_end, 2) if exit_end else None]
                if not seen and 'low-contrast' not in check['flags']:
                    check['flags'].append('never-appeared')
                    check['notes'].append(
                        f'entrance target was not found between {ent_delay:.2f}s and '
                        f'{exit_end if exit_end is not None else "the end of the beat"}')

            check['verdict'] = ('FAIL' if any(f in ('stuck', 'backwards', 'early-exit', 'never-found',
                                                    'never-appeared') for f in check['flags'])
                                else 'WARN' if check['flags'] else 'PASS')
            if check['verdict'] != 'PASS':
                beat_issues.extend(
                    f"{beat_id}/{uid}: {f} — {note}"
                    for f, note in zip(check['flags'], check['notes'] + [''] * len(check['flags'])))
            checks.append(check)

        if not checks:
            verdict = 'SKIP'
        elif any(c.get('verdict') == 'FAIL' for c in checks):
            verdict = 'FAIL'
        elif any(c.get('verdict') == 'WARN' for c in checks):
            verdict = 'WARN'
        else:
            verdict = 'PASS'
        counts[verdict] += 1
        issues_all.extend(f'beat {beat["index"]} ({slide_id}/{beat_id}): {i}' for i in beat_issues)
        report_beats.append({
            'index': beat['index'],
            'slide': slide_id,
            'beat': beat_id,
            'verdict': verdict,
            'checks': checks,
            'issues': beat_issues,
        })

    sampled_now = sorted({b['slide'] for b in report_beats})
    partial = samples.get('partial')
    merged = False
    if args.merge:
        # Only safe when the deck outside the sampled slides is unchanged;
        # the workflow requires a final full run before the human gate.
        try:
            old = load(Path(args.merge))
        except (OSError, json.JSONDecodeError) as exc:
            print(f'error: cannot read --merge report: {exc}', file=sys.stderr)
            return 2
        kept = [b for b in (old.get('beats') or []) if b.get('slide') not in sampled_now]
        report_beats = sorted(kept + report_beats, key=lambda b: b.get('index', 0))
        merged = True
        counts = {'PASS': 0, 'WARN': 0, 'FAIL': 0, 'SKIP': 0}
        for b in report_beats:
            v = b.get('verdict') if b.get('verdict') in counts else 'SKIP'
            counts[v] += 1
        issues_all = []
        for b in report_beats:
            issues_all.extend(
                f'beat {b["index"]} ({b["slide"]}/{b["beat"]}): {i}'
                for i in (b.get('issues') or []))

    ok = counts['FAIL'] == 0
    report = {
        'ok': ok,
        'pptx': samples.get('pptx'),
        'samples': str(Path(args.samples).resolve()),
        'summary': {'beats': len(report_beats), **counts},
        'scope': {
            'slides': sorted({b['slide'] for b in report_beats}),
            'sampledNow': sampled_now,
            'partial': partial,
            'merged': merged,
        },
        'issues': issues_all,
        'beats': report_beats,
    }

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for b in report_beats:
            if b['verdict'] == 'PASS':
                continue
            print(f"{b['slide']} beat {b['index']} [{b['verdict']}]")
            for c in b['checks']:
                if c.get('verdict') in ('PASS', 'SKIP'):
                    continue
                trail = ' '.join(
                    f"{s['ms']}ms:{s['progress']:.2f}" for s in c['samples']
                    if s.get('state') == 'found' and 'progress' in s)
                print(f"  {c['unit']} ({c['kind']}): {trail or 'no samples'}")
                for note in c['notes']:
                    print(f"    - {note}")
        s = report['summary']
        print(f"\nverdict: {'PASS' if ok else 'FAIL'} — "
              f"{s['PASS']} pass, {s['WARN']} warn, {s['FAIL']} fail, {s['SKIP']} skip")
        if report['scope']['partial']:
            print(f"partial run: sampled {', '.join(sampled_now)}"
                  + (f"; kept {len(report_beats) - len([b for b in report_beats if b['slide'] in sampled_now])} "
                     f"beat(s) from the previous report" if merged else ""))
        if args.out:
            print(f'report: {args.out}')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
