"""Optional H.264 camera recorder. USB audio remains the source for inference.

Media time is anchored to first received FFmpeg progress, not the camera clock.
Each reconnect has a new anchor; missing video is never silently concatenated.
"""
import csv
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

MARKERS = {'departure': 'Salimos', 'return': 'Regresamos', 'lying': 'Se acostó',
           'door': 'Miró la puerta', 'pacing': 'Caminó repetidamente',
           'scratching': 'Rascó la puerta', 'out_of_frame': 'Fuera del encuadre', 'note': 'Observación'}
VIDEO_DEFAULTS = dict(camera_enabled=False, video_retention_days=7, max_video_mb=2048,
                      video_offset_seconds=0.0)


def validate_url(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('rtsp', 'rtsps') or not parsed.hostname or not parsed.port and parsed.netloc.endswith(':'):
            raise ValueError()
        if any(ord(c) < 33 for c in url) or len(url) > 2048:
            raise ValueError()
        return url
    except ValueError:
        raise ValueError('Usa una dirección rtsp:// o rtsps:// válida del puente.') from None


class Video:
    def __init__(self, store):
        self.store = store
        self.root = store.root / 'video'
        self.root.mkdir(exist_ok=True)
        self.stop_event = threading.Event()
        self.thread = None
        self.proc = None
        self.lock = threading.RLock()
        self.current = None
        self.last_frame = None
        self.reason = ''
        self.worker_error = False
        self.last_retention = 0
        with store.tx() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS video_runs(
              id TEXT PRIMARY KEY, session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
              started REAL NOT NULL, ended REAL, anchor REAL, offset REAL NOT NULL,
              reason TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS video_parts(
              id TEXT PRIMARY KEY, run_id TEXT REFERENCES video_runs(id) ON DELETE CASCADE,
              session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
              filename TEXT UNIQUE NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
              seconds REAL NOT NULL, available INTEGER DEFAULT 1);
            CREATE INDEX IF NOT EXISTS video_session ON video_parts(session_id,start);
            CREATE TABLE IF NOT EXISTS observations(
              id TEXT PRIMARY KEY, session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
              at REAL NOT NULL, kind TEXT NOT NULL, note TEXT DEFAULT '', created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS observations_session ON observations(session_id,at);
            ''')

    def config(self):
        cfg = VIDEO_DEFAULTS | self.store.config()
        return {k: cfg[k] for k in VIDEO_DEFAULTS} | {'configured': bool(self.url())}

    def url(self):
        secret = self.store.root / 'camera.json'
        try:
            return json.loads(secret.read_text()).get('url', '')
        except (FileNotFoundError, ValueError):
            return os.environ.get('NUA_CAMERA_URL', '')

    def configure(self, values, url=None):
        if self.store.active():
            raise ValueError('Termina la sesión antes de configurar la cámara.')
        if url:
            validate_url(url)
            path = self.store.root / 'camera.json'
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as f:
                json.dump({'url': url}, f)
            path.chmod(0o600)
        if values['camera_enabled'] and not self.url():
            raise ValueError('Configura primero la dirección RTSP del puente.')
        self.store.set_config(values)
        self.retention()
        return self.config()

    def probe(self):
        if not self.url():
            raise ValueError('Falta la dirección RTSP del puente.')
        validate_url(self.url())
        try:
            result = subprocess.run(['ffprobe', '-v', 'error', '-rtsp_transport', 'tcp',
                '-rw_timeout', '5000000', '-i', self.url(), '-select_streams', 'v:0',
                '-show_entries', 'stream=codec_name,width,height', '-of', 'json'],
                capture_output=True, timeout=10, check=True)
            stream = json.loads(result.stdout)['streams'][0]
            if stream['codec_name'] != 'h264':
                return {'ok': False, 'message': 'El video debe ser H.264. Cambia la salida del puente a H.264.'}
            return {'ok': True, 'message': 'Video H.264 accesible. Falta medir estabilidad y sincronización.',
                    'width': stream.get('width'), 'height': stream.get('height')}
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
            return {'ok': False, 'message': 'No se pudo recibir video. Comprueba el puente, su dirección y las credenciales.'}

    def boot(self):
        # Recover only finalized CSV entries, never expose an interrupted MP4.
        for run in self.store.rows('SELECT * FROM video_runs WHERE ended IS NULL'):
            self.ingest(run)
            with self.store.tx() as db:
                db.execute("UPDATE video_runs SET ended=?,reason='Servicio interrumpido' WHERE id=?", (time.time(), run['id']))
            self.clean_run(run)
        self.thread = threading.Thread(target=self._worker, name='camera', daemon=True)
        self.thread.start()

    def eligible(self):
        s = self.store.active()
        return s if (s and s['status'] == 'active' and s['source'] == 'microphone'
                     and s['mode'] in ('training', 'absence') and self.config()['camera_enabled'] and self.url()) else None

    def command(self, directory):
        # Copy H.264 without decoding/transcoding on the Pi. Two muxers, one camera connection.
        return ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
            '-rtsp_transport', 'tcp', '-rw_timeout', '5000000', '-i', self.url(),
            '-progress', 'pipe:1', '-stats_period', '0.5',
            '-map', '0:v:0', '-an', '-c:v', 'copy', '-f', 'segment', '-segment_time', '10',
            '-reset_timestamps', '1', '-segment_format', 'mp4', '-segment_format_options', 'movflags=+faststart',
            '-segment_list', str(directory / 'parts.csv'), '-segment_list_type', 'csv',
            str(directory / '%06d.mp4'),
            '-map', '0:v:0', '-an', '-c:v', 'copy', '-f', 'hls', '-hls_time', '2',
            '-hls_list_size', '5', '-hls_flags', 'delete_segments+temp_file',
            '-hls_segment_type', 'fmp4', '-hls_fmp4_init_filename', 'live-init.mp4',
            '-hls_segment_filename', str(directory / 'live-%06d.m4s'), str(directory / 'live.m3u8')]

    def _worker(self):
        while not self.stop_event.is_set():
            try:
                s = self.eligible()
                if s:
                    if shutil.disk_usage(self.root).free < 256 * 1024**2:
                        self.reason = 'Video detenido: menos de 256 MB libres. Libera espacio.'
                    else:
                        result = self.probe()
                        if result['ok'] and self.eligible() and self.eligible()['id'] == s['id']:
                            self.record(s)
                        else:
                            self.reason = result['message']
                else:
                    self.reason = ''
                self.worker_error = False
                if time.monotonic() - self.last_retention > 30:
                    self.retention()
                    self.last_retention = time.monotonic()
            except Exception:
                # Never log credentials, source URLs, subprocess args, or FFmpeg stderr.
                self.reason = 'Falló la captura de video. El servicio volverá a intentar.'
                self.worker_error = True
            self.stop_event.wait(2)

    def record(self, s):
        run = dict(id=uuid.uuid4().hex, session_id=s['id'], started=time.time(), anchor=None,
                   offset=self.config()['video_offset_seconds'])
        directory = self.root / run['id']
        directory.mkdir()
        with self.store.tx() as db:
            db.execute('INSERT INTO video_runs(id,session_id,started,offset) VALUES (?,?,?,?)',
                       (run['id'], s['id'], run['started'], run['offset']))
        proc = None
        reader = None
        last_progress = time.monotonic()
        first_progress = None
        self.reason = 'Conectando video…'
        try:
            proc = subprocess.Popen(self.command(directory), stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, bufsize=1)
            with self.lock:
                self.current, self.proc, self.last_frame = run, proc, None
            def progress():
                nonlocal last_progress, first_progress
                last_pts = -1
                for line in proc.stdout:
                    if line.startswith('out_time_us='):
                        try:
                            pts = int(line.partition('=')[2]) / 1_000_000
                        except ValueError:
                            continue
                        if pts < 0 or pts <= last_pts:
                            continue
                        last_pts = pts
                        last_progress = time.monotonic()
                        with self.lock:
                            self.last_frame = time.time()
                            if first_progress is None:
                                first_progress = self.last_frame
                                run['anchor'] = max(run['started'], first_progress - pts)
                                with self.store.tx() as db:
                                    db.execute('UPDATE video_runs SET anchor=? WHERE id=?', (run['anchor'], run['id']))
            reader = threading.Thread(target=progress, daemon=True)
            reader.start()
            while proc.poll() is None and not self.stop_event.wait(.25):
                active = self.eligible()
                if not active or active['id'] != s['id']:
                    self.reason = 'Captura terminada o pausada'
                    break
                if time.monotonic() - last_progress > 8:
                    self.reason = 'Video sin datos recientes; reconectando'
                    break
                if shutil.disk_usage(self.root).free < 256 * 1024**2:
                    self.reason = 'Video detenido por falta de espacio'
                    break
                self.ingest(run)
                if self.last_frame:
                    self.reason = ''
                if time.monotonic() - self.last_retention > 30:
                    self.retention()
                    self.last_retention = time.monotonic()
            if proc.poll() is not None:
                self.reason = 'La transmisión se interrumpió; reconectando'
        finally:
            if proc is not None:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2)
                if reader:
                    reader.join(timeout=2)
                proc.stdout.close()
            self.ingest(run)
            with self.store.tx() as db:
                db.execute('UPDATE video_runs SET ended=?,reason=? WHERE id=?', (time.time(), self.reason, run['id']))
            with self.lock:
                self.current = self.proc = None
                self.last_frame = None
            self.clean_run(run)

    def ingest(self, run):
        if run.get('anchor') is None:
            return
        directory = self.root / run['id']
        try:
            lines = (directory / 'parts.csv').read_text().splitlines()
        except FileNotFoundError:
            return
        for row in csv.reader(lines):
            if len(row) != 3 or not re.fullmatch(r'\d{6}\.mp4', row[0]):
                continue
            try:
                start, end = float(row[1]), float(row[2])
                if not all(map(math.isfinite, (start, end))) or end <= start:
                    continue
            except ValueError:
                continue
            filename = f"{run['id']}/{row[0]}"
            if not (self.root / filename).is_file():
                continue
            at = run['anchor'] + start + run['offset']
            with self.store.tx() as db:
                db.execute('INSERT OR IGNORE INTO video_parts(id,run_id,session_id,filename,start,end,seconds) VALUES (?,?,?,?,?,?,?)',
                           (uuid.uuid4().hex, run['id'], run['session_id'], filename, at, at + end-start, end-start))

    def clean_run(self, run):
        directory = self.root / run['id']
        known = {p['filename'] for p in self.store.rows('SELECT filename FROM video_parts WHERE run_id=? AND available=1', (run['id'],))}
        for path in directory.glob('*'):
            if str(path.relative_to(self.root)) not in known:
                path.unlink(missing_ok=True)
        if directory.exists() and not any(directory.iterdir()):
            directory.rmdir()

    def wait_stopped(self):
        # Called after the audio session is stopped/paused; the worker observes that state.
        with self.lock:
            proc = self.proc
        if proc and proc.poll() is None:
            proc.terminate()
        deadline = time.monotonic() + 7
        while self.current and time.monotonic() < deadline:
            time.sleep(.05)

    def shutdown(self):
        self.stop_event.set()
        self.wait_stopped()
        if self.thread:
            self.thread.join(timeout=12)

    def status(self):
        cfg = self.config()
        with self.lock:
            run = self.current
            age = time.time() - self.last_frame if self.last_frame else None
            fresh = bool(run and age is not None and age < 5 and self.proc and self.proc.poll() is None)
            playlist = bool(run and (self.root / run['id'] / 'live.m3u8').is_file())
            active = self.store.active()
            wanted = bool(active and active['source'] == 'microphone' and active['mode'] != 'calibration'
                          and active['status'] == 'active' and cfg['camera_enabled'])
            return dict(configured=cfg['configured'], enabled=cfg['camera_enabled'],
                        state='live' if fresh and playlist else 'waiting' if wanted else 'idle',
                        reason=self.reason if wanted else 'La cámara captura sólo durante sesiones activas.',
                        last_frame=self.last_frame, receive_age_seconds=age,
                        live_url=f"/api/camera/live/{run['id']}/live.m3u8" if fresh and playlist else None,
                        timing='approximate', offset_seconds=cfg['video_offset_seconds'])

    def parts(self, sid):
        return self.store.rows('SELECT id,run_id,start,end,seconds,available FROM video_parts WHERE session_id=? ORDER BY start,id', (sid,))

    def timeline(self, sid):
        s = self.store.session(sid)
        parts = self.parts(sid)
        finish = s['end'] if s['end'] is not None else time.time()
        cursor = s['start']
        gaps = []
        for p in parts:
            if not p['available']:
                continue
            start, end = max(s['start'], p['start']), min(finish, p['end'])
            if end <= start:
                continue
            if start > cursor:
                gaps.append(dict(start=cursor, end=start))
            cursor = max(cursor, end)
        if cursor < finish:
            gaps.append(dict(start=cursor, end=finish))
        runs = self.store.rows('SELECT id,started,ended,offset,reason FROM video_runs WHERE session_id=? ORDER BY started', (sid,))
        return dict(parts=parts, gaps=gaps, runs=runs, timing='approximate',
                    available_seconds=max(0, finish-s['start']-sum(g['end']-g['start'] for g in gaps)),
                    pending=bool(self.current and self.current['session_id'] == sid))

    def observations(self, sid):
        return self.store.rows('SELECT id,at,kind,note,created FROM observations WHERE session_id=? ORDER BY at,created', (sid,))

    def mark(self, sid, kind, note='', at=None):
        with self.store.tx() as db:
            s = self.store.session(sid)
            if not s:
                raise ValueError('Sesión no encontrada.')
            if kind not in MARKERS:
                raise ValueError('Observación no válida.')
            at = time.time() if at is None else at
            if not math.isfinite(at) or at < s['start'] or at > (s['end'] if s['end'] is not None else time.time()):
                raise ValueError('El momento debe estar dentro de la sesión.')
            oid = uuid.uuid4().hex
            db.execute('INSERT INTO observations VALUES (?,?,?,?,?,?)', (oid, sid, at, kind, note, time.time()))
        return self.store.one('SELECT id,at,kind,note FROM observations WHERE id=?', (oid,))

    def retention(self):
        cfg = self.config()
        rows = self.store.rows('SELECT * FROM video_parts WHERE available=1 ORDER BY start')
        sizes = {r['id']: (self.root / r['filename']).stat().st_size if (self.root / r['filename']).exists() else 0 for r in rows}
        total = sum(sizes.values())
        for r in rows:
            if r['end'] < time.time()-cfg['video_retention_days']*86400 or total > cfg['max_video_mb']*1024**2:
                (self.root / r['filename']).unlink(missing_ok=True)
                total -= sizes[r['id']]
                with self.store.tx() as db:
                    db.execute('UPDATE video_parts SET available=0 WHERE id=?', (r['id'],))

    def delete(self, sid):
        for run in self.store.rows('SELECT id FROM video_runs WHERE session_id=?', (sid,)):
            shutil.rmtree(self.root / run['id'], ignore_errors=True)
