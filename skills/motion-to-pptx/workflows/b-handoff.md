# 影片 → 交接件

适用：入口 A 的 Stage 2，或入口 B（已有 motion-showreel 项目）。

输入：影片项目绝对路径。
产出：`handoff/scene-spec.json`、`handoff/deck-plan.json`。

## 1. 找真相来源（只读）

先跑事实采集，把能读的都读出来，避免手工翻源码：

```bash
node "${SKILL_DIR}/scripts/inspect_film.mjs" <film-project> \
  --out <workdir>/handoff/film-facts.json
```

它读取 `build.sh`（FPS / SIZE）、`timeline.js`（SHOTS / HOLDS / DROPS / BPM / DUR）、
`index.html`（调色板、字体栈）和 `brief.md`（Reel Read 的风格与禁止清单），
输出事实表 + 警告。它只读、不渲染、不往影片目录写东西。

其余仍要人工确认的：

| 需要什么 | 去哪里找 |
|---|---|
| 画布、fps、时长 | `timeline.js` 的 `FPS` / `DUR` / `SIZE`，或 `index.html` 顶部常量 |
| 时间轴事件 | `timeline.js` 的 `SHOTS`、`HOLDS`、`DROPS`，或单文件影片里的时间常量对象（如 `const T = {...}`） |
| 字幕 | `CAPTIONS` 数组，或 `caption(t)` 函数里的时间—文案表 |
| 配色 | `PAL` / `PALETTE` 对象 |
| 字体与字号 | 页面 CSS、`fonts/`、`text()` 调用的 size |
| 几何常量 | `NODES` / `SERVICE` / `BAND` / `BW` / `BH` / `GAP` 之类 |

只读源码与已生成产物，**不要执行影片代码去"猜"**。遇到无法从源码确定的值，
写进 `unsupported` 或直接问用户，不要编。

## 2. 写 `scene-spec.json`

严格按 [`contracts/scene-spec.schema.json`](../contracts/scene-spec.schema.json)。

要点：

- `canvas`：影片原始画布，不是 PPT 画布。
- `style`：只收语义色 / 字体栈 / 字号，不收元素级样式（圆角、描边宽度留给 ppt-master）。
- `geometry`：保留影片坐标原值，Stage 3 才做缩放。
- `scenes`：按叙事段落切，边界取时间；**一个场景不等于一页**。每个场景写
  `stage`：同一个持续存在的画布/对象组用同一个 stage id（例如
  `lookup / put / miss / get` 都在 `node-stage` 上）。相邻且 stage 相同的场景
  会合并成一页；缺少 stage 时才会退化成「一场景一页」。
- `beats`：**每个"观众看得见的先后变化"一条**，同一时刻的多个元素变化合并成一个 beat。
  代表的是状态变化序列，不是逐帧。
  - 重复/错峰动作必须拆开：4 个副本的 put、4 个副本的 get、逐格扫描、逐个出现的
    环/点，各给一拍。不要把一个 5 秒以上的镜头压成 1 个 beat——那会让所有副本在
    同一拍里几乎同时动，和影片的节奏不一样。
  - 但**快速连发**（相邻变化 < 0.35s，例如 4 个扫描标记每 0.22s 一个）属于同一拍：
    合成一个 beat，在 beat 内用 `delay` 错峰。观众不可能一秒点四次；
    `validate_handoff --strict` 会把这种连发判为错误。
  - 移动副本落地后要退场：给同一 target 加 `disappear` beat（或 event），
    否则副本会堆在终点；审计会提示「move target never disappears」。
  - 判断标准：如果观众需要"看完一个再看下一个"，就是多拍；如果本来就是同时
    发生或快速连发，就是同一拍。
  - 用户给了参考 PPT（标准交付物）时，**以它的每页点击数/效果类型为准**：
    先用 `compare_deck.py --plan` 对齐拍数，再 authoring。
  - `start`/`end` 用影片时间；`duration` 在 deck-plan 里按这一段影片时长设置。
- `caption`：该 beat 期间底部的字幕原文。
- `unsupported`：WebGL、粒子、滤镜、弹簧、视频、真实物理，以及无法用矢量形状表达的对象。
  非空时必须让用户确认接受降级。

自检：每个 beat 都带 `start`/`end`；`move` 必须带 `from`/`to`；`scene` 引用存在。

## 3. 写 `deck-plan.json`

先让脚本出一版骨架（一场景一页、一个动画目标一个 unit、字幕与后续动作都带上），
再人工调整：

```bash
node "${SKILL_DIR}/scripts/plan_deck.mjs" \
  --scene handoff/scene-spec.json --out handoff/deck-plan.json \
  --target wps --width 1280 --height 720
```

骨架会按 stage 分组生成 `NN_<stage>` 页 id、`u-<target>` unit id，并把同一目标在
后续 beat 的 move/pulse/disappear 写进 `units[].events`。相邻场景共享 stage 时
自动合并；没有 stage 才是一场景一页。骨架不知道的事情，必须人工补：

- 页拆分：同一 stage 单页 beat 过多（>8）时按叙事节点拆，别把整幕塞进一页；
  不同 stage 不要合并，否则对象生命周期和静态层都会互相干扰；
- `staticLayers`：面板/底板/虚线槽位/静态箭头，这些在影片里没有 beat；
- `role`：脚本按名字猜的，按页面实际角色改；
- `overlap`：与静态层或其他 unit 重叠的地方写清处理方式；
- `staticAtStart`：页面打开就应该在场的元素设为 `true`；
- `delay` / `duration`：同一拍里，如果 B 要等 A 的移动结束再出现，给 B 写
  `delay`。binder 会自动按效果时长顺排**同一个对象**的 出现→移动→退场，
  但不会替你决定不同对象之间的先后；写了会切到前一个效果的 `delay`，binder 会告警。

严格按 [`contracts/deck-plan.schema.json`](../contracts/deck-plan.schema.json)。

- **分页**：默认**一个 stage 一页**，不是一场景一页。相邻场景共享 stage 时合并，
  让跨场景存在的对象继续活着；只有单页超过约 8 个 beat 时，才在 stage 内按叙事
  节点拆成 `-a/-b`。同一 stage 被拆到多页会被 `validate_handoff` 警告（strict 下失败）。
- **画布**：默认 1280×720；`canvasScale = deck.width / film.width`。
- **units**：需要入场/移动/退场/切换的元素。`id` 全篇唯一，建议带页面前缀
  （`u-req-a`、`u-block-a0`）。这个 id 之后就是 ppt-master 的顶层 `<g id>`，**不可再改名**。
- **staticLayers**：面板、底板、虚线槽位、静态箭头。它们不需要动画。
- **captions**：逐拍字幕，每句一个 unit 级的独立分组（绑定阶段使用）。
- **overlap**：标出与其它单元或静态层重叠的位置与原因，供 Stage 4 处理
  （ppt-master 要求顶层模块 bounds 两两不相交）。

## 4. 自检

```bash
node "${SKILL_DIR}/scripts/validate_handoff.mjs" \
  --scene handoff/scene-spec.json --plan handoff/deck-plan.json \
  --facts handoff/film-facts.json --strict
```

`--facts` 会按影片自己的镜头表做覆盖审计：每个镜头都必须有 beat；5 秒以上的
镜头少于 3 拍会直接失败（提示被压扁的重复动作）。输出里的 shot 表列出每个
镜头对应几拍，先看这张表再往下做。

另外人工确认：

- 每个 beat 至少被一个 unit 或 caption 引用；
- 每个 unit 的 `beat` 在 scene-spec 中存在；
- 没有 unit 同时出现在两页；
- `unsupported` 已向用户披露；
- 页面 id 与将来 SVG 文件名主干一致（`01_lookup` → `01_lookup.svg`）。

## 5. 交接给 Stage 4

把 `handoff/` 放到 ppt-master 项目内（或与项目同级），在 Stage 4 的页面 brief 里引用。
不要修改 scene-spec / deck-plan 的语义；需要改就回到本阶段改，保证可追溯。
