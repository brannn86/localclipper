"""Job progress with an ETA that learns this machine's speed.

Each step has an amount of work (units: seconds of video, MB, clips) and a speed in seconds per unit.
Speeds start as rough guesses and are replaced by what finished steps measured (speeds.json).
"""
import json
import os
import time
from pathlib import Path

# first-run guesses, seconds per unit (units set by the pipeline; 1 if never sized)
GUESS = {"models": 0.15, "download": 60, "audio": 0.01, "tags": 0.02, "transcribe": 0.3, "pick": 0.02,
         "write": 5, "track": 0.4, "preview": 0.25, "render": 1.0}


class Progress:
    def __init__(self, steps, on_update=print, speeds=None, clock=time.monotonic):
        """steps: step ids this job runs. speeds: path of the learned-speed file (None: don't learn)."""
        self.units = {s: 1.0 for s in steps}
        self.keys = {s: s for s in steps}
        self.done = {s: 0.0 for s in steps}
        self.on_update, self.clock, self.path = on_update, clock, speeds and Path(speeds)
        try:
            self.speeds = json.loads(self.path.read_text()) if self.path and self.path.exists() else {}
        except ValueError:
            self.speeds = {}
        self.t0 = clock()
        self.cur, self.t_step, self.learned, self.pct = None, None, set(), 0.0

    def size(self, step, units, key=None):
        """How much work a step has. key: speed name when speed depends on more (model, device, format)."""
        if step in self.units:
            self.units[step] = max(float(units), 1e-3)
            self.keys[step] = key or step

    def skip(self, step):
        """A planned step turned out to have no work: drop it so % and ETA stay honest."""
        for d in (self.units, self.done):
            d.pop(step, None)

    def _est(self, s):
        return self.speeds.get(self.keys[s], GUESS[s]) * self.units[s]

    def _learn(self, s):
        """A step finished in this run: remember seconds per unit (averaged with what we knew)."""
        if s not in self.units or s in self.learned:
            return
        self.learned.add(s)
        self.done[s] = 1.0
        took = self.clock() - self.t_step
        if took < 1:  # too short to mean anything (cached, or nothing to do)
            return
        k, rate = self.keys[s], took / self.units[s]
        self.speeds[k] = rate if k not in self.speeds else (self.speeds[k] + rate) / 2
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.speeds, indent=1))
                os.replace(tmp, self.path)
            except OSError:
                pass  # learning is a nicety, never a failure

    def update(self, step, frac, label):
        """frac: 0..1 within the step, or None when the step can't report progress (Claude)."""
        now = self.clock()
        if step != self.cur:
            if self.cur:
                self._learn(self.cur)  # moving on = the previous step finished
            self.cur, self.t_step = step, now
        if frac is not None and step in self.done:
            self.done[step] = max(0.0, min(1.0, frac))
            if frac >= 1:
                self._learn(step)
        left = 0.0
        for s, f in self.done.items():
            est = self._est(s)
            if s == step and s not in self.learned:
                spent = now - self.t_step
                if frac is not None and f > 0.02:  # trust what this step measures more as it goes
                    left += f * (spent / f * (1 - f)) + (1 - f) * (est * (1 - f))
                else:
                    left += max(est - spent, 0.1 * est) if frac is None else est * (1 - f)
            else:
                left += est * (1 - f)
        elapsed = now - self.t0
        finished = all(f >= 1 for f in self.done.values())
        pct = 100.0 if finished else min(99.9, 100 * elapsed / (elapsed + left) if elapsed + left > 0 else 0)
        self.pct = max(self.pct, pct)  # never goes backwards when an estimate is revised
        self.on_update({"step": step, "label": label, "pct": round(self.pct, 1),
                        "step_pct": None if frac is None else round(100 * max(0.0, min(1.0, frac))),
                        "eta": 0 if finished else round(left)})
