"""Whisper → transcript dict with word timestamps. faster-whisper everywhere, mlx-whisper on Apple Silicon."""
import wave

import numpy as np

from . import hw

MLX_REPOS = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
}


def transcribe(audio, duration, model="large-v3-turbo", language=None, on_frac=None, force_cpu=False):
    """language: 'id' | 'su' | 'en' | None (auto). Returns
    {lang, model, duration, segments: [{start, end, text, words: [{w, start, end, p}]}]}"""
    backend, device, compute = hw.whisper_backend(force_cpu)
    audio = load_wav(audio)
    if backend == "mlx":
        segs, lang = _mlx(audio, model, language)
    else:
        try:
            segs, lang = _fw(audio, duration, model, language, device, compute, on_frac)
        except RuntimeError:  # GPU too old for CTranslate2's CUDA build (e.g. GTX 750 Ti) or out of VRAM
            if device != "cuda":
                raise
            device = "cpu"
            segs, lang = _fw(audio, duration, model, language, device, "int8", on_frac)
    return {"lang": lang, "model": model, "backend": f"{backend}/{device}", "duration": duration, "segments": segs}


def load_wav(path):
    """16 kHz mono s16 wav (from media.extract_audio) → float32 array. Avoids faster-whisper's PyAV loader."""
    with wave.open(str(path)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, "expected 16k mono s16"
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def _fw(audio, duration, model, language, device, compute, on_frac):
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device=device, compute_type=compute)
    it, info = m.transcribe(audio, language=language, word_timestamps=True, vad_filter=True,
                            condition_on_previous_text=False)  # avoids repetition loops on long podcasts
    segs = []
    for s in it:
        segs.append({"start": s.start, "end": s.end, "text": s.text.strip(),
                     "words": [{"w": w.word.strip(), "start": w.start, "end": w.end, "p": round(w.probability, 3)}
                               for w in (s.words or [])]})
        if on_frac:
            on_frac(s.end / duration)
    return segs, info.language


def _mlx(audio, model, language):
    import mlx_whisper
    # shortcut: no progress and no separate VAD on Mac; upgrade if hallucinations on silence/music show up
    r = mlx_whisper.transcribe(audio, path_or_hf_repo=MLX_REPOS[model], language=language,
                               word_timestamps=True, condition_on_previous_text=False,
                               hallucination_silence_threshold=2.0)
    segs = [{"start": s["start"], "end": s["end"], "text": s["text"].strip(),
             "words": [{"w": w["word"].strip(), "start": w["start"], "end": w["end"], "p": round(w["probability"], 3)}
                       for w in s.get("words", [])]} for s in r["segments"]]
    return segs, r.get("language", language)
