"""Start direction. A sheet of paper gives the floor's angle; two ball spots give the target line."""
import os
import numpy as np
try:
    import cv2
except ImportError: cv2 = None
PAPER = {"letter": (279.4, 215.9), "a4": (297., 210.)}
HOLE_MM = 54.
F, K1 = 580., float(os.environ.get("BIRDY_K1", -.32))     # Birdy's lens at 640x400, measured from marker views and ball sizes
CX, CY = 319.5, 199.5


def flat(pts):
    """Take the lens's bending out of picture points."""
    d = (np.atleast_2d(np.asarray(pts, float))[:, :2] - (CX, CY)) / F; u = d.copy()
    for _ in range(12): u = d / (1 + K1 * (u ** 2).sum(1, keepdims=True))
    return u * F + (CX, CY)


def bent(pts):
    """The opposite: where a straight-lens point lands in the real picture."""
    u = (np.atleast_2d(np.asarray(pts, float)) - (CX, CY)) / F
    return u * (1 + K1 * (u ** 2).sum(1, keepdims=True)) * F + (CX, CY)


def _x(u, v): return u[0] * v[1] - u[1] * v[0]


def homography(px, paper):
    """px: 4 corners tapped in order round the sheet, starting along a long side. Maps picture to floor mm, seen from above."""
    L, W = PAPER[paper]; a = flat(px)
    area = sum(a[i, 0] * a[(i + 1) % 4, 1] - a[(i + 1) % 4, 0] * a[i, 1] for i in range(4)) / 2
    turn = [_x(a[(i + 1) % 4] - a[i], a[(i + 2) % 4] - a[(i + 1) % 4]) for i in range(4)]
    if abs(area) < 1500 or not (all(t > 0 for t in turn) or all(t < 0 for t in turn)):
        raise ValueError("Those corners don't make a sheet. Tap them in order, going round the edge.")
    s = 1 if area > 0 else -1
    fl = [(0, 0), (L, 0), (L, s * W), (0, s * W)]
    return solve(a, fl)


def find_marker(frames):
    """Corners of the printed floor marker (id 7), averaged over a few frames to cut noise, or None."""
    if cv2 is None: raise ValueError("Marker reading isn't installed on Birdy. Use a sheet of paper instead.")
    p = cv2.aruco.DetectorParameters(); p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    d = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), p)
    c, ids, _ = d.detectMarkers(np.mean(frames, 0).astype(np.uint8))
    return None if ids is None or 7 not in ids else c[list(ids.ravel()).index(7)][0].astype(float)


def solve(px, fl):
    M, v = [], []
    for (x, y), (X, Y) in zip(px, fl):
        M += [[x, y, 1, 0, 0, 0, -X * x, -X * y], [0, 0, 0, x, y, 1, -Y * x, -Y * y]]; v += [X, Y]
    return np.append(np.linalg.solve(M, v), 1).reshape(3, 3)


def marker_floor(px, mm=100.):
    """Picture to mm at the height of a resting ball's middle, from the marker's pose. Using the known lens keeps it true far from the marker."""
    O = np.array([(0, 0, 0), (mm, 0, 0), (mm, mm, 0), (0, mm, 0)], float); K = np.array([[F, 0, CX], [0, F, CY], [0, 0, 1.]]); m = flat(px)
    ok, r, t = cv2.solvePnP(O, m.reshape(-1, 1, 2), K, None, flags=cv2.SOLVEPNP_ITERATIVE)
    if ok: r, t = cv2.solvePnPRefineLM(O, m.reshape(-1, 1, 2), K, None, r, t)
    A = cv2.Rodrigues(r)[0]; t = t.ravel(); q = (O @ A.T + t) @ K.T; err = np.abs(q[:, :2] / q[:, 2:] - m).max()
    if not ok or t[2] < 100 or err > 2.5: raise ValueError("The marker looks bent or partly covered. Lay it flat with nothing on it.")
    up = 21.335 if A[:, 2] @ t < 0 else -21.335
    G = np.linalg.inv(K @ np.c_[A[:, 0], A[:, 1], A[:, 2] * up + t]); return G / G[2, 2]


def floor(H, pts):
    """Picture points to mm on the floor."""
    q = np.c_[flat(pts), np.ones(len(np.atleast_2d(pts)))] @ np.asarray(H).T
    return q[:, :2] / q[:, 2:]


def pic(H, pts):
    """Floor mm to picture points."""
    p = np.atleast_2d(np.asarray(pts, float)); q = np.c_[p, np.ones(len(p))] @ np.linalg.inv(np.asarray(H)).T
    return bent(q[:, :2] / q[:, 2:])


def per_px(H, o):
    """mm per picture point at a spot."""
    o = np.asarray(o, float); f = floor(H, np.array([o + (1, 0), o - (1, 0), o + (0, 1), o - (0, 1)]))
    return float(np.linalg.svd(np.stack([f[0] - f[1], f[2] - f[3]], 1) / 2)[1][-1])


def ball_px(H, x, y):
    """How big a ball's radius should look at this spot, from the marker."""
    return 21.335 / per_px(H, (x, y))


def floor_speed(cal, track, start, r0):
    """m/s just after impact, measured along the floor, so movement toward or away from Birdy counts too."""
    d = np.hypot(track[:, 1] - start[0], track[:, 2] - start[1]); k = len(d) - 1
    while k > 0 and d[k - 1] > .1 * r0: k -= 1
    t0 = track[k, 0]; q = track[(track[:, 0] >= t0 + .008) & (track[:, 0] <= t0 + .15)]
    if len(q) < 8: return None
    H = np.array(cal["H"]); f = floor(H, q[:, 1:3]); t = q[:, 0] - q[:, 0].mean(); keep = np.ones(len(t), bool)
    for _ in range(3):
        c = np.polyfit(t[keep], f[keep], 2); e = np.linalg.norm(f - np.stack([np.polyval(c[:, i], t) for i in (0, 1)], 1), axis=1)
        keep = e <= max(1.5, 2.5 * np.sqrt((e[keep] ** 2).mean()))
        if keep.sum() < 8: return None
    # From paper, H is for the floor itself, but the ball's middle rides 21 mm above it and looks farther along. Its known size says by how much.
    ride = 1. if cal.get("m") is not None else np.clip(np.median([21.335 / w[3] / per_px(H, w[1:3]) for w in q[::3]]), .9, 1.)
    return float(np.hypot(*c[1]) * ride / 1000)


def direction(cal, track, start, r0):
    """track: rows of (t, x, y, r) in full-picture coordinates. Angle and miss are positive to the golfer's right."""
    p = track[np.hypot(track[:, 1] - start[0], track[:, 2] - start[1]) > r0]
    if len(p) < 8: return None
    H = np.array(cal["H"]); f = floor(H, p[:, 1:3]); o = floor(H, start)[0]
    if np.hypot(*(f[-1] - f[0])) < 100: return None
    k = np.polyfit(p[:, 0] - p[0, 0], p[:, 1:3], 3); fit = np.stack([np.polyval(k[:, c], p[:, 0] - p[0, 0]) for c in (0, 1)], 1)
    if np.sqrt(((p[:, 1:3] - fit) ** 2).sum(1).mean()) > 2.: return {"unsure": True}      # circle was jumping about: no honest angle
    if cal.get("b") is None:                                    # aim along whichever marker edge best matches the roll
        w = f[-1] - f[0]; e = np.array([w[0], 0.]) if abs(w[0]) > abs(w[1]) else np.array([0., w[1]])
        a, b = o, o + e / np.abs(e).max() * 1000
    else: a, b = np.array(cal["a"]), np.array(cal["b"])
    T = a + (b - a) / np.hypot(*(b - a)) * cal["ft"] * 304.8
    dist = float(np.hypot(*(T - o))); u = (T - o) / dist; right = np.array([-u[1], u[0]])
    s, w = (f - o) @ u, (f - o) @ right                        # mm toward the hole, mm right of the line to it
    if s[-1] - s[0] < 100: return None
    keep = np.ones(len(s), bool)
    for _ in range(3):
        c = np.polyfit(s[keep], w[keep], 2); e = np.abs(w - np.polyval(c, s))
        keep = e <= max(3., 2.5 * np.sqrt((e[keep] ** 2).mean()))
    s0, s1 = s[keep].min(), s[keep].max(); bend = c[0] * (s1 - s0) ** 2      # sideways drift away from the starting direction
    if abs(bend) < 8: c = np.r_[0, np.polyfit(s[keep], w[keep], 1)]; bend = 0.   # under 8 mm: treat as straight
    m0, m1 = 2 * c[0] * s0 + c[1], 2 * c[0] * s1 + c[1]        # sideways slope at the start and end of what was seen
    if abs(m0) > 1: return None
    miss = float(np.polyval(c, s1) + m1 * (dist - s1))         # carried on straight from the last sighting
    n = max(2, min(24, keep.sum() // 6)); path = [[0., 0.]] + [[round(float(k.mean()) / 304.8, 3), round(float(np.polyval(c, k.mean())) / 25.4, 2)] for k in np.array_split(np.sort(s[keep]), n)]
    return {"deg": round(float(np.degrees(np.arctan(m0))), 1), "end_deg": round(float(np.degrees(np.arctan(m1))), 1), "miss_in": round(miss / 25.4, 1),
            "in": bool(abs(miss) < HOLE_MM), "path": path, "bend_in": round(float(bend) / 25.4, 1)}


def roll_ft(mps, stimp):
    """Rough total roll on a flat surface: a short skid until about 5/7 of launch speed, then a steady slow-down set by green speed."""
    a = 1.829 ** 2 / (2 * stimp * .3048); v = mps * 5 / 7
    return round(((mps ** 2 - v ** 2) / (2 * .2 * 9.81) + v ** 2 / (2 * a)) / .3048, 1)
