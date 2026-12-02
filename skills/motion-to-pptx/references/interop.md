# 两边怎么对接

本文件只写"接缝"，不复制两个上游 skill 的规则。规则以它们的正本为准：

- 影片：`vendor/motion-showreel/SKILL.md` 及其 `references/`
- PPT：`vendor/ppt-master/SKILL.md`、`workflows/routing.md` 及其 `references/`

## 概念映射

| 影片（motion-showreel） | PPT（ppt-master） |
|---|---|
| `render(t)` 连续时间轴 | 一次单击一拍的离散动画 |
| 镜头 / 场景 | 页面（SVG 文件） |
| 时间点事件（t=3.2s 出现） | beat（`on-click` 组） |
| 元素（签名形状、文字、线条） | 顶层 `<g id>`（unit） |
| 字幕切换 | 每拍一个字幕 group 的入场/退场 |
| 调色板 / 字体 / 字号 | `scene-spec.style` → ppt-master 的样式锚点 |
| 缓动、弹簧、粒子 | 预设效果近似；无法近似的进 `unsupported` |

## 三段契约

```
场景契约   scene-spec.json   影片里有什么、何时发生（影片坐标）
   │
   ▼  分页 + 单元化
页面契约   deck-plan.json    每页有哪些 unit、每个 unit 叫什么、属于哪一拍
   │
   ▼  authoring 之后核对
绑定记录   group-map.json    unit → 真实顶层 <g id>，contract/inferred/unbound
   │
   ▼
动画配置   animations.json  ppt-master 原生 sidecar
```

schema 在 `contracts/`。`animations.json` 的格式不在本仓库定义，以
`vendor/ppt-master/references/animations.md` 为准。

## 顺序约束

| 顺序 | 产出 | 谁做 |
|---|---|---|
| 1 | `film-facts.json` | `inspect_film.mjs`（只读采集） |
| 2 | `scene-spec.json` | 执行者按影片语义写，`validate_handoff.mjs --scene` 校验 |
| 3 | `deck-plan.json` | `plan_deck.mjs` 出骨架，执行者改分页/角色/静态层 |
| 4 | `svg_output/*.svg` | ppt-master 原生 authoring；unit id 必须落成同名 `<g id>` |
| 5 | `group-map.*.json` | 用 `animation_config.py list-groups` 核对后写 |
| 6 | `animations.json` | `bind_animations.mjs`（beat → 效果，含 `customPaths`） |
| 7 | `*.pptx` | ppt-master 导出 |
| 8 | 精确路径 | `patch_motion_paths.py --report bind-report.json` |
| 9 | 结构/逐拍验证 | `check_structure.py` + `verify_play.ps1` |

任何一步顺序颠倒，都会让绑定退化成"猜"。

## 与 ppt-master 的布局约束

ppt-master 要求顶层 `<g>` 的 `data-pptx-bounds` 两两不相交（1px 容差）。
影片里常见的"块压在槽位上"不满足这个约束。处理方式：

- 静态结构（面板、底板、虚线槽位、静态箭头）写成**根级图元**，不包 `<g>`；
- 只有需要动画的元素保留为顶层 `<g>`；
- 若动画元素之间也重叠，拆分运动单元或调整落点，让其互斥。

这一处理必须记进 group-map 的 `notes`，它是保真报告的一部分。

### 字幕是"同位置叠放"，走 decoration

逐拍字幕天然占用同一块底部区域，彼此 bounds 完全重叠。做法：

- 每句字幕一个顶层 `<g id="cap-<beat>">`，加 `data-pptx-role="decoration"`；
- decoration 组**仍要写 `data-pptx-bounds`**（最终页每个顶层 `<g>` 都必须写），
  但**豁免两两不相交检查**，所以可以叠在同一块底部区域；
- 它同时被 `list-groups` 和自动动画排除，但**可以被 animations.json 显式动画**——
  这正是逐拍字幕需要的：一句入场、下一拍退场。

不要用 `data-pptx-layer` 标记字幕：那是 structured 页面的结构层，**不可动画**。

## 不支持清单（默认）

- WebGL / Canvas 像素级特效、粒子、噪声、滤镜
- 弹簧、惯性、逐帧连续变形
- 视频、GIF、真实的照片级素材
- 依赖字体度量逐帧变化的排版动画

这些在 scene-spec 的 `unsupported` 里逐条列出，并在交付前和用户确认降级方式。
