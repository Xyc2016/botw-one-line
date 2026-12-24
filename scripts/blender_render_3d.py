#!/usr/bin/env python3
"""
Render 2 Real Nintendo 3D Architecture Flythroughs in Blender 4.2 Cycles (24fps, 960x540 -> crisp 1080p):
  1. Hyrule Castle (castle.obj + 5 pillar.obj instances) — 144 frames (6.0s)
  2. Temple of Time (temple.obj) — 120 frames (5.0s)
Original Sheikah Slate moonlit slate-blue stone + glowing Sheikah Cyan (#29E3FF) 3D path + Amber Gold (◆) nodes!
"""

import math
import os
import sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import MODELS_OUT_DIR, BUILD_DIR, ensure_dirs
ensure_dirs()
SAVE_BLEND = "--save-blend" in sys.argv

MODEL_DIR = str(MODELS_OUT_DIR)
CASTLE_DIR = str(BUILD_DIR / "frames_3d_castle")
TEMPLE_DIR = str(BUILD_DIR / "frames_3d_temple")
os.makedirs(CASTLE_DIR, exist_ok=True)
os.makedirs(TEMPLE_DIR, exist_ok=True)

def make_em(name, rgb, strength=2.6):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*rgb, 1.0)
    e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs["Emission"], o.inputs["Surface"])
    return m

def make_sheikah_stone():
    mat = bpy.data.materials.new("SheikahSlateStone")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.80
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Normal"], sep.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.40
    ramp.color_ramp.elements[0].color = (0.12, 0.17, 0.24, 1.0)
    ramp.color_ramp.elements[1].position = 0.84
    ramp.color_ramp.elements[1].color = (0.82, 0.89, 0.96, 1.0)
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])

    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 4
    ao.inputs["Distance"].default_value = 7.0
    nt.links.new(ramp.outputs["Color"], ao.inputs["Color"])

    ao_pow = nt.nodes.new("ShaderNodeMath")
    ao_pow.operation = 'POWER'
    ao_pow.inputs[1].default_value = 1.9
    nt.links.new(ao.outputs["AO"], ao_pow.inputs[0])

    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = 'RGBA'
    mix_ao.blend_type = 'MULTIPLY'
    mix_ao.inputs["Factor"].default_value = 0.88
    nt.links.new(ramp.outputs["Color"], mix_ao.inputs["A"])
    nt.links.new(ao_pow.outputs["Value"], mix_ao.inputs["B"])
    nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
    return mat

def setup_base_scene(n_frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = n_frames
    scene.render.fps = 24

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 6
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.cycles.volume_bounces = 0

    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    scene.render.image_settings.file_format = 'PNG'

    scene.view_settings.view_transform = 'Filmic'
    try:
        scene.view_settings.look = 'High Contrast'
    except Exception:
        pass
    scene.view_settings.exposure = -0.10
    return scene

def setup_world_and_comp(scene, radius):
    world = bpy.data.worlds.new("SheikahSky")
    scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    wo = wnt.nodes.new("ShaderNodeOutputWorld")
    wb = wnt.nodes.new("ShaderNodeBackground")
    wb.inputs["Color"].default_value = (0.09, 0.15, 0.22, 1.0)
    wb.inputs["Strength"].default_value = 0.90
    wnt.links.new(wb.outputs["Background"], wo.inputs["Surface"])

    sun = bpy.data.lights.new("MoonSun", type='SUN')
    sun.energy = 4.4
    sun.color = (0.92, 0.96, 1.0)
    sun.angle = math.radians(1.5)
    sobj = bpy.data.objects.new("MoonSun", sun)
    sobj.rotation_euler = (math.radians(46), math.radians(-18), math.radians(38))
    scene.collection.objects.link(sobj)

    scene.view_layers[0].use_pass_mist = True
    world.mist_settings.start = radius * 1.4
    world.mist_settings.depth = radius * 4.5
    world.mist_settings.falloff = 'QUADRATIC'

    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    rl = cnt.nodes.new("CompositorNodeRLayers")
    comp = cnt.nodes.new("CompositorNodeComposite")

    mmix = cnt.nodes.new("CompositorNodeMixRGB")
    mmix.inputs[2].default_value = (0.07, 0.13, 0.20, 1.0)
    mmul = cnt.nodes.new("CompositorNodeMath")
    mmul.operation = 'MULTIPLY'
    mmul.inputs[1].default_value = 0.72
    cnt.links.new(rl.outputs["Mist"], mmul.inputs[0])
    cnt.links.new(mmul.outputs["Value"], mmix.inputs["Fac"])
    cnt.links.new(rl.outputs["Image"], mmix.inputs[1])

    glare = cnt.nodes.new("CompositorNodeGlare")
    glare.glare_type = 'FOG_GLOW'
    glare.quality = 'MEDIUM'
    glare.threshold = 1.4
    glare.size = 6
    glare.mix = -0.25
    cnt.links.new(mmix.outputs["Image"], glare.inputs["Image"])
    cnt.links.new(glare.outputs["Image"], comp.inputs["Image"])

def render_landmark_flythrough(obj_file, out_dir, n_frames, add_pillars=False, cam_cfg=None):
    scene = setup_base_scene(n_frames)
    mat_stone = make_sheikah_stone()

    bpy.ops.wm.obj_import(filepath=os.path.join(MODEL_DIR, obj_file))
    objs = list(bpy.context.selected_objects)

    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != 'MESH':
            continue
        o.data.materials.clear()
        o.data.materials.append(mat_stone)
        for corner in o.bound_box:
            wc = o.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wc.x); min_v.y = min(min_v.y, wc.y); min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x); max_v.y = max(max_v.y, wc.y); max_v.z = max(max_v.z, wc.z)

    center = (min_v + max_v) * 0.5
    size = max_v - min_v
    radius = max(size.x, size.y, size.z) * 0.5

    if add_pillars:
        bpy.ops.wm.obj_import(filepath=os.path.join(MODEL_DIR, "pillar.obj"))
        pole_objs = list(bpy.context.selected_objects)
        mat_pole = bpy.data.materials.new("SheikahPillar")
        mat_pole.use_nodes = True
        mat_pole.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.06, 0.10, 0.14, 1.0)
        for idx, ang_deg in enumerate([15, 87, 159, 231, 303]):
            rad = math.radians(ang_deg)
            px = center.x + math.cos(rad) * radius * 1.12
            py = center.y + math.sin(rad) * radius * 1.12
            pz = min_v.z + 5.0
            for po in pole_objs:
                if po.type != 'MESH':
                    continue
                dup = po if idx == 0 else po.copy()
                if idx > 0:
                    scene.collection.objects.link(dup)
                dup.data.materials.clear()
                dup.data.materials.append(mat_pole)
                dup.location = (px, py, pz)
                dup.scale = (0.65, 0.65, 0.65)
                dup.rotation_euler = (math.radians(90), 0.0, rad + math.radians(90))

    # Matte slate ground
    bpy.ops.mesh.primitive_plane_add(size=radius * 14, location=(center.x, center.y, min_v.z + 0.8))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("SlateGround")
    gmat.use_nodes = True
    gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.12, 0.17, 0.23, 1.0)
    gmat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.95
    ground.data.materials.append(gmat)

    # Animated Sheikah Cyan 3D path + Amber Gold diamond beacons
    cyan_mat = make_em("SheikahCyanPath", (0.12, 0.88, 1.0), strength=2.6)
    amber_mat = make_em("TempleAmberNode", (1.0, 0.66, 0.10), strength=2.8)

    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    pts = []
    for k in range(36):
        u = k / 35.0
        ang = -1.5 + u * 5.0
        r = radius * (0.76 - u * 0.60)
        qx = center.x + math.cos(ang) * r
        qy = center.y + math.sin(ang) * r
        hit, loc, norm, idx, obj, mw = scene.ray_cast(deps, Vector((qx, qy, max_v.z + 30.0)), Vector((0, 0, -1)))
        if hit:
            pts.append(loc + Vector((0, 0, radius * 0.016)))

    cdata = bpy.data.curves.new("SheikahPathCurve", type='CURVE')
    cdata.dimensions = '3D'
    cdata.bevel_depth = radius * 0.0065
    cdata.bevel_resolution = 4
    cdata.bevel_factor_mapping_end = 'SPLINE'
    sp = cdata.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for i, pt in enumerate(pts):
        sp.points[i].co = (pt.x, pt.y, pt.z, 1.0)
    cobj = bpy.data.objects.new("SheikahPath3D", cdata)
    cobj.data.materials.append(cyan_mat)
    scene.collection.objects.link(cobj)

    cdata.bevel_factor_end = 0.06
    cdata.keyframe_insert(data_path="bevel_factor_end", frame=1)
    cdata.bevel_factor_end = 1.0
    cdata.keyframe_insert(data_path="bevel_factor_end", frame=n_frames)
    for fc in cdata.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'

    for i, pt in enumerate(pts):
        if i % 2 != 0 and i != len(pts) - 1:
            continue
        af = max(1, int(1 + (i / max(1, len(pts) - 1)) * (n_frames - 1)))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=radius * 0.016, location=pt)
        nd = bpy.context.active_object
        nd.scale = (1.0, 1.0, 1.4)
        nd.data.materials.append(amber_mat)
        if af > 1:
            nd.scale = (0.001, 0.001, 0.001)
            nd.keyframe_insert(data_path="scale", frame=max(1, af - 1))
            nd.scale = (1.0, 1.0, 1.4)
            nd.keyframe_insert(data_path="scale", frame=min(n_frames, af + 3))

    setup_world_and_comp(scene, radius)

    cam_d = bpy.data.cameras.new("CinemaCam")
    cam_d.lens = cam_cfg["lens"]
    cam_d.clip_end = radius * 30
    cam_o = bpy.data.objects.new("CinemaCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    for fr in range(1, n_frames + 1):
        u = (fr - 1) / (n_frames - 1)
        ease = u * u * (3 - 2 * u)
        ang = cam_cfg["ang0"] + ease * cam_cfg["dang"]
        dist = radius * (cam_cfg["dist0"] + ease * cam_cfg["ddist"])
        cz = center.z + radius * (cam_cfg["z0"] + ease * cam_cfg["dz"])
        cam_pos = Vector((center.x + math.cos(ang) * dist, center.y + math.sin(ang) * dist, cz))
        target = Vector((center.x, center.y, center.z + size.z * (cam_cfg["tz0"] + ease * cam_cfg["dtz"])))
        cam_o.location = cam_pos
        cam_o.rotation_euler = (target - cam_pos).to_track_quat('-Z', 'Y').to_euler()
        cam_o.keyframe_insert(data_path="location", frame=fr)
        cam_o.keyframe_insert(data_path="rotation_euler", frame=fr)

    scene.render.filepath = os.path.join(out_dir, "f_")
    print(f"Rendering {n_frames} frames of {obj_file} -> {out_dir}")
    if SAVE_BLEND:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "scene.blend"))
    bpy.ops.render.render(animation=True)

if __name__ == "__main__":
    # Shot 2A: Real Nintendo Hyrule Castle (6.0s @ 24fps = 144 frames)
    render_landmark_flythrough(
        "castle.obj",
        CASTLE_DIR,
        n_frames=144,
        add_pillars=True,
        cam_cfg={"lens": 40.0, "ang0": -1.0, "dang": 1.25, "dist0": 1.90, "ddist": -0.45, "z0": 0.45, "dz": 0.65, "tz0": 0.02, "dtz": 0.16},
    )
    # Shot 2B: Real Nintendo Temple of Time (5.0s @ 24fps = 120 frames)
    render_landmark_flythrough(
        "temple.obj",
        TEMPLE_DIR,
        n_frames=120,
        add_pillars=False,
        cam_cfg={"lens": 38.0, "ang0": -0.8, "dang": 1.10, "dist0": 2.05, "ddist": -0.35, "z0": 0.72, "dz": 0.28, "tz0": -0.05, "dtz": 0.10},
    )
    print("ALL FULL-VIDEO 3D LANDMARK FLYTHROUGHS COMPLETE!")
