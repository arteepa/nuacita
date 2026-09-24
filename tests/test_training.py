import time
import uuid

import pytest

from app.notifications import Notifications
from app.store import Store
from app.training import active_status, history, plan


def episode(store, session, offset, label='bark', review='nua', corrected=''):
    eid=uuid.uuid4().hex
    at=session['start']+offset
    with store.tx() as db:
        db.execute('''INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model,review,corrected_label)
            VALUES (?,?,?,?,?,.8,1,'test',?,?)''', (eid,session['id'],at,at+1,label,review,corrected))
    return eid


def outing(store, start, offset=None, *, mode='absence', source='microphone', review='nua', reason='manual'):
    s=store.create_session(source,mode,start)
    if offset is not None:
        episode(store,s,offset,review=review)
    store.cover(s['id'],start,start+1000,'quiet')
    store.finish(s['id'],start+1000,reason)
    return s


def test_average_is_per_session_and_silent_outings_are_not_zero(tmp_path):
    store=Store(tmp_path)
    first=outing(store,100,60)
    episode(store,first,90)
    outing(store,2000,120,review='pending')
    outing(store,4000)
    outing(store,6000,1,mode='test',source='wav')
    outing(store,8000,1,mode='calibration')
    reference=history(store)
    assert reference['average_seconds']==90
    assert reference['sample_count']==2
    assert reference['confirmed_count']==1
    assert reference['without_bark']==1
    assert reference['suggested_seconds']==48
    assert reference['considered_count']==3


def test_corrections_and_earlier_howl_limit_the_return_time(tmp_path):
    store=Store(tmp_path)
    s=outing(store,100,100)
    episode(store,s,10,review='other')
    episode(store,s,20,label='bark',corrected='howl')
    assert history(store)['average_seconds']==100
    assert history(store)['suggested_seconds']==16
    with pytest.raises(ValueError):
        plan(store,17)
    assert plan(store,5)['target_seconds']==5


def test_uncertain_earlier_sound_does_not_inflate_first_bark_time(tmp_path):
    store=Store(tmp_path)
    s=outing(store,100,100)
    episode(store,s,10,review='uncertain')
    assert history(store)['sample_count']==0
    assert history(store)['excluded_count']==1


def test_gaps_pauses_changes_and_interrupted_sessions_are_excluded(tmp_path):
    store=Store(tmp_path)
    outing(store,100,60)
    outing(store,2000,10,reason='interrupted')
    s=store.create_session('microphone','absence',4000)
    episode(store,s,100)
    store.cover(s['id'],4000,4010,'quiet')
    store.cover(s['id'],4020,4200,'quiet')
    store.finish(s['id'],4200)
    s=store.create_session('microphone','absence',6000)
    episode(store,s,100)
    store.cover(s['id'],6000,6010,'quiet')
    store.pause(s['id'],6010)
    store.resume(s['id'],6020)
    store.cover(s['id'],6020,6200,'quiet')
    store.finish(s['id'],6200)
    assert history(store)['sample_count']==1
    assert history(store)['excluded_count']==3
    store.set_config({'location':'Otra casa'})
    assert history(store)['sample_count']==0


def test_startup_tolerance_and_immediate_sound(tmp_path):
    store=Store(tmp_path)
    s=store.create_session('microphone','absence',100)
    episode(store,s,10)
    store.cover(s['id'],100.2,120,'quiet')
    store.finish(s['id'],120)
    assert history(store)['suggested_seconds']==8
    outing(store,2000,0)
    assert history(store)['average_seconds']==5
    with pytest.raises(ValueError,match='inmediata'):
        plan(store)


def test_snapshot_is_frozen_and_active_alert_survives_silence(tmp_path):
    store=Store(tmp_path)
    outing(store,100,60)
    s=store.create_session('microphone','training',time.time(),training_seconds=30)
    eid=episode(store,s,2)
    assert active_status(store,s)['first_sound']['id']==eid
    store.cover(s['id'],s['start'],s['start']+120,'quiet')
    assert active_status(store,s)['first_sound']['id']==eid
    assert store.session(s['id'])['config']['training_plan']['target_seconds']==30
    assert history(store)['average_seconds']==60
    with store.tx() as db:
        db.execute("UPDATE episodes SET review='other' WHERE id=?",(eid,))
    assert active_status(store,s)['first_sound'] is None


def test_training_push_bypasses_grouping_and_cancels_after_return(tmp_path,monkeypatch):
    store=Store(tmp_path)
    store.set_config({'calibrated':True,'notifications':True,'notification_mode':'grouped'})
    n=Notifications(store)
    n.subscribe('https://web.push.apple.com/'+('A'*48),'B'*87,'C'*22)
    s=store.create_session('microphone','training',time.time())
    first=episode(store,s,0)
    second=episode(store,s,.1,label='howl')
    sent=[]
    monkeypatch.setattr(n,'_deliver',lambda subscription,payload,ttl:sent.append(payload))
    for eid in (first,second):
        n.enqueue(eid,'bark',time.time(),s['config'])
    assert [r['state'] for r in store.rows('SELECT state FROM notifications')]==['pending','pending']
    n.run_once()
    assert len(sent)==2
    assert sent[0]['title']=='Regresa con calma'
    assert sent[0]['body']=='Posible vocalización. Vuelve con calma y acorta la próxima práctica.'
    assert sent[0]['url']==f"/#entrenamiento?session={s['id']}"
    third=episode(store,s,.2)
    n.enqueue(third,'bark',time.time(),s['config'])
    store.finish(s['id'],time.time())
    n.run_once()
    assert len(sent)==2
    assert store.one('SELECT state FROM notifications WHERE episode_id=?',(third,))['state']=='cancelled'


def test_training_push_respects_notification_preferences(tmp_path):
    store=Store(tmp_path)
    n=Notifications(store)
    n.subscribe('https://web.push.apple.com/'+('A'*48),'B'*87,'C'*22)
    s=store.create_session('microphone','training',time.time())
    eid=episode(store,s,0)
    n.enqueue(eid,'bark',time.time(),s['config'])
    assert store.rows('SELECT * FROM notifications')==[]
