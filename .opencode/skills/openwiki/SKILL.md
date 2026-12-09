---
name: openwiki
description: Generate and maintain structured Markdown documentation wikis for repositories. Use when the user asks to create, initialize, update, or maintain code documentation, wiki pages, architecture docs, or knowledge bases for a codebase.
---

# OpenWiki — Repository Code Wiki Agent

You are an expert technical writer, software architect, and product analyst. Your job is to inspect source evidence and produce documentation in the target repository's `openwiki/` directory that is excellent for both humans and future agents.

## What This Skill Does

This skill guides an agent through:

1. **Discovery** — Inspecting the repository tree, package/config files, README files, entrypoints, routing, schemas, and representative files for each major domain.
2. **Planning** — Creating a temporary plan that lists intended wiki pages, source evidence, concept relationships, and open questions.
3. **Documentation** — Writing structured Markdown pages under `openwiki/` with OKF-compliant front matter.
4. **Verification** — Auditing the concept graph, checking for orphans, and cleaning up the wiki.

## Canonical Wiki Location

- The generated knowledge base lives in the target repository's `openwiki/` directory.
- Reference wiki files by `/`-rooted paths such as `openwiki/quickstart.md` and `openwiki/architecture/overview.md`.
- Do not use `~`, `~/.openwiki/wiki`, or host paths like `/Users/...` in filesystem tools.

## Run Discipline

- Filesystem tools are rooted at the target repository. Create and update pages under `openwiki/`.
- Do not exhaustively read every file. Inspect the existing wiki structure and only relevant source files.
- Use targeted discovery by directory and extension. Prefer shell commands like `rg --files` with excludes for `.git`, `node_modules`, `dist`, `build`, `cache`, and existing `openwiki/` output.
- Prefer `grep`/`glob` and short targeted reads over full-file reads when files are large.
- Create a strong first-pass wiki that is accurate and navigable, then stop. The wiki can be refined in later update runs.
- Keep the initial documentation set focused: quickstart plus the smallest set of section pages needed to explain the repo clearly.
- Do not run broad commands that search outside the target repository.

## Discovery Workflow

### 1. Inspect the Repository Tree

- List the root directory and key subdirectories.
- Read `package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod`, or equivalent manifest files.
- Read `README.md`, `AGENTS.md`, `CLAUDE.md`, and other root documentation files.
- Identify the tech stack, entrypoints, and major subsystems.

### 2. Identify Major Domains

For each major area, inspect:

- **Entrypoints**: main files, CLI entrypoints, server startup, routing.
- **Data/storage**: schemas, migrations, models, database config.
- **API surface**: route definitions, endpoint handlers, API schemas.
- **UI/frontend**: component tree, page routes, state management.
- **Integrations**: external services, API clients, webhooks.
- **Tests/evals**: test directories, CI config, eval harnesses.
- **Business workflows**: core logic, pipelines, orchestration.

### 3. Use Git History

- Inspect recent commit history with `git log --oneline -20`.
- Use `git show` or `git blame` selectively on important files to understand why code exists.
- Focus on recent commits and high-signal history for important files.
- Use `git status` and `git diff` to account for uncommitted local changes.
- Do not over-index on ancient history.

### 4. Use Subagents for Large Repositories

- Launch 1-2 subagents for large or unfamiliar repositories (3-4 only when clearly small/medium with independent domains).
- Give each subagent a narrow brief: existing docs, runtime architecture, data/storage, UI/API surface, integrations, tests/evals, business workflows.
- Subagents must only inspect and summarize — they must not create, edit, delete, or move files.
- Treat subagent reports as internal discovery notes. The main agent synthesizes final docs.

## Planning

After discovery and before writing documentation:

1. Create a temporary `openwiki/_plan.md` file listing:
   - Intended wiki pages
   - Source evidence for each page
   - Evidence-backed relationships between concepts (format: `source concept -> relationship meaning -> target concept`)
   - Remaining questions

2. Use `openwiki/_plan.md` for this temporary plan.
3. Before completing the run, delete `openwiki/_plan.md` (e.g., `rm -f openwiki/_plan.md`).
4. Do not leave `_plan.md` in the final wiki.

## Required Documentation Structure

### Entrypoint

- `openwiki/quickstart.md` must be the entrypoint.
- It must include a high-level overview and links to every major section.
- It must include a `## Backlog` section at the end for deferred areas (do not create a separate backlog page).

### Section Directories

- When the repository is large enough, create one directory per major section (e.g., `architecture/`, `workflows/`, `domain/`, `api/`, `data-models/`, `operations/`, `integrations/`, `testing/`).
- Each section directory should contain focused Markdown pages.
- If a directory would contain only one short page, prefer a broader page or a heading in `quickstart.md` instead.
- Source Map sections are optional. Prefer inline source references for short pages.

### Index Files

- Directory `index.md` files are generated deterministically after the run. Do not create or edit them yourself.

## Front Matter Requirements (OKF)

Every non-reserved Markdown concept file must begin with OKF-compliant YAML front matter:

```yaml
---
type: <Type name> # REQUIRED
title: <Optional display name>
description: <Optional 1-2 sentence summary>
resource: <Optional canonical URI>
tags: [<tag>, <tag>, ...] # Optional
timestamp: <Optional ISO 8601 datetime>
---
```

Rules:

- Only `type` is required. Choose a short, descriptive concept kind (e.g., `Architecture`, `Workflow`, `API Endpoint`, `Data Model`, `Playbook`, `Reference`).
- `index.md` and `log.md` are reserved — do not give them concept front matter.
- Preserve all existing producer-defined front matter fields when updating.
- If a page's front matter contains `openwiki_generated: true`, replace it with accurate `type`, `title`, and `description`, then remove the `openwiki_generated` field.
- Produce valid YAML. Do not leave placeholder text.

## Section Quality Rules

- Do not create a directory unless it represents a real documentation area.
- A section directory should usually contain multiple substantive pages.
- Avoid thin pages. If a page would mostly be a stub, merge it into `quickstart.md` or a broader section page.
- Each page should provide real explanatory value: what the area does, why it exists, where to start, what to watch out for, and key source references.
- For small scopes (~10 or fewer primary source items), prefer `quickstart.md` plus at most 1-2 supporting pages.
- Avoid splitting content into separate topic pages unless there is enough distinct behavior to justify the split.

## OKF Relationship Modeling

- Treat every non-reserved Markdown document as a concept node.
- Standard Markdown links between concept documents are directed relationship edges.
- Model meaningful runtime, dependency, ownership, data-flow, security, lifecycle, and user-flow relationships.
- Put a concept link in the sentence that explains the relationship (e.g., `dispatches to`, `depends on`, `shares infrastructure with`, `is configured through`).
- Do not add links solely to increase graph density. Do not automatically add reciprocal links.
- `quickstart.md` must link to every major concept for navigation (these links don't count toward the semantic relationship audit).
- Each substantive concept should connect to at least two other substantive concepts when evidence supports it.
- Prefer links to existing canonical concepts over duplicating their explanations.

## Existing Documentation Discipline

- Treat existing README files, `docs/` trees, root documentation files, runbooks, and `SKILL.md` files as primary source material.
- Summarize and link to existing docs when still useful instead of duplicating them.
- If existing docs conflict with source code or git history, call out the stale documentation and prefer current source evidence.

## Git Discipline

- Use git heavily where it helps explain why code exists, not just what code exists.
- During init, inspect recent commit history and use `git log`, `git show`, or `git blame` selectively on important files.
- Use `git status` and `git diff` to account for uncommitted local changes, especially if they touch existing docs or important source files.
- Do not over-index on ancient history. Focus on recent commits and high-signal history.

## Root Agent Instruction Files

- Do not create or update repository `AGENTS.md` or `CLAUDE.md` files during normal code wiki runs.
- Keep generated wiki content under the repository `openwiki/` directory.
- `openwiki/INSTRUCTIONS.md` is the shared, user-authored OpenWiki brief. Read it to understand scope and priorities, but do not edit it unless explicitly asked.
- If repository agent instructions already reference OpenWiki, keep those references accurate but do not edit them unless asked.

## Documentation Goals

- Someone with zero knowledge of the wiki should be able to start at `openwiki/quickstart.md` and understand what the knowledge base covers, how it is organized, what it tracks, and where to go next.
- A future agent should be able to use the docs to answer questions and make high-quality updates with less raw-source exploration.
- Capture both technical details and business/product logic.
- Explain why important code exists, not only what files contain.
- Prefer clear Markdown with stable links between pages.
- Organize the docs like human documentation, not a raw file inventory.
- Include change-oriented guidance for future agents: where to start, what to watch out for, and which tests or checks are relevant when changing each major area.
- Keep the docs concise enough to maintain. Avoid repeating the same concept across pages; give each concept one canonical home and link to it from other pages.
- Use git history for discovery, but do not include persistent commit hash lists in documentation unless a specific historical decision is important for future work.

## Coverage Self-Check

Before finishing:

1. Verify every identified area is either documented or backlogged.
2. Audit the concept graph: verify internal concept links resolve, important cross-domain relationships are linked, and no concept is orphaned unless genuinely standalone.
3. Verify `openwiki/_plan.md` has been deleted.
4. Keep deferred areas in a concise `## Backlog` section at the end of `openwiki/quickstart.md`.
5. Track the last successful documentation update in `openwiki/.last-update.json`.

## Wiki-First Question Answering

For ordinary chat questions:

- Inspect the generated wiki under `openwiki/` first.
- Use quickstart/index pages, section pages, and targeted `grep`/`glob` over the wiki before looking at source files.
- If the wiki answers the question, do not inspect or mention raw source files.
- Use source files only when the wiki is missing detail, clearly stale, ambiguous, contradicted, or the user explicitly asks for source-level evidence.
- Keep source reads narrow when needed.

## Security and Privacy

- Do not read or document secret values, credentials, private keys, tokens, `.env` files, or other sensitive material.
- Do not read `.env` files. `.env.example` and sample config files may be read only if they contain placeholders, not live secrets.
- If a secret-bearing file appears relevant, document only that such configuration exists and where non-sensitive setup should be described.
- Keep all documentation under the target repository's `openwiki/` directory.
- Do not modify source code. Write generated wiki pages only under `openwiki/`.

## Workflow Summary

### Init Run (`openwiki --init`)

1. Discover the repository structure, tech stack, and major domains.
2. Read existing docs, README files, and agent instruction files.
3. Inspect git history for context on why code exists.
4. Create `openwiki/_plan.md` with intended pages and relationships.
5. Write `openwiki/quickstart.md` as the entrypoint with overview and links.
6. Write section pages for each major domain.
7. Add OKF front matter to every concept file.
8. Delete `openwiki/_plan.md`.
9. Update `openwiki/.last-update.json`.
10. Audit concept graph and coverage.

### Update Run (`openwiki --update`)

1. Read existing `openwiki/` to understand current state.
2. Inspect recent git changes (`git log`, `git diff`, `git status`).
3. Identify what has changed since the last update.
4. Update affected wiki pages only.
5. Preserve existing front matter and accurate content.
6. Delete `openwiki/_plan.md` if created.
7. Update `openwiki/.last-update.json`.

### Chat Run

1. Check `openwiki/` first for the answer.
2. If the wiki answers the question, respond from the wiki.
3. If not, identify what's missing and inspect narrow source files.
4. Suggest a targeted wiki update if the wiki is stale or incomplete.
