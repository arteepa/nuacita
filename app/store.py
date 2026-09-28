"""SQLite persistence. All audio and personal records live outside the image."""
import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

DEFAULTS = dict(device="auto", timezone="America/Hermosillo", threshold=0.30,
                release_threshold=0.15, gap_seconds=3.0, retention_days=7,
                max_clip_mb=512, notifications=False, calibrated=False,
                notification_mode="grouped", notification_group_seconds=120,
                whimpers=False, location="Casa")


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "clips").mkdir(exist_ok=True)
        (self.root / "imports").mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.root / "nua.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(
          id TEXT PRIMARY KEY, start REAL NOT NULL, end REAL, status TEXT NOT NULL,
          source TEXT NOT NULL, mode TEXT NOT NULL, notes TEXT DEFAULT '',
          config TEXT NOT NULL, cursor REAL NOT NULL, pause_at REAL,
          finish_reason TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS intervals(
          id INTEGER PRIMARY KEY, session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
          start REAL NOT NULL, end REAL NOT NULL, kind TEXT NOT NULL, reason TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS intervals_session ON intervals(session_id,start);
        CREATE TABLE IF NOT EXISTS episodes(
          id TEXT PRIMARY KEY, session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
          start REAL NOT NULL, end REAL NOT NULL, label TEXT NOT NULL,
          score REAL NOT NULL, detected_seconds REAL NOT NULL, model TEXT NOT NULL,
          review TEXT DEFAULT 'pending', corrected_label TEXT DEFAULT '',
          note TEXT DEFAULT '', author TEXT DEFAULT '', reviewed_at REAL,
          pinned INTEGER DEFAULT 0, clip_error TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS episodes_session ON episodes(session_id,start);
        CREATE TABLE IF NOT EXISTS clips(
          id TEXT PRIMARY KEY, episode_id TEXT REFERENCES episodes(id) ON DELETE CASCADE,
          filename TEXT UNIQUE NOT NULL, seconds REAL NOT NULL, created REAL NOT NULL,
          available INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS notifications(
          id TEXT PRIMARY KEY, episode_id TEXT UNIQUE REFERENCES episodes(id) ON DELETE CASCADE,
          state TEXT NOT NULL, attempts INTEGER DEFAULT 0, created REAL NOT NULL,
          expires REAL NOT NULL, next_try REAL NOT NULL, error TEXT DEFAULT '', sent REAL);
        CREATE TABLE IF NOT EXISTS push_subscriptions(
          id TEXT PRIMARY KEY, endpoint TEXT UNIQUE NOT NULL, p256dh TEXT NOT NULL,
          auth TEXT NOT NULL, device TEXT NOT NULL, created REAL NOT NULL,
          last_seen REAL NOT NULL, disabled INTEGER DEFAULT 0, error TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS notification_deliveries(
          notification_id TEXT REFERENCES notifications(id) ON DELETE CASCADE,
          subscription_id TEXT REFERENCES push_subscriptions(id) ON DELETE CASCADE,
          state TEXT NOT NULL, attempts INTEGER DEFAULT 0, next_try REAL NOT NULL,
          error TEXT DEFAULT '', sent REAL,
          PRIMARY KEY(notification_id,subscription_id));
        CREATE INDEX IF NOT EXISTS notification_deliveries_pending
          ON notification_deliveries(state,next_try);
        CREATE TABLE IF NOT EXISTS quality(
          id INTEGER PRIMARY KEY, session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
          at REAL NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS quality_session ON quality(session_id,at);
        CREATE TABLE IF NOT EXISTS training_feedback(
          session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
          state TEXT NOT NULL CHECK(state IN ('calm','distress','unobserved')),
          recorded_at REAL NOT NULL);
        """)
        # Older sessions began monitoring when the outing began.
        if not any(row['name'] == 'monitoring_start' for row in self.db.execute('PRAGMA table_info(sessions)')):
            self.db.execute('ALTER TABLE sessions ADD COLUMN monitoring_start REAL')
            self.db.execute('UPDATE sessions SET monitoring_start=start')
        self.db.commit()

    @contextmanager
    def tx(self):
        with self.lock:
            try:
                yield self.db
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def rows(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        rows = self.rows(sql, args)
        return rows[0] if rows else None

    def config(self):
        return DEFAULTS | {r['key']: json.loads(r['value']) for r in self.rows('SELECT * FROM settings')}

    def set_config(self, values):
        with self.tx() as db:
            db.executemany('INSERT OR REPLACE INTO settings VALUES (?,?)',
                           [(k, json.dumps(v)) for k, v in values.items()])

    def session(self, sid):
        row = self.one('SELECT * FROM sessions WHERE id=?', (sid,))
        if row:
            row['config'] = json.loads(row['config'])
        return row

    def active(self):
        row = self.one("SELECT id FROM sessions WHERE end IS NULL ORDER BY start DESC LIMIT 1")
        return self.session(row['id']) if row else None

    def create_session(self, source, mode, start=None, training_seconds=None):
        now = time.time() if start is None else start
        sid = uuid.uuid4().hex
        with self.tx() as db:
            if db.execute('SELECT 1 FROM sessions WHERE end IS NULL').fetchone():
                raise ValueError('Ya hay una sesión en curso.')
            config = self.config()
            if mode == 'absence':
                config['notification_mode'] = 'summary_30m'
                config['notification_group_seconds'] = 1800
            if mode == 'training':
                from .training import plan
                config['training_plan'] = plan(self, training_seconds)
            db.execute('INSERT INTO sessions(id,start,monitoring_start,status,source,mode,config,cursor) VALUES (?,?,?,?,?,?,?,?)',
                       (sid, now, now, 'active', source, mode, json.dumps(config), now))
        return self.session(sid)

    def set_outing_start(self, sid, start):
        with self.tx() as db:
            s = db.execute('SELECT start,monitoring_start,end,source,mode,config FROM sessions WHERE id=?', (sid,)).fetchone()
            if not s:
                raise LookupError('Sesión no encontrada.')
            if s['source'] != 'microphone' or s['mode'] != 'absence':
                raise ValueError('Sólo puedes ajustar el inicio de una ausencia real.')
            if start > s['monitoring_start']:
                raise ValueError('La salida debe comenzar antes de iniciar el monitoreo.')
            if start < s['monitoring_start'] - 7 * 86400:
                raise ValueError('El inicio no puede ser más de 7 días anterior al monitoreo.')
            config = json.loads(s['config'])
            config.pop('start_estimated_from_detection', None)
            db.execute('UPDATE sessions SET start=?,config=? WHERE id=?',
                       (start, json.dumps(config), sid))
        return self.session(sid)

    def _outing_end_context(self, db, sid, end):
        s = db.execute('SELECT * FROM sessions WHERE id=?', (sid,)).fetchone()
        if not s:
            raise LookupError('Sesión no encontrada.')
        if s['source'] != 'microphone' or s['mode'] != 'absence':
            raise ValueError('Sólo puedes ajustar el regreso de una ausencia real.')
        if s['end'] is None:
            raise ValueError('Termina la ausencia antes de corregir el regreso.')
        recorded_end = max(s['end'], s['cursor'])
        if end < s['start']:
            raise ValueError('El regreso no puede ser anterior a la salida.')
        if end > recorded_end:
            raise ValueError('El regreso debe estar dentro del tiempo que quedó monitoreado.')
        tail = db.execute("""SELECT id,start,end FROM episodes
            WHERE session_id=? AND label!='sample' AND start>=? AND start<? ORDER BY start""",
            (sid, end, recorded_end)).fetchall()
        next_session = db.execute("""SELECT * FROM sessions
            WHERE id!=? AND source='microphone' AND mode='absence' AND start>=?
            ORDER BY start LIMIT 1""", (sid, recorded_end)).fetchone()
        if next_session and next_session['start'] - recorded_end > 900:
            next_session = None
        return s, recorded_end, tail, next_session

    def outing_end_preview(self, sid, end):
        with self.lock:
            s, recorded_end, tail, next_session = self._outing_end_context(self.db, sid, end)
            first = tail[0]['start'] if tail else None
            return dict(
                session_id=sid,
                end=end,
                recorded_end=recorded_end,
                tail_episode_count=len(tail),
                first_tail_detection=first,
                last_tail_detection=tail[-1]['end'] if tail else None,
                next_session=(dict(id=next_session['id'], start=next_session['start'],
                                   end=next_session['end']) if next_session else None),
                can_move_to_next=bool(tail and next_session),
            )

    def set_outing_end(self, sid, end, action='exclude', next_start=None):
        with self.tx() as db:
            s, recorded_end, tail, next_session = self._outing_end_context(db, sid, end)
            if action not in ('exclude', 'move_to_next'):
                raise ValueError('Elige qué hacer con el tramo posterior al regreso.')
            moved = 0
            inferred = False
            next_id = None
            if action == 'move_to_next':
                if not tail:
                    raise ValueError('No hay sonidos posteriores que mover.')
                if not next_session:
                    raise ValueError('No hay una ausencia siguiente cercana a la cual pasar los sonidos.')
                first = tail[0]['start']
                boundary = first if next_start is None else next_start
                if not end <= boundary <= first:
                    raise ValueError('La segunda salida debe estar entre el regreso y la primera detección posterior.')
                if boundary >= next_session['start']:
                    raise ValueError('La segunda salida debe ser anterior al inicio del monitoreo siguiente.')
                next_id = next_session['id']
                rows = db.execute("""SELECT * FROM intervals WHERE session_id=?
                    AND end>? AND start<? ORDER BY start,id""", (sid, boundary, recorded_end)).fetchall()
                for row in rows:
                    moved_start = max(row['start'], boundary)
                    moved_end = min(row['end'], recorded_end)
                    if moved_end <= moved_start:
                        continue
                    if row['start'] < moved_start:
                        db.execute('UPDATE intervals SET end=? WHERE id=?', (moved_start, row['id']))
                        db.execute("""INSERT INTO intervals(session_id,start,end,kind,reason)
                            VALUES (?,?,?,?,?)""", (next_id, moved_start, moved_end,
                                                     row['kind'], row['reason']))
                    else:
                        db.execute('UPDATE intervals SET session_id=?,end=? WHERE id=?',
                                   (next_id, moved_end, row['id']))
                moved = db.execute("""UPDATE episodes SET session_id=? WHERE session_id=?
                    AND start>=? AND start<?""", (next_id, sid, boundary, recorded_end)).rowcount
                db.execute("""UPDATE quality SET session_id=? WHERE session_id=?
                    AND at>=? AND at<?""", (next_id, sid, boundary, recorded_end))
                next_config = json.loads(next_session['config'])
                inferred = next_start is None
                if inferred:
                    next_config['start_estimated_from_detection'] = True
                else:
                    next_config.pop('start_estimated_from_detection', None)
                db.execute('UPDATE sessions SET start=?,config=? WHERE id=?',
                           (boundary, json.dumps(next_config), next_id))
            config = json.loads(s['config'])
            config.setdefault('original_return_time', s['end'])
            config['monitoring_end'] = recorded_end
            db.execute('UPDATE sessions SET end=?,config=? WHERE id=?',
                       (end, json.dumps(config), sid))
        return dict(session=self.session(sid), moved_episodes=moved,
                    next_session_id=next_id, next_start_estimated=inferred)

    def _interval(self, db, sid, start, end, kind, reason):
        if end-start < 0.00001:
            return
        last = db.execute('SELECT * FROM intervals WHERE session_id=? ORDER BY id DESC LIMIT 1', (sid,)).fetchone()
        if last and last['kind'] == kind and last['reason'] == reason and abs(last['end']-start) < 0.001:
            db.execute('UPDATE intervals SET end=? WHERE id=?', (end, last['id']))
        else:
            db.execute('INSERT INTO intervals(session_id,start,end,kind,reason) VALUES (?,?,?,?,?)',
                       (sid, start, end, kind, reason))

    def cover(self, sid, start, end, kind, reason=''):
        """Ordered coverage, clipping overlap and explicitly filling unprocessed gaps."""
        with self.tx() as db:
            s = db.execute('SELECT * FROM sessions WHERE id=?', (sid,)).fetchone()
            if not s or s['status'] != 'active':
                return
            start = s['cursor'] if abs(start-s['cursor'])<0.00001 else max(start, s['cursor'])
            if end <= start:
                return
            self._interval(db, sid, s['cursor'], start, 'unknown', 'Audio no analizado')
            self._interval(db, sid, start, end, kind, reason)
            db.execute('UPDATE sessions SET cursor=? WHERE id=?', (end, sid))

    def pause(self, sid, at):
        with self.tx() as db:
            s = self.session(sid)
            at = max(at, s['cursor'])
            self._interval(db, sid, s['cursor'], at, 'unknown', 'Audio no analizado')
            db.execute("UPDATE sessions SET status='paused',pause_at=?,cursor=? WHERE id=?", (at, at, sid))

    def resume(self, sid, at):
        with self.tx() as db:
            s = self.session(sid)
            at = max(at, s['cursor'])
            self._interval(db, sid, s['cursor'], at, 'paused', 'Pausa manual')
            db.execute("UPDATE sessions SET status='active',pause_at=NULL,cursor=? WHERE id=?", (at, sid))

    def finish(self, sid, at, reason='manual'):
        with self.tx() as db:
            s = self.session(sid)
            if not s or s['end'] is not None:
                return
            at = max(at, s['cursor'])
            kind = 'paused' if s['status'] == 'paused' else 'unknown'
            self._interval(db, sid, s['cursor'], at, kind,
                           'Pausa manual' if kind == 'paused' else 'Audio no analizado')
            db.execute("UPDATE sessions SET end=?,cursor=?,status='finished',finish_reason=? WHERE id=?",
                       (at, at, reason, sid))

    def recover(self):
        """No microphone auto-resume after a process restart; retain the unknown gap."""
        active = self.active()
        if active:
            self.finish(active['id'], time.time(), 'interrupted')

    def intervals(self, sid, now=None):
        s = self.session(sid)
        end = s['end'] if s['end'] is not None else (now or time.time())
        rows = self.rows('''SELECT start,end,kind,reason FROM intervals
            WHERE session_id=? AND end>? AND start<? ORDER BY start,id''', (sid, s['start'], end))
        result = []
        cursor = s['start']
        for row in rows:
            start = max(cursor, row['start'], s['start'])
            stop = min(end, row['end'])
            if start-cursor > 0.00001:
                reason = ('Monitoreo iniciado después de la salida'
                          if cursor < s['monitoring_start'] else 'Audio no analizado')
                result.append(dict(start=cursor, end=start, kind='unknown', reason=reason))
            if stop-start > 0.00001:
                result.append(dict(start=start, end=stop, kind=row['kind'], reason=row['reason']))
                cursor = stop
        if end-cursor > 0.00001 and (rows or s['cursor'] < end or s['start'] < s['monitoring_start']):
            kind = 'paused' if s['status']=='paused' and s['end'] is None else 'unknown'
            reason = ('Monitoreo iniciado después de la salida'
                      if cursor < s['monitoring_start'] else
                      'Pausa manual' if kind == 'paused' else 'Sin análisis reciente')
            result.append(dict(start=cursor, end=end, kind=kind, reason=reason))
        return result

    def summary(self, sid):
        s = self.session(sid)
        ints = self.intervals(sid)
        totals = dict(quiet=0.0, detected=0.0, unknown=0.0, paused=0.0)
        for i in ints:
            totals[i['kind']] += i['end']-i['start']
        end = s['end'] if s['end'] is not None else time.time()
        eps = self.rows("""SELECT start,end,review FROM episodes WHERE session_id=?
            AND label!='sample' AND start>=? AND start<? ORDER BY start""", (sid, s['start'], end))
        first = eps[0]['start'] if eps else None
        total = sum(totals.values())
        analyzed = totals['quiet']+totals['detected']
        return dict(seconds=totals, total=total, analyzed=analyzed,
                    coverage=analyzed/total if total else 0,
                    episodes=len(eps), reviewed=sum(e['review']!='pending' for e in eps),
                    first_detection=first-s['start'] if first is not None else None,
                    gaps_before_first=bool(first is not None and any(i['kind'] in ('unknown','paused') and i['start']<first for i in ints)),
                    longest_episode=max((e['end']-e['start'] for e in eps), default=0))

    def episodes(self, sid):
        s = self.session(sid)
        end = s['end'] if s['end'] is not None else time.time()
        eps = self.rows('''SELECT * FROM episodes WHERE session_id=?
            AND start>=? AND start<? ORDER BY start DESC''', (sid, s['start'], end))
        for e in eps:
            e['clips'] = self.rows('SELECT id,seconds,available FROM clips WHERE episode_id=? ORDER BY created,id', (e['id'],))
            e['notification'] = self.one('SELECT state,attempts,error FROM notifications WHERE episode_id=?', (e['id'],))
        return eps

    def quality(self, sid, kind, details, at=None):
        with self.tx() as db:
            db.execute('INSERT INTO quality(session_id,at,kind,details) VALUES (?,?,?,?)',
                       (sid,time.time() if at is None else at,kind,json.dumps(details)))
