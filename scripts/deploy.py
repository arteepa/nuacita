#!/usr/bin/env python3
"""Deploy this app only. Reads the host's current policy on every invocation."""
import io
import pathlib
import subprocess
import tarfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
SSH=['ssh','-4','-o','BatchMode=yes','-o','ConnectTimeout=10','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','HostKeyAlias=piserver.local','-o','UserKnownHostsFile='+str(pathlib.Path.home()/'.ssh/piserver_known_hosts'),'-i',str(pathlib.Path.home()/'.ssh/piserver_ed25519'),'pablo@100.122.120.77']
def remote(command, **kwargs):
    return subprocess.run(SSH+[command],check=True,**kwargs)

remote('sudo -n cat /etc/piserver/DEPLOY.md')
remote('if test -f /srv/apps/nuacita/DEPLOY.md; then cat /srv/apps/nuacita/DEPLOY.md; fi; sudo -n docker ps --format "{{.Names}} {{.Ports}}"; df -h /srv; free -m')
remote('sudo -n mkdir -p /srv/apps/nuacita/data /etc/piserver/secrets/nuacita; sudo -n chmod 700 /etc/piserver/secrets/nuacita; sudo -n touch /etc/piserver/secrets/nuacita/app.env; sudo -n chmod 600 /etc/piserver/secrets/nuacita/app.env; sudo -n chown 10001:10001 /srv/apps/nuacita/data')
# Consistent pre-update SQLite backup, with prior image retained for rollback.
remote("if test -f /srv/apps/nuacita/data/nua.db; then sudo -n python3 -c 'import sqlite3,pathlib,time; p=pathlib.Path(\"/srv/apps/nuacita/data/backups\"); p.mkdir(exist_ok=True); src=sqlite3.connect(\"/srv/apps/nuacita/data/nua.db\"); dst=sqlite3.connect(p/(\"before-\"+str(int(time.time()))+\".db\")); src.backup(dst); dst.close(); src.close()'; fi; deployed_image=$(sudo -n docker inspect -f '{{.Config.Image}}' nuacita-app-1 2>/dev/null || true); if test -n \"$deployed_image\" && sudo -n docker image inspect \"$deployed_image\" >/dev/null 2>&1; then sudo -n docker tag \"$deployed_image\" nuacita:previous; fi")
buffer=io.BytesIO()
with tarfile.open(fileobj=buffer,mode='w:gz') as archive:
    for name in ['app','models','tests','scripts','docs','requirements.txt','Dockerfile','compose.yaml','.dockerignore','README.md','DEPLOY.md','PRODUCT.md','DESIGN.md']:
        path=ROOT/name
        if path.exists():
            archive.add(path,arcname=name,filter=lambda info: None if '__pycache__' in info.name else info)
remote('sudo -n tar -xzf - -C /srv/apps/nuacita',input=buffer.getvalue())
remote('cd /srv/apps/nuacita && sudo -n docker compose config --quiet && sudo -n docker compose build && sudo -n docker compose up -d && sudo -n docker compose ps')
