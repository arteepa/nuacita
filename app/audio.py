import collections
import csv
import hashlib
import json
import logging
import math
import os
import queue
import re
import selectors
import shutil
import subprocess
import threading
import time
import uuid
import wave
from pathlib import Path

import numpy as np

LOG = logging.getLogger('nua.audio')
RATE = 16000
SAMPLES = 15600
BLOCK_SECONDS = SAMPLES / RATE
MODEL_SHA = '4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf'
MODEL_VERSION = 'yamnet-mediapipe-float32-v1:' + MODEL_SHA[:12]


def devices(device_root=None, sys_root=None):
    """ALSA card identifier, not the enumeration index, is the persisted selector."""
    result = []
    device_root = Path('/dev/snd') if device_root is None else Path(device_root)
    sys_root = Path('/sys/class/sound') if sys_root is None else Path(sys_root)
    for node in sorted(device_root.glob('pcmC*D*c')):
        match = re.fullmatch(r'pcmC(\d+)D(\d+)c', node.name)
        if not match:
            continue
        card, dev = (int(value) for value in match.groups())
        card_root = sys_root / f'card{card}'
        try:
            ident = (card_root / 'id').read_text().strip()
        except OSError:
            continue
        if not re.fullmatch(r'[A-Za-z0-9_-]+', ident):
            continue
        try:
            product = (card_root / 'device' / '..' / 'product').read_text().strip()
        except OSError:
            product = ''
        result.append(dict(id=f'plughw:CARD={ident},DEV={dev}', name=product or ident, card=ident))
    return result


class Detector:
    def __init__(self, model_dir):
        path = Path(model_dir) / 'yamnet.tflite'
        if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA:
            raise RuntimeError('El modelo no coincide con la versión verificada.')
        from tflite_runtime.interpreter import Interpreter
        self.interpreter = Interpreter(model_path=str(path), num_threads=2)
        self.interpreter.allocate_tensors()
        self.input = self.interpreter.get_input_details()[0]
        self.output = self.interpreter.get_output_details()[0]
        if list(self.input['shape']) != [SAMPLES] or self.input['dtype'] != np.float32:
            raise RuntimeError(f"Entrada del modelo incompatible: {self.input['shape']}")
        with (Path(model_dir) / 'yamnet_class_map.csv').open() as f:
            self.names = [r['display_name'] for r in csv.DictReader(f)]
        self.indices = {n: self.names.index(n) for n in ['Bark', 'Yip', 'Bow-wow', 'Howl', 'Whimper (dog)']}

    def predict(self, pcm):
        samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768.0
        if len(samples) < SAMPLES:
            samples = np.pad(samples, (0, SAMPLES-len(samples)))
        self.interpreter.set_tensor(self.input['index'], samples)
        self.interpreter.invoke()
        scores = self.interpreter.get_tensor(self.output['index']).reshape(-1)
        return {'bark': float(max(scores[self.indices[n]] for n in ('Bark','Yip','Bow-wow'))),
                'howl': float(scores[self.indices['Howl']]),
                'whimper': float(scores[self.indices['Whimper (dog)']])}


class ClipWriter:
    """Streams bounded WAV parts; a long episode never accumulates in RAM."""
    def __init__(self, store, eid):
        self.store, self.eid = store, eid
        self.handle = None
        self.frames = 0
        self.failed = False

    def append(self, pcm):
        if self.failed:
            return
        try:
            if not self.handle:
                if shutil.disk_usage(self.store.root).free < 128 * 1024**2:
                    raise OSError('Poco espacio en disco; no se guardó el clip.')
                self.cid = uuid.uuid4().hex
                self.path = self.store.root / 'clips' / f'{self.cid}.wav'
                self.handle = wave.open(str(self.path) + '.part', 'wb')
                self.handle.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                self.frames = 0
            self.handle.writeframesraw(pcm)
            self.frames += len(pcm)//2
            if self.frames >= RATE * 60:
                self.close()
        except (OSError, wave.Error) as exc:
            self.failed = True
            try:
                if self.handle:
                    self.handle.close()
            except OSError:
                pass
            self.handle = None
            with self.store.tx() as db:
                db.execute('UPDATE episodes SET clip_error=? WHERE id=?', (str(exc)[:300], self.eid))
            LOG.warning('Clip no disponible: %s', exc)

    def close(self):
        if not self.handle:
            return
        self.handle.close()
        self.handle = None
        Path(str(self.path)+'.part').replace(self.path)
        with self.store.tx() as db:
            db.execute('INSERT INTO clips(id,episode_id,filename,seconds,created) VALUES (?,?,?,?,?)',
                       (self.cid, self.eid, self.path.name, self.frames/RATE, time.time()))


class Episodes:
    def __init__(self, store, sid, config, notify=None):
        self.store, self.sid, self.config, self.notify = store, sid, config, notify
        self.ring = collections.deque(maxlen=6)
        self.active = None
        self.pending = []
        self.last_end = None

    def close_all(self):
        for ep in self.pending + ([self.active] if self.active else []):
            try:
                ep['writer'].close()
            except OSError as exc:
                with self.store.tx() as db:
                    db.execute('UPDATE episodes SET clip_error=? WHERE id=?', (str(exc)[:300], ep['id']))
        self.active = None
        self.pending = []
        self.ring.clear()
        self.last_end = None

    def process(self, start, pcm, scores):
        end = start + len(pcm)/2/RATE
        if self.last_end is not None and start-self.last_end > .05:
            self.close_all()
        if self.active and start-self.active['end'] >= self.config['gap_seconds']:
            self.pending.append(self.active)
            self.active = None
        allowed = ['bark','howl'] + (['whimper'] if self.config['whimpers'] else [])
        label = max(allowed, key=lambda k: scores[k])
        score = scores[label]
        threshold = self.config['release_threshold'] if self.active else self.config['threshold']
        hit = score >= threshold
        for ep in list(self.pending):
            remaining = ep['end'] + 5 - start
            if remaining > 0:
                ep['writer'].append(pcm[:int(min(remaining, end-start)*RATE)*2])
            if end >= ep['end']+5:
                ep['writer'].close()
                self.pending.remove(ep)
        if hit and not self.active:
            eid = uuid.uuid4().hex
            with self.store.tx() as db:
                db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                           (eid, self.sid, start, end, label, score, 0, MODEL_VERSION))
            self.active = dict(id=eid, end=end, writer=ClipWriter(self.store, eid))
            context = b''.join(self.ring)[-5*RATE*2:]
            if context:
                self.active['writer'].append(context)
            new_episode = (eid, label, start)
        else:
            new_episode = None
        if self.active:
            self.active['writer'].append(pcm)
            if hit:
                self.active['end'] = end
                with self.store.tx() as db:
                    db.execute('UPDATE episodes SET end=?,detected_seconds=detected_seconds+?,label=CASE WHEN ?>score THEN ? ELSE label END,score=MAX(score,?) WHERE id=?',
                               (end, end-start, score, label, score, self.active['id']))
        self.store.cover(self.sid, start, end, 'detected' if hit else 'quiet')
        self.ring.append(pcm)
        self.last_end = end
        if new_episode and self.notify:
            self.notify(*new_episode)
        return hit, label, score


class Engine:
    def __init__(self, store, model_dir, detector=None, notify=None):
        self.store, self.model_dir = store, model_dir
        self.detector, self.notify = detector, notify
        self.lock = threading.RLock()
        self.queue = queue.Queue(maxsize=4)
        self.stop_event = threading.Event()
        self.token = 0
        self.current = None
        self.processor = None
        self.proc = None
        self.model_error = ''
        self.capture_error = ''
        self.last_analysis = None
        self.last_capture = None
        self.last_hit = None
        self.rms_db = None
        self.clipping = 0
        self.inference_ms = None
        self.dropped_blocks = 0
        self.digital_zero_seconds = 0
        self.worker = None
        self.source_thread = None
        self.device = None
        self.session_clock = None
        self.last_quality = 0
        self.last_source = None

    def boot(self):
        self.store.recover()
        # Interrupted parts cannot be offered as complete clips.
        for p in (self.store.root/'clips').glob('*.part'):
            p.unlink(missing_ok=True)
        for p in (self.store.root/'imports').glob('*'):
            p.unlink(missing_ok=True)
        if not self.detector:
            try:
                self.detector = Detector(self.model_dir)
            except Exception as exc:
                self.model_error = f'Detector no disponible: {exc}'
                LOG.exception('No se pudo cargar YAMNet')
        self.worker = threading.Thread(target=self._worker, daemon=True, name='analysis')
        self.worker.start()

    def now(self):
        if self.session_clock:
            wall, mono = self.session_clock
            return wall + time.monotonic()-mono
        return time.time()

    def start(self, source='microphone', mode='absence', path=None, training_seconds=None):
        with self.lock:
            if self.current:
                raise ValueError('Termina la sesión actual antes de iniciar otra.')
            if not self.detector:
                raise ValueError(self.model_error or 'El detector todavía no está disponible.')
            s = self.store.create_session(source, mode, training_seconds=training_seconds)
            self.current = s
            self.last_source = source
            self.token += 1
            self.session_clock = (s['start'], time.monotonic())
            self.processor = Episodes(self.store, s['id'], s['config'], self._notify)
            self.last_analysis = self.last_capture = self.last_hit = None
            self.dropped_blocks = 0
            self.rms_db = None
            self.clipping = self.digital_zero_seconds = 0
            self.capture_error = ''
            self.last_quality = 0
            # Calibración retiene una muestra explícita, aunque no haya detecciones.
            self.calibration_writer = None
            if mode == 'calibration':
                eid = uuid.uuid4().hex
                with self.store.tx() as db:
                    db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                               (eid,s['id'],s['start'],s['start'],'sample',0,0,MODEL_VERSION))
                self.calibration_writer = ClipWriter(self.store,eid)
            target = self._file if path else self._microphone
            self.source_thread = threading.Thread(target=target, args=(self.token, s, path), daemon=True, name='capture')
            self.source_thread.start()
            return s

    def _notify(self, eid, label, at):
        if self.notify and self.current['source']=='microphone' and self.current['mode']!='calibration':
            self.notify(eid, label, at, self.current['config'])

    def _kill_capture(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = None

    def finish(self, reason='manual'):
        with self.lock:
            if not self.current:
                raise ValueError('No hay una sesión en curso.')
            sid = self.current['id']
            s = self.store.session(sid)
            self.token += 1
            self._kill_capture()
            if self.processor:
                self.processor.close_all()
            if self.calibration_writer:
                self.calibration_writer.close()
            end = s['cursor'] if s['source']=='wav' else self.now()
            self.store.finish(sid, end, reason)
            self.current = self.processor = None
            self.session_clock = None
            return sid

    def pause(self):
        with self.lock:
            if not self.current or self.current['status']!='active' or self.current['source']=='wav' or self.current['mode'] in ('calibration', 'training'):
                raise ValueError('Sólo se puede pausar una sesión de micrófono activa.')
            self.token += 1
            self._kill_capture()
            self.processor.close_all()
            self.store.pause(self.current['id'], self.now())
            self.current['status']='paused'

    def resume(self):
        with self.lock:
            if not self.current or self.current['status']!='paused':
                raise ValueError('No hay una sesión pausada.')
            self.store.resume(self.current['id'], self.now())
            self.current['status']='active'
            self.token += 1
            self.last_analysis = self.last_capture = self.last_hit = None
            self.source_thread = threading.Thread(target=self._microphone,args=(self.token,self.current,None),daemon=True)
            self.source_thread.start()

    def _valid(self, token):
        return not self.stop_event.is_set() and token==self.token

    def _enqueue(self, item, live):
        while self._valid(item[0]):
            try:
                self.queue.put(item, timeout=.1)
                return
            except queue.Full:
                if live:
                    try:
                        self.queue.get_nowait()
                        self.dropped_blocks += 1
                    except queue.Empty:
                        pass

    def _file(self, token, s, path):
        try:
            with wave.open(str(path),'rb') as f:
                offset = 0
                while self._valid(token):
                    pcm = f.readframes(SAMPLES)
                    if not pcm:
                        break
                    self._enqueue((token, s['start']+offset/RATE, pcm), False)
                    offset += len(pcm)//2
                self._enqueue((token, s['start']+offset/RATE, None), False)
        except Exception as exc:
            LOG.exception('No se pudo procesar WAV')
            self.capture_error = str(exc)[:300]
            if self._valid(token):
                self.finish('file_error')
        finally:
            Path(path).unlink(missing_ok=True)

    def _microphone(self, token, s, _):
        while self._valid(token):
            process = None
            try:
                found = devices()
                chosen = s['config']['device']
                if chosen == 'auto':
                    if len(found)!=1:
                        raise RuntimeError('Conecta el micrófono USB.' if not found else 'Hay varios micrófonos. Selecciona uno en Ajustes.')
                    chosen = found[0]['id']
                    self.store.set_config({'device':chosen})
                    s['config']['device'] = chosen
                    with self.store.tx() as db:
                        db.execute('UPDATE sessions SET config=? WHERE id=?',(json.dumps(s['config']),s['id']))
                if chosen not in [d['id'] for d in found]:
                    raise RuntimeError('El micrófono seleccionado está desconectado. Se reintentará automáticamente.')
                self.device = chosen
                process = subprocess.Popen(['arecord','--quiet','--fatal-errors','-D',chosen,'-t','raw','-f','S16_LE','-r',str(RATE),'-c','1'], stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
                with self.lock:
                    if not self._valid(token):
                        process.terminate()
                        break
                    self.proc = process
                selector = selectors.DefaultSelector()
                selector.register(process.stdout, selectors.EVENT_READ)
                buf = b''
                anchor = None
                offset = 0
                last_data = time.monotonic()
                try:
                    while self._valid(token):
                        if not selector.select(timeout=1):
                            if time.monotonic()-last_data>4:
                                raise RuntimeError('El micrófono dejó de entregar audio. Reconectando.')
                            continue
                        chunk = os.read(process.stdout.fileno(),SAMPLES*2-len(buf))
                        if not chunk:
                            process.wait(timeout=2)
                            detail = process.stderr.read(2000).decode(errors='replace').strip()
                            raise RuntimeError(detail or 'Captura interrumpida; se reintentará.')
                        last_data=time.monotonic()
                        buf += chunk
                        if len(buf)==SAMPLES*2:
                            if anchor is None:
                                anchor=self.now()-BLOCK_SECONDS
                            at=anchor+offset/RATE
                            if self.now()-(at+BLOCK_SECONDS)>3:
                                raise RuntimeError('Captura retrasada; reiniciando para analizar audio reciente.')
                            self.last_capture=time.time()
                            self.capture_error=''
                            self._enqueue((token, at, buf),True)
                            offset+=SAMPLES
                            buf=b''
                finally:
                    selector.close()
            except Exception as exc:
                if self._valid(token):
                    error=str(exc)[:300]
                    if error != self.capture_error:
                        self.store.quality(s['id'],'capture_error',{'reason':error},self.now())
                    self.capture_error=error
            finally:
                if process:
                    if process.poll() is None:
                        process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    process.stdout.close()
                    process.stderr.close()
            for _ in range(20):
                if not self._valid(token):
                    return
                self.stop_event.wait(.1)

    def _worker(self):
        while not self.stop_event.is_set():
            try:
                token, at, pcm=self.queue.get(timeout=.5)
            except queue.Empty:
                continue
            with self.lock:
                if not self._valid(token) or not self.current:
                    continue
                if pcm is None:
                    self.finish('file_complete')
                    continue
                try:
                    before=time.monotonic()
                    scores=self.detector.predict(pcm)
                    self.inference_ms=round((time.monotonic()-before)*1000,1)
                    arr=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
                    self.rms_db=round(20*math.log10(max(float(np.sqrt(np.mean(arr*arr))),1e-6)),1)
                    self.clipping=round(float(np.mean(np.abs(arr)>=.999))*100,2)
                    self.digital_zero_seconds = self.digital_zero_seconds+len(pcm)/2/RATE if not np.any(arr) else 0
                    if self.calibration_writer:
                        self.calibration_writer.append(pcm)
                        with self.store.tx() as db:
                            db.execute('UPDATE episodes SET end=? WHERE id=?',(at+len(pcm)/2/RATE,self.calibration_writer.eid))
                    hit, label, score=self.processor.process(at,pcm,scores)
                    self.last_analysis=time.time()
                    self.model_error=''
                    if time.monotonic()-self.last_quality>=10:
                        self.store.quality(self.current['id'],'measurement',dict(rms_db=self.rms_db,
                            clipping_percent=self.clipping,inference_ms=self.inference_ms,
                            dropped_blocks=self.dropped_blocks,digital_zero_seconds=self.digital_zero_seconds),at)
                        self.last_quality=time.monotonic()
                    if hit:
                        self.last_hit=time.time()
                    if self.current['mode']=='calibration' and self.now()-self.current['start']>=20:
                        self.finish('calibration_complete')
                except Exception as exc:
                    LOG.exception('Falló el análisis')
                    self.model_error=f'Análisis interrumpido: {exc}'[:300]
                    if self.processor:
                        self.processor.close_all()
            # End an unplugged calibration after 20 seconds too, via maintenance().

    def maintenance(self):
        with self.lock:
            if self.current and self.current['mode']=='calibration' and self.now()-self.current['start']>=20:
                self.finish('calibration_complete')

    def status(self):
        with self.lock:
            active=self.store.session(self.current['id']) if self.current else None
            now=time.time()
            recent=self.last_analysis is not None and now-self.last_analysis<5
            state='idle'
            reason='Inicia una sesión cuando salgas. El micrófono permanece apagado hasta entonces.'
            if active:
                if active['status']=='paused':
                    state,reason='paused','La captura está pausada por ti.'
                elif not recent or self.model_error or (active['source']=='microphone' and self.capture_error):
                    state,reason='unknown',self.model_error or self.capture_error or 'Esperando audio y análisis recientes.'
                elif self.last_hit and now-self.last_hit<5:
                    state,reason='detected','Posible vocalización. Escucha el clip para identificar el sonido.'
                else:
                    state,reason='quiet','El audio reciente no contiene vocalizaciones detectadas. Esto no demuestra calma.'
            return dict(active=active,state=state,reason=reason,server_time=now,
                        last_analysis=self.last_analysis,last_capture=self.last_capture,
                        model_ready=bool(self.detector),model_error=self.model_error,model=MODEL_VERSION,
                        capture_error=self.capture_error,device=self.device,rms_db=self.rms_db,
                        clipping_percent=self.clipping,inference_ms=self.inference_ms,
                        dropped_blocks=self.dropped_blocks,digital_zero_seconds=self.digital_zero_seconds,
                        queue_size=self.queue.qsize(),last_source=self.last_source,
                        worker_alive=bool(self.worker and self.worker.is_alive()))

    def shutdown(self):
        with self.lock:
            if self.current:
                self.finish('service_stopped')
            self.stop_event.set()
            self._kill_capture()
        if self.worker:
            self.worker.join(timeout=5)
