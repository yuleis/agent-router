# 安装与更新 / Installation and updates

## 测试版说明

当前版本是 0.1.x 测试预览版。安装方式以源码和 PowerShell/Python 脚本为主，暂不提供 MSI 或 DMG。这样便于在接口未稳定时更新和排查问题。

## Windows 首次安装

1. 安装 Python 3.11+。
2. 克隆仓库并进入目录。
3. 创建虚拟环境并安装项目。
4. 运行 `scripts/setup_project.py` 接入目标项目。

```powershell
git clone https://github.com/yuleis/agent-router.git
cd agent-router
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python scripts/setup_project.py C:\path\to\your-project --apply
```

## 账号和密钥

密钥属于机器配置，不属于仓库代码。建议目录如下：

```text
%USERPROFILE%\\.agent-router\\providers.json
%USERPROFILE%\\.agent-router\\projects\\<project-key>\\tasks.db
```

从 `providers.example.json` 复制模板后，只在本机填写自己的 Key。不要把真实 `providers.json` 上传到 GitHub。

## 更新

```powershell
cd agent-router
git pull
python -m pip install -e .
python scripts/setup_project.py C:\path\to\your-project --apply
```

只改 JSON 配置时，在 Claude Code 中执行 `/ag-reload`。Python 代码更新后重启 MCP 宿主。项目自己的命令如果被手动改过，安装脚本会保留本地修改并报告冲突。

## 生成源码包

```powershell
python scripts/package_router.py
```

生成的 ZIP 位于 `dist/`，只包含可分发源码和模板，不包含密钥、数据库或虚拟环境。

## macOS

macOS 使用相同的 Python 和脚本流程。后续如果验证稳定，再由 CI 构建 macOS 安装包。Windows 电脑不需要本地生成 macOS 安装包。

## English summary

The 0.1 preview uses a source checkout and scripts. Keep credentials in a machine-level `providers.json`, run the setup script for each project, use `/ag-reload` after JSON changes, and restart the MCP host after code changes. MSI and DMG packages are planned after the interface stabilizes.
