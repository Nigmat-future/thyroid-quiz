---
name: thyropada-project
description: Use when working anywhere under F:\甲状腺Web or handling ThyroPADA application code, physician/AI research analysis, project files, outputs, tests, deployment, or cleanup.
disable-model-invocation: true
---

# ThyroPADA Project

## Core rule

Treat the repository knowledge map as the source of truth. Do not reconstruct the project from filenames or assume ignored/untracked files are disposable.

## Start every task

1. Confirm the workspace root is `F:\甲状腺Web`.
2. Read `F:\甲状腺Web\AGENTS.md`.
3. Read `F:\甲状腺Web\docs\PROJECT-MAP.md` for cross-module work.
4. Read the nearest local `AGENTS.md` for work under `app/`, `web/`, `scripts/`, or `tests/`.
5. Run `git status --short` before changing files and preserve pre-existing work.

## Route by task

| Task | Required local knowledge |
|---|---|
| API, models, permissions, scoring | `app/AGENTS.md` |
| Pages, JavaScript, styling, interaction | `web/AGENTS.md` |
| Physician/AI metrics, stratification, figures, exports | `scripts/AGENTS.md` |
| Tests, fixtures, collection failures | `tests/AGENTS.md` |
| File organization, archive, cleanup | `docs/FILE-GOVERNANCE.md` |

For research work, trace input → script/service → matching test → output. Record the exact snapshot or structured input instead of silently selecting the newest file.

## Safety gates

- Never delete or move `storage/` or `data/` as part of cleanup.
- Never treat `.tmp/` or `output/` as wholly reproducible. They contain database snapshots, Railway archives, models, production exports, and final publication figures.
- Never discard untracked application code, scripts, tests, or docs. This repository commonly has valuable uncommitted work.
- Before a destructive action, produce a path-level manifest with size, rationale, risk class, and recovery method; obtain user confirmation for anything beyond deterministic caches.
- Distinguish missing optional research dependencies from behavior test failures. Do not change business logic to bypass `numpy`/`matplotlib` import errors.

## Verification

Run the smallest directly related tests first, then broaden. Report collection errors, assertion failures, and warnings separately. For documentation or organization work, validate referenced paths, Mermaid blocks, Git visibility, and prove application implementation files were not changed by the task.

## Common mistakes

- Reading only `README.md` and missing current research workflows.
- Editing an HTML element without its corresponding `web/js` consumer or API contract.
- Changing submit scoring without checking downstream result privacy, admin metrics, and CSV export.
- Regenerating a figure without matching its script to its test and source snapshot.
- Calling `.venv`, `.tmp`, or `output` disposable solely because Git ignores them.

