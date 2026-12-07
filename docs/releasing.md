# GitHub 发布准备

仓库内容包括通用脚本、使用说明和人工构造的测试数据。`.gitignore` 已覆盖课程资料、工程副本、解码 XML、采样数据与截图。

1. 本项目的代码和文档采用 [MIT 许可证](../LICENSE)，版权标注为 Infinite-Galaxy-Lab。第三方软件适用各自的许可证。
2. `electronics-workbench-decoder` 通过 npm 获取，版本和校验值由 `package-lock.json` 锁定。它在其 npm 包中声明 ISC，并自带 `LICENSE` 和 `THIRD-PARTY-LICENSES.md`。安装后的 `node_modules` 由 `.gitignore` 排除。Multisim 需由使用者另行安装。
3. 初始化 Git 后先用 `git status --short --untracked-files=all` 审核待提交内容，确认没有个人资料、课程工程或导出文件，再提交。

## 接入方式

首版提供命令行工具和仓库内的 [Codex Skill](../.agents/skills/multisim-toolkit/SKILL.md)。Skill 负责备份、检查接点、生成预览和仿真取数的操作流程，直接调用现有脚本。

有多个客户端需要以结构化参数调用检查、预览或仿真时，再为同一套命令做 MCP 服务。优先从本地只读检查开始。仿真工具仍依赖装有 Multisim 的 Windows 主机。若以后同时提供两个入口，Skill 负责实验流程，MCP 负责工具调用。
