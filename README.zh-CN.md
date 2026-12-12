# Agent Worktree Orchestrator

Agent Worktree Orchestrator 通过独立的 Git worktree 协调 Codex CLI、Claude Code 或两者。默认的原生运行方式可在普通终端中使用，Herdr TUI 为可选项。项目包含可复用的技能、设有 53 个岗位且每个项目可添加经 CTO 批准的专家的 Product Studio 名册，以及八个部门技能。

工作代理默认使用 CTO 当前的 CLI。你可以为单次运行选择其他 CLI、按任务分配两种 CLI，或在 `awo.toml` 中保存偏好及 CLI 缺失时的备用选项。工作方法可单独选择。[代理偏好与示例](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## 项目内容

- `SKILL.md`：包含规划、分派、监督和整合并行智能体工作的实用流程。
- `references/`：提供 Herdr CLI、worktree 容量、QA 与小组监督、Codex 和 Claude 设置、Git 安全及项目安装指南。
- `scripts/install_project.py`：将技能安装到 Git 项目，供 Codex、Claude 或两者使用。
- `scripts/update_skill.py`：检查稳定版、显示发行说明，并在获得同意后通过 Skills CLI 更新，同时保留备份。
- `scripts/repo_probe.py`：只读检查代码库及本地智能体工具。
- `scripts/state_board.py`：可选的本地任务状态看板。

该流程支持每个代码库最多 50 个同时分配的 worktree，实际数量仍受项目和机器资源限制。Worktree 不是安全隔离边界。

## 从终端运行

原生运行需要 Linux、Git 和 Python 3.11 或更高版本。安装并登录计划使用的智能体 CLI。从可信的本地检出版本进入 Python 虚拟环境，执行以下命令。

```bash
python3 -m pip install .
python3 -m awo doctor --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

请参阅 [CLI 和配置指南](references/cli-and-configuration.md)，为自己的项目制定计划并检查候选分支和测试结果。使用 Herdr TUI 时，请在 Herdr 管理的面板中启动主智能体并检查继承的环境变量。 [Herdr 指南](references/herdr-cli.md)

在 Codex 和 Claude Code 之间交接任务时，可运行 `awo memory show --run <run> --task <task>` 查看任务说明和交接记录。 [项目记忆与示例](references/cli-and-configuration.md#share-project-memory-between-workers)

启动任务前，运行 `awo memory preview --file plan.json --task <task>` 查看选中的上下文和跳过的来源。

接受集成版本前，请[验证共享接口](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3)。

在 Native 模式下，工作代理可在指定工作目录中运行 `awo outcome completed`。AWO 可要求代理更正一次结果报告，无需重新执行任务。[结果报告与恢复](references/cli-and-configuration.md#report-a-worker-outcome)

## 安装到项目

两个技能目录均收录了 AWO。AgentSkill.sh 沿用原有的收录页面地址。 [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

在项目目录中使用已安装的 Skills CLI 安装 AWO 主技能。

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

Skills.sh 根据 Skills CLI 上报的匿名遥测数据统计安装量。 [Skills.sh 如何统计安装量](https://www.skills.sh/docs/faq)

如需从可信的本地克隆安装技能或关联项目说明，请先运行带 `--dry-run` 的安装脚本预览变更，再去掉该选项执行安装。用 `--repo` 指定目标项目。若 PATH 中存在 Skills CLI，脚本会使用它；否则从可信本地克隆复制文件。添加 `--use-npx` 可明确通过 npx 运行 Skills CLI。

```bash
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project --dry-run
python3 /path/to/checkout/scripts/install_project.py \
  --repo /path/to/your/project
```

默认情况下，脚本会把技能分别复制到 `.agents/skills/`（Codex）和 `.claude/skills/`（Claude Code）。可用 `--agents codex` 或 `--agents claude` 只选择一个 CLI。添加 `--link-instructions` 可在保留现有内容的前提下，将可选的简短说明追加到 `AGENTS.md`，并让 `CLAUDE.md` 导入该文件。使用 `--dry-run` 可预览变更。

安装后，可按需启动新的 Codex 或 Claude 会话，再让智能体使用 `agent-worktree-orchestrator`。

如需为当前用户安装主技能和八个部门的技能，请参阅 [Product Studio 技能套件安装指南](references/project-bootstrap.md#install-the-studio-bundle-for-your-user)。

## 迁移旧版安装

如果现有技能使用旧标识 `herdr-worktree-orchestrator`，请按 [迁移指南](references/project-bootstrap.md#migrate-from-the-herdr-skill-id) 切换到当前标识并保留备份。

## 检查更新并确认安装

更新工具会将 GitHub 检查结果缓存 24 小时。它会显示已安装版本（或 `unrecorded`）、最新稳定版本和发行说明。检查会保留已安装的技能文件。手动检查命令如下。

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

查看变更后，批准要安装的确切版本：

```bash
python3 /path/to/checkout/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version APPROVED_TAG
```

批准后，脚本会把现有技能目录备份到 Git 元数据中。若 PATH 中存在 Skills CLI，脚本会用它安装确切获批的发行标签；否则从 GitHub 获取该标签，并用本地安装代码复制文件。添加 `--use-npx` 可明确通过 npx 运行 Skills CLI。脚本不会运行从发行包下载的 `install_project.py`。使用 `--scope global` 更新用户级技能，使用 `--agents codex` 或 `--agents claude` 只更新一个 CLI，使用 `--force-check` 忽略 24 小时缓存。如果最新版本在确认前发生变化，脚本会停止并要求重新批准。Skills CLI 失败时会恢复之前的目录，并保留备份。

完成已批准的项目更新后，更新工具会刷新 `AGENTS.md` 中已有的 AWO 托管区块，并在其中记录获准安装的发行标签。使用 `--scope project` 以包含此步骤。

## 仓库结构

```text
SKILL.md                  主要工作流程和安全规则
references/               详细设置与操作指南
scripts/                  安装脚本、版本更新器、仓库探测器和状态看板
assets/                   可复用的说明片段和图标
agents/openai.yaml        技能元数据
```

## 许可证

本项目采用 Apache License 2.0 许可。详见 [LICENSE](LICENSE)。
