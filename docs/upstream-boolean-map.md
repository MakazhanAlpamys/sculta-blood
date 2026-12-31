boolean.rs map (reference/sculta/crates/sculta-core/src/boolean.rs, 15350 lines). Read-only; nothing edited.

CALL CHAIN, cut cylinder from box (Difference) and add two boxes (Union)
- boolean_op_certified 8583 -> boolean_op_with_certs 8712 (write_certs=false). Changes mesh: wrapper only.
- boolean_op_with_certs 8712-8765: refine_analytic_cylinders_for_tool 8721; boolean_op_unchecked(..., arrangement=true) 8724; lost_result_reason 8729 (Err, no retry); certify_from_operand 8731; if SI==Overlap, retry boolean_op_unchecked(..., arrangement=false) 8738 and keep alt if not lost and not Overlap. CHANGES MESH (retry selects another result). Returns (res,(si,manifold)).
- boolean_op_unchecked 9342-9356: wrapper, calls core.
- boolean_op_unchecked_core 9393-9841: the kernel (see early returns and order below).
- boolean_batch_certified 10288-10308: 0 tools → clone; 1 tool → boolean_op_certified; else boolean_batch_owned_certified 10310 → _inner 10323.
- boolean_batch_owned_certified_inner 10323-~10405: Intersect loops tools; partitions tools into pairwise-disjoint groups with MAX_BATCH_FACES=2048 (10348) and disj_eps=min(1e-4, 1e-4*target_scale) (10351); applies each group via apply_disjoint_group_owned 10239.
- apply_disjoint_group_owned 10239-~10271: merges group, boolean_op_owned_step(require_clean_edges=true); on Err binary-splits group and recurses. Changes order of applied cuts (result mesh differs by order).
- boolean_op_owned_step 8611-8711: same shape as with_certs but owned a, retry with boolean_op_unchecked(...,false) at ~8677, require_clean_edges check, record_tool_nudge. CHANGES MESH.
- PreparedCsgA::with_faces 2366, with_faces_and_b 2437 (BVH/prep, Bvh4::prep_split 2477/2493, build_pair_from_splits 2505): setup; affects only timing, but builds the classification inputs.
- PreparedCsgA::run 2603-~2787: produces triangles. Empty-A branch 2609-2650 (union adopts tool; difference localized returns empty). Otherwise extract_tris(b) → TriBvh::build; split_len = ARR_GRADE(4.0)*median tool extent (~2658-2665); process_csg_side per side (2~2730); parallel if total>=4000 (2706) via csg_worker::join_chunks4 (16 chunks, 2783); assemble_clean_mesh 4931 (end). CHANGES MESH.
- process_csg_side 2150-2266: per triangle: keep_decision 1038; Loc via TriBvh::point_inside 243 or classify_point_vs_mesh 1004; splitting via split_tri_arrangement 2059 (CDT, arrangement_cdt 1599) or plane splitting subdivide_tri_local 801. CHANGES MESH.
- arrangement_segments 1521, arrangement_cdt 1599-~2020, long_edge_points 1477, constants ARR_MERGE 1e-6 (1467), ARR_ON_LINE 1e-9 (1469), ARR_MAX_POINTS 4096 (1471), ARR_MIN_SIN 0.05 (1510), ARR_GRADE 4.0 (1513), ARR_MAX_EDGE_PIECES 32 (1516). CHANGES MESH.
- emit_whole_tri 2035, push_out_tri 2022: output order. CHANGES.
- assemble_clean_mesh 4931-5022: assemble_triangles 4762 (vertex welding via intern_vert 4793, exact slots) → split_touching_solids_impl 4427 → eliminate_t_junctions_with_edges 7010 (tol 1e-5, line 4943 area) → cancel_opposing_and_dup_tris 6562 → conform_touching_edges_with_edges 4254 → repair_seam_micro_edges 7676 → prune_folded_flaps 7736 → seal_micro_tri_holes 5095 (only if bad<=24) → fix_isolated_flipped_faces 5246 → unfold_coplanar_slivers 5413 → simplify_assembled_mesh 5023 (only if faces>24, bad==0) → simplify_coplanar_mesh 5929 / delaunay_flip_coplanar 5667 / CollapseTri 5959. ALL CHANGE MESH (vertices, faces, order). Color/tag restore loop 5030-5050.

ACCELERATION / CACHING / THREADING / CERTIFICATION (no result change expected, verify before relying)
- csg_worker::Pool 2788-2995 (get 2827, worker_loop 2861, join 2995, join4 3031): threading; comment at 2706-2711 claims bit-identical order. UNVERIFIED.
- TRIS_POOL 1274-1300, take/recycle_out_tris_buf 1302-1322: scratch buffers. No change.
- SplitScratch 2121, SplitTouchingScratch 4686-4712, ConnScratch 10647-10800, PinchedScratch 3932, EdgeSortScratch 5301: scratch. No change (claim, UNVERIFIED per-site).
- TriBvh 132-322 (Bvh4 build 177-195): spatial index; changes only which candidates are tested. Acceleration.
- FaceTree 11678-11798, CollapseIndex 11821-11955 (try_collapse 11873): spatial index for coplanar collapse; whether it changes result depends on call site in simplify path. UNVERIFIED.
- SI certification: certify_from_operand 12206, self_intersection_pass 12902, SI_CERTIFY_SMALL_FACES 1024 (12020). Verdict only, but feeds the retry choice at 8738 (see above), so it CAN change result. Otherwise certification.
- Op cache: no match in boolean.rs (grep "cache" not checked exhaustively). UNVERIFIED / not found.
- TOOL_NUDGES reporting 10190 record_tool_nudge, extract_boolean_failure_hint 9978: diagnostics only, computed only when reporting is active (9~ line "reporting"). No change.

CROSS-MODULE CALLS (boolean.rs only; grep confirmed)
- bvh4.rs: Bvh4::build 182/190/6947/12794, build_parallel 180, prep_split 2477/2493, build_pair_from_splits 2505, f64_to_f32_down/up 151-158, 650-657, 904-911. Internals UNVERIFIED.
- simd.rs: no direct reference in boolean.rs (grep). Only via bvh4 if at all. UNVERIFIED.
- cdt.rs: CdtScratch 1603, 2041, 2071, 2131, 2145; arrangement_cdt 1599 calls cdt. Internals UNVERIFIED.
- boolean/boxes.rs (mod boxes, boolean.rs:23): combine 9470, single_plane_slab_cut 9473, alternate_diagonals 9702. See below.
- box_grid.rs: NOT referenced from boolean.rs (grep). sharp_box_grid 259 is a separate generator. Does not replace the general path.
- quad_ring.rs: NOT referenced from boolean.rs. cut_quad_ring 71 is a separate API. Does not replace the general path.
- edge_split.rs: NOT referenced from boolean.rs (grep). UNVERIFIED whether reached indirectly.
- analytic.rs: SurfaceRef 25, AnalyticSurface in CylinderWall 8766-8800 (of 8781), refine_analytic_cylinders_for_tool 8855-8888, subdivide_outer_cylinder_surface 8926. Only acts when A has Cylinder surfaces.
- mesh.rs: PolyMesh/Face/LineageId 26-ish; used throughout.

BOX PATH REPLACEMENT
- boxes::combine (boxes.rs:123-~250), called at boolean.rs:9470, requires BOTH operands to pass boxes::sides (boxes.rs:71): exactly 8 verts and 6 faces, axis-aligned. Returns result directly, skipping the kernel.
- boxes::single_plane_slab_cut (boxes.rs:252-~300), called at 9473: only Difference/Intersect (boxes.rs:258), no vertex colors, and requires b_sides = sides(b) (boxes.rs:~269). eps=1e-6*scale (boxes.rs ~281). Single cut plane only.
- Consequence: cylinder-as-tool fails sides(b) → neither boxes path fires → general kernel. Two-box union: combine fires if axis-aligned boxes with compatible planes. Otherwise general kernel.
- LocalPatch (3341): LOCAL_MIN_A_FACES=64 (3205, checked at 3350-3351 as nf=a.faces.len()). A box has 6 faces → select returns None → CannotLocalize (9566-9567). So LocalPatch never runs for a box A. For a cylinder-minus-box with A a 64+ face mesh it can run.

EARLY RETURNS AND FALLBACKS in boolean_op_unchecked_core (9393)
1. 9416-9441: invalid A or B AABB. Union → clone a (or b if a invalid); Difference → a; Intersect → empty.
2. 9450-9466: bounding boxes do not overlap (rel_eps=1e-5*scale) or (not Union and !bounds_share_volume 9357). Union → a + b appended without merging; Difference → a; Intersect → empty.
3. 9470-9471: boxes::combine. 9473-9476: boxes::single_plane_slab_cut.
4. 9513: needs_norm = scale outside [0.25,8] or |center|>1e3 or extreme_ratio (feature ratio BOOL_FEATURE_RATIO=32, 8053). Normalization is a float-changing transform (BOOL_MAX_NORM_EXTENT=1e6, 8055). CHANGES coordinates by rounding.
5. 9618-9660: localized exact (local_attempt). Success → return with proof GivenA (9623-9650). InteriorGrazing → skip_global_exact=true (9658).
6. 9676-9731: global exact. Arrangement=true retried with arrangement=false if b0!=0 (9686ish). Alternate diagonals (boxes::alternate_diagonals 9702) for Intersect/Difference only, tried with arrangement and then false. Clean nonempty → return Whole (9719). Exact empty and op!=Union → return empty (9731).
7. 9761-9781: localized perturbation loop k=0..3. Detached union → detached_fallback and continue. Clean → return GivenA.
8. 9790-9822: global perturbation loop k=0..3 via prep_a.run(bp). bad==0 & nonempty: thin-result suppression for non-Union (9800-9808): if effective thickness < 5e-4*tool_extent + 1e-4 → return EMPTY mesh with ThinResultSuppressed nudge. Else return. Detached → fallback and continue. bad<best_bad → keep best.
9. 9829-9831: detached_fallback returned if any.
10. 9833-9841: best-effort mesh with fewest bad edges (returned even if bad).

PERTURBATION ORDER (perturb_tool 10209; TOOL_PERTURBATIONS 10199-10203)
- Four entries, each (shift, scale, euler_deg). Entry 0: shift (1.37e-5,-2.11e-5,1.73e-5), scale 1+1.9e-5, no rotation. Entry 1: (-2.91e-5,1.63e-5,-1.49e-5), scale 1-2.3e-5, no rotation. Entry 2: (3.13e-5,2.71e-5,-2.29e-5), scale 1+3.7e-5, rot (0.013,-0.017,0.011) deg. Entry 3: (-4.19e-5,-3.53e-5,2.81e-5), scale 1-4.1e-5, rot (-0.019,0.014,-0.016) deg.
- Doc comment at boolean.rs:8 says "2 nudged attempts"; the table has 4. Mismatch noted.
- Order: exact-local → exact-global(+arrangement off, +alt diagonals) → nudged-local k=0..3 → nudged-global k=0..3 → detached fallback → best-effort.

FLAGS
- All constants are exact as quoted. Not verified: CDT and Bvh4 internals, simd.rs, edge_split.rs call sites, Pool determinism, CollapseIndex call sites, op cache (none found).