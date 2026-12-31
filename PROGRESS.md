# Progress

State of the Blood rewrite of Sculta v0.6.0. Read this first, then `git log`.

## Phases
| Phase | State |
|---|---|
| 0. Spike | done |
| 1. `eval` core | done, see the list of known differences |
| 2. Booleans, bevel, shell | in progress |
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
- `chord_tol`: the warning about the achieved deviation of each shaft is missing. It needs `features`.
- `tube`, `arc_tube`, `loft`, `sheet`, `gear`, `thread`, `text3d` are not there yet. Upstream checks them for
  self-intersection with code of the boolean kernel, so they come with phase 2.
- Anything else that is missing fails with "not implemented in sculta-blood yet" and exit code 1.

## Notes on upstream
- `docs/upstream-boolean-map.md`: call map of `boolean.rs`, made by a small model. Check a line before relying on it.
- `corpus/expected` compares exact counts of vertices, edges, faces, triangles and tags. The boolean kernel therefore has to be ported step by step, not only be correct.
- Upstream's certificates, op cache, buffer pools and threads only save time. We leave them out.
