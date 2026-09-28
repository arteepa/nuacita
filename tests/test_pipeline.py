import io
import json
import time
import wave
import base64
import sqlite3
from collections import namedtuple

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.audio import BLOCK_SECONDS, RATE, SAMPLES, Engine, Episodes, devices
from app.main import create_app, retention
from app.notifications import Notifications
from app.store import Store
from app import training


class TestOnlyDetector:
    """A deterministic fixture, never wired into the shipped application."""
    def predict(self, pcm):
        loud=bool(np.any(np.frombuffer(pcm,dtype='<i2')))
        return dict(bark=.9 if loud else 0,howl=0,whimper=0)


def wav_bytes(seconds=3,rate=16000,channels=1,loud=True):
    stream=io.BytesIO()
    with wave.open(stream,'wb') as f:
        f.setparams((channels,2,rate,0,'NONE','not compressed'))
        f.writeframes((b'\xff\x0f' if loud else b'\0\0')*int(rate*channels*seconds))
    return stream.getvalue()


def wait_finished(client,sid):
    for _ in range(100):
        data=client.get('/api/sessions/'+sid).json()
        if data['session']['end'] is not None:
            return data
        time.sleep(.03)
    pytest.fail('La prueba WAV no terminó')


def test_devices_use_container_visible_sound_paths(tmp_path):
    device_root=tmp_path/'dev'/'snd';device_root.mkdir(parents=True)
    (device_root/'pcmC2D0p').touch()
    (device_root/'pcmC3D0c').touch()
    sys_root=tmp_path/'sys'/'class'/'sound';card=sys_root/'card3';card.mkdir(parents=True)
    (card/'id').write_text('iTalk02\n')
    usb=tmp_path/'sys'/'devices'/'usb1'/'1-1';interface=usb/'1-1:1.0';interface.mkdir(parents=True)
    (usb/'product').write_text('iTalk-02\n')
    (card/'device').symlink_to(interface,target_is_directory=True)
    assert devices(device_root,sys_root)==[dict(id='plughw:CARD=iTalk02,DEV=0',name='iTalk-02',card='iTalk02')]


@pytest.fixture
def client(tmp_path):
    app=create_app(tmp_path,detector=TestOnlyDetector())
    with TestClient(app) as c:
        yield c


def test_coverage_does_not_double_count_overlap_and_gaps(tmp_path):
    store=Store(tmp_path)
    s=store.create_session('wav','test',100)
    store.cover(s['id'],100,102,'quiet')
    store.cover(s['id'],101,103,'detected')
    store.cover(s['id'],105,106,'quiet')
    store.finish(s['id'],107)
    result=store.summary(s['id'])
    assert result['seconds']==dict(quiet=3,detected=1,unknown=3,paused=0)
    assert result['total']==7


def test_approximate_outing_start_preserves_monitoring_and_can_be_revised(tmp_path):
    store=Store(tmp_path)
    session=store.create_session('microphone','absence',1000)
    store.cover(session['id'],1000,1060,'quiet')
    store.set_outing_start(session['id'],700)
    assert store.session(session['id'])['monitoring_start']==1000
    store.finish(session['id'],1060)
    assert store.summary(session['id'])['seconds']==dict(quiet=60,detected=0,unknown=300,paused=0)
    assert store.intervals(session['id'])[0]['reason']=='Monitoreo iniciado después de la salida'
    store.set_outing_start(session['id'],800)
    assert store.summary(session['id'])['seconds']['unknown']==200
    store.set_outing_start(session['id'],1000)
    assert store.summary(session['id'])['seconds']['unknown']==0
    with pytest.raises(ValueError):
        store.set_outing_start(session['id'],1001)


def test_existing_sessions_keep_original_monitoring_start_on_migration(tmp_path):
    db=sqlite3.connect(tmp_path/'nua.db')
    db.execute('''CREATE TABLE sessions(id TEXT PRIMARY KEY,start REAL NOT NULL,end REAL,status TEXT NOT NULL,
        source TEXT NOT NULL,mode TEXT NOT NULL,notes TEXT DEFAULT '',config TEXT NOT NULL,cursor REAL NOT NULL,
        pause_at REAL,finish_reason TEXT DEFAULT '')''')
    db.execute("INSERT INTO sessions(id,start,end,status,source,mode,config,cursor) VALUES ('old',100,120,'finished','microphone','absence','{}',120)")
    db.commit();db.close()
    store=Store(tmp_path)
    assert store.session('old')['monitoring_start']==100
    assert store.intervals('old')==[]


def test_outing_start_api_is_available_during_and_after_session(client):
    started=client.post('/api/sessions',json={'mode':'absence'})
    assert started.status_code==201
    session=started.json()
    start=session['start']-600
    path=f"/api/sessions/{session['id']}"
    assert client.put(path+'/start',json={'start':start}).status_code==200
    current=client.get(path).json()
    assert current['session']['start']==start
    assert current['summary']['seconds']['unknown']>=599
    assert client.put(path+'/start',json={'start':session['start']+10}).status_code==409
    client.post('/api/session/finish')
    assert client.put(path+'/start',json={'start':start+60}).status_code==200
    assert client.get(path).json()['summary']['seconds']['unknown']>=539


def test_corrected_return_clips_summary_and_can_hide_tail(tmp_path):
    store=Store(tmp_path)
    session=store.create_session('microphone','absence',1000)
    store.cover(session['id'],1000,1100,'quiet')
    with store.tx() as db:
        db.execute('''INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model)
            VALUES ('tail',?,1090,1091,'bark',.8,1,'test')''', (session['id'],))
    store.finish(session['id'],1100)
    preview=store.outing_end_preview(session['id'],1050)
    assert preview['tail_episode_count']==1
    assert preview['can_move_to_next'] is False
    store.set_outing_end(session['id'],1050)
    assert store.summary(session['id'])['seconds']==dict(quiet=50,detected=0,unknown=0,paused=0)
    assert store.summary(session['id'])['total']==50
    assert store.episodes(session['id'])==[]
    assert store.one("SELECT id FROM episodes WHERE id='tail'")['id']=='tail'


def test_corrected_return_moves_tail_to_adjacent_outing_and_marks_estimated_start(tmp_path):
    store=Store(tmp_path)
    first=store.create_session('microphone','absence',1000)
    store.cover(first['id'],1000,1090,'quiet')
    store.cover(first['id'],1090,1091,'detected')
    store.cover(first['id'],1091,1100,'quiet')
    with store.tx() as db:
        db.execute('''INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model)
            VALUES ('tail',?,1090,1091,'bark',.8,1,'test')''', (first['id'],))
        db.execute('''INSERT INTO notifications(id,episode_id,state,created,expires,next_try)
            VALUES ('notice','tail','accepted',1090,1150,1090)''')
        db.execute("INSERT INTO quality(session_id,at,kind,details) VALUES (?,1095,'level','{}')", (first['id'],))
    store.finish(first['id'],1100)
    second=store.create_session('microphone','absence',1102)
    store.cover(second['id'],1102,1120,'quiet')
    store.finish(second['id'],1120)

    preview=store.outing_end_preview(first['id'],1050)
    assert preview['can_move_to_next'] is True
    assert preview['next_session']['id']==second['id']
    result=store.set_outing_end(first['id'],1050,'move_to_next')
    assert result['moved_episodes']==1
    assert result['next_start_estimated'] is True
    assert store.session(second['id'])['start']==1090
    assert store.session(second['id'])['config']['start_estimated_from_detection'] is True
    assert store.one("SELECT session_id FROM episodes WHERE id='tail'")['session_id']==second['id']
    assert store.one("SELECT e.session_id FROM notifications n JOIN episodes e ON e.id=n.episode_id WHERE n.id='notice'")['session_id']==second['id']
    assert store.one("SELECT session_id FROM quality WHERE kind='level'")['session_id']==second['id']
    assert store.summary(first['id'])['total']==50
    assert store.summary(second['id'])['total']==30
    assert any(i['kind']=='unknown' and i['start']==1100 and i['end']==1102
               for i in store.intervals(second['id']))
    assert store.episodes(second['id'])[0]['id']=='tail'
    assert second['id'] not in {sample['session_id'] for sample in training.history(store)['samples']}
    assert training.history(store)['excluded_count']==1

    store.set_outing_start(second['id'],1085)
    assert 'start_estimated_from_detection' not in store.session(second['id'])['config']


def test_outing_end_api_previews_and_applies_finished_absence(client):
    store=client.app.state.store
    session=store.create_session('microphone','absence',1000)
    store.cover(session['id'],1000,1100,'quiet')
    store.finish(session['id'],1100)
    path=f"/api/sessions/{session['id']}/end"
    preview=client.post(path+'/preview',json={'end':1050})
    assert preview.status_code==200
    assert preview.json()['tail_episode_count']==0
    applied=client.put(path,json={'end':1050,'action':'exclude'})
    assert applied.status_code==200
    assert client.get(f"/api/sessions/{session['id']}").json()['summary']['total']==50


def test_pause_and_recovery_are_not_silence(tmp_path):
    store=Store(tmp_path)
    s=store.create_session('microphone','absence',100)
    store.cover(s['id'],100,102,'quiet')
    store.pause(s['id'],103)
    store.resume(s['id'],108)
    store.finish(s['id'],110)
    assert store.summary(s['id'])['seconds']==dict(quiet=2,detected=0,unknown=3,paused=5)
    s=store.create_session('microphone','absence',time.time()-10)
    store.recover()
    assert store.session(s['id'])['finish_reason']=='interrupted'
    assert store.summary(s['id'])['seconds']['unknown']>=10
    assert store.active() is None


def test_episodes_clip_context_and_gap_separation(tmp_path):
    store=Store(tmp_path)
    s=store.create_session('wav','test',100)
    p=Episodes(store,s['id'],s['config'])
    pcm=b'\x01\x00'*SAMPLES
    for i in range(20):
        p.process(100+i*BLOCK_SECONDS,pcm,dict(bark=.8 if i in (6,7,16) else 0,howl=0,whimper=0))
    p.close_all()
    store.finish(s['id'],100+20*BLOCK_SECONDS)
    eps=store.episodes(s['id'])
    assert len(eps)==2
    assert sum(e['detected_seconds'] for e in eps)==pytest.approx(3*BLOCK_SECONDS)
    assert store.summary(s['id'])['seconds']['detected']==pytest.approx(3*BLOCK_SECONDS)
    assert all(e['clips'] for e in eps)
    assert sum(c['seconds'] for e in eps for c in e['clips'])>3*BLOCK_SECONDS


def test_long_episode_splits_bounded_files(tmp_path):
    store=Store(tmp_path)
    s=store.create_session('wav','test',100)
    p=Episodes(store,s['id'],s['config'])
    pcm=b'\0\0'*SAMPLES
    for i in range(140):
        p.process(100+i*BLOCK_SECONDS,pcm,dict(bark=.9,howl=0,whimper=0))
    p.close_all()
    ep=store.episodes(s['id'])[0]
    assert len(ep['clips'])==3
    assert max(c['seconds'] for c in ep['clips'])<=61
    assert len(p.ring)==0


def test_capture_gap_splits_episode_and_does_not_join_audio(tmp_path):
    store=Store(tmp_path)
    s=store.create_session('wav','test',100)
    p=Episodes(store,s['id'],s['config'])
    pcm=b'\0\0'*SAMPLES
    p.process(100,pcm,dict(bark=.9,howl=0,whimper=0))
    p.process(110,pcm,dict(bark=.9,howl=0,whimper=0))
    p.close_all()
    store.finish(s['id'],110+BLOCK_SECONDS)
    assert len(store.episodes(s['id']))==2
    assert store.summary(s['id'])['seconds']['unknown']==pytest.approx(10-BLOCK_SECONDS)


def test_disk_full_retains_event_with_explicit_clip_error(tmp_path,monkeypatch):
    import app.audio as audio
    monkeypatch.setattr(audio.shutil,'disk_usage',lambda _:namedtuple('Usage','total used free')(1000,999,1))
    store=Store(tmp_path);s=store.create_session('wav','test',100)
    p=Episodes(store,s['id'],s['config'])
    p.process(100,b'\0\0'*SAMPLES,dict(bark=.9,howl=0,whimper=0));p.close_all()
    ep=store.episodes(s['id'])[0]
    assert 'espacio' in ep['clip_error']
    assert ep['clips']==[]
    assert ep['detected_seconds']==pytest.approx(BLOCK_SECONDS)


def test_wav_import_resampling_review_export_and_delete(client):
    response=client.post('/api/test/wav',content=wav_bytes(3,44100,2),headers={'content-type':'audio/wav'})
    assert response.status_code==201,response.text
    sid=response.json()['id']
    data=wait_finished(client,sid)
    assert data['session']['source']=='wav'
    assert data['summary']['total']==pytest.approx(3)
    assert data['summary']['seconds']['detected']==pytest.approx(3)
    ep=data['episodes'][0]
    cid=ep['clips'][0]['id']
    audio=client.get('/api/clips/'+cid)
    assert audio.status_code==200
    with wave.open(io.BytesIO(audio.content)) as wav:
        assert wav.getframerate()==RATE
        assert wav.getnchannels()==1
    assert client.put('/api/episodes/'+ep['id']+'/review',json=dict(review='nua',note='<script>safe</script>',pinned=True)).status_code==200
    assert client.put('/api/sessions/'+sid+'/notes',json={'notes':'Prueba'}).status_code==200
    exported=client.get('/api/sessions/'+sid+'/export').json()
    assert exported['episodes'][0]['review']=='nua'
    assert exported['session']['notes']=='Prueba'
    assert client.delete('/api/sessions/'+sid).status_code==200
    assert client.get('/api/clips/'+cid).status_code==404


def test_synthetic_silence_is_test_not_real_absence(client):
    r=client.post('/api/test/synthetic')
    data=wait_finished(client,r.json()['id'])
    assert data['session']['source']=='wav'
    assert data['summary']['episodes']==0
    assert data['summary']['seconds']['quiet']==pytest.approx(10)


def test_missing_mic_pause_resume_and_stale_state(client,monkeypatch):
    monkeypatch.setattr('app.audio.devices',lambda:[])
    r=client.post('/api/sessions',json={})
    assert r.status_code==201
    sid=r.json()['id']
    assert client.post('/api/sessions',json={}).status_code==409
    time.sleep(.05)
    assert client.get('/api/status').json()['state']=='unknown'
    assert client.post('/api/session/pause').status_code==200
    assert client.get('/api/status').json()['state']=='paused'
    assert client.post('/api/session/resume').status_code==200
    assert client.post('/api/session/finish').status_code==200
    result=client.get('/api/sessions/'+sid).json()['summary']
    assert result['seconds']['quiet']==0


def test_invalid_upload_and_csrf_rejected(client):
    assert client.post('/api/test/wav',content=b'not wav').status_code==422
    assert client.post('/api/sessions',json={},headers={'Origin':'https://evil.example'}).status_code==403
    assert client.get('/',headers={'host':'evil.example'}).status_code==400
    assert client.get('/').status_code==200


def test_setting_change_requires_revalidation(client):
    settings=client.get('/api/settings').json()
    settings['calibrated']=True
    assert client.put('/api/settings',json=settings).json()['calibrated'] is True
    settings['location']='Otra casa'
    assert client.put('/api/settings',json=settings).json()['calibrated'] is False
    settings['release_threshold']=.9
    assert client.put('/api/settings',json=settings).status_code==422


def test_stale_notifications_expire_without_sending(tmp_path,monkeypatch):
    store=Store(tmp_path);s=store.create_session('microphone','absence',100)
    p=Episodes(store,s['id'],s['config']);p.process(100,b'\0\0'*SAMPLES,dict(bark=.9,howl=0,whimper=0));p.close_all()
    eid=store.episodes(s['id'])[0]['id']
    n=Notifications(store)
    n.subscribe('https://web.push.apple.com/'+('A'*48),'B'*87,'C'*22)
    cfg=store.config()|dict(calibrated=True,notifications=True)
    n.enqueue(eid,'bark',time.time()-100,cfg)
    calls=[];monkeypatch.setattr(n,'_deliver',lambda subscription,payload,ttl:calls.append(payload))
    n.run_once()
    assert calls==[]
    assert store.one('SELECT state FROM notifications')['state']=='expired'


def test_webpush_subscription_delivery_and_deep_link(tmp_path,monkeypatch):
    store=Store(tmp_path)
    n=Notifications(store)
    endpoint='https://web.push.apple.com/'+('A'*48)
    n.subscribe(endpoint,'B'*87,'C'*22,'iPhone de prueba')
    assert n.configured is True
    assert len(base64.urlsafe_b64decode(n.public_key+'=='))==65
    s=store.create_session('microphone','absence',time.time())
    with store.tx() as db:
        db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                   ('episode',s['id'],time.time(),time.time()+1,'howl',.8,1,'test'))
    store.set_config({'calibrated':True,'notifications':True})
    n.enqueue('episode','howl',time.time(),store.config())
    sent=[]
    monkeypatch.setattr(n,'_deliver',lambda subscription,payload,ttl:sent.append((subscription,payload,ttl)))
    n.run_once()
    assert len(sent)==1
    assert sent[0][0]['endpoint']==endpoint
    assert sent[0][1]['title']=='Aullido'
    assert sent[0][1]['body']=='Primera vocalización detectada desde que comenzó el monitoreo.'
    assert f"session={s['id']}&episode=episode" in sent[0][1]['url']
    assert sent[0][2]>0
    assert store.one('SELECT state FROM notifications')['state']=='accepted'


def test_absence_notifications_wait_for_new_episode_after_thirty_minutes(tmp_path):
    store=Store(tmp_path)
    notifications=Notifications(store)
    notifications.subscribe('https://web.push.apple.com/'+('A'*48),'B'*87,'C'*22)
    now=time.time()
    session=store.create_session('microphone','absence',now-1900)
    with store.tx() as db:
        for eid,at in (('first',now-1900),('during',now-600),('after',now-1),('later',now)):
            db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                       (eid,session['id'],at,at+1,'bark',.8,1,'test'))
    config=store.config()|dict(calibrated=True,notifications=True,notification_mode='every_episode')
    notifications.enqueue('first','bark',now-1900,config)
    notifications.enqueue('during','bark',now-600,config)
    assert store.one('SELECT state FROM notifications WHERE episode_id=?',('first',))['state']=='pending'
    assert store.one('SELECT state FROM notifications WHERE episode_id=?',('during',))['state']=='suppressed'
    with store.tx() as db:
        db.execute("UPDATE notifications SET created=?,sent=?,state='accepted' WHERE episode_id=?",
                   (now-1801,now-10,'first'))
    notifications.enqueue('after','bark',now-1,config)
    assert store.one('SELECT state FROM notifications WHERE episode_id=?',('after',))['state']=='suppressed'
    with store.tx() as db:
        db.execute('UPDATE notifications SET sent=? WHERE episode_id=?',(now-1801,'first'))
    notifications.enqueue('later','bark',now,config)
    assert store.one('SELECT state FROM notifications WHERE episode_id=?',('later',))['state']=='pending'
    assert len(store.rows("SELECT * FROM notifications WHERE state='pending'"))==1


def test_first_alert_mentions_unobserved_time_when_outing_started_early(tmp_path):
    store=Store(tmp_path)
    notifications=Notifications(store)
    session=store.create_session('microphone','absence',1000)
    store.set_outing_start(session['id'],700)
    with store.tx() as db:
        db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                   ('first',session['id'],1020,1021,'bark',.8,1,'test'))
    row=dict(session_id=session['id'],notification_id='notice',episode_id='first',
             episode_start=1020,label='bark',mode='absence')
    payload=notifications._payload(row)
    assert 'Sin información de los primeros 5 min' in payload['body']
    assert 'el monitoreo comenzó después' in payload['body']


def test_absence_summary_uses_analyzed_audio_and_marks_gaps(tmp_path,monkeypatch):
    store=Store(tmp_path)
    notifications=Notifications(store)
    notifications.subscribe('https://web.push.apple.com/'+('A'*48),'B'*87,'C'*22)
    now=time.time()
    session=store.create_session('microphone','absence',now-1810)
    with store.tx() as db:
        for eid,at in (('first',now-1805),('one',now-1700),('two',now-1000),('three',now-600),('new',now-1)):
            db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                       (eid,session['id'],at,at+1,'bark',.8,1,'test'))
        db.execute('INSERT INTO notifications(id,episode_id,state,created,expires,next_try) VALUES (?,?,?,?,?,?)',
                   ('old','first','accepted',now-1801,now-1741,now-1801))
    store.cover(session['id'],now-1810,now-900,'quiet')
    store.cover(session['id'],now-900,now-862,'detected')
    store.cover(session['id'],now-862,now,'quiet')
    store.set_config({'calibrated':True,'notifications':True})
    notifications.enqueue('new','bark',now-1,store.config())
    sent=[]
    monkeypatch.setattr(notifications,'_deliver',lambda subscription,payload,ttl:sent.append(payload))
    notifications.run_once()
    assert sent[0]['body']=='30 min: 4 episodios · 2,1% del audio'
    assert sent[0]['title']=='Actividad en la salida'
    store.pause(session['id'],now+1)
    store.resume(session['id'],now+601)
    store.cover(session['id'],now+601,now+1201,'quiet')
    row=dict(session_id=session['id'],notification_created=now+1201)
    assert notifications._absence_summary(row).endswith(' · incompleto')


def test_training_session_has_frozen_plan_and_cannot_pause(client):
    assert client.get('/api/training').json()['sample_count']==0
    response=client.post('/api/sessions',json={'mode':'training','training_seconds':5})
    assert response.status_code==201
    session=response.json()
    assert session['config']['training_plan']['target_seconds']==5
    assert client.get('/api/status').json()['training']['session_id']==session['id']
    assert client.post('/api/session/pause').status_code==409
    assert client.post('/api/sessions',json={'mode':'absence'}).status_code==409
    assert client.post('/api/session/finish').status_code==200
    assert client.get('/api/status').json()['training'] is None
    assert client.post('/api/sessions',json={'mode':'training','training_seconds':3601}).status_code==422
    assert client.post('/api/sessions',json={'mode':'absence','training_seconds':5}).status_code==422


def test_webpush_api_registration_and_pwa_assets(client):
    status=client.get('/api/push/status').json()
    assert status['available'] is True
    assert status['configured'] is False
    assert len(base64.urlsafe_b64decode(status['public_key']+'=='))==65
    encode=lambda value:base64.urlsafe_b64encode(value).rstrip(b'=').decode()
    subscription={'endpoint':'https://web.push.apple.com/'+('D'*48),'keys':{'p256dh':encode(b'\x04'+b'\x01'*64),'auth':encode(b'\x02'*16)}}
    response=client.post('/api/push/subscriptions',json=subscription)
    assert response.status_code==201,response.text
    assert response.json()['subscriptions']==1
    settings=client.get('/api/settings').json()
    settings['calibrated']=True;settings['notifications']=True
    assert client.put('/api/settings',json=settings).status_code==200
    assert client.post('/api/push/subscriptions',json=subscription|{'endpoint':'https://example.com/push'}).status_code==422
    worker=client.get('/service-worker.js')
    assert worker.status_code==200
    assert worker.headers['service-worker-allowed']=='/'
    assert 'notificationclick' in worker.text
    assert client.get('/static/manifest.webmanifest').status_code==200
    assert client.request('DELETE','/api/push/subscriptions',json={'endpoint':subscription['endpoint']}).json()['subscriptions']==0


def test_retention_keeps_pinned_clips(tmp_path):
    store=Store(tmp_path);s=store.create_session('wav','test',100)
    p=Episodes(store,s['id'],s['config']);p.process(100,b'\0\0'*SAMPLES,dict(bark=.9,howl=0,whimper=0));p.close_all()
    with store.tx() as db:
        db.execute('UPDATE clips SET created=1')
        db.execute('UPDATE episodes SET pinned=1')
    retention(store)
    assert store.one('SELECT available FROM clips')['available']==1
    with store.tx() as db:db.execute('UPDATE episodes SET pinned=0')
    retention(store)
    assert store.one('SELECT available FROM clips')['available']==0


def test_calibration_sample_does_not_count_as_detection(tmp_path):
    store=Store(tmp_path);s=store.create_session('microphone','calibration',100)
    with store.tx() as db:
        db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',('sample',s['id'],100,120,'sample',0,0,'test'))
    store.cover(s['id'],100,120,'quiet');store.finish(s['id'],120)
    assert store.summary(s['id'])['episodes']==0
    assert store.summary(s['id'])['first_detection'] is None


def test_unix_timestamp_precision_does_not_create_false_gaps(tmp_path):
    store=Store(tmp_path);at=1789352480.123
    s=store.create_session('wav','test',at)
    p=Episodes(store,s['id'],s['config'])
    for i in range(8):
        p.process(at+i*BLOCK_SECONDS,b'\0\0'*SAMPLES,dict(bark=.9 if i==6 else 0,howl=0,whimper=0))
    p.close_all();store.finish(s['id'],at+8*BLOCK_SECONDS)
    summary=store.summary(s['id'])
    assert summary['seconds']['unknown']==0
    assert summary['gaps_before_first'] is False


def test_history_cards_match_session_detail(tmp_path):
    app=create_app(tmp_path, detector=TestOnlyDetector())
    store=app.state.store
    store.set_config({'location':'Sala'})
    s=store.create_session('microphone','absence',100)
    store.cover(s['id'],100,110,'quiet')
    store.cover(s['id'],110,113,'detected')
    store.cover(s['id'],115,120,'quiet')
    store.finish(s['id'],120)
    client=TestClient(app)
    regular=client.get('/api/sessions').json()[0]
    card=client.get('/api/sessions?cards=true').json()[0]
    detail=client.get('/api/sessions/'+s['id']).json()
    assert 'intervals' not in regular and 'config' not in regular
    assert card['config']=={'location':'Sala'}
    assert card['summary']==detail['summary']
    assert card['intervals']==[{k:i[k] for k in ('start','end','kind')}
                               for i in detail['intervals'] if i['kind']!='quiet']
    assert {i['kind'] for i in card['intervals']}=={'detected','unknown'}



def test_training_feedback_endpoint_requires_finished_practice(client):
    missing=client.put('/api/training/missing/feedback',json={'state':'calm'})
    assert missing.status_code==404
    invalid=client.put('/api/training/missing/feedback',json={'state':'happy'})
    assert invalid.status_code==422
    started=client.post('/api/sessions',json={'mode':'training','training_seconds':5})
    assert started.status_code==201
    sid=started.json()['id']
    assert client.put(f'/api/training/{sid}/feedback',json={'state':'calm'}).status_code==409
    client.post('/api/session/finish')
    saved=client.put(f'/api/training/{sid}/feedback',json={'state':'unobserved'})
    assert saved.status_code==200
    assert saved.json()['recommendations']['latest_feedback']=='unobserved'
