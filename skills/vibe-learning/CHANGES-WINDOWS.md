# Windows 移植说明

本目录来自 [Tasihi89/vibe-learning](https://github.com/Tasihi89/vibe-learning)（MIT），在上游基础上做了 Windows 适配。

上游的 `install.sh` 和 `setup.mjs` 写死了 macOS（`uname -s` / `process.platform` 检查），本目录**没有改它们**；Windows 上用 `start.cmd` 或 `node serve.mjs` 启动。

## 对上游的改动

1. **`serve.mjs`：找到真正的 `claude.exe`**
   Windows 上 npm 装的 `claude` 是 `.cmd` 垫片，Node 的 `spawn('claude')` 会报 `ENOENT`。新增 `CLAUDE_BIN`：顺着 `where claude.cmd` 找到旁边的
   `node_modules/@anthropic-ai/claude-code/bin/claude.exe`；可用环境变量 `VIBE_LEARNING_CLAUDE` 覆盖。

2. **`serve.mjs`：Windows 打开浏览器**
   原来只有 macOS 的 `open` 和 Linux 的 `xdg-open`，Windows 上加 `cmd /c start "" <url>`。

3. **`serve.mjs`：剥离主机托管的登录环境变量**
   从 Claude Code / Desktop 会话里启动时，环境里有 `CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST`、`CLAUDE_CODE_HOST_AUTH_ENV_VAR` 等变量，子进程会等宿主发凭据，直接报「没有登录」。已把它们加进要删的 `SESSION_ENV`。

4. **`SKILL.md`：增加 Windows 分支**
   打开、我想学 X、更新、出问题、卸载五处补了 Windows 命令；macOS 原有命令保持不动。

5. **新增 `start.cmd`**
   双击启动服务并打开首页；`start.cmd stop` 关掉服务。

6. **新增 `manifest.json`**
   本仓库收录用的元数据。

## 已验证 / 未验证

已验证（2026-12-03，Windows 10 19045，Node 24.15，Claude Code 2.1.197）：

- `node serve.mjs` 能起服务，`/__vl` 返回 `{"app":"vibe-learning",...}`，首页 HTTP 200。
- `serve.mjs` 使用的那组 `claude -p` 参数（`--safe-mode` / `--tools` / `--strict-mcp-config` / `--no-session-persistence` / `--model` / `--effort` / `--system-prompt` / `--output-format stream-json --include-partial-messages --verbose`）在当前 CLI 上全部存在，并且能正常返回结果。

未验证：

- 完整的「问一句 → 生成一张图」端到端流程（会消耗 Opus 额度），第一次真正提问才算最终验证。
- `setup.mjs`、`install.sh`、`mac/` 仍只适用于 macOS，未做 Windows 适配。

## 更新上游

```bash
git -C <这个目录> pull --ff-only
node <这个目录>/serve.mjs stop
node <这个目录>/serve.mjs
```

上游若改动 `serve.mjs` 的对应位置，可能需要重新套一遍上面的三个补丁。
