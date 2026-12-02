# 交付与人工验收（BLOCKING）

前置条件（缺一不可）：

1. `check_structure.py` 通过；
2. `check_timing.py` 通过（T1）；
3. `analyze_play.py` 退出码 0（T2，无 FAIL）；
4. `qa/review.md`、`qa/delivery.json`、`handoff/README.md` 已生成。

**机器验收通过 ≠ 可以交付。** 本阶段唯一的放行条件，是用户自己放映后
明确回复「验收通过」。用户沉默、只回「好」「收到」、或继续聊别的事情，
都不算通过；不得打包、不得提交、不得进入下一部片子。

## 1. 准备验收包

放在一个目录里（或直接给绝对路径），按用户方便的方式打开：

```text
<deck>.pptx            实际放映文件
qa/review.md           保真级别 + 放映差异 + 逐拍对照 + 签字
qa/motion-report.json  机器测得的进度数字（可选，给用户备查）
qa/sample/             采样帧（可选，用户想核对某一拍时看）
qa/delivery.json       deck 哈希、skill 版本、验证摘要（留档）
handoff/               三段契约 + animations + README 复现链
```

生成验收单与留档：

```bash
python "${SKILL_DIR}/scripts/make_review.py" \
  --plan handoff/deck-plan.json --report qa/motion-report.json \
  --pptx out/deck.pptx --scene handoff/scene-spec.json \
  --out qa/review.md --title "<片子名>" \
  --delivery qa/delivery.json --film <film-project>
```

如果 `motion-report.json` 里 `issues` 非空，**先修再给人看**。把已知问题
交给用户验收，等于让用户替 agent 做 QA。

## 2. 发起人工验收（停下来）

给用户的话必须包含：

1. pptx 的绝对路径（可点击）；
2. `review.md` 的路径，并提醒先看「放映时会看到的差异」一节；
3. 一句话说明怎么放：从第 1 页放映，一次单击一拍，一页最后一拍再单击翻页；
4. 机器结论：`T1 PASS / T2 PASS`，以及采样了多少拍；
5. 明确请对方回复「验收通过」或指出问题拍号。

然后**停止**。不要在这一轮里继续打包、归档、写总结、开始下一个任务。

## 3. 用户不通过时

1. 记录问题拍号与现象，写进 `qa/review.md` 的结论区（或单独 issue 列表）；
2. 定位到所属层：
   - 顺序/早退/时长 → `deck-plan.json` 或 `bind_animations.mjs`；
   - 路径终点/方向 → `scene-spec.json` 的 from/to、`patch_motion_paths.py`；
   - 元素缺失/样式 → SVG 页面（回到 ppt-master 的 authoring）；
3. 修完重跑：`check_structure` → `check_timing` → 重新导出（如果改了 SVG/动画）
   → `verify_play -Schedule` → `analyze_play` → `make_review`；
4. 带着新的 `review.md` 再次请用户验收。**不允许只重发 pptx 不重跑验证。**

同一个问题连续两次验收不过，说明 T1/T2 缺了对应检查：先补验证脚本，
再修片子，避免第三次仍靠用户发现。

## 4. 用户通过后

只有收到明确的「验收通过」之后，才可以：

- 把 pptx、`handoff/`（含 `README.md`）、`qa/review.md`、`qa/delivery.json`
  一起交付；
- 按用户要求提交到仓库或打包；
- 进入下一部片子或下一阶段。

交付说明只写一句「完整差异与逐拍结论见 `qa/review.md`，复现链见
`handoff/README.md`」，不再另写保真报告——避免和验收单重复、也避免
两份文档各说一套。

## 5. 记录

把这次验收写进 `qa/review_log.md`（没有就建）：

```markdown
## 2026-12-02 · <片子名>
- 机器：T1 PASS；T2 28/28 PASS
- 人工：通过（用户原话：「验收通过」）
- 已知差异：…
- 修复轮次：1
```

以后回看时，能区分「机器说没问题」和「人真的看过」。
