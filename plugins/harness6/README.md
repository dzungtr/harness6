# harness6 — Claude Code & Codex Plugin

harness6 ships the harness6 workflow skills and a local infrastructure stack
(SigNoz observability, Graphiti temporal
memory, Principle Graph knowledge memory) as a self-contained plugin under
`plugins/harness6/`. It installs identically into Claude Code and Codex from the
same git repository; the same `skills/` and `infrastructure/` tree ships to both
harnesses with no duplication.

## What ships

| Path | Purpose |
|------|---------|
| `skills/` | Workflow skills: `design-session`, `scope-review`, `agentic-memory-*`, `memory-query`, `memory-index`, `memsearch-*`, `report`, `init`, `autobot`, `signoz-self-improvement-queries`, `signoz-session-lookback-queries`, `signoz-token-cost-queries`, `pr-merged-cleanup`, `release` |
| `infrastructure/` | Docker Compose stack + configs (SigNoz, OTel collector, Graphiti memory, Principle Graph) |
| `hooks/` | `SessionStart` hook (Codex + Claude Code) + bundled `references/harness6.md` |
| `.codex-plugin/plugin.json` | Codex plugin manifest |
| `.claude-plugin/plugin.json` | Claude Code plugin manifest |

After a fresh install, run the **`init`** skill — it scaffolds
`infrastructure/.env` from `.env.example`, brings up the shared compose stack,
and waits for the SigNoz healthcheck. Once the stack is up:

- SigNoz UI: <http://localhost:8080> (OTLP via the in-stack collector)

## Memory

| Kind | Backed by | Skills |
|------|-----------|--------|
| Knowledge memory: what was decided or is known | Principle Graph (pg), MCP server `principle-graph` | `memory-query` reads the graph; `memory-index` sends docs to it |
| Temporal memory: where the work stands | Graphiti, MCP server `memory` | `agentic-memory-read`, `agentic-memory-write` |

`init` sets pg up (Compose only). Indexing calls paid models and cannot be
undone. The `memsearch-*` skills still work for repos that use them.

## Installation

### Claude Code

```sh
claude plugin marketplace add dzungtr/harness6
claude plugin install harness6
```

### Codex

```sh
codex plugin marketplace add dzungtr/harness6
codex plugin install harness6
```

## Plugin structure

```
plugins/harness6/
├── .codex-plugin/
│   └── plugin.json                 # Codex manifest (skills: ./skills/)
├── .claude-plugin/
│   └── plugin.json                 # Claude Code manifest (skills: ./skills)
├── skills/                         # workflow skills (17 dirs)
├── infrastructure/                 # docker-compose.yml, .env.example, signoz/
├── hooks/                          # SessionStart hook (Codex + Claude Code)
│   ├── hooks.json                  # shared hooks config, auto-discovered by both agents
│   ├── loader.py                   # shared stdlib-only loader, +x
│   ├── validate.py                 # plugin self-check (8 checks)
│   ├── test_loader.py              # loader unit tests
│   ├── test_validate.py            # self-check unit tests
│   └── references/harness6.md      # bundled operating instructions
├── README.md                       # this file
└── CHANGELOG.md                    # per-version notes
```

The `"skills"` path in both manifests resolves relative to the plugin directory,
so the move from repo-root-native layouts (ADR 0005) to the `plugins/harness6/`
subfolder (ADR 0007) requires no install-side change.

## Plugin-root resolution

`init` resolves its root from `PLUGIN_ROOT` (Codex) or
`CLAUDE_PLUGIN_ROOT` (Claude Code), then expects `infrastructure/` directly
under that root. Both harnesses set the env var to the installed plugin's own
directory, so the relocation is transparent to the skill.

## SessionStart hook

Every Codex or Claude Code session with `harness6` installed starts with the
plugin-bundled operating instructions automatically loaded into context. The
hook reads `plugins/harness6/hooks/references/harness6.md` (a verbatim copy
of the harness6 operating rules) and emits it as `additionalContext` on the
`SessionStart` event. Both harnesses consume the same JSON shape, so a single
loader at `plugins/harness6/hooks/loader.py` serves both.

- **Bundled instructions** live at
  `plugins/harness6/hooks/references/harness6.md`. Update there if you change
  the operating instructions — both harnesses pick them up on the next
  session start after `plugin update harness6` (or a fresh install).
- **Failure mode**: if the bundled file is missing or unreadable, the hook
  emits no JSON, prints a single-line warning to stderr, and exits 0. The
  session still starts normally — the hook never blocks it.
- **Size cap**: a soft warning fires to stderr when the file exceeds 32 KiB,
  but the file is still injected in full (no truncation).
- **Enablement**:
  - **Codex**: the hook is auto-discovered. Open Codex and run `/hooks`,
    locate the `harness6` SessionStart entry, and approve it.
  - **Claude Code**: the plugin manifest declares the hook path. Set the
    project to `trust_level = "trusted"` in `~/.claude/settings.json` (or the
    project's `.claude/settings.json`) so Claude Code will run it.

If you maintain a repo-level `CLAUDE.md` or `AGENTS.md`, prefer the bundled
`hooks/references/harness6.md` and delete the repo-level copy — having two
instruction sources causes drift.

## Related

- Sibling plugin: `plugins/auto-review/` — LLM auto-review hook for Codex
  `PermissionRequest` events.
- Design history: `docs/adr/0005-harness5-plugin-distribution.md` (original
  root-native decision) and `docs/adr/0007-multi-plugin-layout.md` (this
  refactor).
