# Windows 和 macOS 构建包

推送一个形如 `v0.2.0-preview.1` 的 Git 标签后，GitHub Actions 会在 Windows 和 macOS 构建机上生成便携式 ZIP 包，并自动附加到同名 Release。

包内包含：

- `agent-router` CLI 可执行文件
- `agent-router-mcp` MCP 服务可执行文件
- 中英文说明和配置模板

包不包含 Provider API Key、真实 `providers.json`、数据库或项目文件。首次使用仍需在本机创建 Provider 配置，并把账号配置放在机器级目录。

当前产物是便携式 ZIP，不是 MSI 或 DMG 安装器。这样可以先验证跨平台运行。稳定后再增加 MSI、PKG 或 DMG 外壳。

升级器是手动触发的。它只替换程序目录中的发布文件，不删除用户目录下的 providers.json、项目配置或 SQLite 数据库。
