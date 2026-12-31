Rewrite Sculta v0.6.0 in the Blood language, in this folder.

Why: I want a real, usable Sculta that runs as a native Blood program, and an honest test of how far Blood can carry a project of this size. A smaller engine that behaves exactly like the original is worth more to me than a large one that only looks complete.

Start by reading CLAUDE.md, .claude/skills/blood/SKILL.md, and reference/sculta (README.md, AGENTS.md, docs/reference, crates/). Upstream is about 196,000 lines of Rust, so do not port it file by file. Find the smallest set of code that the core behaviour depends on and design it idiomatically for Blood.

Phases, in order. Finish and commit one before starting the next.
1. `eval` for the Sculta-Pipe core: parser, variables, def, comprehensions, primitives, transforms, the mesh statistics, `--json` and text output, error exit codes.
2. Booleans (add, cut, intersect) on watertight meshes, then bevel, shell and the other core operations listed by `oracle/sculta.exe spec`.
3. Export: GLB, then STL and OBJ.
4. PNG preview renderer.
5. `lint`, `spec`, and the MCP server.
6. Everything else (advanced topics, other formats, CAD, print, FEM, sheet metal, server, WASM). Before this phase, show me a short list with the size of each and your recommendation.

How you know it works: oracle/sculta.exe is the reference. `python scripts/parity.py` compares our binary with it on corpus/ (part statistics and exit codes). A phase is done when its corpus scripts match, `blood test`, `blood check` and `blood lint` are clean, and you have added corpus scripts for the features of that phase. For export and rendering, extend parity.py to compare the files themselves (mesh content for GLB, pixels for PNG) and record the tolerance you chose.

Keep the comparison honest: never edit corpus/expected, loosen a tolerance, or special-case a corpus script to make it pass. If something cannot match, say so and explain why.

The riskiest parts are robust booleans on floating-point meshes and Blood's immaturity. Test both early: before building much of phase 1, write a small spike that exercises floating-point vector math, large Vec and Map workloads, and file output, and time it. If Blood has a blocker, tell me with a minimal reproduction and what you propose.

Work autonomously: make routine decisions yourself and keep going. Ask me only before publishing anything, spending money, or deleting something you did not create. Commit locally after each working step. Keep PROGRESS.md current (what matches, what is next, known differences, compiler bugs) so that a new session can continue from it alone.

First reply: your plan for the spike and phase 1 in a few sentences, then start. At the end of each phase report the parity count, what differs, and how our speed compares with the reference.
