'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let state = null, sessions = [], selected = null, filter = 'real', timezone = 'America/Hermosillo';
let detail = null, online = false, lastSuccess = 0, busy = false, detailSignature = '', lastActive = null;
let statusReceivedAt = 0, listSignature = '', openingTest = false; 
const noteDrafts=new Map(), reviewDrafts=new Map();
function reviewValues(form) {
  const f=new FormData(form);
  return {review:f.get('review'),corrected_label:f.get('corrected_label'),note:f.get('note'),author:f.get('author'),pinned:f.has('pinned')};
}
const names = {bark:'Posible ladrido',howl:'Posible aullido',whimper:'Posible quejido canino',sample:'Muestra de micrófono'};
const reviewNames = {pending:'Sin revisar',nua:'Confirmado: Nua',other:'Otro sonido',uncertain:'Identidad incierta'};
const kindNames = {quiet:'Sin detecciones',detected:'Con detecciones',unknown:'Sin información',paused:'Pausado'};
function duration(n) {
  n = Math.max(0, Math.round(n || 0));
  if (n < 60) return `${n} s`;
  if (n < 3600) return `${Math.floor(n/60)} min ${n%60 ? `${n%60} s` : ''}`.trim();
  return `${Math.floor(n/3600)} h ${Math.floor(n%3600/60)} min`;
}
function clock(n, full=false) {
  return new Intl.DateTimeFormat('es-MX', {timeZone:timezone, ...(full?{day:'numeric',month:'short'}:{}),hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(n*1000));
}
function message(text, error=false) {
  const box=$('#message'); box.textContent=text; box.classList.toggle('error',error); box.hidden=false;
  clearTimeout(message.timer); message.timer=setTimeout(()=>box.hidden=true,error?18000:9000);
}
async function api(path, options={}) {
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(),options.long?120000:12000);
  try {
    const headers = options.body && typeof options.body==='string' ? {'Content-Type':'application/json'} : {};
    const response = await fetch(path,{...options,headers:{...headers,...options.headers},signal:controller.signal});
    let data;
    try { data=await response.json(); } catch { throw Error('El servidor devolvió una respuesta que no pudimos leer.'); }
    if (!response.ok) {
      let reason=data.detail;
      if (Array.isArray(reason)) reason=reason.map(x=>x.msg).join(' · ');
      throw Error(reason || 'La operación no se completó.');
    }
    return data;
  } catch (e) {
    if (e.name==='AbortError' || e instanceof TypeError) throw Error('No hay respuesta de la Raspberry. Comprueba el túnel SSH o la conexión.');
    throw e;
  } finally { clearTimeout(timer); }
}
async function action(button, work) {
  if (button.disabled) return;
  button.disabled=true;
  try { await work(); } catch(e) { message(e.message,true); }
  finally { button.disabled=false; }
}
function currentView() {
  return ['bitacora','historial','probar','ajustes'].includes(location.hash.slice(1))?location.hash.slice(1):'bitacora';
}
function homeSession() {
  return state?.active?.id || sessions.find(s=>s.source!=='wav' && s.mode!=='calibration')?.id || null;
}
function syncHome() {
  const sid=homeSession();
  $('#home-detail').classList.toggle('live-detail',!!state?.active);
  if(sid) {
    if(selected!==sid) {selected=sid;detailSignature='';}
  } else {
    selected=null;detail=null;detailSignature='';
    $('#session-detail').innerHTML='<div class="empty"><h2>Aún no hay salidas</h2><p>Usa «Salimos» para empezar a registrar sonidos.</p></div>';
  }
}
function view() {
  const name=currentView();
  window.scrollTo({top:0,behavior:'instant'});
  $$('.view').forEach(x=>x.hidden=x.id!==`view-${name}`);
  $$('.nav a').forEach(x=>x.dataset.view===(name==='probar'?'ajustes':name)?x.setAttribute('aria-current','page'):x.removeAttribute('aria-current'));
  if(name==='bitacora' || name==='historial') {
    $(name==='bitacora'?'#home-detail':'#history-detail').append($('#session-detail'));
    if(name==='bitacora') syncHome();
    if(name==='historial' && !openingTest) $('#view-historial').classList.remove('show-detail');
    openingTest=false;
    renderSessions();
    loadDetail().catch(e=>message(e.message,true));
  }
  if(name==='probar') diagnostics().catch(e=>message(e.message,true));
  if(name==='ajustes') loadSettings().catch(e=>message(e.message,true));
}
function renderState() {
  if(!state) return;
  const active=state.active;
  const stale=!online || Date.now()-lastSuccess>6000;
  const titles={idle:'Lista para salir',paused:'Captura en pausa',unknown:'Sin información',quiet:'Sin detecciones',detected:'Vocalizaciones detectadas'};
  const k=stale?'unknown':state.state;
  $('#connection').textContent=stale?'Sin conexión':'Conectada';
  $('#connection').classList.toggle('offline',stale);
  $('#state-title').textContent=stale?'Sin conexión':titles[k] || 'Sin información';
  $('#state-reason').textContent=stale?'No podemos confirmar el estado actual. El servidor podría seguir capturando; comprueba la conexión antes de iniciar otra sesión.':state.reason;
  if(!stale && !state.model_ready) {$('#state-title').textContent='Detector no disponible';$('#state-reason').textContent='Revisa el equipo en Ajustes → Probar audio.';}
  $('#state-reason').hidden=!stale && !['unknown','paused'].includes(k) && state.model_ready;
  $('#state-dot').className=`state-dot ${k}`;
  $('#operation').textContent=active?(active.status==='paused'?'Sesión pausada':active.mode==='calibration'?'Prueba de micrófono':active.source==='wav'?'Analizando archivo':'Sesión activa'):'Sin sesión';
  $('#source-badge').hidden=active?.source!=='wav';
  $('#last-update').textContent=state.last_analysis?`Último análisis: ${clock(state.last_analysis)} · ${Math.max(0,Math.round(Date.now()/1000-state.last_analysis))} s atrás`:'Todavía no hay un análisis de esta sesión.';
  $('#start-controls').hidden=!!active;
  $('#active-controls').hidden=!active;
  $('#start').disabled=stale || !state.model_ready;
  $('#finish').disabled=stale;
  $('#pause').disabled=stale;
  $('#finish').textContent=active?.source==='wav'?'Terminar prueba':active?.mode==='calibration'?'Terminar muestra':'Regresamos';
  $('#pause').hidden=active?.source==='wav' || active?.mode==='calibration';
  $('#pause').textContent=active?.status==='paused'?'Reanudar':'Pausar';
  const seconds=active?Math.max(0,state.server_time-active.start+(Date.now()-statusReceivedAt)/1000):0;
  $('#elapsed').textContent=active?duration(seconds):'';
  $('.session-clock').hidden=!active;
  $('#setup-note').hidden=!!active || !!state.device;
  CameraUI.status(state,stale);
  $('#version').textContent=`v${state.version}`;
  $('#notification-state').textContent=state.notifications_enabled?'Avisos activados':'Avisos desactivados';
}
function sessionTitle(s) {
  if(s.source==='wav') return 'Prueba con archivo WAV';
  if(s.mode==='calibration') return 'Prueba de micrófono';
  return s.mode==='training'?'Salida de entrenamiento':'Ausencia';
}
function renderSessions() {
  CameraUI.comparison();
  const items=sessions.filter(s=>filter==='all' || (filter==='test')===(s.source==='wav'||s.mode==='calibration'));
  const html=items.length?items.map(s=>`<button class="session-item ${s.id===selected?'selected':''}" data-sid="${s.id}" ${s.id===selected?'aria-current="true"':''}><span><strong>${esc(clock(s.start,true))}${s.end===null?' · En curso':''}</strong><span class="session-meta">${sessionTitle(s)} · ${duration(s.summary.total)}</span></span><span class="session-count">${s.summary.episodes}<small>${s.summary.episodes===1?'episodio':'episodios'}</small></span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>`).join(''):`<div class="empty"><p>${filter==='test'?'Aún no hay pruebas.':'Aún no hay ausencias.'}</p>${filter==='test'?'<a class="text-link" href="#probar">Probar audio</a>':'<a class="text-link" href="#bitacora">Ir a Ahora</a>'}</div>`;
  if(html===listSignature) return;
  listSignature=html;
  const focused=document.activeElement?.dataset?.sid;
  $('#session-list').innerHTML=html;
  if(focused) $$('#session-list [data-sid]').find(x=>x.dataset.sid===focused)?.focus({preventScroll:true});
  $$('#session-list [data-sid]').forEach(b=>b.onclick=()=>selectSession(b.dataset.sid));
}
async function selectSession(sid) {
  selected=sid; detailSignature=''; renderSessions();
  $('#session-detail').innerHTML='<p class="muted" role="status">Cargando sesión…</p>';
  $('#view-historial').classList.add('show-detail');
  try { await loadDetail(true); $('#session-detail').focus({preventScroll:true}); } catch(e) { $('#session-detail').innerHTML='<p class="inline-error">No se pudo cargar la sesión. Vuelve al historial e inténtalo otra vez.</p>';message(e.message,true); }
}
function reviewForm(e) {
  e={...e,...(reviewDrafts.get(e.id)||{})};
  const option=(value,label)=>`<option value="${value}" ${e.review===value?'selected':''}>${label}</option>`;
  return `<details ${reviewDrafts.has(e.id)?'open':''}><summary>Revisar<span class="review-summary">${reviewNames[e.review]}${e.pinned?' · Conservado':''}</span></summary><div class="review-downloads"><p class="hint">Episodio de ${duration(e.end-e.start)}.</p>${e.clips.filter(c=>c.available).map((c,i)=>`<a href="/api/clips/${c.id}" download="nua-${c.id}.wav">Descargar ${e.clips.length>1?'clip '+(i+1):'clip'} · ${duration(c.seconds)} con contexto</a>`).join('')}</div><form class="review-form" data-eid="${e.id}"><div class="form-grid"><label>¿Quién se escucha?<select name="review">${option('pending','Sin revisar')}${option('nua','Nua')}${option('other','Otro sonido')}${option('uncertain','No estoy seguro')}</select></label><label>Tipo de sonido<select name="corrected_label">${[['','Sin corregir'],['bark','Ladrido'],['howl','Aullido'],['whimper','Quejido'],['other','Otro']].map(([v,l])=>`<option value="${v}" ${e.corrected_label===v?'selected':''}>${l}</option>`).join('')}</select></label></div><label>Nota<textarea name="note" maxlength="2000" placeholder="Por ejemplo: había un perro afuera.">${esc(e.note)}</textarea></label><label>Revisado por<input name="author" value="${esc(e.author)}" maxlength="80" placeholder="Tu nombre (opcional)"></label><label class="check"><input name="pinned" type="checkbox" ${e.pinned?'checked':''}><span>Conservar este clip para calibrar</span></label><button class="button secondary" type="submit">Guardar revisión</button><span class="review-result" role="status">${reviewDrafts.has(e.id)?' Sin guardar':''}</span></form></details>`;
}
function renderDetail(data) {
  CameraUI.detach();
  detail=data;
  const {session:s,summary:m,episodes:eps,intervals}=data;
  const first=m.first_detection===null?'Sin vocalizaciones detectadas.':`Primera detección a los ${duration(m.first_detection)}.${m.gaps_before_first?' Hubo intervalos sin información o en pausa antes; podría haber vocalizaciones anteriores.':''}`;
  const reason=s.finish_reason==='interrupted'?'Sesión interrumpida por un reinicio; no se reanudó la grabación automáticamente.':s.finish_reason==='service_stopped'?'Sesión cerrada al detener el servicio.':'';
  $('#session-detail').tabIndex=-1;
  $('#session-detail').innerHTML=`
    <div class="detail-title"><h2>${sessionTitle(s)}</h2>${s.source==='wav'||s.mode==='calibration'?'<span class="badge">Prueba</span>':''}<span class="detail-duration">${duration(m.total)}</span></div>
    <p class="detail-subtitle">${clock(s.start,true)}${s.end?' — '+clock(s.end):' · En curso'}${s.config.location?' · '+esc(s.config.location):''}</p>
    <div class="timeline" role="img" aria-label="Cobertura de la sesión: ${Object.entries(m.seconds).map(([k,v])=>`${kindNames[k]} ${duration(v)}`).join(', ')}"></div>
    <details class="coverage-details"><summary><span>${Math.round(m.coverage*100)}% analizado</span><span>Ver resumen</span></summary><div class="summary-legend">${Object.entries(m.seconds).map(([k,v])=>`<div><span class="legend-dot ${k}"></span><span>${kindNames[k]}</span><strong>${duration(v)}</strong></div>`).join('')}</div><p class="summary-facts">${esc(first)}<br>${m.reviewed} revisados${m.episodes?' · Más largo: '+duration(m.longest_episode):''}</p><p class="hint">Sin detecciones no significa calma. El detector no identifica a Nua.</p></details>
    ${reason?'<p class="inline-error">'+esc(reason)+'</p>':''}
    <div id="video-review-slot"></div>
    <div class="section-title episode-title"><h2>Últimos sonidos</h2><span class="muted">${m.episodes} ${m.episodes===1?'episodio':'episodios'}</span></div>
    <div class="episode-list">${eps.length?[...eps].sort((a,b)=>b.start-a.start).map(e=>`<article class="episode"><div class="episode-head"><h3>${names[e.label]||'Posible vocalización'}</h3><time>${s.source==='wav'?'+'+duration(e.start-s.start):clock(e.start)}</time></div><p class="episode-duration">${e.label==='sample'?'Muestra de micrófono':`${duration(e.detected_seconds)} con detecciones`}</p><span class="review-badge" hidden>${reviewNames[e.review]}${e.pinned?' · Conservado':''}</span>${e.clips.length?e.clips.map((c,i)=>c.available?`<audio controls preload="none" aria-label="Escuchar ${esc(names[e.label]||'episodio')}, parte ${i+1}"><source src="/api/clips/${c.id}" type="audio/wav"></audio>${e.clips.length>1?`<p>Parte ${i+1} · ${duration(c.seconds)} con contexto</p>`:''}`:'<p>Clip eliminado por retención.</p>').join(''):`<p>${e.clip_error?'No se pudo guardar el clip.':s.end?'Sin clip disponible.':'Preparando clip…'}</p>`}${e.clip_error?`<p class="inline-error">${esc(e.clip_error)}</p>`:''}${e.notification?`<p>Aviso: ${esc({accepted:'aceptado; recepción no confirmada',pending:'pendiente',failed:'falló el envío',expired:'caducado',suppressed:'agrupado',cancelled:'cancelado'}[e.notification.state]||e.notification.state)}</p>`:''}${s.source!=='wav'&&s.mode!=='calibration'?`<button type="button" class="text-button" data-episode-video="${e.id}">Ver qué pasó</button>`:''}${reviewForm(e)}</article>`).join(''):'<div class="empty compact"><p>Sin sonidos detectados en esta sesión.</p><small>Esto no demuestra calma; el detector puede omitir sonidos.</small></div>'}</div>
    <details class="notes-details" ${noteDrafts.has(s.id)?'open':''}><summary>Notas${s.notes?' · 1':''}</summary><form class="notes" id="notes-form"><label for="notes">Lo que observaste<textarea id="notes" maxlength="4000" placeholder="Agrega una observación…">${esc(noteDrafts.has(s.id)?noteDrafts.get(s.id):s.notes)}</textarea></label><button type="submit" class="text-button">Guardar nota</button><span id="notes-result" class="note-saved" role="status">${noteDrafts.has(s.id)?'Sin guardar':''}</span></form></details>
    <details class="session-config"><summary>Opciones de sesión</summary><p class="hint">Micrófono: ${esc(s.config.device)}<br>Umbrales: ${s.config.threshold} / ${s.config.release_threshold} · Separación: ${s.config.gap_seconds} s<br>Quejidos: ${s.config.whimpers?'experimental, activado':'desactivados'} · Avisos: ${s.config.notifications?'activados':'desactivados'}</p><div class="detail-actions"><a href="/api/sessions/${s.id}/export" download>Exportar JSON</a>${s.end?`<a href="/api/sessions/${s.id}/archive" download>Descargar práctica (ZIP)</a>`:''}${s.end?'<button id="delete-session" class="text-button danger-text">Borrar sesión</button>':''}</div></details>`;
  CameraUI.mount(data);
  const bar=$('.timeline');
  intervals.forEach(i=>{const el=document.createElement('span');el.className=`segment-${i.kind}`;el.style.flexGrow=i.end-i.start;el.title=`${kindNames[i.kind]}: ${duration(i.end-i.start)}`;bar.append(el);});
  $$('.review-form').forEach(form=>{
    form.oninput=()=>{
      reviewDrafts.set(form.dataset.eid,reviewValues(form));
      form.querySelector('.review-result').textContent=' Sin guardar';
    };
    form.onsubmit=e=>{e.preventDefault();action(form.querySelector('button'),async()=>{
      const values=reviewValues(form);
      await api(`/api/episodes/${form.dataset.eid}/review`,{method:'PUT',body:JSON.stringify(values)});
      if(JSON.stringify(reviewValues(form))===JSON.stringify(values)) reviewDrafts.delete(form.dataset.eid);
      form.querySelector('.review-result').textContent=reviewDrafts.has(form.dataset.eid)?' Cambios nuevos sin guardar':' Guardado';
      form.closest('.episode').querySelector('.review-summary').textContent=reviewNames[values.review]+(values.pinned?' · Conservado':'');
      message('Revisión guardada.');
    });};
  });
  $('#notes').oninput=()=>{noteDrafts.set(s.id,$('#notes').value);$('#notes-result').textContent='Sin guardar';};
  $('#notes-form').onsubmit=e=>{e.preventDefault();action($('#notes-form button'),async()=>{
    const value=$('#notes').value;
    await api(`/api/sessions/${s.id}/notes`,{method:'PUT',body:JSON.stringify({notes:value})});
    if(noteDrafts.get(s.id)===value) noteDrafts.delete(s.id);
    $('#notes-result').textContent=noteDrafts.has(s.id)?'Cambios nuevos sin guardar':'Guardado';
    message('Nota guardada.');
  });};
  if($('#delete-session')) $('#delete-session').onclick=()=>{
    const dialog=$('#delete-dialog');dialog.returnValue='cancel';dialog.showModal();
    dialog.onclose=()=>{if(dialog.returnValue==='delete') action($('#delete-session'),async()=>{
      await api(`/api/sessions/${s.id}`,{method:'DELETE'}); noteDrafts.delete(s.id);eps.forEach(e=>reviewDrafts.delete(e.id)); selected=null;detail=null;detailSignature='';
      $('#session-detail').innerHTML='<div class="empty"><h2>Sesión eliminada.</h2><p>Elige otra sesión para revisar su registro.</p></div>';
      await poll();message('Sesión y clips eliminados.');
    });};
  };
}
async function loadDetail(force=false) {
  if(!selected) return;
  const sid=selected;
  const data=await api(`/api/sessions/${sid}`);
  if(sid!==selected) return;
  const signature=JSON.stringify(data);
  // Do not replace an audio player or an edited form under the user's hands.
  const interacting=(document.activeElement!==$('#session-detail') && $('#session-detail').contains(document.activeElement)) || $$('#session-detail details[open]').length || $$('#session-detail audio, #session-detail video').some(x=>!x.paused);
  if(force || (!interacting && signature!==detailSignature)) {renderDetail(data); detailSignature=signature;}
}
async function poll() {
  if(busy) return; busy=true;
  try {
    const [next,list]=await Promise.all([api('/api/status'),api('/api/sessions')]);
    state=next; sessions=list;timezone=next.timezone; online=true;lastSuccess=Date.now();statusReceivedAt=Date.now();
    if(next.active && next.active.id!==lastActive) {
      selected=next.active.id;detailSignature='';
      filter=next.active.source==='wav'||next.active.mode==='calibration'?'test':'real';
      $$('.filters button').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.filter===filter)));
    }
    lastActive=next.active?.id||null;
    if(currentView()==='bitacora') syncHome();
    renderState();renderSessions();
    if(selected && ['bitacora','historial'].includes(currentView())) await loadDetail();
  } catch(e) {online=false;renderState(); if(!state) {$('#state-title').textContent='Sin conexión con la Raspberry.';$('#state-reason').textContent=e.message;$('#connection').textContent='Sin conexión';$('#start').disabled=true;}}
  finally {busy=false;}
}
async function diagnostics() {
  const d=await api('/api/diagnostics');
  $('#microphone-list').textContent=d.devices.length?d.devices.map(x=>`${x.name} · ${x.card}`).join(' / '):'Todavía no hay un micrófono de entrada conectado.';
  const values=[['Modelo de audio',d.model_ready?'YAMNet listo':'No disponible'],['Micrófono',d.devices.length?`${d.devices.length} disponible(s)`:'Pendiente de conectar'],['Último nivel',d.rms_db===null?'Sin muestra':`${d.rms_db} dBFS`],['Muestras saturadas',`${d.clipping_percent}%`],['Tiempo de análisis',d.inference_ms===null?'Sin medir':`${d.inference_ms} ms / bloque`],['Bloques descartados',d.dropped_blocks],['Espacio libre',`${Math.round(d.disk_free_mb/1024)} GB`],['Clips guardados',`${d.clip_mb} MB`],['Temperatura',d.temperature_c===null?'No disponible':`${d.temperature_c.toFixed(1)} °C`],['Cola de análisis',`${d.queue_size} / 4 bloques`],['Captura',d.active?.status==='active'?d.capture_error||'En curso':'Apagada'],['Privacidad','Procesamiento local']];
  $('#diagnostic-grid').innerHTML=values.map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('');
  $('#diagnostic-warning').textContent=d.model_error || d.capture_error || (d.digital_zero_seconds>30?(d.last_source==='wav'?'La última prueba WAV contiene silencio digital; no es una medición del micrófono.':'Hay silencio digital prolongado. Comprueba el micrófono; esto por sí solo no confirma una avería.'):(d.last_source==='wav'?'Las últimas mediciones corresponden a un archivo WAV de prueba, no al micrófono.':d.last_analysis?'Las últimas mediciones corresponden a la captura del micrófono.':'Todavía no hay mediciones de audio.'));
}
async function loadSettings() {
  await CameraUI.loadConfig();
  const [cfg,dev]=await Promise.all([api('/api/settings'),api('/api/devices')]);
  const select=$('#device');select.innerHTML='<option value="auto">Automático</option>'+dev.devices.map(d=>`<option value="${esc(d.id)}">${esc(d.name)} (${esc(d.card)})</option>`).join('');
  if(cfg.device!=='auto' && !dev.devices.some(d=>d.id===cfg.device)) select.insertAdjacentHTML('beforeend',`<option value="${esc(cfg.device)}">${esc(cfg.device)} · desconectado</option>`);
  const form=$('#settings-form');
  Object.entries(cfg).forEach(([k,v])=>{const input=form.elements.namedItem(k);if(input) {if(input.type==='checkbox')input.checked=v;else input.value=v;}});
  $('#push-status').textContent=cfg.notifications_configured?'Pushover está configurado. Prueba la recepción real antes de activar los avisos.':'Avisos preparados, todavía sin configurar. Faltan las credenciales de Pushover en el servidor y la prueba de recepción en tu iPhone.';
  $('#test-push').disabled=!cfg.notifications_configured;
  $('#save-settings').disabled=!!state?.active;
  $('#settings-result').textContent=state?.active?'Termina la sesión para modificar los ajustes.':'';
}
$('#settings-form').onsubmit=e=>{e.preventDefault();action($('#save-settings'),async()=>{
  const form=$('#settings-form'),body={};
  [...form.elements].filter(x=>x.name).forEach(x=>body[x.name]=x.type==='checkbox'?x.checked:x.type==='number'?Number(x.value):x.value);
  const result=await api('/api/settings',{method:'PUT',body:JSON.stringify(body)});
  $('#settings-result').textContent='Guardados';
  form.elements.calibrated.checked=result.calibrated;form.elements.notifications.checked=result.notifications;
  message(body.calibrated&&!result.calibrated?'Ajustes guardados. El cambio de captura requiere volver a validar el detector.':'Ajustes guardados.');
});};
$('#start').onclick=()=>action($('#start'),async()=>{await api('/api/sessions',{method:'POST',body:JSON.stringify({mode:$('#mode').value})});await poll();});
$('#finish').onclick=()=>action($('#finish'),async()=>{const result=await api('/api/session/finish',{method:'POST'});selected=result.id;await poll();await loadDetail(true);message('Sesión terminada. El resumen está listo.');});
$('#pause').onclick=()=>action($('#pause'),async()=>{await api(`/api/session/${state.active.status==='paused'?'resume':'pause'}`,{method:'POST'});await poll();});
$('#back-history').onclick=()=>{$('#view-historial').classList.remove('show-detail');$$('#session-list [data-sid]').find(x=>x.dataset.sid===selected)?.focus({preventScroll:true});};
$('#settings-form').addEventListener('invalid',e=>{const group=e.target.closest('details');if(group) group.open=true;},true);
$('#refresh').onclick=()=>action($('#refresh'),poll);
$$('.filters button').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;$$('.filters button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));renderSessions();});
$('#scan').onclick=()=>action($('#scan'),diagnostics);
$('#diagnose').onclick=()=>action($('#diagnose'),diagnostics);
async function beginTest(path,options) {
  const s=await api(path,options);selected=s.id;detailSignature='';filter='test';
  $$('.filters button').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.filter==='test')));
  openingTest=true;location.hash='historial';$('#history-detail').append($('#session-detail'));$('#view-historial').classList.add('show-detail');await poll();await loadDetail(true);
}
$('#calibrate').onclick=()=>action($('#calibrate'),async()=>{await beginTest('/api/sessions',{method:'POST',body:JSON.stringify({mode:'calibration'})});message('Prueba de 20 segundos iniciada. El clip estará en esta sesión al terminar.');});
$('#synthetic').onclick=()=>action($('#synthetic'),async()=>{await beginTest('/api/test/synthetic',{method:'POST'});message('Prueba de silencio digital iniciada. No es una grabación de Nua.');});
$('#upload-form').onsubmit=e=>{e.preventDefault();action($('#upload'),async()=>{
  const file=$('#wav-file').files[0];if(!file)return;
  if(file.size>40*1024*1024)throw Error('Selecciona un WAV de menos de 40 MB.');
  $('#upload').textContent='Cargando y preparando…';
  try {await beginTest('/api/test/wav',{method:'POST',body:file,headers:{'Content-Type':'audio/wav','X-Audio-Name':encodeURIComponent(file.name)},long:true});message('Archivo recibido. El análisis se ejecuta en la Raspberry.');}finally{$('#upload').textContent='Analizar archivo';}
});};
$('#test-push').onclick=()=>action($('#test-push'),async()=>{const r=await api('/api/notifications/test',{method:'POST'});message(r.message);});
window.addEventListener('beforeunload',e=>{if(noteDrafts.size||reviewDrafts.size){e.preventDefault();e.returnValue='';}});
window.addEventListener('hashchange',view);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});
window.addEventListener('online',poll);
window.addEventListener('offline',()=>{online=false;renderState();});
CameraUI.init();view();poll();setInterval(poll,3000);setInterval(renderState,1000);
