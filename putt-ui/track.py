"""Find a golf ball, follow it through a clip, and work out its speed from its known size."""
import ctypes, os
import numpy as np
_l = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ballfit.so"))
_D, _I = ctypes.c_double, ctypes.c_int
_l.best.argtypes = [ctypes.c_void_p, _I, _I, _D, _D, _D, _D, _I, _I, _D, _D, _I, _D, ctypes.POINTER(_D)]
_l.refine.argtypes = [ctypes.c_void_p, _I, _I] + [_D] * 5 + [ctypes.POINTER(_D)]; _l.refine.restype = _D
BALL_MM = 42.67


def outline(g, x, y, r0, r1, span):
    """Best circle of about known size near (x, y): (x, y, r, strength, share of the outline seen)."""
    o = (_D * 4)(); s = _l.refine(g.ctypes.data, g.shape[1], g.shape[0], x, y, r0, r1, span, o); return o[0], o[1], o[2], s, o[3]


def best(g, px, py, step=(4, 4), grid=(2, 2), r=(5, 60), need=40, maxd=80):
    o = (_D * 4)()
    h, w = g.shape
    return tuple(o) if _l.best(g.ctypes.data, w, h, px, py, step[0], step[1], grid[0], grid[1], r[0], r[1], need, maxd, o) else None


def bright(g, f):
    """How much brighter than the floor a circle is, on its weakest side and on average."""
    h, w = g.shape; x, y, rad = f[:3]; m = int(rad * 1.5) + 2; a, b = max(0, int(x) - m), max(0, int(y) - m)
    p = g[b:int(y) + m + 1, a:int(x) + m + 1]; yy, xx = np.mgrid[b:b + p.shape[0], a:a + p.shape[1]]; d = np.hypot(xx - x, yy - y)
    ring = (d > rad * 1.12) & (d < rad * 1.45); ins = d < rad * .85; v = []
    for s in (yy < y, yy >= y, xx < x, xx >= x):
        if not (ring & s).any() or not (ins & s).any(): return 0., 0.
        v.append(float(np.median(p[ins & s])) - float(np.median(p[ring & s])))
    return min(v), sum(v) / 4


def near(g, x, y, r, reach, size=None):
    """The ball again, close to where it was. Returns (x, y, r) or None."""
    if size:
        n = size(x, y); f = outline(np.ascontiguousarray(g), x, y, .85 * n, 1.12 * n, reach * n)
        return f[:3] if f[4] > .76 and bright(g, f)[1] > 5 else None
    k = max(1, round(reach / .7)); f = best(np.ascontiguousarray(g), x, y, (r * .7,) * 2, (k, k), (r * .88, r * 1.12), 38, max(60, reach * r) if reach > 1 else r * .5); return f and f[:3]


def spot_sized(g, x0, y0, x1, y1, size):
    """Look for a ball of the size the marker says it must be, anywhere in a box."""
    g = np.ascontiguousarray(g); got = None
    for cx in np.arange(x0 + 8, x1 + 8, 16.):
        for cy in np.arange(y0 + 8, y1 + 8, 16.):
            n = size(cx, cy); f = outline(g, cx, cy, .88 * n, 1.1 * n, 8.)
            if f[4] < .84 or not (x0 <= f[0] <= x1 and y0 <= f[1] <= y1) or (got and f[3] <= got[3]): continue
            lo, av = bright(g, f)
            if lo > -30 and av > 8: got = f
    return got


def follow_sized(frames, ts, x0, y0, r0, size, after=.9):
    """Follow the whole outline at the size the marker predicts, so uneven light on the ball doesn't matter."""
    t = (ts - ts[0]) / 1e9; w = frames.shape[2]; c = r0 / size(x0, y0); P = []; miss = 0; t0 = None; n = size(x0, y0)
    for i in range(len(t)):
        if t0 is None and i < 60 and i % 6: continue            # still at rest
        a = np.array(P[-9:]); mv = len(a) > 4 and abs(a[-1, 1] - x0) > .3 * n
        if mv:
            t0 = a[0, 0] if t0 is None else t0; d = a[:, 0] - a[:, 0].mean()
            px, py = (a[:, k].mean() + d @ a[:, k] / (d @ d) * (t[i] - a[:, 0].mean()) for k in (1, 2))
        else: px, py = P[-1][1:3] if P else (x0, y0)
        r = c * size(px, py)
        if px < r + 3 or px > w - r - 3 or (t0 is not None and t[i] - t0 > after): break
        f = outline(frames[i], px, py, r, r, (.3 if mv else .55) * n)
        if f[3] > 3: P.append((t[i],) + f[:4]); miss = 0
        else:
            miss += 1
            if miss > 12: break
    p = np.array(P).reshape(-1, 5)
    if len(p) and t0 is not None and np.median(p[p[:, 0] >= t0, 4]) < 5: p = p[p[:, 0] < t0]      # that wasn't a ball outline
    return p[:, :4]


def spot(g, x0, y0, x1, y1, r=(9, 34)):
    """Look for a ball anywhere in a box, with nothing known beforehand. Returns (x, y, r, score) or None."""
    g = np.ascontiguousarray(g); got = None
    for cx in np.arange(x0 + 10, x1, 20.):
        for cy in np.arange(y0 + 10, y1, 20.):
            f = best(g, cx, cy, (7, 7), (1, 1), r, 42, 24)
            if not f or (got and np.hypot(f[0] - got[0], f[1] - got[1]) < 3 and abs(f[2] - got[2]) < 1): continue
            # Side light can make the lit half look like a smaller ball: prefer a full circle around it.
            big = best(g, f[0], f[1], (.35 * f[2],) * 2, (2, 2), (f[2] * 1.2, min(r[1], f[2] * 1.8)), 40, .8 * f[2]) if f[2] * 1.25 < r[1] else None
            for c in (big, f):
                if not c or not (x0 <= c[0] <= x1 and y0 <= c[1] <= y1): continue
                lo = bright(g, c)[0]
                if lo < 8: continue                           # a ball is brighter than the floor on every side
                s = c[3] + min(lo, 40) * .5
                if got is None or s > got[3]: got = (c[0], c[1], c[2], s)
                break
    return got


def follow(frames, ts, x0, y0, r0, after=.75):
    """Return rows of (time s, x, y, r) for every frame where the ball was found."""
    pts, misses, w, t0 = [], 0, frames.shape[2], None
    for g, t in zip(frames, (ts - ts[0]) / 1e9):
        moving = False
        if pts and t0 is not None and t - t0 > after: break      # enough seen after impact
        rn = float(np.median([q[3] for q in pts[-15:]])) if pts else r0      # ball looks smaller or bigger as it moves away or closer
        rr = (max(rn * .88, r0 * .6), min(rn * 1.12, r0 * 1.6))
        px, py = (pts[-1][1], pts[-1][2]) if pts else (x0, y0)
        q = np.array(pts[-6:])
        if len(q) >= 3 and abs(q[-1, 1] - x0) > .3 * r0:
            tt = q[:, 0] - q[:, 0].mean()
            t0 = q[0, 0] if t0 is None else t0
            vx, vy = tt @ q[:, 1] / (tt @ tt), tt @ q[:, 2] / (tt @ tt)
            px, py, moving = q[:, 1].mean() + vx * (t - q[:, 0].mean()), q[:, 2].mean() + vy * (t - q[:, 0].mean()), True
        if px < r0 * .8 or px > w - r0 * .8: break          # rolled out of view
        f = best(g, px, py, (.35 * r0, .3 * r0), (2, 1) if moving else (5, 1), rr, 28, (1. if moving else 2.) * r0)
        if f: pts.append((t, f[0], f[1], f[2])); misses = 0
        else:
            misses += 1
            if misses > 10 and moving: break                     # lost: stop, rather than lock on to something else
    return np.array(pts).reshape(-1, 4)


def line(t, v):
    """Average speed over the window, start offset, fit error and frames used."""
    keep = np.ones(len(t), bool)
    for _ in range(3):
        c = np.polyfit(t[keep] - t.mean(), v[keep], 2)     # curved fit: the ball slows as it rolls
        e = v - np.polyval(c, t - t.mean())
        keep = np.abs(e) <= max(.6, 2.5 * np.sqrt((e[keep] ** 2).mean()))
        if keep.sum() < 6: break
    return c[1], c[2] - c[1] * t.mean(), float(np.sqrt((e[keep] ** 2).mean())) if keep.any() else 99., int(keep.sum())


def measure(p, x0, r0):
    """Speed just after impact. Returns a dict with either mps or a reason it could not be read."""
    if len(p) < 10: return {"why": "The ball was hidden or too dim to follow."}
    d = np.abs(p[:, 1] - x0)
    if d.max() < 1.5 * r0: return {"still": True, "why": "The ball did not move."}
    k = len(d) - 1
    while k > 0 and d[k - 1] > .1 * r0: k -= 1                # first frame of the final departure
    t0 = p[k, 0]
    for span in (.15, .3, .6):
        q = p[(p[:, 0] >= t0 + .008) & (p[:, 0] <= t0 + span)]
        if len(q) >= 8 and np.ptp(q[:, 1]) > 1.5 * r0: break
    if len(q) < 8: return {"why": "The ball was only seen in a few frames after impact."}
    vx, bx, ex, n = line(q[:, 0], q[:, 1]); vy, _, ey, _ = line(q[:, 0], q[:, 2])
    if abs(vy) > .35 * abs(vx): return {"why": "That moved up or down too much to be a putt."}
    fps = 289.; seen = n / max(1, (q[-1, 0] - q[0, 0]) * fps + 1)
    if max(ex, ey) > 1.5 or seen < .6: return {"why": "The ball could not be followed cleanly."}
    r = float(np.median(q[:, 3]))                             # size while rolling sets the distance scale
    mps = float(np.hypot(vx, vy) * BALL_MM / (2 * r) / 1000)
    return {"mps": mps, "mph": mps * 2.23694, "impact": float((x0 - bx) / vx), "frames": n, "err_px": round(ex, 2), "r": r}
