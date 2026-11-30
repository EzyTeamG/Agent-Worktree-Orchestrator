---
name: studio-software-engineering
description: Deliver product changes across engineering teams A, B, and C. Use for backend, frontend, full-stack, mobile when needed, integration, performance, CI/CD, and technical reviews.
---

# Software Engineering

- **EMP-004 Head of Engineering** — Allocate product ownership, engineering standards, shared changes, and long-term technical debt. Appoint one operator per product for CI/CD and operations.
- **EMP-005 Engineering Manager** — Manage capacity, assignments, and delivery for **A and B**. **EMP-006 Engineering Manager** covers **C**.
- **EMP-007 / 016 / 025 Technical Leads** — Lead A / B / C, respectively. Break scope into independently testable tickets, agree on file ownership, review changes, and monitor assigned worktrees.
- **Backend** — A 008–010, B 017–019, C 026–027. Own APIs, business logic, persistence and migrations, integrations, and backend tests.
- **Frontend** — A 011–012, B 020–021, C 028–029. Implement UX and API contracts. Verify responsive layout, keyboard use, RTL/LTR when relevant, and errors.
- **Full Stack** — A 013–015, B 022–024, C 030–032. Deliver end-to-end slices across frontend and backend. Own cross-platform mobile work when needed and feasible.

Work from the assigned base in the reserved worktree. Read repository rules and current interfaces. Keep shared contracts, schema, and lockfiles under their named owner. Implement and test the requested paths, preserving supported behavior. Handoff a diff or SHA, commands and test outcomes, compatibility, and outstanding risks. Supply a pinned candidate to QA. Coordinate deployment and recovery with the authorized release owner.
