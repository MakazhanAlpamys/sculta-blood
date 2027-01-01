# Progress

State of the Blood rewrite of Sculta v0.6.0. Read this first, then `git log`.

`package.blood` has `caps`: the compiler refuses code that wants the network, other programs or the clock, and the build refuses C
functions that are not in `ffi.symbols`. `main` provides the three services it needs by name, because `std.sys.Host` has them all.

Files are named here without their folder, such as `lex.blood` or only `lex` for `src/lang/lex.blood`. `README.md` says what each
folder is for.

## Phases
| Phase | State |
|---|---|
| 0. Spike | done |
| 1. `eval` core | done, see the list of known differences |
| 2. Booleans, bevel, shell and the rest of the core `spec` | done, see its list of known differences |
| 3. GLB, STL, OBJ | done, the files are equal byte for byte |
| 4. PNG preview | done, all pixels are equal |
| 5. lint, spec, MCP | done, see its list of known differences |
| 6. The rest | done, except what was not planned (CAD suite, print, FEM, sheet metal, server, WASM), see its section |

## Spike
Its program is in the history: `git show b1787ee:spike/main.blood`. The same work in Rust (`-O`, overflow checks on, x86-64-v3) for comparison:

| Work | Blood | Rust |
|---|---|---|
| Build 6 M points | 24 ms | 26 ms |
| Area of 2 M triangles, 10 times | 82-92 ms | 93 ms |
| Weld 6 M points through a `Map` | 148-177 ms | 311-334 ms (SipHash) |
| 3 M edges in a `Map` | 152-167 ms | 272 ms |
| Sort 2 M `f64` with a closure | 563-631 ms | 87-91 ms |
| Write a 100 MB STL | 132-145 ms | 152-155 ms |

- The results are equal bit for bit (area sum, median, STL bytes). Blood does not fuse `a*b+c`.
- `std.f64.sin`/`cos` differ from the C runtime in the last bit for 2% of arguments. Rust on Windows uses the C runtime, so `Libm` in `geom.blood` binds it through FFI.
- Sorting is slow: `sort_by` on 2 M structs takes 0.5-0.7 s, `Vec<u64>.sort()` 0.22 s. Prefer packed `u64` keys, buckets or counting sorts in hot code.
- No blocker found.

## Phase 1
Every script of the phase matches (01, 02 without booleans, 04, 06, 07). All matching scripts give the same
statistics to the last bit, not only within the tolerance (checked with a one-off script over the JSON).
`parity.py` compares report texts, warnings and error messages as well.

How the code is laid out:
- `lex.blood` tokens; `eval.blood` walks the tokens and evaluates at once, without a syntax tree, so that errors
  come in the same order as upstream; `value.blood`, `args.blood`, `rules.blood` values and call arguments.
- `calls.blood` maths, lists and scene calls; `make.blood` primitives; `ops.blood` operations after `|`.
- `scene.blood` parts, checks, checkpoints and the report. Meshes live in one list (`Meshes`) and values hold an
  index. A mesh that a name refers to is copied before a change, a temporary one is changed in place.
- `mesh.blood`, `mesh_edit.blood`, `stats.blood`, `prims.blood`, `revolve.blood`, `extrude.blood`, `region.blood`
  geometry; `select.blood` face selectors.

Known differences:
- Anything that is missing fails with "not implemented in sculta-blood yet" and exit code 1.

## Phase 2
Everything that the core part of `oracle/sculta.exe spec` lists works. `scripts/fuzz.py` compares random scripts:

| Kind | Scripts compared | Differences |
|---|---|---|
| `booleans` | 9000, 1800 of them with `--exact` | none |
| `reshape` (subsurf, extrude, inset) | 6000 with `--text`, 1100 with `--exact` | none |
| `hollow` (shell, solidify) | 6500, 1100 with `--exact` | none |
| `bevel` | 3000, 1100 with `--exact` | none |
| `forms` (tube, sweep, loft, sheet, gear, thread, text) | 1700, 1100 with `--exact` | none |
| `queries` (inst, section, clearance, features) | 8500, 5100 with `--exact` | 17 with `--text`, see below |

Since phase 5 the JSON of `eval` is equal character by character, also the volumes, which are long sums.

How the code is laid out:
- Booleans: `boxes` (two aligned boxes), `patch` (only the faces near the tool), `boolean` (the general way),
  `split` + `cdt` + `seam` (cut triangles along the seam), `net` + `planes` (merge flat areas), `weld`, `shell`, `joints`,
  `flips`, `mend`, `simplify`, `refine` (clean up), `verdicts` + `overlaps` (is the result sound), `shifts` (what to
  say about a nudged tool), `joins` (batches), `bvh`. `bisect` cuts by a plane.
- Operations: `reshape` dispatches; `subsurf`, `faces` (extrude, inset), `prism` + `hollow` (shell, solidify),
  `edges` + `rims` + `bevel`.
- Forms: `shapes` dispatches; `sweep`, `loft` (also sheet and thread), `gear`, `letters`.
- Queries: `queries` dispatches; `instances`, `section`, `gap` + `search` (clearance), `features` + `facts`, `chords`.

Known differences:
- Above 100 000 triangles in one box tree the Rust library may pick medians in another way after 16 unlucky rounds.
  Not seen so far.

`blood-lint.json` allows `large_copy_struct` (surfaces and boxed triangles are plain numbers of 96 and 120 bytes)
and lists `Query` as a type that is not copied. Everything else in `blood lint` is clean.

Speed (`python scripts/bench.py FILE...`, best of 7, evaluation only). Upstream uses several threads and SIMD for this.
Measured again after phase 6; the computer ran slower than in earlier measurements, so compare only within a row:

| Script | Reference | Ours |
|---|---|---|
| `05-upstream/bench_csg_flange72_batch` | 114 ms | 149 ms |
| `05-upstream/bench_csg_plate100_batch` | 99 ms | 122 ms |
| `05-upstream/bench_csg_chain40_holes` | 65 ms | 89 ms |
| 400 holes in a plate | 264 ms | 371 ms |
| 500 holes that touch each other | 1442 ms | 1199 ms |
| Two balls of 96 segments, cut (whole process) | 39 ms | 50 ms |
| All 31 scripts of `05-upstream` | 1 | 1.2 to 1.9 times as long, 1.36 in the middle |

`blood profile` cannot sample on Windows (it needs `perf`, `xctrace` or a separately built `libprof.so`).
On Linux `package.blood` and `geom.blood` need `hypot` instead of `_hypot`; with that the build works in WSL.

## Phase 3
`eval --out FILE[,FILE] [--scene] [--pivot NAME] [--smooth DEG]` writes `.glb`, `.stl` and `.obj`.

**Tolerance: none.** `parity.py` exports every corpus script with both programs, once the last part and once the whole
scene, in all three formats, and the files have to be equal byte for byte. 162 of 162 scripts match. If a file ever
differs, `parity.py` decodes it and says which numbers do. A line `# flags: ...` in a script adds command line options.

`fuzz.py exports` makes scenes with materials, groups, pivots, smoothing, equal shapes and instances. `--files` compares
the files for the other kinds. With `--files --text`: 3600 `exports`, 500 to 2100 of each other kind. No file differs; 3
reports do, see below. The bytes also showed last-bit differences that phase 2 could not see (an order of additions in
`inset`, the sign of a zero in bounds and planes). They are fixed.

The exports run with `--no-strict`, so `parity.py` now also compares reports about broken solids. That found a gap from
phase 1: without strict mode self-intersections were not reported, and `ok` was true. Fixed.

How the code is laid out:
- `shade` corner normals; `pack` triangles and shared vertices of one material; `gltf` the file; `placing` transforms
  and the search for equal shapes; `export` what goes into which file; `stl`, `obj`; `num` how numbers are printed.
- Upstream edits the JSON of a finished GLB through a library that reads some 17-digit numbers one bit off. `reprint_json`
  does the same; without it 62 of 119 GLB files of the corpus would differ.
- `std.f32` prints a number halfway between two short ones with the even digit, Rust with the larger one (`Decimal.of32`).

Known differences:
- When a file cannot be read or written the reason has the words of Blood ("No such file or directory"), not of Windows.
- `.blend` and `.fbx` are not written: upstream starts Blender for them. We refuse with "not implemented in sculta-blood yet".

Speed (`python scripts/bench.py --files FILE...`, best of 7, extra time for the export with writing the file):

| Scene | GLB, reference / ours | STL | OBJ |
|---|---|---|---|
| One smooth part, 74 000 quads | 26 / 31 ms | 3.4 / 2.4 ms | 40 / 40 ms |
| 1600 instances of a bevelled box | 3.1 / 3.0 ms | 34 / 25 ms | 89 / 56 ms |
| Plate with 100 holes | 7.2 / 7.1 ms | 0.5 / 0.6 ms | 3.8 / 6.1 ms |

`std.sys.Fs.write` takes 11 ms for 7 MB, `open` + `write_all` + `close` 2 ms (`write_file` in `files.blood`).

## Phase 4
`eval --render PNG`, `eval --out x.png` and `render --out PNG` draw previews, with `--view`, `--mode`, `--size`, `--aa` and
`--scene`. `bisect` (section mode needs it) also works as an operation now.

**Tolerance: none.** `parity.py` draws every corpus script with both programs in seven ways (`PICTURES`) and all pixels
have to be equal. The PNG files themselves differ, since upstream compresses with its own code; the rows inside are
equal. `fuzz.py KIND COUNT
FIRSTSEED --pictures` draws three previews per random script with random options: 5900 scripts of all kinds but `queries`,
no pixel differs. `fuzz.py bisect`: 2000 scripts with `--files --text`, no difference.

How the code is laid out:
- `preview` what is drawn and from where; `canvas` pixels: triangles, lines, outlines, text; `light` how a surface looks;
  `shadow` the shadow on the ground in the view "ISO"; `ruler` mode `scale`; `png` the file.
- Colours and depths are `f32`. The order in which they are added up along a row (four lanes at a time, then the rest from
  its own start) shows in the last bit, so `canvas` keeps it.
- Every view is drawn by a thread on a canvas of its own pixels (`Canvas.for_pane`), and `Canvas.of_parts` puts them
  together. Upstream also skips hidden areas early; we do not.
- A cut keeps the smoothing ranges of the uncut mesh although its faces have other numbers (`Mesh.full_spans`). That is
  upstream's behaviour and shows in sections of scenes with different `smooth()` angles.

`render --camera FILE` and `render --turntable N` came in phase 6.
Textures and vertex colours are not drawn, since nothing can make them yet.

Speed (`python scripts/bench.py --pictures FILE...`, best of 7, extra time for the preview, reference / ours):

| Scene | 512 px, four views | 512 px, `iso` | 2048 px, `--aa` |
|---|---|---|---|
| Box | 1.3 / 1.8 ms | 1.7 / 2.1 ms | 61 / 62 ms |
| `14-preview/glass` | 3.5 / 4.0 ms | 3.3 / 3.8 ms | 99 / 104 ms |
| Smooth ball, 4 600 quads | 6.3 / 9.4 ms | 7.3 / 7.5 ms | 97 / 125 ms |
| Smooth part, 73 000 quads | 41 / 76 ms | 49 / 52 ms | 223 / 247 ms |

## Phase 5
`lint` (also `eval --critique`), `spec`, `version`, the corrected lines at the end of error messages, and the MCP server
`sculta mcp` (upstream has a separate program `sculta-mcp`).

**Tolerance: none.** `parity.py` runs `lint` on every corpus script with four sets of options (`LINTS`), as text, as JSON
and as `eval --critique --json`; all characters have to be equal except elapsed times. A `.jsonl` file in the corpus is an
MCP session: both servers get it, and all answers, written files and pictures (by pixels) have to be equal. An `.args`
file holds command lines; exit codes, output, messages and files have to be equal.

**Result: 566/566 match** (corpus/ with sessions and command lines).

New corpus folders: `16-lint`, `17-messages` (wrong scripts), `18-mcp` (sessions), `19-cli` (command
lines). New kinds for `fuzz.py`: `assembly`
(parts and copies that touch, overlap or almost touch), `mistakes` (damaged scripts), `sessions` (random calls).
Last runs with new seeds: `assembly` 1500/1500, `sessions` 700/700, `mistakes` 2499/2500 (the last one needs `sadd`).
Eight reviewers wrote about 11,000 further inputs. What they found is fixed; the rest is in the list below.

How the code is laid out:
- `options` the command line; `main` the verbs; `files` writing; `specs` the texts of `spec`; `json` reading and printing JSON
  as the Rust library `serde_json` does, with its error messages and its way to round numbers.
- `session` a script is one transaction: after an error the scene is as before, and one script is one step for `undo`.
  `repair` tries corrected lines on the scene for up to 0.4 s and offers one that works.
- `lint` rules for one part, search for close pairs, how two parts meet; `gap` and `overlaps` do the geometry.
- `mcp` the protocol; `tools` the four tools; `guide` prompts, resources and descriptions of the tools.

Bugs of earlier phases that the stricter comparison found, all fixed: `rollback()` also reset the chord tolerance; the
volume of parts with warped faces differed in the last digit; numbers from 1e16 on had no `+` in the exponent in GLB files;
shells inside a shell that is not closed were not reported; after a boolean on an operand that crosses itself, later
operations trusted the boolean although upstream checks again (`keeps_verdict` in `eval`).

Known differences:
- The server calls itself `sculta-blood` and its version, and the description of the tool `export` lists only the formats
  that work. `help` and `version` have their own texts.
- `spec` prints line ends as LF; the Windows build of upstream has CRLF in `spec --gbnf`.
- `spec` describes the whole language of upstream, also what belongs to phase 6 here. Calling that fails with "not implemented
  in sculta-blood yet". `doctor` is refused with exit code 2.
- With `--root` we also refuse `a.stl:stream` and take `C:a.stl` relative to the first root folder.
- If the program itself crashes in a tool call, the server ends. Upstream catches that and answers with an error.
- Messages of the operating system are worded as on Unix ("No such file or directory"); upstream shows those of Windows.

Speed (wall time in ms, best of 3 to 5 runs, upstream uses several threads; the computer ran slower for the second half):

| | upstream | ours |
|---|---|---|
| start and an empty script | 4 | 5 |
| `lint --report-disjoint`, 4096 pairs | 8 | 7 |
| session: 50 small edits next to a plate with 81 holes | 46 | 71 |
| session: 20 calls in a scene with 2000 parts | 131 | 103 |
| session: 20,000 pings | 51 | 65 |
| session: a plate and two other parts, sent 30 times with a change at the end | 178 | 232 |
| session: the same with a change at the start | 189 | 237 |
| `lint`, 400 parts | 18 | 20 |
| `lint`, 400 balls that overlap | 69 | 99 |
| `lint`, 8 balls in balls | 22 | 25 |
| session: the same plate sent 30 times | 206 | 209 |
| session: 20 changed plates with 81 holes | 2037 | 2818 |
| session: 60 scripts with 8 balls in balls | 6668 | 643 |
| session: 9 previews of 1024 pixels | 247 | 237 |
| `uv()` of 558 charts | 268 | 102 |
| `uv()` of a cut ball | 126 | 86 |

Threads (`threads.blood`): what needs them says `needs { Engine }`, which is `Libm` and `std.tasks.PoolTasks`. Shared are the
pairs of parts in `lint`, the views of a preview, the triangles of large booleans, the check for faces that pass through each
other, the trees over many boxes, the charts of a ball, and the ways to pack charts.
- A result never depends on threads: items have numbers, and the answers are put together in that order.
- Small jobs stay on one thread, because the first use of the pool costs about 1 ms. Most scripts of the corpus are small. So
  after a change to shared code, build once with all limits lowered (`portions`, `share_of`, `Body.run`, `Shelf.pack`, and 20 in
  `Bvh.build_shared`, whose branches must have more than 4 boxes) and run `parity.py` and `fuzz.py` on that build. Done for
  the whole corpus and 2,100 random scripts: no difference.
- The final build: 12,000 random scripts of all 28 kinds of `fuzz.py` with 59,000 files, no difference; 60 runs of a large
  script always give the same answer. Waiting threads of the MCP server take no processor time.

## Phase 6
The owner wants the work to go on without stops. Order: the operations of `spec` that are missing, then UV and
`load`, then cheap formats, `convert`, `inspect` and cameras. Not planned: the CAD suite, print, FEM, sheet metal, server, WASM.

Done, with corpus folder and kind of `fuzz.py`:
- 2D sketches (`20-sketches`, `sketches`): `outline` (shapes, rounding), `arrange` (cutting sides at all crossings, joining
  regions, `offset2d`), `sketch` (the calls).
- Curves (`21-curves`, `curves`): `curves` (`bezier`, `nurbs`, `spline`, `nurbs_surface`), `hull` (`hull`, `merge`), `noise`
  (`noise`, `scatter`), `motion` (`swing_clear`, `slide_clear`, `connected`).
- Deforming (`22-warps`, `warps`): `slices` (cuts a mesh so that it can curve, turns parts back that came out inside out),
  `deform` (the modes of `deform`, `offset`), `mapping` (`map_surface`, `conform`), `warps` (the calls).
- New triangles (`23-remakes`, `remakes`): `decimate` (`decimate`, `lod`), `voxels` (`remesh`, and the grid that it shares
  with smooth booleans), `blend` (`smooth_add` and its relatives), `heal` (`repair`), `facets`.
- Files (`24-files`): `disk` (which files a script may read, `load_csv`, `load_json`, `include`), `relief` (`heightfield`).
  Everything that runs a script needs the service `std.sys.Fs` now; tests give it `std.sys.MemFs`. Bevel gears, worms and
  ring gears are in `gear`.
- Drawing on faces (`25-drawings`, `drawings`): `imprint`, `bars` (`grid_on`).
- Cameras and lights for glTF (`26-stage`, `exports`): `stage` (`camera`, `light`, `sun`).
- Shafts in holes as true cylinders (`12-queries/exact_*`, `fits`): `fit` (`clearance(analytic=true)`).
- Letters from a TrueType file (`24-files/font_*`): `typeface` (`text3d(font=)`). Checked with 1000 texts in the fonts of
  Windows, 400 of them in damaged files. `corpus/24-files/tiny.ttf` is our own, made by `scripts/tiny_font.py`.
- Picture points, vertex colours, tangents and decals (`27-coats`, `coats`): `skin` (what a face carries at its corners, and
  the marks of a mesh), `coat` (`uv(fn=)`, `box_uv`, `vcolor`, `bake_color`, `tangents`, `decal_anchor`, and how a script's
  function is called), `tint` (colours through booleans and `decimate`), `tangent` (what the GLB needs). 5000 random scripts
  with `--files --text` and 300 with `--pictures`, none differs.
- Models (`29-models`, `models`): `load` (`load`, `load_scene`, `load_solid`), `read_gltf` (the file and its data), `read_nodes`
  (the tree of nodes, groups, copies), `read_mesh` (triangles), `read_looks` (surfaces, materials, images), `read_obj`,
  `read_stl`, `read_text`. `picture` keeps images for `mat(texture=)` and for loaded materials; they are never decoded. `fuzz.py models` writes files
  with `scripts/models.py`: all layouts that we know of, and damaged ones. 5900 files and 870 more that the reference exported
  give the same messages, meshes and exported files, except two: one has vertices at 1e29 next to others at 1, the other a sign of zero.
  `28-models` holds the model files and three scripts that load nothing. Until January 2027 it also had 97 scripts that named
  the files from the root of the repository. Scripts run in their own folder, so 95 of them only tested a missing file, and
  "1030/1030" of commit `51cf94f` was empty for them. `29-models` has the same 97 scripts with paths that work (97/97, 48 make
  a model). The owner agreed to delete the old ones. `parity.py` now prints how many
  scripts make a model and how many files were compared.
- Formats (`30-formats`, `models`): `.gltf`, `.3mf`, `.ply` and `.off`, reading and writing: `threemf`, `ply`, `off`, with `zip`,
  `inflate` and `xml` below them (own ones, because the messages about damaged files have to be those of upstream).
  `parity.py` and `fuzz.py --files` write every script in all these formats, byte for byte. 30,000 random files, 900 that
  the reference exported and 1250 random scenes: no difference below 1e154.
- `sculta convert` (`31-convert`, `conversions`): `convert`, with `read_obj_parts` in `read_obj` and `Mesh.stl_text`. It reads
  and writes the formats above, and `.png` and `.sculta` as upstream does. `Space` (`pack`) says how a model lies in a glTF file,
  because `--to-up z` leaves Z up. 3600 random sets of commands wrote 15,217 files, none differs. `parity.py` leaves out the
  number of bytes that is printed for a PNG (the pixels are equal, the compression is not).
- `sculta inspect` (`32-inspect`, `conversions`): `inspect`. Planes, holes and walls were there since the tool `inspect` of the
  MCP server; new is their JSON.
- Sizes (`33-sizes`, `fuzz.py KIND --resize`): the random scripts made parts of 1 to 10 units, but models in millimetres have
  hundreds. With parts 1000 times larger or smaller and changed again after that, 4 of 13,000 scripts differed. Causes: the
  search for ears did not skip points far from the ear; a part that was scaled forgot that its shells do not overlap; and
  `bevel` on a broken mesh kept faces that upstream loses (a vertex with two separate fans). All fixed.
- `sculta render --camera` and `--turntable` (`34-cameras`, `cameras`): `camera` (reading the JSON with the messages of serde,
  `Sight`: where points lie on the picture, and cutting off what is next to the eye). `canvas` got `Glaze` (colours that keep
  their place in perspective) and triangles that reach millions of pixels outside the picture. 2100 random sets of cameras
  drew 17,000 pictures, all pixels are equal.
- `uv` and `unwrap` (`35-unwraps`, `unwraps`), the last operation of the language: `charts` (groups of faces, turning a chart
  into its smallest rectangle), `flatten` (least squares conformal maps and a relaxation after them), `unroll` (cylinders, cones,
  balls and rings), `weave` (quads in rows and columns), `policy` (two small networks with upstream's weights), `atlas`
  (packing), `unwrap` (cutting and the call). 2000 random scripts wrote 17,000 files, all bytes are equal.
- `sculta draw`, `--draw`, `--callouts`, `--fit`, and `.dxf` and `.svg` as exports (`36-blueprints`, `blueprints`): `blueprint`
  (the sheet with its four views, sizes and labels of holes), `hidden` (which parts of a line are behind the model), `pdf` (the
  finished SVG as a page, as upstream does it), `dxf`. `parity.py` and `fuzz.py --files` now write a drawing of every script
  as SVG and PDF, and the model as DXF. 500 random sets of commands and 1150 random scripts: no byte differs.
- Reading `.dxf` and `.svg`, `convert --extrude` and `--section` (`37-outlines`, `models`, `conversions`): `contour` (sections as
  files, solids from outlines inside of each other), `read_dxf`, `read_svg`. 15,000 random files and 700 random sets of commands:
  no difference. One known: after a number behind the `Z` of a path (`... Z 5 5`) upstream never returns; we end the path there.
- The compact dialect, `--dialect compact` (`38-compact`, `compact`): `compact` (one command per line, on the same operations).
  2300 random scripts with `--files --text`: no difference. Combining a part of many faces with itself takes minutes in both.
- `bevel(shape=)` on any edges (`39-profiles`, `profiles`): `profiled`. Edges get the profile of a superellipse, and corners a net
  of quads that is relaxed like a soap film. What it cannot do goes to the usual bevel, as upstream does. 2200 random scripts:
  two differences, both fixed. One was in a message (the hint about missing room also appears if only `segs=` was too high),
  the other in the last bit of `pow`, see below.
- `.dae`, `.amf` (plain or zipped) and `.x3d`, to read and to write (`40-xml-models`, `models`, `conversions`): `xml_models` (places
  of nodes, polygons, text of elements), `dae`, `amf`, `x3d`. `parity.py` writes them for every script of the corpus. 25,500 random
  files brought into Collada at a millionth of a metre per unit, 250 scripts that load some and 100 sets of commands: no difference.
- `.wrl` and `.vox`, to read and to write, with `convert --voxel-res` (`41-vrml-voxels`): `wrl` (tokens, and nodes read on the
  spot), `vox` (chunks, palette; solids are cut into voxels by lines along z). 24,000 random files: no difference. The new
  formats showed that a colour clamped to 0 keeps the sign of -0 upstream (`unit32`).
- `.usda` and `.usdz`, to read and to write (`42-usd`): `usd`. Things (`Prim`) are cut out of the text as upstream does it, not
  parsed by the grammar of USD, because what is accepted depends on that. 41,000 random files of all formats: one difference, fixed:
  upstream sums the volume that decides which side is outside in two ways (`turn_outward_if_closed`, `face_outward_if_closed`).
- `.fbx`, to read (`43-fbx`): `fbx`, binary and as text, which both become `FbxNode`s. Upstream writes `.fbx`, and reads and writes
  `.blend`, only by starting Blender; we refuse that. 22,500 random files: no difference.
- `.step` and `.stp`, to write (`44-step`, `rounds`): `lift` cuts a mesh into regions of exact surfaces (`Face.surf`), finds the
  corners and edges between them and moves the corners to where the surfaces meet; `fit_curve` finds the line, circle, ellipse
  or spline of an edge; `step` writes that, `step_flat` the flat faces of a mesh that is no such solid, and `step_scene` the file
  with its groups and colours. `parity.py` compares STEP files of the whole corpus byte for byte. 16,000 random scripts of 21
  kinds: one difference, fixed (a quad that could be split both ways; upstream measures its diagonals in two ways).
- `sculta ledger` (`45-ledger`, `journals`): `ledger` counts what a session has spent its tokens on, from the journal of
  `mcp --log` and transcripts of the agent. 1700 random sets of commands: no difference.
- `sculta doctor` is refused. It looks for the WASM build of the original, and for Node to run it; we have neither.
- A solid whose triangles are all too thin for a boolean (a needle 1e13 times as long as wide) now gives way to the other
  solid as upstream's does (`03-booleans/needles`); we had left out the tag, and kept the part in `cut`.
- `power.blood`: the `pow` of `ucrtbase.dll` gives another last bit than the one that upstream has linked statically, for 267 of
  a million random pairs. All other functions of `Libm` agree (a million arguments each). Both are `pow.c` of Arm's
  optimized-routines with tables of 256 entries; the static one fuses multiplications with additions. `power` does the same: of two
  million pairs 14 differ, all with results above 1e222, which are left to the system's function.
- `fuzz.py --bits` makes every part 1e11 times as large at the end, so that the files show all bits of the coordinates (GLB has
  32-bit numbers and OBJ six decimals, which hid the above). 4000 scripts of 19 kinds: no difference.

- A session remembers up to 32 MB of finished operations, as upstream does (`46-resent`, `edits`): `memory` describes all that
  goes into an operation with 128 bits (`Fingerprint`) and keeps what came out, with its messages. The numbers of operations in
  faces (`Face.op`) go up through a session, so only their order is described, and they are translated when a result is used
  again. Checked parts and pairs of parts in `lint` are remembered, too. Only `mcp` does this, where it can help. 10,000 random
  sessions of `edits` (one script, sent again and again with changes): no difference but one that was older. After a script
  that failed, `lint` still has to report the wrinkles of its `subsurf`.
- `lint` looks for the distance of two parts in two trees at once (`Block.gap_sq`), and only as far as it matters, as upstream
  does. With parts inside each other this is up to 40 times as fast as before.

- A last hunt (`47-edges`): 19 testers, each with one area of phase 6, compared about 80,000 inputs of their own. Found and
  fixed: the order in which two wrong arguments are reported, `noise` beyond 2^63, group of a part without a name, leftovers of
  slivers in STEP files, parts of no volume that turn inside out when `convert` turns them, corrections that read files, sums
  beyond 2^64 in `ledger`, paths such as `none/../a.csv` and `a.csv.` (`native_path`), and the following.
- A script gives back replaced meshes after every 16 MB (`Eval.tidy`): 1200 booleans on one part took 916 MB, now 36.
- States for `undo` and checkpoints are kept once and referred to by number (`Past`). Before, every call copied all of them.
- Trap: `f(if c { a.cloud } else { other })` copies the whole struct. One in a loop (`agreed_splits`) made booleans that
  fail on 500 touching tools 5 times as slow. Write `if c { f(a.cloud) } else { f(other) }`.

Known differences of phase 6:
- `map_surface(...)` that is not behind a `|` never ends in upstream. We say what is missing.
- Paths: names with a stream (`a.csv::$DATA`, `x:y.stl`), devices (`NUL`) and `C:name` are refused or read otherwise. With
  `--root` we also refuse to write names that end with a dot.
- Triangles with sides above 1e77 have no area in 64 bits: the sign of zeros in the normals of a GLB, and how many corners
  share one, can differ. A `.dxf` with an outline of such a size can fail with another message.
- Booleans of parts that are 1e13 times as large as their thinnest side or as the tool: one program may refuse the result as
  lost where the other returns it (4 of 400 scripts made for this case). Coordinates have no digits left there.
- The sign of a zero in the bounding box of `--json`, where some vertices have 0 and others -0 (8 of 6000 mirrored parts that
  were made for this case). Which of them wins depends on how upstream's compiler unrolled the loop; `Bounds.of` follows the
  usual one of its copies. For the positions in a GLB the rule is known exactly (`Pack.bounds`: eight lanes, then the rest).
- Coordinates above 1e154 in a PLY file with `double` columns: the square of a length is infinite there, and the normals and
  shared corners in the GLB can differ. An infinite bound is refused as in upstream, but without the column of its JSON.
- Repair hints ("fix line 3: ...") have a limit of 400 ms of real time, in upstream too. On a busy computer either program can
  give fewer of them: the reference did so in 1 of 200 runs of `17-messages/budget_three_lines_exact`, 12 at a time. When only
  `17-messages/budget_*` differ, run that folder alone.

`unstable` is the quicksort of the Rust library (ipnsort). Upstream sorts candidates with equal keys by it, so the order it
leaves them in shows in answers: the closest points of `clearance` and the number of creases that `subsurf` reports.

## Notes on upstream
- `corpus/expected` compares exact counts of vertices, edges, faces, triangles and tags. The boolean kernel therefore has to be ported step by step, not only be correct.
- Upstream's buffer pools only save time. We leave them out. Its certificates (what is known about a
  mesh) can change an answer, so `Mesh.is_clear` follows them.
