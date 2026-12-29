# Key model

One double-sided display replica modelled in Blender from reference photos: BKS side on the front, locksmith side on the back.

| File | Use |
| --- | --- |
| `key_print.3mf` / `.stl` | One solid piece, for resin printing |
| `key_print_halves.3mf` / `.stl` | Front and back halves lying flat, for filament printing; glue the flat faces together |
| `key.blend` | Editable scene with materials, lights and cameras |
| `key.glb` | Web, AR or game engines (metres) |
| `build_key.py` | Rebuilds everything: `pip install bpy shapely && python build_key.py` |

**Size:** 70.0 x 26.0 x 2.8 mm. Proportions were measured in the photos; absolute size and thickness are estimates.
To match a real key, measure it from loop to tip and run `python build_key.py --length=<mm>`.

The teeth, grooves and stamped codes are generic placeholders, so this is not a working key.
The script uses the Liberation fonts from `/usr/share/fonts/truetype/liberation/`.
