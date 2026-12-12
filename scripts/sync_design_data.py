#!/usr/bin/env python3
"""Copy a consistent, private design snapshot from piserver without changing it."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
SSH = ['ssh', '-4', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
       '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'HostKeyAlias=piserver.local', '-o', f'UserKnownHostsFile={Path.home()}/.ssh/piserver_known_hosts',
       '-i', str(Path.home()/'.ssh/piserver_ed25519'), 'pablo@100.122.120.77']

# Only the in-memory backup is modified. Production is opened read-only.
REMOTE = r'''
import io, json, sqlite3, sys, tarfile, time
from pathlib import Path
root = Path('/srv/apps/nuacita/data')
source = sqlite3.connect(f'file:{root / "nua.db"}?mode=ro', uri=True)
db = sqlite3.connect(':memory:')
source.backup(db)
source.close()
db.execute('PRAGMA secure_delete=ON')
db.execute('DELETE FROM notification_deliveries')
db.execute('DELETE FROM push_subscriptions')
db.execute("INSERT OR REPLACE INTO settings VALUES ('notifications', 'false')")
db.commit()
db.execute('VACUUM')
manifest = {'source': 'piserver:/srv/apps/nuacita/data', 'copied_at': time.time(),
            'sessions': db.execute('SELECT count(*) FROM sessions').fetchone()[0],
            'episodes': db.execute('SELECT count(*) FROM episodes').fetchone()[0],
            'clips_copied': 0, 'clip_bytes': 0, 'missing_clips': []}
with tarfile.open(fileobj=sys.stdout.buffer, mode='w|gz') as archive:
    def add_bytes(name, data):
        info = tarfile.TarInfo(name)
        info.size, info.mode = len(data), 0o600
        archive.addfile(info, io.BytesIO(data))
    for cid, filename in db.execute('SELECT id,filename FROM clips WHERE available=1').fetchall():
        if Path(filename).name != filename:
            raise ValueError('Unexpected clip path')
        try:
            with (root/'clips'/filename).open('rb') as clip:
                info = archive.gettarinfo(fileobj=clip, arcname='clips/'+filename)
                info.mode = 0o600
                archive.addfile(info, clip)
                manifest['clips_copied'] += 1
                manifest['clip_bytes'] += info.size
        except FileNotFoundError:
            # Retention may remove a clip while the snapshot is being copied.
            db.execute('UPDATE clips SET available=0 WHERE id=?', (cid,))
            manifest['missing_clips'].append(cid)
    db.commit()
    add_bytes('nua.db', db.serialize())
    add_bytes('manifest.json', json.dumps(manifest, indent=2).encode())
'''


def main():
    os.umask(0o077)
    data = ROOT/'data'
    snapshots = data/'design-snapshots'
    snapshots.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    destination = snapshots/stamp
    with tempfile.TemporaryDirectory(prefix='.copy-', dir=snapshots) as temp:
        temp = Path(temp)
        archive_path = temp/'snapshot.tar.gz'
        with archive_path.open('wb') as output:
            subprocess.run(SSH+['sudo -n python3 -'], input=REMOTE.encode(), stdout=output, check=True)
        extracted = temp/'snapshot'
        extracted.mkdir()
        with tarfile.open(archive_path) as archive:
            for member in archive:
                parts = Path(member.name).parts
                allowed = member.name in ('nua.db', 'manifest.json') or (
                    len(parts) == 2 and parts[0] == 'clips' and parts[1].endswith('.wav'))
                if not member.isfile() or not allowed or '..' in parts:
                    raise ValueError('Unexpected snapshot member')
                target = extracted/member.name
                target.parent.mkdir(exist_ok=True)
                with archive.extractfile(member) as src, target.open('wb') as dst:
                    shutil.copyfileobj(src, dst)
        with sqlite3.connect(extracted/'nua.db') as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Snapshot failed SQLite integrity check')
            assert db.execute('SELECT count(*) FROM push_subscriptions').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM notification_deliveries').fetchone()[0] == 0
            filenames = [r[0] for r in db.execute('SELECT filename FROM clips WHERE available=1')]
            assert all((extracted/'clips'/name).is_file() for name in filenames)
        manifest = json.loads((extracted/'manifest.json').read_text())
        manifest['database_sha256'] = hashlib.sha256((extracted/'nua.db').read_bytes()).hexdigest()
        (extracted/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
        extracted.rename(destination)
    pointer = data/'design-preview-source.json'
    temporary = pointer.with_suffix('.tmp')
    temporary.write_text(json.dumps({'snapshot': str(destination)}, indent=2)+'\n')
    temporary.replace(pointer)
    print(json.dumps({'snapshot': str(destination), **manifest}, indent=2))


if __name__ == '__main__':
    main()
