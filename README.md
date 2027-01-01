# sculta-blood

A headless 3D modelling engine for scripts and agents, written in [Blood](https://github.com/anomalyco/blood).
It is a rewrite of [Sculta](https://github.com/wrong-nebula/sculta) v0.6.0 and runs the same Sculta-Pipe scripts:

```
wall = box(4, 0.2, 2.5, z0=0)
door = box(0.9, 0.4, 2, at=(0.8, 0, 0), z0=0)
```

```
sculta eval wall.sculta                          # check the parts and print their statistics
sculta eval wall.sculta --scene --out wall.glb   # also export them; .gltf .stl .obj .3mf .ply .off work too
sculta render wall.sculta --scene --out wall.png # draw a preview; see --view and --mode
sculta draw wall.sculta --callouts --out wall.pdf # a technical drawing with sizes, also as .svg
sculta render wall.sculta --scene --turntable 36 # 36 pictures from all around; --camera FILE looks from one place
sculta lint wall.sculta                          # look for probable mistakes and for parts that collide
sculta convert part.3mf part.glb                 # from one format to another; also takes scripts
sculta inspect part.stl                          # measure a model file: parts, planes, round holes and walls
sculta eval --dialect compact part.txt           # the short dialect: new a box 1 1 1
sculta spec                                      # describe the language; also: sculta spec patterns
```

Scripts can load `.glb`, `.gltf`, `.obj`, `.stl`, `.3mf`, `.ply`, `.off`, `.dae`, `.amf`, `.x3d`, `.wrl`, `.vox`, `.usda`, `.usdz` and `.fbx` files with `load`, and the parts of
`.glb` files with `load_scene` and `load_solid`.
STEP files for CAD programs (`.step`, only to write) have exact cylinders, cones, spheres and circles where the script made them.
`load` also makes solids of the outlines in `.dxf` and `.svg` files.

`sculta mcp` serves the engine to a coding agent with the Model Context Protocol over standard input and output. The
agent gets the tools `eval`, `inspect`, `tx` and `export` for one scene that it changes step by step:

```json
{ "mcpServers": { "sculta": { "command": "C:/path/to/sculta.exe", "args": ["mcp", "--root", "C:/path/to/project"] } } }
```

`--root` limits the folders that the agent may write to, and `--log FILE` keeps a journal of all calls.

The goal is a smaller engine that behaves exactly like the original. `corpus/` holds scripts whose results are
compared with the original binary. `PROGRESS.md` says what works, what differs and why.

## Build and test
Needs Blood 0.0.28 and, on Windows, Clang 16+ with the MSVC build tools.

```
blood build                       # makes sculta.exe
blood test
python scripts/parity.py          # compare with the reference in oracle/
python scripts/fuzz.py exports 500 --text    # the same for random scripts
python scripts/show.py FILE       # where the report of one script differs
python scripts/bench.py FILE...   # time both programs
```

## Credits
Sculta was made by its upstream authors and is under the MIT licence, see `LICENSE.sculta`. The algorithms, the
language and the messages here follow it.
`power.blood` follows `pow` of Arm's optimized-routines (MIT, see `LICENSE.optimized-routines`).
