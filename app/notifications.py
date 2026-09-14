"""Optional Pushover adapter. No audio is transmitted. Disabled by default."""
import os
import threading
import time
import uuid

import httpx


class Notifications:
    def __init__(self, store):
        self.store=store
        self.token=os.environ.get('PUSHOVER_TOKEN','')
        self.user=os.environ.get('PUSHOVER_USER','')
        self.stop=threading.Event()
        self.thread=None

    @property
    def configured(self):
        return bool(self.token and self.user)

    def enqueue(self,eid,label,at,mode,config):
        if not self.configured or not config['notifications'] or not config['calibrated']:
            return
        now=time.time()
        # Absence mode: at most one new alert every two minutes. Training: per episode.
        last=self.store.one("SELECT created FROM notifications WHERE state IN ('pending','accepted') ORDER BY created DESC LIMIT 1")
        state='suppressed' if mode=='absence' and last and now-last['created']<120 else 'pending'
        with self.store.tx() as db:
            db.execute('INSERT OR IGNORE INTO notifications(id,episode_id,state,created,expires,next_try) VALUES (?,?,?,?,?,?)',
                       (uuid.uuid4().hex,eid,state,now,min(at+60,now+60),now))

    def send(self,message,ttl=60,timestamp=None):
        if not self.configured:
            raise ValueError('Faltan las credenciales de Pushover en el servidor.')
        response=httpx.post('https://api.pushover.net/1/messages.json',
                            data=dict(token=self.token,user=self.user,title='Nua',message=message,ttl=max(1,int(ttl)),timestamp=int(timestamp or time.time())),timeout=8)
        response.raise_for_status()
        if response.json().get('status')!=1:
            raise ValueError('Pushover no aceptó el aviso.')

    def run_once(self):
        now=time.time()
        with self.store.tx() as db:
            db.execute("UPDATE notifications SET state='expired' WHERE state='pending' AND expires<=?",(now,))
        for n in self.store.rows("SELECT n.*,e.label FROM notifications n JOIN episodes e ON e.id=n.episode_id WHERE n.state='pending' AND n.next_try<=? AND n.expires>? LIMIT 5",(now,now)):
            if not self.store.config()['notifications'] or not self.store.config()['calibrated']:
                with self.store.tx() as db:
                    db.execute("UPDATE notifications SET state='cancelled' WHERE id=?",(n['id'],))
                continue
            label={'bark':'ladrido','howl':'aullido','whimper':'quejido canino'}.get(n['label'],'vocalización')
            with self.store.tx() as db:
                db.execute('UPDATE notifications SET attempts=attempts+1 WHERE id=?',(n['id'],))
            try:
                self.send(f'Posible {label} detectado. Revisa el episodio en Nua. El audio no identifica qué perro vocalizó.',ttl=n['expires']-time.time(),timestamp=n['created'])
                with self.store.tx() as db:
                    db.execute("UPDATE notifications SET state='accepted',sent=?,error='' WHERE id=?",(time.time(),n['id']))
            except Exception:
                # Never log credential-bearing HTTP payloads. A timeout may be an uncertain delivery.
                with self.store.tx() as db:
                    db.execute('UPDATE notifications SET state=?,error=?,next_try=? WHERE id=?',
                               ('failed' if n['attempts']>=2 else 'pending','No se confirmó el envío; un reintento podría duplicarlo.',time.time()+10,n['id']))

    def boot(self):
        def work():
            while not self.stop.wait(2):
                try:
                    self.run_once()
                except Exception:
                    pass
        self.thread=threading.Thread(target=work,daemon=True,name='notifications')
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=10)
