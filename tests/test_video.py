import io
import json
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import Store
from app.video import Video, validate_url
from app.audio import Episodes, RATE, SAMPLES, BLOCK_SECONDS
from test_pipeline import TestOnlyDetector


@pytest.fixture
def client(tmp_path):
    app=create_app(tmp_path,detector=TestOnlyDetector())
    with TestClient(app) as c:
        yield c


def wait_for(condition, seconds=12):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        result=condition()
        if result:
            return result
        time.sleep(.1)
    pytest.fail('Timed out waiting for camera fixture')


def seed_part(video, sid, start, end, name='000000.mp4'):
    rid='a'*32
    directory=video.root/rid
    directory.mkdir(exist_ok=True)
    with video.store.tx() as db:
        db.execute('INSERT OR IGNORE INTO video_runs(id,session_id,started,ended,anchor,offset) VALUES (?,?,?,?,?,?)', (rid,sid,start,end,start,0))
        db.execute('INSERT INTO video_parts VALUES (?,?,?,?,?,?,?,1)',(name[:6],rid,sid,f'{rid}/{name}',start,end,end-start))
    (directory/name).write_bytes(b'test-video')
    return name[:6]


def test_camera_config_secret_does_not_enter_status_export_or_settings(client):
    secret='rtsp://viewer:privatepass@bridge:8554/nua'
    r=client.put('/api/camera/config',json={'url':secret,'camera_enabled':True})
    assert r.status_code==200 and r.json()['configured']
    for path in ['/api/settings','/api/status','/api/camera/config']:
        assert 'privatepass' not in client.get(path).text
    path=client.app.state.store.root/'camera.json'
    assert path.stat().st_mode & 0o777 == 0o600
    s=client.app.state.store.create_session('wav','test')
    client.app.state.store.finish(s['id'],time.time())
    assert 'privatepass' not in client.get(f"/api/sessions/{s['id']}/export").text
    assert client.put('/api/camera/config',json={'url':'file:///etc/passwd'}).status_code==409
    assert client.put('/api/camera/config',json={'url':'https://example.com'}).status_code==409


def test_marks_validate_time_and_are_exported_and_deleted(client):
    store=client.app.state.store
    s=store.create_session('microphone','training',time.time()-20)
    sid=s['id']
    assert client.post(f'/api/sessions/{sid}/observations',json={'kind':'door','at':s['start']-1}).status_code==409
    r=client.post(f'/api/sessions/{sid}/observations',json={'kind':'pacing','note':'Miró hacia afuera','at':s['start']+5})
    assert r.status_code==201
    store.finish(sid,time.time())
    exported=client.get(f'/api/sessions/{sid}/export').json()
    assert exported['observations'][0]['note']=='Miró hacia afuera'
    assert client.post(f'/api/sessions/{sid}/observations',json={'kind':'note','at':time.time()+10}).status_code==409
    assert client.delete(f"/api/sessions/{sid}/observations/{r.json()['id']}").status_code==200
    assert client.get(f'/api/sessions/{sid}').json()['observations']==[]


def test_gaps_and_retention_keep_metadata(client):
    store=client.app.state.store;v=client.app.state.camera
    s=store.create_session('microphone','training',100)
    sid=s['id'];seed_part(v,sid,102,105)
    seed_part(v,sid,108,110,'000001.mp4')
    store.finish(sid,112)
    result=v.timeline(sid)
    assert result['gaps']==[dict(start=100,end=102),dict(start=105,end=108),dict(start=110,end=112)]
    assert result['available_seconds']==5
    v.retention()
    assert v.timeline(sid)['available_seconds']==0
    assert not any(p['available'] for p in v.parts(sid))
    assert client.get('/api/videos/000000').status_code==404


def test_zip_and_session_delete_include_video(client):
    store=client.app.state.store;v=client.app.state.camera
    s=store.create_session('microphone','training',time.time()-5);sid=s['id']
    seed_part(v,sid,s['start'],s['start']+2)
    store.finish(sid,time.time())
    r=client.get(f'/api/sessions/{sid}/archive')
    assert r.status_code==200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert z.read('video/000000.mp4')==b'test-video'
        assert json.loads(z.read('sesion.json'))['video']['parts'][0]['id']=='000000'
    assert client.delete(f'/api/sessions/{sid}').status_code==200
    assert not list(v.root.glob('*/*.mp4'))
    assert v.parts(sid)==[]


def test_session_controls_mark_departure_and_return(client,monkeypatch):
    engine=client.app.state.engine
    monkeypatch.setattr(engine,'_microphone',lambda *args:None)
    s=client.post('/api/sessions',json={'mode':'training'}).json()
    assert client.get(f"/api/sessions/{s['id']}").json()['observations']==[]
    client.post(f"/api/sessions/{s['id']}/observations",json={'kind':'departure'})
    assert client.put('/api/camera/config',json={'camera_enabled':False}).status_code==409
    assert client.post('/api/session/finish').status_code==200
    assert [o['kind'] for o in client.get(f"/api/sessions/{s['id']}").json()['observations']]==['departure','return']


def test_audio_clip_starts_include_context_and_split(tmp_path):
    store=Store(tmp_path);s=store.create_session('wav','test',100)
    p=Episodes(store,s['id'],store.config(),None)
    for i in range(75):
        p.process(100+i*BLOCK_SECONDS,b'\x01\x00'*SAMPLES,dict(bark=.9 if i>=6 else 0,howl=0,whimper=0))
    p.close_all()
    clips=store.rows('SELECT start,seconds FROM clips ORDER BY start')
    assert len(clips)==2
    assert clips[0]['start']==pytest.approx(100+6*BLOCK_SECONDS-5)
    assert clips[1]['start']==pytest.approx(clips[0]['start']+clips[0]['seconds'])


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='FFmpeg needed')
def test_real_mux_capture_pause_reconnect_and_live(tmp_path,monkeypatch):
    # Generated test pattern only; no private camera, network or microphone.
    source=tmp_path/'fixture.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=10',
        '-t','4','-c:v','libx264','-g','10','-pix_fmt','yuv420p',str(source)],check=True)
    store=Store(tmp_path/'data');v=Video(store)
    v.configure({'camera_enabled':True,'video_retention_days':7,'max_video_mb':128,'video_offset_seconds':-1},'rtsp://bridge:8554/cam')
    original=v.command
    def command(directory):
        args=original(directory)
        i=args.index('-progress')
        return args[:6]+['-re','-stream_loop','-1','-i',str(source)]+args[i:]
    monkeypatch.setattr(v,'command',command)
    monkeypatch.setattr(v,'probe',lambda:{'ok':True,'message':'fixture'})
    s=store.create_session('microphone','training');v.boot()
    try:
        wait_for(lambda:v.status()['state']=='live')
        assert v.status()['live_url'].endswith('.m3u8')
        store.pause(s['id'],time.time());v.wait_stopped()
        parts=v.parts(s['id'])
        assert parts, 'FFmpeg finalized the short practice even before the 10-second boundary'
        for p in parts:
            row=store.one('SELECT filename FROM video_parts WHERE id=?',(p['id'],))
            result=subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_name','-of','json',str(v.root/row['filename'])],capture_output=True,check=True)
            assert json.loads(result.stdout)['streams'][0]['codec_name']=='h264'
        assert v.status()['state']=='idle'
        time.sleep(.3)
        store.resume(s['id'],time.time())
        wait_for(lambda:v.status()['state']=='live')
        store.finish(s['id'],time.time());v.wait_stopped()
        assert len(v.timeline(s['id'])['runs'])==2
        assert len({p['run_id'] for p in v.parts(s['id'])})==2
        assert v.timeline(s['id'])['gaps']
        assert not list(v.root.glob('*/live*'))
    finally:v.shutdown()


def test_recover_does_not_publish_partial_mp4(tmp_path):
    store=Store(tmp_path);v=Video(store)
    s=store.create_session('microphone','training',100)
    directory=v.root/('b'*32);directory.mkdir()
    (directory/'000000.mp4').write_bytes(b'incomplete')
    with store.tx() as db:
        db.execute('INSERT INTO video_runs(id,session_id,started,anchor,offset) VALUES (?,?,?,?,?)',('b'*32,s['id'],100,100,0))
    store.recover();v.boot();v.shutdown()
    assert v.parts(s['id'])==[]
    assert not directory.exists()


def test_failed_camera_keeps_audio_session_and_episodes(client,monkeypatch):
    engine=client.app.state.engine;v=client.app.state.camera
    monkeypatch.setattr(engine,'_microphone',lambda *args:None)
    monkeypatch.setattr(v,'probe',lambda:{'ok':False,'message':'Puente no disponible'})
    client.put('/api/camera/config',json={'camera_enabled':True,'url':'rtsp://bridge:8554/cam'})
    s=client.post('/api/sessions',json={'mode':'training'}).json()
    wait_for(lambda:v.status()['reason']=='Puente no disponible')
    store=client.app.state.store
    p=Episodes(store,s['id'],store.config(),None)
    p.process(s['start'],b'\x01\x00'*SAMPLES,dict(bark=.9,howl=0,whimper=0))
    p.close_all()
    assert client.get('/api/status').json()['active']['id']==s['id']
    assert store.episodes(s['id'])[0]['clips']
    assert v.status()['state']=='waiting' and v.parts(s['id'])==[]
    assert client.post('/api/session/finish').status_code==200


def test_live_route_only_serves_allowed_files_of_current_run(client,monkeypatch):
    v=client.app.state.camera;rid='c'*32
    directory=v.root/rid;directory.mkdir()
    for name in ('live.m3u8','live-init.mp4','live-000000.m4s','parts.csv','000000.mp4'):
        (directory/name).write_bytes(b'fixture')
    v.current={'id':rid}
    monkeypatch.setattr(v,'status',lambda:{'state':'live'})
    try:
        for name in ('live.m3u8','live-init.mp4','live-000000.m4s'):
            assert client.get(f'/api/camera/live/{rid}/{name}').status_code==200
        for name in ('parts.csv','000000.mp4','camera.json'):
            assert client.get(f'/api/camera/live/{rid}/{name}').status_code==404
        assert client.get('/api/camera/live/old-run/live.m3u8').status_code==404
        monkeypatch.setattr(v,'status',lambda:{'state':'waiting'})
        assert client.get(f'/api/camera/live/{rid}/live.m3u8').status_code==404
    finally:
        v.current=None
