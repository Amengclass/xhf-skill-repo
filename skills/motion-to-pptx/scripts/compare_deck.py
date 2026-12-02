#!/usr/bin/env python3
"""
motion-to-pptx · compare a generated deck with a reference deck

T1/T2 verify that a deck is internally consistent and plays back as planned.
They do not answer "does this look like the deck I approved?". When a reference
deck exists (a hand-tuned deliverable), this script reports the structural gap:

  * slides, shapes, click groups, effects by kind;
  * motion paths;
  * effect-name / group-name inventories.

The reference is the target, not the film: use the diff to decide whether the
beat map is over-split (too many clicks), under-split, or uses the wrong
vocabulary (e.g. emphasis where the reference exits).

Usage:
    python scripts/compare_deck.py --reference ref.pptx --candidate cand.pptx \
        --out qa/deck-diff.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
SLIDE_RE = re.compile(r'^ppt/slides/slide(\d+)\.xml$')


def load_slide_xmls(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        names = sorted(
            (n for n in zf.namelist() if SLIDE_RE.match(n)),
            key=lambda n: int(SLIDE_RE.match(n).group(1)),
        )
        return [zf.read(n).decode('utf-8') for n in names]


def parse_slide(xml: str) -> dict:
    names = {}
    for m in re.finditer(r'<p:cNvPr\s+id="(\d+)"\s+name="([^"]*)"', xml):
        names[m.group(1)] = m.group(2)

    root = ET.fromstring(xml)
    effects = []
    for ctn in root.iter(f'{{{P_NS}}}cTn'):
        cls = ctn.get('presetClass')
        if not cls:
            continue
        target = None
        for node in ctn.iter():
            if node.tag == f'{{{P_NS}}}spTgt':
                target = node.get('spid')
                break
        delay = 0
        cond = ctn.find(f'{{{P_NS}}}stCondLst/{{{P_NS}}}cond')
        if cond is not None and cond.get('delay'):
            try:
                delay = int(cond.get('delay')) / 1000.0
            except ValueError:
                delay = 0
        effects.append({
            'class': cls,
            'preset': ctn.get('presetID'),
            'sub': ctn.get('presetSubtype'),
            'delay': delay,
            'target': names.get(target, target),
            'node': ctn.get('nodeType'),
        })

    paths = re.findall(r'<p:animMotion[^>]*path="([^"]*)"', xml)
    clicks = xml.count('nodeType="clickEffect"') + xml.count('nodeType="clickPar"')
    return {
        'shapes': len(names),
        'shapeNames': sorted(set(names.values())),
        'clicks': clicks,
        'effects': effects,
        'kinds': dict(Counter(e['class'] for e in effects)),
        'paths': paths,
    }


def summarize(path: Path) -> dict:
    slides = [parse_slide(x) for x in load_slide_xmls(path)]
    return {
        'path': str(path.resolve()),
        'sha256': __import__('hashlib').sha256(path.read_bytes()).hexdigest(),
        'slides': slides,
        'totals': {
            'slides': len(slides),
            'shapes': sum(s['shapes'] for s in slides),
            'clicks': sum(s['clicks'] for s in slides),
            'effects': sum(len(s['effects']) for s in slides),
            'kinds': dict(Counter(k for s in slides for k in s['kinds'] for _ in range(s['kinds'][k]))),
        },
    }


def compare(ref: dict, cand: dict) -> dict:
    deltas = []
    for i in range(max(len(ref['slides']), len(cand['slides']))):
        r = ref['slides'][i] if i < len(ref['slides']) else None
        c = cand['slides'][i] if i < len(cand['slides']) else None
        if not r or not c:
            deltas.append({'slide': i + 1, 'error': 'only one deck has this slide'})
            continue
        kinds = sorted(set(r['kinds']) | set(c['kinds']))
        deltas.append({
            'slide': i + 1,
            'clicks': {'reference': r['clicks'], 'candidate': c['clicks'],
                       'delta': c['clicks'] - r['clicks']},
            'shapes': {'reference': r['shapes'], 'candidate': c['shapes'],
                       'delta': c['shapes'] - r['shapes']},
            'kinds': {
                k: {'reference': r['kinds'].get(k, 0), 'candidate': c['kinds'].get(k, 0),
                    'delta': c['kinds'].get(k, 0) - r['kinds'].get(k, 0)}
                for k in kinds
            },
            'paths': {'reference': len(r['paths']), 'candidate': len(c['paths'])},
            'missingGroups': sorted(set(r['shapeNames']) - set(c['shapeNames']))[:25],
            'extraGroups': sorted(set(c['shapeNames']) - set(r['shapeNames']))[:25],
        })

    score = 0
    for d in deltas:
        if 'error' in d:
            score += 100
            continue
        score += abs(d['clicks']['delta']) * 3
        score += sum(abs(v['delta']) for v in d['kinds'].values())
        score += abs(d['shapes']['delta']) * 0.2
    return {
        'reference': ref['path'],
        'candidate': cand['path'],
        'score': round(score, 1),
        'totals': {'reference': ref['totals'], 'candidate': cand['totals']},
        'slides': deltas,
    }


def plan_beats(plan: dict) -> list[dict]:
    """Distinct beats per page = the clicks the deck plan will produce."""
    rows = []
    for page in plan.get('pages') or []:
        beats = set()
        for unit in page.get('units') or []:
            if unit.get('beat'):
                beats.add(unit['beat'])
            for event in unit.get('events') or []:
                if event.get('beat'):
                    beats.add(event['beat'])
        for cap in page.get('captions') or []:
            if cap.get('beat'):
                beats.add(cap['beat'])
        rows.append({'page': page.get('id'), 'beats': len(beats)})
    return rows


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--reference', required=True)
    ap.add_argument('--candidate', default='')
    ap.add_argument('--plan', default='', help='deck-plan.json; compare planned clicks before exporting')
    ap.add_argument('--out', default=None)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    if not args.candidate and not args.plan:
        print('error: give --candidate and/or --plan', file=sys.stderr)
        return 2

    try:
        ref = summarize(Path(args.reference))
        cand = summarize(Path(args.candidate)) if args.candidate else None
    except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2

    diff = {}
    if cand:
        diff = compare(ref, cand)
    else:
        diff = {'reference': ref['path'], 'candidate': None, 'totals': {'reference': ref['totals']}, 'slides': []}

    if args.plan:
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8-sig'))
        rows = plan_beats(plan)
        for i, row in enumerate(rows):
            ref_clicks = ref['slides'][i]['clicks'] if i < len(ref['slides']) else None
            row['referenceClicks'] = ref_clicks
            row['delta'] = (row['beats'] - ref_clicks) if ref_clicks is not None else None
        diff['plan'] = rows

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(diff, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if args.json:
        print(json.dumps(diff, ensure_ascii=False, indent=2))
        return 0

    print(f"reference: {diff['reference']}")
    if diff.get('candidate'):
        print(f"candidate: {diff['candidate']}")
        print(f"{'slide':>5} {'clicks':>14} {'shapes':>14}  effect-kind deltas")
        for d in diff['slides']:
            if 'error' in d:
                print(f"{d['slide']:>5}  ERROR {d['error']}")
                continue
            kd = ' '.join(f"{k}{v['delta']:+d}" for k, v in d['kinds'].items() if v['delta'])
            print(f"{d['slide']:>5} {d['clicks']['reference']:>6}->{d['clicks']['candidate']:<6} "
                  f"{d['shapes']['reference']:>6}->{d['shapes']['candidate']:<6}  {kd}")
        print(f"\nscore: {diff['score']} (0 = structurally identical)")
    if diff.get('plan'):
        print(f"\n{'page':<24} {'plan':>5} {'ref':>5} {'delta':>6}")
        for row in diff['plan']:
            print(f"{str(row['page']):<24} {row['beats']:>5} {str(row['referenceClicks']):>5} {str(row['delta']):>6}")
    if args.out:
        print(f'diff: {args.out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
