# Herdr Worktree Orchestrator

这是一个可复用的智能体技能，用于通过 Herdr TUI、Codex CLI、Claude Code 或它们的组合，在多个 Git worktree 中协调并行编码工作。它帮助主智能体规划彼此独立的任务、同步推进实现与 QA、连接已有 worktree，并安全地整合结果。

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## 项目内容

- `SKILL.md`：包含规划、分派、监督和整合并行智能体工作的实用流程。
- `references/`：提供 Herdr CLI、worktree 容量、QA 与小组监督、Codex 和 Claude 设置、Git 安全及项目安装指南。
- `scripts/install_project.py`：将技能安装到 Git 项目，供 Codex、Claude 或两者使用。
- `scripts/update_skill.py`：检查稳定版、显示发行说明，并在获得同意后通过 Skills CLI 更新，同时保留备份。
- `scripts/repo_probe.py`：只读检查代码库及本地智能体工具。
- `scripts/state_board.py`：可选的本地任务状态看板。

该流程支持每个代码库最多 50 个同时分配的 worktree，实际数量仍受项目和机器资源限制。Worktree 不是安全隔离边界。

## 环境要求

- Git 和 Python 3。辅助脚本仅使用 Python 标准库。
- Herdr TUI，用于控制 Herdr 工作区和智能体。
- Codex CLI、Claude Code CLI，或两者，取决于计划使用的智能体。

Herdr 控制命令必须在 `HERDR_ENV=1` 的 Herdr TUI 面板中运行。本技能不会替你安装 Herdr 或启动智能体会话。

## 安装到项目

克隆本仓库，然后运行安装脚本，并将 `--repo` 指向要使用该技能的项目。请从可信的本地克隆运行；不要下载发行包后直接执行其中的安装脚本。

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

默认情况下，脚本会把技能分别复制到 `.agents/skills/`（Codex）和 `.claude/skills/`（Claude Code）。可用 `--agents codex` 或 `--agents claude` 只选择一个 CLI。添加 `--link-instructions` 可在保留现有内容的前提下，将可选的简短说明追加到 `AGENTS.md`，并让 `CLAUDE.md` 导入该文件。使用 `--dry-run` 可预览变更。

安装后，如有需要，请重新启动 Codex 或 Claude 会话，然后让智能体在任务中使用 `herdr-worktree-orchestrator`。要使用 Herdr 控制功能，请从 Herdr TUI 面板启动该智能体。

## 检查更新并确认安装

使用技能时，它最多每 24 小时检查一次 GitHub。检查会显示已安装版本（或 `unrecorded`）、最新稳定版和发行说明，不会修改文件。手动检查：

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

查看变更后，批准要安装的确切版本：

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version 0.0.4
```

批准后，脚本会把现有技能目录备份到 Git 元数据中，并调用 [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)，固定安装已批准的发行标签。它不会运行从发行包下载的 `install_project.py`。使用 `--scope global` 更新用户级技能，使用 `--agents codex` 或 `--agents claude` 只更新一个 CLI，使用 `--force-check` 忽略 24 小时缓存。如果最新版本在确认前发生变化，脚本会停止并要求重新批准。Skills CLI 失败时会恢复之前的目录，并保留备份。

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
