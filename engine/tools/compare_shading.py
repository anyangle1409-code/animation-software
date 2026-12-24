"""Why does a model look faceted? The same frame, camera and light in Blender (as stored, and smooth), as re-imported file, and in the real viewer.

    python3 tools/compare_shading.py CASE.json FILE.glb OUT_DIR [--old OLD_CASE.json OLD_FILE.glb] [--frame 45] [--angle front34R] [--area shoulders] [--page viewer/hgpt_viewer.html]

1  blender_stored   the surface with the shading flags stored in the source model, seen by Blender
2  blender_smooth   the same surface shaded smooth
3  reimported       FILE.glb loaded back into Blender, with the normals Blender finds in the file (reimported_joined: the same with Blender's option that puts
                    points together which the file must store twice along the borders of a picture)
4  viewer           what the viewer page really draws, with 3 x 3 samples per pixel like the Blender pictures (viewer_one_sample: as an ordinary screen shows it)
5  old_viewer       (--old) the earlier version's file in the same viewer
Blender only supplies the normal it would shade with at every pixel; camera, light and shading formula are the viewer's own, so the pictures differ only by
geometry and normals. The report says how far each picture is from the viewer's, how abruptly brightness jumps from one triangle to the next, and in how many
places the normals of neighbouring triangles disagree. Pictures are PRIVATE.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hgpt_engine import meshops as mo                              # noqa: E402
from hgpt_engine.case import Case                                  # noqa: E402
from hgpt_engine.export import SKIN                                # noqa: E402
from hgpt_engine.gltf import C                                     # noqa: E402
from hgpt_engine.player import GlbPlayer                           # noqa: E402

SS = 3                                                             # samples per pixel side


def viewer_light(n, v, colour, rough, right, into):
    """The viewer's own shading formula (viewer/src/render.js), in file axes. n, v: (..., 3) normal and direction to the eye."""
    k = np.array([-into[0] * .75 - right[0] * .55, .62, -into[2] * .75 - right[2] * .55])
    f = np.array([-k[0], .25 * k[1], k[2]])
    unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
    dot = lambda a, b: np.sum(a * b, axis=-1, keepdims=True)
    k, f, n = unit(k), unit(f), unit(n)
    d = dot(n, v)
    n = np.where(d < 0, unit(n - 1.05 * d * v), n)
    sky, floor = np.array([.60, .63, .68]), np.array([.24, .21, .19])
    wrap = np.clip((dot(n, k) + .15) / 1.15, 0, 1)
    t = .5 + .5 * n[..., 1:2]
    L = (floor * (1 - t) + sky * t) * .62 + np.array([1.10, 1.05, .98]) * wrap * 1.05 + np.array([.42, .47, .55]) * np.maximum(dot(n, f), 0) * .45
    g = 90.0 * (1 - rough) + 8.0 * rough
    s = np.maximum(dot(n, unit(k + v)), 0) ** g * (1 - rough) * .55
    q = colour * L + s + (1 - np.maximum(dot(n, v), 0)) ** 3.5 * .10 * sky
    return np.clip((q / (1 + .22 * q)) ** (1 / 2.2), 0, 1)


# ------------------------------------------------------------------ Blender: which normal is shaded at every pixel
def blender_normals(build, cam, out):
    """Objects made by ``build(bpy)`` (list of (object, material id)), seen by the viewer's camera -> normals (h, w, 3) in file axes, id (h, w)."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    made = build(bpy)
    sc.render.engine = "CYCLES"
    sc.cycles.device, sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.use_adaptive_sampling = "CPU", 1, False, False
    sc.cycles.pixel_filter_type, sc.cycles.filter_width = "BLACKMAN_HARRIS", 0.01                    # one sample in the middle of the pixel
    sc.cycles.max_bounces = 0
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = cam["width"] * SS, cam["height"] * SS, 100
    sc.render.film_transparent = True
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode, sc.render.image_settings.color_depth = "OPEN_EXR", "RGBA", "32"
    sc.view_settings.view_transform = "Raw" if "Raw" in [i.name for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Standard"
    c = bpy.data.cameras.new("cam")
    o = bpy.data.objects.new("cam", c)
    sc.collection.objects.link(o)
    sc.camera = o
    c.sensor_fit, c.angle, c.clip_start, c.clip_end = "VERTICAL", cam["fovy"], 0.02, 40
    from mathutils import Matrix
    turn = lambda a: np.asarray(a, float) @ C                                                          # file axes -> engine axes
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = turn(cam["right"]), turn(cam["up"]), -turn(cam["into"]), turn(cam["eye"])
    o.matrix_world = Matrix(M.tolist())
    mats = {}
    for ob, k in made:                                             # colour = normal / 2 + 0.5, blue channel of a second picture = which part
        for what in ("normal", "id"):
            if (what, k) in mats:
                continue
            m = bpy.data.materials.new(f"{what}{k}")
            m.use_nodes = True
            nt = m.node_tree
            nt.nodes.clear()
            e, end = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
            nt.links.new(e.outputs[0], end.inputs[0])
            if what == "normal":
                g, v = nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeVectorMath")
                v.operation = "MULTIPLY_ADD"
                v.inputs[1].default_value = v.inputs[2].default_value = (.5, .5, .5)
                back, mix = nt.nodes.new("ShaderNodeVectorMath"), nt.nodes.new("ShaderNodeMix")       # Blender turns the normal of a back side round; the viewer bends it instead
                back.operation = "SCALE"
                back.inputs[3].default_value = -1
                mix.data_type = "VECTOR"
                nt.links.new(g.outputs["Normal"], back.inputs[0])
                nt.links.new(g.outputs["Backfacing"], mix.inputs[0])
                nt.links.new(g.outputs["Normal"], mix.inputs[4])
                nt.links.new(back.outputs[0], mix.inputs[5])
                nt.links.new(mix.outputs[1], v.inputs[0])
                nt.links.new(v.outputs[0], e.inputs[0])
            else:
                e.inputs[0].default_value = ((k + 1) / 32, 0, 0, 1)
            mats[(what, k)] = m
    pic = []
    for what in ("normal", "id"):
        for ob, k in made:
            ob.data.materials.clear()
            ob.data.materials.append(mats[(what, k)])
            for p in ob.data.polygons:
                p.material_index = 0
        sc.render.filepath = str(out / f"_{what}.exr")
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(sc.render.filepath)
        im.colorspace_settings.name = "Non-Color"
        a = np.empty(im.size[0] * im.size[1] * 4, np.float32)
        im.pixels.foreach_get(a)
        pic.append(a.reshape(im.size[1], im.size[0], 4)[::-1])
        Path(sc.render.filepath).unlink()
    seen = pic[1][..., 3] > .5
    n = (pic[0][..., :3] * 2 - 1) @ C.T
    return np.where(seen[..., None], n, 0), np.where(seen, np.rint(pic[1][..., 0] * 32) - 1, -1).astype(int)


def picture(n, ids, cam, parts):
    """Normals -> the viewer's picture: (h, w, 3) in 0..255, and the share of the body in every pixel."""
    h, w = ids.shape
    ty = np.tan(cam["fovy"] / 2)
    y, x = (1 - (np.arange(h) + .5) / h * 2) * ty, ((np.arange(w) + .5) / w * 2 - 1) * ty * w / h
    v = -(np.asarray(cam["into"])[None, None] + x[None, :, None] * np.asarray(cam["right"]) + y[:, None, None] * np.asarray(cam["up"]))
    v /= np.linalg.norm(v, axis=-1, keepdims=True)
    img = np.broadcast_to(np.asarray(cam["background"], float), (h, w, 3)).copy()
    for k, p in enumerate(parts):
        m = ids == k
        if m.any():
            img[m] = viewer_light(n[m], v[m], np.asarray(p["colour"], float), p["rough"], cam["right"], cam["into"])
    small = lambda a: a.reshape(h // SS, SS, w // SS, SS, -1).mean((1, 3))
    return small(img) * 255, small((ids == 0).astype(float))[..., 0]


# ------------------------------------------------------------------ the surfaces
def static_objects(case, t, parts, smooth):
    """The posed surface of the case with its stored polygons; ``smooth``: None = shading flags of the source."""
    st = case.stage

    def build(bpy):
        made = []
        for m in [st.body, *case.others]:
            P, vis = st.positions(t, m), np.zeros(len(m.tris), bool)
            vis[st.visible_tris(m)] = True
            keep = np.zeros(len(m.poly_start), bool)
            keep[m.tri_poly[vis]] = True
            faces = [m.loop_v[a:a + n].tolist() for a, n in zip(m.poly_start[keep], m.poly_total[keep])]
            me = bpy.data.meshes.new(m.name)
            me.from_pydata(P.tolist(), [], faces)
            me.polygons.foreach_set("use_smooth", np.asarray(m.poly_smooth[keep] if smooth is None else np.full(keep.sum(), smooth), bool))
            me.update()
            ob = bpy.data.objects.new(m.name, me)
            bpy.context.scene.collection.objects.link(ob)
            made.append((ob, [p["name"] for p in parts].index(m.name)))
        return made
    return build


def imported_objects(glb, t, fps, parts, join=False):
    """``join``: Blender puts points back together that the file has to store twice along the borders of a picture (Blender's own option, off by default)."""
    def build(bpy):
        bpy.context.scene.render.fps, bpy.context.scene.render.fps_base = int(round(fps)), 1.0
        bpy.ops.import_scene.gltf(filepath=str(glb), merge_vertices=join)
        for d in list(bpy.data.objects) + [k for k in bpy.data.shape_keys]:
            ad = d.animation_data
            for tr in (ad.nla_tracks if ad else ()):
                tr.mute = False
        a = int(np.floor(t))
        bpy.context.scene.frame_set(a + imported_objects.first, subframe=t - a)
        names = [p["name"] for p in parts]
        made = []
        for o in [o for o in bpy.data.objects if o.type == "MESH"]:
            k = next((i for i, n in enumerate(names) if o.name == n or o.data.name == n or o.name.startswith(n)), None)
            if k is None:
                o.hide_render = True
            else:
                made.append((o, k))
        return made
    return build


imported_objects.first = 0


# ------------------------------------------------------------------ numbers
def seams(glb, t):
    """Edges shared by two triangles where the two triangles shade the same point differently (degrees)."""
    p = GlbPlayer(glb)
    out = {}
    for s in p.surfaces(t):
        P, N, T = s["P"], s["N"], s["T"]
        key = np.unique(np.round(P, 7), axis=0, return_inverse=True)[1].ravel()
        E, n = {}, np.linalg.norm(N, axis=1)
        he = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
        kk = key[he]
        flip = kk[:, 0] > kk[:, 1]
        he = np.where(flip[:, None], he[:, ::-1], he)
        kk = np.sort(kk, 1)
        o = np.lexsort((kk[:, 1], kk[:, 0]))
        same = (kk[o][1:] == kk[o][:-1]).all(1)
        a, b = he[o][:-1][same], he[o][1:][same]
        ang = np.maximum(*[mo.angle_deg(N[a[:, i]], N[b[:, i]]) for i in (0, 1)])
        out[s["name"]] = {"vertices": int(len(P)), "points_of_the_surface": int(key.max() + 1), "shared_edges": int(len(a)), "edges_with_a_jump_over_1_deg_%": round(float(100 * (ang > 1).mean()), 2), "jump_p95_deg": round(float(np.percentile(ang, 95)), 2)}
    return out


def jumps(img, inside):
    """How abruptly brightness changes between neighbouring pixels inside the body: RMS of the second difference, in levels of 255."""
    g = img @ np.array([.299, .587, .114])
    d = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(np.sqrt(np.mean(np.clip(d[inside[1:-1, 1:-1]], -60, 60) ** 2)))


def eroded(m, k):
    for _ in range(k):
        m = m & np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1)
    return m


def shot(page, glb, plan, out):
    (out / "_plan.json").write_text(json.dumps(plan))
    r = subprocess.run(["node", str(ROOT / "viewer" / "shot.cjs"), str(page), str(glb), str(out / "_plan.json")], capture_output=True, text=True, timeout=180)
    (out / "_plan.json").unlink()
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-600:])
    return json.loads(r.stdout)


def averaged(path, cam):
    """A picture taken SS times finer, brought to normal size; the file is replaced by the small one."""
    im = Image.open(path).convert("RGB")
    if im.size != (cam["width"] * SS, cam["height"] * SS):
        raise RuntimeError(f"the page drew {im.size}, expected {SS} x {(cam['width'], cam['height'])}")
    a = np.asarray(im, float).reshape(cam["height"], SS, cam["width"], SS, 3).mean((1, 3))
    Image.fromarray(np.rint(a).astype(np.uint8)).save(path)
    return a


def main(a):
    old = a[a.index("--old") + 1:a.index("--old") + 3] if "--old" in a else None
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    case_file, glb, out, t0 = a[0], Path(a[1]), Path(a[2]), time.time()
    out.mkdir(parents=True, exist_ok=True)
    t, page = float(opt.get("frame", 45)), Path(opt.get("page", ROOT / "viewer" / "hgpt_viewer.html"))
    case = Case.load(case_file)
    parts = [{"name": m.name, "colour": SKIN[m.role][0], "rough": SKIN[m.role][1]} for m in [case.stage.body, *case.others]]
    plan = {"width": int(opt.get("width", 1000)), "height": int(opt.get("height", 900)),
            "shots": [{"frame": t, "angle": opt.get("angle", "front34R"), "area": opt.get("area", "shoulders"), "plain": parts, "png": str(out / "viewer.png")}]}
    cam = shot(page, glb, plan, out)[0]
    plan["scale"] = SS                                               # as many samples per pixel as the Blender pictures get
    img = {"viewer_one_sample": np.asarray(Image.open(out / "viewer.png").convert("RGB"), float)}
    shot(page, glb, plan, out)
    img["viewer"] = averaged(out / "viewer.png", cam)
    share = None
    fps = float(case.motion.get("fps", 24))
    for n, b in (("blender_stored", static_objects(case, t, parts, None)), ("blender_smooth", static_objects(case, t, parts, True)), ("reimported", imported_objects(glb, t, fps, parts)),
                 ("reimported_joined", imported_objects(glb, t, fps, parts, True))):
        img[n], q = picture(*blender_normals(b, cam, out), cam, parts)
        share = q if share is None else np.minimum(share, q)
        Image.fromarray(np.rint(img[n]).astype(np.uint8)).save(out / f"{n}.png")
    if old:
        before = Case.load(old[0])
        plan["shots"][0].update(png=str(out / "old_viewer.png"), plain=[{"name": m.name, "colour": SKIN[m.role][0], "rough": SKIN[m.role][1]} for m in [before.stage.body, *before.others]])
        shot(page, old[1], plan, out)
        img["old_viewer"] = averaged(out / "old_viewer.png", cam)
    inside = eroded(share > .999, 3)
    rep = {"format": "hgpt.shading/1", "model": case.label, "frame": t, "angle": cam["angle"], "area": cam["area"], "body_pixels_compared": int(inside.sum()),
           "source_polygons_smooth": {m.name: f"{int(m.poly_smooth.sum())} of {len(m.poly_smooth)}" for m in [case.stage.body, *case.others]}, "pictures": {}, "normals_in_the_file": {"new": seams(glb, t / fps)}}
    if old:
        rep["normals_in_the_file"]["old"] = seams(old[1], t / fps)
    base = jumps(img["blender_smooth"], inside)
    for n, im in img.items():
        d = np.abs(im - img["viewer"]).max(-1)[inside]
        rep["pictures"][n] = {"from_viewer_mean": round(float(d.mean()), 2), "from_viewer_p99": round(float(np.percentile(d, 99)), 1), "brightness_jumps": round(jumps(im, inside), 2), "jumps_relative_to_smooth": round(jumps(im, inside) / base, 2)}
    label = {"blender_stored": "Blender, shading as stored", "blender_smooth": "Blender, smooth", "reimported": "Exported file in Blender", "reimported_joined": "The same, seam points joined", "viewer": "The viewer", "old_viewer": "v0.2 file in the viewer"}
    order = [k for k in ("old_viewer", "blender_stored", "blender_smooth", "reimported", "reimported_joined", "viewer") if k in img]
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists() else ImageFont.load_default()
    h, w = img["viewer"].shape[:2]
    sheet = Image.new("RGB", (w * len(order) + 6 * (len(order) - 1), h + 40), (255, 255, 255))
    dr = ImageDraw.Draw(sheet)
    for i, k in enumerate(order):
        sheet.paste(Image.fromarray(np.rint(img[k]).astype(np.uint8)), (i * (w + 6), 40))
        dr.text((i * (w + 6) + 8, 8), label[k], fill=(30, 30, 30), font=font)
    sheet.save(out / "sheet.png")
    rep["seconds"] = round(time.time() - t0, 1)
    (out / "shading.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "normals_in_the_file"}, indent=1))
    print(json.dumps(rep["normals_in_the_file"]))


if __name__ == "__main__":
    main(sys.argv[1:])
