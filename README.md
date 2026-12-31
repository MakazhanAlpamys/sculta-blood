# sculta-blood

A headless 3D modelling engine for scripts and agents, written in [Blood](https://github.com/anomalyco/blood).
It is a rewrite of [Sculta](https://github.com/wrong-nebula/sculta) v0.6.0 and runs the same Sculta-Pipe scripts:

```
wall = box(4, 0.2, 2.5, z0=0)
door = box(0.9, 0.4, 2, at=(0.8, 0, 0), z0=0)
```

```
sculta eval wall.sculta                          # check the parts and print their statistics
sculta eval wall.sculta --scene --out wall.glb   # also export them; .stl and .obj work too
sculta render wall.sculta --scene --out wall.png # draw a preview; see --view and --mode
```

The goal is a smaller engine that behaves exactly like the original. `corpus/` holds scripts whose results are
compared with the original binary. `PROGRESS.md` says what works, what differs and why.

## Build and test
Needs Blood 0.0.28 and, on Windows, Clang 16+ with the MSVC build tools.

```
blood build                       # makes sculta.exe
blood test
python scripts/parity.py          # compare with the reference in oracle/
python scripts/parity.py --text   # compare report texts and error messages too
python scripts/fuzz.py exports 500 --text    # the same for random scripts
python scripts/show.py FILE       # where the report of one script differs
python scripts/bench.py FILE...   # time both programs
```

## Credits
Sculta was made by its upstream authors and is under the MIT licence, see `LICENSE.sculta`. The algorithms, the
language and the messages here follow it.
