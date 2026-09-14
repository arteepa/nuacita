'use strict';
const CameraUI = (() => {
  let liveUrl=null, hls=null, reviewNode=null, reviewSid=null, data=null, part=null, audioClip=null;
  let liveError='', framesAt=0, player=null, usb=null, lastAt=null;
  const labels={departure:'Salimos',return:'Regresamos',lying:'Se acostó',door:'Miró la puerta',pacing:'Caminó repetidamente',scratching:'Rascó la puerta',out_of_frame:'Fuera del encuadre',note:'Observación'};
  function stopLive(){
    hls?.destroy();hls=null;liveUrl=null;
    const v=$('#live-video');v.pause();v.removeAttribute('src');v.load();v.hidden=true;
  }
  function status(s,stale){
    const c=s.camera, active=s.active;
    const show=!document.hidden && !!c && (c.enabled||c.configured) && currentView()==='bitacora';
    $('#camera-live').hidden=!show;
    const departed=sessions.find(x=>x.id===active?.id)?.observations?.some(x=>x.kind==='departure');
    const preparing=active?.mode==='training'&&!departed;
    $('#mark-departure').hidden=!preparing;
    $('#mark-departure').disabled=stale||active?.status!=='active';
    if(preparing) $('#operation').textContent='Preparación de la práctica';
    if(!c)return;
    const fresh=!stale&&c.state==='live'&&c.last_frame&&s.server_time-c.last_frame+(Date.now()-statusReceivedAt)/1000<6;
    $('#camera-state').textContent=liveError&&fresh?'Error de reproducción':stale?'Sin conexión':fresh?'Video recibido':active?.status==='paused'?'Video en pausa':c.state==='waiting'?'Esperando video':'Cámara en espera';
    $('#camera-reason').textContent=stale?'No podemos confirmar la imagen actual.':fresh?'Transmisión con retraso. La hora del video es aproximada.':c.reason||'Esperando la transmisión. El micrófono sigue por separado.';
    if(liveError&&fresh)$('#camera-reason').textContent=liveError;
    $('#live-timing').textContent='';
    if(!show||!fresh||!c.live_url){if(liveUrl)stopLive();return;}
    const v=$('#live-video');
    if(liveUrl!==c.live_url){
      stopLive();liveError='';liveUrl=c.live_url;v.hidden=false;
      v.onerror=()=>{liveError='No se pudo reproducir la transmisión en este navegador. Reintenta o revisa el video guardado.';v.dataset.error=String(v.error?.code||'');};
      v.onloadeddata=()=>{liveError='';};
      if(window.Hls?.isSupported()){
        hls=new Hls({enableWorker:false,liveSyncDurationCount:2,maxBufferLength:12});
        hls.loadSource(liveUrl);hls.attachMedia(v);
        hls.on(Hls.Events.MANIFEST_PARSED,()=>v.play().catch(()=>{}));
        hls.on(Hls.Events.ERROR,(_,e)=>{if(e.fatal){stopLive();$('#camera-reason').textContent='No se pudo reproducir el video. Se reintentará con la próxima actualización.';}});
      }else if(v.canPlayType('application/vnd.apple.mpegurl')){v.src=liveUrl;v.play().catch(()=>{});}
      else{$('#camera-reason').textContent='Este navegador no reproduce video HLS. Usa Safari o un navegador con MediaSource.';}
      framesAt=Date.now();
      v.ontimeupdate=()=>{framesAt=Date.now();};
    }
    if(!v.paused&&Date.now()-framesAt>8000)$('#camera-reason').textContent='La reproducción parece detenida; esta imagen puede estar atrasada.';
    if(v.seekable.length){const lag=v.seekable.end(v.seekable.length-1)-v.currentTime;$('#live-timing').textContent=`Reproductor: ${Math.max(0,Math.round(lag))} s detrás del último segmento. Retraso de la cámara sin medir.`;}
  }
  async function loadConfig(){
    const cfg=await api('/api/camera/config'),f=$('#camera-form');
    for(const [k,v]of Object.entries(cfg)){const el=f.elements.namedItem(k);if(el){if(el.type==='checkbox')el.checked=v;else el.value=v;}}
    f.elements.url.value='';
    $('#camera-config-state').textContent=cfg.configured?'Dirección del puente guardada.':'Falta conectar el puente de Wyze.';
    $('#camera-save').disabled=!!state?.active;
    $('#camera-probe').disabled=!cfg.configured||!!state?.active;
  }
  function init(){
    $('#mode').onchange=()=>{$('#start').textContent=$('#mode').value==='training'?'Preparar práctica':'Salimos';};
    $('#mark-departure').onclick=()=>action($('#mark-departure'),async()=>{
      if(!state?.active)return;
      await api(`/api/sessions/${state.active.id}/observations`,{method:'POST',body:JSON.stringify({kind:'departure'})});
      await poll();await loadDetail(true);message('Salida marcada. El cronómetro incluye la preparación.');
    });
    $('#camera-form').onsubmit=e=>{e.preventDefault();action($('#camera-save'),async()=>{
      const f=$('#camera-form'),body={};
      for(const el of f.elements)if(el.name)body[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value;
      await api('/api/camera/config',{method:'PUT',body:JSON.stringify(body)});f.elements.url.value='';
      await loadConfig();await poll();message('Cámara configurada. Los cambios de sincronización se aplican a grabaciones nuevas.');
    });};
    $('#camera-probe').onclick=()=>action($('#camera-probe'),async()=>{
      $('#camera-config-state').textContent='Comprobando el video del puente…';
      const r=await api('/api/camera/probe',{method:'POST',long:true});
      $('#camera-config-state').textContent=r.message+(r.width?` ${r.width} × ${r.height}.`:'');
      message(r.message,!r.ok);
    });
    window.addEventListener('hashchange',()=>{if(currentView()!=='bitacora'&&liveUrl)stopLive();if(currentView()!=='historial'&&currentView()!=='bitacora'){player?.pause();usb?.pause();}});
    document.addEventListener('visibilitychange',()=>{if(document.hidden){stopLive();player?.pause();usb?.pause();}});
  }
  function detach(){if(reviewNode)reviewNode.remove();}
  function pauseAudio(){usb?.pause();audioClip=null;}
  function syncAudio(){
    if(!player||!part||!usb)return;
    lastAt=part.start+player.currentTime;
    $('#review-position').textContent=`+${duration(lastAt-data.session.start)} desde el inicio · ${clock(lastAt)}`;
    const clip=data.episodes.flatMap(e=>e.clips).find(c=>c.available&&c.start!=null&&lastAt>=c.start&&lastAt<c.start+c.seconds);
    $('#usb-state').textContent=clip?'Clip del micrófono USB disponible.':'Sin clip USB en este tramo; no demuestra silencio.';
    if(!$('#review-audio-enabled').checked||!clip){pauseAudio();return;}
    if(audioClip!==clip.id){usb.src=`/api/clips/${clip.id}`;audioClip=clip.id;usb.currentTime=lastAt-clip.start;}
    if(Math.abs(usb.currentTime-(lastAt-clip.start))>.5)usb.currentTime=lastAt-clip.start;
    if(!player.paused)usb.play().catch(()=>{$('#usb-state').textContent='Pulsa «Escuchar clips USB» para habilitar el sonido.';});else usb.pause();
  }
  function parts(){return (data?.video?.parts||[]).filter(p=>p.available);}
  function openPart(p,at,play=false){
    if(!p)return;
    part=p;lastAt=at;player.hidden=false;
    player.src=`/api/videos/${p.id}`;
    $('#video-download').href=player.src;$('#video-download').hidden=false;
    $('#video-download').download=`nua-${p.id}.mp4`;
    const sel=$('#video-part');sel.value=p.id;
    player.onloadedmetadata=()=>{player.currentTime=Math.min(Math.max(0,at-p.start),Math.max(0,player.duration-.05));syncAudio();if(play)player.play().catch(()=>{});};
    player.onerror=()=>{pauseAudio();$('#review-position').textContent='No se pudo leer esta parte. Puede haber vencido su retención.';};
    const all=parts(),i=all.findIndex(x=>x.id===p.id);
    $('#video-next').disabled=i===all.length-1;
  }
  function seek(at){
    const available=parts();
    const match=available.find(p=>p.start<=at&&p.end>at);
    if(!match){message('No hay video conservado para ese momento. Revisa los intervalos sin video.',true);return;}
    openPart(match,at,true);reviewNode.scrollIntoView({behavior:'auto',block:'start'});
  }
  function mount(d){
    data=d;
    if(d.session.source==='wav'||d.session.mode==='calibration'){reviewNode=null;reviewSid=null;player?.pause();pauseAudio();player=null;usb=null;return;}
    if(!reviewNode||reviewSid!==d.session.id){
      player?.pause();pauseAudio();reviewSid=d.session.id;part=null;lastAt=null;
      reviewNode=document.createElement('section');reviewNode.className='video-review';reviewNode.setAttribute('aria-label','Video y observaciones');
      reviewNode.innerHTML=`<div class="section-title"><h2>Video y observaciones</h2><span class="muted">Práctica</span></div>
        <p id="video-coverage" class="hint"></p><video id="review-video" controls playsinline preload="metadata" hidden aria-label="Video grabado de la sesión"></video>
        <p id="review-position" class="hint" role="status">Selecciona una parte o un episodio.</p>
        <div id="video-controls" class="video-controls" hidden><label>Parte de la grabación<select id="video-part"></select></label><button type="button" id="video-next" class="text-button">Siguiente parte</button><a id="video-download" class="text-button" hidden>Descargar parte</a></div>
        <label id="usb-toggle" class="check" hidden><input type="checkbox" id="review-audio-enabled"><span>Escuchar clips USB</span></label><audio id="review-usb" preload="none"></audio><p id="usb-state" class="hint"></p>
        <details class="video-gaps"><summary>Sincronización y huecos</summary><p class="hint">Horarios aproximados de recepción en la Raspberry. El retraso de la cámara puede variar. Los saltos de video no representan tiempo observado.</p><div id="video-gaps"></div></details>
        <details class="observation-editor"><summary>Agregar observación</summary><form id="observation-form"><label>Lo que observaste<select name="kind">${Object.entries(labels).map(([k,v])=>`<option value="${k}" ${k==='note'?'selected':''}>${v}</option>`).join('')}</select></label>
        <label>Momento (segundos desde el inicio)<input type="number" name="seconds" min="0" step="0.1" placeholder="Vacío = ahora, durante una sesión"></label><button id="use-video-time" type="button" class="text-button">Usar momento del video</button>
        <label>Nota opcional<textarea name="note" maxlength="2000" placeholder="Describe lo que viste y su contexto."></textarea></label><button class="button secondary" type="submit">Guardar observación</button><span id="observation-result" role="status"></span></form></details>
        <div id="observations" class="observations"></div>`;
    }
    $('#video-review-slot').append(reviewNode);
    player=$('#review-video');usb=$('#review-usb');
    player.ontimeupdate=syncAudio;player.onseeked=syncAudio;player.onpause=()=>usb.pause();player.onplay=()=>{$$('#session-detail audio').filter(a=>a!==usb).forEach(a=>a.pause());syncAudio();};
    player.onended=()=>{
      pauseAudio();const all=parts(),next=all[all.findIndex(x=>x.id===part?.id)+1];
      if(next){const gap=next.start-part.end;openPart(next,next.start,gap<.75);if(gap>=.75)message(`Hay ${duration(gap)} sin video entre estas partes. Pulsa reproducir para continuar.`);}
    };
    $('#review-audio-enabled').onchange=syncAudio;
    const available=parts(),v=d.video;
    $('#video-coverage').textContent=`${duration(v.available_seconds)} con video conservado${v.pending?' · La última parte se está guardando':''}.`;
    $('#video-controls').hidden=!available.length;$('#usb-toggle').hidden=!available.length;
    if(!available.length){player.pause();player.hidden=true;$('#review-position').textContent=v.pending?'Preparando las primeras partes…':'Sin video conservado. Puedes guardar observaciones igualmente.';}
    const options=available.map((p,i)=>`<option value="${p.id}">${i+1} · +${duration(p.start-d.session.start)} · ${duration(p.seconds)}</option>`).join('');
    if($('#video-part').innerHTML!==options){$('#video-part').innerHTML=options;if(part)$('#video-part').value=part.id;}
    $('#video-part').onchange=()=>{const p=parts().find(x=>x.id===$('#video-part').value);openPart(p,p.start,false);};
    $('#video-next').onclick=()=>{const all=parts(),p=all[all.findIndex(x=>x.id===part?.id)+1];if(p){const gap=p.start-(part?.end||p.start);openPart(p,p.start,false);if(gap>.75)message(`Salto de ${duration(gap)} sin video.`);}};
    if(!part&&available.length)openPart(available[0],available[0].start,false);
    $('#video-next').disabled=!part||available.findIndex(x=>x.id===part.id)>=available.length-1;
    if(part&&!available.some(p=>p.id===part.id)){player.pause();part=null;player.removeAttribute('src');player.load();player.hidden=true;$('#review-position').textContent='Esta parte ya no está disponible.';}
    $('#video-gaps').innerHTML=v.gaps.length?v.gaps.map(g=>`<p class="hint">+${duration(g.start-d.session.start)} a +${duration(g.end-d.session.start)} · sin video disponible</p>`).join(''):'<p class="hint">No hay huecos entre las partes conservadas.</p>';
    const form=$('#observation-form');form.elements.seconds.max=Math.max(0,(d.session.end||state?.server_time||Date.now()/1000)-d.session.start);
    form.elements.seconds.required=!!d.session.end;
    $('#use-video-time').disabled=lastAt===null;
    $('#use-video-time').onclick=()=>{form.elements.seconds.value=Math.max(0,lastAt-d.session.start).toFixed(1);};
    form.onsubmit=e=>{e.preventDefault();action(form.querySelector('[type=submit]'),async()=>{
      const at=form.elements.seconds.value===''?null:d.session.start+Number(form.elements.seconds.value);
      const body={kind:form.elements.kind.value,note:form.elements.note.value,at};
      await api(`/api/sessions/${d.session.id}/observations`,{method:'POST',body:JSON.stringify(body)});
      form.elements.note.value='';$('#observation-result').textContent='Guardada';await loadDetail(true);
    });};
    const obsHTML=d.observations.map(o=>`<div class="observation"><div><button type="button" class="text-button" data-observation-at="${o.at}" ${available.some(p=>p.start<=o.at&&p.end>o.at)?'':'disabled'}>+${duration(o.at-d.session.start)} · ${labels[o.kind]}</button>${o.note?`<p>${esc(o.note)}</p>`:''}</div><button type="button" class="text-button danger-text" data-remove-observation="${o.id}" aria-label="Eliminar observación: ${labels[o.kind]}">Eliminar</button></div>`).join('');
    $('#observations').innerHTML=obsHTML||'<p class="hint">Sin observaciones manuales.</p>';
    $$('[data-observation-at]').forEach(b=>b.onclick=()=>seek(Number(b.dataset.observationAt)));
    $$('[data-remove-observation]').forEach(b=>b.onclick=()=>action(b,async()=>{await api(`/api/sessions/${d.session.id}/observations/${b.dataset.removeObservation}`,{method:'DELETE'});await loadDetail(true);}));
    $$('[data-episode-video]').forEach(b=>{
      const e=d.episodes.find(e=>e.id===b.dataset.episodeVideo),p=available.find(p=>p.start<=e.start&&p.end>e.start);
      b.disabled=!p;b.textContent=p?'Ver qué pasó':v.pending?'Video pendiente o no disponible':'Sin video para este episodio';
      b.onclick=()=>{const before=Math.max(d.session.start,e.start-5);seek(available.some(p=>p.start<=before&&p.end>before)?before:e.start);};
    });
  }
  function comparison(){
    const list=sessions.filter(s=>s.mode==='training'&&s.end).slice(0,5);
    $('#practice-comparison').hidden=list.length<2;
    $('#comparison-body').innerHTML=list.map(s=>{const departure=s.observations.find(o=>o.kind==='departure');const ret=s.observations.find(o=>o.kind==='return');return `<tr><td><button class="text-button" data-compare="${s.id}">${esc(clock(s.start,true))}</button><small>${esc(s.location)}</small></td><td>${departure?duration((ret?.at||s.end)-departure.at):'Sin salida marcada'}</td><td>${s.summary.first_detection===null?'Sin detección':duration(s.summary.first_detection)+' desde inicio'}${s.summary.gaps_before_first?' · con huecos':''}</td><td>${s.observations.filter(o=>!['departure','return'].includes(o.kind)).length}</td></tr>`;}).join('');
    $$('[data-compare]').forEach(b=>b.onclick=()=>selectSession(b.dataset.compare));
  }
  return {init,status,loadConfig,detach,mount,comparison};
})();
