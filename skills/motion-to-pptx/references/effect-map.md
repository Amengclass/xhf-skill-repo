# 动作 → PPT 效果映射

`bind_animations.mjs` 用这张表把 scene-spec 的六个动作翻译成 ppt-master
（即 PowerPoint）的原生效果名。效果名必须存在于
`vendor/ppt-master/scripts/pptx_animation_presets.json`，不要自造。

## 1. 默认映射

| 影片动作 | PPT 效果 | 默认时长 | 说明 |
|---|---|---|---|
| `appear` | `entrance_fade` | 0.20s | 最稳的入场；需要"长出来"用 `entrance_zoom` |
| `disappear` | `exit_fade` | 0.25s | |
| `move` | `path_down` / `path_up` / `path_right` / `path_left` / `path_diagonal_down_right` / `path_diagonal_up_right` | 0.70s | 按 delta 的主方向选；见 §3 |
| `pulse` | `emphasis_grow_shrink`（`size: 108`） | 0.40s | 强调"这一块被访问/命中" |
| `draw` | `entrance_wipe` | 0.50s | 表现"写入/展开"；方向见 §2 |
| `swap` | `exit_fade` + `entrance_fade` | 0.15 + 0.20s | PPT 没有原生 swap，用退场接入场近似 |

`bind_animations.mjs` 允许逐个覆盖：

```bash
node scripts/bind_animations.mjs ... --stagger 0.08 --entrance 0.2 --move 0.7 --exit 0.25
```

## 2. wipe 方向（WPS 与 PowerPoint 相反）

XML 里 `filter="wipe(down)"` 在 PowerPoint 是上→下，在 WPS 是下→上。
`deck.target = "wps"` 时 binder 自动翻转：想要上→下，写 `direction: "up"`。

已验证的方向对照（WPS）：

| 想要 | WPS 里写 |
|---|---|
| 上 → 下 | `up` |
| 下 → 上 | `down` |
| 左 → 右 | `left` |
| 右 → 左 | `right` |

## 3. 路径只有 25% 画布

`path_*` 预设的位移固定为画布宽/高的 25%，对角线是 25%×25%。所以：

- 选方向按 delta 的**主方向**；
- 位移量不接近 25% 时，导出后必须改写精确路径；
- binder 会把这类情况写进 `bind-report.json` 的 `customPaths`：

```json
{"slide": "01_lookup", "group": "req-dot-a", "dx": -0.1357, "dy": 0.0667, "preset": "path_diagonal_down_right"}
```

`dx`/`dy` 是画布宽高的分数，直接喂给后处理脚本：

```bash
python scripts/patch_motion_paths.py out/deck.pptx --report handoff/bind-report.json
```

它把对应 `<p:animMotion>` 改成：

```xml
<p:animMotion path="M 0 0 L -0.1357 0.0667 E" pathEditMode="relative">
```

**每次重新导出后都要重跑**，因为导出会覆盖上一步的修改。

### 没有预设的象限

左下、左上方向没有对应预设（只有 `path_diagonal_down_right` /
`path_diagonal_up_right`）。binder 会退回 `path_left` 并记入 `customPaths`；
后处理写回真实 dx/dy 后，视觉方向就对了。

## 4. 触发器与时长

- 一个 beat = 一个 `on-click`；beat 内的其余效果用 `with-previous` + 小延迟；
- **同一个对象在一个 beat 内的多个效果必须顺排**：出现 → 移动 → 退场是一串动作，
  binder 按前一个效果的时长排下一个（`delay = 前序累计时长`），不要把退场和移动
  一起用全局 stagger 起跑——否则对象会在移动途中被淡出，看起来"走到一半就跳走"。
  deck-plan 里的 `delay` / `duration` 可以覆盖这个自动排程；
- **本拍的 on-click 效果必须排在同一个 beat 的最前面（order 最小）**。ppt-master
  生成 click 组时，会把"排在下一个 on-click 之前"的 `with-previous` 效果归到上一次
  单击里；如果字幕退场的 order 小于本拍的 on-click，它就会和入场挤在同一拍，
  表现为字幕闪一下就没了；
- `with-previous` 的 `delay` 从**本次单击**算起，不与上一效果串行；
- 同一页内按 beat 时间排序，`order` 严格递增；
- 不要用 `after-previous` 表达"等上一个动画播完"——影片的绝对时间轴不搬进 PPT。

## 5. 保真级别

| 级别 | 成立条件 |
|---|---|
| L1 结构/顺序 | 元素、出场顺序、页与 beat 的对应完全一致 |
| L2 路径近似 | 起终点正确，缓动曲线与路径形状用预设近似 |
| L3 逐帧一致 | 只对"淡入/出现/位移/擦除"这类受限词汇成立 |

WebGL、粒子、滤镜、模糊、弹簧、逐帧 morph、视频纹理不在范围内。遇到就写进
`scene-spec.unsupported`，在最终报告里说明，不允许静默改写成别的东西。

## 6. 查有效效果名

```bash
node -e "console.log(require('./vendor/ppt-master/scripts/pptx_animation_presets.json').effects.map(e=>e.key).join('\n'))"
```

ppt-master 的 `animation_config.py validate` 会拒绝未知效果名。
