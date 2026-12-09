---
name: okf-writer
description: Write or update knowledge documents in OKF (Open Knowledge Format) under the openwiki/ directory. Use when the user asks to document a concept, table, dataset, API endpoint, metric, playbook, or reference; when they mention "OKF", "openwiki", "knowledge bundle", or "concept document"; or when they ask to add/update markdown docs with YAML frontmatter describing an asset's metadata, schema, or context.
---

# OKF Writer

Use this skill to author and update knowledge documents in **Open Knowledge
Format (OKF) v0.1** under the `openwiki/` directory of this project.

OKF is a minimal, human- and agent-friendly format: a directory tree of
markdown files, each with a small YAML frontmatter block and a free-form
markdown body. No schema registry, no tooling required.

## 1. Where to write

All OKF content lives under `openwiki/` at the project root. Treat
`openwiki/` as the **knowledge bundle** — the unit of distribution.

```
openwiki/
├── index.md                      # Optional. Directory listing (progressive disclosure).
├── log.md                        # Optional. Chronological update history.
├── <concept>.md                  # A concept at the bundle root.
└── <subdirectory>/               # Subdirectories group related concepts.
    ├── index.md
    └── <concept>.md
```

Pick subdirectory structure based on what makes the knowledge browsable.
Common groupings: `tables/`, `datasets/`, `metrics/`, `endpoints/`,
`playbooks/`, `references/`. Do not invent a fixed taxonomy — organize for
the topic at hand.

### Reserved filenames (MUST NOT be used for concept docs)

| Filename     | Purpose                                          |
|--------------|--------------------------------------------------|
| `index.md`   | Directory listing. See §6 below.                 |
| `log.md`     | Update history. See §7 below.                    |

All other `.md` files are concept documents.

## 2. Concept document structure

Every concept is a UTF-8 markdown file with two parts:

1. A YAML frontmatter block delimited by `---` on its own line at the start
   and a closing `---` on its own line.
2. A markdown body after the frontmatter.

### 2.1 Frontmatter

```yaml
---
type: <Type name>                  # REQUIRED
title: <Optional display name>
description: <Optional one-line summary>
resource: <Optional canonical URI for the underlying asset>
tags: [<tag>, <tag>, ...]          # Optional
timestamp: <ISO 8601 datetime>     # Optional last-modified time
# ... other producer-defined key/value pairs
---
```

**Required:**

- `type` — A short, descriptive string identifying the kind of concept.
  Consumers use this for routing/filtering. Example values: `BigQuery Table`,
  `BigQuery Dataset`, `API Endpoint`, `Metric`, `Playbook`, `Reference`.
  Type values are NOT registered centrally. Pick values that are descriptive
  and self-explanatory. Consumers MUST tolerate unknown types.

**Recommended (in priority order):**

- `title` — Human-readable display name. If omitted, consumers MAY derive one
  from the filename.
- `description` — A single sentence summarizing the concept. Used by
  `index.md` generators, search snippets, and previews.
- `resource` — A URI uniquely identifying the underlying asset. Omit for
  concepts describing abstract ideas rather than physical resources.
- `tags` — YAML list of short strings for cross-cutting categorization.
- `timestamp` — ISO 8601 datetime of last meaningful change (e.g.
  `2026-07-21T10:30:00Z`).

**Extensions:** Producers MAY include any additional keys. Consumers SHOULD
preserve unknown keys when round-tripping and SHOULD NOT reject documents with
unrecognized fields. Add domain-specific keys freely.

### 2.2 Body

Standard markdown. Prefer structural markdown — headings, lists, tables,
fenced code blocks — over freeform prose, since structure aids both human
reading and agent retrieval.

No required body sections. The following heading conventions SHOULD be used
when applicable:

| Heading        | Purpose                                                 |
|----------------|---------------------------------------------------------|
| `# Schema`     | Structured description of an asset's columns/fields.   |
| `# Examples`   | Concrete usage examples, often as fenced code blocks.   |
| `# Citations`  | External sources backing claims in the body. See §8.   |

Other useful headings are fine: `# Joins`, `# Trigger`, `# Steps`, `# Notes`,
etc. — choose what fits the concept.

### 2.3 Example: a concept bound to a resource

```markdown
---
type: BigQuery Table
title: Customer Orders
description: One row per completed customer order across all channels.
resource: https://console.cloud.google.com/bigquery?p=acme&d=sales&t=orders
tags: [sales, orders, revenue]
timestamp: 2026-05-28T14:30:00Z
---

# Schema

| Column        | Type      | Description                              |
|---------------|-----------|------------------------------------------|
| `order_id`    | STRING    | Globally unique order identifier.        |
| `customer_id` | STRING    | Foreign key into [customers](/tables/customers.md). |
| `total_usd`   | NUMERIC   | Order total in US dollars.               |
| `placed_at`   | TIMESTAMP | When the customer submitted the order.   |

# Joins

Joined with [customers](/tables/customers.md) on `customer_id`.

# Citations

[1] [BigQuery table schema](https://console.cloud.google.com/bigquery?p=acme&d=sales&t=orders)
```

### 2.4 Example: a concept not bound to a resource

```markdown
---
type: Playbook
title: Incident response — data freshness alert
description: Steps to triage a freshness alert on the orders pipeline.
tags: [oncall, incident]
timestamp: 2026-04-12T09:00:00Z
---

# Trigger

A freshness alert fires when `orders` lags more than 30 minutes behind
its expected SLA. See the [orders table](/tables/orders.md).

# Steps

1. Check the [ingestion job dashboard](https://example.com/dash).
2. ...
```

## 3. Cross-linking

Concepts MAY link to other concepts using standard markdown links. Two forms:

### 3.1 Absolute (bundle-relative) links — RECOMMENDED

Begin with `/`, interpreted relative to the `openwiki/` bundle root.

```markdown
See the [customers table](/tables/customers.md) for the join key.
```

This is the recommended form because it is stable when documents are moved
within their subdirectory.

### 3.2 Relative links

Standard markdown relative paths.

```markdown
See the [neighboring concept](./other.md).
```

### 3.3 Link semantics

A link from concept A to concept B asserts a *relationship*. The specific kind
(parent/child, references, joins-with, depends-on) is conveyed by the
surrounding prose, not by the link itself. Consumers that build a graph view
typically treat all links as directed edges of an untyped relationship.

**Tolerate broken links.** A link whose target does not exist in the bundle is
not malformed; it may simply represent not-yet-written knowledge. Link to
concepts that don't exist yet when it makes sense to anticipate them.

## 4. Index Files (`index.md`)

An `index.md` file MAY appear in any directory, including the bundle root.
It enumerates the directory's contents to support **progressive disclosure**
— letting a human or agent see what is available before opening individual
documents.

Index files contain **no frontmatter** (the only exception: the bundle-root
`index.md` MAY include an `okf_version` field — see §11). The body uses one
or more sections, each grouping concepts under a heading:

```markdown
# Section / Group Heading

* [Title 1](relative-url-1) - short description of item 1
* [Title 2](relative-url-2) - short description of item 2

# Another Section

* [Subdirectory](subdir/) - short description of the subdirectory
```

Entries SHOULD include the description from the linked concept's frontmatter.
When creating a new concept in a directory that has an `index.md`, update the
index to reference it. If no index exists, consider creating one when a
directory grows beyond a handful of concepts.

## 5. Log Files (`log.md`, optional)

A `log.md` file MAY appear at any level to record the history of changes to
that scope. Format: a flat list of date-grouped entries, newest first.

```markdown
# Directory Update Log

## 2026-05-22
* **Update**: Added new BigQuery table reference for [Customer Metrics](/tables/customer-metrics.md).
* **Creation**: Established the [Dataplex Playbook](/playbooks/dataplex.md).

## 2026-05-15
* **Initialization**: Created foundational directory structure.
* **Update**: Added progressive-disclosure guidelines to the root [index](/index.md).
```

Date headings MUST use ISO 8601 `YYYY-MM-DD` form. The leading bold word
(`**Update**`, `**Creation**`, `**Deprecation**`) is a convention, not
required.

When making meaningful changes, append an entry to the relevant `log.md`
(creating one at the bundle root if none exists).

## 6. Citations

When a concept's body makes claims sourced from external material, list those
sources under a `# Citations` heading at the bottom of the document, numbered:

```markdown
# Citations

[1] [BigQuery public dataset announcement](https://cloud.google.com/blog/products/data-analytics/...)
[2] [Internal data quality runbook](https://wiki.acme.internal/data/quality)
```

Citation links MAY be absolute URLs, bundle-relative paths, or paths into a
`references/` subdirectory that mirrors external material as first-class OKF
concepts.

## 7. Conformance

A bundle under `openwiki/` is **conformant** with OKF v0.1 if:

1. Every non-reserved `.md` file in the tree contains a parseable YAML
   frontmatter block.
2. Every frontmatter block contains a non-empty `type` field.
3. Every reserved filename (`index.md`, `log.md`) follows the structure in
   §4 and §5 when present.

Consumers MUST NOT reject a bundle because of: missing optional frontmatter
fields; unknown `type` values; unknown additional frontmatter keys; broken
cross-links; or missing `index.md` files. Write permissively and tolerate
incomplete states.

## 8. Versioning

The bundle MAY declare its OKF version by including `okf_version: "0.1"` in
the bundle-root `index.md` frontmatter block (the only place frontmatter is
permitted in an `index.md`). When creating or substantially editing the root
`openwiki/index.md`, include:

```markdown
---
okf_version: "0.1"
---
```

Consumers that do not understand the declared version SHOULD attempt
best-effort consumption rather than refusing the bundle.

## 9. Workflow when writing for the user

When the user asks you to document something under `openwiki/`:

1. **Determine the concept.** What is it — a table, dataset, endpoint, metric,
   playbook, reference? Decide on a `type` value and a filename.
2. **Pick the location.** Place the file in an appropriate subdirectory
   (`openwiki/tables/`, `openwiki/endpoints/`, etc.). Create the subdirectory
   if needed.
3. **Gather the metadata.** Ask the user for `title`, `description`,
   `resource` (if applicable), and `tags` if not provided. Set `timestamp` to
   the current UTC datetime.
4. **Write the frontmatter.** Always include `type`. Include the recommended
   fields when known. `type` is required; never omit it.
5. **Write the body.** Use structural markdown. Use `# Schema` for tables/
   APIs, `# Examples` for usage, `# Citations` for external sources. Add
   other `#`-prefixed sections as appropriate.
6. **Cross-link.** Link to related concepts using bundle-relative `/...`
   links, even if the target does not exist yet. This anticipates future
   knowledge and is valid OKF.
7. **Update the index.** If the directory has an `index.md`, add an entry
   pointing to the new concept. If the directory now has several concepts
   and no index, create one.
8. **Append to `log.md`.** Add an entry to the nearest `log.md` (creating one
   at the bundle root if none exists) under the current ISO date heading.
9. **Validate conformance.** Confirm every new concept file has a `type` in
   its frontmatter and that reserved filenames follow §4/§5.

## 10. Quick checklist before saving a concept file

- [ ] Filename is not `index.md` or `log.md`.
- [ ] Frontmatter is delimited by `---` lines and parses as YAML.
- [ ] `type` is present and non-empty.
- [ ] `timestamp` is ISO 8601 (e.g. `2026-07-21T10:30:00Z`) if included.
- [ ] `tags` is a YAML list (e.g. `[sales, orders]`) if included.
- [ ] Links use bundle-relative `/path/to/concept.md` form when possible.
- [ ] External claims are backed under a `# Citations` heading.
- [ ] `index.md` in the same directory references the new concept.
- [ ] `log.md` has a new entry for the change.
