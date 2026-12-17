"""Posing helpers that work in armature space, so no bone-roll conventions need guessing."""
import bpy
from mathutils import Matrix, Vector


def update():
    bpy.context.view_layer.update()


def rotate(pb, axis, angle):
    """Rotate a pose bone (and its children) about its head by `angle` around an armature-space axis."""
    m = pb.matrix.copy()
    head = m.translation.copy()
    r = Matrix.Rotation(angle, 4, Vector(axis))
    pb.matrix = Matrix.Translation(head) @ r @ Matrix.Translation(-head) @ m
    update()


def translate(pb, offset):
    m = pb.matrix.copy()
    m.translation += Vector(offset)
    pb.matrix = m
    update()


def reset_pose(rig):
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.scale = (1, 1, 1)
    update()


def bake_visual(rig):
    """Replace constraint results with plain local transforms (what 'visual keying' does)."""
    order = sorted(rig.pose.bones, key=lambda b: len(b.parent_recursive))
    final = {pb.name: pb.matrix.copy() for pb in order}
    for pb in order:
        for c in list(pb.constraints):
            pb.constraints.remove(c)
    update()
    for pb in order:
        pb.matrix = final[pb.name]
        update()


def key_pose(rig, frame):
    for pb in rig.pose.bones:
        pb.keyframe_insert("location", frame=frame)
        pb.keyframe_insert("rotation_quaternion", frame=frame)


def snapshot(rig):
    return {pb.name: (pb.location.copy(), pb.rotation_quaternion.copy()) for pb in rig.pose.bones}


def restore(rig, snap):
    for pb in rig.pose.bones:
        loc, rot = snap[pb.name]
        pb.location = loc
        pb.rotation_quaternion = rot
    update()


def new_action(rig, name):
    """Start a fresh action on the rig; returns it. Call push_to_nla when its keys are done."""
    rig.animation_data_create()
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    rig.animation_data.action = act
    return act


def push_to_nla(rig, act):
    """Store the action as its own NLA track so the glTF exporter writes one clip per track."""
    track = rig.animation_data.nla_tracks.new()
    track.name = act.name
    strip = track.strips.new(act.name, int(act.frame_range[0]), act)
    strip.name = act.name
    rig.animation_data.action = None
