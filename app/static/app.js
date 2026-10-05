'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let state = null, sessions = [], selected = null, timezone = 'America/Hermosillo';
let detail = null, online = false, lastSuccess = 0, busy = false, detailSignature = '', lastActive = null;
let statusReceivedAt = 0, listSignature = '', pushSubscription = null, lastConnectionProblem = null;
let trainingHistory=null, trainingSignature='', trainingEdited=false;
let historyReturnFocus=null;
const CAMERA_URL='https://piserver.tail7d4b54.ts.net:9444/nua-cam/';
function setCameraOpen(open, restoreFocus=false) {
  const panel=$('#camera-panel');
  if(panel.hidden===!open) return;
  const toggle=$('#camera-toggle');
  if(open) $('#camera-frame').src=CAMERA_URL;
  else $('#camera-frame').removeAttribute('src');
  panel.hidden=!open;
  toggle.hidden=open;
  toggle.setAttribute('aria-expanded',String(open));
  if(!open && restoreFocus) toggle.focus();
}
const noteDrafts=new Map(), reviewDrafts=new Map(), playbackContexts=new Set();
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
function localDateTime(n) {
  const parts=new Intl.DateTimeFormat('sv-SE',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(new Date(n*1000));
  const value=type=>parts.find(p=>p.type===type)?.value || '';
  return `${value('year')}-${value('month')}-${value('day')}T${value('hour')}:${value('minute')}`;
}
function outingTimestamp(value) {
  const [date,hour]=value.split('T');
  const [year,month,day]=date.split('-').map(Number);
  const [hours,minutes]=hour.split(':').map(Number);
  const target=Date.UTC(year,month-1,day,hours,minutes)/1000;
  let guess=target;
  for(let i=0;i<3;i++) {
    const parts=new Intl.DateTimeFormat('en-US',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(guess*1000));
    const part=type=>Number(parts.find(p=>p.type===type)?.value);
    const shown=Date.UTC(part('year'),part('month')-1,part('day'),part('hour'),part('minute'))/1000;
    guess+=target-shown;
  }
  if(localDateTime(guess)!==value) throw Error('Esa hora no existe en la zona horaria configurada.');
  return guess;
}
function sessionDate(n) {
  const parts=new Intl.DateTimeFormat('es-MX',{timeZone:timezone,weekday:'long',day:'numeric',month:'short'}).formatToParts(new Date(n*1000));
  const part=type=>parts.find(p=>p.type===type)?.value || '';
  const weekday=part('weekday');
  return `${weekday.charAt(0).toUpperCase()+weekday.slice(1)} ${part('day')} ${part('month')}`;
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
function routeState() {
  const [candidate,query='']=location.hash.slice(1).split('?');
  const name=['monitor','bitacora','entrenamiento','historial','probar','ajustes','calibracion','consejos'].includes(candidate)?candidate:'monitor';
  return {name,params:new URLSearchParams(query)};
}
function currentView() {
  return routeState().name;
}
function announceConnection(stale) {
  const firstUpdate=lastConnectionProblem===null;
  if(!firstUpdate && lastConnectionProblem===stale) return;
  lastConnectionProblem=stale;
  if(stale || !firstUpdate) $('#connection-announcement').textContent=stale?'Sin conexión con la Raspberry.':'Conexión con la Raspberry restablecida.';
}
function pendingCalibrationSessions() {
  return sessions.filter(s=>s.source!=='wav' && s.mode!=='calibration' && s.summary.episodes>s.summary.reviewed);
}
function syncCalibration() {
  const pending=pendingCalibrationSessions();
  if(!pending.some(s=>s.id===selected)) {
    selected=pending[0]?.id || null;
    detail=null;detailSignature='';
    if(!selected) $('#session-detail').innerHTML='<div class="empty"><p>No hay sonidos pendientes de catalogar.</p></div>';
  }
}
function renderCalibrationSummary() {
  const pending=pendingCalibrationSessions();
  const count=pending.reduce((total,s)=>total+s.summary.episodes-s.summary.reviewed,0);
  $('#calibration-count').textContent=String(count);
  const totalText=count?`${count} ${count===1?'sonido pendiente':'sonidos pendientes'} de catalogar. Los inicios de grupo aún sin revisar aparecen primero.`:'No hay sonidos pendientes de catalogar.';
  if($('#calibration-total').textContent!==totalText) $('#calibration-total').textContent=totalText;
  const label=$('#calibration-session-label');
  label.hidden=!pending.length;
  if(currentView()!=='calibracion') return;
  syncCalibration();
  const select=$('#calibration-session');
  const options=pending.map(s=>`<option value="${esc(s.id)}">${sessionTitle(s)} · ${new Intl.DateTimeFormat('es-MX',{timeZone:timezone,day:'numeric',month:'short',year:'2-digit'}).format(new Date(s.start*1000))} · ${s.summary.episodes-s.summary.reviewed}</option>`).join('');
  if(select.innerHTML!==options) select.innerHTML=options;
  if(selected) select.value=selected;
}
function historyOrigin(session) {
  const training=session?.mode==='training';
  const destination=training?'#entrenamiento':'#bitacora';
  const label=training?'Entrenamientos':'Historial';
  const back=$('#back-history');
  back.href=destination;
  back.setAttribute('aria-label',`Volver a ${label.toLowerCase()}`);
  back.querySelector('span').textContent=label;
  $('#secondary-back').href=destination;
  $('#secondary-back').setAttribute('aria-label',`Volver a ${label.toLowerCase()}`);
  $('#secondary-title').textContent=session?sessionTitle(session):'Detalle de sesión';
  $$('.nav a').forEach(link=>link.dataset.view===(training?'entrenamiento':'bitacora')?link.setAttribute('aria-current','page'):link.removeAttribute('aria-current'));
}
function view() {
  const route=routeState(),name=route.name;
  if(name!=='monitor') setCameraOpen(false);
  const linkedSession=name==='historial'?route.params.get('session'):null;
  if(name==='historial' && !linkedSession) {history.replaceState(null,'','#bitacora');view();return;}
  if(linkedSession) {selected=linkedSession;detailSignature='';}
  const secondary=['historial','probar','calibracion','consejos'].includes(name);
  document.body.classList.toggle('secondary-view',secondary);
  $('#secondary-nav').hidden=!secondary;
  if(name==='probar' || name==='calibracion' || name==='consejos') {
    const guide=name==='consejos';
    $('#secondary-back').href=guide?'#entrenamiento':'#ajustes';
    $('#secondary-back').setAttribute('aria-label',guide?'Volver a entrenamiento':'Volver a ajustes');
    $('#secondary-title').textContent=guide?'Consejos y guía':name==='probar'?'Probar audio':'Calibración';
  }
  window.scrollTo({top:0,behavior:'instant'});
  $$('.view').forEach(x=>x.hidden=x.id!==`view-${name}`);
  $$('.nav a').forEach(x=>x.dataset.view===(['probar','calibracion'].includes(name)?'ajustes':name==='historial'?'bitacora':name==='consejos'?'entrenamiento':name)?x.setAttribute('aria-current','page'):x.removeAttribute('aria-current'));
  if(name==='historial') historyOrigin(sessions.find(s=>s.id===linkedSession));
  if(name==='calibracion' || name==='historial') {
    $(name==='calibracion'?'#calibration-detail':'#history-detail').append($('#session-detail'));
    detailSignature='';
    if(name==='calibracion') renderCalibrationSummary();
    if(selected) $('#session-detail').innerHTML='<p class="muted" role="status">Cargando sesión…</p>';
    renderSessions();
    loadDetail(true).then(()=>{if(name==='historial' && currentView()===name) $('#session-detail').focus({preventScroll:true});}).catch(e=>{if(currentView()===name) $('#session-detail').innerHTML='<p class="inline-error">No se pudo cargar la sesión. Vuelve a abrirla para intentarlo otra vez.</p>';message(e.message,true);});
  }
  if(name==='probar') diagnostics().catch(e=>message(e.message,true));
  if(name==='ajustes') loadSettings().catch(e=>message(e.message,true));
  if(name==='entrenamiento' || name==='consejos') renderTraining();
  if(historyReturnFocus?.view===name) {
    const {id}=historyReturnFocus;
    historyReturnFocus=null;
    requestAnimationFrame(()=>$$(`#${name==='entrenamiento'?'training-list':'session-list'} [data-sid]`).find(x=>x.dataset.sid===id)?.focus({preventScroll:true}));
  }
}
function renderState() {
  if(!state) return;
  const active=state.active;
  const stale=!online || Date.now()-lastSuccess>6000;
  const titles={idle:'Lista para salir',paused:'Captura en pausa',unknown:'Sin información',quiet:'Sin detecciones',detected:'Vocalizaciones detectadas'};
  const k=stale?'unknown':state.state;
  let visibleState=stale?'offline':k;
  const title=stale?'Sin conexión':titles[k] || 'Sin información';
  $('#state-title').textContent=title;
  $('#monitor-title').textContent=title;
  $('#state-reason').textContent=stale?'No podemos confirmar el estado actual. El servidor podría seguir capturando; comprueba la conexión antes de iniciar otra sesión.':state.reason;
  if(!stale && !state.model_ready) {visibleState='unknown';$('#state-title').textContent='Detector no disponible';$('#monitor-title').textContent='Detector no disponible';$('#state-reason').textContent='Revisa el equipo en Ajustes → Probar audio.';}
  $('#monitor-status').dataset.state=visibleState;
  $('#monitor-mode').textContent=stale?'CONEXIÓN PERDIDA':!state.model_ready?'EQUIPO NO DISPONIBLE':!active?'EN ESPERA':active.status==='paused'?'EN PAUSA':active.mode==='training'?'PRÁCTICA EN CURSO':'CAPTURA EN CURSO';
  $('#app-status').classList.toggle('offline',stale);
  $('#state-dot').className=`state-dot ${visibleState}`;
  announceConnection(stale);
  $('#operation').textContent=active?(active.status==='paused'?'Sesión pausada':active.mode==='calibration'?'Prueba de micrófono':active.source==='wav'?'Analizando archivo':'Sesión activa'):'Sin sesión';
  $('#source-badge').hidden=active?.source!=='wav';
  $('#start-controls').hidden=!!active;
  $('#active-controls').hidden=!active;
  $('#adjust-start-link').hidden=!state.outing_start_editable || !active || active.mode!=='absence' || active.source!=='microphone';
  if(active) $('#adjust-start-link').href=`#historial?session=${encodeURIComponent(active.id)}`;
  $('#start').disabled=stale || !state.model_ready;
  $('#finish').disabled=stale;
  $('#pause').disabled=stale;
  $('#finish').textContent=active?.source==='wav'?'Terminar prueba':active?.mode==='calibration'?'Terminar muestra':'Regresamos';
  $('#pause').hidden=active?.source==='wav' || ['calibration','training'].includes(active?.mode);
  $('#pause').textContent=active?.status==='paused'?'Reanudar':'Pausar';
  const seconds=active?Math.max(0,state.server_time-active.start+(Date.now()-statusReceivedAt)/1000):0;
  $('#elapsed').textContent=active?duration(seconds):'';
  $('.session-clock').hidden=!active;
  $('#session-context').hidden=!active;
  if(active?.mode==='training') $('#operation').textContent='Entrenamiento activo';
  renderTraining();
}
function renderTraining() {
  const active=state?.active, practice=active?.mode==='training'?active:null;
  const stale=!online || Date.now()-lastSuccess>6000;
  const reference=practice?.config?.training_plan?.reference || trainingHistory;
  const target=practice?.config?.training_plan?.target_seconds;
  const elapsed=practice?Math.max(0,state.server_time-practice.start+(Date.now()-statusReceivedAt)/1000):0;
  const sound=practice && state.training?.session_id===practice.id?state.training.first_sound:null;
  const proposal=reference?.recommendations || trainingHistory?.recommendations;
  const suggested=proposal?.recommended_seconds ?? reference?.suggested_seconds;
  $('#training-average').textContent=reference?.average_seconds==null?'Sin referencia':duration(reference.average_seconds);
  $('#training-sample').textContent=reference?(reference.sample_count?`${reference.sample_count} ${reference.sample_count===1?'sesión':'sesiones'} · ${reference.confirmed_count<reference.sample_count?'promedio provisional':'primer ladrido confirmado'}`:'Sin sesiones comparables'):'No se pudo cargar la referencia.';
  $('#training-reference-detail').textContent=reference?(reference.sample_count?`${reference.sample_count} ${reference.sample_count===1?'sesión con ladrido':'sesiones con ladrido'} · ${reference.confirmed_count} con primer ladrido confirmado como Nua.`:'Aún no hay sesiones comparables con un primer ladrido.'):'No se pudo cargar la referencia. Comprueba la conexión.';
  const signature=JSON.stringify(proposal || reference);
  const maximum=proposal?.max_seconds ?? suggested ?? 0;
  if(reference && signature!==trainingSignature) {
    trainingSignature=signature;
    const input=$('#training-seconds');
    input.max=Math.max(1,maximum);
    if(!trainingEdited || Number(input.value)>maximum) {input.value=Math.max(1,suggested);trainingEdited=false;}
  }
  const chosen=Number($('#training-seconds').value);
  $$('#training-proposals [data-training-choice]').forEach(button=>{
    const kind=button.dataset.trainingChoice;
    const seconds=kind==='easy'?proposal?.easy_seconds:kind==='repeat'?proposal?.repeat_seconds:proposal?.next_seconds;
    button.querySelector('strong').textContent=seconds?duration(seconds):'—';
    button.disabled=!proposal || !seconds || (kind==='next'&&!proposal.next_enabled);
    button.setAttribute('aria-pressed',String(!!seconds && chosen===seconds && !button.disabled));
  });
  $('#training-proposals').hidden=suggested===0;
  $('#training-suggestion').textContent=suggested===0?'Practica los preparativos sin salir.':proposal?.reason || '';
  $('#training-reference-block').hidden=!!active;
  const feedbackSession=proposal?.latest_session_id;
  $('#training-feedback').hidden=!!active || !feedbackSession;
  if(feedbackSession) {
    $('#training-review-link').href=`#historial?session=${encodeURIComponent(feedbackSession)}`;
    $('#training-feedback-status').textContent=proposal.latest_feedback?'Respuesta guardada. Puedes corregirla; la próxima propuesta se actualizará.':'Tu observación ayuda a elegir la próxima duración.';
    $$('#training-feedback [data-training-feedback]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.trainingFeedback===proposal.latest_feedback)));
  }
  $('#training-form').hidden=!!active;
  $('#training-live').hidden=!practice;
  $('#training-start').disabled=stale || !state?.model_ready || !reference || suggested<1 || !!active;
  $('#training-finish').disabled=stale;
  $('#training-adjust').hidden=suggested===0;
  $('#practice-heading').textContent=practice?'Práctica en curso':'Prepara una salida breve';
  let blocked=active&&!practice?'Hay otra sesión en curso. Termínala en Monitor antes de entrenar.':!state?.model_ready?'El detector no está disponible. Revisa Ajustes → Probar audio.':stale?'Sin conexión: no podemos confirmar la captura.':suggested===0?'La vocalización más temprana fue inmediata. Revisa el episodio antes de planear una ausencia.':'';
  $('#training-blocked').hidden=!blocked; $('#training-blocked').textContent=blocked;
  $('#training-push').textContent=state?.notifications_enabled?'Avisos de vocalización en iPhone registrados.':'Avisos de vocalización sólo en la app.';
  $('#training-push-link').hidden=!!state?.notifications_enabled;
  if(practice) {
    $('#training-timer').textContent=stale?'Tiempo sin actualizar':target==null?`${duration(elapsed)} fuera`:elapsed>=target?'Es momento de volver':`Vuelve en ${duration(Math.ceil(target-elapsed))}`;
    $('#training-live-help').textContent=stale?'Comprueba a Nua y regresa si no puedes observarla.':sound?'Se detectó una vocalización. Regresa con calma y acorta la siguiente práctica.':state.state==='unknown'?'No hay análisis reciente. Comprueba a Nua; no uses este intervalo para aumentar la duración.':`${duration(elapsed)} fuera${target!=null?' · Regreso planeado a los '+duration(target):''}. No esperes al ladrido para regresar.`;
  }
  let title='',body='';
  if(practice && sound) {title='Regresa con calma';body='Se detectó una posible vocalización. Lo ideal es volver antes de que ladre. La próxima práctica debe ser más breve.';}
  else if(practice && !stale && target!=null && elapsed>=target) {title='Es momento de volver';body='Llegaste al tiempo planeado. Regresa antes del ladrido, aunque siga callada.';}
  else if(practice && (stale || state.state==='unknown')) {title='Comprueba a Nua';body='No podemos confirmar el audio actual. Vuelve si no puedes observarla; el contador no demuestra que esté cómoda.';}
  const alert=$('#training-alert');
  if($('#training-alert-title').textContent!==title) $('#training-alert-title').textContent=title;
  if($('#training-alert-body').textContent!==body) $('#training-alert-body').textContent=body;
  alert.hidden=!title;
  if(reference) $('#training-exclusions').textContent=`${reference.without_bark} salidas sin ladrido detectado, fuera del promedio. ${reference.excluded_count} excluidas por cambios de captura, interrupciones, pausas o sonidos anteriores de identidad incierta. Sólo se admite hasta 1 s sin análisis al arrancar.`;
}
function sessionTitle(s) {
  if(s.source==='wav') return 'Prueba con archivo WAV';
  if(s.mode==='calibration') return 'Prueba de micrófono';
  if(s.mode==='training') return 'Entrenamiento';
  return 'Ausencia';
}
function renderSessions() {
  const items=sessions.filter(s=>s.source!=='wav' && s.mode!=='calibration').sort((a,b)=>b.start-a.start);
  const signature=JSON.stringify([timezone,items]);
  if(signature===listSignature) return;
  listSignature=signature;
  renderSessionList($('#session-list'),items.filter(s=>s.mode!=='training'),'<p>Aún no hay ausencias.</p><small>Usa «Iniciar Monitor» para registrar la primera.</small>');
  renderSessionList($('#training-list'),items.filter(s=>s.mode==='training'),'<p>Aún no hay entrenamientos.</p><small>Prepara una salida breve para registrar el primero.</small>');
  if(currentView()==='historial') historyOrigin(items.find(s=>s.id===selected));
}
function renderSessionList(list,items,empty) {
  if(!items.length) {
    list.innerHTML=`<div class="empty">${empty}</div>`;
    return;
  }
  list.querySelector('.empty')?.remove();
  const ids=new Set(items.map(s=>s.id));
  [...list.children].filter(node=>!ids.has(node.dataset.sessionId)).forEach(node=>node.remove());
  const existing=new Map([...list.children].map(node=>[node.dataset.sessionId,node]));
  items.forEach((s,index)=>{
    const data={session:s,summary:s.summary,intervals:s.intervals};
    let article=existing.get(s.id);
    if(!article) {
      article=document.createElement('article');
      article.dataset.sessionId=s.id;
    }
    const nextSignature=JSON.stringify([timezone,data]);
    if(article.renderSignature!==nextSignature) {
      const focused=article.contains(document.activeElement)?document.activeElement.tagName:null;
      article.innerHTML=sessionCard(data);
      renderTimeline(article,data);
      if(focused==='A') article.querySelector('[data-sid]').focus({preventScroll:true});
      article.renderSignature=nextSignature;
    }
    if(list.children[index]!==article) list.insertBefore(article,list.children[index]||null);
  });
}

function notificationText(notification) {
  return {accepted:'aceptado; recepción no confirmada',partial:'aceptado en algunos dispositivos',pending:'pendiente',failed:'falló el envío',expired:'caducado',suppressed:'agrupado',cancelled:'cancelado'}[notification.state]||notification.state;
}
function reviewForm(e,{compact=false,time=''}={}) {
  e={...e,...(reviewDrafts.get(e.id)||{})};
  const option=(value,label)=>`<option value="${value}" ${e.review===value?'selected':''}>${label}</option>`;
  const context=compact?`<div class="review-context"><p class="hint">Hora: ${time}</p>${e.label==='sample'?'':e.clips.filter(c=>c.available).map((c,i)=>`<button class="text-button" data-clip-context="${c.id}" aria-controls="audio-${c.id}">Escuchar con contexto${e.clips.length>1?' · parte '+(i+1):''}</button>`).join('')}${e.notification?`<p class="hint">Aviso: ${esc(notificationText(e.notification))}</p>`:''}</div>`:'';
  return `<details ${reviewDrafts.has(e.id)?'open':''}><summary>Revisar<span class="review-summary">${reviewNames[e.review]}${e.pinned?' · Conservado':''}</span></summary><div class="review-downloads">${context}<p class="hint">Episodio de ${duration(e.end-e.start)}.</p>${e.clips.filter(c=>c.available).map((c,i)=>`${e.label!=='sample'?`<a href="/api/clips/${c.id}" download="nua-${c.id}.wav">Descargar audio${e.clips.length>1?' · parte '+(i+1):''}</a>`:''}<a href="/api/clips/${c.id}?context=true" download="nua-${c.id}-original.wav">Descargar original${e.clips.length>1?' · parte '+(i+1):''} · ${duration(c.seconds)} con contexto</a>`).join('')}</div><form class="review-form" data-eid="${e.id}"><div class="form-grid"><label>¿Quién se escucha?<select name="review">${option('pending','Sin revisar')}${option('nua','Nua')}${option('other','Otro sonido')}${option('uncertain','No estoy seguro')}</select></label><label>Tipo de sonido<select name="corrected_label">${[['','Sin corregir'],['bark','Ladrido'],['howl','Aullido'],['whimper','Quejido'],['other','Otro']].map(([v,l])=>`<option value="${v}" ${e.corrected_label===v?'selected':''}>${l}</option>`).join('')}</select></label></div><label>Nota<textarea name="note" maxlength="2000" placeholder="Por ejemplo: había un perro afuera.">${esc(e.note)}</textarea></label><label>Revisado por<input name="author" value="${esc(e.author)}" maxlength="80" placeholder="Tu nombre (opcional)"></label><label class="check"><input name="pinned" type="checkbox" ${e.pinned?'checked':''}><span>Conservar este clip para calibrar</span></label><button class="button secondary" type="submit">Guardar revisión</button><span class="review-result" role="status">${reviewDrafts.has(e.id)?' Sin guardar':''}</span></form></details>`;
}
function quickReviewButton(e) {
  return `<button class="button primary quick-review" type="button" data-quick-review="${e.id}" aria-label="Confirmar la identificación y marcar como Nua">Es Nua</button>`;
}
function clipPlayer(c,e,i,showContext=true) {
  if(!c.available) return '<p>Clip eliminado por retención.</p>';
  const context=e.label==='sample'||playbackContexts.has(c.id);
  return `<div class="clip-player">${e.clips.length>1?`<p>Parte ${i+1}</p>`:''}<audio id="audio-${c.id}" controls preload="none" aria-label="Escuchar ${esc(names[e.label]||'episodio')}, parte ${i+1}${context?', con contexto':''}"><source src="/api/clips/${c.id}${context?'?context=true':''}" type="audio/wav"></audio>${showContext&&e.label!=='sample'?`<button class="text-button" data-clip-context="${c.id}" aria-controls="audio-${c.id}">${context?'Escuchar recorte':'Escuchar con contexto'}</button>`:''}<p class="inline-error playback-error" role="status" hidden></p></div>`;
}
function sessionSummaryMetrics(data) {
  const {session:s,summary:m}=data;
  const analyzed=m.seconds.quiet+m.seconds.detected;
  const detectedPercent=analyzed?Math.round(m.seconds.detected/analyzed*100):null;
  const quietPercent=detectedPercent===null?null:100-detectedPercent;
  const firstDetection=m.first_detection===null?(s.end?'Ninguna':'Aún no hay'):duration(m.first_detection);
  const percentage=value=>value===null?'—':`${value}%`;
  const reason=s.finish_reason==='interrupted'?'Sesión interrumpida por un reinicio; no se reanudó la grabación automáticamente.':s.finish_reason==='service_stopped'?'Sesión cerrada al detener el servicio.':'';
  return {firstDetection,detectedPercent,quietPercent,percentage,reason};
}
function sessionCard(data) {
  const {session:s,summary:m}=data;
  const {firstDetection,detectedPercent,percentage,reason}=sessionSummaryMetrics(data);
  const href=`#historial?session=${encodeURIComponent(s.id)}`;
  const ariaLabel=`Ver más información de ${sessionTitle(s).toLowerCase()} del ${esc(clock(s.start,true))}`;
  const timelineLabel=`Cobertura de la sesión: ${Object.entries(m.seconds).map(([k,v])=>`${kindNames[k]} ${duration(v)}`).join(', ')}`;
  if(s.mode==='absence' || s.mode==='training') return `
    <a class="session-summary session-card-summary outing-card" data-sid="${esc(s.id)}" href="${href}" aria-label="${ariaLabel}">
      <div class="detail-title"><h2>${sessionTitle(s)}</h2><span class="detail-duration">${duration(m.total)}</span></div>
      <div class="outing-date-row"><time datetime="${new Date(s.start*1000).toISOString()}">${esc(sessionDate(s.start))}</time><span>${s.end?`${esc(clock(s.start))} — ${esc(clock(s.end))}`:'En curso'}</span></div>
      <div class="timeline-block"><div class="timeline" role="img" aria-label="${timelineLabel}"></div></div>
      <dl class="outing-glance">
        <div><dt>Primera</dt><dd>${firstDetection}</dd></div>
        <div><dt>Detecciones:</dt><dd>${percentage(detectedPercent)}</dd></div>
      </dl>
      ${reason?'<p class="inline-error">'+esc(reason)+'</p>':''}
    </a>
`;
  return `
    <a class="session-summary session-card-summary" data-sid="${esc(s.id)}" href="${href}" aria-label="${ariaLabel}">
      <div class="detail-title"><h2>${sessionTitle(s)}</h2>${s.source==='wav'||s.mode==='calibration'?'<span class="badge">Prueba</span>':''}<span class="detail-duration">${duration(m.total)}</span></div>
      <p class="detail-subtitle">${clock(s.start,true)}${s.end?' — '+clock(s.end):' · En curso'}${s.config.location?' · '+esc(s.config.location):''}</p>
      <div class="timeline-block">
        <div class="timeline" role="img" aria-label="${timelineLabel}"></div>
      </div>
      <dl class="coverage-glance">
        <div><dt>Primera detección</dt><dd>${firstDetection}</dd></div>
        <div><dt>Del tiempo analizado</dt><dd class="detection-percentages"><span><strong>${percentage(detectedPercent)}</strong> con detecciones</span></dd></div>
      </dl>
      ${reason?'<p class="inline-error">'+esc(reason)+'</p>':''}
    </a>
`;
}
function sessionDetailSummary(data) {
  const {session:s,summary:m}=data;
  const {firstDetection,detectedPercent,quietPercent,percentage,reason}=sessionSummaryMetrics(data);
  const absence=s.mode==='absence';
  const timelineKey=`<div class="timeline-key" aria-label="Clave de colores">${Object.keys(kindNames).map(k=>`<span><i class="legend-dot ${k}" aria-hidden="true"></i>${kindNames[k]}</span>`).join('')}</div>`;
  return `
    <div class="session-summary session-detail-summary${absence?' outing-card absence-detail-summary':''}">
      <div class="detail-title"><h2>${sessionTitle(s)}</h2>${s.source==='wav'||s.mode==='calibration'?'<span class="badge">Prueba</span>':''}<span class="detail-duration">${duration(m.total)}</span></div>
      ${absence?`<div class="outing-date-row"><time datetime="${new Date(s.start*1000).toISOString()}">${esc(sessionDate(s.start))}</time><span>${s.end?`${esc(clock(s.start))} — ${esc(clock(s.end))}`:'En curso'}</span></div>${s.config.location?`<p class="absence-detail-location">${esc(s.config.location)}</p>`:''}${s.config.start_estimated_from_detection?'<p class="timing-note">Inicio estimado por la primera detección; esta salida no se usa para calcular entrenamientos.</p>':''}`:`<p class="detail-subtitle">${clock(s.start,true)}${s.end?' — '+clock(s.end):' · En curso'}${s.config.location?' · '+esc(s.config.location):''}</p>`}
      <div class="timeline-block">
        <div class="timeline" role="img" aria-label="Cobertura de la sesión: ${Object.entries(m.seconds).map(([k,v])=>`${kindNames[k]} ${duration(v)}`).join(', ')}"></div>
        ${absence?'':timelineKey}
      </div>
      ${absence?`<dl class="outing-glance absence-detail-glance">
        <div><dt>Primera</dt><dd>${firstDetection}</dd></div>
        <div><dt>Detecciones:</dt><dd>${percentage(detectedPercent)}</dd></div>
      </dl>
      <p class="absence-detail-context">Del tiempo analizado · ${percentage(quietPercent)} sin detecciones</p>
      ${timelineKey}`:`<dl class="coverage-glance">
        <div><dt>Primera detección</dt><dd>${firstDetection}</dd></div>
        <div><dt>Del tiempo analizado</dt><dd class="detection-percentages"><span><strong>${percentage(detectedPercent)}</strong> con detecciones</span><span><strong>${percentage(quietPercent)}</strong> sin detecciones</span></dd></div>
      </dl>`}
      <details class="coverage-details"><summary><span>Más del resumen</span><span>${Math.round(m.coverage*100)}% analizado</span></summary><div class="summary-legend">${Object.entries(m.seconds).map(([k,v])=>`<div><span class="legend-dot ${k}"></span><span>${kindNames[k]}</span><strong>${duration(v)}</strong></div>`).join('')}</div><p class="summary-facts">${m.reviewed} revisados${m.episodes?' · Más largo: '+duration(m.longest_episode):''}</p><p class="hint">Los porcentajes comparan sólo el tiempo analizado. Sin detecciones no significa calma. El detector no identifica a Nua.</p></details>
      ${reason?'<p class="inline-error">'+esc(reason)+'</p>':''}
    </div>
`;
}
function renderTimeline(container, data) {
  const {session:s,summary:m,intervals}=data;
  const bar=container.querySelector('.timeline');
  if(!bar) return;
  bar.replaceChildren();
  const timelineSeconds=Math.max(m.total,Number.EPSILON);
  intervals.filter(i=>i.kind!=='quiet').forEach(i=>{
    const start=Math.max(0,Math.min(timelineSeconds,i.start-s.start));
    const end=Math.max(start,Math.min(timelineSeconds,i.end-s.start));
    if(end===start) return;
    const el=document.createElement('span');
    el.className=`segment-${i.kind}`;
    el.style.left=`${start/timelineSeconds*100}%`;
    el.style.width=`${(end-start)/timelineSeconds*100}%`;
    el.title=`${kindNames[i.kind]}: ${duration(end-start)}`;
    el.setAttribute('aria-hidden','true');
    bar.append(el);
  });
}
function renderDetail(data) {
  detail=data;
  const {session:s,summary:m,episodes:eps,intervals}=data;
  if(currentView()==='historial') historyOrigin(s);
  const calibration=currentView()==='calibracion';
  const listedEpisodes=calibration?eps.filter(e=>e.review==='pending'):eps;
  const episodeCount=listedEpisodes.length;
  const chronological=[...eps].filter(e=>e.label!=='sample').sort((a,b)=>a.start-b.start);
  const priorityIds=new Set();let lastEnd=-Infinity;
  chronological.forEach(e=>{
    if(e.start-lastEnd>600 && e.review==='pending') priorityIds.add(e.id);
    lastEnd=Math.max(lastEnd,e.end);
  });
  const emptyEpisodes='<div class="empty compact"><p>Sin sonidos detectados en esta sesión.</p><small>Esto no demuestra calma; el detector puede omitir sonidos.</small></div>';
  const orderedEpisodes=[...listedEpisodes].sort(calibration?(a,b)=>Number(priorityIds.has(b.id))-Number(priorityIds.has(a.id)) || a.start-b.start:(a,b)=>b.start-a.start);
  const episodeItems=orderedEpisodes.length?orderedEpisodes.map(e=>{
    const time=s.source==='wav'?'+'+duration(e.start-s.start):clock(e.start);
    return `<article id="episode-${esc(e.id)}" class="episode" tabindex="-1"><div class="episode-head"><h3>${names[e.label]||'Posible vocalización'}</h3>${calibration?quickReviewButton(e):`<time>${time}</time>`}</div>${calibration&&priorityIds.has(e.id)?'<span class="calibration-priority">Revisar primero · inicio de grupo</span>':''}<p class="episode-duration">${calibration?time+' · ':''}${e.label==='sample'?'Muestra de micrófono':`${duration(e.detected_seconds)} con detecciones`}</p><span class="review-badge" hidden>${reviewNames[e.review]}${e.pinned?' · Conservado':''}</span>${e.clips.length?e.clips.map((c,i)=>clipPlayer(c,e,i,!calibration)).join(''):`<p>${e.clip_error?'No se pudo guardar el clip.':s.end?'Sin clip disponible.':'Preparando clip…'}</p>`}${e.clip_error?`<p class="inline-error">${esc(e.clip_error)}</p>`:''}${!calibration&&e.notification?`<p>Aviso: ${esc(notificationText(e.notification))}</p>`:''}${reviewForm(e,{compact:calibration,time})}</article>`;
  }).join(''):emptyEpisodes;
  const episodeSection=`
    <div class="section-title episode-title"><h2>${calibration?'Pendientes de catalogar':'Sonidos de la sesión'}</h2><span class="muted">${episodeCount} ${episodeCount===1?'sonido':'sonidos'}</span></div>
    <div class="episode-list">${calibration&&!episodeCount?'<div class="empty compact"><p>No hay sonidos pendientes de catalogar en esta sesión.</p></div>':episodeItems}</div>`;
  $('#session-detail').tabIndex=-1;
  $('#session-detail').innerHTML=`
    ${calibration?'':sessionDetailSummary(data)}
    ${state?.outing_start_editable && s.mode==='absence' && s.source==='microphone'?`<details class="outing-start-details"><summary>Hora real de salida</summary><form id="outing-start-form"><label>Inicio aproximado de la salida<input name="start" type="datetime-local" value="${localDateTime(s.start)}" max="${localDateTime(s.monitoring_start)}" required></label><p class="hint">El monitoreo comenzó a las ${esc(clock(s.monitoring_start,true))}. El tiempo anterior aparece como «Sin información»; no sabemos si hubo sonidos entonces.</p><button class="button secondary" type="submit">Guardar hora</button><span id="outing-start-result" class="note-saved" role="status"></span></form></details>`:''}
    ${state?.outing_end_editable && s.end && s.mode==='absence' && s.source==='microphone'?`<details class="outing-end-details"><summary>Hora real de regreso</summary><form id="outing-end-form"><label>Fin real de la ausencia<input name="end" type="datetime-local" value="${localDateTime(s.end)}" min="${localDateTime(s.start)}" max="${localDateTime(Math.max(s.end,s.cursor))}" required></label><p class="hint">Primero revisaremos si hay sonidos después de esa hora. Ningún tramo se reasigna sin confirmación.</p><button class="button secondary" type="submit">Revisar cambio</button><div id="outing-end-preview" class="outing-end-preview" role="status" hidden></div></form></details>`:''}
    ${episodeSection}
    <details class="notes-details" ${noteDrafts.has(s.id)?'open':''}><summary>Notas${s.notes?' · 1':''}</summary><form class="notes" id="notes-form"><label for="notes">Lo que observaste<textarea id="notes" maxlength="4000" placeholder="Agrega una observación…">${esc(noteDrafts.has(s.id)?noteDrafts.get(s.id):s.notes)}</textarea></label><button type="submit" class="text-button">Guardar nota</button><span id="notes-result" class="note-saved" role="status">${noteDrafts.has(s.id)?'Sin guardar':''}</span></form></details>
    <details class="session-config"><summary>Opciones de sesión</summary><p class="hint">Micrófono: ${esc(s.config.device)}<br>Umbrales: ${s.config.threshold} / ${s.config.release_threshold} · Separación: ${s.config.gap_seconds} s<br>Quejidos: ${s.config.whimpers?'experimental, activado':'desactivados'} · Avisos: ${s.config.notifications?(s.mode==='training'?'cada episodio durante la práctica':s.config.notification_mode==='summary_30m'?'primero inmediato; después cada 30 min si hay actividad':s.config.notification_mode==='every_episode'?'cada episodio': 'agrupados cada '+(s.config.notification_group_seconds ?? 120)+' s'):'desactivados'}</p><div class="detail-actions"><a href="/api/sessions/${s.id}/export" download>Exportar JSON</a>${s.end?'<button id="delete-session" class="text-button danger-text">Borrar sesión</button>':''}</div></details>`;
  $$('.clip-player').forEach(player=>{
    const audio=player.querySelector('audio');
    const error=player.querySelector('.playback-error');
    const showError=()=>{
      error.textContent='No se pudo cargar el audio. Comprueba la conexión o prueba la versión con contexto.';
      error.hidden=false;
    };
    audio.onerror=showError;
    audio.querySelector('source').onerror=showError;
  });
  $$('[data-clip-context]').forEach(button=>button.onclick=()=>{
    const cid=button.dataset.clipContext;
    const context=!playbackContexts.has(cid);
    if(context) playbackContexts.add(cid); else playbackContexts.delete(cid);
    const audio=document.getElementById(button.getAttribute('aria-controls'));
    const player=audio.closest('.clip-player');
    audio.pause();
    audio.src=`/api/clips/${cid}${context?'?context=true':''}`;
    const label=audio.getAttribute('aria-label').replace(/, con contexto$/, '');
    audio.setAttribute('aria-label',label+(context?', con contexto':''));
    player.querySelector('.playback-error').hidden=true;
    audio.load();
    button.textContent=context?'Escuchar recorte':'Escuchar con contexto';
  });
  $$('[data-quick-review]').forEach(button=>button.onclick=()=>action(button,async()=>{
    const episode=detail?.episodes.find(e=>e.id===button.dataset.quickReview);
    const draft=reviewDrafts.get(button.dataset.quickReview);
    const values={
      review:'nua',
      corrected_label:'',
      note:draft?.note ?? episode?.note ?? '',
      author:draft?.author ?? episode?.author ?? '',
      pinned:draft?.pinned ?? Boolean(episode?.pinned),
    };
    const currentArticle=button.closest('.episode');
    let nextArticle=currentArticle?.nextElementSibling;
    while(nextArticle?.classList.contains('episode') && !nextArticle.querySelector('audio')) nextArticle=nextArticle.nextElementSibling;
    if(!nextArticle?.classList.contains('episode')) nextArticle=null;
    const nextAudio=nextArticle?.querySelector('audio');
    const reviewedSession=selected;
    const label=button.textContent;
    button.textContent='Confirmando…';
    let playbackFailed=false,saveFailed=false;
    if(nextAudio) {
      $$('#session-detail audio').forEach(audio=>audio.pause());
      // Call play inside the tap handler: iPhone Safari can reject it after an awaited request.
      try {
        nextAudio.play().catch(()=>{
          playbackFailed=true;
          if(!saveFailed && nextArticle.isConnected && currentView()==='calibracion') message('Toca reproducir el siguiente sonido para continuar.');
        });
      } catch {
        playbackFailed=true;
      }
    }
    try {
      await api(`/api/episodes/${button.dataset.quickReview}/review`,{method:'PUT',body:JSON.stringify(values)});
    } catch (error) {
      saveFailed=true;
      nextAudio?.pause();
      button.textContent=label;
      button.focus({preventScroll:true});
      throw error;
    }
    reviewDrafts.delete(button.dataset.quickReview);
    detailSignature='';
    if(nextArticle?.isConnected && currentView()==='calibracion' && selected===reviewedSession) {
      currentArticle.remove();
      const remaining=$$('#calibration-detail .episode').length;
      $('#calibration-detail .episode-title .muted').textContent=`${remaining} ${remaining===1?'sonido':'sonidos'}`;
      const cached=sessions.find(session=>session.id===reviewedSession);
      if(cached) cached.summary.reviewed=Math.min(cached.summary.episodes,cached.summary.reviewed+1);
      renderCalibrationSummary();
      await poll();
      message(playbackFailed?'Marcado como Nua. Toca reproducir el siguiente sonido.':'Marcado como Nua. Reproduciendo el siguiente sonido.');
    } else {
      await poll();
      await loadDetail(true);
      message(selected && selected!==reviewedSession?'Marcado como Nua. La siguiente salida está lista; toca reproducir su primer sonido.':'Marcado como Nua. No hay otro clip disponible en esta salida.');
    }
  }));
  renderTimeline($('#session-detail'),data);
  const linkedEpisode=routeState().params.get('episode');
  const episodeTarget=linkedEpisode?document.getElementById(`episode-${linkedEpisode}`):null;
  if(episodeTarget) requestAnimationFrame(()=>{episodeTarget.scrollIntoView({block:'start'});episodeTarget.focus({preventScroll:true});});
  $$('.review-form').forEach(form=>{
    form.oninput=()=>{
      reviewDrafts.set(form.dataset.eid,reviewValues(form));
      form.querySelector('.review-result').textContent=' Sin guardar';
    };
    form.onsubmit=e=>{e.preventDefault();action(form.querySelector('button'),async()=>{
      const values=reviewValues(form);
      await api(`/api/episodes/${form.dataset.eid}/review`,{method:'PUT',body:JSON.stringify(values)});
      const unchanged=JSON.stringify(reviewValues(form))===JSON.stringify(values);
      if(unchanged) reviewDrafts.delete(form.dataset.eid);
      if(unchanged && values.review!=='pending' && currentView()==='calibracion') {
        detailSignature='';
        await poll();
        await loadDetail(true);
        message('Revisión guardada. El sonido sigue disponible en el detalle de la sesión.');
        return;
      }
      form.querySelector('.review-result').textContent=reviewDrafts.has(form.dataset.eid)?' Cambios nuevos sin guardar':' Guardado';
      form.closest('.episode').querySelector('.review-summary').textContent=reviewNames[values.review]+(values.pinned?' · Conservado':'');
      message(values.review==='pending'?'Revisión guardada. El sonido sigue pendiente de catalogar.':'Revisión guardada.');
    });};
  });
  $('#notes').oninput=()=>{noteDrafts.set(s.id,$('#notes').value);$('#notes-result').textContent='Sin guardar';};
  if($('#outing-start-form')) $('#outing-start-form').onsubmit=e=>{e.preventDefault();action($('#outing-start-form button'),async()=>{
    const value=$('#outing-start-form').elements.start.value;
    const start=value===localDateTime(s.start)?s.start:outingTimestamp(value);
    await api(`/api/sessions/${s.id}/start`,{method:'PUT',body:JSON.stringify({start})});
    detailSignature='';listSignature='';
    await poll();
    await loadDetail(true);
    message('Hora de salida guardada. El tramo anterior al monitoreo figura sin información.');
  });};
  if($('#outing-end-form')) $('#outing-end-form').onsubmit=e=>{e.preventDefault();action($('#outing-end-form button[type="submit"]'),async()=>{
    const form=$('#outing-end-form');
    const value=form.elements.end.value;
    const end=value===localDateTime(s.end)?s.end:outingTimestamp(value);
    const preview=await api(`/api/sessions/${s.id}/end/preview`,{method:'POST',body:JSON.stringify({end})});
    const box=$('#outing-end-preview');
    const count=preview.tail_episode_count;
    const plural=count===1?'sonido':'sonidos';
    const next=preview.next_session;
    if(!count) {
      box.innerHTML=`<p>La ausencia quedará en ${duration(end-s.start)}. No hay sonidos después del nuevo regreso.</p><button class="button primary" type="button" data-end-action="exclude">Guardar regreso</button>`;
    } else if(preview.can_move_to_next) {
      box.innerHTML=`<p>Hay <strong>${count} ${plural}</strong> desde las ${esc(clock(preview.first_tail_detection))}. La siguiente ausencia comenzó a las ${esc(clock(next.start))}.</p><label>Segunda salida, si la recuerdas<input name="next_start" type="datetime-local" min="${localDateTime(end)}" max="${localDateTime(preview.first_tail_detection)}"></label><p class="hint">Si lo dejas vacío, usaremos la primera detección como inicio estimado y esa salida no contará para el entrenamiento.</p><div class="outing-end-actions"><button class="button primary" type="button" data-end-action="move_to_next">Pasar a la siguiente ausencia</button><button class="text-button" type="button" data-end-action="exclude">Excluir de las ausencias</button></div>`;
    } else {
      box.innerHTML=`<p>Hay <strong>${count} ${plural}</strong> después del regreso, pero no encontramos una ausencia siguiente cercana. Se conservarán en la base, fuera de los resúmenes.</p><button class="button secondary" type="button" data-end-action="exclude">Guardar y excluir el tramo</button>`;
    }
    box.hidden=false;
    const save=async(button,actionName)=>action(button,async()=>{
      const nextValue=form.elements.next_start?.value;
      const body={end,action:actionName,next_start:nextValue?outingTimestamp(nextValue):null};
      const result=await api(`/api/sessions/${s.id}/end`,{method:'PUT',body:JSON.stringify(body)});
      detailSignature='';listSignature='';
      await poll();
      await loadDetail(true);
      message(actionName==='move_to_next'?`${result.moved_episodes} ${plural} pasaron a la siguiente ausencia. Hora de regreso guardada.`:'Hora de regreso guardada. El tramo posterior quedó fuera de las ausencias.');
    });
    [...box.querySelectorAll('[data-end-action]')].forEach(button=>button.onclick=()=>save(button,button.dataset.endAction));
    box.querySelector('[data-end-action]')?.focus();
  });};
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
  const detailView=currentView();
  if(!selected || !['calibracion','historial'].includes(detailView)) return;
  const sid=selected;
  const data=await api(`/api/sessions/${sid}`);
  if(sid!==selected || currentView()!==detailView) return;
  if(detailView==='historial') historyOrigin(data.session);
  const signature=JSON.stringify([data,state?.outing_start_editable,state?.outing_end_editable]);
  // Do not replace an audio player or an edited form under the user's hands.
  const interacting=(document.activeElement!==$('#session-detail') && $('#session-detail').contains(document.activeElement)) || $$('#session-detail details[open]').length || $$('#session-detail audio').some(x=>!x.paused);
  if(force || (!interacting && signature!==detailSignature)) {renderDetail(data); detailSignature=signature;}
}
async function poll() {
  if(busy) return; busy=true;
  try {
    const [next,list,reference]=await Promise.all([api('/api/status'),api('/api/sessions?cards=true'),api('/api/training')]);
    trainingHistory=reference;
    state=next; sessions=list;timezone=next.timezone; online=true;lastSuccess=Date.now();statusReceivedAt=Date.now();
    if(next.active && next.active.id!==lastActive && !['historial','calibracion'].includes(currentView())) {
      selected=next.active.id;detailSignature='';
    }
    lastActive=next.active?.id||null;
    renderState();renderSessions();renderCalibrationSummary();
    if(selected && ['calibracion','historial'].includes(currentView())) await loadDetail();
  } catch(e) {online=false;renderState();renderTraining(); if(!state) {$('#state-title').textContent='Sin conexión';$('#monitor-title').textContent='Sin conexión';$('#monitor-mode').textContent='CONEXIÓN PERDIDA';$('#monitor-status').dataset.state='offline';$('#state-reason').textContent=e.message;$('#app-status').classList.add('offline');$('#state-dot').className='state-dot offline';announceConnection(true);$('#start').disabled=true;}}
  finally {busy=false;}
}
async function diagnostics() {
  const d=await api('/api/diagnostics');
  $('#microphone-list').textContent=d.devices.length?d.devices.map(x=>`${x.name} · ${x.card}`).join(' / '):'Todavía no hay un micrófono de entrada conectado.';
  const values=[['Modelo de audio',d.model_ready?'YAMNet listo':'No disponible'],['Micrófono',d.devices.length?`${d.devices.length} disponible(s)`:'Pendiente de conectar'],['Último nivel',d.rms_db===null?'Sin muestra':`${d.rms_db} dBFS`],['Muestras saturadas',`${d.clipping_percent}%`],['Tiempo de análisis',d.inference_ms===null?'Sin medir':`${d.inference_ms} ms / bloque`],['Bloques descartados',d.dropped_blocks],['Espacio libre',`${Math.round(d.disk_free_mb/1024)} GB`],['Clips guardados',`${d.clip_mb} MB`],['Temperatura',d.temperature_c===null?'No disponible':`${d.temperature_c.toFixed(1)} °C`],['Cola de análisis',`${d.queue_size} / 4 bloques`],['Captura',d.active?.status==='active'?d.capture_error||'En curso':'Apagada'],['Privacidad','Procesamiento local']];
  $('#diagnostic-grid').innerHTML=values.map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('');
  $('#diagnostic-warning').textContent=d.model_error || d.capture_error || (d.digital_zero_seconds>30?(d.last_source==='wav'?'La última prueba WAV contiene silencio digital; no es una medición del micrófono.':'Hay silencio digital prolongado. Comprueba el micrófono; esto por sí solo no confirma una avería.'):(d.last_source==='wav'?'Las últimas mediciones corresponden a un archivo WAV de prueba, no al micrófono.':d.last_analysis?'Las últimas mediciones corresponden a la captura del micrófono.':'Todavía no hay mediciones de audio.'));
}
function isIOS() {
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform==='MacIntel' && navigator.maxTouchPoints>1);
}
function isStandalone() {
  return window.matchMedia('(display-mode: standalone)').matches || navigator.standalone===true;
}
function applicationKey(value) {
  const padding='='.repeat((4-value.length%4)%4);
  const raw=atob((value+padding).replace(/-/g,'+').replace(/_/g,'/'));
  return Uint8Array.from(raw,c=>c.charCodeAt(0));
}
function subscriptionUsesKey(subscription,value) {
  const actual=subscription.options?.applicationServerKey;
  if(!actual) return true;
  const left=new Uint8Array(actual),right=applicationKey(value);
  return left.length===right.length && left.every((byte,index)=>byte===right[index]);
}
let serviceWorkerPromise=null;
function serviceWorker() {
  if(!serviceWorkerPromise) serviceWorkerPromise=navigator.serviceWorker.register('/service-worker.js',{scope:'/'}).then(()=>navigator.serviceWorker.ready);
  return serviceWorkerPromise;
}
async function refreshPushStatus() {
  const server=await api('/api/push/status');
  const status=$('#push-status'),help=$('#push-help'),enable=$('#enable-push'),disable=$('#disable-push'),test=$('#test-push');
  const notifications=$('#settings-form').elements.notifications;
  enable.hidden=disable.hidden=test.hidden=true;
  notifications.disabled=!server.configured;
  pushSubscription=null;
  const registered=server.subscriptions===1?'1 dispositivo registrado':`${server.subscriptions} dispositivos registrados`;
  if(!server.available) {
    status.textContent='Web Push no está disponible en la Raspberry.';
    help.textContent='Revisa el almacenamiento persistente y reinicia el servicio.';
    return;
  }
  if(!window.isSecureContext) {
    status.textContent='Este navegador no puede activar avisos desde una conexión HTTP.';
    help.textContent='Abre Nua mediante su dirección HTTPS privada de Tailscale.';
    return;
  }
  if(!isIOS()) {
    status.textContent='Los avisos de Nua se activan desde un iPhone.';
    help.textContent='Abre esta misma dirección HTTPS en el iPhone, añade Nua a la pantalla de inicio y actívalos allí.';
    return;
  }
  if(isIOS() && !isStandalone()) {
    status.textContent='Añade Nua a la pantalla de inicio para recibir avisos en este iPhone.';
    help.textContent=`En Safari, toca Compartir → Añadir a pantalla de inicio y abre Nua desde su icono. ${registered}.`;
    return;
  }
  if(!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    status.textContent='Este navegador no ofrece Web Push.';
    help.textContent='En iPhone se necesita iOS 16.4 o posterior y abrir Nua desde la pantalla de inicio.';
    return;
  }
  let registration;
  try { registration=await serviceWorker(); }
  catch {
    status.textContent='No se pudo preparar Nua para recibir avisos.';
    help.textContent='Recarga la aplicación desde su dirección HTTPS e inténtalo otra vez.';
    return;
  }
  let subscription=await registration.pushManager.getSubscription();
  if(subscription && !subscriptionUsesKey(subscription,server.public_key)) {
    await api('/api/push/subscriptions',{method:'DELETE',body:JSON.stringify({endpoint:subscription.endpoint})}).catch(()=>{});
    await subscription.unsubscribe();
    subscription=null;
  }
  if(subscription) {
    const updated=await api('/api/push/subscriptions',{method:'POST',body:JSON.stringify(subscription.toJSON())});
    pushSubscription=subscription;
    const currentRegistered=updated.subscriptions===1?'1 dispositivo registrado':`${updated.subscriptions} dispositivos registrados`;
    status.textContent=`Este dispositivo recibirá avisos de Nua. ${currentRegistered}.`;
    help.textContent='Envía una prueba y comprueba que aparezca con la pantalla bloqueada.';
    disable.hidden=test.hidden=false;
    notifications.disabled=false;
    return;
  }
  if(Notification.permission==='denied') {
    status.textContent='Los avisos están bloqueados en este dispositivo.';
    help.textContent=isIOS()?'Abre Ajustes del iPhone → Notificaciones → Nua y permite las notificaciones.':'Permite las notificaciones de Nua en los ajustes de este navegador.';
    return;
  }
  status.textContent='Este dispositivo todavía no recibe avisos de Nua.';
  help.textContent=`La autorización pertenece sólo a este dispositivo. ${registered}.`;
  enable.hidden=false;
}
async function loadSettings() {
  const [cfg,dev]=await Promise.all([api('/api/settings'),api('/api/devices')]);
  const select=$('#device');select.innerHTML='<option value="auto">Automático</option>'+dev.devices.map(d=>`<option value="${esc(d.id)}">${esc(d.name)} (${esc(d.card)})</option>`).join('');
  if(cfg.device!=='auto' && !dev.devices.some(d=>d.id===cfg.device)) select.insertAdjacentHTML('beforeend',`<option value="${esc(cfg.device)}">${esc(cfg.device)} · desconectado</option>`);
  const form=$('#settings-form');
  Object.entries(cfg).forEach(([k,v])=>{const input=form.elements.namedItem(k);if(input) {if(input.type==='checkbox')input.checked=v;else input.value=v;}});
  await refreshPushStatus();
  $('#save-settings').disabled=!!state?.active;
  $('#settings-result').textContent=state?.active?'Termina la sesión para modificar los ajustes.':'';
}
$('#calibration-session').onchange=()=>{selected=$('#calibration-session').value;detailSignature='';$('#session-detail').innerHTML='<p class="muted" role="status">Cargando sonidos…</p>';loadDetail(true).catch(e=>message(e.message,true));};
$('#settings-form').onsubmit=e=>{e.preventDefault();action($('#save-settings'),async()=>{
  const form=$('#settings-form'),body={};
  [...form.elements].filter(x=>x.name).forEach(x=>body[x.name]=x.type==='checkbox'?x.checked:x.type==='number'?Number(x.value):x.value);
  if(form.elements.notifications.disabled) body.notifications=false;
  const result=await api('/api/settings',{method:'PUT',body:JSON.stringify(body)});
  $('#settings-result').textContent='Guardados';
  form.elements.calibrated.checked=result.calibrated;form.elements.notifications.checked=result.notifications;
  message(body.calibrated&&!result.calibrated?'Ajustes guardados. El cambio de captura requiere volver a validar el detector.':'Ajustes guardados.');
});};
$('#camera-toggle').onclick=()=>setCameraOpen(true);
$('#camera-close').onclick=()=>setCameraOpen(false,true);
$('#start').onclick=()=>action($('#start'),async()=>{await api('/api/sessions',{method:'POST',body:JSON.stringify({mode:'absence'})});await poll();});
$$('#training-proposals [data-training-choice]').forEach(button=>button.onclick=()=>{
  const proposal=trainingHistory?.recommendations;
  const kind=button.dataset.trainingChoice;
  const seconds=kind==='easy'?proposal?.easy_seconds:kind==='repeat'?proposal?.repeat_seconds:proposal?.next_seconds;
  if(!seconds || (kind==='next'&&!proposal?.next_enabled)) return;
  $('#training-seconds').value=seconds;trainingEdited=true;renderTraining();
});
$('#training-seconds').oninput=()=>{trainingEdited=true;renderTraining();};
$('#training-form').onsubmit=e=>{e.preventDefault();action($('#training-start'),async()=>{
  await api('/api/sessions',{method:'POST',body:JSON.stringify({mode:'training',training_seconds:Number($('#training-seconds').value)})});
  trainingEdited=false;await poll();
});};
$('#training-finish').onclick=()=>action($('#training-finish'),async()=>{
  await api('/api/session/finish',{method:'POST'});trainingEdited=false;trainingSignature='';await poll();
  message('Práctica terminada. Cuenta cómo estuvo Nua para preparar la siguiente salida.');
});
$$('#training-feedback [data-training-feedback]').forEach(button=>button.onclick=()=>action(button,async()=>{
  const sid=trainingHistory?.recommendations?.latest_session_id;
  if(!sid) return;
  trainingHistory=await api(`/api/training/${encodeURIComponent(sid)}/feedback`,{
    method:'PUT',body:JSON.stringify({state:button.dataset.trainingFeedback})
  });
  trainingSignature='';trainingEdited=false;renderTraining();
  message('Observación guardada. La próxima propuesta está actualizada.');
}));
$('#finish').onclick=()=>action($('#finish'),async()=>{const result=await api('/api/session/finish',{method:'POST'});selected=result.id;await poll();await loadDetail(true);message('Sesión terminada. El resumen está listo.');});
$('#pause').onclick=()=>action($('#pause'),async()=>{await api(`/api/session/${state.active.status==='paused'?'resume':'pause'}`,{method:'POST'});await poll();});
for(const back of [$('#back-history'),$('#secondary-back')]) back.onclick=()=>{if(currentView()==='historial') historyReturnFocus={view:back.hash.slice(1),id:selected};};
$('#settings-form').addEventListener('invalid',e=>{const group=e.target.closest('details');if(group) group.open=true;},true);
$('#refresh').onclick=()=>action($('#refresh'),poll);
$('#scan').onclick=()=>action($('#scan'),diagnostics);
$('#diagnose').onclick=()=>action($('#diagnose'),diagnostics);
async function beginTest(path,options) {
  const s=await api(path,options);selected=s.id;detailSignature='';
  location.hash=`historial?session=${encodeURIComponent(s.id)}`;await poll();
}
$('#calibrate').onclick=()=>action($('#calibrate'),async()=>{await beginTest('/api/sessions',{method:'POST',body:JSON.stringify({mode:'calibration'})});message('Prueba de 20 segundos iniciada. El clip estará en esta sesión al terminar.');});
$('#synthetic').onclick=()=>action($('#synthetic'),async()=>{await beginTest('/api/test/synthetic',{method:'POST'});message('Prueba de silencio digital iniciada. No es una grabación de Nua.');});
$('#upload-form').onsubmit=e=>{e.preventDefault();action($('#upload'),async()=>{
  const file=$('#wav-file').files[0];if(!file)return;
  if(file.size>40*1024*1024)throw Error('Selecciona un WAV de menos de 40 MB.');
  $('#upload').textContent='Cargando y preparando…';
  try {await beginTest('/api/test/wav',{method:'POST',body:file,headers:{'Content-Type':'audio/wav','X-Audio-Name':encodeURIComponent(file.name)},long:true});message('Archivo recibido. El análisis se ejecuta en la Raspberry.');}finally{$('#upload').textContent='Analizar archivo';}
});};
$('#enable-push').onclick=()=>action($('#enable-push'),async()=>{
  try {
    const registration=await serviceWorker();
    pushSubscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:applicationKey((await api('/api/push/status')).public_key)});
    await api('/api/push/subscriptions',{method:'POST',body:JSON.stringify(pushSubscription.toJSON())});
    await refreshPushStatus();
    message('Avisos activados en este dispositivo. Envía una prueba para comprobarlos.');
  } catch(error) {
    if(error.name==='NotAllowedError') throw Error('No se concedió permiso. Revisa las notificaciones de Nua en Ajustes del iPhone.');
    throw error;
  }
});
$('#disable-push').onclick=()=>action($('#disable-push'),async()=>{
  const subscription=pushSubscription || await (await serviceWorker()).pushManager.getSubscription();
  if(subscription) {
    await api('/api/push/subscriptions',{method:'DELETE',body:JSON.stringify({endpoint:subscription.endpoint})});
    await subscription.unsubscribe();
  }
  await refreshPushStatus();
  message('Avisos desactivados en este dispositivo.');
});
$('#test-push').onclick=()=>action($('#test-push'),async()=>{const r=await api('/api/notifications/test',{method:'POST'});message(r.message);});
window.addEventListener('beforeunload',e=>{if(noteDrafts.size||reviewDrafts.size){e.preventDefault();e.returnValue='';}});
window.addEventListener('hashchange',view);
document.addEventListener('visibilitychange',()=>{if(document.hidden)setCameraOpen(false);else poll();});
window.addEventListener('online',poll);
window.addEventListener('offline',()=>{online=false;renderState();});
if('serviceWorker' in navigator && window.isSecureContext) serviceWorker().catch(()=>{});
view();poll();setInterval(poll,3000);setInterval(renderState,1000);
