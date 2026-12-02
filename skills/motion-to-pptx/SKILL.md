---
name: motion-to-pptx
description: >
  把 motion-showreel 做的代码动画（HTML/MP4）转成 ppt-master 原生可编辑的 PPTX
  （原生形状 + 原生动画，不是截图、不是视频）。内置两个上游 skill 的完整副本，
  把影片的连续时间轴重排为「一拍一击」的 PPT 动画，并保留原片的视觉语言。
  两种入口：从主题先出片再做 PPT，或把已有 motion-showreel 项目转成 PPT。
metadata:
  author: "xhf"
  author_url: "https://github.com/Amengclass/"
  version: "0.6.3"
  license: "MIT"
---

# Motion to PPTX

作者：xhf · https://github.com/Amengclass/

## 这是什么

本 skill 只做三件事：**提取影片契约、生成 PPT 交接件、闭环验证**。

- 影片由 `vendor/motion-showreel` 按它自己的流程制作；
- PPT 由 `vendor/ppt-master` 按它自己的路由制作；
- 本 skill 不画 SVG、不定风格、不实现渲染器。

两个上游 skill 的正文、脚本、模板、风格库原样保留在 vendor 里，不拆开、不改写。

## 固定路径（Bundle-only）

```
${SKILL_DIR}/vendor/motion-showreel    # 影片 skill，整树
${SKILL_DIR}/vendor/ppt-master         # PPT skill，整树
```

只认这两个路径。**不得**回退到 `~/.claude/skills` 或其他安装位置；找不到就停，
先跑 `node scripts/doctor.mjs`。vendor 只读，升级由维护者整目录替换（见
`manifest.json`）。

## 入口选择

| 用户说 | 入口 |
|---|---|
| 「做个动画，再配一份 PPT」「从主题一条龙」「做个讲解片和课件」 | **A：先出片再做 PPT** → `workflows/a-film.md` |
| 「把这个影片转成 PPT」「已有 motion-showreel 项目」「HTML 动画转 PPT」 | **B：已有影片转 PPT** → `workflows/b-handoff.md` |

入口 A 的 Stage 1 **完全按 motion-showreel 的确认节点执行**（需求确认、风格帧、
预览确认、导出确认）；本 skill 不合并、不跳过这些 gate。入口 B 从 Stage 2 开始。

## 流程

| Stage | 动作 | 产出 |
|---|---|---|
| 0 | `node scripts/doctor.mjs`（每次会话一次） | 自检报告 |
| 1 | （仅 A）调用 motion-showreel 原生流程出片 | 影片项目 |
| 2 | 提取场景契约（`workflows/b-handoff.md`） | `handoff/scene-spec.json` |
| 3 | 规划页面与动画单元 | `handoff/deck-plan.json` |
| 4 | 调用 ppt-master 原生路由 authoring + checker（`workflows/c-author.md`） | SVG 页面 |
| 5 | 按契约绑定 beats → PPT 动画 | `animations.json` + `handoff/group-map.json` |
| 6 | 导出 + 结构读回 + **T1 时序契约** + **T2 放映采样**（`workflows/d-verify.md`） | pptx + `qa/motion-report.json` |
| 7 | 生成验收单，**交给用户实际放映**（`workflows/e-deliver.md`） | `qa/review.md` + 用户结论 |
| 8 | 用户明确「验收通过」后才交付 | 交付包 |

顺序不可调换：**先有 group id，后有 animations.json**。ppt-master 的动画是按顶层
`<g id>` 绑定的，id 必须来自 Stage 3 的 deck-plan。

**Stage 6 的验证不能省、不能只看终态。** T1 是纯计算的时序契约（抓「移动没走完
就退场」这类过程错误）；T2 是逐拍定时截图后在本地转成数字（进度百分比），
不依赖视觉模型。两者都通过才算机器验收通过。迭代时可以只重采改动页
（`verify_play.ps1 -FromSlide N` + `analyze_play.py --merge`），但交付前 T2 必须
覆盖全片：WPS 扛不住长片时可分页采集再合并，`scope.slides` 要覆盖全部页面，
不能用局部结果交付。

**Stage 7 是 BLOCKING 人工门。** 机器通过不等于交付：必须让用户自己放映
pptx，并明确回复「验收通过」。用户沉默或继续聊别的事都不算通过；期间不得
打包、提交或开始下一步。

## 硬规则

1. **保真分级**：L1 结构/顺序必达；L2 起终点与路径形状用预设近似；L3 逐帧一致
   只对受限词汇成立。WebGL、粒子、滤镜、弹簧、视频、真实物理不在范围内，必须
   写进 `unsupported` 并在最终报告里说明，不允许静默糊弄。
2. **一拍一击**：一个 beat = 一次单击；beat 内部用 `with-previous` + 小延迟。
   不把影片的绝对时间轴直接写进 PPT，不设置自动播放（除非用户明确要求）。
   同一镜头里重复/错峰的动作（4 个副本的 put/get、逐格扫描、逐个出现的环）
   **各占一拍**，不要压进一拍用 delay 糊过去；但相邻变化 < 0.35s 的快速连发
   属于同一拍（合成一拍、beat 内 delay），5 秒以上的镜头少于 3 拍会被
   `validate_handoff --facts --strict` 拒绝。
   用户给了参考 PPT 时，以它的每页 clicks / 效果类型为准，用
   `compare_deck.py` 对齐后再交付。
3. **group id 契约优先**：deck-plan 声明的 unit 必须成为同名顶层 `<g>`；绑不上
   的 unit 报错并停下，不静默丢动画。兜底绑定只能标记 `inferred`，不能冒充契约。
4. **vendor 只读**：不修改、不重排、不裁剪上游文件；ppt-master 的
   `attribution_guard.py` 必须先通过。唯一例外是 motion-showreel 的
   `scripts/setup.sh` 在 `vendor/motion-showreel/scripts/node_modules` 安装运行依赖，
   安装产物不算修改源码。
5. **不抢两个 skill 的活**：排版、配色、字体、版式、导出参数都由 ppt-master 决定；
   镜头、节奏、声音、确认节点都由 motion-showreel 决定。本 skill 只传约束。
6. **交付物齐全**：pptx + `handoff/`（三段契约、animations、bind-report、
   `README.md` 复现链）+ `qa/review.md`（保真级别、放映差异、逐拍对照、签字）
   + `qa/motion-report.json` + `qa/delivery.json`。缺任何一项都不算完成。
   不单独写第三份「保真报告」：差异在验收单里，复现链在 `handoff/README.md`，
   可追溯信息在 `qa/delivery.json`。
7. **机器验收通过 ≠ 交付**：T1（时序契约）与 T2（放映采样数字）都通过后，
   仍然必须让用户实际放映并明确回复「验收通过」。用户沉默不等于同意；
   验收通过前不得打包、提交或进入下一步。问题由用户发现时，先补对应的
   机器检查，再修片子。

## 目录

```
contracts/  三段交接契约：scene-spec / deck-plan / group-map
scripts/    doctor / inspect_film / plan_deck / validate_handoff /
            scaffold_group_map / bind_animations / check_structure /
            patch_motion_paths / compare_deck / check_timing / verify_play /
            analyze_play / make_review / make_repro / self-test
workflows/  五个阶段的操作手册（a 出片 → b 交接 → c 制作 → d 验证 → e 交付）
references/ 两边对接方式、动作→效果映射、WPS 坑
examples/   minimal：一份合法的三段交接件 + 黄金输出（self-test 的基线）
vendor/     两个上游 skill 的完整副本（只读）
```

维护本 skill 时跑 `node scripts/self-test.mjs`：它在临时目录重放
plan → validate → bind，与 `examples/minimal` 的黄金文件逐字节比对。

验证脚本需要 Python 3.9+；`analyze_play.py` 另需 Pillow 与 numpy。
`doctor.mjs` 会报出它们是否可用。

## 交付形态

只有 Bundle：胶水 + vendor 两个完整树。不提供 Thin 形态，不探测外部安装。
许可证与来源见 `vendor/LICENSES/` 与 `manifest.json`。
