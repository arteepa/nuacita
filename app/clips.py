"""Non-destructive edge trimming for playback, independent of detection."""
import functools
import logging
import shutil
import threading
import wave

import numpy as np

LOG = logging.getLogger('nua.clips')
# Serialize cache creation with retention/deletion, never with live inference.
CLIP_LOCK = threading.RLock()
MIN_FREE_BYTES = 128 * 1024**2


def trimmed_path(original):
    return original.with_name(original.stem + '.trim-v1.wav')


def clip_paths(original):
    return original, trimmed_path(original)


def trim_bounds(pcm, rate):
    """Return sample bounds; preserve all internal pauses and quiet foreground.

    Estimate the background from the quietest fifth of 20 ms windows. A 6 dB
    rise anchors activity; a 3 dB rise includes its quieter edges. Thresholds
    depend on the background, not the loudest bark, so a nearby loud sound
    does not mask a soft whimper. Ambiguous/continuous audio stays intact.
    """
    samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32)
    count = len(samples)
    window = max(1, round(rate * .02))
    if count < window:
        return 0, count
    # Do not pad the last frame with silence: it would bias the noise floor.
    starts = np.arange(0, count, window)
    lengths = np.minimum(window, count - starts)
    energy = np.sqrt(np.add.reduceat(samples * samples, starts) / lengths)
    noise = float(np.percentile(energy, 20))
    strong = energy >= max(3.0, noise * 2.0)
    weak = energy >= max(2.0, noise * 1.4)
    edges = np.diff(np.r_[False, weak, False].astype(np.int8))
    regions = [(a, b) for a, b in zip(np.flatnonzero(edges == 1),
                                     np.flatnonzero(edges == -1))
               if np.any(strong[a:b])]
    if not regions:
        return 0, count
    first = max(0, int(regions[0][0] * window) - round(rate * .2))
    last = min(count, int(regions[-1][1] * window) + round(rate * .4))
    return first, last


@functools.lru_cache(maxsize=256)
def _file_bounds(path, modified, size):
    # The fingerprint invalidates results if a source is replaced. Cache only
    # small bounds, never PCM. Shipped clips are mono PCM16, at most ~61 s.
    with wave.open(str(path), 'rb') as source:
        params = source.getparams()
        if (params.nchannels != 1 or params.sampwidth != 2 or
                params.comptype != 'NONE' or params.nframes > params.framerate * 61):
            return 0, params.nframes
        return trim_bounds(source.readframes(params.nframes), params.framerate)


def playback_path(original):
    """Lazily cache a cropped WAV, including for clips recorded before upgrade.

    Originals remain immutable. No contrast, unsupported audio, low disk or a
    failed cache write falls back to the original rather than losing a clip.
    Caller holds CLIP_LOCK through its availability check and this call.
    """
    target = trimmed_path(original)
    part = target.with_suffix('.wav.part')
    try:
        stat = original.stat()
        if target.exists() and target.stat().st_mtime_ns >= stat.st_mtime_ns:
            return target
        first, last = _file_bounds(original, stat.st_mtime_ns, stat.st_size)
        with wave.open(str(original), 'rb') as source:
            if first == 0 and last == source.getnframes():
                return original
            required = (last - first) * source.getsampwidth() + 44
            if shutil.disk_usage(original.parent).free < MIN_FREE_BYTES + required:
                return original
            source.setpos(first)
            with wave.open(str(part), 'wb') as output:
                output.setparams(source.getparams())
                output.writeframes(source.readframes(last - first))
        part.replace(target)
        return target
    except (OSError, EOFError, wave.Error, ValueError):
        LOG.warning('No se pudo preparar el recorte de %s; se ofrece el original.', original.name)
        return original
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            LOG.warning('No se pudo limpiar el recorte temporal de %s.', original.name)
