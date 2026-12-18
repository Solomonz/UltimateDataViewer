# Ultimate Data Viewer

View the fighters of *Super Smash Bros. Ultimate* from **your own copy** of the game's data: every model,
costume, prop, animation and sound, in your browser, flat (2-D) or lit (3-D), with the flow of each animation and
sprite export.

The game is not included and nothing here contains any of it. You point the tool at your own dump of the game's
data; it reads it, converts it into files a browser can show, and serves a viewer on your own computer.

## Legal

- This repository contains only its own source code. It contains no game data, nothing converted from game data,
  no code from the game, and no encryption keys. It does not decrypt anything or get around any protection: it
  reads data that you have dumped, already decrypted, from a copy of the game you own.
- What the tool makes from your game data (`output/`: models, textures, animations, sounds, sprites) is Nintendo's
  and its partners' copyrighted work. Keep it to yourself: do not share or publish it. `output/` and `config.json`
  are ignored by git, so they are never committed.
- This project is not affiliated with or endorsed by Nintendo. *Super Smash Bros.* and the names of its fighters
  are trademarks of Nintendo and of their other owners, used here only to say what the tool works with.

## What you need

- Python 3.10 or later (from python.org on Windows and macOS; `python3` on Linux, with `python3-venv` on
  Debian or Ubuntu). The launchers below make the tool's own Python environment and install what it needs into it
  on first use; nothing is installed system-wide.
- The game's `data.arc`, dumped from a copy you own, **with update 13.0.5 applied** (the original release's
  archive uses an older layout this tool does not read). `data.arc` is the one big file at the top of the game's
  RomFS; dumping tools for the console, and emulators' "dump RomFS" options, produce it. An install of OpenSmash,
  which keeps the game's RomFS in its own files, can be read in place instead.
- A desktop browser with WebGL 2 and compressed-texture support (current Chrome, Edge or Firefox).

## Setting up

```bash
git clone <this repository> UltimateDataViewer
cd UltimateDataViewer
cp config.example.json config.json
```

Edit `config.json`:

```json
{
  "game": { "data_arc": "/path/to/data.arc" },
  "output": "output",
  "server": { "host": "127.0.0.1", "port": 8000 }
}
```

For an OpenSmash install, use `"opensmash_romfs_cfg": "/path/to/OpenSmash-Ultimate/dump/modules/romfs.cfg"`
instead of `"data_arc"` (OpenSmash's option to read the game's encrypted files in place is not supported).

Then run everything through the launcher: `./udv.sh` on Linux and macOS, `udv` (`udv.cmd`) on Windows. The first
run makes `.venv/` and installs the tool's packages there (that needs the internet once); later runs start at once.

```bash
./udv.sh info                     # checks the settings and the game data
./udv.sh fighters                 # lists the 91 fighters
./udv.sh convert mario gamewatch  # or --all: every fighter, about 10 minutes and 9 GB
./udv.sh check                    # confirms everything converted can be shown
./udv.sh serve                    # then open http://127.0.0.1:8000/
```

(If you manage Python environments yourself: `pip install -e .`, then `python -m udv ...` works the same.)

## The viewer

- **Fighter, costume, model**: the body, or one of the fighter's props (weapons, projectiles...). Costumes that are
  other characters (the Koopalings, Alph, the second Wii Fit Trainer, Robin, Corrin, Byleth and Inkling,
  Bayonetta 2, Cloud's and Sora's other outfits...) play their own animations and voices.
- **Display: 2-D or 3-D**. 2-D draws the way the game draws Mr. Game & Watch: flat, one colour per material, the
  outer outline, inner outline and body painted in that order, from the game's side (or front) camera. It is
  where Mr. Game & Watch starts; other fighters come out as flat silhouettes. 3-D is lit and textured, from any
  angle. The choice is remembered per fighter.
- **Animations**, grouped and titled (titles are read from the file names, the same for every fighter, so a
  special move is "Neutral special" rather than its name for that fighter).
- **Play, frame, change**: step one frame, or to the next change of picture. Space, the arrow keys and clicking
  the timeline work too.
- **View**: drag to orbit (in 3-D) or pan (in 2-D; shift-drag in 3-D), wheel to zoom; *Side* is the game's camera,
  *Front* faces the fighter. Animations the game shows from the front (the results screen, hitting the screen,
  riding the Dragoon) start in the front view. *Root motion* lets animations carry the fighter.
- **Props** shows props that play an animation of the same name alongside the body (Mr. Game & Watch's chair,
  fish bowl, parachute...).
- **Sprite flow**: the animation as a list of pictures and for how many frames each is held. Many animations are
  stepped (a pose is held, then swapped), Mr. Game & Watch's above all; smooth ones change every frame.
- **Choices**: where an animation shows several interchangeable meshes at once that the game picks one of in code
  (the nine numbers of Mr. Game & Watch's Judge), a selector shows one at a time, or all of them.
- **Meshes**: show or hide any mesh by hand.
- **Sounds**: the fighter's sound effects and voice, played in the browser; first those named like the selected
  animation. That match is a guess from the names: which sound plays on which frame is decided by the game's
  scripts, which this tool does not read.
- **Export sprites (zip)**: the distinct pictures as PNGs on one shared canvas, an animated PNG with the game's
  timing, `timeline.json` and the flow, as seen in the current view and display mode. **Save this frame** saves
  the view as a PNG.

## Other commands

| Command | What it does |
| :--- | :--- |
| `check [fighter...]` | Reads back everything converted (default: all) and reports what could not be shown: missing or unreadable files. Notes list animations in the game data that move none of a costume's bones (they show nothing on that costume) |
| `flow <fighter> [--costume c03]` | `output/<fighter>/FLOW.md`: every animation as pseudocode, with the sounds named like it |
| `flat <fighter> [--costume c03]` | Flat sprites drawn in Python, without a browser: each mesh alone, every animation's pictures with an animated PNG, a GIF and a timeline, and the props' own animations. Same rules as the viewer's 2-D mode; for the Judge numbers `NN.png` shows the first and `NN_<mesh>.png` each; canvases stay under 4096 pixels |
| `extract <fighter> [--costume c00]` | A costume's files out of `data.arc` as they are, named where the name can be recovered |
| `convert ... --no-sounds` / `--no-props` | Leave out the sounds, or the props |

## What the game stores, and what is shown

The archive keeps only hashes of names. Files are found by trying the names they can have: fixed ones
(`model.numshb`...), the name each animation records inside itself, the textures its materials ask for. Prop
folders are named by trying likely names; the rest are called `prop1`, `prop2`..., paired with their animations
by the bones they share and with their other costumes by the data they share. Each costume's own animation and
sound banks are read; whatever is the same as the first costume's is not written twice. Interchangeable meshes
are found as numbered families bound to one bone and drawn in the same place, three or more of which an animation
shows at once. Which animations are seen from the front is a reading of their names, like the titles.

Sounds: each fighter's sound effects (`sound/bank/fighter/se_<fighter>.nus3audio`) and voice
(`sound/bank/fighter_voice/vc_<fighter>.nus3audio`), every sound decoded from its DSP ADPCM to a 16-bit WAV file.

Shown in 3-D: skinned meshes with their colour, emission and PRM textures, the materials' colour values, blend,
cull and depth settings, mesh visibility (starting from each fighter's own default, the `a00defaulteyelid`
animation), and the material animations of UV transforms and colour values.

Not shown: normal maps, reflections and the game's lighting (a simple light stands in), hair and cloth physics,
helper bones (some joints bend less smoothly than in the game), effects (sparks, smoke, trails), when sounds play,
and what the game's code decides while playing (which animation follows which, where a prop is attached when that
is done in code: props here sit where their own animation puts them).

## Layout

| Path | What |
| :--- | :--- |
| `udv.sh`, `udv.cmd` | The launchers: make `.venv/` on first use, then run the tool in it |
| `udv/` | The Python side: `arc.py` (data.arc), `sources.py` (where its bytes come from), `ssbh.py`, `anim.py`, `texture.py`, `motionlist.py`, `audio.py` (the game's formats), `convert.py` (to the viewer's files), `check.py`, `flow.py`, `flat.py`, `serve.py` |
| `viewer/` | The browser side: WebGL 2 rendering in 2-D and 3-D, posing, sounds, export; no dependencies |
| `tools/publish_check.py` | Run before publishing a copy of this repository (below) |
| `output/` | Made from your game data; never shared (ignored by git) |

The viewer reads `output/<fighter>/fighter.json` and, under it, `models/*.udvm`, `textures/*.udvt`,
`anims/<model>/*.udva` (each a 4-byte magic, a JSON header and the data it describes) and `sounds/*/*.wav`.

## Publishing a copy of this repository

```bash
python3 tools/publish_check.py
```

checks every file git tracks and every commit in the history: no game data or files made from it, no settings
file, no long hex strings (the form keys take), no files over 1 MB, no home folder, user or host name, your git
email only as the commits' author, and every commit time in UTC (a commit records its time zone; commit with
`TZ=UTC git commit` to keep yours out). It prints what it finds and exits with an error if anything is wrong.

## License

Ultimate Data Viewer is free software, under the GNU General Public License, version 3 or (at your option) any
later version: see [LICENSE](LICENSE). You may use, change and share it; what you share that is built on it must
be shared under the same license, with its source.

The license covers this repository's own code. It gives no rights to the game, or to anything the tool makes from
the game's data.
