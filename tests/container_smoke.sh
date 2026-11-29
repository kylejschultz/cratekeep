#!/bin/sh
set -eu

image=${1:?usage: tests/container_smoke.sh IMAGE [EVIDENCE_DIR]}
evidence=${2:-}
fixture_root=$(mktemp -d "${TMPDIR:-/tmp}/cratekeep-container-smoke.XXXXXX")
container_name="cratekeep-smoke-$$"
startup_container=""
python_bin=${PYTHON:-python3}
repo_root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)

cleanup() {
  if [ -n "$startup_container" ]; then
    docker logs "$startup_container" > "$evidence/startup-failure.log" 2>&1 || true
    docker rm -f "$startup_container" >/dev/null 2>&1 || true
  fi
  if [ -n "$evidence" ]; then
    mkdir -p "$evidence"
    docker logs "$container_name" > "$evidence/container.log" 2>&1 || true
  fi
  docker rm -f "$container_name" >/dev/null 2>&1 || true
  rm -rf "$fixture_root"
}
trap cleanup EXIT INT TERM

wait_for_health() {
  attempt=0
  until "$python_bin" -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1] + "/healthz", timeout=2)' "$1" >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
      docker logs "$2" >&2
      return 1
    fi
    sleep 1
  done
}

source_commit=$(git -C "$repo_root" rev-parse --verify HEAD)
source_tree=$(git -C "$repo_root" rev-parse --verify 'HEAD^{tree}')
source_set_definition="recursive Git tree for every tracked source/test/doc path; excludes untracked evidence"

mkdir -p "$fixture_root/state" "$fixture_root/fixtures"
chmod 0777 "$fixture_root/state" "$fixture_root/fixtures"
if [ -z "$evidence" ]; then
  evidence="$fixture_root/evidence"
fi
mkdir -p "$evidence"

docker image inspect "$image" \
  --format '{{json .Id}} {{json .RepoDigests}} {{json .Os}}/{{json .Architecture}}' > "$evidence/image-identity.txt"
# Unraid's per-container Tailscale hook flattens Config.Cmd and evals it.
# Exercise the production target directly and through that launch mechanism.
original_cmd=$(docker image inspect "$image" --format '{{json .Config.Cmd}}' |
  "$python_bin" -c 'import json, sys; print(" ".join(json.load(sys.stdin)))')
for startup in direct shell; do
  mkdir -p "$fixture_root/$startup"
  chmod 0777 "$fixture_root/$startup"
  startup_container="$container_name-$startup"
  set -- "$image"
  if [ "$startup" = shell ]; then
    set -- --entrypoint /bin/sh -e ORG_ENTRYPOINT= -e ORG_POSTARGS= -e "ORG_CMD=$original_cmd" \
      "$image" -c 'eval "exec ${ORG_ENTRYPOINT} ${ORG_CMD} ${ORG_POSTARGS}"'
  fi
  docker run -d --name "$startup_container" --user "$(id -u):$(id -g)" \
    -p 127.0.0.1::8788 -v "$fixture_root/$startup:/data/config" "$@" >/dev/null
  startup_port=$(docker port "$startup_container" 8788/tcp | sed 's/.*://')
  wait_for_health "http://127.0.0.1:$startup_port" "$startup_container"
  docker logs "$startup_container" > "$evidence/$startup-startup.log" 2>&1
  docker stop "$startup_container" >/dev/null
  docker rm "$startup_container" >/dev/null
  startup_container=""
  echo "Production startup verified: $startup"
done

docker run -d --name "$container_name" \
  --user "$(id -u):$(id -g)" \
  -e PYTHONPATH=/app:/smoke \
  -p 127.0.0.1::8788 \
  -v "$fixture_root/state:/data/config" \
  -v "$fixture_root/fixtures:/fixtures" \
  -v "$repo_root/tests/runtime_app.py:/smoke/runtime_app.py:ro" \
  "$image" gunicorn --bind=0.0.0.0:8788 --workers=1 --threads=4 \
  --access-logfile=- --access-logformat='%(r)s %(s)s %(L)s'  'runtime_app:create_app()' >/dev/null
port=$(docker port "$container_name" 8788/tcp | sed 's/.*://')
base_url="http://127.0.0.1:$port"

wait_for_health "$base_url" "$container_name"

PYTHONPATH="$repo_root:$repo_root/tests${PYTHONPATH:+:$PYTHONPATH}" "$python_bin" tests/react_runtime_smoke.py \
  --base-url "$base_url" \
  --fixture-root "$fixture_root/fixtures" \
  --app-inbox /fixtures/inbox \
  --app-library /fixtures/library \
  --state-path "$fixture_root/state" \
  --evidence-dir "$evidence" \
  --source-commit "$source_commit" \
  --source-tree "$source_tree" \
  --source-set-definition "$source_set_definition"

# Verify diagnostic records reach Docker's ordinary log stream, not just Python handlers.
docker logs "$container_name" > "$evidence/container.log" 2>&1
"$python_bin" - "$evidence/container.log" <<'PYLOG'
import json
from pathlib import Path
import sys
records = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.startswith('{"event":"matching.')]
completed = [row for row in records if row['event'] == 'matching.completed']
assert {'inbox', 'library'} <= {row['source'] for row in completed}, 'Missing container match diagnostics'
assert any(row['candidates'] and 'penalties' in row['candidates'][0] for row in completed)
print(f"Container match diagnostics verified: {len(records)} records")
PYLOG
