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
            s = db.execute('SELECT start,monitoring_start,end,source,mode FROM sessions WHERE id=?', (sid,)).fetchone()
            if not s:
                raise LookupError('Sesión no encontrada.')
            if s['source'] != 'microphone' or s['mode'] != 'absence':
                raise ValueError('Sólo puedes ajustar el inicio de una ausencia real.')
            if start > s['monitoring_start']:
                raise ValueError('La salida debe comenzar antes de iniciar el monitoreo.')
            if start < s['monitoring_start'] - 7 * 86400:
                raise ValueError('El inicio no puede ser más de 7 días anterior al monitoreo.')
            db.execute('UPDATE sessions SET start=? WHERE id=?', (start, sid))
        return self.session(sid)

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
        rows = self.rows('SELECT start,end,kind,reason FROM intervals WHERE session_id=? ORDER BY start', (sid,))
        if s['start'] < s['monitoring_start']:
            rows.insert(0, dict(start=s['start'], end=s['monitoring_start'],
                                kind='unknown', reason='Monitoreo iniciado después de la salida'))
        end = s['end'] if s['end'] is not None else (now or time.time())
        if end-s['cursor'] > 0.00001:
            rows.append(dict(start=s['cursor'], end=end,
                             kind='paused' if s['status']=='paused' else 'unknown', reason='Sin análisis reciente'))
        return rows

    def summary(self, sid):
        s = self.session(sid)
        ints = self.intervals(sid)
        totals = dict(quiet=0.0, detected=0.0, unknown=0.0, paused=0.0)
        for i in ints:
            totals[i['kind']] += i['end']-i['start']
        eps = self.rows("SELECT start,end,review FROM episodes WHERE session_id=? AND label!='sample' ORDER BY start", (sid,))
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
        eps = self.rows('SELECT * FROM episodes WHERE session_id=? ORDER BY start DESC', (sid,))
        for e in eps:
            e['clips'] = self.rows('SELECT id,seconds,available FROM clips WHERE episode_id=? ORDER BY created,id', (e['id'],))
            e['notification'] = self.one('SELECT state,attempts,error FROM notifications WHERE episode_id=?', (e['id'],))
        return eps

    def quality(self, sid, kind, details, at=None):
        with self.tx() as db:
            db.execute('INSERT INTO quality(session_id,at,kind,details) VALUES (?,?,?,?)',
                       (sid,time.time() if at is None else at,kind,json.dumps(details)))
