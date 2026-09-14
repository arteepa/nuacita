"""Exercise the actual deployed model with explicitly labeled public fixtures."""
import io,json,pathlib,time,wave
import httpx
BASE='http://127.0.0.1:8087'
client=httpx.Client(base_url=BASE,timeout=60)
assert client.get('/healthz').json()['model_ready']
results=[]
for name in ['dog','clock','rain','baby']:
    path=pathlib.Path('artifacts')/(name+'-esc50.wav')
    begin=time.monotonic()
    r=client.post('/api/test/wav',content=path.read_bytes(),headers={'Content-Type':'audio/wav'})
    r.raise_for_status();sid=r.json()['id']
    client.put('/api/sessions/'+sid+'/notes',json={'notes':'Prueba técnica con archivo público ESC-50: '+name+'. No es Nua. Fuente y licencia en docs/TESTING.md.'}).raise_for_status()
    for _ in range(120):
        data=client.get('/api/sessions/'+sid).json()
        if data['session']['end'] is not None:break
        time.sleep(.25)
    assert data['session']['end'] is not None
    assert abs(data['summary']['total']-5)<.01
    for ep in data['episodes']:
        for c in ep['clips']:
            audio=client.get('/api/clips/'+c['id']);audio.raise_for_status()
            with wave.open(io.BytesIO(audio.content)) as f:assert f.getframerate()==16000
        client.put('/api/episodes/'+ep['id']+'/review',json={'review':'other','author':'Prueba técnica','note':'Grabación pública de referencia; no es Nua.'}).raise_for_status()
    results.append({'sample':name,'session':sid,'wall_seconds':round(time.monotonic()-begin,3),'summary':data['summary'],'episodes':[{'label':e['label'],'score':e['score'],'clips':len(e['clips'])} for e in data['episodes']]})
status=client.get('/api/diagnostics').json()
output={'results':results,'diagnostics':status}
pathlib.Path('artifacts/smoke-results.json').write_text(json.dumps(output,indent=2))
print(json.dumps(output,indent=2))
