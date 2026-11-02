#!/usr/bin/env python3
"""Respaldo consistente, copia externa verificada y poda local posterior."""
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time


def ejecutar(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900)


def main():
    os.umask(0o077)
    raiz = Path(__file__).resolve().parents[1]
    app = raiz.name
    configuraciones = {
        'fitz': ('fitz.db', 'fitz', 'dropbox:_backups/fitz'),
        'nuacita': ('nua.db', 'nua', 'dropbox:_backups/nuacita'),
    }
    base, prefijo, remoto = configuraciones[app]
    respaldos = raiz / 'backups'
    respaldos.mkdir(mode=0o700, exist_ok=True)
    with (respaldos / '.backup.lock').open('w') as bloqueo:
        fcntl.flock(bloqueo, fcntl.LOCK_EX)
        ahora = dt.datetime.now(dt.timezone.utc)
        copia = respaldos / (prefijo + '-' + ahora.strftime('%Y%m%dT%H%M%S%fZ') + '.db')
        with sqlite3.connect((raiz / 'data' / base).as_uri() + '?mode=ro', uri=True, timeout=30) as origen:
            with sqlite3.connect(copia) as destino:
                origen.backup(destino)
                if destino.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise RuntimeError('La copia SQLite no pasó integridad')
        remoto_copia = remoto + '/' + copia.name
        ejecutar('rclone', 'copyto', str(copia), remoto_copia)
        lectura = subprocess.run(['rclone', 'cat', remoto_copia], capture_output=True, check=True, timeout=180)
        huella = hashlib.sha256(copia.read_bytes()).hexdigest()
        if hashlib.sha256(lectura.stdout).hexdigest() != huella:
            raise RuntimeError('El respaldo remoto no coincide')
        if app == 'nuacita':
            ejecutar('rclone', 'copy', str(raiz / 'data/clips'), remoto + '/clips', '--include', '*.wav')
            ejecutar('rclone', 'check', str(raiz / 'data/clips'), remoto + '/clips', '--include', '*.wav', '--one-way')
        recibo = {'verified_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'scope': 'external',
                  'file': copia.name, 'sha256': huella, 'sqlite_integrity': 'ok',
                  'clips_checked': app == 'nuacita'}
        temporal = respaldos / '.backup-status.tmp'
        temporal.write_text(json.dumps(recibo, indent=2) + '\n')
        temporal.replace(respaldos / 'backup-status.json')
        # Nunca podar por una subida fallida; conservar la copia recién verificada.
        for antigua in respaldos.glob(prefijo + '-*.db'):
            if antigua != copia and antigua.stat().st_mtime < time.time() - 30 * 86400:
                antigua.unlink()
        print(json.dumps({'app': app, 'verified_at': recibo['verified_at'], 'status': 'ok'}))


if __name__ == '__main__':
    main()
