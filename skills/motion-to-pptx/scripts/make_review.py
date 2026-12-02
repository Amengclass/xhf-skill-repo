#!/usr/bin/env python3
"""
motion-to-pptx · build the human acceptance sheet

Turns deck-plan + motion-report into qa/review.md: what each click should do,
what the machine measured, and the short list a human must confirm by actually
playing the deck. The sheet is the hand-off artifact for the BLOCKING human
gate; machine PASS is not delivery.

Usage:
    python scripts/make_review.py --plan handoff/deck-plan.json \
        --report qa/motion-report.json --pptx out/deck.pptx \
        --out qa/review.md [--title "…"]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8-sig'))


def describe(page: dict, beat_id: str) -> list[str]:
    """Human words for one beat: who enters, who moves, who leaves."""
    lines = []
    for unit in page.get('units') or []:
        if unit.get('beat') == beat_id and not unit.get('staticAtStart'):
            action = unit.get('action') or 'appear'
            label = {'appear': '入场', 'draw': '描绘出现', 'swap': '替换'}.get(action, action)
            lines.append(f"{unit['id']} {label}")
        for event in unit.get('events') or []:
            if event.get('beat') != beat_id:
                continue
            action = event.get('action')
            if action == 'move' and isinstance(event.get('from'), list) and isinstance(event.get('to'), list):
                dx = event['to'][0] - event['from'][0]
                dy = event['to'][1] - event['from'][1]
                lines.append(f"{unit['id']} 移动 ({dx:+.0f},{dy:+.0f})")
            else:
                label = {'disappear': '退场', 'pulse': '强调', 'appear': '入场'}.get(action, action or '')
                lines.append(f"{unit['id']} {label}")
    for cap in page.get('captions') or []:
        if cap.get('beat') == beat_id:
            text = (cap.get('text') or '').strip().replace('\n', ' ')
            if text:
                lines.append(f"字幕「{text[:28]}{'…' if len(text) > 28 else ''}」")
    return lines or ['（无可见变化）']


def progress_cell(check: dict) -> str:
    pts = [s for s in check.get('samples') or [] if s.get('state') == 'found' and 'progress' in s]
    if not pts:
        return '—'
    return ' → '.join(f"{p['progress'] * 100:.0f}%" for p in pts)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', required=True)
    ap.add_argument('--report', required=True)
    ap.add_argument('--pptx', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--title', default='')
    ap.add_argument('--scene', default='', help='scene-spec.json; its unsupported list becomes the visible-differences section')
    ap.add_argument('--film', default='', help='film project path, for delivery.json')
    ap.add_argument('--fidelity', default='L1 结构/顺序达成；L2 路径与效果用 PPT 预设近似；L3 逐帧一致不支持')
    ap.add_argument('--fonts', default='')
    ap.add_argument('--delivery', default='', help='write delivery.json here')
    args = ap.parse_args(argv)

    try:
        plan = load(Path(args.plan))
        report = load(Path(args.report))
        scene = load(Path(args.scene)) if args.scene else None
    except (OSError, json.JSONDecodeError) as exc:
        print(f'error: {exc}')
        return 2

    pages = {p['id']: p for p in plan.get('pages') or []}
    summary = report.get('summary') or {}
    beats = report.get('beats') or []
    unsupported = (scene or {}).get('unsupported') or []
    title = args.title or Path(args.pptx).stem or 'motion-to-pptx deck'
    now = dt.datetime.now().strftime('%Y-%m-%d %H:%M')

    out: list[str] = []
    out.append(f'# 放映验收单 · {title}')
    out.append('')
    out.append(f'- 生成时间：{now}')
    if args.pptx:
        out.append(f'- 放映文件：`{Path(args.pptx).name}`')
    out.append(f"- 机器验收：**{'PASS' if report.get('ok') else 'FAIL'}** — "
               f"{summary.get('beats', len(beats))} 拍，"
               f"{summary.get('PASS', 0)} 通过 / {summary.get('WARN', 0)} 警告 / "
               f"{summary.get('FAIL', 0)} 失败 / {summary.get('SKIP', 0)} 未检")
    out.append(f'- 保真级别：{args.fidelity}')
    if args.fonts:
        out.append(f'- 放映字体：{args.fonts}（换机器需装同字体，否则回退）')
    out.append('- 复现与留档：`handoff/README.md`（命令链）、`qa/delivery.json`（哈希与版本）')
    scope = report.get('scope') or {}
    if scope.get('partial'):
        sampled = '、'.join(scope.get('sampledNow') or [])
        kept = len(beats) - len([b for b in beats if b.get('slide') in (scope.get('sampledNow') or [])])
        out.append(f"- 本轮验证范围：只重采了 {sampled}；其余 {kept} 拍沿用上一次结果"
                   if scope.get('merged') else f"- 本轮验证范围：只采了 {sampled}（局部验证）")
        out.append('')
        out.append('> 注意：这是局部重采。交付前必须再跑一次全片 T2（不带 --FromSlide），')
        out.append('> 用全量结果替换本表中的局部结论。')
    out.append('')
    out.append('> 机器验收通过 **不等于** 可以交付。请按下面的步骤实际放映，')
    out.append('> 并在最后一节签字；没有明确回复「验收通过」之前，不得打包或进入下一步。')
    out.append('')

    out.append('## 放映时会看到的差异（设计取舍，不是 bug）')
    out.append('')
    if scene is None:
        out.append('未提供 scene-spec，无法列出差异；请把本次生成的 scene-spec 一起交付。')
    elif unsupported:
        for item in unsupported:
            out.append(f'- {item}')
        out.append('')
        out.append(f'以上是影片里有、PPT 版没有做到逐帧等价的表达（共 {len(unsupported)} 条，'
                   f'完整原文见 `handoff/scene-spec.json` 的 `unsupported`）。')
    else:
        out.append('无已知差异。')
    out.append('')

    out.append('## 怎么放')
    out.append('')
    out.append('1. 用 WPS / PowerPoint 打开上面的 pptx，从第 1 页开始放映。')
    out.append('2. 每单击一次 = 前进一拍；一页的最后一拍再单击会翻到下一页。')
    out.append('3. 对照下表逐页看：这一拍应该发生的事，和实际看到的是否一致。')
    out.append('4. 时长以动画本身为准（PPT 可以在放映时调快慢），这里只对顺序、')
    out.append('   方向、终点、出现/消失和「一拍一步」负责。')
    out.append('')

    if report.get('issues'):
        out.append('## 机器发现的问题')
        out.append('')
        for issue in report['issues']:
            out.append(f'- {issue}')
        out.append('')
        out.append('这些问题必须在人工验收前修掉并重跑 T1/T2；否则不要交给用户签字。')
        out.append('')
    else:
        out.append('## 机器发现的问题')
        out.append('')
        out.append('无。机器没有检测到卡住、跳变、提前退场或方向错误。')
        out.append('')

    out.append('## 逐拍对照')
    out.append('')
    out.append('| # | 页 | 拍 | 应该发生 | 机器测量 | 结论 |')
    out.append('|---|---|---|---|---|---|')
    for beat in beats:
        page = pages.get(beat['slide']) or {}
        expected = '；'.join(describe(page, beat['beat']))
        measured = []
        for check in beat.get('checks') or []:
            if check.get('kind') == 'move':
                measured.append(f"{check['unit']}: {progress_cell(check)}")
        cell = '<br>'.join(measured) if measured else '—'
        verdict = beat.get('verdict') or 'SKIP'
        mark = {'PASS': '✅', 'WARN': '⚠️', 'FAIL': '❌', 'SKIP': '·'}.get(verdict, verdict)
        out.append(f"| {beat['index']} | {beat['slide']} | {beat['beat']} | {expected} | {cell} | {mark} {verdict} |")
    out.append('')

    out.append('## 只看这几拍也够（人工重点）')
    out.append('')
    focus = [b for b in beats if b.get('verdict') in ('WARN', 'FAIL')]
    moves = [b for b in beats if any(c.get('kind') == 'move' for c in b.get('checks') or [])]
    for b in (focus + moves)[:8]:
        if b in focus:
            out.append(f"- **第 {b['index']} 拍（{b['slide']}）**：机器判 {b['verdict']}，请重点看。")
    if not focus:
        out.append('- 没有失败拍；按上表抽查每一页的第一拍和所有移动拍即可。')
    out.append('')

    out.append('## 必须由人确认的三件事')
    out.append('')
    out.append('- [ ] **一拍一步**：每次单击只推进一个叙事动作，没有一次跳两步或漏拍。')
    out.append('- [ ] **移动完整**：移动对象从起点连续走到终点，中途没有停住、跳变或提前消失。')
    out.append('- [ ] **字幕对拍**：字幕在对应拍出现，并在下一条该出现时退场；没有被工具栏挡住。')
    out.append('')

    out.append('## 验收结论（人工填写）')
    out.append('')
    out.append('- [ ] 验收通过')
    out.append('- [ ] 不通过 —— 问题拍号：______  现象：______________________')
    out.append('')
    out.append('不通过时：把拍号和现象带回开发会话 → 修改 deck-plan / SVG / 动画 →')
    out.append('重跑 T1（check_timing）和 T2（verify_play + analyze_play）→ 重新生成本表。')
    out.append('')

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text('\n'.join(out) + '\n', encoding='utf-8')
    print(f'review: {args.out}')

    if args.delivery:
        import hashlib

        pptx_path = Path(args.pptx).resolve() if args.pptx else None
        digest = None
        size = None
        if pptx_path and pptx_path.is_file():
            data = pptx_path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            size = len(data)
        skill_manifest = Path(__file__).resolve().parent.parent / 'manifest.json'
        skill_version = None
        if skill_manifest.is_file():
            try:
                skill_version = json.loads(skill_manifest.read_text(encoding='utf-8')).get('version')
            except json.JSONDecodeError:
                pass
        delivery = {
            'generatedAt': dt.datetime.now().astimezone().isoformat(timespec='seconds'),
            'skill': {'name': 'motion-to-pptx', 'version': skill_version},
            'pptx': {
                'path': str(pptx_path) if pptx_path else None,
                'sha256': digest,
                'bytes': size,
            },
            'film': {'project': args.film or ((scene or {}).get('source') or {}).get('project')},
            'deck': {
                'pages': len(plan.get('pages') or []),
                'beats': len(beats),
                'fidelity': args.fidelity,
            },
            'differences': unsupported,
            'verification': {
                'ok': report.get('ok'),
                'summary': summary,
                'scope': report.get('scope'),
            },
            'artifacts': {
                'review': str(Path(args.out).resolve()),
                'motionReport': str(Path(args.report).resolve()),
                'sceneSpec': str(Path(args.scene).resolve()) if args.scene else None,
                'deckPlan': str(Path(args.plan).resolve()),
            },
        }
        Path(args.delivery).parent.mkdir(parents=True, exist_ok=True)
        Path(args.delivery).write_text(
            json.dumps(delivery, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'delivery: {args.delivery}')

    if report.get('issues'):
        print(f"machine issues: {len(report['issues'])} (see the sheet)")
    return 0


if __name__ == '__main__':
    raise SystemExit(main(__import__('sys').argv[1:]))
