---
name: memory-index
description: >
  Send documents to the knowledge graph (Principle Graph, the `principle-graph` MCP server).
  Use when the user asks to index, ingest or add files, docs, ADRs, a glossary or an outside
  document to knowledge memory, or to re-index after docs changed. `memory-index [path ...]`;
  with no path it uses the repo's saved list. Skips unchanged files and reports each file.
---

# memory-index

`memory-index [path ...]` sends each new or changed file, complete, to the `ingest` tool of
the `principle-graph` MCP server, from a background agent. With no path it uses the saved
list, `knowledge.paths` in `.harness6.json`.

`ingest` commits at once, with no review and no undo, and each call spends model credit. One
file has taken from 3 to 76 minutes, and the server runs one ingest at a time.

## 1. Check the server

If the `principle-graph` tools `ingest` and `get_provenance` are not available, or a call
cannot reach the server, say so, name `harness6:init` and stop. This skill sets nothing up.

## 2. Resolve the state file

```bash
TOP="$(git rev-parse --show-toplevel)"
GIT_COMMON_DIR="$(git rev-parse --path-format=absolute --git-common-dir)"
META_FILE="$(dirname "$GIT_COMMON_DIR")/.harness6.json"
git -C "$TOP" remote get-url origin | sed -E 's#/+$##; s#\.git$##; s#^.*[:/]([^/:]+/[^/]+)$#\1#'
```

`META_FILE` sits in the **main** worktree, so linked worktrees share it. Files are read from
the current worktree (`TOP`). The last command prints `<owner>/<repo>`. A repo file cannot be
indexed without an `origin` remote: report that and do not invent an owner.

## 3. Build the file list

- With paths: take those. Without: take `knowledge.paths` from `META_FILE`. If there is
  neither, say so, name `harness6:init` (it saves the list) and stop.
- Expand a directory with
  `git -C "$TOP" -c core.quotePath=false ls-files --cached --others --exclude-standard -- <dir>`,
  keeping `.md`, `.markdown` and `.txt` files. Without `core.quotePath=false`, git escapes
  non-ASCII names. Report a directory that yields no files as failed, with the reason:
  git-ignored (`git -C "$TOP" check-ignore -q <dir>`), or no Markdown or text files in it.
- Only Markdown and plain text can be sent. Report any other named file as failed: convert it
  first. Report a missing path as failed.

Give each file one **key** and one **source id**, and use the same ones on every run:

| File | Key in `knowledge.indexed` | Source id |
|---|---|---|
| Inside the repo | path from `TOP` | `<owner>/<repo>/<path>` |
| Outside document | the source id | a stable id chosen once, such as `web/<host>/<slug>` |

Replace every `:` and control character in a source id with `_`. Before choosing an id for an
outside document, look in `knowledge.indexed` for one already chosen for it. The same text
under two ids counts as two independent sources.

## 4. Get the user's agreement

The user must have agreed to the file list. They have if they named the files, or if the
files come from the saved `knowledge.paths`. Otherwise show the list and ask before going on.

## 5. Dispatch a background agent

Start one background agent for the whole list and do not wait in the foreground. One agent,
not one per file. Brief it with the path of this skill file, `TOP`, `META_FILE`, and each
file's path, key and source id, and tell it to carry out "Send the files" itself without
dispatching again. Relay its report when it finishes. If the harness has no background
agents, say that the run will block the session, then run it here.

## 6. Send the files

Do one file at a time, in order. Finish all the steps for a file before starting the next.

1. **Hash it:** `git hash-object "<file>"`.
2. **Compare** with `knowledge.indexed[<key>]` in `META_FILE`:
   - Same hash: the file is **unchanged**. Do not call `ingest`.
   - Different hash: it changed. Use `repeat_mode: "refresh"`.
   - No entry: call `get_provenance` with the source id. If `total` is 0, use
     `repeat_mode: "keep-first"`. If it is above 0, do not send it: a past run may have
     committed it without seeing the result. Report it as **failed** with that reason. Send
     it, with `refresh`, only when the user asks for it.
3. **Read the whole file.** If the read is cut off, read the remaining parts until you have
   every line.
4. **Call `ingest` once** with `content`, `source_id` and `repeat_mode`.
   - `content` is the file copied **exactly and completely**: every line, table, link and code
     block. Never summarise, shorten, reformat, translate or correct it, and leave out the
     line numbers your read tool adds.
   - Add nothing, not even a date or a title.
   - Never split a file across calls under one source id: chunk numbers restart, so claims
     would collide. If it cannot be sent whole, report it as **failed**.
5. **Record the hash** as soon as `ingest` returns a result, whether its `status` is
   `committed` or `all_rejected`. On an error or a timeout, write nothing. Other keys in the
   file must survive, so merge:

   ```bash
   [ -f "$META_FILE" ] || printf '{}\n' > "$META_FILE"
   tmp="$(mktemp)" && jq --arg k "$KEY" --arg h "$HASH" '.knowledge.indexed[$k] = $h' \
     "$META_FILE" > "$tmp" && mv "$tmp" "$META_FILE"
   git -C "$TOP" check-ignore -q .harness6.json \
     || printf '%s\n' '.harness6.json' >> "$GIT_COMMON_DIR/info/exclude"
   ```

   `HASH` is the one from step 1. Set every variable in the same command, because shell
   variables may not survive between commands.

A failed file does not stop the run: keep its reason and go on to the next one. Do not resend
it in the same run; after a timeout the server may still be working on it.

Edited files leave their old claims in the graph, and so do deleted files. Do not work around
that, and never run `pg reset`.

## 7. Report

Report every file in the list under one of these, with the source id:

| Result | Meaning | Include |
|---|---|---|
| committed | `status` was `committed` | edges, states and rejected counts, `notes` |
| unchanged | hash matched, not sent | |
| all rejected | `status` was `all_rejected`: nothing was stored | the `rejections` reasons |
| failed | not sent, or `ingest` gave an error or no answer | the error text, or why it was not sent |

- An all-rejected file has its hash recorded, so it is skipped until it changes.
- For a sent file whose text states no publication date, say so: pg then leaves relative
  dates such as "last year" unanchored. Do not add a date to the content.
- If the error says `OPENROUTER_API_KEY` is unset, name `harness6:init`.
