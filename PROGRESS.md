# Progress

State of the Blood rewrite of Sculta v0.6.0. Read this first, then `git log`.

## Phases
| Phase | State |
|---|---|
| 0. Spike | done |
| 1. `eval` core | done, see the list of known differences |
| 2. Booleans, bevel, shell and the rest of the core `spec` | done, see its list of known differences |
| 3. GLB, STL, OBJ | not started |
| 4. PNG preview | not started |
| 5. lint, spec, MCP | not started |
| 6. The rest | not started (needs the owner's choice) |

## Spike (`spike/`)
`cd spike && blood build -o spike.exe && ./spike.exe`. The same work in Rust (`-O`, overflow checks on, x86-64-v3) for comparison:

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
`parity.py --text` compares report texts, warnings and error messages as well.

How the code is laid out:
- `lex.blood` tokens; `eval.blood` walks the tokens and evaluates at once, without a syntax tree, so that errors
  come in the same order as upstream; `value.blood`, `args.blood`, `rules.blood` values and call arguments.
- `calls.blood` maths, lists and scene calls; `make.blood` primitives; `ops.blood` operations after `|`.
- `scene.blood` parts, checks, checkpoints and the report. Meshes live in one list (`Meshes`) and values hold an
  index. A mesh that a name refers to is copied before a change, a temporary one is changed in place.
- `mesh.blood`, `mesh_edit.blood`, `stats.blood`, `prims.blood`, `revolve.blood`, `extrude.blood`, `region.blood`
  geometry; `select.blood` face selectors.

Known differences:
- `; fix:`, `; hint:` and `; note:` texts that upstream adds to some error messages are missing (`repair.rs`). Planned with `lint`.
- Anything that is missing fails with "not implemented in sculta-blood yet" and exit code 1.

## Phase 2
Everything that the core part of `oracle/sculta.exe spec` lists works. 146 of 146 corpus scripts match; with `--text`
143 do, the other three are the hint texts above. `scripts/fuzz.py` compares random scripts:

| Kind | Scripts compared | Differences |
|---|---|---|
| `booleans` | 9000, 1800 of them with `--exact` | none |
| `reshape` (subsurf, extrude, inset) | 6000 with `--text`, 1100 with `--exact` | none |
| `hollow` (shell, solidify) | 6500, 1100 with `--exact` | none |
| `bevel` | 3000, 1100 with `--exact` | none |
| `forms` (tube, sweep, loft, sheet, gear, thread, text) | 1700, 1100 with `--exact` | none |
| `queries` (inst, section, clearance, features) | 8500, 5100 with `--exact` | 17 with `--text`, see below |

Only a volume, which is a long sum, may differ in its last digits; `--exact` allows 1e-13.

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
- `clearance` prints other closest points than upstream for about 1 random script in 200, when several pairs are equally
  close. Upstream orders equal candidates by an unstable sort of the Rust library. The distance is the same.
- Not there, and refused with a message: `bevel(shape=)` on edges other than rims and uprights, `gear(internal=true)`,
  `text3d(font=)`, `clearance(analytic=true)`. None is in the core `spec`.
- Vertex colours do not pass through booleans (colours come with `vcolor`, phase 6).
- The `boolean_approximate` mark of a whole session is always false. It needs a session, so it comes with MCP.
- Above 100 000 triangles in one box tree the Rust library may pick medians in another way after 16 unlucky rounds.
  Not seen so far.

`blood-lint.json` allows `large_copy_struct` (surfaces and boxed triangles are plain numbers of 96 and 120 bytes)
and lists `Query` as a type that is not copied. Everything else in `blood lint` is clean.

Speed (`python scripts/bench.py FILE...`, best of 7, evaluation only). Upstream uses several threads and SIMD for this:

| Script | Reference | Ours |
|---|---|---|
| `05-upstream/bench_csg_flange72_batch` | 41 ms | 77 ms |
| `05-upstream/bench_csg_plate100_batch` | 33 ms | 60 ms |
| `05-upstream/bench_csg_chain40_holes` | 24 ms | 38 ms |
| 400 holes in a plate | 95 ms | 149 ms |
| Two spheres of 256 segments, cut | 12 ms | 26 ms |
| All 28 measured scripts | 1 | 1.3 to 2.2 times as long, 1.55 in the middle |

`blood profile` cannot sample on Windows (it needs `perf`, `xctrace` or a separately built `libprof.so`).
On Linux `package.blood` and `geom.blood` need `hypot` instead of `_hypot`; with that the build works in WSL.

## Notes on upstream
- `docs/upstream-boolean-map.md`: call map of `boolean.rs`, made by a small model. Check a line before relying on it.
- `corpus/expected` compares exact counts of vertices, edges, faces, triangles and tags. The boolean kernel therefore has to be ported step by step, not only be correct.
- Upstream's certificates, op cache, buffer pools and threads only save time. We leave them out.
