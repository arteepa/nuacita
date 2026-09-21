"""Observable history for short separation practices, never a clinical threshold."""
import math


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
        if session['finish_reason'] != 'manual' or any(
                session['config'].get(k) != config.get(k) for k in COMPARABLE):
            excluded += 1
            continue
        episodes = store.rows("""SELECT * FROM episodes WHERE session_id=?
            AND review != 'other' ORDER BY start""", (session['id'],))
        sounds = [e for e in episodes if (e['corrected_label'] or e['label']) in VOCALIZATIONS]
        # An earlier sound of uncertain identity cannot establish a later first bark.
        first_bark = next((e for e in sounds if (e['corrected_label'] or e['label']) == 'bark'), None)
        if any(e['review'] == 'uncertain' and (not first_bark or e['start'] <= first_bark['start']) for e in sounds):
            excluded += 1
            continue
        sounds = [e for e in sounds if e['review'] != 'uncertain']
        bark = next((e for e in sounds if (e['corrected_label'] or e['label']) == 'bark'), None)
        until = bark['start'] if bark else session['end']
        gaps = [i for i in store.intervals(session['id'])
                if i['start'] < until and i['kind'] in ('unknown', 'paused')]
        # Allow only the sub-second microphone startup, not gaps during the outing.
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
    # A transparent conservative planning margin, not a validated treatment rule.
    suggested = min(3600, math.floor(.8 * earliest)) if earliest is not None else 10
    return dict(average_seconds=average, sample_count=len(samples),
                confirmed_count=sum(s['confirmed'] for s in samples),
                without_bark=without_bark, excluded_count=excluded,
                considered_count=len(sessions), earliest_sound_seconds=earliest,
                suggested_seconds=suggested, samples=samples)


def plan(store, requested=None):
    reference = history(store)
    suggested = reference['suggested_seconds']
    if suggested < 1:
        raise ValueError('Hubo vocalización inmediata. Practica primero los preparativos sin salir y revisa ese episodio.')
    target = suggested if requested is None else requested
    if not 1 <= target <= suggested:
        raise ValueError(f'Elige una práctica de 1 a {suggested} segundos; puedes volver antes.')
    return dict(target_seconds=target, reference=reference)


def active_status(store, session):
    if not session or session['mode'] != 'training':
        return None
    sound = store.one("""SELECT id,start,label,corrected_label FROM episodes WHERE session_id=?
        AND review NOT IN ('other','uncertain')
        AND COALESCE(NULLIF(corrected_label,''),label) IN ('bark','howl','whimper')
        ORDER BY start LIMIT 1""", (session['id'],))
    return dict(session_id=session['id'], first_sound=sound,
                target_seconds=session['config'].get('training_plan', {}).get('target_seconds'))
