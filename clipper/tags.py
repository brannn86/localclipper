"""Sound tags ([laughter], [applause], [music]) with YAMNet (AudioSet, 521 classes) on onnxruntime, CPU only."""
import hashlib
import io
import urllib.request
import zipfile

import numpy as np

MODEL_URL = ("https://qaihub-public-assets.s3.us-west-2.amazonaws.com/qai-hub-models/models/yamnet/releases/"
             "v0.69.0/yamnet-onnx-float.zip")  # Qualcomm AI Hub export, MIT
MODEL_SHA = "c474976813fb7bd2ae433ba954c72804a2455fbbac91efdb73db9ea9a1cbc872"

# tag → AudioSet class names that count for it
TAGS = {
    "laughter": ["Laughter", "Baby laughter", "Giggle", "Snicker", "Belly laugh", "Chuckle, chortle"],
    "applause": ["Applause", "Clapping", "Cheering"],
    "music": ["Music"],
}
# laughter over speech scores low (0.1-0.3) but is real: tuned on an Indonesian podcast against "ketawa" in the transcript
THRESHOLD = {"laughter": 0.15, "applause": 0.3, "music": 0.5}
MIN_TAG = {"laughter": 0.9, "applause": 0.9, "music": 3.0}  # seconds; short music blips under speech are noise
MERGE_GAP = 1.0   # detections of the same tag closer than this become one


def model_dir():
    from .pipeline import ROOT  # late import: pipeline imports this module
    d = ROOT / "models" / "yamnet"
    if not (d / "yamnet_onnx" / "yamnet.onnx").exists():
        data = urllib.request.urlopen(MODEL_URL, timeout=120).read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA:
            raise RuntimeError("Sound tag model download is corrupted (checksum mismatch)")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in ("yamnet_onnx/yamnet.onnx", "yamnet_onnx/yamnet.data", "labels.txt"):
                out = d / name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(f"yamnet-onnx-float/{name}"))
    return d


def _mel_matrix(n_fft=512, sr=16000, n_mels=64, lo=125.0, hi=7500.0):
    """Same as tf.signal.linear_to_mel_weight_matrix (HTK mel, DC bin zeroed), which YAMNet was trained with."""
    mel = lambda f: 1127.0 * np.log1p(f / 700.0)
    freqs = mel(np.linspace(0, sr / 2, n_fft // 2 + 1)[1:])
    edges = np.linspace(mel(lo), mel(hi), n_mels + 2)
    l, c, u = edges[:-2], edges[1:-1], edges[2:]
    w = np.maximum(0, np.minimum((freqs[:, None] - l) / (c - l), (u - freqs[:, None]) / (u - c)))
    return np.vstack([np.zeros((1, n_mels)), w]).astype(np.float32)


def log_mel(audio):
    """16 kHz float audio → (frames, 64) log-mel, 25 ms window, 10 ms hop (YAMNet's features)."""
    win, hop, n_fft = 400, 160, 512
    if len(audio) < win:
        return np.zeros((0, 64), np.float32)
    n = 1 + (len(audio) - win) // hop
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(win) / win)).astype(np.float32)  # periodic Hann
    mel_w, out = _mel_matrix(), []
    for i in range(0, n, 6000):  # 60 s chunks keep memory flat on long podcasts
        idx = np.arange(i, min(n, i + 6000))[:, None] * hop + np.arange(win)
        spec = np.abs(np.fft.rfft(audio[idx] * window, n_fft)).astype(np.float32)
        out.append(np.log(spec @ mel_w + 0.001))
    return np.concatenate(out)


def scores(audio, on_frac=None):
    """(times, {tag: per-patch score}) for 0.96 s patches every 0.48 s."""
    import onnxruntime as ort
    d = model_dir()
    labels = (d / "labels.txt").read_text(encoding="utf-8").splitlines()
    cols = {t: [labels.index(n) for n in names] for t, names in TAGS.items()}
    sess = ort.InferenceSession(str(d / "yamnet_onnx" / "yamnet.onnx"), providers=["CPUExecutionProvider"])
    feats = log_mel(audio)
    starts = range(0, max(0, len(feats) - 96) + 1, 48)  # 0.96 s patches every 0.48 s, like YAMNet
    rows = []
    for k, i in enumerate(starts):  # the export takes one patch at a time
        rows.append(sess.run(None, {"audio": feats[None, None, i:i + 96]})[0][0])
        if on_frac and k % 200 == 0:
            on_frac(k / len(starts))
    rows = np.array(rows).reshape(-1, len(labels))
    probs = 0.5 * (1 + np.tanh(rows / 2))  # the export outputs logits; this is an overflow-free sigmoid
    return np.array(starts) * 0.01, {t: probs[:, c].max(axis=1) for t, c in cols.items()}


def detect(audio, on_frac=None):
    """[{tag, start, end, score}] sorted by start."""
    times, sc = scores(audio, on_frac)
    out = []
    for tag, s in sc.items():
        cur = None
        for t, v in zip(times.tolist(), s.tolist()):
            if v < THRESHOLD[tag]:
                continue
            if cur and t - cur["end"] <= MERGE_GAP:
                cur["end"], cur["score"] = t + 0.96, max(cur["score"], float(v))
            else:
                cur = {"tag": tag, "start": float(t), "end": float(t) + 0.96, "score": float(v)}
                out.append(cur)
    out = [{**o, "start": round(o["start"], 2), "end": round(o["end"], 2), "score": round(o["score"], 2)}
           for o in out if o["end"] - o["start"] >= MIN_TAG[o["tag"]]]
    return sorted(out, key=lambda o: o["start"])
