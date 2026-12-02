# motion-to-pptx

把 [motion-showreel](https://github.com/ConardLi/garden-skills/tree/main/skills/motion-showreel)
做的代码动画，转成 [ppt-master](https://github.com/hugohe3/ppt-master) 原生可编辑、
原生动画的 PPTX。

作者：xhf · https://github.com/Amengclass/

## 它做什么

只做三件事：

1. 从影片项目里提取可机读的场景契约（几何、配色、字幕、时间线事件）；
2. 把契约翻译成 ppt-master 的原生输入（页面 roster、动画单元与 group id 契约、
   `animations.json`）；
3. 导出后做机器验证：结构读回、时序契约（T1）、放映采样数字分析（T2），
   再交给用户实际放映签字（人工门，BLOCKING）。

影片和 PPT 的创作能力分别来自两个上游 skill，完整副本在 `vendor/` 内，原样保留。

## 两种入口

- **先出片，再做 PPT**：按 motion-showreel 的流程出片，确认后自动进入转换。
- **已有影片转 PPT**：直接读取已有 motion-showreel 项目。

## 交付形态

Bundle-only：胶水 + `vendor/motion-showreel` + `vendor/ppt-master` 两个完整树。
不提供 Thin 形态，也不探测外部安装。

## 自检

```bash
node scripts/doctor.mjs
```

检查 vendor 完整性、ppt-master 的 attribution guard、Node/ffmpeg 等运行时依赖。

```bash
node scripts/self-test.mjs
```

在临时目录重放 `examples/minimal` 的 plan → validate → bind，与黄金文件逐字节比对，
并验证"未绑定 unit 必须失败"这条硬规则。

## 一条命令链

以「已有影片转 PPT」为例（`SKILL_DIR` 指本目录）：

```bash
node scripts/inspect_film.mjs <film-project> --out handoff/film-facts.json
node scripts/plan_deck.mjs --scene handoff/scene-spec.json --out handoff/deck-plan.json --target wps
node scripts/validate_handoff.mjs --scene handoff/scene-spec.json --plan handoff/deck-plan.json \
  --facts handoff/film-facts.json --strict
# ... ppt-master authoring: handoff/deck-plan.json -> <ppt-project>/svg_output/*.svg ...
node scripts/scaffold_group_map.mjs --plan handoff/deck-plan.json \
  --svg-dir <ppt-project>/svg_output --out handoff
node scripts/bind_animations.mjs --scene handoff/scene-spec.json --plan handoff/deck-plan.json \
  --maps handoff --out <ppt-project>/animations.json --report handoff/bind-report.json
python scripts/check_structure.py <out.pptx> --animations <ppt-project>/animations.json --plan handoff/deck-plan.json
python scripts/patch_motion_paths.py <out.pptx> --report handoff/bind-report.json
python scripts/check_timing.py --animations <ppt-project>/animations.json \
  --plan handoff/deck-plan.json --scene handoff/scene-spec.json \
  --report handoff/bind-report.json --schedule qa/schedule.json
```

`inspect_film` 与 `plan_deck` 产出的是事实表和骨架；`scene-spec.json` 的语义、
页面拆分和 group id 仍由执行者按 `workflows/` 手工确认——这是两个上游 skill 的
创作判断，胶水层不替它们做决定。

`patch_motion_paths.py` 必须在每次导出之后重跑。

Windows + WPS 上再做放映采样与数字分析（不需要视觉模型）：

```bash
powershell -ExecutionPolicy Bypass -File scripts/verify_play.ps1 `
  -Pptx out\deck.pptx -OutDir qa\sample -Schedule qa/schedule.json
python scripts/analyze_play.py --samples qa/sample/samples.json \
  --plan handoff/deck-plan.json --animations <ppt-project>/animations.json \
  --svg-dir <ppt-project>/svg_output --maps handoff --out qa/motion-report.json
python scripts/make_review.py --plan handoff/deck-plan.json \
  --report qa/motion-report.json --pptx out/deck.pptx \
  --scene handoff/scene-spec.json --out qa/review.md \
  --delivery qa/delivery.json --title "<片子名>"
python scripts/make_repro.py --out handoff/README.md --film <film-project> \
  --project <ppt-project> --pptx out/deck.pptx --scene handoff/scene-spec.json \
  --plan handoff/deck-plan.json --maps handoff
```

`qa/review.md` 是唯一的人工交付文档：保真级别、放映时看得见的差异（来自
`scene-spec.unsupported`）、逐拍对照和签字。差异与复现链不再单独写一份
`report.md`。

T1/T2 都通过后，**仍然不能直接交付**：把 pptx 和 `qa/review.md` 交给用户实际
放映，收到明确的「验收通过」后才打包或进入下一步（`workflows/e-deliver.md`）。

## 许可证

本 skill 为 MIT。两个上游 skill 均为 MIT，全文见 `vendor/LICENSES/`。
