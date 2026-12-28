# ADR-0009: Principle Graph as the Knowledge Memory
**Status:** Accepted   **Date:** 2026-12-28

## Context

Knowledge Memory answers questions about decisions, constraints and terms. Chunk search over one
collection per repo cannot relate a claim in one repo to a claim in another repo or in an outside
document.

## Decision

Principle Graph (pg) is harness6's Knowledge Memory. It runs in the Compose stack with a Neo4j of
its own, and one graph holds every Source: docs from all repos, and outside documents.

- **Access is through pg's MCP tools.** The `memory-query` skill reads. The `memory-index` skill
  writes, passing the full file content to pg's `ingest` tool.
- **A repo file's Source id is `<owner>/<repo>/<path>`.** This is the only place repo identity is
  kept, because the graph has no namespaces.
- **All setup is in the `init` skill.**
- **The server is published on `127.0.0.1` only**, because `pg serve` has no authentication and an
  ingest cannot be undone. The database publishes no ports.
- **memsearch stays installed and working** for repos that use it. The harness6 guideline directs
  agents to Knowledge Memory.

Graphiti remains the Temporal Memory (ADR 0003).

## Considered Options

**Share Graphiti's Neo4j.** Rejected: both use the `Entity` label, and pg enforces a unique name and
type on it. Neo4j Community has one user database per server.

**One graph per repo, or a repo filter.** Rejected: cross-checking claims across repos and outside
documents is the purpose.

**Use the `pg` CLI from skills.** Rejected: it needs an install and exported settings in every
agent's shell, and it names a Source by filename only, so two repos' `CONTEXT.md` files would merge.

**Send file paths instead of content.** Rejected: it needs a change in pg. The accepted cost is that
the model writes out each file it indexes.

**Deploy on Kubernetes as well.** Rejected for now: a server without authentication needs a network
policy there.

## Consequences

- Re-indexing an edited file updates matching claims. Claims removed from the file, or superseded by
  another document, stay in the graph. Check the current file before relying on a decision.
- Indexing a file costs model credit and can take from minutes to over an hour.
- Answers can include claims from other repos. The Source id shows where each claim came from.
