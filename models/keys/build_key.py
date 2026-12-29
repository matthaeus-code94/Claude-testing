"""Builds one double-sided display replica of a cylinder key in Blender (units: mm).

    pip install bpy shapely
    python build_key.py [--length=70.0] [--no-render | --draft] [--shots=front,back,angled]

Front = BKS side, back = locksmith side. Proportions were measured in the photos; absolute
size is an estimate, so pass the real key's total length (loop to tip) as --length.
Axes: X = right, Y = towards the key-ring loop, Z = up out of the front.
The bitting (teeth), keyway grooves and stamped codes are deliberately generic
placeholders, so the model is a visual replica and not a working key.
"""
import math, os, sys, zipfile
import bpy, bmesh
from mathutils import Matrix, Vector
from shapely.geometry import Point, Polygon, LineString, box
from shapely.ops import unary_union
from shapely import affinity

OUT = os.path.dirname(os.path.abspath(__file__))
FONTS = "/usr/share/fonts/truetype/liberation/"
SERIF, SANS = FONTS + "LiberationSerif-Bold.ttf", FONTS + "LiberationSans-Regular.ttf"
SANSB = FONTS + "LiberationSans-Bold.ttf"
T = 2.5            # thickness (estimated)
TB = 2.46          # blade thickness
W, H = 26.0, 21.85 # head
NECK_W, NECK_L = 11.85, 9.35
BLADE_W, BLADE_L = 8.4, 31.3
CX = 1.55          # neck and blade sit off-centre
LOOP, R_HOLE, R_LOOP = (1.5, H + 2.6), 3.15, 4.9
DOT, R_DOT = (-8.7, 4.2), 1.72
NOMINAL = LOOP[1] + R_LOOP + NECK_L + BLADE_L      # total length as modelled, 70.0
LENGTH = float(next((a.split("=")[1] for a in sys.argv if a.startswith("--length=")), NOMINAL))
TOP = T / 2

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
scene.unit_settings.length_unit = "MILLIMETERS"


# ---------- geometry helpers ----------
def rrect(x0, y0, x1, y1, r):
    return box(x0 + r, y0 + r, x1 - r, y1 - r).buffer(r, 12)

def ring(poly, w=0.32):
    return poly.difference(poly.buffer(-w))

def to_mesh_obj(ob):
    """Evaluate a curve/text object into a clean, welded, closed mesh object."""
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.transform(ob.matrix_world)
    bpy.data.objects.remove(ob)
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear()
    o = bpy.data.objects.new("part", me); scene.collection.objects.link(o)
    return o

def extrude(shape, z0, z1, bevel=0.0):
    """Shapely shape -> solid between z0 and z1 with rounded edges."""
    cu = bpy.data.curves.new("c", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"
    cu.extrude = (z1 - z0) / 2 - bevel
    cu.bevel_depth = bevel; cu.bevel_resolution = 2; cu.offset = -bevel
    for p in getattr(shape, "geoms", [shape]):
        p = p.simplify(0.004)
        for r in [p.exterior, *p.interiors]:
            pts = list(r.coords)[:-1]
            s = cu.splines.new("POLY"); s.points.add(len(pts) - 1)
            for q, c in zip(s.points, pts): q.co = (c[0], c[1], 0, 1)
            s.use_cyclic_u = True
    ob = bpy.data.objects.new("c", cu); scene.collection.objects.link(ob)
    ob.location.z = (z0 + z1) / 2
    return to_mesh_obj(ob)

def text(s, font, x0, x1, base, cap, z0, z1, rot=0.0):
    """Text fitted to width x0..x1, baseline and cap height; rot turns it about (x0, base)."""
    cu = bpy.data.curves.new("t", "FONT"); cu.body = s
    cu.font = bpy.data.fonts.load(font, check_existing=True)
    cu.extrude = 0.5; cu.resolution_u = 4
    ob = bpy.data.objects.new("t", cu); scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    xs = [c[0] for c in ob.bound_box]
    capn = 0.655 * cu.size
    sx = (x1 - x0) / (max(xs) - min(xs))
    ob.scale = (sx, cap / capn, z1 - z0)
    ob.rotation_euler.z = rot
    off = Vector((-min(xs) * sx, 0, 0)); off.rotate(ob.rotation_euler)
    ob.location = Vector((x0, base, (z0 + z1) / 2)) + off
    return to_mesh_obj(ob)

def prism(profile, y0, y1):
    """Extrude an (x, z) profile along Y."""
    me = bpy.data.meshes.new("p"); bm = bmesh.new()
    a = [bm.verts.new((x, y0, z)) for x, z in profile]
    b = [bm.verts.new((x, y1, z)) for x, z in profile]
    n = len(a)
    bm.faces.new(a); bm.faces.new(b[::-1])
    for i in range(n): bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new("p", me); scene.collection.objects.link(o)
    return o

def boolean(a, op, parts):
    for b in parts:
        m = a.modifiers.new("b", "BOOLEAN"); m.operation = op; m.object = b; m.solver = "MANIFOLD"
        bpy.context.view_layer.update()
        me = bpy.data.meshes.new_from_object(a.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        if not me.polygons: raise RuntimeError("boolean produced nothing")
        a.modifiers.clear(); a.data = me
        bpy.data.objects.remove(b)
    return a

def groove(x, w, depth, y0, y1, face=1, v=False):
    """Milled slot along the blade. The cutter overshoots the surface."""
    z = face * TOP
    if v: prof = [(x, z - face * depth), (x + w / 2, z), (x + w / 2, z + face), (x - w / 2, z + face), (x - w / 2, z)]
    else: prof = [(x - w / 2 + .1, z - face * depth), (x + w / 2 - .1, z - face * depth), (x + w / 2, z + face), (x - w / 2, z + face)]
    return prism(prof, y0, y1)


# ---------- shared key body ----------
def key_body(w, h, r, loop, r_hole, r_loop, cx, neck_w, neck_l, blade_w, blade_l, dot, r_dot):
    bow = rrect(-w / 2, 0, w / 2, h, r).union(Point(loop).buffer(r_loop, 32))
    # loop sides flare outwards into the head
    bow = bow.union(Polygon([(loop[0] + sx * r_loop * a, y) for sx, a, y in
                             ((-1, 1, loop[1]), (1, 1, loop[1]), (1, 1.15, h - 1), (-1, 1.15, h - 1))]))
    neck = box(cx - neck_w / 2, -neck_l, cx + neck_w / 2, 3)
    bow = bow.union(neck)
    bow = bow.buffer(1.3, 8).buffer(-1.3, 8).buffer(-.35, 8).buffer(.35, 8)
    bow = bow.difference(Point(loop).buffer(r_hole, 32)).difference(Point(dot).buffer(r_dot, 32))
    # blade with evenly spaced, equal-depth placeholder cuts on both edges
    y0, y1 = -neck_l + 2, -neck_l - blade_l
    hw = blade_w / 2
    blade = Polygon([(cx - hw, y0), (cx + hw, y0), (cx + hw, y1 + 2.4), (cx + 1.5, y1), (cx - 1.5, y1), (cx - hw, y1 + 2.4)])
    pitch = (blade_l - 7) / 5
    for i in range(5):
        c = -neck_l - 3 - i * pitch
        for side, d in ((1, 1.0), (-1, 0.55)):
            e = cx + side * hw
            blade = blade.difference(Polygon([(e + side * .1, c + .6 + d), (e - side * d, c + .5), (e - side * d, c - .5), (e + side * .1, c - .6 - d)]))
    blade = blade.buffer(-.12, 6).buffer(.24, 6).buffer(-.12, 6)
    body = extrude(bow, -T / 2, T / 2, 0.38)
    boolean(body, "UNION", [extrude(blade, -TB / 2, TB / 2, 0.07)])
    yb = y1 - 1
    cuts = []
    for f in (1, -1):           # generic decorative grooves, not a real keyway section
        m = f
        cuts += [groove(cx - m * neck_w * .39, neck_w * .13, .45, yb, -1.4, f),
                 groove(cx - m * 1.35, 1.35, .62, yb, -3.4, f),
                 groove(cx + m * .15, .6, .5, yb, -2.2, f, True),
                 groove(cx + m * 1.0, .45, .28, yb, -4.2, f, True),
                 groove(cx + m * 1.55, .45, .28, yb, -4.7, f, True),
                 groove(cx + m * 2.1, .45, .28, yb, -4.2, f, True),
                 groove(cx + m * 3.35, 1.5, .4, yb, -3.8, f)]
        # sloped nose: a (y, z) wedge swept across the blade width
        z = f * TB / 2
        nose = prism([(y1 - 1, z - f * .95), (y1 + 1.7, z + f * .04), (y1 + 1.7, z + f * 2), (y1 - 1, z + f * 2)], cx - 8, cx + 8)
        nose.data.transform(Matrix(((0, 1, 0, 0), (1, 0, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))))
        nose.data.flip_normals()
        cuts.append(nose)
    return boolean(body, "DIFFERENCE", cuts)

def gem(name, loc, r):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=1)
    for v in bm.verts:          # flattened dome that fills the through-hole
        k = math.hypot(v.co.x, v.co.y)
        f = (min(1, k * 1.25) / k) if k > 1e-6 else 1
        v.co = (v.co.x * f * (r + .03), v.co.y * f * (r + .03), v.co.z * 1.32)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    o = bpy.data.objects.new(name, me); o.location = (*loc, 0); scene.collection.objects.link(o)
    return o

def finish(ob, name):
    ob.name = ob.data.name = name
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bad = sum(not e.is_manifold for e in bm.edges)
    print(f"{name}: {len(bm.faces)} faces, non-manifold edges {bad}, volume {bm.calc_volume():.0f} mm3")
    bm.to_mesh(ob.data); bm.free()
    ob.data.materials.clear()       # booleans leave empty slots behind
    ob.data.polygons.foreach_set("material_index", [0] * len(ob.data.polygons))
    ob.data.set_sharp_from_angle(angle=math.radians(32))
    for p in ob.data.polygons: p.use_smooth = True
    m = ob.modifiers.new("Weighted normals", "WEIGHTED_NORMAL"); m.keep_sharp = True
    return ob


# ---------- front: BKS ----------
def add_front(k):
    """Two sunken panels inside a raised rim, with raised marks standing on their floors."""
    F = TOP - .3                                # panel floor
    c = [Vector(p) for p in [(-12, 21.05), (-7, 21.05), (-4.2, 20.95), (-2.6, 20.3), (-1, 19.35), (.4, 18.8), (1.8, 18.65),
                             (3.2, 18.95), (4.6, 19.8), (5.9, 20.6), (7.4, 20.95), (9, 21.0), (12, 21.0)]]
    c = [c[0]] + c + [c[-1]]; pts = []
    for i in range(1, len(c) - 2):              # Catmull-Rom smoothing of the wavy edge under the loop
        for t in [j / 10 for j in range(10)]:
            a, b, d, e = c[i - 1:i + 3]
            pts.append(tuple(.5 * (2 * b + (d - a) * t + (2 * a - 5 * b + 4 * d - e) * t * t + (3 * b - a - 3 * d + e) * t ** 3)))
    panel = Polygon(pts + [(11.9, 21.0), (11.9, 7.45), (-11.9, 7.45), (-11.9, 21.05)]).buffer(-1.1).buffer(1.1, 12)
    strip = rrect(-11.9, 1.25, 11.9, 6.95, 1.3).difference(Point(DOT).buffer(R_DOT + .25, 32))
    boolean(k, "DIFFERENCE", [extrude(panel, F, TOP + 1), extrude(strip, F, TOP + 1)])
    z = (F - .15, F + .28)
    # euro-cylinder pictogram
    X, Y = lambda p: (p - 442) * .0332 - .2, lambda p: (590 - p) * .0455
    P = lambda q: [(X(a), Y(b)) for a, b in q]
    cyl = Polygon(P([(182, 200), (226, 200), (226, 222), (250, 222), (250, 256), (238, 256), (238, 340), (250, 340), (250, 372),
                     (234, 372), (234, 398), (206, 398), (206, 372), (152, 372), (152, 340), (170, 340), (170, 256), (158, 256), (158, 222), (182, 222)]))
    raised = [ring(cyl, .3), LineString(P([(166, 256), (242, 256)])).buffer(.15), LineString(P([(166, 340), (242, 340)])).buffer(.15)]
    # registered mark and BKS fan
    rc = (-6.75, 19.15)
    raised.append(ring(Point(rc).buffer(1.1, 24), .24))
    n = [i / 16 for i in range(17)]
    fan = [(3.9 + 7.5 * t, 17.55 + 1.2 * math.sin(math.pi * t)) for t in n] + [(10.2 - 5.2 * t, 15.45 + .15 * math.sin(math.pi * t)) for t in n]
    raised.append(ring(Polygon(fan), .3))
    boolean(k, "UNION", [extrude(unary_union(raised), *z, .05),
                         text("BKS", SANSB, 5.05, 10.2, 16.05, 1.8, *z),
                         text("R", SANSB, rc[0] - .45, rc[0] + .45, rc[1] - .5, 1.1, *z)])
    # stamped number (placeholder)
    boolean(k, "DIFFERENCE", [text(ch, SANS, -5.2 + i * 2.06, -3.95 + i * 2.06, 3.2, 2.45, F - .25, TOP + .5) for i, ch in enumerate("XX0000")])

# ---------- back: locksmith ----------
DOTS = {"D": "11110 10001 10001 10001 10001 10001 11110", "E": "11111 10000 10000 11110 10000 10000 11111",
        "M": "10001 11011 10101 10101 10001 10001 10001", "O": "01110 10001 10001 10001 10001 10001 01110",
        "0": "01110 10001 10001 10001 10001 10001 01110"}

def turn(ob):
    """Half turn about Y: moves a part drawn face-up onto the back."""
    ob.data.transform(Matrix.Rotation(math.pi, 4, "Y")); return ob

def add_back(k):
    X = lambda p: (p - 1900) * .0448
    Y = lambda p: (670 - p) * .0450
    dot, rd = (-DOT[0], DOT[1]), R_DOT       # drawn as seen from behind, then turned over
    F = TOP - .38                               # floor of the recessed field
    field = rrect(X(1650), Y(620), X(2150), Y(217), .5)
    boss = Point(dot).buffer(rd + .3, 32)
    boolean(k, "DIFFERENCE", [turn(extrude(field.difference(boss), F, TOP + 1))])
    z = (F - .15, F + .38)
    x0 = X(1682)
    lines = [("Schlüsseldienst", 2028, 309, 2.1), ("1180 Wien", 1898, 376, 1.95),
             ("Währingerstr. 99", 2008, 436, 1.95), ("Tel. 0650-777 30 10", 2120, 506, 2.25)]
    # two overlapping copies thicken the strokes; slightly different heights keep the union clean
    parts = [text(t, SERIF, x0 + d, X(x1) - .1 + d, Y(b), cap, z[0] - d, z[1] - d * .2)
             for t, x1, b, cap in lines for d in (0, .1)]
    # key pictogram with EDEN tag
    sh = [(2070, 325), (2070, 442), (2092, 442), (2100, 432), (2092, 422), (2102, 410), (2092, 400), (2104, 388),
          (2094, 376), (2104, 364), (2096, 352), (2106, 340), (2106, 325)]
    icon = Point(X(2084), Y(292)).buffer(1.75, 32).union(Polygon([(X(a), Y(b)) for a, b in sh]))
    icon = unary_union([ring(icon, .2), ring(Point(X(2084), Y(272)).buffer(.42, 16), .17)])
    tag = box(X(2028), Y(444), X(2068), Y(338))
    parts += [extrude(icon, F - .15, F + .3, .03), extrude(tag, F - .15, F + .14),
              text("EDEN", SANSB, X(2063), X(2063) + 4.4, Y(442), 1.45, F, F + .38, math.pi / 2)]
    boolean(k, "UNION", [turn(p) for p in parts])
    # dot-peened code (placeholder)
    pts = []
    for i, ch in enumerate("DEMO0000"):
        for r, row in enumerate(DOTS[ch].split()):
            pts += [(X(1692) + i * 1.86 + c * .31, Y(546) - r * .39) for c, b in enumerate(row) if b == "1"]
    boolean(k, "DIFFERENCE", [turn(extrude(unary_union([Point(p).buffer(.125, 3) for p in pts]), F - .2, F + .5))])


# ---------- materials ----------
def metal(name, base, dark, rough):
    m = bpy.data.materials.new(name); m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = next(x for x in n if x.type == "BSDF_PRINCIPLED")
    b.inputs["Metallic"].default_value = 1
    tc = n.new("ShaderNodeTexCoord")
    def noise(scale, detail, sc=(1, 1, 1)):
        mp = n.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = sc
        t = n.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = scale; t.inputs["Detail"].default_value = detail
        l.new(tc.outputs["Object"], mp.inputs[0]); l.new(mp.outputs[0], t.inputs["Vector"]); return t.outputs[0]
    def rng(src, a, z, lo, hi):
        r = n.new("ShaderNodeMapRange")
        for i, v in enumerate((a, z, lo, hi)): r.inputs[i + 1].default_value = v
        l.new(src, r.inputs[0]); return r.outputs[0]
    def mix(f, a, c):
        x = n.new("ShaderNodeMix"); x.data_type = "RGBA"
        l.new(f, x.inputs[0]); x.inputs[6].default_value = a
        if isinstance(c, tuple): x.inputs[7].default_value = c
        else: l.new(c, x.inputs[7])
        return x.outputs[2]
    patina = mix(rng(noise(.9, 10), .3, .6, .72, 1), dark, base)
    ao = n.new("ShaderNodeAmbientOcclusion"); ao.inputs["Distance"].default_value = .3; ao.samples = 4
    grime = mix(rng(ao.outputs["AO"], .25, .8, 0, 1), tuple(c * .6 for c in dark[:3]) + (1,), patina)
    l.new(grime, b.inputs["Base Color"])
    l.new(rng(noise(.8, 8), .35, .7, rough - .04, rough + .09), b.inputs["Roughness"])
    s1, s2 = noise(2.2, 4, (14, .5, 1)), noise(2.5, 4, (.6, 11, 1))
    add = n.new("ShaderNodeMath"); l.new(s1, add.inputs[0]); l.new(s2, add.inputs[1])
    bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = .10; bump.inputs["Distance"].default_value = .05
    bev = n.new("ShaderNodeBevel"); bev.inputs["Radius"].default_value = .05; bev.samples = 4
    l.new(bev.outputs[0], bump.inputs["Normal"]); l.new(add.outputs[0], bump.inputs["Height"]); l.new(bump.outputs[0], b.inputs["Normal"])
    return m

def plain(name, col, metallic, rough, **kw):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = col; b.inputs["Metallic"].default_value = metallic; b.inputs["Roughness"].default_value = rough
    for k, v in kw.items(): b.inputs[k.replace("_", " ")].default_value = v
    return m

BRASS, BLUE = (.60, .47, .24, 1), (.0, .20, .42, 1)
key = key_body(W, H, 2.6, LOOP, R_HOLE, R_LOOP, CX, NECK_W, NECK_L, BLADE_W, BLADE_L, DOT, R_DOT)
add_front(key); add_back(key)
dot = gem("Key_Dot", DOT, R_DOT)
size = Matrix.Scale(LENGTH / NOMINAL, 4)

def copy(ob, name):
    o = bpy.data.objects.new(name, ob.data.copy()); o.data.transform(ob.matrix_world); scene.collection.objects.link(o); return o

def drop(ob, x=0, flip=False):
    """Lay an object on the print bed (z = 0)."""
    if flip: turn(ob)
    ob.data.transform(Matrix.Translation((x, 0, -min(v.co.z for v in ob.data.vertices)))); return ob

# one closed solid, dot fused in
bpy.context.view_layer.update()
solid = copy(key, "solid"); boolean(solid, "UNION", [copy(dot, "d")])
slab = lambda z0, z1: extrude(box(-40, -80, 40, 60), z0, z1)
halves = [boolean(copy(solid, "front half"), "DIFFERENCE", [slab(-9, 0)]), boolean(copy(solid, "back half"), "DIFFERENCE", [slab(0, 9)])]
drop(halves[0], -15); drop(halves[1], 15, flip=True)
prints = {"key_print": [drop(solid)], "key_print_halves": halves}
for o in [solid, *halves]:
    o.data.transform(size); finish(o, o.name)
for o in (key, dot): o.data.transform(size)
dot.location *= LENGTH / NOMINAL
finish(key, "Key")
key.data.materials.append(metal("Worn brass", BRASS, (.34, .25, .11, 1), .27))
dot.data.materials.append(plain("Blue dot", BLUE, 0, .08, Transmission_Weight=.35, Coat_Weight=1.0))
dot.parent = key

# ---------- exports ----------
def select(obs):
    for o in scene.objects: o.select_set(o in obs)
    bpy.context.view_layer.objects.active = obs[0]

def write_3mf(path, obs):
    """3MF stores its unit, so slicers cannot misread the size."""
    parts, items = "", ""
    for i, o in enumerate(obs, 1):
        o.data.calc_loop_triangles()
        v = "".join(f'<vertex x="{p.co.x:.5f}" y="{p.co.y:.5f}" z="{p.co.z:.5f}"/>' for p in o.data.vertices)
        t = "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(q.vertices) for q in o.data.loop_triangles)
        parts += f'<object id="{i}" name="{o.name}" type="model"><mesh><vertices>{v}</vertices><triangles>{t}</triangles></mesh></object>'
        items += f'<item objectid="{i}"/>'
    head = '<?xml version="1.0" encoding="UTF-8"?>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", head + f'<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>{parts}</resources><build>{items}</build></model>')

for fn, obs in prints.items():
    select(obs); bpy.ops.wm.stl_export(filepath=f"{OUT}/{fn}.stl", export_selected_objects=True, apply_modifiers=True)
    write_3mf(f"{OUT}/{fn}.3mf", obs)
for o in [solid, *halves]: bpy.data.objects.remove(o)
# GLB: metres, with a plain PBR material because procedural nodes do not export
worn = key.data.materials[0]; key.data.materials[0] = plain("Brass", BRASS, 1, .3); key.scale = (.001,) * 3
select([key, dot])
bpy.ops.export_scene.gltf(filepath=f"{OUT}/key.glb", use_selection=True, export_apply=True)
key.data.materials[0] = worn; key.scale = (1, 1, 1)
bpy.data.orphans_purge(do_recursive=True)

# ---------- scene ----------
key.location.z = TOP + .02
bpy.ops.mesh.primitive_plane_add(size=900); table = bpy.context.object; table.name = "Table"
tm = plain("White laminate", (.62, .60, .575, 1), 0, .42); table.data.materials.append(tm)
n, l = tm.node_tree.nodes, tm.node_tree.links
tx = n.new("ShaderNodeTexNoise"); tx.inputs["Scale"].default_value = 1.6; tc = n.new("ShaderNodeTexCoord")
bp = n.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = .12; bp.inputs["Distance"].default_value = .2
l.new(tc.outputs["Object"], tx.inputs["Vector"]); l.new(tx.outputs[0], bp.inputs["Height"])
l.new(bp.outputs[0], next(x for x in n if x.type == "BSDF_PRINCIPLED").inputs["Normal"])

def area(name, loc, size, power, col):
    li = bpy.data.lights.new(name, "AREA"); li.shape = "RECTANGLE"; li.size, li.size_y = size; li.energy = power; li.color = col
    o = bpy.data.objects.new(name, li); o.location = loc
    o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler(); scene.collection.objects.link(o)
area("Key light", (-110, 120, 130), (70, 40), 330000, (1, .93, .84))
area("Strip", (140, 60, 90), (15, 130), 130000, (1, .95, .9))
area("Overhead", (30, 10, 330), (260, 200), 60000, (1, .97, .93))
area("Fill", (0, -190, 120), (160, 60), 90000, (.86, .93, 1))
w = bpy.data.worlds.new("World"); scene.world = w; w.use_nodes = True
bgn = next(x for x in w.node_tree.nodes if x.type == "BACKGROUND"); bgn.inputs[0].default_value = (.8, .85, .9, 1); bgn.inputs[1].default_value = .3

def camera(name, loc, target, lens=85, ortho=None):
    c = bpy.data.cameras.new(name); c.lens = lens; c.clip_end = 5000; c.clip_start = 1
    if ortho: c.type = "ORTHO"; c.ortho_scale = ortho
    o = bpy.data.objects.new(name, c); o.location = loc
    d = Vector(target) - Vector(loc)
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler(); scene.collection.objects.link(o); return o
MID = (LOOP[1] + R_LOOP - NECK_L - BLADE_L) / 2
angled = camera("Cam angled", (-55, -120, 150), (1, MID, 0), 95)
top = camera("Cam top", (0, MID, 300), (0, MID, 0), ortho=78)
scene.camera = angled
r = scene.render; r.engine = "CYCLES"; scene.cycles.samples = 32; scene.cycles.use_denoising = True
r.resolution_x, r.resolution_y = 1100, 1500
scene.view_settings.view_transform = "AgX"; scene.view_settings.look = "AgX - Medium High Contrast"

bpy.ops.object.select_all(action="DESELECT")
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=f"{OUT}/key.blend")

if "--no-render" not in sys.argv:
    os.makedirs(f"{OUT}/renders", exist_ok=True)
    def shot(cam, fn): scene.camera = cam; r.filepath = f"{OUT}/renders/{fn}.png"; bpy.ops.render.render(write_still=True)
    if "--draft" in sys.argv: scene.cycles.samples = 16; r.resolution_percentage = 45
    only = next((a.split("=")[1].split(",") for a in sys.argv if a.startswith("--shots=")), ["angled", "front", "back"])
    for name, cam in (("angled", angled), ("front", top), ("back", top)):
        key.rotation_euler.y = math.pi if name == "back" else 0
        if name in only: shot(cam, name)
