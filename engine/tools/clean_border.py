"""Make the line between two materials of a piece of equipment a clean ring instead of a zigzag of triangles.

    python3 tools/clean_border.py IN.npz OUT.npz --inner 1 --outer 0 --at 0.063 [--colour 0.42,0.42,0.44]

Triangles of the INNER material (the handle) that cross the planes z = +-AT are cut there, and what lies outside belongs to the OUTER material. New points lie on the
old flat triangles, so shape and size are unchanged. ``--colour`` sets the colour of the inner material. The input file is never written to.
"""
from __future__ import annotations

import json
import sys

import numpy as np


def cut(P, N, T, at):
    """Split triangles at z = +-at -> (P, N, triangles inside, triangles outside)."""
    P, N = [tuple(p) for p in P.astype(float)], [tuple(n) for n in N.astype(float)]
    made, inside, outside = {}, [], []

    def crossing(i, j, z):
        k = (min(i, j), max(i, j), z)
        if k not in made:
            a, b = np.array(P[k[0]]), np.array(P[k[1]])
            t = (z - a[2]) / (b[2] - a[2])
            q = a + t * (b - a)
            q[2] = z
            n = np.array(N[k[0]]) * (1 - t) + np.array(N[k[1]]) * t
            made[k] = len(P)
            P.append(tuple(q))
            N.append(tuple(n / max(np.linalg.norm(n), 1e-12)))
        return made[k]

    todo = [(tuple(int(i) for i in t), 0) for t in T]
    while todo:
        t, side = todo.pop()
        if side == 2:
            (inside if max(abs(P[i][2]) for i in t) <= at + 1e-9 else outside).append(t)
            continue
        z = (at, -at)[side]
        up = [P[i][2] > z + 1e-9 for i in t]
        down = [P[i][2] < z - 1e-9 for i in t]
        poly = {True: [], False: []}
        if any(up) and any(down):
            for a in range(3):
                i, j = t[a], t[(a + 1) % 3]
                if not down[a]:
                    poly[True].append(i)
                if not up[a]:
                    poly[False].append(i)
                if (up[a] and down[(a + 1) % 3]) or (down[a] and up[(a + 1) % 3]):
                    c = crossing(i, j, z)
                    poly[True].append(c)
                    poly[False].append(c)
            for q in poly.values():
                todo += [((q[0], q[k], q[k + 1]), side + 1) for k in range(1, len(q) - 1)]
        else:
            todo.append((t, side + 1))
    return np.array(P), np.array(N), np.array(inside, int).reshape(-1, 3), np.array(outside, int).reshape(-1, 3)


def pack(P, N, T):
    u, i = np.unique(T, return_inverse=True)
    return P[u], N[u], i.reshape(-1, 3)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    z = np.load(a[0])
    D = {k: z[k] for k in z.files}
    i, o = int(opt["inner"]), int(opt["outer"])
    P, N, keep, give = cut(D[f"m{i}_P"], D[f"m{i}_N"], D[f"m{i}_T"], float(opt["at"]))
    p, n, t = pack(P, N, give)
    kinds = {k: D[k].dtype for k in D}
    D[f"m{o}_T"] = np.vstack([D[f"m{o}_T"], t + len(D[f"m{o}_P"])])
    D[f"m{o}_P"], D[f"m{o}_N"] = np.vstack([D[f"m{o}_P"], p]), np.vstack([D[f"m{o}_N"], n])
    D[f"m{i}_P"], D[f"m{i}_N"], D[f"m{i}_T"] = pack(P, N, keep)
    M = json.loads(str(D["materials"]))
    if "colour" in opt:
        M[i]["colour"] = [float(x) for x in opt["colour"].split(",")]
    D = {k: v.astype(kinds[k]) if k != "materials" else np.array(json.dumps(M)) for k, v in D.items()}
    with open(a[1], "xb") as f:
        np.savez_compressed(f, **D)
    area = lambda q, n: float(sum(np.linalg.norm(np.cross(q[f"m{k}_P"][q[f"m{k}_T"]][:, 1] - q[f"m{k}_P"][q[f"m{k}_T"]][:, 0], q[f"m{k}_P"][q[f"m{k}_T"]][:, 2] - q[f"m{k}_P"][q[f"m{k}_T"]][:, 0]), axis=1).sum() / 2 for k in range(n)))
    print(json.dumps({"surface_before_m2": round(area(z, len(M)), 7), "surface_after_m2": round(area(D, len(M)), 7), "triangles_given_over": len(t)}))


if __name__ == "__main__":
    main(sys.argv[1:])
