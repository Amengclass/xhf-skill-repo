# vendor

放置两个上游 skill 的**完整、未修改**副本：

```
vendor/motion-showreel/    # 来自 ConardLi/garden-skills 的 skills/motion-showreel
vendor/ppt-master/         # 来自 hugohe3/ppt-master
vendor/LICENSES/           # 两份 MIT 全文
```

规则：

1. 整树复制，不裁剪、不重命名、不删除 `LICENSE` / `SPONSORS*.md`；
2. 复制后跑 `node scripts/doctor.mjs` 与
   `python vendor/ppt-master/scripts/attribution_guard.py`，两者都必须通过；
3. 把 commit、抓取日期、校验和回填到 `manifest.json` 的 `vendor.skills[].ref` /
   `checksum`，并把 `vendor.status` 改为 `ready`；
4. 升级 = 整目录替换 + 重跑自检 + 更新 manifest，不做局部 patch。

`vendor/` 源码在运行期只读：本 skill 的任何脚本都不往里写文件。唯一例外是
motion-showreel 自带的依赖安装：

```bash
sh vendor/motion-showreel/scripts/setup.sh
```

它会在 `vendor/motion-showreel/scripts/node_modules` 安装 Playwright/Tone；这是
运行依赖，不是源码修改。发布包默认不含 `node_modules`（体积与平台相关）。
