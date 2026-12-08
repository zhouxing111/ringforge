# 将 RingForge 上传到 GitHub

项目仓库为 [zhouxing111/ringforge](https://github.com/zhouxing111/ringforge)，采用 Public 可见性与 [MIT 许可证](../LICENSE)。软件代码与研究数据共存，上传时保留 .gitignore 中对研究目录和运行数据的排除规则。

## 在新电脑获取和更新

使用已获仓库权限的 GitHub Desktop 克隆，或在配置 GitHub 身份认证后运行：

```bash
git clone https://github.com/zhouxing111/ringforge.git
cd ringforge
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\RingForge.bat
```

之后修改代码，用 GitHub Desktop 检查 Changes → Commit to main → Push origin，或使用 git add、git commit、git push。GitHub 连接器的仓库授权与本机 Git / GitHub Desktop 登录分别管理。

以下首次建库流程供其他新项目参考；已有 ringforge 仓库不要重复建库或初始化历史。

## 推荐：GitHub Desktop

1. 安装 GitHub Desktop，并登录自己的 GitHub 账号。
2. 在终端初始化当前目录：

```bash
cd '/Users/hang/Document/[a]在研/MRRdesign'
git init -b main
```

3. 在 GitHub Desktop 中选择 File → Add Local Repository，选择 MRRdesign 目录。
4. 查看 Changes 文件列表。应包含 src、tests、docs、examples、scripts、.github、README、pyproject、启动脚本等；不应包含原始研究数据、reports、analysis、.venv、.ringforge、artifacts、dist 或 RingForge.app。
5. 输入提交说明，例如 feat: initial RingForge desktop workspace，点击 Commit to main。
6. 点击 Publish repository，仓库名填写 ringforge，取消 Keep this code private（公开发布；开发期也可先私有，发布时再修改可见性），再点击 Publish Repository。

之后修改代码，用 Changes 检查差异 → Commit to main → Push origin 上传更新。需要多人协作时再使用功能分支与 Pull Request。

## 也可以使用 Git 命令行

先在 GitHub 新建空的仓库（公开发布请选 Public），不初始化 README、.gitignore 或 License。将下面的 YOUR_NAME 替换为实际 GitHub 用户名；运行前应已配置 GitHub 命令行认证。

```bash
cd '/Users/hang/Document/[a]在研/MRRdesign'
git init -b main
git add src tests docs examples scripts .github .gitignore pyproject.toml MANIFEST.in README.md CHANGELOG.md CONTRIBUTING.md RingForge.bat RingForge.command
git diff --cached --stat
git commit -m "feat: initial RingForge desktop workspace"
git remote add origin https://github.com/YOUR_NAME/YOUR_NEW_REPO.git
git push -u origin main
```

## 发布新版本

修改 `pyproject.toml`、`src/ringforge/__init__.py` 和 `packaging/version_info.txt` 中的版本号，提交并推送标签：

```bash
git tag -a v0.3.1 -m "RingForge v0.3.1"
git push origin main --tags
```

推送 `v*` 标签会触发 `.github/workflows/release.yml`，在 Windows 上构建单文件 `RingForge.exe` 并自动创建 GitHub Release。

如果 Git 提示缺少提交身份，可仅为本仓库配置自己的名称与邮箱，再重试 commit：

```bash
git config user.name '你的名字'
git config user.email '你的 GitHub 提交邮箱'
```

这些命令用于首次建库；如果已经通过 GitHub Desktop 发布过，就不再重复 init、remote add 或首次提交。

## 源码和可执行程序的区别

GitHub 仓库存源码、文档和测试；当前 .app 是依赖项目内 .venv 的本地启动器，不是可独立分发的 macOS 安装包。它保持忽略，其他电脑按 README 安装依赖并重建启动器。Windows 启动脚本 RingForge.bat 会随源码上传。

将来需要用户直接下载 .exe / .dmg 时，应分别在目标平台构建并验收，再通过 GitHub Releases 分发，不将虚拟环境或本地构建目录提交到源码仓库。

官方参考：

- https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github
- https://docs.github.com/en/desktop/adding-and-cloning-repositories/adding-an-existing-project-to-github-using-github-desktop
