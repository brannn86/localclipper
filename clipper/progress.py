"""Weighted multi-step progress with ETA."""
import time

WEIGHTS = {"download": 10, "audio": 3, "tags": 3, "transcribe": 42, "pick": 5, "write": 3, "track": 10, "preview": 8, "render": 30}


class Progress:
    def __init__(self, steps, on_update=print):
        """steps: step ids that will run this job (skipped steps are left out)."""
        self.weights = {s: WEIGHTS[s] for s in steps}
        self.total = sum(self.weights.values()) or 1
        self.done = {s: 0.0 for s in steps}
        self.on_update = on_update
        self.t0 = time.monotonic()

    def skip(self, step):
        """A planned step turned out to have no work: drop its weight so % and ETA stay honest."""
        self.weights.pop(step, None)
        self.done.pop(step, None)
        self.total = sum(self.weights.values()) or 1

    def update(self, step, frac, label):
        """frac: 0..1 within the step, or None when the step can't report progress (Claude)."""
        if frac is not None and step in self.done:
            self.done[step] = max(0.0, min(1.0, frac))
        pct = 100 * sum(self.weights[s] * f for s, f in self.done.items()) / self.total
        elapsed = time.monotonic() - self.t0
        # shortcut: linear extrapolation over the whole job; upgrade to per-machine learned rates (PLAN §3)
        eta = elapsed / pct * (100 - pct) if pct > 1 else None
        self.on_update({"step": step, "label": label, "pct": round(pct, 1),
                        "step_pct": None if frac is None else round(100 * max(0.0, min(1.0, frac))),
                        "eta": None if eta is None else round(eta)})
