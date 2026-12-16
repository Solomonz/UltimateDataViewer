# Ultimate Data Viewer

View the fighters of *Super Smash Bros. Ultimate* from **your own copy** of the game's data: every model,
costume, prop and animation, in the browser, with the flow of each animation and sprite export.

The game is not included and nothing here contains any of it. You point the tool at your own dump of the
game's data; it reads it, converts it into files a browser can show, and serves a viewer on your own computer.

This project is not affiliated with or endorsed by Nintendo. *Super Smash Bros.* and its characters are
Nintendo's and their other owners' trademarks and works; what this tool makes from the game data (in `output/`)
is theirs too, so keep it to yourself.

## What you need

- Python 3.10 or later. Python 3.14 reads the game's compression on its own; older versions need
  `pip install zstandard`.
- The game's `data.arc`, dumped from a copy you own, **with update 13.0.5 applied** (the archive of the original
  release and early updates uses an older layout this tool does not read). `data.arc` is the one big file at the
  top of the game's RomFS; dumping tools for the console, and emulators' "dump RomFS" options, produce it.
  An install of OpenSmash, which keeps the game's RomFS in its own files, can be read in place instead.
- A desktop browser with WebGL 2 and compressed-texture support (current Chrome, Edge or Firefox).
- For `udv flat` only: Pillow (`pip install pillow`).

Nothing is decrypted and no keys are read or needed.

## Setting up

```bash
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
instead of `"data_arc"`. `config.json` and `output/` are ignored by git: they stay on your computer.

Check it:

```bash
python -m udv info
python -m udv fighters
```

## Using it

```bash
python -m udv convert mario gamewatch     # or --all (every fighter: about 10 minutes, 9 GB)
python -m udv check                       # every converted model and animation can be shown
python -m udv serve                       # then open http://127.0.0.1:8000/
```

In the viewer:

- **Fighter, costume, model**: the body, or one of the fighter's separate props (weapons, projectiles...).
  Costumes that are other characters (the Koopalings, Alph, the second Wii Fit Trainer, Robin, Corrin, Byleth and
  Inkling, Bayonetta 2, Cloud's and Sora's other outfits...) play their own animations.
- **Animations**, grouped and titled (titles are read from the file names, the same for every fighter, so a
  special move is "Neutral special" rather than its name for that fighter).
- **Play, frame, change**: step one frame, or to the next change of picture. Space, arrow keys, and clicking the
  timeline work too.
- **View**: drag to orbit, shift-drag to pan, wheel to zoom; *Side* is the game's camera, *Front* faces the
  fighter. Animations the game shows from the front (the results screen's poses, hitting the screen, riding the
  Dragoon) start in the front view. *Root motion* lets animations carry the fighter (walks, recoveries); off, the
  fighter stays in place.
- **Props** shows props that play an animation of the same name alongside the body (Mr. Game & Watch's chair,
  fish bowl, parachute...).
- **Sprite flow**: the animation as a list of pictures and for how many frames each is held. Many animations are
  stepped (a pose is held, then swapped), Mr. Game & Watch's above all; smooth ones change every frame.
- **Choices**: where an animation shows several interchangeable meshes at once that the game picks one of in code
  (the nine numbers of Mr. Game & Watch's Judge), a selector shows one at a time, or all of them.
- **Meshes**: show or hide any mesh by hand.
- **Export sprites (zip)**: the distinct pictures as PNGs on one shared canvas, an animated PNG with the game's
  timing, `timeline.json` (which picture, from which frame, for how long; the canvas size and where the fighter
  stands on it) and the flow, as seen in the current view. **Save this frame** saves the view as a PNG.

Other commands:

| Command | What it does |
| :--- | :--- |
| `udv check [fighter...]` | Reads back everything converted (default: all) and reports what could not be shown: missing or unreadable files. Notes list animations in the game data that move none of a costume's bones |
| `udv flow <fighter> [--costume c03]` | `output/<fighter>/FLOW.md`: every animation of a converted fighter as pseudocode |
| `udv flat <fighter> [--costume c03]` | Flat sprites drawn in Python (Pillow): each mesh alone, every animation's pictures with an animated PNG, a GIF and a timeline, and the props' own animations. Same rules as the viewer (front view, the costume's animations); for the Judge numbers `NN.png` shows the first and `NN_<mesh>.png` each; canvases are kept under 4096 pixels. Made for Mr. Game & Watch, whom the game draws as flat outlined shapes; other fighters come out as flat silhouettes |
| `udv extract <fighter> [--costume c00]` | A costume's files out of `data.arc` as they are, named where the name can be recovered |

(`udv` is `python -m udv`, or the `udv` command after `pip install -e .`.)

## What the game stores, and what is shown

The archive keeps only hashes of names. Files are found by trying the names they can have: fixed ones
(`model.numshb`...), the name each animation records inside itself, the textures its materials ask for. Prop
folders are named by trying likely names; the rest are called `prop1`, `prop2`..., paired with their animations
by the bones they share and with their other costumes by the files they hold.

Each costume's own animation folder is read; an animation whose data is the same as the first costume's is not
written twice. Interchangeable meshes are found as numbered families bound to one bone and drawn in the same
place, three or more of which an animation shows at once. Which animations are seen from the front is a reading
of their names, like the titles.

Shown: skinned meshes with their colour, emission and PRM textures, the materials' colour values, blend, cull and
depth settings, mesh visibility (starting from each fighter's own default, the `a00defaulteyelid` animation), and
the material animations of UV transforms and colour values.

Not shown: normal maps, reflections and the game's lighting (a simple light stands in), hair and cloth physics,
helper bones (some joints bend less smoothly than in the game), effects (sparks, smoke, projectiles' trails),
and what the game's code decides while playing (which animation follows which, items, where a prop is attached
when that is done in code: props here sit where their own animation puts them).

## Layout

| Path | What |
| :--- | :--- |
| `udv/` | The Python side: `arc.py` (data.arc), `sources.py` (where its bytes come from), `ssbh.py`, `anim.py`, `texture.py`, `motionlist.py` (the game's formats), `convert.py` (to the viewer's files), `flow.py`, `flat.py`, `serve.py` |
| `viewer/` | The browser side: WebGL 2 rendering, posing, export, no dependencies |
| `tools/package.py` | Makes `dist/UltimateDataViewer-<version>.zip` from what git tracks (see below) |
| `output/` | Made from your game data; never shared (ignored by git) |

The viewer reads `output/<fighter>/fighter.json` and, under it, `models/*.udvm`, `textures/*.udvt` and
`anims/<model>/*.udva`: each a 4-byte magic, a JSON header and the data it describes.

## Sharing the tool

```bash
python tools/package.py
```

makes a zip of exactly the files git tracks at the last commit: no history, no `config.json`, no `output/`, with a
fixed date on every entry. It refuses if your home folder, user name or git email appears in any file.

## License

Not chosen yet.
