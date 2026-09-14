import asyncio
import json
import logging
import re
import zipfile
from collections import deque
import os
import shutil
import subprocess
import threading
import time
import uuid
import wave
from urllib.parse import unquote
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .audio import Engine, RATE, devices
from .notifications import Notifications
from .store import Store
from .video import Video, MARKERS

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s %(message)s')
ROOT=Path(__file__).resolve().parent
VERSION='0.2.0'


class SessionInput(BaseModel):
    mode: Literal['absence','training','calibration']='absence'


class SettingsInput(BaseModel):
    device: str=Field(default='auto',max_length=150,pattern=r'^(auto|plughw:CARD=[A-Za-z0-9_-]+,DEV=\d+)$')
    timezone: str='America/Hermosillo'
    threshold: float=Field(default=.30,ge=.01,le=1)
    release_threshold: float=Field(default=.15,ge=.01,le=1)
    gap_seconds: float=Field(default=3,ge=1,le=10)
    retention_days: int=Field(default=7,ge=1,le=90)
    max_clip_mb: int=Field(default=512,ge=32,le=4096)
    notifications: bool=False
    calibrated: bool=False
    whimpers: bool=False
    location: str=Field(default='Casa',max_length=120)

    @model_validator(mode='after')
    def check(self):
        if self.release_threshold>self.threshold:
            raise ValueError('El umbral de cierre debe ser menor o igual al de inicio.')
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError,ValueError):
            raise ValueError('Zona horaria no válida.')
        if self.notifications and not self.calibrated:
            raise ValueError('Valida primero el detector con grabaciones revisadas.')
        return self


class ReviewInput(BaseModel):
    review: Literal['pending','nua','other','uncertain']
    corrected_label: Literal['','bark','howl','whimper','other']=''
    note: str=Field(default='',max_length=2000)
    author: str=Field(default='',max_length=80)
    pinned: bool=False


class NotesInput(BaseModel):
    notes: str=Field(max_length=4000)


class CameraInput(BaseModel):
    camera_enabled: bool=False
    video_retention_days: int=Field(default=7,ge=1,le=30)
    max_video_mb: int=Field(default=2048,ge=128,le=16384)
    video_offset_seconds: float=Field(default=0,ge=-60,le=60,allow_inf_nan=False)
    url: str | None=Field(default=None,max_length=2048)


class ObservationInput(BaseModel):
    kind: Literal['departure','return','lying','door','pacing','scratching','out_of_frame','note']
    note: str=Field(default='',max_length=2000)
    at: float | None=Field(default=None,allow_inf_nan=False)


def retention(store):
    cfg=store.config()
    rows=store.rows('SELECT c.*,e.pinned FROM clips c JOIN episodes e ON e.id=c.episode_id WHERE c.available=1 ORDER BY c.created')
    sizes={r['id']:(store.root/'clips'/r['filename']).stat().st_size if (store.root/'clips'/r['filename']).exists() else 0 for r in rows}
    total=sum(sizes.values())
    for r in rows:
        if not r['pinned'] and (r['created']<time.time()-cfg['retention_days']*86400 or total>cfg['max_clip_mb']*1024**2):
            (store.root/'clips'/r['filename']).unlink(missing_ok=True)
            total-=sizes[r['id']]
            with store.tx() as db:
                db.execute('UPDATE clips SET available=0 WHERE id=?',(r['id'],))
    # A crash between rename and transaction can leave an orphan. Remove only old unreferenced files.
    known={r['filename'] for r in store.rows('SELECT filename FROM clips')}
    for path in (store.root/'clips').glob('*.wav'):
        if path.name not in known and path.stat().st_mtime<time.time()-3600:
            path.unlink(missing_ok=True)


def create_app(data_dir=None,detector=None):
    store=Store(data_dir or os.environ.get('NUA_DATA','data'))
    notifications=Notifications(store)
    engine=Engine(store,os.environ.get('NUA_MODELS',str(ROOT.parent/'models')),detector,notifications.enqueue)
    camera=Video(store)
    uploads=threading.Lock()
    background_stop=threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        engine.boot()
        notifications.boot()
        camera.boot()
        def maintain():
            tick=0
            while not background_stop.wait(1):
                try:
                    engine.maintenance()
                    tick+=1
                    if tick%60==0:
                        retention(store)
                except Exception:
                    logging.exception('Falló mantenimiento local')
        maintenance_thread=threading.Thread(target=maintain,daemon=True)
        maintenance_thread.start()
        yield
        background_stop.set()
        engine.shutdown()
        camera.shutdown()
        notifications.shutdown()
        maintenance_thread.join(timeout=3)

    app=FastAPI(title='Nua',version=VERSION,lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.state.store=store
    app.state.engine=engine
    app.state.camera=camera

    @app.middleware('http')
    async def security(request,call_next):
        # The first deployment is loopback-only behind authenticated SSH. Block browser CSRF.
        host=request.headers.get('host','')
        if host.split(':')[0] not in ('localhost','127.0.0.1','piserver.local','piserver.tail7d4b54.ts.net','100.122.120.77','testserver'):
            return JSONResponse({'detail':'Host no permitido.'},status_code=400)
        if request.method not in ('GET','HEAD','OPTIONS'):
            origin=request.headers.get('origin')
            if request.headers.get('sec-fetch-site')=='cross-site' or (origin and origin not in (f'http://{host}',f'https://{host}')):
                return JSONResponse({'detail':'Origen no permitido.'},status_code=403)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers['Cache-Control']='no-store'
        return response

    @app.exception_handler(ValueError)
    async def value_error(request,exc):
        return JSONResponse({'detail':str(exc)},status_code=409)

    def require_session(sid):
        s=store.session(sid)
        if not s:
            raise HTTPException(404,'Sesión no encontrada.')
        return s

    @app.get('/healthz')
    def health():
        alive=bool(engine.worker and engine.worker.is_alive())
        store.one('SELECT 1')
        return JSONResponse(dict(ok=alive,version=VERSION,model_ready=bool(engine.detector)),status_code=200 if alive else 503)

    @app.get('/api/status')
    def status():
        cfg=store.config()
        return engine.status() | dict(version=VERSION,notifications_configured=notifications.configured,
            camera=camera.status(),notifications_enabled=notifications.configured and cfg['notifications'] and cfg['calibrated'],timezone=cfg['timezone'])

    @app.get('/api/devices')
    def get_devices():
        return dict(devices=devices(),selected=store.config()['device'])

    @app.get('/api/diagnostics')
    def diagnostics():
        disk=shutil.disk_usage(store.root)
        temp=Path('/sys/class/thermal/thermal_zone0/temp')
        return engine.status() | dict(devices=devices(),disk_free_mb=round(disk.free/1024**2),
            disk_total_mb=round(disk.total/1024**2),temperature_c=float(temp.read_text())/1000 if temp.exists() else None,
            clip_mb=round(sum(p.stat().st_size for p in (store.root/'clips').glob('*') if p.is_file())/1024**2,2),
            access='Acceso privado mediante túnel SSH. La recepción en iPhone aún requiere configuración y prueba.')

    @app.get('/api/settings')
    def get_settings():
        return store.config() | dict(notifications_configured=notifications.configured)

    @app.put('/api/settings')
    def set_settings(body:SettingsInput):
        with engine.lock:
            if engine.current:
                raise ValueError('Termina la sesión para cambiar los ajustes.')
            if body.notifications and not notifications.configured:
                raise ValueError('Configura las credenciales de Pushover en el servidor antes de activar avisos.')
            values=body.model_dump()
            old=store.config()
            if any(old[k]!=values[k] for k in ['device','location','threshold','release_threshold','whimpers']):
                values['calibrated']=False
                values['notifications']=False
            store.set_config(values)
            retention(store)
            return store.config()

    @app.post('/api/sessions',status_code=201)
    def start(body:SessionInput):
        s=engine.start(mode=body.mode)
        if body.mode=='absence':
            camera.mark(s['id'],'departure',at=s['start'])
        return s

    @app.post('/api/session/finish')
    def finish():
        sid=engine.finish()
        s=store.session(sid)
        if s['source']=='microphone' and s['mode']!='calibration':
            camera.mark(sid,'return',at=s['end'])
        camera.wait_stopped()
        return dict(id=sid)

    @app.post('/api/session/pause')
    def pause():
        engine.pause()
        camera.wait_stopped()
        return dict(ok=True)

    @app.post('/api/session/resume')
    def resume():
        engine.resume()
        return dict(ok=True)

    @app.get('/api/sessions')
    def sessions():
        result=store.rows('SELECT id,start,end,status,source,mode,notes,finish_reason FROM sessions ORDER BY start DESC LIMIT 200')
        for s in result:
            s['summary']=store.summary(s['id'])
            s['observations']=camera.observations(s['id'])
            s['location']=store.session(s['id'])['config'].get('location','')
        return result

    @app.get('/api/sessions/{sid}')
    def session(sid:str):
        return dict(session=require_session(sid),summary=store.summary(sid),episodes=store.episodes(sid),intervals=store.intervals(sid),
                    video=camera.timeline(sid),observations=camera.observations(sid),quality=[q|{'details':json.loads(q['details'])} for q in store.rows('SELECT at,kind,details FROM quality WHERE session_id=? ORDER BY at',(sid,))])

    @app.put('/api/sessions/{sid}/notes')
    def notes(sid:str,body:NotesInput):
        require_session(sid)
        with store.tx() as db:
            db.execute('UPDATE sessions SET notes=? WHERE id=?',(body.notes,sid))
        return dict(ok=True)

    @app.delete('/api/sessions/{sid}')
    def delete_session(sid:str):
        with engine.lock:
            s=require_session(sid)
            if not s['end']:
                raise ValueError('Termina la sesión antes de borrarla.')
            clips=store.rows('SELECT c.filename FROM clips c JOIN episodes e ON e.id=c.episode_id WHERE e.session_id=?',(sid,))
            camera.delete(sid)
            with store.tx() as db:
                db.execute('DELETE FROM sessions WHERE id=?',(sid,))
            for c in clips:
                (store.root/'clips'/c['filename']).unlink(missing_ok=True)
        return dict(ok=True)

    @app.get('/api/sessions/{sid}/export')
    def export(sid:str):
        data=session(sid)
        return JSONResponse(data,headers={'Content-Disposition':f'attachment; filename="nua-{sid}.json"'})

    @app.get('/api/camera/config')
    def camera_config():
        return camera.config()

    @app.put('/api/camera/config')
    def camera_config_save(body:CameraInput):
        with engine.lock:
            return camera.configure(body.model_dump(exclude={'url'}),body.url)

    @app.post('/api/camera/probe')
    def camera_probe():
        return camera.probe()

    @app.get('/api/camera/live/{run_id}/{filename}')
    def camera_live(run_id:str,filename:str):
        status=camera.status()
        run=camera.current
        if not run or run['id']!=run_id or status['state']!='live':
            raise HTTPException(404,'No hay video reciente. Espera la reconexión.')
        if filename not in ('live.m3u8','live-init.mp4') and not re.fullmatch(r'live-\d{6}\.m4s',filename):
            raise HTTPException(404,'Archivo no encontrado.')
        path=camera.root/run_id/filename
        if not path.is_file():
            raise HTTPException(404,'El fragmento de video venció.')
        return FileResponse(path,media_type='application/vnd.apple.mpegurl' if filename.endswith('.m3u8') else 'video/mp4')

    @app.get('/api/videos/{vid}')
    def video_part(vid:str):
        part=store.one('SELECT * FROM video_parts WHERE id=? AND available=1',(vid,))
        if not part or not (camera.root/part['filename']).is_file():
            raise HTTPException(404,'Video no disponible; pudo vencer su retención.')
        return FileResponse(camera.root/part['filename'],media_type='video/mp4',filename=f'nua-{vid}.mp4',content_disposition_type='inline')

    @app.post('/api/sessions/{sid}/observations',status_code=201)
    def add_observation(sid:str,body:ObservationInput):
        require_session(sid)
        return camera.mark(sid,body.kind,body.note,body.at)

    @app.delete('/api/sessions/{sid}/observations/{oid}')
    def delete_observation(sid:str,oid:str):
        require_session(sid)
        with store.tx() as db:
            if not db.execute('DELETE FROM observations WHERE id=? AND session_id=?',(oid,sid)).rowcount:
                raise HTTPException(404,'Observación no encontrada.')
        return dict(ok=True)

    @app.get('/api/sessions/{sid}/archive')
    def archive(sid:str):
        data=session(sid)
        if data['session']['end'] is None or data['video']['pending']:
            raise ValueError('Termina la sesión y espera a que cierre el video antes de exportar.')
        files=[(camera.root/p['filename'],f"video/{p['id']}.mp4") for p in store.rows('SELECT * FROM video_parts WHERE session_id=? AND available=1',(sid,))]
        files += [(store.root/'clips'/p['filename'],f"audio/{p['id']}.wav") for p in store.rows('SELECT c.* FROM clips c JOIN episodes e ON e.id=c.episode_id WHERE e.session_id=? AND c.available=1',(sid,))]
        # Stream ZIP without duplicating a potentially large session on the Pi's disk.
        def chunks():
            pending=deque()
            class Sink:
                position=0
                def write(self,b):
                    pending.append(b)
                    self.position+=len(b)
                    return len(b)
                def tell(self): return self.position
                def flush(self): pass
            with zipfile.ZipFile(Sink(),'w',compression=zipfile.ZIP_STORED) as z:
                z.writestr('sesion.json',json.dumps(data,ensure_ascii=False,indent=2))
                z.writestr('LEEME.txt','Video sin audio de cámara. El audio USB está en audio/. Los tiempos de video son aproximados; los huecos y ajustes están en sesion.json. Los archivos eliminados por retención no se incluyen. Cada MP4 es una parte consecutiva, ordenada por los tiempos de sesion.json.')
                while pending: yield pending.popleft()
                for path,name in files:
                    try:
                        source=path.open('rb')
                    except FileNotFoundError:
                        continue
                    with source, z.open(name,'w',force_zip64=True) as dest:
                        while block:=source.read(256*1024):
                            dest.write(block)
                            while pending: yield pending.popleft()
                    while pending: yield pending.popleft()
            while pending: yield pending.popleft()
        return StreamingResponse(chunks(),media_type='application/zip',headers={'Content-Disposition':f'attachment; filename="nua-{sid}.zip"'})

    @app.put('/api/episodes/{eid}/review')
    def review(eid:str,body:ReviewInput):
        if not store.one('SELECT id FROM episodes WHERE id=?',(eid,)):
            raise HTTPException(404,'Episodio no encontrado.')
        with store.tx() as db:
            db.execute('UPDATE episodes SET review=?,corrected_label=?,note=?,author=?,reviewed_at=?,pinned=? WHERE id=?',
                       (body.review,body.corrected_label,body.note,body.author,time.time(),int(body.pinned),eid))
        return dict(ok=True)

    @app.get('/api/clips/{cid}')
    def clip(cid:str):
        row=store.one('SELECT * FROM clips WHERE id=? AND available=1',(cid,))
        if not row or not (store.root/'clips'/row['filename']).exists():
            raise HTTPException(404,'El clip ya no está disponible; pudo vencer su retención.')
        return FileResponse(store.root/'clips'/row['filename'],media_type='audio/wav',filename=row['filename'],content_disposition_type='inline')

    @app.post('/api/test/synthetic',status_code=201)
    def synthetic():
        with engine.lock:
            if engine.current:
                raise ValueError('Termina la sesión actual antes de probar.')
            path=store.root/'imports'/f'{uuid.uuid4().hex}.wav'
            with wave.open(str(path),'wb') as f:
                f.setparams((1,2,RATE,0,'NONE','not compressed'))
                f.writeframes(b'\0\0'*RATE*10)
            try:
                result=engine.start(source='wav',mode='test',path=path)
                with store.tx() as db:
                    db.execute('UPDATE sessions SET notes=? WHERE id=?',('Silencio digital de prueba · 10 segundos. No es una grabación de Nua.',result['id']))
                return result
            except Exception:
                path.unlink(missing_ok=True)
                raise

    @app.post('/api/test/wav',status_code=201)
    async def import_wav(request:Request):
        if not uploads.acquire(blocking=False):
            raise HTTPException(409,'Ya se está cargando otro archivo.')
        original=store.root/'imports'/f'{uuid.uuid4().hex}.upload'
        converted=original.with_suffix('.wav')
        started=False
        try:
            if engine.current:
                raise HTTPException(409,'Termina la sesión actual antes de cargar audio.')
            total=0
            with original.open('wb') as f:
                async for chunk in request.stream():
                    total+=len(chunk)
                    if total>40*1024**2:
                        raise HTTPException(413,'El WAV debe pesar menos de 40 MB.')
                    f.write(chunk)
            with original.open('rb') as f:
                header=f.read(12)
            if len(header)!=12 or header[:4]!=b'RIFF' or header[8:]!=b'WAVE':
                raise HTTPException(422,'Selecciona un archivo WAV válido.')
            def convert():
                try:
                    probe=subprocess.run(['ffprobe','-v','error','-f','wav','-show_entries','format=duration','-of','json',str(original)],check=True,capture_output=True,timeout=10)
                    seconds=float(json.loads(probe.stdout)['format']['duration'])
                    if not .1<=seconds<=1200:
                        raise ValueError('Duración fuera de límites.')
                    subprocess.run(['ffmpeg','-nostdin','-v','error','-f','wav','-i',str(original),'-t','1200','-ac','1','-ar',str(RATE),'-c:a','pcm_s16le',str(converted)],check=True,capture_output=True,timeout=60)
                    with wave.open(str(converted),'rb') as f:
                        if f.getnframes()<RATE//10:
                            raise ValueError('El archivo no contiene suficiente audio.')
                except (subprocess.SubprocessError,wave.Error,ValueError,KeyError):
                    raise HTTPException(422,'No se pudo leer ese WAV. Prueba con PCM y una duración menor a 20 minutos.')
            await run_in_threadpool(convert)
            result=engine.start(source='wav',mode='test',path=converted)
            started=True
            name=Path(unquote(request.headers.get('x-audio-name','Archivo WAV'))).name[:120]
            with store.tx() as db:
                db.execute('UPDATE sessions SET notes=? WHERE id=?',(f'Archivo de prueba: {name}. No es captura en directo.',result['id']))
            return result
        finally:
            original.unlink(missing_ok=True)
            if not started:
                converted.unlink(missing_ok=True)
            uploads.release()

    @app.post('/api/notifications/test')
    def notification_test():
        try:
            notifications.send('Prueba de Nua. Este aviso no corresponde a una vocalización detectada.')
        except ValueError:
            raise
        except Exception:
            raise HTTPException(503,'No se confirmó el envío. Comprueba la configuración del proveedor y la conexión.')
        return dict(ok=True,message='Pushover aceptó el aviso. Comprueba su recepción en el iPhone.')

    @app.get('/')
    def index():
        return FileResponse(ROOT/'static'/'index.html')

    app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
    return app


app=create_app()
