import asyncio
import base64
import binascii
import json
import logging
import os
import shutil
import subprocess
import threading
import time
import uuid
import wave
from urllib.parse import unquote, urlparse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .audio import Engine, RATE, devices
from .clips import CLIP_LOCK, clip_paths, playback_path
from .notifications import Notifications
from .store import Store
from . import training

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s %(message)s')
ROOT=Path(__file__).resolve().parent
VERSION='0.3.0'


class SessionInput(BaseModel):
    mode: Literal['absence','calibration','training']='absence'
    training_seconds: int | None=Field(default=None,ge=1,le=3600)

    @model_validator(mode='after')
    def training_only(self):
        if self.training_seconds is not None and self.mode != 'training':
            raise ValueError('La duración de práctica sólo corresponde a Entrenamiento.')
        return self


class SettingsInput(BaseModel):
    device: str=Field(default='auto',max_length=150,pattern=r'^(auto|plughw:CARD=[A-Za-z0-9_-]+,DEV=\d+)$')
    timezone: str='America/Hermosillo'
    threshold: float=Field(default=.30,ge=.01,le=1)
    release_threshold: float=Field(default=.15,ge=.01,le=1)
    gap_seconds: float=Field(default=3,ge=1,le=10)
    retention_days: int=Field(default=7,ge=1,le=90)
    max_clip_mb: int=Field(default=512,ge=32,le=4096)
    notifications: bool=False
    notification_mode: Literal['grouped','every_episode']='grouped'
    notification_group_seconds: int=Field(default=120,ge=1,le=3600)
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


class OutingStartInput(BaseModel):
    start: float=Field(ge=1)


class OutingEndPreviewInput(BaseModel):
    end: float=Field(ge=1)


class OutingEndInput(OutingEndPreviewInput):
    action: Literal['exclude','move_to_next']='exclude'
    next_start: float | None=Field(default=None,ge=1)


class TrainingFeedbackInput(BaseModel):
    state: Literal['calm','distress','unobserved']


class PushKeysInput(BaseModel):
    p256dh: str=Field(min_length=80,max_length=100,pattern=r'^[A-Za-z0-9_-]+={0,2}$')
    auth: str=Field(min_length=20,max_length=32,pattern=r'^[A-Za-z0-9_-]+={0,2}$')


class PushSubscriptionInput(BaseModel):
    endpoint: str=Field(min_length=40,max_length=4096)
    keys: PushKeysInput

    @model_validator(mode='after')
    def check_endpoint(self):
        parsed=urlparse(self.endpoint)
        if parsed.scheme!='https' or parsed.hostname!='web.push.apple.com' or parsed.username or parsed.password:
            raise ValueError('La suscripción no corresponde al servicio Web Push de Apple.')
        try:
            public=base64.urlsafe_b64decode(self.keys.p256dh+'='*((4-len(self.keys.p256dh)%4)%4))
            auth=base64.urlsafe_b64decode(self.keys.auth+'='*((4-len(self.keys.auth)%4)%4))
        except (binascii.Error,ValueError):
            raise ValueError('Las claves de la suscripción Web Push no son válidas.')
        if len(public)!=65 or public[0]!=4 or len(auth)!=16:
            raise ValueError('Las claves de la suscripción Web Push no tienen el formato esperado.')
        return self


class PushEndpointInput(BaseModel):
    endpoint: str=Field(min_length=40,max_length=4096)


def retention(store):
    with CLIP_LOCK:
        _retention(store)


def _retention(store):
    cfg=store.config()
    rows=store.rows('SELECT c.*,e.pinned FROM clips c JOIN episodes e ON e.id=c.episode_id WHERE c.available=1 ORDER BY c.created')
    sizes={r['id']:sum(p.stat().st_size for p in clip_paths(store.root/'clips'/r['filename']) if p.exists()) for r in rows}
    total=sum(sizes.values())
    for r in rows:
        if not r['pinned'] and (r['created']<time.time()-cfg['retention_days']*86400 or total>cfg['max_clip_mb']*1024**2):
            for path in clip_paths(store.root/'clips'/r['filename']):
                path.unlink(missing_ok=True)
            total-=sizes[r['id']]
            with store.tx() as db:
                db.execute('UPDATE clips SET available=0 WHERE id=?',(r['id'],))
    # A crash between rename and transaction can leave an orphan. Remove only old unreferenced files.
    known={p.name for r in store.rows('SELECT filename FROM clips WHERE available=1')
           for p in clip_paths(store.root/'clips'/r['filename'])}
    for path in (store.root/'clips').glob('*.wav'):
        if path.name not in known and path.stat().st_mtime<time.time()-3600:
            path.unlink(missing_ok=True)


def create_app(data_dir=None,detector=None):
    store=Store(data_dir or os.environ.get('NUA_DATA','data'))
    notifications=Notifications(store)
    engine=Engine(store,os.environ.get('NUA_MODELS',str(ROOT.parent/'models')),detector,notifications.enqueue)
    uploads=threading.Lock()
    background_stop=threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        engine.boot()
        notifications.boot()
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
        notifications.shutdown()
        maintenance_thread.join(timeout=3)

    app=FastAPI(title='Nua',version=VERSION,lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.state.store=store
    app.state.engine=engine
    app.state.notifications=notifications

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
        csp="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'self'; frame-src https://piserver.tail7d4b54.ts.net:9444; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if host.split(':')[0] in ('localhost','127.0.0.1'):
            csp="default-src 'self'; script-src 'self' http://localhost:8400; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'self' http://localhost:8400; frame-src https://piserver.tail7d4b54.ts.net:9444; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers['Content-Security-Policy']=csp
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
        current=engine.status()
        return current | dict(training=training.active_status(store,current['active']),version=VERSION,notifications_configured=notifications.configured,
            notifications_enabled=notifications.configured and cfg['notifications'] and cfg['calibrated'],timezone=cfg['timezone'],
            outing_start_editable=True,outing_end_editable=True)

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
            access='Acceso privado mediante Tailscale. Web Push requiere abrir Nua por HTTPS y añadirla a la pantalla de inicio.')

    @app.get('/api/settings')
    def get_settings():
        return store.config() | dict(notifications_configured=notifications.configured)

    @app.put('/api/settings')
    def set_settings(body:SettingsInput):
        with engine.lock:
            if engine.current:
                raise ValueError('Termina la sesión para cambiar los ajustes.')
            if body.notifications and not notifications.configured:
                raise ValueError('Activa los avisos en al menos un iPhone antes de habilitar las alertas automáticas.')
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
        return engine.start(mode=body.mode,training_seconds=body.training_seconds)

    @app.get('/api/training')
    def training_history():
        return training.overview(store)

    @app.put('/api/training/{sid}/feedback')
    def training_feedback(sid:str, body:TrainingFeedbackInput):
        try:
            return training.save_feedback(store, sid, body.state)
        except LookupError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/api/session/finish')
    def finish():
        return dict(id=engine.finish())

    @app.post('/api/session/pause')
    def pause():
        engine.pause()
        return dict(ok=True)

    @app.post('/api/session/resume')
    def resume():
        engine.resume()
        return dict(ok=True)

    @app.get('/api/sessions')
    def sessions(cards:bool=False):
        result=store.rows('SELECT id,start,monitoring_start,end,status,source,mode,notes,finish_reason FROM sessions ORDER BY start DESC LIMIT 200')
        for s in result:
            s['summary']=store.summary(s['id'])
            if cards and s['source']!='wav' and s['mode']!='calibration':
                s['config']={'location':store.session(s['id'])['config'].get('location', '')}
                s['intervals']=[{k:i[k] for k in ('start','end','kind')}
                                for i in store.intervals(s['id']) if i['kind']!='quiet']
        return result

    @app.get('/api/sessions/{sid}')
    def session(sid:str):
        return dict(session=require_session(sid),summary=store.summary(sid),episodes=store.episodes(sid),intervals=store.intervals(sid),
                    quality=[q|{'details':json.loads(q['details'])} for q in store.rows('SELECT at,kind,details FROM quality WHERE session_id=? ORDER BY at',(sid,))])

    @app.put('/api/sessions/{sid}/notes')
    def notes(sid:str,body:NotesInput):
        require_session(sid)
        with store.tx() as db:
            db.execute('UPDATE sessions SET notes=? WHERE id=?',(body.notes,sid))
        return dict(ok=True)

    @app.put('/api/sessions/{sid}/start')
    def outing_start(sid:str, body:OutingStartInput):
        if body.start > time.time():
            raise ValueError('La salida no puede empezar en el futuro.')
        try:
            return store.set_outing_start(sid, body.start)
        except LookupError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/api/sessions/{sid}/end/preview')
    def outing_end_preview(sid:str, body:OutingEndPreviewInput):
        if body.end > time.time():
            raise ValueError('El regreso no puede estar en el futuro.')
        try:
            return store.outing_end_preview(sid, body.end)
        except LookupError as exc:
            raise HTTPException(404, str(exc))

    @app.put('/api/sessions/{sid}/end')
    def outing_end(sid:str, body:OutingEndInput):
        if body.end > time.time():
            raise ValueError('El regreso no puede estar en el futuro.')
        with engine.lock:
            if engine.current:
                raise ValueError('Termina la sesión en curso antes de corregir un regreso.')
            try:
                return store.set_outing_end(sid, body.end, body.action, body.next_start)
            except LookupError as exc:
                raise HTTPException(404, str(exc))

    @app.delete('/api/sessions/{sid}')
    def delete_session(sid:str):
        with engine.lock, CLIP_LOCK:
            s=require_session(sid)
            if not s['end']:
                raise ValueError('Termina la sesión antes de borrarla.')
            clips=store.rows('SELECT c.filename FROM clips c JOIN episodes e ON e.id=c.episode_id WHERE e.session_id=?',(sid,))
            with store.tx() as db:
                db.execute('DELETE FROM sessions WHERE id=?',(sid,))
            for c in clips:
                for path in clip_paths(store.root/'clips'/c['filename']):
                    path.unlink(missing_ok=True)
        return dict(ok=True)

    @app.get('/api/sessions/{sid}/export')
    def export(sid:str):
        data=session(sid)
        return JSONResponse(data,headers={'Content-Disposition':f'attachment; filename="nua-{sid}.json"'})

    @app.put('/api/episodes/{eid}/review')
    def review(eid:str,body:ReviewInput):
        if not store.one('SELECT id FROM episodes WHERE id=?',(eid,)):
            raise HTTPException(404,'Episodio no encontrado.')
        with store.tx() as db:
            db.execute('UPDATE episodes SET review=?,corrected_label=?,note=?,author=?,reviewed_at=?,pinned=? WHERE id=?',
                       (body.review,body.corrected_label,body.note,body.author,time.time(),int(body.pinned),eid))
        return dict(ok=True)

    @app.get('/api/clips/{cid}')
    def clip(cid:str,context:bool=False):
        with CLIP_LOCK:
            row=store.one('SELECT c.*,e.label FROM clips c JOIN episodes e ON e.id=c.episode_id WHERE c.id=? AND c.available=1',(cid,))
            if not row or not (store.root/'clips'/row['filename']).exists():
                raise HTTPException(404,'El clip ya no está disponible; pudo vencer su retención.')
            original=store.root/'clips'/row['filename']
            path=original if context or row['label']=='sample' else playback_path(original)
            return FileResponse(path,media_type='audio/wav',filename=path.name,content_disposition_type='inline')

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

    @app.get('/api/push/status')
    def push_status():
        return notifications.status()

    @app.post('/api/push/subscriptions',status_code=201)
    def push_subscribe(body:PushSubscriptionInput,request:Request):
        return notifications.subscribe(body.endpoint,body.keys.p256dh,body.keys.auth,request.headers.get('user-agent','iPhone'))

    @app.delete('/api/push/subscriptions')
    def push_unsubscribe(body:PushEndpointInput):
        return notifications.unsubscribe(body.endpoint)

    @app.post('/api/notifications/test')
    def notification_test():
        try:
            accepted=notifications.send_test()
        except ValueError:
            raise
        except Exception:
            raise HTTPException(503,'No se confirmó el envío. Comprueba la conexión y vuelve a activar los avisos en el iPhone.')
        noun='dispositivo' if accepted==1 else 'dispositivos'
        return dict(ok=True,message=f'Prueba enviada a {accepted} {noun}. Comprueba su recepción con la pantalla bloqueada.')

    @app.get('/service-worker.js',include_in_schema=False)
    def service_worker():
        return FileResponse(
            ROOT/'static'/'service-worker.js',
            media_type='application/javascript',
            headers={'Service-Worker-Allowed':'/'},
        )

    @app.get('/')
    def index():
        return FileResponse(ROOT/'static'/'index.html')

    app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
    return app


app=create_app()
