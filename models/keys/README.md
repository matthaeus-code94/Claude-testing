# Key models

Two display replicas modelled in Blender from reference photos: a brass BKS key and a nickel-silver locksmith key.

| File | Use |
| --- | --- |
| `keys.blend` | Editable scene with materials, lights and cameras (mm) |
| `keys.glb` | Both keys for web, AR or game engines (metres, plain materials) |
| `key_bks.stl`, `key_locksmith.stl` | Watertight meshes for 3D printing (mm) |
| `build_keys.py` | Rebuilds everything: `pip install bpy shapely && python build_keys.py` |
| `renders/` | Preview images |

The teeth, grooves and stamped codes are generic placeholders, so these are not working keys.
Sizes are estimated from the photos. The backs were not photographed and are plain.
The script uses the Liberation fonts from `/usr/share/fonts/truetype/liberation/`.
