"""Real-scale procedural bikes. Blender frame: +Z up, bike faces +Y, ground at z = 0.

Node layout (names are read by the client, see docs/art-guide.md):
  bike_<id>                      root at ground, midway between the tyre contact points
    body_lod0..2                 frame, engine, tank, seat, bodywork
    fork                         at the top of the steering head, +Z along the steering axis
      fork_lod0..2               upper tubes, clamps, bars, headlamp (turn with steering)
      fork_lower                 slides along the fork axis with front suspension
        fork_lower_lod0..2       sliders, front fender, calipers
        wheel_F                  front axle; wheel_F_lod0..2 spin about X
    swingarm                     at the swingarm pivot; rotates with rear suspension
      swingarm_lod0..2
      wheel_R                    rear axle
    socket_*                     seat, hands, feet, nitro, exhaust, lamps
    upgrade_nitro_1..3           bottles shown by upgrade level
"""
import math

import bpy
from mathutils import Euler, Matrix, Vector

from srlib import materials, shapes
from srlib.scene import empty, join, make_lods, mesh_object, set_props
from generators import bike_parts as bp

LOD_DISTANCES = [0, 15, 45]


def node(name, location, rotation=(0, 0, 0), parent=None):
    """Empty placed by world transform."""
    obj = empty(name, parent=parent, size=0.05)
    bpy.context.view_layer.update()
    obj.matrix_world = Matrix.Translation(Vector(location)) @ Euler(rotation, "XYZ").to_matrix().to_4x4()
    bpy.context.view_layer.update()
    return obj


def socket(name, location, parent, rotation=(0, 0, 0)):
    return node(f"socket_{name}", location, rotation, parent)


def world(name, bm, mat, smooth=35):
    """Mesh built in world coordinates, to be joined into a part later."""
    return mesh_object(name, bm, mat, None, smooth)


def finish(parts, base, parent):
    return make_lods(join(parts, f"{base}_lod0", parent), base, parent=parent)


def nitro_upgrades(root, location, m):
    """Three bottle sizes at the nitro socket; the client shows the one for the installed level."""
    sock = socket("nitro", location, root)
    bottle_mat = materials.pbr("M_nitro", (0.03, 0.18, 0.6), metallic=0.6, roughness=0.25, coat=1.0)
    for level, (r, length) in enumerate([(0.035, 0.22), (0.042, 0.28), (0.05, 0.34)], start=1):
        bottle = mesh_object("bottle", shapes.cylinder(r, length, 16, "Y", bevel=0.01), bottle_mat, sock, 30)
        valve = mesh_object("valve", shapes.cylinder(0.012, 0.04, 8, "Y", location=(0, length / 2 + 0.02, 0)), m["chrome"], sock, 30)
        join([bottle, valve], f"upgrade_nitro_{level}", sock)


def root_node(bike):
    root = empty(f"bike_{bike['id']}", size=0.3)
    set_props(root, asset_type="bike", bike_id=bike["id"], seat_pose=bike["seatPose"], lod_distances=LOD_DISTANCES,
              wheelbase=bike["wheelbase"], wheel_radius_front=bike["wheelRadiusFront"], wheel_radius_rear=bike["wheelRadiusRear"])
    return root


# ---------------------------------------------------------------------------------------------------------------
# Sparrow 110: underbone step-through commuter.
# ---------------------------------------------------------------------------------------------------------------
def sparrow(bike):
    m = materials.library()
    paint = m["paint"]
    root = root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(27)
    fork_len = 0.63
    head = bp.rake_point(front, rake, fork_len)  # (y, z) of the top of the steering head
    axis = Vector((0, -math.sin(rake), math.cos(rake)))

    # --- body -------------------------------------------------------------------------------------------------
    body = []
    # leg shield: a curved panel wrapping the steering column
    def shield(u, v):
        x = (u - 0.5) * (0.36 + 0.12 * (1 - v))
        z = 0.40 + 0.50 * v
        y = head[0] - 0.02 - (z - 0.40) * 0.18 + 0.55 * x * x - 0.05
        return (x, y, z)
    body.append(world("shield", shapes.sheet(shield, 14, 8, 0.012), paint))
    # inner shield (black plastic) slightly behind
    def shield_in(u, v):
        x, y, z = shield(u, v)
        return (x * 0.94, y - 0.06, z)
    body.append(world("shield_in", shapes.sheet(shield_in, 10, 6, 0.006), m["plastic_black"]))
    # floor tunnel (underbone) from shield bottom back under the seat
    tunnel = shapes.loft([
        (head[0] - 0.12, shapes.superellipse(0.20, 0.10, 3, 16, (0, 0.44))),
        (0.05, shapes.superellipse(0.18, 0.10, 3, 16, (0, 0.43))),
        (-0.08, shapes.superellipse(0.24, 0.22, 3, 16, (0, 0.52))),
    ])
    body.append(world("tunnel", tunnel, paint))
    # rear body (side covers, tail) under the seat
    rear_body = shapes.loft([
        (-0.06, shapes.superellipse(0.26, 0.26, 3.2, 20, (0, 0.6))),
        (-0.30, shapes.superellipse(0.30, 0.30, 3.2, 20, (0, 0.6))),
        (-0.62, shapes.superellipse(0.26, 0.20, 3.2, 20, (0, 0.66))),
        (-0.86, shapes.superellipse(0.16, 0.10, 3.0, 20, (0, 0.71))),
    ])
    body.append(world("rear_body", rear_body, paint))
    # seat
    seat = shapes.loft([
        (0.02, shapes.superellipse(0.20, 0.06, 2.6, 16, (0, 0.765))),
        (-0.12, shapes.superellipse(0.28, 0.09, 2.6, 16, (0, 0.78))),
        (-0.50, shapes.superellipse(0.26, 0.09, 2.6, 16, (0, 0.785))),
        (-0.66, shapes.superellipse(0.18, 0.06, 2.6, 16, (0, 0.78))),
    ])
    body.append(world("seat", seat, m["seat"]))
    # tail lamp + plate
    body.append(world("tail_lamp", shapes.cube((0.13, 0.04, 0.06), (0, -0.88, 0.71), bevel=0.012), m["tail_lamp"]))
    body.append(world("plate", shapes.cube((0.18, 0.006, 0.11), (0, -0.92, 0.58), bevel=0.004), materials.pbr("M_plate", (0.85, 0.85, 0.8), roughness=0.4)))
    body.append(world("plate_bracket", shapes.cube((0.04, 0.12, 0.012), (0, -0.87, 0.64)), m["black_metal"]))
    # rear rack
    rack = shapes.tube([(-0.12, -0.50, 0.80), (-0.12, -0.84, 0.80), (0.12, -0.84, 0.80), (0.12, -0.50, 0.80)], 0.009, 6, smooth=2, caps=True)
    rack = shapes.merge(rack, shapes.tube([(-0.12, -0.84, 0.80), (-0.10, -0.80, 0.70)], 0.008, 6, 1),
                        shapes.tube([(0.12, -0.84, 0.80), (0.10, -0.80, 0.70)], 0.008, 6, 1),
                        shapes.tube([(-0.12, -0.67, 0.80), (0.12, -0.67, 0.80)], 0.007, 6, 1))
    body.append(world("rack", rack, m["chrome"]))
    # rear mudguard
    guard = shapes.revolve_arc([(rr + 0.03, -0.055), (rr + 0.04, 0.0), (rr + 0.03, 0.055)], 95, 175, 12, "X", (0, rear[0], rear[1]))
    body.append(world("rear_guard", guard, m["plastic_black"]))
    # engine: crankcase, horizontal cylinder with fins, head
    body.append(world("crankcase", shapes.cube((0.22, 0.26, 0.22), (0, -0.13, 0.32), bevel=0.04, segments=3), m["engine"]))
    body.append(world("clutch_cover", shapes.cylinder(0.085, 0.04, 20, "X", location=(0.12, -0.14, 0.31), bevel=0.01), m["alloy"]))
    body.append(world("stator_cover", shapes.cylinder(0.075, 0.03, 20, "X", location=(-0.115, -0.16, 0.30), bevel=0.01), m["engine"]))
    cyl = shapes.cylinder(0.052, 0.16, 16, "Y", location=(0, 0.04, 0.34))
    for i in range(6):
        cyl = shapes.merge(cyl, shapes.cylinder(0.068, 0.008, 16, "Y", location=(0, -0.02 + i * 0.022, 0.34)))
    body.append(world("cylinder", cyl, m["engine"]))
    body.append(world("cyl_head", shapes.cube((0.13, 0.06, 0.12), (0, 0.15, 0.34), bevel=0.02), m["engine"]))
    # frame backbone (mostly hidden) and footpeg bar
    body.append(world("backbone", shapes.tube([(0, head[0] - 0.02, head[1] - 0.10), (0, head[0] - 0.12, 0.55), (0, 0.0, 0.47), (0, -0.25, 0.55), (0, -0.70, 0.70)], 0.028, 10, 3), m["black_metal"]))
    pegs = shapes.cylinder(0.008, 0.42, 8, "X", location=(0, -0.02, 0.27))
    for sx in (-1, 1):
        pegs = shapes.merge(pegs, shapes.cylinder(0.016, 0.09, 10, "X", location=(sx * 0.19, -0.02, 0.27)))
    body.append(world("pegs", pegs, m["rubber"]))
    # exhaust: header under the engine, muffler on the right
    header = shapes.tube([(0.02, 0.20, 0.30), (0.03, 0.18, 0.18), (0.08, 0.0, 0.17), (0.13, -0.30, 0.24), (0.15, -0.40, 0.28)], 0.017, 10, 4)
    body.append(world("header", header, m["chrome"]))
    muffler = shapes.revolve([(0.0, -0.48), (0.035, -0.47), (0.047, -0.40), (0.047, 0.0), (0.03, 0.03), (0.016, 0.05), (0.0, 0.05)], 18, "Y", location=(0.15, -0.42, 0.29))
    body.append(world("muffler", muffler, m["chrome"]))
    shield_heat = shapes.revolve_arc([(0.055, -0.36), (0.058, -0.2), (0.055, -0.02)], -60, 80, 10, "Y", (0.15, -0.42, 0.29))
    body.append(world("heat_shield", shield_heat, m["black_metal"]))
    # kickstand
    body.append(world("stand", shapes.tube([(-0.10, -0.10, 0.22), (-0.20, -0.16, 0.05)], 0.01, 6, 1), m["black_metal"]))
    finish(body, "body", root)

    # --- fork (steers) ------------------------------------------------------------------------------------------
    fork = node("fork", (0, head[0], head[1]), bp.fork_frame(rake), root)
    hy, hz = head
    fork_parts = []
    spread = 0.075
    for sx in (-1, 1):
        x = sx * spread
        top = Vector((x, hy, hz)) + axis * 0.02
        bottom = Vector((x, hy, hz)) - axis * 0.40
        fork_parts.append(world(f"stanchion{sx}", shapes.tube([top, bottom], 0.016, 10, 1), m["chrome"]))
    fork_parts.append(world("clamp_top", shapes.cube((0.20, 0.06, 0.03), (0, hy - 0.01, hz - 0.01), bevel=0.01, rotation=(rake, 0, 0)), m["black_metal"]))
    bottom_clamp = Vector((0, hy, hz)) - axis * 0.16
    fork_parts.append(world("clamp_bottom", shapes.cube((0.20, 0.06, 0.035), tuple(bottom_clamp), bevel=0.01, rotation=(rake, 0, 0)), m["black_metal"]))
    # bars under a headlamp cowl
    bars_at = (0, hy - 0.06, hz + 0.10)
    bw, brise, bsweep = 0.66, 0.03, 0.08
    for name, bm, mat in [
        ("bars", bp.handlebar(bw, brise, bsweep), m["chrome"]),
        ("grips", bp.grips(bw, brise, bsweep), m["rubber"]),
        ("levers", bp.lever_pair(bw, brise, bsweep), m["alloy"]),
        ("mirrors", bp.mirror_pair(0.40, 0, 0.17), m["black_metal"]),
    ]:
        fork_parts.append(world(name, shapes.transform_bm(bm, bars_at), mat))
    cowl = shapes.loft([
        (hy - 0.16, shapes.superellipse(0.34, 0.10, 3.0, 20, (0, hz + 0.12))),
        (hy + 0.00, shapes.superellipse(0.40, 0.15, 3.0, 20, (0, hz + 0.10))),
        (hy + 0.14, shapes.superellipse(0.26, 0.14, 2.6, 20, (0, hz + 0.07))),
        (hy + 0.20, shapes.superellipse(0.16, 0.10, 2.4, 20, (0, hz + 0.06))),
    ])
    fork_parts.append(world("cowl", cowl, paint))
    shell, lens = bp.headlamp_round(0.065, 0.05)
    fork_parts.append(world("lamp_lens", shapes.transform_bm(lens, (0, hy + 0.20, hz + 0.06), (0.15, 0, 0)), m["lamp"]))
    for sx in (-1, 1):
        fork_parts.append(world(f"blinker{sx}", shapes.cube((0.05, 0.03, 0.03), (sx * 0.17, hy + 0.08, hz + 0.10), bevel=0.01), m["amber"]))
    fork_parts.append(world("speedo", shapes.cube((0.16, 0.05, 0.06), (0, hy - 0.08, hz + 0.19), bevel=0.015, rotation=(-0.6, 0, 0)), m["plastic_black"]))
    finish(fork_parts, "fork", fork)

    lower = node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    low_parts = []
    for sx in (-1, 1):
        x = sx * spread
        a = Vector((x, front[0], front[1])) + Vector((0, 0.02, 0.0))
        b = a + axis * 0.32
        low_parts.append(world(f"slider{sx}", shapes.tube([a, b], 0.024, 12, 1), m["black_metal"]))
    fender = shapes.revolve_arc([(rf + 0.02, -0.05), (rf + 0.03, -0.02), (rf + 0.032, 0.02), (rf + 0.022, 0.05)], 10, 150, 16, "X", (0, front[0], front[1]))
    low_parts.append(world("fender", fender, paint))
    finish(low_parts, "fork_lower", lower)
    wheel_f = node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    bp.wheel(wheel_f, "wheel_F", m, rf, 0.07, 0.065, spokes="wire", drum=True)

    # --- swingarm and rear wheel ---------------------------------------------------------------------------------
    pivot = (-0.10, 0.33)
    arm = node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    arm_parts = []
    for sx in (-1, 1):
        arm_parts.append(world(f"arm{sx}", shapes.tube([(sx * 0.09, pivot[0], pivot[1]), (sx * 0.09, rear[0], rear[1])], 0.018, 10, 1), m["black_metal"]))
        shock_bottom = (sx * 0.12, rear[0] + 0.07, rear[1] + 0.04)
        shock_top = (sx * 0.12, rear[0] + 0.12, 0.70)
        arm_parts.append(world(f"shock{sx}", shapes.tube([shock_bottom, shock_top], 0.014, 8, 1), m["chrome"]))
        d = Vector(shock_top) - Vector(shock_bottom)
        spring = shapes.helix(0.026, d.length * 0.6, 7, 0.0045, 10, 5)
        rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_euler()
        arm_parts.append(world(f"spring{sx}", shapes.transform_bm(spring, Vector(shock_bottom) + d * 0.2, rot), m["black_metal"]))
    chain_case = shapes.cube((0.03, wb / 2 - 0.05, 0.10), (-0.095, (pivot[0] + rear[0]) / 2, (pivot[1] + rear[1]) / 2), bevel=0.02)
    arm_parts.append(world("chain_case", chain_case, m["plastic_black"]))
    finish(arm_parts, "swingarm", arm)
    wheel_r = node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    bp.wheel(wheel_r, "wheel_R", m, rr, 0.08, 0.065, spokes="wire", drum=True)

    # --- sockets -------------------------------------------------------------------------------------------------
    socket("seat", (0, -0.22, 0.79), root)
    grip_y, grip_z = bars_at[1] - bsweep, bars_at[2] + brise
    socket("hand_L", (-bw / 2 + 0.06, grip_y, grip_z), fork)
    socket("hand_R", (bw / 2 - 0.06, grip_y, grip_z), fork)
    socket("foot_L", (-0.19, -0.02, 0.29), root)
    socket("foot_R", (0.19, -0.02, 0.29), root)
    socket("exhaust", (0.15, -0.90, 0.29), root)
    socket("headlight", (0, hy + 0.22, hz + 0.06), fork)
    socket("taillight", (0, -0.90, 0.71), root)
    nitro_upgrades(root, (-0.17, -0.45, 0.45), m)
    return root


# ---------------------------------------------------------------------------------------------------------------
# Striker 900: naked streetfighter, parallel twin, upside-down fork, alloy wheels.
# ---------------------------------------------------------------------------------------------------------------
def striker(bike):
    m = materials.library()
    paint = m["paint"]
    gold = materials.pbr("M_gold_anodised", (0.85, 0.55, 0.12), metallic=1.0, roughness=0.25)
    frame_mat = materials.pbr("M_frame", (0.03, 0.03, 0.032), metallic=0.0, roughness=0.35, coat=0.6)
    root = root_node(bike)
    wb, rf, rr = bike["wheelbase"], bike["wheelRadiusFront"], bike["wheelRadiusRear"]
    front = (wb / 2, rf)
    rear = (-wb / 2, rr)
    rake = math.radians(25)
    fork_len = 0.72
    head = bp.rake_point(front, rake, fork_len)
    hy, hz = head
    axis = Vector((0, -math.sin(rake), math.cos(rake)))
    pivot = (-0.30, 0.47)

    body = []
    # tank: sculpted, wide at the knees
    tank = shapes.loft([
        (hy - 0.02, shapes.superellipse(0.22, 0.14, 2.6, 24, (0, hz - 0.06))),
        (hy - 0.12, shapes.superellipse(0.38, 0.24, 2.8, 24, (0, hz - 0.08))),
        (hy - 0.30, shapes.superellipse(0.42, 0.26, 3.0, 24, (0, hz - 0.12))),
        (hy - 0.44, shapes.superellipse(0.36, 0.22, 3.0, 24, (0, hz - 0.15))),
        (hy - 0.54, shapes.superellipse(0.26, 0.16, 2.8, 24, (0, hz - 0.18))),
    ])
    body.append(world("tank", tank, paint))
    body.append(world("tank_cap", shapes.cylinder(0.04, 0.012, 16, "Z", location=(0, hy - 0.16, hz + 0.045)), m["alloy"]))
    # radiator shrouds: lofted side pods from the tank front down past the radiator
    for sx in (-1, 1):
        def pod(w, h, x, z):
            return [(sx * x + px, pz) for px, pz in shapes.superellipse(w, h, 2.8, 14, (0, z))]
        body.append(world(f"shroud{sx}", shapes.loft([
            (hy + 0.00, pod(0.05, 0.16, 0.16, hz - 0.20)),
            (hy - 0.12, pod(0.07, 0.24, 0.19, hz - 0.24)),
            (hy - 0.26, pod(0.05, 0.16, 0.20, hz - 0.22)),
        ]), paint))
    # radiator
    body.append(world("radiator", shapes.cube((0.34, 0.05, 0.30), (0, hy - 0.06, 0.62), bevel=0.01, rotation=(0.25, 0, 0)), m["black_metal"]))
    # trellis frame: twin top and bottom rails per side with diagonals
    steer_top, steer_bot = (hy - 0.03, hz - 0.08), (hy - 0.08, hz - 0.30)
    for sx in (-1, 1):
        x = sx * 0.13
        top_rail = [(sx * 0.05, *steer_top), (x, hy - 0.30, hz - 0.12), (x, pivot[0] + 0.05, pivot[1] + 0.32)]
        bot_rail = [(sx * 0.05, *steer_bot), (x, hy - 0.32, 0.62), (x, pivot[0] + 0.02, pivot[1] + 0.06)]
        body.append(world(f"rail_top{sx}", shapes.tube(top_rail, 0.014, 8, 3), frame_mat))
        body.append(world(f"rail_bot{sx}", shapes.tube(bot_rail, 0.014, 8, 3), frame_mat))
        for t in (0.25, 0.5, 0.75):
            a = Vector(top_rail[1]).lerp(Vector(top_rail[2]), t - 0.25) if t > 0.25 else Vector(top_rail[0]).lerp(Vector(top_rail[1]), 0.6)
            b = Vector(bot_rail[1]).lerp(Vector(bot_rail[2]), t)
            body.append(world(f"brace{sx}{t}", shapes.tube([a, b], 0.011, 6, 1), frame_mat))
        sub = [(x, pivot[0] + 0.05, pivot[1] + 0.32), (sx * 0.09, -0.62, 0.84)]
        body.append(world(f"subframe{sx}", shapes.tube(sub, 0.012, 8, 1), frame_mat))
        body.append(world(f"pivot_plate{sx}", shapes.cube((0.02, 0.14, 0.20), (sx * 0.135, pivot[0] + 0.02, pivot[1] + 0.03), bevel=0.01), m["alloy"]))
    h = Vector((0, hy, hz))
    body.append(world("steer_head", shapes.tube([h - axis * 0.02, h - axis * 0.24], 0.03, 12, 1), frame_mat))
    # engine: crankcase, forward-tilted cylinder block, head and cam cover, side covers
    body.append(world("crankcase", shapes.cube((0.34, 0.42, 0.26), (0, 0.02, 0.38), bevel=0.05, segments=3), m["engine"]))
    body.append(world("sump", shapes.cube((0.24, 0.28, 0.08), (0, 0.02, 0.24), bevel=0.03), m["engine"]))
    block = shapes.cube((0.30, 0.18, 0.22), (0, 0.16, 0.58), bevel=0.03, rotation=(-0.35, 0, 0))
    for i in range(5):
        block = shapes.merge(block, shapes.cube((0.33, 0.17, 0.008), (0, 0.17 + i * 0.012, 0.52 + i * 0.035), rotation=(-0.35, 0, 0)))
    body.append(world("block", block, m["engine"]))
    body.append(world("head", shapes.cube((0.31, 0.19, 0.10), (0, 0.24, 0.73), bevel=0.03, rotation=(-0.35, 0, 0)), m["black_metal"]))
    body.append(world("cam_cover", shapes.cube((0.28, 0.16, 0.05), (0, 0.27, 0.80), bevel=0.02, rotation=(-0.35, 0, 0)), m["alloy"]))
    body.append(world("clutch_cover", shapes.cylinder(0.11, 0.05, 24, "X", location=(0.18, -0.02, 0.40), bevel=0.012), m["alloy"]))
    body.append(world("stator_cover", shapes.cylinder(0.09, 0.04, 24, "X", location=(-0.175, 0.06, 0.40), bevel=0.012), m["engine"]))
    body.append(world("sprocket_cover", shapes.cube((0.03, 0.12, 0.10), (-0.17, -0.14, 0.43), bevel=0.015), m["black_metal"]))
    # exhaust: two headers sweeping down the front into a stubby under-engine can on the right
    for sx in (-1, 1):
        hdr = [(sx * 0.07, 0.33, 0.66), (sx * 0.08, 0.40, 0.52), (sx * 0.06, 0.36, 0.30), (sx * 0.03 + 0.02, 0.22, 0.17), (0.06, 0.02, 0.16)]
        body.append(world(f"header{sx}", shapes.tube(hdr, 0.02, 10, 4), m["steel"]))
    collector = shapes.tube([(0.06, 0.02, 0.16), (0.10, -0.18, 0.18), (0.14, -0.30, 0.24)], 0.03, 12, 3)
    body.append(world("collector", collector, m["steel"]))
    can = shapes.loft([
        (-0.28, shapes.superellipse(0.11, 0.09, 2.6, 16, (0.16, 0.25))),
        (-0.36, shapes.superellipse(0.13, 0.12, 2.6, 16, (0.17, 0.27))),
        (-0.52, shapes.superellipse(0.12, 0.11, 2.6, 16, (0.18, 0.29))),
        (-0.56, shapes.superellipse(0.08, 0.07, 2.6, 16, (0.18, 0.30))),
    ])
    body.append(world("can", can, m["black_metal"]))
    body.append(world("can_tip", shapes.cylinder(0.025, 0.04, 12, "Y", location=(0.18, -0.57, 0.30)), m["steel"]))
    # seats and tail
    seat = shapes.loft([
        (hy - 0.52, shapes.superellipse(0.24, 0.05, 2.6, 18, (0, hz - 0.19))),
        (-0.14, shapes.superellipse(0.30, 0.08, 2.6, 18, (0, 0.835))),
        (-0.40, shapes.superellipse(0.28, 0.08, 2.6, 18, (0, 0.845))),
        (-0.46, shapes.superellipse(0.22, 0.06, 2.6, 18, (0, 0.86))),
    ])
    body.append(world("seat", seat, m["seat"]))
    body.append(world("pillion", shapes.loft([
        (-0.47, shapes.superellipse(0.22, 0.05, 2.6, 16, (0, 0.89))),
        (-0.66, shapes.superellipse(0.18, 0.05, 2.6, 16, (0, 0.91))),
    ]), m["seat"]))
    tail = shapes.loft([
        (-0.30, shapes.superellipse(0.30, 0.10, 2.8, 18, (0, 0.80))),
        (-0.55, shapes.superellipse(0.24, 0.11, 2.8, 18, (0, 0.86))),
        (-0.80, shapes.superellipse(0.14, 0.07, 2.8, 18, (0, 0.91))),
        (-0.86, shapes.superellipse(0.08, 0.04, 2.6, 18, (0, 0.92))),
    ])
    body.append(world("tail", tail, paint))
    body.append(world("tail_lamp", shapes.cube((0.12, 0.03, 0.035), (0, -0.84, 0.90), bevel=0.01), m["tail_lamp"]))
    body.append(world("undertray", shapes.cube((0.16, 0.30, 0.02), (0, -0.70, 0.78), bevel=0.008), m["plastic_black"]))
    body.append(world("plate_bracket", shapes.cube((0.12, 0.16, 0.012), (0, -0.88, 0.76), bevel=0.004, rotation=(0.5, 0, 0)), m["plastic_black"]))
    body.append(world("plate", shapes.cube((0.17, 0.006, 0.12), (0, -0.95, 0.68), bevel=0.004, rotation=(-0.2, 0, 0)), materials.pbr("M_plate", (0.85, 0.85, 0.8), roughness=0.4)))
    # rear-sets with hangers
    for sx in (-1, 1):
        body.append(world(f"hanger{sx}", shapes.cube((0.012, 0.10, 0.12), (sx * 0.15, pivot[0] + 0.03, 0.40), bevel=0.01, rotation=(0.3, 0, 0)), m["alloy"]))
        body.append(world(f"peg{sx}", shapes.cylinder(0.011, 0.08, 10, "X", location=(sx * 0.19, pivot[0] + 0.03, 0.38)), m["alloy"]))
    # shock (visible between frame and swingarm)
    body.append(world("shock", shapes.tube([(0, pivot[0] - 0.02, 0.48), (0, pivot[0] + 0.06, 0.76)], 0.016, 8, 1), m["steel"]))
    body.append(world("shock_spring", shapes.transform_bm(shapes.helix(0.03, 0.17, 7, 0.006, 10, 5), (0, pivot[0] - 0.005, 0.52), (-0.27, 0, 0)), materials.pbr("M_spring", (0.6, 0.02, 0.02), roughness=0.4, coat=0.8)))
    finish(body, "body", root)

    # --- fork: upside-down tubes, clamps, flat bar, LED headlamp ---------------------------------------------------
    fork = node("fork", (0, hy, hz), bp.fork_frame(rake), root)
    fork_parts = []
    spread = 0.10
    for sx in (-1, 1):
        top = Vector((sx * spread, hy, hz)) + axis * 0.04
        bottom = Vector((sx * spread, hy, hz)) - axis * 0.42
        fork_parts.append(world(f"outer{sx}", shapes.tube([top, bottom], 0.029, 14, 1), gold))
        cap = Vector((sx * spread, hy, hz)) + axis * 0.05
        fork_parts.append(world(f"cap{sx}", shapes.cylinder(0.022, 0.02, 12, "Z", location=tuple(cap)), m["alloy"]))
    fork_parts.append(world("clamp_top", shapes.cube((0.28, 0.07, 0.025), (0, hy - 0.01, hz), bevel=0.01, rotation=(rake, 0, 0)), m["alloy"]))
    bc = Vector((0, hy, hz)) - axis * 0.20
    fork_parts.append(world("clamp_bottom", shapes.cube((0.28, 0.07, 0.04), tuple(bc), bevel=0.012, rotation=(rake, 0, 0)), m["alloy"]))
    bars_at = (0, hy - 0.05, hz + 0.08)
    bw, brise, bsweep = 0.80, 0.04, 0.07
    for name, bm, mat in [
        ("bars", bp.handlebar(bw, brise, bsweep), m["black_metal"]),
        ("grips", bp.grips(bw, brise, bsweep, 0.13), m["rubber"]),
        ("levers", bp.lever_pair(bw, brise, bsweep), m["alloy"]),
        ("mirrors", bp.mirror_pair(0.52, 0, 0.13), m["black_metal"]),
    ]:
        fork_parts.append(world(name, shapes.transform_bm(bm, bars_at), mat))
    for sx in (-1, 1):
        fork_parts.append(world(f"riser{sx}", shapes.cylinder(0.016, 0.06, 10, "Z", location=(sx * 0.07, hy - 0.04, hz + 0.045)), m["alloy"]))
    fork_parts.append(world("dash", shapes.cube((0.14, 0.03, 0.09), (0, hy + 0.02, hz + 0.08), bevel=0.012, rotation=(-0.5, 0, 0)), m["plastic_black"]))
    lamp = shapes.loft([
        (hy + 0.05, shapes.superellipse(0.20, 0.16, 3.2, 20, (0, hz - 0.10))),
        (hy + 0.13, shapes.superellipse(0.18, 0.13, 3.0, 20, (0, hz - 0.11))),
        (hy + 0.18, shapes.superellipse(0.12, 0.08, 2.6, 20, (0, hz - 0.12))),
    ])
    fork_parts.append(world("lamp_body", lamp, m["plastic_black"]))
    for sx in (-1, 1):
        fork_parts.append(world(f"led{sx}", shapes.cube((0.07, 0.012, 0.018), (sx * 0.035, hy + 0.17, hz - 0.10), bevel=0.004, rotation=(0, 0, sx * 0.3)), m["lamp"]))
    fork_parts.append(world("lamp_lens", shapes.cube((0.06, 0.012, 0.04), (0, hy + 0.18, hz - 0.13), bevel=0.006), m["lamp"]))
    for sx in (-1, 1):
        fork_parts.append(world(f"blinker{sx}", shapes.cube((0.05, 0.02, 0.018), (sx * 0.14, hy + 0.08, hz - 0.12), bevel=0.006), m["amber"]))
    finish(fork_parts, "fork", fork)

    lower = node("fork_lower", (0, hy, hz), bp.fork_frame(rake), fork)
    low_parts = []
    for sx in (-1, 1):
        a = Vector((sx * spread, front[0], front[1])) + Vector((0, 0.01, 0))
        b = a + axis * 0.36
        low_parts.append(world(f"inner{sx}", shapes.tube([a, b], 0.022, 12, 1), m["chrome"]))
        low_parts.append(world(f"foot{sx}", shapes.cube((0.05, 0.07, 0.10), (sx * spread, front[0] + 0.01, front[1] + 0.02), bevel=0.012, rotation=(rake, 0, 0)), m["black_metal"]))
        cal = bp.caliper((sx * 0.085, front[0] - 0.08, front[1] + 0.09), (0.035, 0.09, 0.12), (rake + 0.4, 0, 0))
        low_parts.append(world(f"caliper{sx}", cal, gold))
    hugger = shapes.revolve_arc([(rf + 0.015, -0.065), (rf + 0.025, -0.03), (rf + 0.027, 0.03), (rf + 0.017, 0.065)], 45, 145, 12, "X", (0, front[0], front[1]))
    low_parts.append(world("fender", hugger, paint))
    finish(low_parts, "fork_lower", lower)
    wheel_f = node("wheel_F", (0, front[0], front[1]), (0, 0, 0), lower)
    bp.wheel(wheel_f, "wheel_F", m, rf, 0.12, 0.084, spokes="split", discs=[(-0.072, 0.15), (0.072, 0.15)])

    # --- swingarm (aluminium, braced) and rear wheel ----------------------------------------------------------------
    arm = node("swingarm", (0, pivot[0], pivot[1]), (0, 0, 0), root)
    arm_parts = []
    for sx in (-1, 1):
        x0, x1 = sx * 0.12, sx * 0.125
        arm_parts.append(world(f"arm{sx}", shapes.loft([
            (pivot[0], shapes.superellipse(0.035, 0.08, 4, 12, (x0, pivot[1]))),
            ((pivot[0] + rear[0]) / 2, shapes.superellipse(0.035, 0.07, 4, 12, ((x0 + x1) / 2, (pivot[1] + rear[1]) / 2 + 0.01))),
            (rear[0], shapes.superellipse(0.03, 0.05, 4, 12, (x1, rear[1]))),
        ]), m["alloy"]))
    arm_parts.append(world("brace", shapes.cube((0.24, 0.05, 0.04), (0, pivot[0] - 0.12, pivot[1] - 0.02), bevel=0.01), m["alloy"]))
    arm_parts.append(world("chain", shapes.tube([(-0.105, pivot[0] + 0.04, pivot[1] + 0.04), (-0.105, rear[0], rear[1] + 0.10)], 0.007, 6, 1), m["black_metal"]))
    arm_parts.append(world("chain_low", shapes.tube([(-0.105, pivot[0] + 0.04, pivot[1] - 0.04), (-0.105, rear[0], rear[1] - 0.10)], 0.007, 6, 1), m["black_metal"]))
    arm_parts.append(world("rear_caliper", bp.caliper((0.10, rear[0] + 0.06, rear[1] + 0.06), (0.03, 0.07, 0.07)), m["black_metal"]))
    arm_parts.append(world("hugger", shapes.revolve_arc([(rr + 0.02, -0.09), (rr + 0.03, 0.0), (rr + 0.02, 0.09)], 60, 110, 8, "X", (0, rear[0], rear[1])), m["plastic_black"]))
    finish(arm_parts, "swingarm", arm)
    wheel_r = node("wheel_R", (0, rear[0], rear[1]), (0, 0, 0), arm)
    sprocket = shapes.cylinder(0.10, 0.008, 36, "X", location=(-0.105, 0, 0))
    bp.wheel(wheel_r, "wheel_R", m, rr, 0.18, 0.099, spokes="split", discs=[(0.085, 0.11)],
             extra=[("sprocket", sprocket, m["alloy"])])

    socket("seat", (0, -0.24, 0.85), root)
    grip_y, grip_z = bars_at[1] - bsweep, bars_at[2] + brise
    socket("hand_L", (-bw / 2 + 0.06, grip_y, grip_z), fork)
    socket("hand_R", (bw / 2 - 0.06, grip_y, grip_z), fork)
    socket("foot_L", (-0.19, pivot[0] + 0.03, 0.40), root)
    socket("foot_R", (0.19, pivot[0] + 0.03, 0.40), root)
    socket("exhaust", (0.18, -0.59, 0.30), root)
    socket("headlight", (0, hy + 0.19, hz - 0.11), fork)
    socket("taillight", (0, -0.86, 0.90), root)
    nitro_upgrades(root, (-0.19, -0.52, 0.66), m)
    return root


BUILDERS = {"sparrow-110": sparrow, "striker-900": striker}

# The rest of the roster lives in one module per family of bikes. They use the helpers above through
# `from generators import bikes as B`, so they are imported only after those exist.
from generators import bikes_classic, bikes_offroad, bikes_sport  # noqa: E402

for _family in (bikes_classic, bikes_offroad, bikes_sport):
    BUILDERS.update(_family.BUILDERS)
