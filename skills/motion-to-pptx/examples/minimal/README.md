# minimal example

一份完整、合法的三段交接件，用来演示契约长什么样，也是 `scripts/self-test.mjs`
的回归基线。它不是真实影片，画面要表达什么并不重要。

```
scene-spec.json          3 个场景、7 个 beat、1 个自定义路径
deck-plan.json           plan_deck.mjs 生成的骨架（已含人工会改的字段）
group-map.01_open.json   三个页面各一份，全部 contract 绑定
group-map.02_flow.json
group-map.03_outro.json
expected/animations.json bind_animations.mjs 的黄金输出
expected/bind-report.json  其中包含 1 条 customPaths
```

重跑：

```bash
cd examples/minimal
node ../../scripts/plan_deck.mjs --scene scene-spec.json --out deck-plan.json --target wps
node ../../scripts/scaffold_group_map.mjs --plan deck-plan.json --out .
node ../../scripts/bind_animations.mjs --scene scene-spec.json --plan deck-plan.json \
  --maps . --out expected/animations.json --report expected/bind-report.json
```

或直接验证整条链：

```bash
node scripts/self-test.mjs
```

`plan_deck.mjs` 的输出是确定性的，所以 `deck-plan.json` 与
`expected/animations.json` 可以直接当黄金文件比较。
