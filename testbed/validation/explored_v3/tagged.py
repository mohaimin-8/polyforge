"""The step form seen by one request: others in the mean, itself on top; it shares its pod's speed until its work is done."""
import math
import numpy as np
import queue_sim as qs

def shares(tier, n, slots):
    """(requests in service per pod, one request's speed) with n inside per pod, seen by a request that is there too."""
    k = min(n + 1.0, slots)
    return min(n, slots), tier.speed(k) / k

def run(misses, pods, plant, dt):
    per = round(qs.STEP_S / dt)
    names = list(misses)
    arr = {t: np.repeat(np.asarray(misses[t], dtype=float) / per, per) for t in names}
    came = {t: [0.0] for t in names}; left = {t: [0.0] for t in names}; work = {t: [0.0] for t in names}
    steps = max(len(a) for a in arr.values()); back = round(plant.timeout_s / dt)
    s = 0
    while s < steps or any(came[t][-1] - left[t][-1] > 1e-6 for t in names):
        now = {t: shares(plant.tiers[t], (came[t][-1] - left[t][-1]) / pods[t], plant.slots) for t in names}
        busy = {t: min(1.0, a * v) for t, (a, v) in now.items()}                      # share of the time a pod works
        total = sum(plant.tiers[t].cores * pods[t] * busy[t] for t in names)
        for t in names:
            tier, (a, v) = plant.tiers[t], now[t]
            speed = v * math.exp(plant.gamma * max(0.0, total - tier.cores * busy[t]))
            new = float(arr[t][s]) if s < len(arr[t]) else 0.0
            inside = came[t][-1] - left[t][-1]
            out = min(inside + new, pods[t] * a * speed / tier.l0_s * dt)
            came[t].append(came[t][-1] + new); l = left[t][-1] + out
            if s + 1 - back > 0: l = max(l, came[t][s + 1 - back])
            left[t].append(min(l, came[t][-1])); work[t].append(work[t][-1] + speed * dt)
        s += 1
    return arr, came, left, work

def stays(misses, pods, plant, dt=0.5, q=40):
    """Per tier: time of each sub-step's middle, its requests, and the stay of each of q equally likely sizes."""
    arr, came, left, work = run(misses, pods, plant, dt)
    out = {}
    for t, a in arr.items():
        tier = plant.tiers[t]; room = plant.slots * pods[t]
        c, l, w = np.array(came[t]), np.array(left[t]), np.array(work[t])
        at = np.arange(len(c)) * dt
        w = np.append(w, w[-1] + 1e6); at_w = np.append(at, at[-1] + 1e6)             # alone after the end
        s = np.flatnonzero(a > 0); mid = (s + 0.5) * dt; ahead = 0.5 * (c[s] + c[s + 1])
        need = ahead - room
        j = np.searchsorted(l, need)                                                  # first grid point with left >= need
        j = np.clip(j, 1, len(l) - 1); step = l[j] - l[j - 1]
        frac = np.where(step > 0, (need - l[j - 1]) / np.where(step > 0, step, 1), 1.0)
        entry = np.maximum(mid, np.where(need > 0, (j - 1 + np.clip(frac, 0, 1)) * dt, 0.0))
        sizes = np.quantile(tier.sizes, (np.arange(q) + 0.5) / q)
        w_e = np.interp(entry, at_w, w)
        leave = np.interp((w_e[:, None] + sizes[None, :] * tier.l0_s).ravel(), w, at_w).reshape(len(s), q)
        out[t] = (mid, a[s], leave - mid[:, None])
    return out
