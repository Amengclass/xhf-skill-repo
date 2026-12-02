# 入口 A · 先出片，再做 PPT

适用：用户要一支动画，并且要配套的 PPT（讲解片、课件、汇报片）。

## 前置

- `node scripts/doctor.mjs` 通过。
- 用户目标里同时包含「影片」和「PPT」；只有影片时不要走本入口，直接用 motion-showreel。

## Stage 1 · 出片（完全交给 motion-showreel）

1. 读取 `${SKILL_DIR}/vendor/motion-showreel/SKILL.md`，按它自己的路由与流程执行。
2. **不合并、不跳过它的确认节点**：需求确认、风格帧、工作区预览、导出确认。
   本 skill 不替用户回答这些 gate。
3. 在它的需求确认阶段，把 PPT 侧的三条约束同步进去（只作为约束，不改变影片风格）：
   - 播放器：WPS 还是 PowerPoint（影响后续 wipe 方向与路径后处理）；
   - 是否保留逐拍字幕（有字幕才能生成逐拍 PPT 文案）；
   - PPT 画幅（默认 1280×720，与影片同比例时映射最省事）。
4. 出片完成后记录：
   - 影片项目绝对路径；
   - `entry`（通常是 `index.html`）、`timeline`（通常是 `timeline.js`）；
   - `out/final.mp4` 是否存在（只用于确认影片已完成，不参与转换）。

## Stage 2 · 进入转换

按 [`b-handoff.md`](b-handoff.md) 执行，输入为影片项目路径。

## 不要做的事

- 不要为了"方便转 PPT"去改影片的 `render(t)`、时间轴或风格；
- 不要跳过 motion-showreel 的预览确认，直接拿半成品转 PPT；
- 不要在 Stage 1 就把 PPT 页面画出来——页面来自 Stage 3 的 deck-plan。
