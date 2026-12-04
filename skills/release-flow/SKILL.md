---
name: release-flow
description: 为任意项目生成 GitHub Actions / GitCode CI 等平台的多平台构建、发布 workflow：自动探测技术栈、收集构建信息、生成可直接使用的 YAML，涵盖 CI/Release/Quality/Publish 全流程
---

# 通用 CI/CD Workflow 生成器

为任意项目（任意语言、任意框架、任意平台目标）生成 GitHub Actions / GitCode CI 等平台的自动化构建与发布 workflow。

**核心原则：先探测，再收集，最后生成。禁止跳过信息收集直接写 YAML。**

---

## Phase 1: 项目探测（自动，无需用户参与）

在根目录和常见子目录中扫描以下文件，自动判断技术栈：

### 1.1 语言/框架识别

| 检测文件 | 判定为 | 包管理器 | 构建命令线索 |
|----------|--------|---------|-------------|
| `package.json` | Node.js / 前端 | npm / pnpm / yarn（看 lockfile） | `scripts.build` |
| `Cargo.toml` | Rust | cargo | `cargo build --release` |
| `go.mod` | Go | go modules | `go build` |
| `pyproject.toml` / `setup.py` / `requirements.txt` | Python | pip / poetry / uv | `build` 或 `wheel` |
| `pom.xml` / `build.gradle` | Java | Maven / Gradle | `mvn package` / `gradle build` |
| `*.csproj` / `*.sln` | C# / .NET | NuGet | `dotnet publish` |
| `Gemfile` | Ruby | Bundler | `bundle exec rake build` |
| `CMakeLists.txt` / `Makefile` | C/C++ | cmake / make | `cmake --build` |
| `tauri.conf.json` | Tauri 2 桌面应用 | 看 `package.json` | `tauri build`（叠加前端命令） |
| `flutter.yaml` | Flutter | pub | `flutter build` |

### 1.2 锁定文件 → 包管理器精确版本

```bash
# 必须查的（按项目类型选）
pnpm-lock.yaml    → pnpm（版本看 pnpm-lock.yaml 头部或本地 pnpm --version）
package-lock.json → npm
yarn.lock         → yarn
Cargo.lock        → Cargo（不需额外处理）
go.sum            → Go（不需额外处理）
poetry.lock       → Poetry
```

> **关键**：CI 中的包管理器版本**必须与本地一致**，否则 lockfile 不兼容会导致秒失败。

### 1.3 项目结构

```
检查项：
├── 源码在根目录还是子目录？  → 影响 working-directory
├── 是否 monorepo？          → 影响构建命令路径
├── 是否有 workspace 配置？   → 影响 install 命令
└── 是否有 Dockerfile？       → 是否需要容器化构建
```

### 1.4 已有的 CI 配置

检查 `.github/workflows/` 或 `.gitlab-ci.yml` 是否已存在。如果存在，**先读取再决定是修改还是重建**。

---

## Phase 2: 用户确认（必须交互，不可跳过）

向用户确认以下问题：

### 2.1 目标平台矩阵

问清楚需要构建哪些平台：

| 类型 | 选项 |
|------|------|
| **桌面端** | Windows x64 / macOS x64 / macOS ARM64 / Linux x64 / Linux ARM |
| **移动端** | Android / iOS |
| **服务端** | Docker image / Linux binary |
| **包仓库** | npm / PyPI / crates.io / Maven Central |
| **Web** | GitHub Pages / Vercel / Cloudflare Pages |

### 2.2 触发方式

| 触发器 | 典型场景 |
|--------|---------|
| `push: main` | CI 构建 + nightly 发布 |
| `push: tags v*` | 正式发布 |
| `pull_request` | 质量检查 |
| `workflow_dispatch` | 手动触发 |

### 2.3 发布行为

- 是否需要自动创建 GitHub Release？
- 是否需要自动发布到包仓库？
- nightly 构建如何处理？（覆盖 / 保留历史）
- 是否需要签名？（macOS code sign、Android APK sign、Windows sign）

---

## Phase 3: 生成 Workflow

### 3.1 基础结构

每个 workflow 应包含以下标准段：

```yaml
name: <Workflow名称>

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read  # 最小权限原则

concurrency:
  group: <unique-group>-${{ github.ref }}
  cancel-in-progress: true  # CI 用 true，Release 用 false
```

### 3.2 Job 模板选择

根据 Phase 1 探测结果，选择对应的基础 job 模板：

#### 通用 Node.js 前端/job

```yaml
  build-node:
    runs-on: <runner>
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 22
      # pnpm 需要额外步骤：
      - uses: pnpm/action-setup@v4
        with:
          version: <精确版本>
      # yarn 需要：
      # - uses: actions/setup-node@v4
      #   with:
      #     node-version: 22
      #     cache: yarn
      - run: <npm ci / pnpm install / yarn install>
      - run: <build command from scripts.build>
```

#### 通用 Rust job

```yaml
  build-rust:
    runs-on: <runner>
    steps:
      - uses: actions/checkout@v4
      - uses: dtolnay/rust-toolchain@stable
        # 需要交叉编译时加 targets:
        # targets: <triple>
      - uses: Swatinem/rust-cache@v2  # 加速编译
      - run: cargo build --release
```

#### 通用 Go job

```yaml
  build-go:
    runs-on: <runner>
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with:
          go-version: <版本>
      - run: go build -o <output> .
```

#### 通用 Python job

```yaml
  build-python:
    runs-on: <runner>
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: <版本>
      - run: pip install -e .  # 或 poetry build / uv build
```

#### 通用 Docker job

```yaml
  build-docker:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/build-push-action@v6
        with:
          context: .
          push: true
          tags: <registry>/<image>:<tag>
```

### 3.3 平台特定依赖速查

| 平台 | Runner | 常见系统依赖 |
|------|--------|-------------|
| Linux GUI 应用（GTK/WebKit） | ubuntu-latest | `libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev patchelf` |
| Android | ubuntu-latest | Java 21 + Android SDK + NDK |
| iOS / macOS 原生 | macos-13 / macos-15 | Xcode（预装）|
| Windows 桌面 | windows-latest | 通常无额外依赖 |
| 嵌入式 / 交叉编译 | ubuntu-latest | 对应 cross 工具链 |

### 3.4 产物处理（最容易踩坑的部分）

#### 上传

```yaml
      - uses: actions/upload-artifact@v4
        with:
          name: <app>-<platform>   # 简洁名称，不含 SHA/run_number
          path: <构建产物路径>       # 支持 ** 通配符
          if-no-files-found: error  # 严格模式
          retention-days: 90
```

#### 下载

> **坑：download-artifact 会保留上传时的完整路径结构。**
> 上传路径 `build/output/app.exe` → 下载后在 `artifacts/windows/build/output/app.exe`，不在 `artifacts/windows/app.exe`。

```yaml
      - uses: actions/download-artifact@v7
        with:
          name: <app>-<platform>
          path: artifacts/<platform>
```

#### 产物重命名/汇总（publish 步骤）

```yaml
      - name: Collect release files
        shell: bash  # 必须指定 bash 以支持 ** 通配符
        run: |
          set -euo pipefail
          mkdir -p release

          # 用 ** 通配符递归匹配（解决路径嵌套问题）
          cp artifacts/windows/**/*.exe    release/<app>-<version>_x64.exe
          cp artifacts/macos-x64/**/*.dmg  release/<app>-<version>_x64.dmg
          cp artifacts/linux/**/*.AppImage release/<app>-<version>_amd64.AppImage || true
          cp artifacts/linux/**/*.deb      release/<app>-<version>_amd64.deb

          ls -lh release/
```

> **坑：macOS DMG 文件名通常不含架构标识。**
> 解决：按下载目录区分（`artifacts/macos-x64/` vs `artifacts/macos-arm64/`），不按文件名匹配。

---

## Phase 4: 标准 Workflow 组合

大多数项目需要以下 workflow 组合：

### 4.1 CI Build（推送即构建）

- 触发：push to main
- 并发：`cancel-in-progress: true`（新 push 自动取消旧 run）
- Job：各平台并行构建 → upload artifact
- 可选：全部成功后 publish nightly

### 4.2 Release（打 tag 发布）

- 触发：push `v*` tag
- 并发：`cancel-in-progress: false`（Release 不应被取消）
- Job：各平台构建 → download artifacts → 创建 draft GitHub Release
- 用 `softprops/action-gh-release@v3`

### 4.3 Quality（质量门禁）

- 触发：PR + push to main
- 并发：`cancel-in-progress: true`
- Job：lint / typecheck / test（轻量级，不需要全平台构建）

### 4.4 Test Publish（调试发布逻辑）

- 触发：`workflow_dispatch`（手动，传入 run_id）
- Job：从指定 run 下载 artifacts → 执行 publish 脚本
- 用途：**快速迭代 publish 逻辑，不用重新构建**

---

## Phase 5: 交付前检查清单

生成完 workflow 后，逐项自查：

- [ ] 包管理器版本是否与本地精确匹配？
- [ ] `working-directory` 是否匹配项目结构（monorepo/子目录）？
- [ ] 各平台 runner 是否正确？
- [ ] Linux 系统依赖是否完整？
- [ ] artifact 名称是否简洁（不含完整 SHA）？
- [ ] download 后的路径嵌套是否处理了（用 `**/*` 或 `find`）？
- [ ] macOS 多架构 DMG 是否按目录区分（不按文件名匹配）？
- [ ] shell 是否指定为 `bash`（支持 glob 通配符）？
- [ ] 不需要的平台是否已清理？
- [ ] `concurrency` 是否设置？
- [ ] Release workflow 是否先删后建（避免重复冲突）？
- [ ] 是否提供了 test-publish 用于快速调试？
- [ ] secrets（签名密钥等）是否需要额外配置？

---

## Phase 6: 常见陷阱速查

| 陷阱 | 现象 | 解决 |
|------|------|------|
| 包管理器版本不匹配 | install 秒失败 exit 1 | 查本地版本，CI 中精确指定 |
| `--frozen-lockfile` 失败 | 同上 | 先修版本问题；或改用普通 `install` |
| download 路径嵌套 | `cp` 找不到文件 | 用 `**/*` 递归或 `find` |
| artifact 同名冲突 | upload 报错 | 用 `concurrency` 互斥或加唯一标识 |
| DMG/App 文件名不含架构 | 多架构产物混淆 | 按下载目录区分，不按文件名 |
| Release 重复创建 | `gh release create` 失败 | 先 `gh release delete` 再创建 |
| publish 无法独立测试 | 每次改 publish 要重建 | 建 test-publish workflow |
| `shell: sh` 不支持 glob | `**` 不展开 | 加 `shell: bash` |
| cache 导致陈旧产物 | 构建结果不对 | 清除 runner cache 或关掉缓存 |
| macOS 代码签名失败 | CI 没有证书 | 开源项目用 `--no-sign` 或跳过 |
