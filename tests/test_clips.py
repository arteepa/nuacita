import io
import time
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.audio import ClipWriter, RATE
from app.clips import CLIP_LOCK, playback_path, trim_bounds, trimmed_path
from app.main import create_app, retention


def signal(seconds=12, noise=0, events=((5, 5.3, 6000),)):
    rng = np.random.default_rng(42)
    samples = rng.normal(0, noise, round(seconds * RATE))
    for start, end, amplitude in events:
        a, b = round(start * RATE), round(end * RATE)
        samples[a:b] += amplitude * np.sin(2 * np.pi * 400 * np.arange(b-a) / RATE)
    return np.clip(samples, -32768, 32767).astype('<i2').tobytes()


def wave_pcm(content):
    with wave.open(io.BytesIO(content), 'rb') as source:
        assert source.getnchannels() == 1
        assert source.getsampwidth() == 2
        assert source.getframerate() == RATE
        return source.readframes(source.getnframes())


def seed_clip(store, pcm, label='bark'):
    start = time.time() - 30
    session = store.create_session('microphone', 'absence', start)
    eid = session['id'] + '-episode'
    with store.tx() as db:
        db.execute('INSERT INTO episodes(id,session_id,start,end,label,score,detected_seconds,model) VALUES (?,?,?,?,?,?,?,?)',
                   (eid, session['id'], start+5, start+6, label, .9, 1, 'test'))
    writer = ClipWriter(store, eid)
    writer.append(pcm)
    writer.close()
    store.cover(session['id'], start, start+12, 'quiet')
    store.finish(session['id'], start+12)
    clip = store.one('SELECT * FROM clips WHERE episode_id=?', (eid,))
    return session['id'], clip, store.root/'clips'/clip['filename']


@pytest.mark.parametrize('noise', [0, 30, 300])
def test_trim_adapts_to_background_and_preserves_exact_audio(noise):
    pcm = signal(noise=noise)
    first, last = trim_bounds(pcm, RATE)
    assert first/RATE == pytest.approx(4.8, abs=.02)
    assert last/RATE == pytest.approx(5.7, abs=.02)
    assert len(pcm[first*2:last*2])/2/RATE == pytest.approx(.9, abs=.04)


def test_quiet_whimper_loud_bark_decay_and_internal_pause_survive():
    # A soft sound before a loud bark must not be thresholded against its peak.
    pcm = signal(noise=30, events=((3, 3.5, 120), (6, 6.3, 10000), (6.3, 7, 90)))
    first, last = trim_bounds(pcm, RATE)
    assert first/RATE <= 2.82
    assert last/RATE >= 7.38
    assert pcm[first*2:last*2].find(pcm[4*RATE*2:5*RATE*2]) >= 0


@pytest.mark.parametrize('pcm', [
    b'\0\0' * RATE,
    b'\x14\0' * (RATE+11),
    signal(noise=100, events=()),
    signal(seconds=2, events=((0, 2, 500),)),
    b'\x14\0' * 10,
])
def test_silence_short_constant_and_continuous_audio_stay_intact(pcm):
    assert trim_bounds(pcm, RATE) == (0, len(pcm)//2)


@pytest.mark.parametrize('event,edge', [((0, .3, 6000), 0), ((11.7, 12, 6000), 1)])
def test_sound_touching_segment_boundary_is_not_cut(event, edge):
    pcm = signal(events=(event,))
    bounds = trim_bounds(pcm, RATE)
    assert bounds[edge] == (0 if edge == 0 else len(pcm)//2)


def test_existing_clip_api_default_original_ranges_and_unchanged_history(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    store = app.state.store
    pcm = signal(noise=30)
    sid, clip, path = seed_clip(store, pcm)
    original = path.read_bytes()
    before = client.get('/api/sessions/'+sid).json()
    # Reopening the application represents an upgrade with an existing DB/WAV.
    client = TestClient(create_app(tmp_path))
    url = '/api/clips/'+clip['id']
    cropped = client.get(url)
    assert cropped.status_code == 200
    first, last = trim_bounds(pcm, RATE)
    assert wave_pcm(cropped.content) == pcm[first*2:last*2]
    assert path.read_bytes() == original
    assert client.get(url+'?context=true').content == original
    assert client.get('/api/sessions/'+sid).json() == before
    cached_at = trimmed_path(path).stat().st_mtime_ns
    assert client.get(url).content == cropped.content
    assert trimmed_path(path).stat().st_mtime_ns == cached_at
    partial = client.get(url, headers={'Range': 'bytes=0-99'})
    assert partial.status_code == 206
    assert partial.content == cropped.content[:100]
    assert partial.headers['content-range'] == f'bytes 0-99/{len(cropped.content)}'
    assert client.delete('/api/sessions/'+sid).status_code == 200
    assert not path.exists() and not trimmed_path(path).exists()
    assert client.get(url).status_code == 404
    assert client.get(url+'?context=true').status_code == 404


def test_calibration_keeps_full_sample(tmp_path):
    app = create_app(tmp_path)
    _, clip, path = seed_clip(app.state.store, signal(), label='sample')
    assert TestClient(app).get('/api/clips/'+clip['id']).content == path.read_bytes()
    assert not trimmed_path(path).exists()


@pytest.mark.parametrize('failure', ['disk', 'write'])
def test_cache_failure_falls_back_to_original(tmp_path, monkeypatch, failure):
    app = create_app(tmp_path)
    _, clip, path = seed_clip(app.state.store, signal())
    original = path.read_bytes()
    if failure == 'disk':
        from types import SimpleNamespace
        monkeypatch.setattr('app.clips.shutil.disk_usage', lambda _: SimpleNamespace(free=1))
    else:
        real_open = wave.open
        def fail_write(file, mode):
            if mode == 'wb':
                raise OSError('Disk failure')
            return real_open(file, mode)
        monkeypatch.setattr('app.clips.wave.open', fail_write)
    response = TestClient(app).get('/api/clips/'+clip['id'])
    assert response.status_code == 200
    assert response.content == original
    assert not trimmed_path(path).exists()
    assert not list(path.parent.glob('*.part'))


def test_retention_counts_both_versions_and_preserves_pins(tmp_path):
    app = create_app(tmp_path)
    store = app.state.store
    _, clip, path = seed_clip(store, signal())
    TestClient(app).get('/api/clips/'+clip['id'])
    cached = trimmed_path(path)
    # Sparse file proves the quota includes the derived copy, not just age.
    with cached.open('r+b') as f:
        f.truncate(33*1024**2)
    store.set_config({'max_clip_mb': 32})
    with store.tx() as db:
        db.execute('UPDATE episodes SET pinned=1')
    retention(store)
    assert path.exists() and cached.exists()
    with store.tx() as db:
        db.execute('UPDATE episodes SET pinned=0')
    retention(store)
    assert not path.exists() and not cached.exists()
    assert store.one('SELECT available FROM clips')['available'] == 0


def test_parallel_requests_create_one_complete_cache(tmp_path):
    app = create_app(tmp_path)
    _, _, path = seed_clip(app.state.store, signal())
    def read():
        with CLIP_LOCK:
            return playback_path(path).read_bytes()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: read(), range(8)))
    assert all(content == results[0] for content in results)
    assert len(wave_pcm(results[0])) < len(wave_pcm(path.read_bytes()))
    assert not list(path.parent.glob('*.part'))
