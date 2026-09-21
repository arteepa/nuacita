#!/bin/sh
# Respaldo diario de nuacita: backup SQLite verificado → rotación local (30 días) → copia a Dropbox (BD + clips).
# Corre desde el crontab de pablo en piserver. Sigue el patrón de /srv/apps/fitz/respaldo-diario.sh.
set -eu

TS=$(date +%Y%m%d-%H%M%S)

python3 - "$TS" <<'EOF'
import sqlite3, sys
ts = sys.argv[1]
src = sqlite3.connect("/srv/apps/nuacita/data/nua.db", timeout=30)
dst = sqlite3.connect(f"/srv/apps/nuacita/backups/nua-{ts}.db")
src.backup(dst)
ic = dst.execute("PRAGMA integrity_check").fetchone()[0]
assert ic == "ok", f"integrity_check falló: {ic}"
dst.close()
src.close()
print(f"respaldo verificado: backups/nua-{ts}.db")
EOF

# Conserva solo los respaldos locales de los últimos 30 días.
find /srv/apps/nuacita/backups -name 'nua-*.db' -mtime +30 -delete

# Sube los respaldos de la BD a Dropbox (acumula; no borra lo que ya está allá).
rclone copy /srv/apps/nuacita/backups dropbox:_backups/nuacita --include 'nua-*.db' --log-level INFO

# Sube los clips de audio (incremental: rclone solo copia los nuevos o modificados).
rclone copy /srv/apps/nuacita/data/clips dropbox:_backups/nuacita/clips --include '*.wav' --log-level INFO
