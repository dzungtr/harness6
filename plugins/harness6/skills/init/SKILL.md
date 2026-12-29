---
name: init
description: >
  Initialize the shared harness6 infrastructure stack after installing the plugin. Resolve the
  plugin cache root from the active harness, choose a container runtime, scaffold infrastructure/.env
  without overwriting it, start Compose, set up Principle Graph (knowledge memory), register the
  bundled MCP servers, set up memsearch, and record the current repo's harness6 metadata (its memory
  group and the files to index) in a git-ignored `.harness6.json`.
---

Sections 1–7 set up the machine-wide stack once. Section 8 is per repository: when the stack is
already running and the user only wants a new repo onboarded, run sections 8 and 8b
alone.

## 1. Resolve the plugin root

In source layout the plugin lives at `plugins/harness6/`, so `infrastructure/` and `skills/`
sit directly under the plugin dir. Installed into a harness, the harness sets `PLUGIN_ROOT` /
`CLAUDE_PLUGIN_ROOT` to that same plugin dir. Check `PLUGIN_ROOT` first because that is the Codex
plugin-root variable. If it is unset or empty, check `CLAUDE_PLUGIN_ROOT`:

```bash
if [ -n "${PLUGIN_ROOT:-}" ]; then
  HARNESS6_PLUGIN_ROOT="$PLUGIN_ROOT"
elif [ -n "${CLAUDE_PLUGIN_ROOT:-}" ]; then
  HARNESS6_PLUGIN_ROOT="$CLAUDE_PLUGIN_ROOT"
else
  printf '%s\n' 'init: no plugin root found. Run this skill from an installed harness6 plugin (PLUGIN_ROOT or CLAUDE_PLUGIN_ROOT must be set).' >&2
  exit 1
fi
```

Set `INFRA_ROOT` to `<HARNESS6_PLUGIN_ROOT>/infrastructure`. Halt with a clear error if that
directory does not exist:

> **init: infrastructure directory not found at `<HARNESS6_PLUGIN_ROOT>/infrastructure`.** Run this skill from an installed harness6 plugin. Aborting.

## 2. Choose the container runtime

Before doing any setup or attempting to start Compose, check that the runtime executables exist:

```bash
DOCKER_AVAILABLE=false
PODMAN_AVAILABLE=false
command -v docker >/dev/null 2>&1 && DOCKER_AVAILABLE=true
command -v podman >/dev/null 2>&1 && PODMAN_AVAILABLE=true
```

- If neither is available, stop: `init: neither docker nor podman was found on PATH. Install one and retry.`
- If only Docker is available, use `docker compose`.
- If only Podman is available, use `podman compose`.
- If both are available, ask the user which runtime to use and wait for an explicit choice. Default to
  Docker only when the user does not have a choice to make (Docker is the default when it is the
  sole available runtime); never silently choose when both are installed.

Store the selected executable as `CONTAINER_RUNTIME` and invoke Compose as
`$CONTAINER_RUNTIME compose` for every subsequent Compose command. Do not run any Compose command
before the environment confirmation in the next section.

## 3. Scaffold and confirm the environment

Set:

```bash
ENV_EXAMPLE="$INFRA_ROOT/.env.example"
ENV_FILE="$INFRA_ROOT/.env"
```

If `ENV_EXAMPLE` is missing, halt and report its path. If `ENV_FILE` does not exist, copy the
example without overwriting any existing file:

```bash
if [ ! -f "$ENV_FILE" ]; then
  cp -- "$ENV_EXAMPLE" "$ENV_FILE"
fi
```

After copying, tell the user that the new file is at `<HARNESS6_PLUGIN_ROOT>/infrastructure/.env`
and show assignment lines from the current `.env.example` verbatim:

```bash
sed -n -E '/^[[:space:]]*#?[A-Z][A-Z0-9_]*=/p' "$ENV_EXAMPLE"
```

Ask the user to fill or review every key shown and explicitly confirm when the secrets and other
values are ready. Do not run Compose until the user confirms. If the user does not confirm, stop
with `init was not started`. Never overwrite an existing `ENV_FILE`.

### Offer the keys an existing `.env` lacks

An `.env` written by an earlier release does not have the newer keys. Before asking for the
confirmation above, compare key names (never print the values in `ENV_FILE`):

```bash
env_keys() { sed -n -E 's/^[[:space:]]*(export[[:space:]]+)?([A-Z][A-Z0-9_]*)=.*/\2/p' "$1" | sort -u; }
MISSING_KEYS="$(comm -23 <(env_keys "$ENV_EXAMPLE") <(env_keys "$ENV_FILE"))"
printf '%s\n' "$MISSING_KEYS" | while IFS= read -r key; do
  [ -n "$key" ] && grep -m1 -E "^$key=" "$ENV_EXAMPLE"
done
```

When the list is not empty, show those lines and ask whether to append them. Only after the user
agrees, append them, leaving every existing line as it is. This is a separate command, so it
computes the list again; set `ENV_EXAMPLE` and `ENV_FILE` in it too. The last line must print
nothing:

```bash
env_keys() { sed -n -E 's/^[[:space:]]*(export[[:space:]]+)?([A-Z][A-Z0-9_]*)=.*/\2/p' "$1" | sort -u; }
MISSING_KEYS="$(comm -23 <(env_keys "$ENV_EXAMPLE") <(env_keys "$ENV_FILE"))"
[ -z "$(tail -c1 "$ENV_FILE")" ] || printf '\n' >> "$ENV_FILE"
printf '%s\n' "$MISSING_KEYS" | while IFS= read -r key; do
  [ -n "$key" ] && grep -m1 -E "^$key=" "$ENV_EXAMPLE" >> "$ENV_FILE"
done
comm -23 <(env_keys "$ENV_EXAMPLE") <(env_keys "$ENV_FILE")
```

If the user declines, continue: the Compose file has defaults for the newer keys.

Do not run any Compose command before the environment confirmation in the next section.

## 3b. Choose the deployment target

After the environment is scaffolded and confirmed (section 3), ask the user once:

> **Docker Compose or Kubernetes?**

- Default is **Docker Compose** — when the user does not answer or does not need a choice made
  for them, proceed with Compose.
- If the user chooses **Kubernetes**, skip sections 4–5b (Compose) and run the Kubernetes path
  in section 3c, then continue at section 6 (`.mcp.json` registration) and section 7 (memsearch)
  — those are shared by both paths.
- The Compose path (sections 4–5b) is unchanged by the Kubernetes path existing; do not alter
  its behavior for Compose users.

## 3c. Kubernetes deployment path

All commands in this section run from `"$INFRA_ROOT/kubernetes"`. The deploy scripts are
idempotent (`helm upgrade --install`, `kubectl apply`), so a re-run resumes safely.

Say once: `Skipping Principle Graph: it runs on the Compose stack only.` Register no
`principle-graph` server, and skip section 8b.

### Verify the toolchain first (halt early)

Before anything else, verify `kubectl`, `helm`, and cluster reachability, halting with a clear
error when missing:

```bash
command -v kubectl >/dev/null 2>&1 || { echo 'init: kubectl not found on PATH. Install kubectl and retry.' >&2; exit 1; }
command -v helm   >/dev/null 2>&1 || { echo 'init: helm not found on PATH. Install helm and retry.' >&2; exit 1; }
kubectl cluster-info >/dev/null 2>&1 || { echo 'init: no reachable Kubernetes cluster (kubectl cluster-info failed). Check kubeconfig and retry.' >&2; exit 1; }
```

### 1. Namespace, Secrets, values-user.yaml (bootstrap)

```bash
cd "$INFRA_ROOT/kubernetes"
bash bootstrap.sh
```

bootstrap.sh creates the `harness6-system` namespace (override with `HARNESS6_NAMESPACE`),
creates the `harness6-secrets` Secret via `kubectl create secret generic` from `.env` keys
at deploy time, derives the non-secret `values-user.yaml` (flat camelCase keys), and warns
(not fails) when `OPENAI_API_URL` or `EMBEDDER_API_URL` contains `host.docker.internal` or
`localhost` — surface that warning to the user, since Compose-only URLs will not resolve from
inside the cluster. Halt on its errors (missing/empty required keys).

### 2. Helm installs in dependency order (SigNoz → Milvus → Neo4j/graphiti)

Run each script and confirm its rollout completes before starting the next; later components
never start against uninitialized dependencies:

```bash
bash deploy-signoz.sh   # SigNoz/charts 0.129.0; waits for rollouts, health-gates the UI
bash deploy-milvus.sh   # upstream Milvus chart; waits, prints the 19530 NodePort
bash deploy.sh          # Neo4j community chart 5.26.30 + graphiti-mcp manifests; waits
```

If a script fails, report its output, gather diagnostics (`kubectl get pods -n harness6-system`,
`kubectl describe`/`logs` on the failing resource), and stop — do not patch manifests by hand.

### 3. Report endpoints

deploy-signoz.sh and deploy-milvus.sh print the auto-assigned NodePorts. Verify and report:

```bash
kubectl get svc -n harness6-system \
  -o 'jsonpath={range .items[*].metadata.name}{"\t"}{range .spec.ports[*]}{.port}={.nodePort}{" "}{end}{"\n"}{end}'
```

Report to the user (replace `<node>` with any reachable node IP):

- SigNoz UI: `http://<node>:<nodePort-of-8080>`
- OTLP endpoints: `<node>:<nodePort-of-4317>` (gRPC) and `<node>:<nodePort-of-4318>` (HTTP)
- graphiti-mcp: `http://<node>:30800/mcp` (health: `/health`)
- Milvus (memsearch URI): `<node>:<nodePort-of-19530>`

Then continue with `.mcp.json` registration and memsearch setup (sections 6–7), using the
reported Milvus NodePort URI for memsearch.

## 4. Discover and start Compose

There must be exactly one top-level Compose file matching `*compose*.yml` or `*compose*.yaml`:

```bash
mapfile -t COMPOSE_FILES < <(
  find "$INFRA_ROOT" -maxdepth 1 -type f \
    \( -name '*compose*.yml' -o -name '*compose*.yaml' \) -print | sort
)
if [ "${#COMPOSE_FILES[@]}" -ne 1 ]; then
  printf '%s\n' "init: expected exactly one Compose file in $INFRA_ROOT; found:" >&2
  printf '  %s\n' "${COMPOSE_FILES[@]}" >&2
  exit 1
fi
COMPOSE_FILE="${COMPOSE_FILES[0]}"
```

Validate and start from the plugin's infrastructure directory. Both the env file and Compose file
are explicit arguments on every command; this avoids accidentally loading a different project or
environment from the caller's working directory:

```bash
cd "$INFRA_ROOT"
$CONTAINER_RUNTIME compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config >/dev/null
$CONTAINER_RUNTIME compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d
```

If either command fails, report its error and stop.

## 5. Wait for health and report URLs

Use the discovered Compose file and the selected runtime to identify the `signoz` container, then
poll its health status until it is `healthy`. Do not treat `starting` as success:

```bash
SIGNOZ_CONTAINER_ID="$($CONTAINER_RUNTIME compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps -q signoz)"
if [ -z "$SIGNOZ_CONTAINER_ID" ]; then
  printf '%s\n' 'init: signoz container was not created. Aborting.' >&2
  exit 1
fi
for attempt in $(seq 1 60); do
  HEALTH_STATUS="$( $CONTAINER_RUNTIME inspect --format '{{.State.Health.Status}}' "$SIGNOZ_CONTAINER_ID" 2>/dev/null || true )"
  case "$HEALTH_STATUS" in
    healthy) break ;;
    unhealthy)
      $CONTAINER_RUNTIME logs --tail 50 "$SIGNOZ_CONTAINER_ID" >&2 || true
      printf '%s\n' 'init: signoz healthcheck is unhealthy. Aborting.' >&2
      exit 1 ;;
    *)
      if [ "$attempt" -eq 60 ]; then
        $CONTAINER_RUNTIME logs --tail 50 "$SIGNOZ_CONTAINER_ID" >&2 || true
        printf '%s\n' "init: timed out waiting for signoz healthcheck (status: ${HEALTH_STATUS:-unknown}). Aborting." >&2
        exit 1
      fi
      sleep 5 ;;
  esac
done
```

Only after `healthy`, report the SigNoz UI as `http://localhost:${SIGNOZ_UI_PORT:-8080}` (or the
Compose-declared host port; if none is declared, report `http://localhost:3301` with a note that
3301 is the default).

## 5b. Set up Principle Graph (Compose path only)

Principle Graph (pg) is the knowledge memory behind the `memory-query` and `memory-index` skills.
Section 4 already started its services (`pg-neo4j`, `pg-init`, `pg`). Run each command below from
`INFRA_ROOT`, with the same `--env-file` and `-f` arguments as section 4.

### Check the schema step and wait for the server

```bash
PG_INIT_ID="$($CONTAINER_RUNTIME compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps -a -q pg-init)"
$CONTAINER_RUNTIME inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$PG_INIT_ID"
```

It must print `exited 0`. Otherwise show `logs --tail 50 pg-init pg-neo4j` and stop: register
nothing.

Then send an MCP `initialize` request, retrying while the server starts:

```bash
PG_ADDR="$($CONTAINER_RUNTIME compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" port pg 8420)"
PG_MCP_URL="http://127.0.0.1:${PG_ADDR##*:}/mcp"
PG_ANSWERED=false
for attempt in $(seq 1 30); do
  if curl -sS --max-time 10 "$PG_MCP_URL" \
      -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
      -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"harness6-init","version":"0"}}}' \
      2>/dev/null | grep -q '"serverInfo"'; then
    PG_ANSWERED=true
    break
  fi
  sleep 2
done
printf '%s %s\n' "$PG_MCP_URL" "$PG_ANSWERED"
```

If it never answers, show `logs --tail 50 pg` and stop: never register a server that does not
respond.

### Check Ollama and the indexing settings

Search and indexing need Ollama with the `bge-m3` model. Check from inside the `pg` container,
which sees the settings and the network the server really uses. It prints no secret:

```bash
$CONTAINER_RUNTIME compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T pg python - <<'EOF'
import json, os, urllib.request
url = os.environ["OLLAMA_BASE_URL"].rstrip("/")
try:
    with urllib.request.urlopen(url + "/api/tags", timeout=10) as reply:
        names = [model["name"] for model in json.load(reply)["models"]]
except Exception as error:
    print(f"ollama unreachable at {url}: {error}")
else:
    found = any(name.split(":")[0] == "bge-m3" for name in names)
    print("bge-m3 found" if found else f"bge-m3 missing at {url}")
for name, key in (("OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
                  ("MODEL_GATEWAY_URL", "PG_MODEL_GATEWAY_URL")):
    if not os.environ.get(name, "").strip():
        print(f"empty: {key}")
EOF
```

None of these stops `init`. Tell the user what each one means and how to fix it:

- `ollama unreachable`: search and indexing fail until Ollama runs (`ollama serve`, or the Ollama
  app). On Linux it must listen on an address containers can reach, such as `OLLAMA_HOST=0.0.0.0`,
  which also exposes it to the local network. For an Ollama elsewhere, set `PG_OLLAMA_BASE_URL`.
- `bge-m3 missing`: run `ollama pull bge-m3` on the machine that serves that URL.
- `empty: ...`: warn that indexing is off until **both** `OPENROUTER_API_KEY` and
  `PG_MODEL_GATEWAY_URL` are set; searches still work. After editing `.env`, run the `up -d`
  command of section 4 again. A value exported in the shell overrides `.env`.

### Register `principle-graph` at user scope

Register it in each harness that is installed (`command -v claude`, `command -v codex`), with
the URL that answered above. Look for an existing registration first. If there is one, show it
and leave it unless the user agrees to change it. One that already matches needs nothing.

Shell variables may not survive between commands: in each command below that uses
`PG_MCP_URL`, first set it, in the same command, to the URL printed above.

**Claude Code.** The `timeout` is 2 hours, in milliseconds: without it a request ends after 60
seconds, and one `ingest` call can run for over an hour.

Run these from the user's repository, not `INFRA_ROOT`, so that `get` also sees its local and
project entries.

```bash
claude mcp get principle-graph   # an error means it is not registered
claude mcp add-json --scope user principle-graph \
  "{\"type\":\"http\",\"url\":\"$PG_MCP_URL\",\"timeout\":7200000}"
```

To replace an agreed user-scope entry, run `claude mcp remove principle-graph --scope user` first.
An entry of the same name at local or project scope takes precedence over the user one: tell the
user.

**Codex.** `codex mcp add` replaces an entry of the same name without asking, so run it only when
`get` finds none or the user agreed to replace it:

```bash
codex mcp get principle-graph --json   # an error means it is not registered
codex mcp add principle-graph --url "$PG_MCP_URL"
```

Codex ends a tool call after a few minutes unless `tool_timeout_sec` (seconds) is set, and
`codex mcp add` has no flag for it. For an entry `init` just added, add it to the config file.
For an entry the user already had, ask first, and leave the file unchanged unless they agree:

```bash
CODEX_CONFIG="${CODEX_HOME:-$HOME/.codex}/config.toml"
tmp="$(mktemp)" \
  && awk '{ print } $0 == "[mcp_servers.principle-graph]" { print "tool_timeout_sec = 7200" }' \
    "$CODEX_CONFIG" > "$tmp" \
  && cat "$tmp" > "$CODEX_CONFIG"
rm -f "$tmp"
codex mcp get principle-graph --json
```

The last command must show `tool_timeout_sec` as 7200. Ask before changing a different value
the user already set.

## 6. Register the repository MCP servers (both paths)

The repository `.mcp.json` is the source configuration. Ask the user which Claude Code scope to
install it at: **user** or **project**. Explain the targets before proceeding:

- User scope: `~/.claude.json` (shared across projects).
- Project scope: `<repo>/.mcp.json` (the current repository; this is the portable, project-local
  configuration).

Do not silently overwrite an existing target. Read the source and target first, show any conflicting
server names, and ask for confirmation before writing. Preserve unrelated existing JSON keys and
servers by merging rather than replacing the target. For a project target that is the same file as
the source, report that it is already installed and do not copy it. If the source `.mcp.json` cannot
be found at the repository root, report the path and skip registration rather than inventing config.
The copied entries must retain the HTTP URLs (including `/mcp`, with no trailing slash, for agentic-memory).

## 6b. Register the aurora MCP server at user scope (both paths)

Aurora is the artifact-review web server (see `skills/report/SKILL.md`). Unlike the repository
servers above, it is deliberately registered at **user scope, globally** — artifact review is not
repo-specific, and every session that produces a report or diagram should be able to hand the user
a review deep link. This registration is separate from, and additional to, the `.mcp.json` copy in
section 6, and happens even when the user picked **project** scope there.

Before registering, verify the service is reachable (on the Compose path it is published at
`http://localhost:${AURORA_HTTP_PORT:-7634}/mcp` by docker-compose.yml): probe
`${AURORA_MCP_URL:-http://localhost:7634/mcp}` and expect HTTP 405 on a bare GET or a valid MCP
`initialize` response on POST. If it is unreachable, report the URL and stop before registering —
never register an MCP server that is not responding.

Then check for an existing registration first and do not silently overwrite one:

```bash
current=$(claude mcp get aurora 2>/dev/null || true)
```

If `current` already names the aurora server, show its existing URL and ask whether to update it
(`claude mcp remove aurora --scope user` then re-add) or leave it. If absent, register it:

```bash
claude mcp add --scope user --transport http aurora "${AURORA_MCP_URL:-http://localhost:7634/mcp}"
```

Note for the Kubernetes path (section 3c): the Kubernetes manifests do not currently deploy aurora —
it exists only in the Compose stack. If the user chose Kubernetes and has no locally-running aurora,
skip this registration with a one-line explanation rather than registering a dead URL.

## 7. Set up memsearch (both paths)

Offer to run the `memsearch-init` skill from the repository root. Follow that skill's confirmation
and indexing steps; do not invent a collection or paths without presenting them to the user. Before
indexing, ensure memsearch has an explicit Milvus store and embedding provider configured. Ask the
user to confirm or provide these values:

- Milvus URI — on the Compose path use the reachable Milvus URI appropriate to the user's
  installation, such as `http://localhost:19530`; on the Kubernetes path use the NodePort URI
  reported by section 3c (`<node-host>:<milvus-nodePort>`). Do not assume a local Lite database
  when a deployed Milvus service is intended.
- Embedding provider (for example `openai`), model, and its OpenAI-compatible base URL.
- API key via an environment reference (for example `env:OPENAI_API_KEY`), never by placing a
  secret in a committed file.

If values are missing, use `memsearch config set` to configure the global memsearch settings, for
example (after the user confirms the values):

```bash
memsearch config set milvus.uri "$MILVUS_URI"
memsearch config set embedding.provider "$EMBEDDING_PROVIDER"
memsearch config set embedding.model "$EMBEDDING_MODEL"
memsearch config set embedding.base_url "$EMBEDDING_BASE_URL"
memsearch config set embedding.api_key "env:$EMBEDDING_API_KEY_ENV"
```

Verify `memsearch config get milvus.uri`, `embedding.provider`, and `embedding.model` return
non-empty values, then invoke `memsearch-init`. If the user declines or indexing fails, report the
raw error and leave the infrastructure setup result separate from the memsearch result.

## 8. Record this repository's harness6 metadata

Each repository keeps its harness6 settings in `.harness6.json` at the root of its **main**
worktree. The file is local to this machine and never committed. This section records
the Graphiti `group_id` the `agentic-memory-read` / `agentic-memory-write` skills use; section 8b
adds the files for knowledge memory:

```json
{ "memory": { "group_id": "acme_org" } }
```

Run this from inside the repository being onboarded (not the plugin directory). Skip the
section with a one-line note when the current directory is not a git repository.

```bash
GIT_COMMON_DIR="$(git rev-parse --path-format=absolute --git-common-dir)"
REPO_ROOT="$(dirname "$GIT_COMMON_DIR")"
META_FILE="$REPO_ROOT/.harness6.json"
```

`REPO_ROOT` is the main worktree even when this runs from a linked worktree, so every worktree
of the repo resolves the same file.

### Choose the group

If `META_FILE` already has a non-empty `.memory.group_id`, show it and leave it unchanged
unless the user asks to change it. Changing it does not move existing memory: episodes already
written stay in the old group.

Otherwise compute the default — the git remote owner, lowercased, every character outside
`[a-z0-9]` replaced by `_`:

```bash
OWNER="$(gh repo view --json owner -q .owner.login 2>/dev/null \
  || git remote get-url origin | sed -E 's#^(.*[:/])([^/]+)/[^/]+$#\2#')"
DEFAULT_GROUP="$(printf '%s' "$OWNER" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]/_/g')"
```

Show the default and ask the user to confirm it or give another value, explaining the choice:
repositories that share a `group_id` share one memory graph (entities and facts are
deduplicated across them), so the owner-level default suits repos that belong to one body of
work, and a different value isolates this repo. Accept only values matching `^[a-z0-9_]+$`,
and refuse `main` (the server's fallback group) and `global` (reserved for the
`signoz-*-queries` skills).

### Write the file and ignore it

Merge into the existing file rather than replacing it, so other keys survive:

```bash
[ -f "$META_FILE" ] || printf '{}\n' > "$META_FILE"
tmp="$(mktemp)" && jq --arg g "$GROUP_ID" '.memory.group_id = $g' "$META_FILE" > "$tmp" && mv "$tmp" "$META_FILE"
```

Ignore it through the repository's local exclude file, which needs no commit and applies to
every worktree:

```bash
git -C "$REPO_ROOT" check-ignore -q .harness6.json \
  || printf '%s\n' '.harness6.json' >> "$GIT_COMMON_DIR/info/exclude"
```

Verify before reporting success: `git -C "$REPO_ROOT" check-ignore -q .harness6.json` succeeds
and `git -C "$REPO_ROOT" status --porcelain -- .harness6.json` prints nothing. Report the file
path and the recorded `group_id`.

## 8b. Choose the files for knowledge memory (Compose path only)

This part is also per repository. Skip it with a one-line reason on the Kubernetes path, or when
`principle-graph` is not registered (run sections 1–5b first). **Nothing is sent to pg until the
user has agreed to the list.**

If `META_FILE` already has a non-empty `.knowledge.paths`, show it and leave it unchanged unless
the user asks to change it. Otherwise propose a list from what the repository has: `docs/`
directories, `CONTEXT.md` and `CONTEXT-MAP.md` files.

```bash
TOP="$(git rev-parse --show-toplevel)"
git -C "$TOP" -c core.quotePath=false ls-files --cached --others --exclude-standard \
  | grep -E '(^|/)(CONTEXT|CONTEXT-MAP)\.md$|(^|/)docs/.*\.(md|markdown|txt)$'
```

Show the proposed paths, every file they cover now, and the total size. A directory entry also
covers files added to it later; say so. Let the user add or remove paths. Only Markdown and plain
text can be indexed, and git-ignored files are not picked up from a directory.

Save the list only after the user agrees to it, keeping every other key (`PATHS_JSON` is a JSON
array of paths relative to the repository root, such as `["docs/","CONTEXT.md"]`). Set
`META_FILE` (section 8) and `PATHS_JSON` in the same command:

```bash
tmp="$(mktemp)" && jq --argjson p "$PATHS_JSON" '.knowledge.paths = $p' "$META_FILE" > "$tmp" \
  && mv "$tmp" "$META_FILE"
```

If the user agrees to no list, save none.

### Offer the first index

Ask whether to run `memory-index` now. State before they answer: the file contents go to the
configured model gateway and OpenRouter, each file spends model credit, a commit cannot be
undone, and one file can take over an hour (it runs in the background).

- **Yes:** run the `memory-index` skill with no path. If this session does not have the
  `principle-graph` tools yet (it was just registered), ask the user to restart the session and
  run `memory-index` then.
- **No:** send nothing. The saved list stays for a later `memory-index`.

If section 5b reported an empty indexing setting or an Ollama problem, do not offer to run it:
say what to fix, and that `memory-index` will use the saved list afterwards.
