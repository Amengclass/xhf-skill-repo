#!/usr/bin/env python3
"""
motion-to-pptx · T1 timing contract check

Reads animations.json + deck-plan.json (and optionally scene-spec.json) and
verifies the *process* without rendering anything:

  * each click group is one beat, with exactly one on-click effect;
  * effects on the same object do not overlap inside a beat;
  * entrance -> move -> exit order is respected (exit never cuts a move);
  * every planned action has an effect of the right kind, and vice versa;
  * a move's effect direction matches the planned delta.

It also writes the per-beat sampling schedule that verify_play.ps1 uses for T2.

Usage:
    python scripts/check_timing.py --animations animations.json --plan deck-plan.json \
        --scene scene-spec.json [--report bind-report.json] \
        [--schedule qa/schedule.json] [--json]

Exit code: 0 = no errors, 1 = errors, 2 = bad input.
Dependencies: Python 3.9+ standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

KIND_ORDER = {'entrance': 0, 'path': 1, 'emphasis': 2, 'exit': 3}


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


def action_kind(action: str) -> str:
    return {
        'appear': 'entrance', 'draw': 'entrance', 'disappear': 'exit',
        'move': 'path', 'pulse': 'emphasis', 'swap': 'entrance',
    }.get(action, 'entrance')


def direction_of(effect: str) -> str | None:
    if effect.endswith('_down'):
        return 'down'
    if effect.endswith('_up'):
        return 'up'
    if effect.endswith('_left'):
        return 'left'
    if effect.endswith('_right'):
        return 'right'
    return None


def delta_direction(dx: float, dy: float) -> str | None:
    if abs(dx) < 2 and abs(dy) < 2:
        return None
    if abs(dy) >= 2 * abs(dx):
        return 'down' if dy > 0 else 'up'
    if abs(dx) >= 2 * abs(dy):
        return 'right' if dx > 0 else 'left'
    return 'diagonal'


def load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--animations', required=True)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--scene', default=None)
    ap.add_argument('--report', default=None, help='bind-report.json from bind_animations.mjs')
    ap.add_argument('--schedule', default=None, help='write per-beat sampling schedule')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    try:
        anim = load(args.animations)
        plan = load(args.plan)
        report = load(args.report) if args.report else None
        scene = load(args.scene) if args.scene else None
    except (OSError, json.JSONDecodeError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2

    if scene is None:
        print('warning: --scene not given; planned-action and direction checks are skipped',
              file=sys.stderr)

    # A move outside a preset's fixed 25% axis is rewritten after export by
    # patch_motion_paths.py, so the preset name no longer decides its geometry.
    custom = {}
    for entry in (report or {}).get('customPaths') or []:
        custom[(entry.get('slide'), entry.get('group'), entry.get('beat'))] = entry

    beat_start = {b['id']: float(b.get('start', 0)) for b in (scene or {}).get('beats') or []}
    beat_action = {b['id']: b.get('action') for b in (scene or {}).get('beats') or []}

    deck = plan.get('deck') or {}
    scale = float(deck.get('canvasScale') or 1)
    pages = plan.get('pages') or []

    errors: list[str] = []
    warnings: list[str] = []
    schedule = {'beats': []}
    slides_report = []

    for slide_index, (slide_id, cfg) in enumerate((anim.get('slides') or {}).items()):
        # Clicking after a slide's last animation advances the deck to the
        # next slide and consumes that click. Spell it out so the sampling
        # schedule stays aligned with View.Next().
        if slide_index > 0:
            schedule['beats'].append({
                'index': len(schedule['beats']),
                'kind': 'transition',
                'slide': slide_id,
                'slideIndex': slide_index,
                'beatIndex': None,
                'beat': '',
                'primary': None,
                'duration': 0.4,
                'offsets': [0.3],
            })
        page = pages[slide_index] if slide_index < len(pages) else None
        rows = []
        for group, value in (cfg.get('groups') or {}).items():
            for e in value.get('effects') or []:
                rows.append({'group': group, **e})
        rows.sort(key=lambda r: r['order'])

        # Click groups follow the binder's beat order (scene start time), not
        # the order units happen to be declared in deck-plan.
        used = set()
        if page:
            for unit in page.get('units') or []:
                if unit.get('beat') and not unit.get('staticAtStart'):
                    used.add(unit['beat'])
                for event in unit.get('events') or []:
                    if event.get('beat'):
                        used.add(event['beat'])
            for cap in page.get('captions') or []:
                if cap.get('beat'):
                    used.add(cap['beat'])
        beat_sequence = sorted(used, key=lambda b: (beat_start.get(b, 1e9), b)) if used else []
        if beat_sequence and len(beat_sequence) != len([r for r in rows if r.get('trigger') == 'on-click']):
            warnings.append(
                f'{slide_id}: {len([r for r in rows if r.get("trigger") == "on-click"])} click groups '
                f'but {len(beat_sequence)} planned beats — beat ids may be misaligned'
            )

        clicks: list[list[dict]] = []
        for r in rows:
            if r.get('trigger') == 'on-click':
                clicks.append([])
            if not clicks:
                errors.append(f'{slide_id}: effect before the first on-click ({r["group"]})')
                clicks.append([])
            clicks[-1].append(r)

        slide_errors = []
        for beat_index, group_rows in enumerate(clicks):
            where = f'{slide_id} beat {beat_index + 1}'
            beat_id = beat_sequence[beat_index] if beat_index < len(beat_sequence) else \
                f'{slide_id}-b{beat_index + 1:02d}'

            # --- intervals per object ---
            by_group: dict[str, list[dict]] = {}
            for r in group_rows:
                by_group.setdefault(r['group'], []).append(r)

            for target, effects in by_group.items():
                effects.sort(key=lambda e: (e.get('delay', 0), e.get('order', 0)))
                for i in range(1, len(effects)):
                    prev = effects[i - 1]
                    cur = effects[i]
                    prev_end = float(prev.get('delay', 0)) + float(prev.get('duration', 0))
                    if float(cur.get('delay', 0)) + 1e-3 < prev_end:
                        slide_errors.append(
                            f'{where}: {target} {cur["effect"]}@{cur.get("delay", 0)}s starts before '
                            f'{prev["effect"]} ends at {prev_end:.2f}s'
                        )
                kinds = [kind_of(e['effect']) for e in effects]
                if 'path' in kinds:
                    path = effects[kinds.index('path')]
                    path_end = float(path['delay']) + float(path['duration'])
                    for e in effects:
                        if kind_of(e['effect']) in ('exit', 'emphasis') and \
                                float(e['delay']) + 1e-3 < path_end:
                            slide_errors.append(
                                f'{where}: {target} {e["effect"]} starts at {e["delay"]}s '
                                f'before the move ends at {path_end:.2f}s'
                            )
                    if 'entrance' in kinds and kinds.index('entrance') > kinds.index('path'):
                        slide_errors.append(f'{where}: {target} enters after it starts moving')

            # --- planned actions must exist ---
            if scene is not None:
                planned = []
                for page_unit in (page.get('units') if page else []) or []:
                    if page_unit.get('beat') == beat_id and not page_unit.get('staticAtStart'):
                        planned.append((page_unit['id'], page_unit.get('action') or beat_action.get(beat_id) or 'appear'))
                    for event in page_unit.get('events') or []:
                        if event.get('beat') == beat_id:
                            planned.append((page_unit['id'], event.get('action')))
                for target, action in planned:
                    if target not in by_group:
                        slide_errors.append(f'{where}: planned {action} on {target} has no effect')
                        continue
                    if action and action_kind(action) not in {kind_of(e['effect']) for e in by_group[target]}:
                        slide_errors.append(f'{where}: planned {action} on {target} has no {action_kind(action)} effect')

            # --- move direction vs planned delta ---
            for page_unit in (page.get('units') if page else []) or []:
                for event in page_unit.get('events') or []:
                    if event.get('beat') != beat_id or event.get('action') != 'move' or scene is None:
                        continue
                    target = page_unit['id']
                    if target not in by_group:
                        continue
                    from_pt = event.get('from')
                    to_pt = event.get('to')
                    if not (isinstance(from_pt, list) and isinstance(to_pt, list)):
                        continue
                    dx = (to_pt[0] - from_pt[0]) * scale
                    dy = (to_pt[1] - from_pt[1]) * scale
                    want = delta_direction(dx, dy)
                    eff = next((e for e in by_group[target] if kind_of(e['effect']) == 'path'), None)
                    if eff is None or want is None:
                        continue

                    patched = custom.get((slide_id, target, beat_id))
                    if patched is not None:
                        # The exporter rewrites this path to the exact delta.
                        px = float(patched.get('dx', 0)) * (deck.get('width') or 0)
                        py = float(patched.get('dy', 0)) * (deck.get('height') or 0)
                        if abs(px - dx) > max(2.0, abs(dx) * 0.02) or \
                                abs(py - dy) > max(2.0, abs(dy) * 0.02):
                            slide_errors.append(
                                f'{where}: {target} bind report custom path ({px:.0f},{py:.0f}) '
                                f'does not match planned delta ({dx:.0f},{dy:.0f})'
                            )
                        continue

                    name = eff['effect']
                    if want == 'diagonal':
                        if not name.startswith('path_diagonal'):
                            slide_errors.append(
                                f'{where}: {target} planned a diagonal move but uses {name}'
                            )
                        elif (dx > 0) != name.endswith('right') or (dy > 0) != ('down' in name):
                            slide_errors.append(
                                f'{where}: {target} planned a {dx:+.0f},{dy:+.0f} move but uses {name}'
                            )
                    else:
                        got = direction_of(name)
                        if got is None or got != want:
                            slide_errors.append(
                                f'{where}: {target} planned a {want} move but uses {name}'
                            )

            duration = max(float(r.get('delay', 0)) + float(r.get('duration', 0)) for r in group_rows)
            # PrintWindow costs ~50-150 ms per shot, so short beats get fewer
            # samples; every beat still gets an early, a middle and an end frame.
            fracs = (0.15, 0.4, 0.65, 0.9, 1.0) if duration >= 1.2 else \
                (0.25, 0.5, 0.75, 1.0) if duration >= 0.6 else (0.35, 0.7, 1.0)
            offsets = sorted({round(duration * f, 2) for f in fracs})
            offsets = [o for o in offsets if o >= 0.05]
            schedule['beats'].append({
                'index': len(schedule['beats']),
                'slide': slide_id,
                'slideIndex': slide_index,
                'beatIndex': beat_index,
                'beat': beat_id,
                'primary': group_rows[0]['group'] if group_rows else None,
                'duration': round(duration, 2),
                'offsets': offsets,
            })

        errors.extend(slide_errors)
        slides_report.append({
            'slide': slide_id,
            'clicks': len(clicks),
            'effectGroups': len({r['group'] for r in rows}),
            'errors': slide_errors,
        })

    if args.schedule:
        Path(args.schedule).parent.mkdir(parents=True, exist_ok=True)
        Path(args.schedule).write_text(json.dumps(schedule, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    report = {
        'ok': not errors,
        'errors': errors,
        'warnings': warnings,
        'slides': slides_report,
        'schedule': schedule if not args.schedule else args.schedule,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for row in slides_report:
            print(f'{row["slide"]}: {row["clicks"]} clicks, {row["effectGroups"]} groups')
        if errors:
            print('\nFAIL:')
            for e in errors:
                print(f'  - {e}')
        else:
            print('\nPASS: timing contract')
        if args.schedule:
            print(f'schedule: {args.schedule}')
    return 0 if not errors else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
