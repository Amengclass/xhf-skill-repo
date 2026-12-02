#!/usr/bin/env python3
"""
motion-to-pptx · write handoff/README.md (the per-deck replay sheet)

The fidelity narrative lives in qa/review.md; this file only records the exact
commands and artifacts needed to rebuild and re-verify this deck.

Usage:
    python scripts/make_repro.py --out handoff/README.md \
        --film <film-project> --project <ppt-project> --pptx out/deck.pptx \
        --scene handoff/scene-spec.json --plan handoff/deck-plan.json \
        --maps handoff --animations <project>/animations.json \
        --svg-dir <project>/svg_output
"""
from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--film', required=True)
    ap.add_argument('--project', required=True)
    ap.add_argument('--pptx', required=True)
    ap.add_argument('--scene', required=True)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--maps', required=True)
    ap.add_argument('--animations', default='')
    ap.add_argument('--svg-dir', default='')
    ap.add_argument('--schedule', default='qa/schedule.json')
    ap.add_argument('--samples', default='qa/sample/samples.json')
    ap.add_argument('--motion-report', default='qa/motion-report.json')
    ap.add_argument('--review', default='qa/review.md')
    args = ap.parse_args(argv)

    project = Path(args.project)
    animations = args.animations or str(project / 'animations.json')
    svg_dir = args.svg_dir or str(project / 'svg_output')
    created = dt.datetime.now().strftime('%Y-%m-%d %H:%M')

    lines = [
        '# 复现说明',
        '',
        f'生成时间：{created}',
        '',
        '本文件只记录「这份 pptx 是怎么从影片重放出来的」。',
        '放映时会看到哪些与影片的差异、以及人工验收项，见 `qa/review.md`。',
        '',
        '## 产物',
        '',
        '| 路径 | 说明 |',
        '|---|---|',
        f'| `{args.film}` | 影片项目（只读输入） |',
        f'| `{args.scene}` | 场景契约（含 `unsupported`） |',
        f'| `{args.plan}` | 页面与动画单元规划 |',
        f'| `{args.maps}` | unit → 顶层 `<g id>` 的绑定 |',
        f'| `{animations}` | ppt-master 动画配置 |',
        f'| `{svg_dir}` | 逐页 SVG（authoring 产物） |',
        f'| `{args.pptx}` | 最终 PPTX（原生形状 + 原生动画） |',
        f'| `{args.motion_report}` | T2 逐拍数字结果 |',
        f'| `{args.review}` | 人工验收单 |',
        '',
        '## 命令链',
        '',
        '`SKILL_DIR` 指本技能目录。在产物所在工作目录执行。',
        '',
        '```bash',
        '# 1. 交接件自检（含镜头级覆盖审计）',
        f'node "${{SKILL_DIR}}/scripts/validate_handoff.mjs" --scene {args.scene} --plan {args.plan} \\',
        f'  --maps {args.maps} --facts handoff/film-facts.json --strict',
        '',
        '# 2. 动画配置校验（ppt-master 自带）',
        f'python "${{SKILL_DIR}}/vendor/ppt-master/scripts/animation_config.py" validate {project}',
        '',
        '# 3. 导出（authoring 的 SVG 不在此步重做）',
        f'python "${{SKILL_DIR}}/vendor/ppt-master/scripts/svg_to_pptx.py" {project} \\',
        f'  --quick-generate --no-notes -o {args.pptx}',
        '',
        '# 4. 写回精确路径（每次导出后必跑）',
        f'python "${{SKILL_DIR}}/scripts/patch_motion_paths.py" {args.pptx} --report handoff/bind-report.json',
        '',
        '# 5. 结构读回',
        f'python "${{SKILL_DIR}}/scripts/check_structure.py" {args.pptx} \\',
        f'  --animations {animations} --plan {args.plan} --json',
        '',
        '# 6. T1 时序契约 + 采样表',
        f'python "${{SKILL_DIR}}/scripts/check_timing.py" --animations {animations} \\',
        f'  --plan {args.plan} --scene {args.scene} --report handoff/bind-report.json \\',
        f'  --schedule {args.schedule}',
        '',
        '# 7. T2 放映采样（WPS；交付前必须全片跑一次）',
        f'powershell -ExecutionPolicy Bypass -File "${{SKILL_DIR}}/scripts/verify_play.ps1" \\',
        f'  -Pptx {args.pptx} -OutDir qa/sample -Schedule {args.schedule}',
        '',
        '# 8. T2 数字分析',
        f'python "${{SKILL_DIR}}/scripts/analyze_play.py" --samples {args.samples} \\',
        f'  --plan {args.plan} --animations {animations} --svg-dir {svg_dir} \\',
        f'  --maps {args.maps} --out {args.motion_report}',
        '',
        '# 9. 验收单 + 留档',
        f'python "${{SKILL_DIR}}/scripts/make_review.py" --plan {args.plan} \\',
        f'  --report {args.motion_report} --pptx {args.pptx} --scene {args.scene} \\',
        f'  --out {args.review} --delivery qa/delivery.json --title "<片子名>"',
        '```',
        '',
        '## 注意',
        '',
        '- Stage 4 的 SVG 是创作产物，不能由命令重建；改版式要回到 ppt-master 的 authoring。',
        '- `patch_motion_paths.py` 必须在每次导出之后重跑。',
        '- 迭代时可用 `verify_play.ps1 -FromSlide N -ToSlide N` 只重采改动页，',
        '  并用 `analyze_play.py --merge` 保留其他页结论；**交付前仍要全片重采一次**。',
        '- 机器通过不等于交付：`qa/review.md` 需要用户实际放映后签字。',
        '',
    ]

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text('\n'.join(lines), encoding='utf-8')
    print(f'repro: {args.out}')
    return 0


if __name__ == '__main__':
    import sys
    raise SystemExit(main(sys.argv[1:]))
