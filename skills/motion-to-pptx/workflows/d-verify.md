# 导出后验证

输入：`<output.pptx>`、`handoff/animations.json`、`handoff/deck-plan.json`、
`handoff/bind-report.json`、SVG 页面（`project/svg_output/`）。
产出：`qa/motion-report.json`、`qa/sample/` 采样帧、`qa/review.md`。

验证分三层，**机器能判的必须由机器判**，不把找问题的活推给用户：

| 层 | 做什么 | 不需要 |
|---|---|---|
| T1 时序契约 | 纯计算：顺序、重叠、早退、方向 | 渲染、放映、看图 |
| T2 放映采样 | 逐拍定时截图 → 本地转成数字 | 视频、视觉模型、人工看片 |
| 人工门 | 用户实际放映，看观感 | —— |

T1 与 T2 都通过，才算机器验收通过；机器通过 **不等于** 交付，还要过人工门
（`workflows/e-deliver.md`）。

## 1. 结构读回

```bash
python "${SKILL_DIR}/scripts/check_structure.py" <output.pptx> \
  --animations handoff/animations.json \
  --plan handoff/deck-plan.json --json
```

它解析 `ppt/slides/slideN.xml` 的 timing 树，逐页核对：

- `nodeType="clickEffect"` 的数量 = `animations.json` 里该页的 on-click 数；
- 每个动画 group 在页面里存在（按 `cNvPr name`），且效果数与配置一致；
- 传了 `--plan` 时，deck-plan 的每个 unit / caption id 都能在页面里找到同名形状。

退出码非 0 就当成失败：先修 `animations.json` 或 group id，再重新导出。
自定义路径的 dx/dy 由 `patch_motion_paths.py` 写回，这个脚本不判断。

## 2. T1：时序契约

```bash
python "${SKILL_DIR}/scripts/check_timing.py" \
  --animations handoff/animations.json \
  --plan handoff/deck-plan.json \
  --scene handoff/scene-spec.json \
  --report handoff/bind-report.json \
  --schedule qa/schedule.json
```

`--scene` 不能省：它提供 beat 的时间顺序，用来把 click group 对齐到正确的
beat id。缺了它，脚本只做区间检查，并跳过「计划动作是否实现」和方向核对。

纯计算，不开 PPT，秒级完成。它抓的是「过程」错误：

- 一个 click group 里，同一对象的两个效果区间重叠（后一个在前一个结束前开始）；
- 移动还没走完就退场 / 强调 —— 这就是「只到一半然后跳到目的地」的根因；
- 入场晚于移动；
- deck-plan 里计划了动作，但动画里没有对应效果（或种类不对）；
- 移动效果的方向与计划的 from→to 不一致（自定义路径会核对 dx/dy）。

退出码非 0 表示时序契约失败：回到 `bind_animations.mjs` 调 delay/duration，
不要靠人工看片发现。`--schedule` 同时写出 T2 用的逐拍采样表；
**翻页也是一次点击**，所以表里每个幻灯片边界会多一条 `kind: "transition"`。

## 3. T2：逐拍定时采样（WPS）

```bash
powershell -ExecutionPolicy Bypass -File "${SKILL_DIR}/scripts/verify_play.ps1" `
  -Pptx out\deck.pptx -OutDir qa\sample -Schedule qa\schedule.json
```

它打开 WPS、进入放映，按 `schedule.json` 的每一拍：

- `View.Next()` 一次；
- 在这一拍时长的 15%/40%/65%/90%/100% 处各截一张（短拍自动减为 3 张）；
- 记录每张的**实际**毫秒数，写进 `qa/sample/samples.json`；
- 翻页拍只按一次并截一张 `transition-NN.jpg`，不参与分析。

默认整窗口、原始分辨率、JPEG 92：瘦线和小字号在缩放后会丢失颜色核心，
半分辨率会让 T2 误判「没出现」。`-Scale` 只在调试时调小。

已知行为（见 `references/wps-pitfalls.md`）：

- `Next()` 是「下一拍」，不是「下一张」；一页最后一拍之后要再按一次才翻页；
- `PrintWindow` 偶尔会顺带推进一拍，导致帧错位。检查 `samples.json` 里
  最后一拍之后是否出现下一页的元素；错位就重开放映再采一遍；
- WPS 可能在长片中途崩溃（`RPC 服务器不可用 0x800706BA`）。`samples.json`
  现在每完成一拍就落盘，已采部分不会丢；分页重采（`-FromSlide N -ToSlide N`）
  并用 `--merge` 串起报告即可。最终报告必须让 `scope.slides` 覆盖全部页面；
- 采样本身有 50–150 ms 开销，分析器用的是实际毫秒数，不用计划值。

## 4. T2 分析：数字，不是看图

```bash
python "${SKILL_DIR}/scripts/analyze_play.py" \
  --samples qa/sample/samples.json \
  --plan handoff/deck-plan.json \
  --animations handoff/animations.json \
  --svg-dir project/svg_output \
  --maps handoff \
  --out qa/motion-report.json
```

它不调用任何视觉模型，也不把图片交给模型。对每个移动对象：

1. 从窗口截图里找幻灯片矩形（黑边检测），把 SVG 坐标映射到屏幕；
2. 用该 group 的主填充色做掩膜，取连通块质心（细线/文字回退为质心）；
3. 把质心投影到计划的移动向量上，得到 0–100% 的进度；
4. 对照 `animations.json` 的 delay/duration 判定：

位置只在移动窗口内判定（`p0` 到 `p1 + 0.2s`，留截图延迟）。移动结束后的
`exit_fade` 或同色新对象不参与进度判定，否则会把正常退场误报成
`stuck` / `backwards`；退场本身由 `early-exit`（移动结束前消失）负责。

同一颜色在走廊里可能有多个连通块（红色虚线、刻度、同色标签）。选块用裁剪图的
局部坐标做连续性，并且「形状级优先」：存在接近期望面积的连通块时，排除面积
不足期望 25% 的碎块，避免红色虚线小段把移动对象带偏。

| 标记 | 含义 | 级别 |
|---|---|---|
| `stuck` | 移动结束时进度 < 75% | FAIL |
| `backwards` | 进度回退 > 20% | FAIL |
| `early-exit` | 移动结束前对象消失 | FAIL |
| `never-found` / `never-appeared` | 该出现/该移动时找不到对象 | FAIL |
| `jump` | 明显领先线性进度 > 45% | WARN |
| `overshoot` | 终点 > 130% | WARN |
| `late-start` | 移动中段仍未起步 | WARN |
| `low-contrast` | 全是近白色，无法按颜色追踪 | 跳过判定 |

输出同时包含 JSON 与一行一拍的可读摘要，例如：

```text
01_lookup beat 6 [FAIL]
  move-put-0 (move): 273ms:0.03 650ms:0.19 1055ms:0.44 1445ms:0.57
    - at 1445ms the object had covered only 57% of the planned move
```

非多模态模型只读这段文本和 `motion-report.json` 就能定位问题拍、对象、进度，
不需要看图。图片只留给人工验收。

退出码：0 = 无 FAIL；1 = 有 FAIL。

### 只重采改动页（迭代用）

改一页就重采全片很浪费：每轮要 40–80 秒。定位到某一页后可以只采这一页：

```bash
powershell -ExecutionPolicy Bypass -File "${SKILL_DIR}/scripts/verify_play.ps1" `
  -Pptx out\deck.pptx -OutDir qa\sample -Schedule qa\schedule.json `
  -FromSlide 2 -ToSlide 2
python "${SKILL_DIR}/scripts/analyze_play.py" \
  --samples qa\sample\samples.json --plan handoff/deck-plan.json \
  --animations handoff/animations.json --svg-dir project/svg_output \
  --maps handoff --out qa\motion-report.json --merge qa\motion-report.json
```

- `-FromSlide N`（1 起）用 `View.GotoSlide(N)` 直接跳到该页，只对指定页截图；
  `-FromBeat M` 再按拍内时长等完前面的拍，`-ToSlide` 限定结束页。
  GotoSlide 不可用时回退为「逐拍等待」而不是快速连点——动画进行中的点击会被
  当前动画吃掉，连点会少走拍。
- 图像与 `samples.json` 的编号仍用全片 schedule 的条目号，不会和旧帧混淆。
- `--merge` 用上一次报告补齐本次没采的页；输出里的 `scope.merged` 会标出来。
- **交付前必须再跑一次全片 T2**（不带 `-FromSlide`、不带 `--merge`），
  用全量结果替换局部结论；`review.md` 也会提示这一点。

## 5. 与参考 deck 对比（用户给了标准交付物时）

T1/T2 只证明「按自己的计划演对了」，不证明「和用户认可的那版一样」。有参考 PPT
时，先对齐结构再交付：

```bash
# 还没导出时，先对拍数（plan vs 参考的每页 clicks）
python "${SKILL_DIR}/scripts/compare_deck.py" \
  --reference <reference.pptx> --plan handoff/deck-plan.json

# 导出后对结构（clicks / effect kinds / shapes / paths）
python "${SKILL_DIR}/scripts/compare_deck.py" \
  --reference <reference.pptx> --candidate out/deck.pptx \
  --out qa/deck-diff.json
```

`score` 到 0 表示结构一致；重点看：

- 每页 clicks：多 → 过度拆拍；少 → 压扁了动作；
- `emph` 差值：参考不用 emphasis 时，别拿 pulse 替代退场/入场；
- `exit` 差值：移动副本落地后应按参考退场；
- shapes 差值：合并页上为绕 bounds 多画/少画的元素。

差异是**参考标准**，不是建议。用户说「做到和这版一模一样」时，先把 score 压到
接近 0，再请人验收；不要在 diff 还很大的时候让用户去看。

## 6. 生成人工验收单与留档

```bash
python "${SKILL_DIR}/scripts/make_review.py" \
  --plan handoff/deck-plan.json --report qa/motion-report.json \
  --pptx out/deck.pptx --scene handoff/scene-spec.json \
  --out qa/review.md --title "<片子名>" \
  --delivery qa/delivery.json --film <film-project>
```

`review.md` 是唯一的人工交付文档，包含：

- 机器结论与验证范围；
- **保真级别**（L1/L2/L3）一行；
- **放映时会看到的差异**：直接从 `scene-spec.unsupported` 渲染，放在签字表前面；
- 每一拍「应该发生什么 / 机器测到什么 / 结论」；
- 人工确认项与签字栏。

`delivery.json` 记录 deck SHA-256、skill 版本、影片路径、页数/拍数、验证摘要，
用于留档和回溯。不再单独写 `report.md`：差异进验收单，复现链进下一步的
`handoff/README.md`。

## 7. 写复现说明

```bash
python "${SKILL_DIR}/scripts/make_repro.py" \
  --out handoff/README.md --film <film-project> --project <ppt-project> \
  --pptx out/deck.pptx --scene handoff/scene-spec.json \
  --plan handoff/deck-plan.json --maps handoff
```

它把这份 deck 的实际命令链写进 `handoff/README.md`（含全片重采与局部重采的
区别），随交接件一起归档。**它不是可选项**：机器 PASS 后必须把 pptx +
`review.md` 交给用户实际放映，并按 `workflows/e-deliver.md` 的 BLOCKING 门处理。

## 8. 失败处理

| T1/T2 报什么 | 改哪里 |
|---|---|
| 同对象效果重叠、早退 | `deck-plan` 的 `delay`/`duration`，或 binder 的 `--move`/`--exit` |
| 方向不符 | `scene-spec` 的 `from`/`to`，或 `effectsFor` 的方向映射 |
| 计划动作缺失 | group-map 绑定 / `action` 拼写 / SVG 顶层 `g id` |
| `stuck` 且 T1 通过 | 导出后路径被截断：检查 `patch_motion_paths.py` 的 dx/dy 是否写对 |
| `never-appeared` | 该 group 没有对应顶层 `<g id>`，或填充色与 SVG 不一致 |
| 采样错位 | 重开放映再采；确认 schedule 里包含翻页拍 |

修完必须重跑 T1 和 T2，再重新生成 `review.md`。不允许「只改 PPT 不重跑」。
