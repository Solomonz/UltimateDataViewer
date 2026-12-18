# Ultimate Data Viewer

View and export the fighters of *Super Smash Bros. Ultimate* from your own copy of the game: their models,
costumes, props, animations and sounds, in your browser, lit in 3-D or flat in 2-D.

The game is not included. You point the tool at a dump of the game's data from a copy you own; it converts what
the viewer needs into files a browser can show, and serves the viewer on your own computer.

## Features

- Every fighter and every costume, including costumes that are other characters (the Koopalings, Alph,
  Bayonetta 2, Cloud's and Sora's other outfits...), with their own animations and voices
- 3-D, lit and textured, from any angle, or 2-D, flat, the way the game draws Mr. Game & Watch
- Every animation, grouped and titled, played at the game's speed or a frame at a time
- Props (weapons, projectiles, Mr. Game & Watch's chair and fish bowl...) animated together with the body
- The fighters' sound effects and voice clips
- Sprite export: an animation's distinct pictures as PNGs, with an animated PNG and the game's timing
- Each animation's sprite flow: its poses, and how many frames each one is held

## Legal

- This repository contains only its own source code: no game data, nothing converted from game data, no code
  from the game and no encryption keys. It does not decrypt anything or get around any protection; it reads data
  you have dumped, already decrypted, from a copy of the game you own.
- What the tool makes from your game data (everything in `output/`) is the copyrighted work of Nintendo and its
  partners. Keep it to yourself: do not share or publish it.
- This project is not affiliated with or endorsed by Nintendo. *Super Smash Bros.* and the names of its fighters
  are trademarks of Nintendo and their other owners, used here only to say what the tool works with.

## Requirements

- **Python 3.10 or later.** On Windows and macOS, from [python.org](https://www.python.org/downloads/); on Linux,
  your distribution's `python3` (on Debian and Ubuntu, with `python3-venv`).
- **The game's `data.arc`,** dumped from a copy you own and updated to version 13.0.5. The original release's
  archive is laid out differently, and this tool cannot read it. `data.arc` is the one large file at the top of
  the game's RomFS; console dumping tools and emulators' "dump RomFS" options both produce it. The tool can also
  read the game where an [OpenSmash](https://github.com/OpenSmash-Ultimate/OpenSmash-Ultimate) installation
  keeps it.
- **A desktop browser with WebGL 2,** such as a current Chrome, Edge or Firefox.
- **Disk space** for what the tool converts: about 9 GB for every fighter.

## Setup

Download this repository (or clone it with git). In its folder, copy the example settings to `config.json`:

```bash
cp config.example.json config.json
```

(On Windows: `copy config.example.json config.json`.) Then set the path to your `data.arc` in it:

```json
{
  "game": { "data_arc": "/path/to/data.arc" },
  "output": "output",
  "server": { "host": "127.0.0.1", "port": 8000 }
}
```

To read an OpenSmash installation instead, replace the `data_arc` entry with
`"opensmash_romfs_cfg": "/path/to/OpenSmash-Ultimate/dump/modules/romfs.cfg"`. OpenSmash's option to keep the
game's files encrypted on disk is not supported.

`output` is where converted fighters are written, relative to `config.json`, and `server` is where the viewer is
served.

## Usage

Run the tool with its launcher: `./udv.sh` on Linux and macOS, `udv.cmd` on Windows (`.\udv.cmd` in PowerShell).
The first run creates a Python environment for the tool in `.venv/` and installs its packages there, which needs
an internet connection. Nothing is installed system-wide, and later runs start straight away.

```bash
./udv.sh info                      # check the settings and the game data
./udv.sh fighters                  # list the fighters, by the internal names the commands take
./udv.sh convert mario gamewatch   # convert fighters for the viewer (--all: every fighter)
./udv.sh serve                     # serve the viewer, then open http://127.0.0.1:8000/
```

Converting every fighter takes a few minutes on a fast computer.

If you prefer to manage Python yourself, run `pip install -e .` in an environment of your choice; `python -m udv`
then takes the same commands.

### The viewer

- **Fighter, Costume, Model:** the body, or one of the fighter's props.
- **Animations:** grouped and titled by what they are, the same way for every fighter (a special move is "Neutral
  special", not its name for that fighter).
- **Playback:** play, pause, step a frame, or step to the next change of picture, at several speeds. Space plays
  and pauses, ← and → step a frame, and ↑ and ↓ step to the previous or next change. Click the timeline to jump.
- **Display:** *3-D* is lit and textured. *2-D* draws the way the game draws Mr. Game & Watch: one flat colour per
  material, outlines and body painted in the game's order, from the side or the front. Mr. Game & Watch opens in
  2-D and everyone else in 3-D; the choice is remembered for each fighter.
- **View:** drag to rotate in 3-D or to move in 2-D (shift-drag or middle-drag moves in 3-D), and scroll to zoom.
  *Side* is the game's camera, *Front* faces the fighter and *Fit* frames the animation. Animations the game
  shows from the front, such as on the results screen, start in the front view. *Root motion* lets an animation
  move the fighter around, *Props* shows the props that have an animation of the same name, *Lighting* turns the
  light on and off, *Skeleton* draws the bones, and *Background* sets what is behind the fighter.
- **Sprite flow:** the animation as a list of poses, and how many frames each one is held. Many animations are
  stepped (a pose is held, then swapped), Mr. Game & Watch's above all; smooth ones change every frame.
- **Choices:** where an animation shows several interchangeable meshes that the game picks between (the numbers
  on Mr. Game & Watch's Judge), show one at a time or all of them.
- **Meshes:** show or hide any part of the model; *auto* follows the animation.
- **Sounds:** the fighter's sound effects and voice clips, with the ones named like the current animation listed
  first. The names are only a hint: when a sound plays is decided by the game's scripts, which this tool does not
  read.
- **Export:** *Export sprites (zip)* saves the animation's distinct pictures as PNGs, an animated PNG with the
  game's timing, `timeline.json` and the sprite flow, as seen in the current view and display. *Pixels per unit*
  sets their size, and *Save this frame (PNG)* saves the current picture.

### All commands

| Command | What it does |
| :--- | :--- |
| `info` | Check the settings and the game data |
| `fighters` | List the fighters in the game data |
| `convert <fighter>...` | Convert fighters for the viewer, or all of them with `--all`. `--costume c00` (repeatable) converts only those costumes; `--no-props` and `--no-sounds` leave out the props or the sounds |
| `serve [--port 8000]` | Serve the viewer and the converted fighters on this computer |
| `check [<fighter>...]` | Read back everything converted and report anything the viewer could not show. Its notes list animations that move none of a costume's bones, so show nothing on that costume |
| `flow <fighter> [--model <prop>] [--costume c00]` | Write `output/<fighter>/FLOW.md`: every animation as pseudocode, with the sounds named like it |
| `flat <fighter> [--costume c00] [--scale 24] [--only <animation>...]` | Draw flat sprites without a browser, the same way as the viewer's 2-D display (made for Mr. Game & Watch): PNGs, animated PNGs, GIFs and timelines |
| `extract <fighter> [--costume c00]` | Copy a costume's files out of `data.arc` unchanged, named where the names can be recovered |

`./udv.sh <command> --help` lists each command's options.

## How it works

`data.arc` stores files under hashes of their names, so the tool finds each fighter's files by trying the names
they can have: the fixed names of model files, the name each animation records inside itself, and the textures
its materials ask for. Props whose folder names cannot be recovered are called `prop1`, `prop2`..., and are
paired with their animations by the bones they share, and across costumes by the data they share.

`convert` reads the game's formats (skeletons, models, materials, meshes, textures, animations, motion lists and
sound banks) and writes files the viewer loads directly: `output/<fighter>/fighter.json` and, under it,
`models/*.udvm`, `textures/*.udvt` and `anims/<model>/*.udva` (each a 4-byte magic, a JSON header and the data it
describes), with the sounds as WAV files in `sounds/`. Each costume's own animations and sound banks are read,
and whatever a costume shares with the first one is written once. Sounds come from each fighter's sound effect
and voice banks, decoded from DSP ADPCM to 16-bit WAV.

Titles, groups and which animations face the front are worked out from the animations' names. Interchangeable
meshes are recognised as numbered meshes on one bone, in the same place, of which an animation shows three or
more at once.

In 3-D, the viewer draws the skinned meshes with their colour, emission and PRM textures, the materials' colour
values, blending, alpha testing, culling and depth settings, mesh visibility (starting from each fighter's
default, its `a00defaulteyelid` animation), and animated UV transforms and material colours.

## Limitations

- The lighting is a simple stand-in: no normal maps, reflections or the game's own lights.
- No hair or cloth physics, and no helper bones, so some joints bend less smoothly than in the game.
- No effects, such as sparks, smoke and trails.
- The game decides per shader which materials cut out transparent pixels; the viewer approximates that from the
  materials' settings.
- Nothing the game decides in code while playing: when sounds play, which animation follows which, or where a
  prop is attached when code attaches it (props here sit where their own animation puts them).

## Project layout

| Path | What |
| :--- | :--- |
| `udv.sh`, `udv.cmd` | Launchers: create `.venv/` on first use, then run the tool in it |
| `udv/` | The tool. `arc.py` reads `data.arc` and `sources.py` finds its bytes; `ssbh.py`, `anim.py`, `texture.py`, `motionlist.py` and `audio.py` read the game's formats; `convert.py` writes the viewer's files; `check.py`, `flow.py`, `flat.py` and `serve.py` are the other commands |
| `viewer/` | The viewer: WebGL 2 drawing in 2-D and 3-D, posing, sounds and export, with no dependencies |
| `config.example.json` | Example settings, to copy to `config.json` |
| `tools/publish_check.py` | Checks a repository's files and history before it is published (see Contributing) |
| `output/` | What the tool makes from your game data; ignored by git |

## Contributing

Never commit anything made from the game: `output/` and `config.json` are ignored by git for that reason. Before
publishing a fork, run `python3 tools/publish_check.py`. It checks every file and commit for game data and files
made from it, settings files, long hex strings (the form keys take), files over 1 MB, and personal details: home
folder, user and host names, your git email anywhere but the commits' authors, and commit times outside UTC (a
commit records the time zone it was made in).

## License

Ultimate Data Viewer is free software under the GNU General Public License, version 3 or (at your option) any
later version: see [LICENSE](LICENSE). You may use, change and share it; what you share that is built on it must
be shared under the same license, with its source.

The license covers this repository's own code. It gives no rights to the game, or to anything the tool makes from
the game's data.
