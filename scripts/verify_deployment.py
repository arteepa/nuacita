"""Non-destructive deployment checks; creates clearly labeled test sessions."""
import io,json,time,wave
import httpx
c=httpx.Client(base_url='http://127.0.0.1:8087',timeout=90)
assert c.get('/healthz').json()['model_ready']
# An unplugged microphone is a real unknown state, not synthetic silence.
r=c.post('/api/sessions',json={'mode':'calibration'});r.raise_for_status();sid=r.json()['id']
time.sleep(.2)
s=c.get('/api/status').json();assert s['state']=='unknown',s
c.post('/api/session/finish').raise_for_status()
data=c.get('/api/sessions/'+sid).json()
assert data['summary']['seconds']['quiet']==0
assert data['summary']['episodes']==0
c.put('/api/sessions/'+sid+'/notes',json={'notes':'Prueba técnica sin micrófono: se comprobó estado sin información. No hubo grabación.'})
# 20 minutes of digital silence exercises sustained offline processing and bounded queues.
f=io.BytesIO()
with wave.open(f,'wb') as wav:
    wav.setparams((1,2,16000,0,'NONE','not compressed'))
    wav.writeframes(b'\0\0'*16000*1200)
before=time.monotonic()
r=c.post('/api/test/wav',content=f.getvalue(),headers={'Content-Type':'audio/wav','X-Audio-Name':'silencio-digital-20-min.wav'})
r.raise_for_status();sid=r.json()['id']
for _ in range(180):
    data=c.get('/api/sessions/'+sid).json()
    if data['session']['end'] is not None:break
    time.sleep(.5)
assert data['session']['end'] is not None
assert abs(data['summary']['seconds']['quiet']-1200)<.001
assert data['summary']['seconds']['unknown']==0
assert data['summary']['episodes']==0
c.put('/api/sessions/'+sid+'/notes',json={'notes':'Prueba técnica: 20 minutos de silencio digital procesados offline. No prueba la captura USB ni la precisión con Nua.'})
result={'long_wav_session':sid,'processing_wall_seconds':round(time.monotonic()-before,2),'summary':data['summary'],'status':c.get('/api/diagnostics').json()}
open('artifacts/deployment-verification.json','w').write(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
