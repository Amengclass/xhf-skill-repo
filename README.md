# xhf-skill-repo

个人收集 / 整理的 Agent Skills 仓库（Claude Code、Codex、Cursor 等兼容 SKILL.md 的工具均可使用）。

## 技能列表

| 技能 | 说明 | 来源 |
| --- | --- | --- |
| [motion-to-pptx](skills/motion-to-pptx/SKILL.md) | 把 motion-showreel 做的代码动画（HTML/MP4）转成 ppt-master 原生可编辑的 PPTX：原生形状 + 原生动画，逐拍映射并带 T1 时序契约与 T2 放映采样验证。 | 本仓库自制（xhf），内置 motion-showreel 与 ppt-master 两个上游 skill 的完整副本 |
| [motion-showreel](skills/motion-showreel/SKILL.md) | 用代码制作图形、文字或界面动画视频，输出 MP4 与可编辑源码，最长 20 分钟。支持 BGM / 音效、口播与 TTS。 | [ConardLi/garden-skills](https://github.com/ConardLi/garden-skills/tree/main/skills/motion-showreel) |
| [ian-xiaohei-illustrations](skills/ian-xiaohei-illustrations/SKILL.md) | 生成 Ian 风格的中文正文配图：小黑 IP、纯白手绘、少量红橙蓝批注。 | [helloianneo/ian-xiaohei-illustrations](https://github.com/helloianneo/ian-xiaohei-illustrations) |
| [vibe-learning](skills/vibe-learning/SKILL.md) | 问一句想学的，AI 边讲边画一张图；多页分步图、选中追问、复述对比、思维模型库。本机 Node 服务 + 浏览器页面，用自己的 Claude Code 额度。 | [Tasihi89/vibe-learning](https://github.com/Tasihi89/vibe-learning)（含 [Windows 适配](skills/vibe-learning/CHANGES-WINDOWS.md)） |
| [github-readme](skills/github-readme/SKILL.md) | 写 / 评审 GitHub 开源仓库 README 的规范手册：四问结构模板、shields.io 徽章（动态与静态）、多语言、配套文件、发布前检查清单。 | 本仓库自制（xhf） |
| [release-flow](skills/release-flow/SKILL.md) | 为任意项目生成多平台构建 / 发布 workflow：先探测技术栈、再收集构建信息，最后输出可直接用的 GitHub Actions / GitCode CI YAML，覆盖 CI / Release / Quality / Publish。 | 本仓库自制（xhf） |
| [tool-intro](skills/tool-intro/SKILL.md) | 为工具 / 产品写面向普通用户的中文介绍（`INTRO.md`）：七段固定结构、每个能力按「需求&背景 → 解决方案」写，含技术原理、对比表与折叠 FAQ。 | 本仓库自制（xhf） |
| [find-skills](skills/find-skills/SKILL.md) | skills.sh 排行榜第 1 名（4.7M 安装）：当用户问「X 怎么做 / 有没有 X 的技能」时，先查排行榜再搜 Skills CLI，按安装量、来源可信度、GitHub 星数筛选并帮用户安装。 | [vercel-labs/skills](https://github.com/vercel-labs/skills) |
| [oil-ui](skills/oil-ui/SKILL.md) | UI/UX 设计技能：探索不同视觉方向、按需生成多风格同屏对比页、排查 DESIGN.md 冲突、基于真实浏览器截图打磨层级。含可选的 Python 对比页生成器与 Node 截图/素材脚本。 | [oil-oil/oil-ui](https://github.com/oil-oil/oil-ui) |

## 目录结构

```
skills/
  motion-to-pptx/              # SKILL.md + contracts/ + scripts/ + workflows/
                               # + vendor/{motion-showreel,ppt-master}（完整内置）
  motion-showreel/             # SKILL.md + references/ + scripts/ + assets/
  ian-xiaohei-illustrations/   # SKILL.md + references/ + assets/examples/
  vibe-learning/               # SKILL.md + serve.mjs + start.cmd + 页面与 vendor 资源
  github-readme/               # SKILL.md
  release-flow/                # SKILL.md
  tool-intro/                  # SKILL.md
  find-skills/                 # SKILL.md + LICENSE
  oil-ui/                      # SKILL.md + references/ + scripts/ + assets/
```

> `vibe-learning` 是「skill 当入口、本体是本机网页应用」的形态：`SKILL.md` 负责打开/更新/排错，学习界面跑在 `127.0.0.1:4178`。Windows 上用 `start.cmd` 或 `node serve.mjs` 启动。

## 安装

Claude Code 用户级技能目录（Windows）：

```powershell
git clone https://github.com/Amengclass/xhf-skill-repo.git
Copy-Item .\xhf-skill-repo\skills\* "$env:USERPROFILE\.claude\skills\" -Recurse -Force
```

也可只复制需要的单个技能目录。安装后重启会话，技能会出现在可用技能列表中。

## 来源与许可

本仓库中的技能来自各自上游项目（`vibe-learning` 带 Windows 适配，其余按原样收录），含其许可证与署名文件，版权归原作者所有：

- `motion-to-pptx` — 本仓库自制（© 2026 xhf），MIT。它内置两个上游 skill 的完整副本：`vendor/motion-showreel`（MIT，© 2026 ConardLi / garden-skills）与 `vendor/ppt-master`（MIT，© hugohe3），副本保持上游原样，许可证见 `skills/motion-to-pptx/vendor/LICENSES/`。
- `motion-showreel` — MIT，© 2026 ConardLi / garden-skills，见 [LICENSE](skills/motion-showreel/LICENSE) 与 `manifest.json` 中的 homepage。
- `ian-xiaohei-illustrations` — MIT，© 2026 Ian，见 [LICENSE](skills/ian-xiaohei-illustrations/LICENSE) 与 [NOTICE.md](skills/ian-xiaohei-illustrations/NOTICE.md)（要求保留 "Ian Xiaohei Illustrations" 名称或署名）。
- `vibe-learning` — MIT，© Tasihi89，见 [LICENSE](skills/vibe-learning/LICENSE)。相对上游的改动与验证范围见 [CHANGES-WINDOWS.md](skills/vibe-learning/CHANGES-WINDOWS.md)：`serve.mjs` 的三处 Windows 修正、`SKILL.md` 的 Windows 分支、新增 `start.cmd`。
- `github-readme`、`release-flow`、`tool-intro` — 本仓库自制（© 2026 xhf），MIT。
- `find-skills` — MIT，© 2026 Vercel, Inc.，见 [LICENSE](skills/find-skills/LICENSE)，来源 [vercel-labs/skills](https://github.com/vercel-labs/skills)。按上游原样收录，更新请以 `npx skills update` 或上游仓库为准。
- `oil-ui` — MIT，© oil-oil，见 [LICENSE](skills/oil-ui/LICENSE)，来源 [oil-oil/oil-ui](https://github.com/oil-oil/oil-ui)。按上游原样收录（含其内置的 `skills/oil-motion-effect`），更新请以 `npx skills update` 或上游仓库为准。

如需更新，请以上游仓库为准。
