#!/usr/bin/env python3
"""Serve the current UI using an editable local copy of the production snapshot."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8093)
    args = parser.parse_args()
    os.umask(0o077)
    pointer = ROOT/'data/design-preview-source.json'
    if not pointer.exists():
        parser.error('Run .venv/bin/python scripts/sync_design_data.py first.')
    snapshot = Path(json.loads(pointer.read_text())['snapshot']).resolve()
    if snapshot.parent != (ROOT/'data/design-snapshots').resolve():
        parser.error('Snapshot must live in data/design-snapshots.')
    work = ROOT/'data/design-preview'/snapshot.name
    if not work.exists():
        work.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(snapshot, work)
    # app.main creates its default application on import; point it at this copy.
    os.environ['NUA_DATA'] = str(work)
    import uvicorn
    from fastapi.responses import JSONResponse
    from app.main import create_app
    app = create_app(work, detector=object())
    app.state.store.set_config({'notifications': False})

    @app.middleware('http')
    async def preview_only(request, call_next):
        path = request.url.path
        blocked = path in ('/api/sessions', '/api/session/finish', '/api/session/pause', '/api/session/resume') or path.startswith(('/api/test/', '/api/push/', '/api/notifications/'))
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and blocked:
            return JSONResponse({'detail': 'Vista de diseño local: la captura y los avisos están desactivados.'}, status_code=409)
        return await call_next(request)

    print(f'DISEÑO LOCAL · copia de datos reales · http://127.0.0.1:{args.port}/#bitacora', flush=True)
    print(f'Datos editables: {work}', flush=True)
    # No engine, notifications, recovery or retention background jobs.
    uvicorn.run(app, host='127.0.0.1', port=args.port, lifespan='off', log_level='warning')


if __name__ == '__main__':
    main()
