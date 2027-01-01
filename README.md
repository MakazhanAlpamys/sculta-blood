<div align="center">

# sculta-blood

**A 3D modelling engine for coding agents, rewritten from Rust to [Blood](https://github.com/anomalyco/blood).**<br>
The same script gives the same model, down to the last bit.

[![Corpus: 1383 of 1383 match](https://img.shields.io/badge/same_as_the_original-1383_of_1383-2e7d32)](#the-same-results-as-the-original)
[![Written in Blood 0.0.28](https://img.shields.io/badge/written_in-Blood_0.0.28-a4262c)](https://github.com/anomalyco/blood)
![Platform: Windows x64](https://img.shields.io/badge/platform-Windows_x64-555)
[![License: MIT](https://img.shields.io/badge/license-MIT-2b579a)](LICENSE)

[Try it](#try-it) · [For agents](#for-coding-agents) · [The proof](#the-same-results-as-the-original) · [Speed](#speed) · [What Blood was like](#what-blood-was-like) · [How it was made](#how-it-was-made)

<img src="docs/images/rust_and_blood.webp" width="100%" alt="The same chess board turning twice, side by side: drawn by the original in Rust and by this program in Blood">

<sub>One script, <a href="examples/chess.sculta">chess.sculta</a>, drawn by both programs: 120 frames, 0 different pixels.</sub>

</div>

[Sculta](https://github.com/wrong-nebula/sculta) is a 3D engine without a window: a short script goes in, and a checked model, a
picture or a drawing comes out. That suits AI agents well. The original is written in Rust. This is its core, written again in
Blood, a language that had its first public release in December 2026, to find out how far such a young language can carry a real program.

| | |
|---|---|
| **1383 of 1383** | test scripts and sessions with the same answers as the original |
| **22,933** | exported files with the same bytes, or the same pixels for pictures |
| **12,000** | random scripts on top, a good part of them broken on purpose, without a difference |
| **1.36 times** | the time of the original for a typical script with booleans, [sometimes less](#speed) |
| **0** | ways to reach the network: the compiler refuses to build them |

## Try it

On Windows, in PowerShell:

```powershell
iwr https://github.com/MakazhanAlpamys/sculta-blood/releases/download/v0.1.0/sculta-blood-0.1.0-windows-x86_64.zip -OutFile sculta.zip
Expand-Archive sculta.zip . ; cd sculta-blood-0.1.0-windows-x86_64
.\sculta.exe render examples\chess.sculta --scene --view iso --size 1024 --aa --out chess.png
```

Now `chess.png` shows the chess board. There is nothing to install, `sculta.exe` is [the whole program](#install).

## A script and its model

<table>
<tr>
<td width="58%">

```python
units("mm")
corners = [(x, y, 0) for x in [-30, 30] for y in [-20, 20]]

plate = box(80, 60, 10, z0=0)
  | bevel(vertical, 8, segs=6)
  | cut(cyl(3.3, 30), at=corners)
  | mat("red", color=(0.64, 0.15, 0.17))
```

</td>
<td width="42%"><img src="docs/images/plate.png" alt="A red plate with rounded corners and four holes"></td>
</tr>
</table>

Save it as `plate.sculta`. Then make a model, a picture and a technical drawing of it:

```
sculta eval plate.sculta --out plate.glb
sculta render plate.sculta --view iso --out plate.png
sculta draw plate.sculta --callouts --out plate.svg
```

Each of them reports what the script has made:

```
OK [5.62ms] parts=1 unit=mm
- plate: V=312 F=636 WT=ok NM=0 B=0 g=4 vol=46068.029 bbox=[-40.00,-30.00,0.00]..[40.00,30.00,10.00] size=[80.00,60.00,10.00]
  tags: bevel(380) bottom(162) side(312) top(162)
```

`WT=ok` means that the part is watertight, `NM` and `B` count bad and open edges, and `g=4` says that four holes go through it.
A script that would make a broken part is refused, with a message that says where and why. `sculta spec` describes the language.

`sculta` stands for the program that you have downloaded: call it as `.\sculta.exe` in its folder, or put it on your `PATH`.
The original has the same name; `sculta version` tells which one you run.

<table>
<tr>
<td width="50%"><img src="docs/images/planetary_gears.png" alt="A planetary gear set"></td>
<td width="50%"><img src="docs/images/bracket.png" alt="A bracket for a shaft"></td>
</tr>
<tr>
<td align="center"><a href="examples/planetary_gears.sculta">planetary_gears.sculta</a>, 19 lines</td>
<td align="center"><a href="examples/bracket.sculta">bracket.sculta</a>, 12 lines</td>
</tr>
</table>

```
sculta render examples/planetary_gears.sculta --scene --view iso --size 1024 --aa --out gears.png
```

`--scene` takes all parts of a script; without it, only the last one counts. The same bracket as a technical drawing, with sizes, holes and a fit:

```
sculta draw examples/bracket.sculta --callouts --fit 20=H7 --out bracket.svg
```

<div align="center">
<img src="docs/images/bracket_drawing.svg" width="760" alt="Technical drawing of the bracket with four views">
</div>

## What it can do

| | |
|---|---|
| **Shapes** | boxes, round shapes, gears, threads, text, sweeps, lofts, 2D sketches, Bézier and NURBS curves |
| **Solids** | union, cut and intersection, bevels, shells, subdivision, deformation, remeshing, repair |
| **Language** | variables, macros, comprehensions, conditions, included files, a compact dialect |
| **Looks** | materials, textures, vertex colours, UV unwrapping, cameras and lights |
| **Checks** | open or overlapping surfaces, parts that collide, gaps, clearances, thin walls |
| **Output** | previews as PNG, turntables, technical drawings as SVG and PDF |

The commands:

| | |
|---|---|
| `sculta eval` | run a script, report its parts, export them |
| `sculta render` | draw a preview, a turntable, or the view of a camera |
| `sculta draw` | make a technical drawing |
| `sculta lint` | look for probable mistakes and for parts that collide |
| `sculta convert` | turn one model format into another, with repair if asked |
| `sculta inspect` | measure a model file: parts, planes, round holes, walls |
| `sculta mcp` | serve the engine to a coding agent |
| `sculta ledger` | count the tokens of an agent's session |
| `sculta spec` | describe the language |

**Formats.** Writes `.glb` `.gltf` `.stl` `.obj` `.3mf` `.step` `.ply` `.off` `.dae` `.amf` `.x3d` `.wrl` `.usda` `.usdz`
`.vox` `.dxf`. Reads all of these except `.step` and 3D `.dxf`, and `.fbx` as well. Flat outlines in `.dxf` and `.svg`
files become solids. In STEP files, cylinders, cones and balls stay exact where the script made them so.

## For coding agents

`sculta mcp` speaks the [Model Context Protocol](https://modelcontextprotocol.io) over standard input and output. The agent gets
four tools, `eval`, `inspect`, `tx` and `export`, and one scene that it changes step by step. Work that was done once is
remembered, so sending a script again after a small change is quick.

For Claude Code, one command is enough:

```
claude mcp add sculta -- C:/path/to/sculta.exe mcp --root C:/path/to/project
```

Most other agents take a file like this one:

```json
{
  "mcpServers": {
    "sculta": {
      "command": "C:/path/to/sculta.exe",
      "args": ["mcp", "--root", "C:/path/to/project"]
    }
  }
}
```

The agent then calls `eval` with a script in `code` and, if it wants files, their names in `out`:

```json
{ "name": "eval", "arguments": { "code": "a = box(1, 2, 3)", "out": ["a.glb", "a.png"] } }
```

`--root` limits the folders that the agent may use, and `--log FILE` keeps a journal of all calls.

**What the program cannot do.** It reads and writes files, and that is all. [`package.blood`](package.blood) lists everything it may
touch: files, the console, environment variables, threads, and 14 maths functions of the C library. The Blood compiler refuses
to build code that goes beyond the list, such as opening a network connection or starting another program.

## The same results as the original

The original program is the judge. `corpus/` holds 1383 scripts, sessions and command lines, and both programs have to answer
each of them alike:

- the reports, warnings and error messages, character by character;
- the 22,933 exported files, byte by byte, and the PNG pictures among them pixel by pixel, because the two programs compress
  them differently.

All of them match. So do 12,000 random scripts of 28 kinds, a good part of them broken on purpose.

<details>
<summary><b>Compare with the original yourself</b></summary>
<br>

The original and its source are not in this repository. This fetches both (PowerShell, in the root folder):

```powershell
git clone --depth 1 --branch v0.6.0 https://github.com/wrong-nebula/sculta reference/sculta
Invoke-WebRequest https://github.com/wrong-nebula/sculta/releases/download/v0.6.0/sculta-windows-x86_64.zip -OutFile oracle.zip
Expand-Archive oracle.zip oracle
```

Then, with Python 3 and no packages:

```
python scripts/parity.py corpus/03-booleans    # one folder, or all without a name
python scripts/fuzz.py booleans 200            # random scripts of one kind
python scripts/show.py FILE                    # where the reports of one script differ
python scripts/bench.py FILE...                # time both programs
```

</details>

**What differs**

- Not here: `doctor`, `.blend` files, writing `.fbx`, the CAD, print, sheet metal and FEM tools, the HTTP server and WebAssembly.
- If the program crashes inside a tool call, the MCP server ends. The original answers with an error.
- Errors of the operating system have the wording of Unix.
- Models of extreme size can differ, such as parts 10<sup>13</sup> times as large as their thinnest side.

[PROGRESS.md](PROGRESS.md) has the whole list, with reasons.

## Speed

Time in milliseconds on the same computer, best of several runs. Compare within a row.

| | Original | sculta-blood |
|---|---:|---:|
| 100 holes in a plate | 99 | 122 |
| 72 holes in a flange | 114 | 149 |
| 500 holes that touch each other | 1442 | 1199 |
| Agent session: 9 previews of 1024 pixels | 247 | 237 |
| Agent session: 20 changed plates with 81 holes | 2037 | 2818 |
| Agent session: 60 scripts with balls inside balls | 6668 | 643 |
| UV unwrapping, 558 charts | 268 | 102 |

Most scripts with booleans take 1.2 to 1.9 times as long as in the original, 1.36 times in the middle.

The large difference for balls inside balls comes from a slow path in v0.6.0 that only its MCP server takes, see
[wrong-nebula/sculta#1007](https://github.com/wrong-nebula/sculta/issues/1007). It is not a merit of the language.

## What Blood was like

Blood is pre-alpha. About 51,000 lines of it later, this is what we can say from our own measurements:

- **Plain number work is as fast as in Rust.** Areas of 2 million triangles, ten times: 82 to 92 ms in Blood, 93 ms in Rust.
- **Maps are quick.** Joining 6 million points through a map: 148 to 177 ms, against 311 to 334 ms with the standard map of Rust
  and its safer hash function.
- **Sorting is slow.** 2 million numbers with a closure: 563 to 631 ms, against 87 to 91 ms. The hot places sort packed keys instead.
- **Floating point is predictable.** Blood never joined a multiplication and an addition behind our back, which is why the results
  can be equal to the last bit. Its own `sin` and `cos` differ from the C library in the last bit for 2% of arguments, so the
  program calls the C library.
- **Capabilities are the best surprise.** A list of four words in [`package.blood`](package.blood) keeps the network and other
  programs out of the whole code, and the compiler checks it.
- **Nothing in the compiler stopped the work**, on native Windows, which Blood itself calls experimental.

[PROGRESS.md](PROGRESS.md) has the details and the rest of the measurements.

## How it was made

Claude (Opus, in Claude Code) wrote the code. A person set the goal and the rules and made the decisions. From the first commit to
the first release it took about 28 hours.

The rules did most of the work:

1. The original program is the judge, not the opinion of a model.
2. Never edit a recorded answer, never loosen a tolerance, never treat one test in a special way.
3. If something cannot match, say so and say why.

The four parts of the original that this covers have about 126,000 lines of Rust. They do more than this program does, so the two
numbers of lines do not compare the languages.

## Install

Download the ZIP file from [Releases](https://github.com/MakazhanAlpamys/sculta-blood/releases) and unpack it. `sculta.exe` is the
whole program. Windows may warn about it, because it is not signed. It needs 64-bit Windows 10 or 11, a processor with AVX2 (most since 2013), and the
[Microsoft Visual C++ runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe), which most computers already have.

### Build it yourself

You need Windows 10 or 11, [Blood 0.0.28](https://github.com/anomalyco/blood/releases), Clang 16 or later and the C++ build tools of
Visual Studio.

```
blood build      # makes sculta.exe
blood test
blood lint
```

There are no other dependencies. Blood is young: a newer version may not accept this code.

## Repository

| | |
|---|---|
| [`src/`](src) | the program, about 51,000 lines of Blood; tests are next to what they test |
| &emsp;`lang` | the script language: words, values, calls, operations, the scene |
| &emsp;`shapes` `modify` `boolean` | making shapes, changing them, joining and cutting them |
| &emsp;`mesh` `core` | meshes, and the maths, search trees and threads below everything |
| &emsp;`checks` `uv` `render` | finding mistakes, unwrapping, previews and drawings |
| &emsp;`formats` | one file or more for every format |
| &emsp;`cli` `mcp` | the command line and the server for agents |
| [`examples/`](examples) | the scripts of the pictures above |
| [`corpus/`](corpus) | scripts with the recorded answers of the original |
| [`scripts/`](scripts) | comparison, random scripts, timing |
| [`PROGRESS.md`](PROGRESS.md) | how each part works, what differs, problems met in Blood |

## Licence

[MIT](LICENSE). This project stands on the work of others, all of it under the MIT licence as well:

- **Sculta** by wrong-nebula and its contributors: the algorithms, the language and the messages, and the scripts in
  `corpus/05-upstream`. See [LICENSE.sculta](LICENSE.sculta).
- **optimized-routines** by Arm: `pow` in `src/core/power.blood`. See [LICENSE.optimized-routines](LICENSE.optimized-routines).
- **The Rust library**: the order in which `src/core/unstable.blood` and `src/core/bvh.blood` sort. See
  [LICENSE.rust](LICENSE.rust).
