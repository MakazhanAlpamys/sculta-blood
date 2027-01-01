# sculta-blood

A rewrite of Sculta (headless 3D modelling engine, Rust) in the Blood language. The person you work for writes Russian: reply in Russian, short and plain. Code, comments and commit messages are in English.

## Read first
- `.claude/skills/blood/SKILL.md` before writing any Blood; `blood guide list` for topics.
- `PROGRESS.md` and `git log` to continue where the last session stopped.

## Layout
- `src/` — our code, sorted by purpose: `lang`, `shapes`, `modify`, `boolean`, `mesh`, `core`, `checks`, `uv`, `render`, `formats`, `cli`, `mcp`. All of it is one namespace, so names have to be unique, tests included. Tests are next to what they test.
- `examples/` — the scripts of the pictures in `README.md`; `docs/images/` — the pictures.
- `reference/sculta/` — upstream source, tag v0.6.0. Read only.
- `oracle/sculta.exe` — upstream binary v0.6.0, the source of truth for behaviour. Read only.
- `corpus/` — test scripts; `corpus/expected/` — recorded reference results.
- `scripts/parity.py` — compares our binary with the reference.
- `reference/` and `oracle/` are not in git. To restore: clone tag v0.6.0 of github.com/wrong-nebula/sculta into `reference/sculta`, and unpack `sculta-windows-x86_64.zip` from the same release into `oracle/`.

## Commands
`blood check` · `blood test` · `blood lint` · `blood build` · `python scripts/parity.py [folder]`

## Toolchain
Blood 0.0.28, installed natively on Windows (pre-alpha, Windows experimental). If `blood` is not found, it is in `%LOCALAPPDATA%\Programs\Blood\bin`. Do not update Blood in the middle of the work. If the compiler itself fails on Windows, make a minimal reproduction, note it in `PROGRESS.md`, and try WSL Ubuntu (`~/.blood/bin/blood`).

## Licence
Ours is MIT (`LICENSE`), and so is Sculta v0.6.0. Keep `LICENSE.sculta` and `LICENSE.optimized-routines`, and credit both in the README.
