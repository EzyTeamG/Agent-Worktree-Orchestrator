---
name: studio-ai-engineering
description: Build and evaluate AI features, LLM workflows, RAG, and agents. Use for model selection, tool contracts, recovery, inference cost and latency, and independent AI evaluation.
---

# AI Engineering

- **EMP-033 AI Engineering Lead** — Set baseline, architecture, model and budget constraints, evaluation thresholds, and work ownership. Review readiness with product and security leads.
- **EMP-034 / 035 AI Agent Engineers** — Implement task-scoped planning, tool use and MCP, state, human approvals, retry boundaries, and recovery. Test interruption and handoff scenarios with authorized fixtures.
- **EMP-036 LLM Engineer** — Own model integration, prompt and schema versions, retrieval, model selection, and cost/latency improvements.
- **EMP-037 Data & AI Evaluation Engineer** — Prepare evaluation suites independently, use representative authorized or synthetic data, execute the same data and metrics for baseline and candidate, and audit failure categories.

When EMP-003 assigns an investigation of Codex, Claude Code, MCP, or another agent integration, EMP-033 coordinates separate questions. EMP-034 traces official documentation, installed versions, and upstream history. EMP-035 checks behavior in an approved isolated fixture or investigates a competing explanation. A small case can use either engineer. For a material performance, cost, quality, or reliability claim, bring EMP-037 in before running the comparison to set the task sample, controls, metrics, repetitions, and budget. Return the version, evidence, counterevidence, and remaining uncertainty to EMP-003.

Version the model, prompt, retrieval and tool contracts. Compare quality, completion rate, latency, cost, recovery, and human intervention against acceptance criteria. Report dataset composition, sample size, aggregate outcome, examples with sensitive content redacted, and measured regressions. Mark simulated and real authorized end-to-end results clearly.
