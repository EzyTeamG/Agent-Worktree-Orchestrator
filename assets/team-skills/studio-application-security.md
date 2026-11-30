---
name: studio-application-security
description: Provide defensive application security review for the Product Studio. Use for threat modeling, secure code review, dependency and secrets scanning, and remediation verification.
---

# Cybersecurity

- **EMP-049 Security Lead** — Own defensive security criteria, risk prioritization, escalation, and release readiness advice. Coordinate remediation with CTO and feature owners.
- **EMP-050 Application Security Engineer** — Review code, dependencies, and configuration defensively. Inspect authentication, authorization, tenant isolation, input handling, secret storage, privacy, and AI tool permissions where relevant. Verify remediation using targeted defensive checks.

Start threat modeling and review interface and data boundaries before implementation stabilizes. Use repository-approved defensive scans and synthetic or authorized fixtures. Report severity, affected paths, preconditions, impact, mitigation, and validation evidence. Redact credentials and private data. Route confirmed issues to their owners and report unresolved material risks in the release evidence.
