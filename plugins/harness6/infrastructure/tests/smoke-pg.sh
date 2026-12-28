#!/usr/bin/env bash
# Smoke test for the Principle Graph services (pg-neo4j, pg-init, pg) in
# ../docker-compose.yml. It spends no model credit.
#
# It runs under its own Compose project, host port and volumes, and removes
# only those. It needs Docker, curl, python3, and an Ollama on this machine
# with the bge-m3 model, reachable from containers.
#
# Usage: smoke-pg.sh
#   SMOKE_PG_PORT         host port for the MCP endpoint (default: a free one)
#   SMOKE_PG_OLLAMA_URL   Ollama as seen from a container
#                         (default: http://host.docker.internal:11434)
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="$(dirname "$HERE")"
PROJECT="harness6-pg-smoke-$$"
PORT="${SMOKE_PG_PORT:-$(python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')}"

# The shell overrides --env-file, so drop anything that would reach the pg
# services. An exported model key must never make this test spend credit.
unset OPENROUTER_API_KEY PG_NEO4J_PASSWORD PG_MODEL_GATEWAY_URL PG_LLM_MODEL \
  PG_MODEL_GATEWAY_API_KEY PG_OLLAMA_BASE_URL PG_LLM_TIMEOUT PG_SCAN_MAX_TOKENS \
  PG_CONSOLIDATION_MAX_TOKENS PG_EXTRACTION_MAX_TOKENS PG_MCP_HTTP_PORT

TMP="$(mktemp -d)"
ENV_FILE="${TMP}/smoke.env"
# Only the keys the rest of the Compose file requires, plus the port: this is
# an .env written before the pg services existed.
cat > "$ENV_FILE" <<EOF
NEO4J_PASSWORD=smoke-unused-password
OPENAI_API_KEY=smoke-unused
OPENAI_API_URL=http://127.0.0.1:9/v1
EMBEDDER_API_URL=http://127.0.0.1:9/v1
PG_MCP_HTTP_PORT=${PORT}
EOF
[[ -n "${SMOKE_PG_OLLAMA_URL:-}" ]] && echo "PG_OLLAMA_BASE_URL=${SMOKE_PG_OLLAMA_URL}" >> "$ENV_FILE"

compose() {
  docker compose -p "$PROJECT" --env-file "$ENV_FILE" -f "${INFRA_DIR}/docker-compose.yml" "$@"
}

cleanup() {
  compose down --volumes --remove-orphans >/dev/null 2>&1
  rm -rf "$TMP"
}
trap cleanup EXIT

PASS=0
FAIL=0

check() { # check <description> <expected> <actual>
  local desc="$1" expected="$2" actual="$3"
  if [[ "$expected" == "$actual" ]]; then
    PASS=$((PASS + 1)); echo "ok - ${desc}"
  else
    FAIL=$((FAIL + 1)); echo "FAIL - ${desc}"
    echo "  expected: ${expected}"
    echo "  actual:   ${actual}"
  fi
}

die() {
  echo "FAIL - $*" >&2
  compose ps -a >&2
  compose logs --tail 30 pg-neo4j pg-init pg >&2
  exit 1
}

container() { compose ps -a -q "$1"; }

echo "project ${PROJECT}, port ${PORT}"
compose up -d --wait --wait-timeout 300 pg || die "pg did not become healthy"

# --- start order ---
init_state="$(docker inspect -f '{{.State.Status}} {{.State.ExitCode}}' "$(container pg-init)")"
check "pg-init ran once and exited 0" "exited 0" "$init_state"
init_end="$(docker inspect -f '{{.State.FinishedAt}}' "$(container pg-init)")"
pg_start="$(docker inspect -f '{{.State.StartedAt}}' "$(container pg)")"
order="no"
[[ "$init_end" < "$pg_start" ]] && order="yes"
check "pg started after pg-init finished" "yes" "$order"

# --- published ports ---
ports() { docker inspect -f '{{range $p, $b := .NetworkSettings.Ports}}{{range $b}}{{.HostIp}}:{{.HostPort}} {{end}}{{end}}' "$(container "$1")"; }
check "pg is published on 127.0.0.1 only" "127.0.0.1:${PORT} " "$(ports pg)"
check "pg-neo4j publishes nothing" "" "$(ports pg-neo4j)"

# --- schema ---
cypher() {
  compose exec -T pg-neo4j cypher-shell -u neo4j -p principlegraph --format plain "$1"
}
check "schema applied: vector index exists" '"entity_embedding"' \
  "$(cypher "SHOW INDEXES YIELD name WHERE name = 'entity_embedding' RETURN name" | tail -n +2)"
compose run --rm pg-init >"${TMP}/reinit.log" 2>&1
rc=$?
check "a second init is safe" "0" "$rc"
(( rc )) && cat "${TMP}/reinit.log"

# --- MCP endpoint ---
# Refuse to call ingest if a model key reached the container after all.
key="$(compose exec -T pg python -c 'import os; print(len(os.environ.get("OPENROUTER_API_KEY", "")))')"
[[ "$key" == "0" ]] || die "OPENROUTER_API_KEY is not empty in the pg container"

cat > "${TMP}/mcp_client.py" <<'EOF'
import json, sys, urllib.request

URL = sys.argv[1]
session = None


def post(message):
    global session
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(URL, json.dumps(message).encode(), headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        session = response.headers.get("Mcp-Session-Id", session)
        body = response.read().decode()
    if "id" not in message:
        return None
    if body.lstrip().startswith("{"):
        return json.loads(body)
    for line in body.splitlines():  # server-sent events
        if line.startswith("data:") and line[5:].strip():
            reply = json.loads(line[5:])
            if reply.get("id") == message["id"]:
                return reply
    raise SystemExit(f"no reply in: {body[:500]}")


def call(number, tool, arguments):
    reply = post({"jsonrpc": "2.0", "id": number, "method": "tools/call",
                  "params": {"name": tool, "arguments": arguments}})
    return reply.get("result") or {"isError": True, "content": [{"text": str(reply.get("error"))}]}


hello = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {},
    "clientInfo": {"name": "smoke-pg", "version": "0"}}})
print("server", hello["result"]["serverInfo"]["name"])
post({"jsonrpc": "2.0", "method": "notifications/initialized"})

search = call(2, "search_events", {"term": "anything at all", "top_k": 10})
if search.get("isError"):
    print("search error", search["content"][0]["text"])
else:
    print("search results", len(search["structuredContent"]["results"]))

ingest = call(3, "ingest", {"content": "# Smoke\n\nNothing.", "source_id": "smoke/test.md"})
text = " ".join(part.get("text", "") for part in ingest.get("content", []))
print("ingest refused", bool(ingest.get("isError")) and "OPENROUTER_API_KEY" in text)
if not ingest.get("isError"):
    print("ingest reply", text[:500])
EOF
out="$(python3 -I "${TMP}/mcp_client.py" "http://127.0.0.1:${PORT}/mcp" 2>&1)"
line() { grep "^$1 " <<<"$out" | head -n 1; }
check "initialize returns the server name" "server principle-graph" "$(line server)"
check "search on the empty graph: no results, no error (needs Ollama with bge-m3)" \
  "search results 0" "$(line search)"
check "ingest without OPENROUTER_API_KEY is refused, naming the key" \
  "ingest refused True" "$(line 'ingest refused')"
if (( FAIL )); then
  echo "--- client output ---"; echo "$out"
fi

echo "${PASS} passed, ${FAIL} failed"
exit $(( FAIL > 0 ))
