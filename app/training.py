"""Observable history and gradual proposals for short separation practices."""
import math
import time


COMPARABLE = ('device', 'location', 'threshold', 'release_threshold', 'whimpers')
VOCALIZATIONS = ('bark', 'howl', 'whimper')


def history(store):
    config = store.config()
    sessions = store.rows("""SELECT id FROM sessions WHERE source='microphone'
        AND mode IN ('absence','training') AND end IS NOT NULL
        ORDER BY start DESC LIMIT 20""")
    samples, earlier_sounds = [], []
    excluded = without_bark = 0
    for row in sessions:
        session = store.session(row['id'])
        if session['finish_reason'] != 'manual' or session['config'].get('start_estimated_from_detection') or any(
                session['config'].get(k) != config.get(k) for k in COMPARABLE):
            excluded += 1
            continue
        episodes = store.rows("""SELECT * FROM episodes WHERE session_id=?
            AND start>=? AND start<? AND review != 'other' ORDER BY start""",
            (session['id'], session['start'], session['end']))
        sounds = [e for e in episodes if (e['corrected_label'] or e['label']) in VOCALIZATIONS]
        first_bark = next((e for e in sounds if (e['corrected_label'] or e['label']) == 'bark'), None)
        if any(e['review'] == 'uncertain' and (not first_bark or e['start'] <= first_bark['start']) for e in sounds):
            excluded += 1
            continue
        sounds = [e for e in sounds if e['review'] != 'uncertain']
        bark = next((e for e in sounds if (e['corrected_label'] or e['label']) == 'bark'), None)
        until = bark['start'] if bark else session['end']
        gaps = [i for i in store.intervals(session['id'])
                if i['start'] < until and i['kind'] in ('unknown', 'paused')]
        if any(i['kind'] == 'paused' or i['start'] > session['start'] + .001 or
               i['end'] - i['start'] > 1 for i in gaps):
            excluded += 1
            continue
        if sounds:
            earlier_sounds.append(max(0, sounds[0]['start'] - session['start']))
        if not bark:
            without_bark += 1
            continue
        samples.append(dict(session_id=session['id'], start=session['start'], mode=session['mode'],
                            seconds=max(0, bark['start'] - session['start']),
                            confirmed=bark['review'] == 'nua'))
    average = sum(s['seconds'] for s in samples) / len(samples) if samples else None
    earliest = min(earlier_sounds, default=None)
    suggested = min(3600, math.floor(.8 * earliest)) if earliest is not None else 10
    return dict(average_seconds=average, sample_count=len(samples),
                confirmed_count=sum(s['confirmed'] for s in samples),
                without_bark=without_bark, excluded_count=excluded,
                considered_count=len(sessions), earliest_sound_seconds=earliest,
                suggested_seconds=suggested, samples=samples)


def _step(seconds):
    # Product heuristic, not a clinical threshold.
    return max(1, min(30, math.floor(seconds * .1 + .5)))


def _outcome(store, session, feedback):
    if not feedback:
        return 'unobserved'
    if feedback['state'] == 'distress':
        return 'distress'
    if feedback['state'] != 'calm' or session['finish_reason'] != 'manual':
        return 'unobserved'
    target = session['config'].get('training_plan', {}).get('target_seconds')
    if not target or session['end'] - session['start'] + .5 < target:
        return 'unobserved'
    until = session['end']
    gaps = [i for i in store.intervals(session['id'])
            if i['start'] < until and i['kind'] in ('unknown', 'paused')]
    if any(i['kind'] == 'paused' or i['start'] > session['start'] + .001 or
           i['end'] - i['start'] > 1 for i in gaps):
        return 'unobserved'
    episodes = store.rows("""SELECT review,label,corrected_label FROM episodes
        WHERE session_id=? AND start<? ORDER BY start""", (session['id'], until))
    for episode in episodes:
        label = episode['corrected_label'] or episode['label']
        if label in VOCALIZATIONS and episode['review'] != 'other':
            return 'unobserved'
    return 'calm'


def recommendations(store, reference=None):
    reference = history(store) if reference is None else reference
    rows = store.rows("""SELECT id FROM sessions WHERE source='microphone'
        AND mode='training' AND end IS NOT NULL ORDER BY start""")
    config = store.config()
    sessions = [store.session(row['id']) for row in rows]
    sessions = [s for s in sessions if all(s['config'].get(k) == config.get(k) for k in COMPARABLE)]
    anchor = (sessions[0]['config'].get('training_plan', {}).get('baseline_seconds')
              or sessions[0]['config'].get('training_plan', {}).get('reference', {}).get('suggested_seconds')
              if sessions else None)
    baseline = reference['suggested_seconds'] if reference['sample_count'] or anchor is None else anchor
    level, streak = baseline, 0
    last_outcome = 'none'
    latest_feedback = None
    for session in sessions:
        feedback = store.one('SELECT state FROM training_feedback WHERE session_id=?', (session['id'],))
        outcome = _outcome(store, session, feedback)
        target = session['config'].get('training_plan', {}).get('target_seconds') or 0
        if outcome == 'distress':
            sounds = store.rows("""SELECT start FROM episodes WHERE session_id=? AND review='nua'
                AND COALESCE(NULLIF(corrected_label,''),label) IN ('bark','howl','whimper')
                ORDER BY start LIMIT 1""", (session['id'],))
            if sounds:
                onset = max(1, sounds[0]['start'] - session['start'])
                shorter = math.floor(.8 * onset)
            else:
                # The owner saw distress but its onset is unknown: avoid treating
                # the planned return time as evidence of when discomfort began.
                shorter = math.floor(.5 * min(target, session['end'] - session['start']))
            level = max(1, min(level, shorter))
            streak = 0
        elif outcome == 'calm' and target >= level:
            if target > level:
                level, streak = target, 1
            else:
                streak += 1
        elif outcome == 'unobserved' and target >= level:
            streak = 0
        last_outcome = outcome
        latest_feedback = feedback['state'] if feedback else None
    if anchor is not None and reference['sample_count'] and baseline < anchor:
        level, streak = min(level, baseline), 0
    latest = sessions[-1] if sessions else None
    needs_feedback = bool(latest and latest_feedback is None)
    if baseline < 1:
        level, streak = 0, 0
    next_seconds = min(3600, level + _step(level)) if level else 0
    can_advance = streak >= 2 and not needs_feedback and level < 3600
    recommended = next_seconds if can_advance else level
    if needs_feedback:
        reason = 'Cuenta cómo estuvo Nua en la última práctica para decidir el siguiente paso.'
    elif last_outcome == 'distress':
        reason = 'Observaste inquietud: volvemos a una duración más fácil.'
    elif last_outcome == 'unobserved':
        reason = 'Falta una práctica observada y completa: mantenemos la duración.'
    elif can_advance:
        reason = 'Dos prácticas tranquilas a este nivel: probemos un aumento pequeño.'
    elif sessions:
        reason = 'Repite este tiempo hasta completar dos prácticas tranquilas.'
    else:
        reason = 'Punto de partida orientativo; observa también la cámara.'
    return dict(easy_seconds=max(1, math.floor(.75 * level)) if level else 0,
                repeat_seconds=level, next_seconds=next_seconds,
                next_enabled=can_advance, recommended_seconds=recommended,
                max_seconds=recommended, calm_count=min(streak, 2),
                reason=reason, latest_session_id=latest['id'] if latest else None,
                latest_feedback=latest_feedback, latest_outcome=last_outcome)


def overview(store):
    reference = history(store)
    return reference | dict(recommendations=recommendations(store, reference))


def plan(store, requested=None):
    reference = overview(store)
    proposal = reference['recommendations']
    maximum = proposal['max_seconds']
    if maximum < 1:
        raise ValueError('Hubo vocalización inmediata. Practica primero los preparativos sin salir y revisa ese episodio.')
    target = proposal['recommended_seconds'] if requested is None else requested
    if not 1 <= target <= maximum:
        raise ValueError(f'Elige una práctica de 1 a {maximum} segundos; puedes volver antes.')
    return dict(target_seconds=target, baseline_seconds=reference['suggested_seconds'],
                reference=reference)


def save_feedback(store, session_id, state):
    session = store.session(session_id)
    if not session:
        raise LookupError('Práctica no encontrada.')
    if session['mode'] != 'training' or session['end'] is None:
        raise ValueError('La respuesta corresponde a una práctica terminada.')
    with store.tx() as db:
        db.execute("""INSERT INTO training_feedback(session_id,state,recorded_at)
            VALUES (?,?,?) ON CONFLICT(session_id) DO UPDATE SET
            state=excluded.state,recorded_at=excluded.recorded_at""",
            (session_id, state, time.time()))
    return overview(store)


def active_status(store, session):
    if not session or session['mode'] != 'training':
        return None
    sound = store.one("""SELECT id,start,label,corrected_label FROM episodes WHERE session_id=?
        AND review NOT IN ('other','uncertain')
        AND COALESCE(NULLIF(corrected_label,''),label) IN ('bark','howl','whimper')
        ORDER BY start LIMIT 1""", (session['id'],))
    return dict(session_id=session['id'], first_sound=sound,
                target_seconds=session['config'].get('training_plan', {}).get('target_seconds'))
