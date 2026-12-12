#!/usr/bin/env python3
"""Back up SQLite and apply code on the Pi only when no session is active."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ['sudo', '-n', 'docker', 'compose', '-p', 'nuacita', '-f', str(ROOT / 'compose.yaml')]


def status():
    with urllib.request.urlopen('http://127.0.0.1:8087/api/status', timeout=10) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='Rebuild after changing dependencies or Dockerfile')
    args = parser.parse_args()
    if ROOT != Path('/srv/apps/nuacita'):
        sys.exit('Ejecuta este comando en /srv/apps/nuacita del Pi.')
    if status().get('active'):
        sys.exit('Hay una sesión activa. Termínala en la app antes de aplicar cambios.')
    subprocess.run(COMPOSE + ['config', '--quiet'], check=True)
    backup_code = '''import datetime,hashlib,json,os,pathlib,sqlite3
os.umask(0o077)
root=pathlib.Path('/srv/apps/nuacita/data')
target=root/'backups'/('before-apply-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.db')
target.parent.mkdir(exist_ok=True)
src=sqlite3.connect('file:'+str(root/'nua.db')+'?mode=ro',uri=True)
if src.execute('SELECT count(*) FROM sessions WHERE end IS NULL').fetchone()[0]:
 raise SystemExit('Hay una sesión abierta en SQLite; no se reiniciará.')
dst=sqlite3.connect(target)
src.backup(dst)
assert dst.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
dst.close();src.close()
print(json.dumps({'backup':str(target),'integrity':'ok','sha256':hashlib.sha256(target.read_bytes()).hexdigest()}))
'''
    subprocess.run(['sudo', '-n', 'python3', '-c', backup_code], check=True)
    if args.build:
        image = subprocess.check_output(
            ['sudo', '-n', 'docker', 'inspect', '-f', '{{.Image}}', 'nuacita-app-1'], text=True
        ).strip()
        subprocess.run(['sudo', '-n', 'docker', 'tag', image, 'nuacita:previous'], check=True)
        subprocess.run(COMPOSE + ['build', 'app'], check=True)
    if status().get('active'):
        sys.exit('Se inició una sesión durante la preparación. No se reinició el servicio.')
    subprocess.run(COMPOSE + ['up', '-d', '--no-build', '--force-recreate', '--wait', '--wait-timeout', '120', 'app'], check=True)
    with urllib.request.urlopen('http://127.0.0.1:8087/healthz', timeout=10) as response:
        health = json.load(response)
    if not health.get('ok') or not health.get('model_ready'):
        sys.exit(f'El servicio no está listo: {health}')
    print(json.dumps(health))


if __name__ == '__main__':
    main()
