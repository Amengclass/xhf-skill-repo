# 交接件 → ppt-master 页面与动画

输入：`handoff/deck-plan.json`、`handoff/scene-spec.json`。
产出：`svg_output/*.svg`、`handoff/group-map.json`、`animations.json`。

## 1. 载入 ppt-master 的原生路由

读取 `${SKILL_DIR}/vendor/ppt-master/SKILL.md`，按它的 `workflows/routing.md` 选择
Generate PPTX。本流程默认走 **Quick Generate**（无 Strategist、无模板确认），
除非用户明确要求模板或默认策略。

不要绕开它的 gate；不要从 Image-to-PPTX 进入（影片不是截图源）。

## 2. 建项目

```bash
python "${SKILL_DIR}/vendor/ppt-master/scripts/project_manager.py" init <project_name>
```

项目建在用户指定位置，不建在 vendor 内。Windows 上若 `python` 不可用，用 `python3`
或 doctor 报告的 `MTP_PYTHON`。

## 3. 写页面 brief

在项目的 `handoff/page-briefs/<page-id>.md` 写：

- 页面任务与标题；
- 逐拍字幕时间线（来自 deck-plan 的 captions）；
- 静态层清单（来自 staticLayers）；
- **动画单元表**：`unit id`（= 顶层 `<g id>`）、角色、文案、入场拍；
- 与 scene-spec 的对应关系（场景 id / beat id），供最终报告使用。

## 4. authoring（ppt-master 负责画面）

按 ppt-master 的 SVG 契约手写页面。额外只有三条来自交接件的约束：

1. **id 契约**：deck-plan 里的每个 unit 必须成为同名顶层 `<g id="<unit-id>">`，
   不改名、不合并、不嵌套。
2. **bounds 不相交**：ppt-master 要求顶层模块 bounds 两两不相交。
   块与槽位这种天然重叠的结构，把静态层写成**根级图元**（不是顶层 `<g>`），
   只把需要动画的元素保留为顶层 `<g>`；在 group-map 的 `notes` 里记录这一处理。
3. **样式锚点**：颜色、字体、字号从 `scene-spec.style` 取，交给 ppt-master 决定
   具体排版与版式；不要另起一套风格，也不要把影片的像素级坐标硬搬。

其余（构图、层级、留白、预设形状、文本换行）全部由 ppt-master 决定。

## 5. 校验

```bash
python "${SKILL_DIR}/vendor/ppt-master/scripts/svg_quality_checker.py" <project> \
  --quick-generate --canonical-authoring --stage final --json
```

错误必须修到 0；警告按 ppt-master 的裁定处理。修在页面层，不要改 checker。

## 6. 绑定动画

### 6.1 拿到真实存在的顶层 group

```bash
python "${SKILL_DIR}/vendor/ppt-master/scripts/animation_config.py" list-groups <project>
```

### 6.2 每个页面写一份 `group-map.<page-id>.json`

先让脚本按 id 契约生成，再人工复核：

```bash
node "${SKILL_DIR}/scripts/scaffold_group_map.mjs" \
  --plan handoff/deck-plan.json --svg-dir <project>/svg_output --out handoff
```

带 `--svg-dir` 时它会读每页顶层 `<g id>`：id 缺失就写进 `unbound` 并以 1 退出，
这是唯一正确的"停下"信号。不带时全部按 contract 绑定，适合 SVG 还没写完时先占位。

格式见 [`contracts/group-map.schema.json`](../contracts/group-map.schema.json)。
文件放在 `handoff/` 下，文件名以 `group-map` 开头就会被自动加载。手写时注意：

- `contract`：unit id 与 group id 完全一致；
- `inferred`：按 role + text + 文档顺序匹配，必须写 `reason`；
- captions 的 id 也要绑（它就是字幕分组）；
- `unbound` 非空 → **停下**，回到第 4 步修 id 或 brief，不得静默丢动画。

### 6.3 生成 `animations.json`

```bash
node "${SKILL_DIR}/scripts/bind_animations.mjs" \
  --scene handoff/scene-spec.json \
  --plan  handoff/deck-plan.json \
  --maps  handoff \
  --out   <project>/animations.json \
  --report handoff/bind-report.json
```

binder 保证：

- 一个 beat = 一个 `on-click`；beat 内其余效果用 `with-previous` + 小延迟；
- 同一页内 `order` 严格递增，按 beat 时间排序；
- 字幕旧句在新句那一拍退场，新句随后入场；连续相同的文案不重复动画；
- `move` 按 delta 主方向选预设路径；位移不接近画布 25% 时记入
  `bind-report.json` 的 `customPaths`；
- wipe 方向按 `deck.target` 自动翻转（WPS 与 PowerPoint 相反）。

**不要把「多拍」压成「一拍内 delay」**：4 个副本的 put/get、逐格扫描、逐个出现的
环，都是观众要一拍一拍看的变化。如果一个 5 秒以上的镜头在 deck-plan 里只有
1 拍，先回 Stage 2 拆 beat，而不是给同一拍的多个对象加 delay——后者会让所有
副本几乎同时动，节奏和影片不一致，`validate_handoff --facts --strict` 也会拦住。

每拍的 `duration` 按影片这一段的时间来定（通常 0.8–1.6s），不要全靠 binder 的
默认值；`delay`/`duration` 写在 unit 或 event 上，会覆盖默认。

动作到效果的完整映射见 [`references/effect-map.md`](../references/effect-map.md)。

### 6.4 校验

```bash
python "${SKILL_DIR}/vendor/ppt-master/scripts/animation_config.py" validate <project>
```

### 6.5 导出后修正精确路径

预设路径只有画布 25% 的位移。导出后跑：

```bash
python "${SKILL_DIR}/scripts/patch_motion_paths.py" <output.pptx> \
  --report handoff/bind-report.json
```

它把 `customPaths` 里的每个目标改写成
`<p:animMotion path="M 0 0 L dx dy E" pathEditMode="relative">`。
**每次重新导出后都要重跑**，否则修改会被覆盖。

## 7. 导出

```bash
python "${SKILL_DIR}/vendor/ppt-master/scripts/svg_to_pptx.py" <project> \
  --quick-generate --no-notes -o <output.pptx>
```

需要演讲者备注时改用 `--with-notes`，并按 ppt-master 的 notes 流程准备
`notes/total.md` 再 split。

导出后进入 [`d-verify.md`](d-verify.md)。
