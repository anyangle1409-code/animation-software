"""A press (or any other movement) that was made elsewhere, by hand or by another program, read as a *reference*.

It is turned into a case like every other, so that the same checks, pictures and curves can be made of it and of the engine's own movement.
Nothing of it reaches the solvers: the motion file it becomes is marked ``"origin": "reference"``, and :func:`refuse` stops every tool that makes movements
from taking such a file as its input. What is compared is therefore made independently.

The recording comes from ``tools/record_animation_blender.py``: the pose of every bone and every surface after all modifiers, frame by frame.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .rotations import rotation_angle, to_quat_wxyz, unit

SHIFT_MM, TURN_DEG = 0.1, 0.1         # the recording's resting skeleton must be the calibrated one


class ReferenceProblem(ValueError):
    """The recording cannot be used as it is; the text says why."""


def refuse(motion, what="this tool"):
    if motion.get("origin") == "reference":
        raise ReferenceProblem(f"{what} makes movements of its own; a recorded reference may be compared with them but never be their source")


def nearest_rotation(M):
    U, _, V = np.linalg.svd(M)
    D = np.ones(U.shape[:-1])
    D[..., -1] = np.sign(np.linalg.det(U @ V))
    return (U * D[..., None, :]) @ V


class Clip:
    """A recording folder. ``bones`` (frames, bones, 4, 4) and ``rest`` in the axes of the model."""

    def __init__(self, folder):
        self.dir = Path(folder)
        self.info = json.loads((self.dir / "clip.json").read_text())
        if self.info.get("format") != "hgpt.recorded_clip/1":
            raise ReferenceProblem("not a recording of tools/record_animation_blender.py")
        self.names, self.fps, self.n = self.info["bones"], self.info["fps"], len(self.info["frames"])
        self.bones, self.rest = np.load(self.dir / "bones.npy"), np.load(self.dir / "bones_rest.npy")
        if self.bones.shape != (self.n, len(self.names), 4, 4):
            raise ReferenceProblem(f"{self.bones.shape[0]} poses for {self.n} frames")


def fit(clip, sk):
    """Is this the calibrated skeleton? {missing, extra, shift_mm, turn_deg} with the bone where it is worst."""
    at = {n: i for i, n in enumerate(clip.names)}
    both = [n for n in sk.order if n in at]
    out = {"missing": [n for n in sk.order if n not in at], "extra": [n for n in clip.names if n not in sk.bones]}
    shift = [float(np.linalg.norm(clip.rest[at[n], :3, 3] - sk.bones[n].rest[:3, 3]) * 1000) for n in both]
    turn = [float(rotation_angle(nearest_rotation(clip.rest[at[n], :3, :3]).T @ sk.bones[n].rest[:3, :3])) for n in both]
    out["shift_mm"], out["turn_deg"] = [round(float(max(shift)), 4), both[int(np.argmax(shift))]], [round(float(max(turn)), 4), both[int(np.argmax(turn))]]
    out["same"] = not out["missing"] and max(shift) <= SHIFT_MM and max(turn) <= TURN_DEG
    return out


def poses_to_frames(clip, sk):
    """(frames of a motion file, what was noticed). Positions of all bones come out exactly; a scale of a bone, which living bones do not have, is taken away and reported."""
    f = fit(clip, sk)
    if not f["same"]:
        raise ReferenceProblem(f"the recording belongs to another skeleton: {f}")
    at = {n: i for i, n in enumerate(clip.names)}
    R = nearest_rotation(clip.bones[..., :3, :3])
    size = np.linalg.norm(clip.bones[..., :3, :3], axis=-2)
    W = {n: np.zeros((clip.n, 4, 4)) for n in sk.order}
    for n in sk.order:
        W[n][:, :3, :3], W[n][:, :3, 3], W[n][:, 3, 3] = R[:, at[n]], clip.bones[:, at[n], :3, 3], 1
    frames = [{"rot": {}, "loc": {}} for _ in range(clip.n)]
    slip = {}
    for n in sk.order:
        b = sk.bones[n]
        rel = b.rest if b.parent is None else np.linalg.inv(sk.bones[b.parent].rest) @ b.rest
        up = np.broadcast_to(np.eye(4), (clip.n, 4, 4)) if b.parent is None else W[b.parent]
        B = np.linalg.inv(up @ rel) @ W[n]
        slip[n] = float(np.linalg.norm(B[:, :3, 3], axis=1).max() * 1000)
        for k in range(clip.n):
            q = to_quat_wxyz(B[k, :3, :3])
            if abs(abs(q[0]) - 1) > 1e-12:
                frames[k]["rot"][n] = [float(v) for v in q]
            if np.linalg.norm(B[k, :3, 3]) > 1e-7:
                frames[k]["loc"][n] = [float(v) for v in B[k, :3, 3]]
    grown = {n: float(np.abs(size[:, at[n]] / np.linalg.norm(clip.rest[at[n], :3, :3], axis=0) - 1).max()) for n in sk.order}
    return frames, {"skeleton": f, "bones_that_leave_their_joint_mm": {n: round(float(v), 2) for n, v in sorted(slip.items(), key=lambda q: -q[1]) if v > 0.05},
                    "bones_that_change_size": {n: round(float(v), 4) for n, v in grown.items() if v > 1e-4}}


def dumbbell_frame(P):
    """(centre, rotation with columns = local x, y, z in the object's own axes, extents in metres) of a dumbbell mesh: z along the handle, y through the narrower side
    of the heads."""
    P = np.asarray(P, float)
    C = np.cov((P - P.mean(0)).T)
    z = np.linalg.eigh(C)[1][:, -1]
    near = np.eye(3)[np.argmax(np.abs(z))]
    if abs(z @ near) > 0.999:                                     # modelled along an axis of its own; the small rest is unevenness of the mesh
        z = near * np.sign(z @ near)
    a = np.eye(3)[np.argmin(np.abs(z))]
    a = unit(a - (a @ z) * z)
    b = np.cross(z, a)
    Q = P @ np.column_stack([a, b, z])
    size = np.ptp(Q, axis=0)
    y, x = (a, None) if size[0] < size[1] else (b, None)
    x = np.cross(y, z)
    F = np.column_stack([x, y, z])
    Q = P @ F
    return F @ ((Q.max(0) + Q.min(0)) / 2), F, np.ptp(Q, axis=0)


def dumbbells(clip, sk, definition):
    """The equipment entry of the motion file: every rigid object that a hand carries through the whole recording."""
    T = np.load(clip.dir / "things.npz")
    at = {n: i for i, n in enumerate(clip.names)}
    hand = {s: clip.bones[:, at[sk.side_bone("hand", s)], :3, 3] for s in "RL"}
    out, noted = {}, {}
    for name in clip.info["rigid"]:
        M = T[f"M|{name}"]
        c, F, size = dumbbell_frame(T[f"P|{name}"])
        X = np.einsum("fij,j->fi", M[:, :3, :3], c) + M[:, :3, 3]
        A = nearest_rotation(np.einsum("fij,jk->fik", M[:, :3, :3], F))
        far = {s: float(np.linalg.norm(X - hand[s], axis=1).max()) for s in "RL"}
        s = min(far, key=far.get)
        if far[s] > 0.2:
            noted[name] = "not held"
            continue
        if s in out:
            raise ReferenceProblem(f"two objects in one hand: {name}")
        in_ = np.asarray(sk.landmark_world(sk.fk({}), "GH_L" if s == "R" else "GH_R")) - np.asarray(sk.landmark_world(sk.fk({}), f"GH_{s}"))
        if A[0, :, 2] @ in_ < 0:                                  # the engine's convention: the handle's axis points to the middle of the body
            A = A * np.array([-1.0, 1.0, -1.0])
        if A[0, :, 1] @ np.asarray(sk.up, float) < 0:
            A = A * np.array([-1.0, -1.0, 1.0])
        scale = np.linalg.norm(M[0, :3, :3], axis=0)
        noted[name] = {"hand": s, "size_mm": [round(float(v) * 1000, 1) for v in size * np.abs(F.T @ scale)] if np.ptp(scale) > 1e-6 else [round(float(v * 1000 * scale[0]), 1) for v in size]}
        out[s] = {"definition": {**definition, "id": f"dumbbell_{s}", "hand": s},
                  "frames": [{"centre": X[k].tolist(), "axis": A[k, :, 2].tolist(), "rotation": [float(v) for v in to_quat_wxyz(A[k])]} for k in range(clip.n)]}
    return out, noted


def motion_of(clip, sk, exercise, version, equipment):
    """(motion file, notes) of a recording."""
    frames, notes = poses_to_frames(clip, sk)
    held, notes["equipment"] = dumbbells(clip, sk, equipment)
    if abs(clip.fps - round(clip.fps)) > 1e-6:
        raise ReferenceProblem(f"{clip.fps} frames per second")
    return {"format": "hgpt.motion/1", "origin": "reference", "engine_version": "-", "exercise": exercise, "exercise_version": version, "skeleton": sk.name,
            "fps": int(round(clip.fps)), "frame_count": clip.n, "basis_convention": "pose = parent pose @ parent rest^-1 @ rest @ basis; rotations as quaternions w x y z, shifts in metres",
            "source": {"file": clip.info["source_file"], "sha256": clip.info["source_sha256"], "action": clip.info["action"]}, "frames": frames, "equipment": held}, notes


def surfaces(clip, pkg):
    """({mesh: file of its frames}, {mesh: file of its standing surface}, {mesh: why it was left out}) for the meshes of the package.

    Used is what was recorded point by point. The standing surface is the one the source file shows with every bone at rest: a file can hold shapes and modifiers that
    are always on, so it may differ from the bare mesh."""
    use, stand, left = {}, {}, {}
    rec = {m["name"]: m for m in clip.info["meshes"]}
    for m in pkg.meshes:
        r = rec.get(m.name)
        if r is None:
            left[m.name] = "not in the recording"
        elif r["vertices"] != m.n:
            left[m.name] = f"{r['vertices']} points recorded, {m.n} in the package"
        else:
            use[m.name] = str((clip.dir / f"verts_{r['file']}.npy").resolve())
            still = clip.dir / f"rest_{r['file']}.npy"
            if still.exists():
                stand[m.name] = str(still.resolve())
    return use, stand, left
