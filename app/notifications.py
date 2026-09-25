"""Standards-based Web Push delivery. Audio never leaves the Raspberry."""
import base64
import json
import logging
import os
import threading
import time
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush


LOG = logging.getLogger('nua.notifications')
ABSENCE_COOLDOWN_SECONDS = 30 * 60


def _b64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=').decode('ascii')


class Notifications:
    def __init__(self, store):
        self.store = store
        self.key_path = store.root / 'webpush-vapid-private.pem'
        self.subject = os.environ.get('WEBPUSH_SUBJECT', 'https://piserver.tail7d4b54.ts.net')
        self.public_key = ''
        self.stop = threading.Event()
        self.thread = None
        try:
            self._load_or_create_key()
        except Exception:
            LOG.exception('No se pudieron preparar las claves Web Push')

    def _load_or_create_key(self):
        if self.key_path.exists():
            private_key = serialization.load_pem_private_key(self.key_path.read_bytes(), password=None)
        else:
            private_key = ec.generate_private_key(ec.SECP256R1())
            encoded = private_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            temporary = self.key_path.with_suffix('.tmp')
            temporary.write_bytes(encoded)
            temporary.chmod(0o600)
            temporary.replace(self.key_path)
        if not isinstance(private_key, ec.EllipticCurvePrivateKey) or private_key.curve.name != 'secp256r1':
            raise ValueError('La clave Web Push no usa la curva P-256.')
        public = private_key.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
        self.public_key = _b64url(public)

    @property
    def configured(self):
        return bool(self.public_key and self.subscription_count)

    @property
    def subscription_count(self):
        row = self.store.one('SELECT COUNT(*) count FROM push_subscriptions WHERE disabled=0')
        return row['count'] if row else 0

    def status(self):
        return {
            'available': bool(self.public_key),
            'configured': self.configured,
            'public_key': self.public_key,
            'subscriptions': self.subscription_count,
        }

    def subscribe(self, endpoint, p256dh, auth, device='iPhone'):
        now = time.time()
        with self.store.tx() as db:
            db.execute(
                '''INSERT INTO push_subscriptions(id,endpoint,p256dh,auth,device,created,last_seen,disabled,error)
                   VALUES (?,?,?,?,?,?,?,0,'')
                   ON CONFLICT(endpoint) DO UPDATE SET p256dh=excluded.p256dh,auth=excluded.auth,
                     device=excluded.device,last_seen=excluded.last_seen,disabled=0,error='' ''',
                (uuid.uuid4().hex, endpoint, p256dh, auth, device[:120], now, now),
            )
        return self.status()

    def unsubscribe(self, endpoint):
        affected = []
        with self.store.tx() as db:
            row = db.execute('SELECT id FROM push_subscriptions WHERE endpoint=?', (endpoint,)).fetchone()
            if row:
                affected = [r['notification_id'] for r in db.execute(
                    "SELECT notification_id FROM notification_deliveries WHERE subscription_id=? AND state='pending'",
                    (row['id'],),
                ).fetchall()]
                db.execute("UPDATE notification_deliveries SET state='cancelled',error='Suscripción retirada.' WHERE subscription_id=? AND state='pending'", (row['id'],))
                db.execute("UPDATE push_subscriptions SET disabled=1,error='Suscripción retirada.' WHERE id=?", (row['id'],))
        for notification_id in affected:
            self._refresh(notification_id)
        return self.status()

    def enqueue(self, eid, label, at, config):
        if not self.configured or not config['notifications'] or not config['calibrated']:
            return
        episode = self.store.one(
            'SELECT s.id session_id,s.mode FROM episodes e JOIN sessions s ON s.id=e.session_id WHERE e.id=?',
            (eid,),
        )
        if not episode:
            return
        now = time.time()
        state = 'pending'
        if episode['mode'] == 'absence':
            last = self.store.one(
                """SELECT COALESCE(n.sent,n.created) anchor FROM notifications n
                   JOIN episodes e ON e.id=n.episode_id
                   WHERE e.session_id=? AND n.state IN ('pending','accepted','partial')
                   ORDER BY anchor DESC LIMIT 1""",
                (episode['session_id'],),
            )
            if last and now - last['anchor'] < ABSENCE_COOLDOWN_SECONDS:
                state = 'suppressed'
        notification_id = uuid.uuid4().hex
        with self.store.tx() as db:
            inserted = db.execute(
                'INSERT OR IGNORE INTO notifications(id,episode_id,state,created,expires,next_try) VALUES (?,?,?,?,?,?)',
                (notification_id, eid, state, now, min(at+60, now+60), now),
            ).rowcount
            if inserted and state == 'pending':
                db.execute(
                    """INSERT INTO notification_deliveries(notification_id,subscription_id,state,next_try)
                       SELECT ?,id,'pending',? FROM push_subscriptions WHERE disabled=0""",
                    (notification_id, now),
                )

    def _absence_summary(self, row):
        end = row['notification_created']
        session = self.store.one('SELECT start FROM sessions WHERE id=?', (row['session_id'],))
        start = max(session['start'], end - ABSENCE_COOLDOWN_SECONDS)
        episodes = self.store.one(
            "SELECT COUNT(*) count FROM episodes WHERE session_id=? AND start>=? AND start<=? AND label!='sample'",
            (row['session_id'], start, end),
        )['count']
        intervals = self.store.rows(
            'SELECT start,end,kind FROM intervals WHERE session_id=? AND end>? AND start<?',
            (row['session_id'], start, end),
        )
        analyzed = detected = 0.0
        for interval in intervals:
            seconds = max(0.0, min(interval['end'], end) - max(interval['start'], start))
            if interval['kind'] in ('quiet', 'detected'):
                analyzed += seconds
                if interval['kind'] == 'detected':
                    detected += seconds
        count = f"{episodes} episodio{'s' if episodes != 1 else ''}"
        if not analyzed:
            return f'30 min: {count} · audio incompleto'
        percent = 100 * detected / analyzed
        amount = '<0,1' if 0 < percent < 0.05 else f'{percent:.1f}'.replace('.', ',')
        body = f'30 min: {count} · {amount}% del audio'
        if analyzed < 0.95 * (end - start):
            body += ' · incompleto'
        return body

    def _payload(self, row, test=False):
        if test:
            return {
                'title': 'Nua',
                'body': 'Prueba recibida. Este aviso no corresponde a una vocalización.',
                'tag': 'nua-test',
                'url': '/#ajustes',
                'timestamp': int(time.time()*1000),
            }
        label = {'bark': 'ladrido', 'howl': 'aullido', 'whimper': 'quejido canino'}.get(row['label'], 'vocalización')
        if row.get('mode') == 'training':
            return {
                'title': 'Regresa con calma',
                'body': 'Posible vocalización. Vuelve con calma y acorta la próxima práctica.',
                'tag': f"nua-training-{row['session_id']}",
                'url': f"/#entrenamiento?session={row['session_id']}",
                'timestamp': int(row['episode_start']*1000),
            }
        previous = self.store.one(
            """SELECT 1 FROM notifications n JOIN episodes e ON e.id=n.episode_id
               WHERE e.session_id=? AND n.id!=? AND n.state IN ('pending','accepted','partial')
               LIMIT 1""",
            (row['session_id'], row['notification_id']),
        )
        first_body = 'Primera vocalización detectada desde que comenzó el monitoreo.'
        if not previous:
            session = self.store.one('SELECT start,monitoring_start FROM sessions WHERE id=?', (row['session_id'],))
            if session['monitoring_start'] - session['start'] >= 1:
                minutes = max(1, round((session['monitoring_start'] - session['start']) / 60))
                first_body = (f'Primera vocalización detectada. Sin información de los primeros '
                              f'{minutes} min de la salida; el monitoreo comenzó después.')
        return {
            'title': 'Actividad en la salida' if previous else label.capitalize(),
            'body': self._absence_summary(row) if previous else first_body,
            'tag': f"nua-episode-{row['episode_id']}",
            'url': f"/#historial?session={row['session_id']}&episode={row['episode_id']}",
            'timestamp': int(row['episode_start']*1000),
        }

    def _deliver(self, subscription, payload, ttl):
        return webpush(
            subscription_info={
                'endpoint': subscription['endpoint'],
                'keys': {'p256dh': subscription['p256dh'], 'auth': subscription['auth']},
            },
            data=json.dumps(payload, ensure_ascii=False, separators=(',', ':')),
            vapid_private_key=str(self.key_path),
            vapid_claims={'sub': self.subject},
            ttl=max(1, int(ttl)),
            timeout=8,
        )

    @staticmethod
    def _response_status(exc):
        response = getattr(exc, 'response', None)
        return getattr(response, 'status_code', None)

    def send_test(self):
        subscriptions = self.store.rows('SELECT * FROM push_subscriptions WHERE disabled=0')
        if not self.public_key:
            raise ValueError('Web Push no está disponible en el servidor.')
        if not subscriptions:
            raise ValueError('Activa los avisos en al menos un iPhone antes de enviar una prueba.')
        accepted = 0
        for subscription in subscriptions:
            try:
                self._deliver(subscription, self._payload({}, test=True), 60)
                accepted += 1
                with self.store.tx() as db:
                    db.execute("UPDATE push_subscriptions SET last_seen=?,error='' WHERE id=?", (time.time(), subscription['id']))
            except WebPushException as exc:
                status = self._response_status(exc)
                with self.store.tx() as db:
                    db.execute(
                        'UPDATE push_subscriptions SET disabled=?,error=? WHERE id=?',
                        (1 if status in (404, 410) else 0, 'La suscripción ya no es válida.' if status in (404, 410) else 'No se confirmó el envío.', subscription['id']),
                    )
            except Exception:
                with self.store.tx() as db:
                    db.execute("UPDATE push_subscriptions SET error='No se confirmó el envío.' WHERE id=?", (subscription['id'],))
        if not accepted:
            raise ValueError('No se pudo entregar la prueba a ningún dispositivo. Vuelve a activar los avisos en el iPhone.')
        return accepted

    def _refresh(self, notification_id):
        deliveries = self.store.rows('SELECT state,attempts,error,sent,next_try FROM notification_deliveries WHERE notification_id=?', (notification_id,))
        if not deliveries:
            return
        states = [delivery['state'] for delivery in deliveries]
        if 'pending' in states:
            state = 'pending'
        elif all(value == 'accepted' for value in states):
            state = 'accepted'
        elif 'accepted' in states:
            state = 'partial'
        elif all(value == 'expired' for value in states):
            state = 'expired'
        elif all(value == 'cancelled' for value in states):
            state = 'cancelled'
        else:
            state = 'failed'
        errors = sorted({delivery['error'] for delivery in deliveries if delivery['error']})
        with self.store.tx() as db:
            db.execute(
                'UPDATE notifications SET state=?,attempts=?,error=?,sent=?,next_try=? WHERE id=?',
                (
                    state,
                    max(delivery['attempts'] for delivery in deliveries),
                    ' '.join(errors)[:300],
                    max((delivery['sent'] or 0 for delivery in deliveries), default=0) or None,
                    min((delivery['next_try'] for delivery in deliveries if delivery['state'] == 'pending'), default=time.time()),
                    notification_id,
                ),
            )

    def run_once(self):
        now = time.time()
        affected = set()
        with self.store.tx() as db:
            for row in db.execute(
                '''SELECT d.notification_id FROM notification_deliveries d
                   JOIN notifications n ON n.id=d.notification_id
                   WHERE d.state='pending' AND n.expires<=?''',
                (now,),
            ).fetchall():
                affected.add(row['notification_id'])
            db.execute(
                '''UPDATE notification_deliveries SET state='expired',error='El aviso caducó antes de enviarse.'
                   WHERE state='pending' AND notification_id IN (SELECT id FROM notifications WHERE expires<=?)''',
                (now,),
            )
        for notification_id in affected:
            self._refresh(notification_id)

        config = self.store.config()
        if not config['notifications'] or not config['calibrated']:
            with self.store.tx() as db:
                cancelled = [row['notification_id'] for row in db.execute(
                    "SELECT DISTINCT notification_id FROM notification_deliveries WHERE state='pending'"
                ).fetchall()]
                db.execute("UPDATE notification_deliveries SET state='cancelled',error='Los avisos se desactivaron.' WHERE state='pending'")
            for notification_id in cancelled:
                self._refresh(notification_id)
            return

        rows = self.store.rows(
            '''SELECT d.*,n.expires,n.created notification_created,s.endpoint,s.p256dh,s.auth,e.id episode_id,e.session_id,
                      e.start episode_start,e.label,session.mode,session.status session_status
               FROM notification_deliveries d
               JOIN notifications n ON n.id=d.notification_id
               JOIN push_subscriptions s ON s.id=d.subscription_id
               JOIN episodes e ON e.id=n.episode_id
               JOIN sessions session ON session.id=e.session_id
               WHERE d.state='pending' AND d.next_try<=? AND n.expires>? AND s.disabled=0
               ORDER BY n.created LIMIT 8''',
            (now, now),
        )
        for delivery in rows:
            if delivery['mode'] == 'training' and delivery['session_status'] != 'active':
                with self.store.tx() as db:
                    db.execute("UPDATE notification_deliveries SET state='cancelled',error='La práctica ya terminó.' WHERE notification_id=? AND state='pending'", (delivery['notification_id'],))
                self._refresh(delivery['notification_id'])
                continue
            attempts = delivery['attempts'] + 1
            try:
                self._deliver(delivery, self._payload(delivery), delivery['expires']-time.time())
                with self.store.tx() as db:
                    db.execute(
                        "UPDATE notification_deliveries SET state='accepted',attempts=?,sent=?,error='' WHERE notification_id=? AND subscription_id=?",
                        (attempts, time.time(), delivery['notification_id'], delivery['subscription_id']),
                    )
                    db.execute("UPDATE push_subscriptions SET last_seen=?,error='' WHERE id=?", (time.time(), delivery['subscription_id']))
            except WebPushException as exc:
                status = self._response_status(exc)
                invalid = status in (404, 410)
                state = 'failed' if invalid or attempts >= 3 else 'pending'
                error = 'La suscripción ya no es válida.' if invalid else 'No se confirmó el envío; un reintento podría duplicarlo.'
                with self.store.tx() as db:
                    db.execute(
                        'UPDATE notification_deliveries SET state=?,attempts=?,error=?,next_try=? WHERE notification_id=? AND subscription_id=?',
                        (state, attempts, error, time.time()+10, delivery['notification_id'], delivery['subscription_id']),
                    )
                    db.execute('UPDATE push_subscriptions SET disabled=?,error=? WHERE id=?', (1 if invalid else 0, error, delivery['subscription_id']))
            except Exception:
                state = 'failed' if attempts >= 3 else 'pending'
                with self.store.tx() as db:
                    db.execute(
                        'UPDATE notification_deliveries SET state=?,attempts=?,error=?,next_try=? WHERE notification_id=? AND subscription_id=?',
                        (state, attempts, 'No se confirmó el envío; un reintento podría duplicarlo.', time.time()+10, delivery['notification_id'], delivery['subscription_id']),
                    )
            self._refresh(delivery['notification_id'])

    def boot(self):
        def work():
            while not self.stop.wait(2):
                try:
                    self.run_once()
                except Exception:
                    LOG.exception('Falló el procesamiento de avisos Web Push')
        self.thread = threading.Thread(target=work, daemon=True, name='notifications')
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=10)
