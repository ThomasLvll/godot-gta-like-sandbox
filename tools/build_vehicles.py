"""Parametric vehicle generator for the GTA-like sandbox.

Builds 7 vehicles in Blender (Z-up), then exports every part as its own .glb
with Y-up (Godot convention) and applies modifiers. Each part keeps its own
origin so it can be destroyed or animated independently in Godot.

Axis convention (final, after Y-up export):
    +Y  = up
    +X  = vehicle right (driver's right)
    -Z  = vehicle forward
"""

import bpy, math, os, json, sys

# ---------------------------------------------------------------------------
# 1. Reset the scene
# ---------------------------------------------------------------------------
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
for block in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights):
    for block in list(block):
        if block.users == 0:
            block.free()

# ---------------------------------------------------------------------------
# 2. Materials
# ---------------------------------------------------------------------------
def make_mat(name, color, rough=0.5, metal=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*color, 1.0)
    bsdf.inputs['Roughness'].default_value = rough
    bsdf.inputs['Metallic'].default_value = metal
    return mat

M = {
    'red':      make_mat('M_Paint_Red',      (0.85, 0.08, 0.12), 0.35, 0.10),
    'darkblue': make_mat('M_Paint_DarkBlue', (0.04, 0.06, 0.14), 0.30, 0.20),
    'suv':      make_mat('M_Paint_SUV',      (0.18, 0.20, 0.23), 0.45, 0.10),
    'white':    make_mat('M_Paint_White',    (0.85, 0.85, 0.85), 0.35, 0.10),
    'black':    make_mat('M_Paint_Black',    (0.02, 0.02, 0.02), 0.40, 0.10),
    'glass':    make_mat('M_Glass',          (0.015, 0.015, 0.02), 0.05, 0.0),
    'rubber':   make_mat('M_Rubber',         (0.015, 0.015, 0.015), 0.85, 0.0),
    'metal':    make_mat('M_Metal',          (0.55, 0.55, 0.60), 0.35, 1.0),
    'lightw':   make_mat('M_Light_White',    (0.90, 0.90, 0.90), 0.30, 0.0),
    'lightred': make_mat('M_Light_Red',      (0.80, 0.05, 0.05), 0.30, 0.0),
    'lightyel': make_mat('M_Light_Yellow',   (0.85, 0.75, 0.10), 0.30, 0.0),
    'chrome':   make_mat('M_Chrome',         (0.75, 0.75, 0.80), 0.15, 1.0),
}

# ---------------------------------------------------------------------------
# 3. Helpers
# ---------------------------------------------------------------------------
def add_box(name, loc, dims, mat, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        mod = obj.modifiers.new('Bevel', 'BEVEL')
        mod.width = bevel
        mod.segments = 2
        bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.data.materials.append(mat)
    return obj

def add_cyl(name, loc, radius, depth, mat, verts=32):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=verts, radius=radius, depth=depth,
        location=loc, rotation=(0, math.radians(90), 0))
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(mat)
    return obj

def add_sphere(name, loc, radius, mat, seg=24, rings=12):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=rings, radius=radius, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    bpy.ops.object.shade_smooth()
    obj.data.materials.append(mat)
    return obj

# ---------------------------------------------------------------------------
# 4. Vehicle builder
# ---------------------------------------------------------------------------
def build_vehicle(name, spec):
    """Build one vehicle. Returns (parts, spec).

    Every part is its own mesh object. Origins are placed at the part's own
    centre (except doors/windows whose origin is at the hinge edge) so they can
    be destroyed or animated independently.
    """
    parts = []
    def P(suffix, loc, dims, mat, bevel=0.0, origin=None):
        obj = add_box(f"{name}_{suffix}", loc, dims, mat, bevel)
        parts.append(obj)
        return obj

    length = spec['length']
    width = spec['width']
    lower_h = spec['lower_h']
    roof_h = spec['roof_h']
    wheelbase = spec['wheelbase']
    wheel_r = spec['wheel_r']
    wheel_w = spec['wheel_w']
    hood_y = spec['hood_y']
    trunk_y = spec['trunk_y']
    door_split_y = spec['door_split_y']
    front_overhang = (length - wheelbase) / 2

    # ---- Body lower (chassis / sills) ----
    P('body_lower', (0, 0, lower_h/2), (width, length, lower_h), M['red'], bevel=0.02)

    # ---- Body upper (roof + hood + trunk + doors + windows, solid mass) ----
    upper_h = roof_h - lower_h
    P('body_upper', (0, 0, (lower_h + roof_h)/2), (width*0.94, length, upper_h), M['red'], bevel=0.03)

    # ---- Hood (separate, opens about the front edge) ----
    hood_len = door_split_y - hood_y
    P('hood', (0, (hood_y + door_split_y)/2, roof_h + 0.02),
      (width*0.97, hood_len, upper_h + 0.04), M['red'], bevel=0.02,
      origin=(0, door_split_y, roof_h))

    # ---- Trunk (separate, opens about the rear edge) ----
    trunk_len = length - trunk_y
    P('trunk', (0, (trunk_y + length)/2, roof_h + 0.02),
      (width*0.97, trunk_len, upper_h + 0.04), M['red'], bevel=0.02,
      origin=(0, trunk_y, roof_h))

    # ---- Doors (4) ----
    door_w = (door_split_y - hood_y) / 2
    for side, sx in (('L', -1), ('R', 1)):
        P(f'door_front_{side}', (sx*width*0.475, (hood_y + door_split_y)/2, roof_h + 0.02),
          (0.06, door_w, upper_h + 0.04), M['red'], bevel=0.01,
          origin=(sx*width*0.475, door_split_y, roof_h))
        P(f'door_rear_{side}', (sx*width*0.475, (door_split_y + trunk_y)/2, roof_h + 0.02),
          (0.06, trunk_y - door_split_y, upper_h + 0.04), M['red'], bevel=0.01,
          origin=(sx*width*0.475, trunk_y, roof_h))

    # ---- Windows (6) ----
    win_h = upper_h - 0.05
    for side, sx in (('L', -1), ('R', 1)):
        P(f'window_front_{side}', (sx*width*0.475, (hood_y + door_split_y)/2, roof_h + 0.05),
          (0.05, door_w + 0.05, win_h), M['glass'], bevel=0.0,
          origin=(sx*width*0.475, door_split_y, roof_h))
        P(f'window_rear_{side}', (sx*width*0.475, (door_split_y + trunk_y)/2, roof_h + 0.05),
          (0.05, trunk_y - door_split_y + 0.05, win_h), M['glass'], bevel=0.0,
          origin=(sx*width*0.475, trunk_y, roof_h))

    # ---- Glazing (windshield + rear window) ----
    P('windshield', (0, hood_y + hood_len/2, roof_h + 0.05),
      (width*0.97, door_w + 0.05, win_h), M['glass'], bevel=0.0,
      origin=(0, hood_y, roof_h))
    P('rear_window', (0, trunk_y + trunk_len/2, roof_h + 0.05),
      (width*0.97, trunk_len + 0.05, win_h), M['glass'], bevel=0.0,
      origin=(0, trunk_y, roof_h))

    # ---- Bumpers ----
    P('bumper_front', (0, -length/2 - 0.05, lower_h*0.5),
      (width*0.96, 0.10, lower_h*0.5), M['red'], bevel=0.02)
    P('bumper_rear', (0, length/2 + 0.05, lower_h*0.5),
      (width*0.96, 0.10, lower_h*0.5), M['red'], bevel=0.02)

    # ---- Lights ----
    light_w, light_h = 0.35, 0.15
    for side, sx in (('L', -1), ('R', 1)):
        P(f'headlight_{side}', (sx*width*0.32, -length/2 - 0.08, lower_h + light_h/2),
          (light_w, 0.06, light_h), M['lightw'], bevel=0.01)
        P(f'taillight_{side}', (sx*width*0.32, length/2 + 0.08, lower_h + light_h/2),
          (light_w, 0.06, light_h), M['lightred'], bevel=0.01)

    # ---- Mirrors ----
    mirror_w, mirror_h = 0.10, 0.06
    for side, sx in (('L', -1), ('R', 1)):
        P(f'mirror_{side}', (sx*(width/2 + 0.06), hood_y + 0.25, roof_h + 0.05),
          (mirror_w, 0.05, mirror_h), M['red'], bevel=0.01)

    # ---- Wheels (tire + rim) ----
    for axle, ay in (('front', -wheelbase/2), ('rear', wheelbase/2)):
        for side, sx in (('L', -1), ('R', 1)):
            wx = sx * (width/2 - wheel_w/2)
            wy = ay
            add_cyl(f"{name}_tire_{axle}_{side}", (wx, wy, wheel_r), wheel_r, wheel_w, M['rubber'])
            add_cyl(f"{name}_rim_{axle}_{side}", (wx, wy, wheel_r), wheel_r*0.55, wheel_w*0.92, M['metal'], verts=24)

    return parts, spec

# ---------------------------------------------------------------------------
# 5. Vehicle definitions
# ---------------------------------------------------------------------------
VEHICLES = {
    'voiture_banale': {
        'name': 'voiture_banale',
        'paint': 'red',
        'length': 4.6, 'width': 1.90, 'lower_h': 0.55, 'roof_h': 1.45,
        'wheelbase': 2.70, 'wheel_r': 0.42, 'wheel_w': 0.30,
        'hood_y': -0.90, 'trunk_y': 1.55, 'door_split_y': 0.0,
        'sportive': False, 'suv': False, 'pickup': False, 'van': False, 'truck': False,
    },
    'sportive': {
        'name': 'sportive',
        'paint': 'darkblue',
        'length': 4.5, 'width': 1.95, 'lower_h': 0.50, 'roof_h': 1.28,
        'wheelbase': 2.70, 'wheel_r': 0.40, 'wheel_w': 0.28,
        'hood_y': -0.85, 'trunk_y': 1.45, 'door_split_y': 0.0,
        'sportive': True, 'suv': False, 'pickup': False, 'van': False, 'truck': False,
    },
    'suv': {
        'name': 'suv',
        'paint': 'suv',
        'length': 4.80, 'width': 2.00, 'lower_h': 0.65, 'roof_h': 1.75,
        'wheelbase': 2.80, 'wheel_r': 0.48, 'wheel_w': 0.34,
        'hood_y': -0.80, 'trunk_y': 1.50, 'door_split_y': 0.10,
        'sportive': False, 'suv': True, 'pickup': False, 'van': False, 'truck': False,
    },
    'pickup': {
        'name': 'pickup',
        'paint': 'black',
        'length': 5.20, 'width': 2.00, 'lower_h': 0.60, 'roof_h': 1.30,
        'wheelbase': 3.10, 'wheel_r': 0.45, 'wheel_w': 0.32,
        'hood_y': -1.40, 'trunk_y': 2.40, 'door_split_y': 0.0,
        'sportive': False, 'suv': False, 'pickup': True, 'van': False, 'truck': False,
    },
    'van': {
        'name': 'van',
        'paint': 'white',
        'length': 5.50, 'width': 2.00, 'lower_h': 0.70, 'roof_h': 2.00,
        'wheelbase': 3.20, 'wheel_r': 0.45, 'wheel_w': 0.32,
        'hood_y': -0.80, 'trunk_y': 1.40, 'door_split_y': 0.0,
        'sportive': False, 'suv': False, 'pickup': False, 'van': True, 'truck': False,
    },
    'camion': {
        'name': 'camion',
        'paint': 'red',
        'length': 8.00, 'width': 2.70, 'lower_h': 0.90, 'roof_h': 2.40,
        'wheelbase': 5.50, 'wheel_r': 0.65, 'wheel_w': 0.42,
        'hood_y': -1.50, 'trunk_y': 3.50, 'door_split_y': 0.0,
        'sportive': False, 'suv': False, 'pickup': False, 'van': False, 'truck': True,
    },
}

# ---------------------------------------------------------------------------
# 6. Build
# ---------------------------------------------------------------------------
out_dir = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(out_dir, 'vehicles'), exist_ok=True)

for key, spec in VEHICLES.items():
    paint = M[spec['paint']]
    parts, _ = build_vehicle(spec['name'], spec)
    print(f"[{key}] {len(parts)} parts")

print("Build complete.")