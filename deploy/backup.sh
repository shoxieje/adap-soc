#!/usr/bin/env bash
# A consistent database + encrypted-blob backup. No key material is included.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dc() { bash deploy/compose.sh "$@"; }
destination="${1:-data/generated/backups/$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$(dirname "$destination")"
mkdir "$destination"
running=()
while IFS= read -r service; do
  case "$service" in
    backend|worker-checks|worker-monitor) running+=("$service") ;;
  esac
done < <(dc ps --status running --services)
resume() {
  if [[ ${#running[@]} -gt 0 ]]; then dc start "${running[@]}"; fi
}
trap resume EXIT
if [[ ${#running[@]} -gt 0 ]]; then dc stop -t 120 "${running[@]}"; fi
dc exec -T db pg_dump -U postgres -Fc ekyc > "$destination/database.dump"
dc run --rm --no-deps -T backend tar -cz -C /app/data/store . > "$destination/images.tar.gz"
python3 - "$destination" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
manifest = {}
for name in ("database.dump", "images.tar.gz"):
    with (root / name).open("rb") as stream:
        manifest[name] = hashlib.file_digest(stream, "sha256").hexdigest()
(root / "complete.json").write_text(json.dumps(manifest, indent=2) + "\n")
PY
echo "Completed backup: $destination (copy off-host; retain IMAGE_STORE_KEY separately)"
