# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line: python -m udv <command> (or `udv <command>` once installed). Run it with --help for the commands."""
import argparse
import os
import sys

from . import config, fighters
from .arc import Arc, ArcError
from .sources import SourceError, open_source


def open_arc(cfg):
    return Arc(open_source(cfg["source"]))


def available_fighters(arc):
    """[(internal name, costume count)] of the fighters this data.arc has a body model for."""
    out = []
    for name in fighters.NAMES:
        if arc.exists("fighter/%s/model/body/c00/model.numshb" % name):
            out.append((name, len(costumes(arc, name))))
    return out


def costumes(arc, fighter):
    """The costume slots ("c00".."c07"...) a fighter has: those with a model folder for its body."""
    return ["c%02d" % i for i in range(64)
            if arc.exists("fighter/%s/model/body/c%02d/model.numatb" % (fighter, i))]


def cmd_info(cfg, args):
    arc = open_arc(cfg)
    print("settings:   %s" % cfg["file"])
    print("game data:  %s" % next(iter(cfg["source"].values())))
    print("data.arc:   version %s, %d files" % (arc.version_text, arc.tables["paths"][1]))
    print("output:     %s" % cfg["output"])


def cmd_fighters(cfg, args):
    arc = open_arc(cfg)
    found = available_fighters(arc)
    width = max(len(n) for n, _ in found)
    for name, count in found:
        print("%-*s  %2d costume%s  %s" % (width, name, count, " " if count == 1 else "s", fighters.display(name)))
    print("%d fighters" % len(found))


def cmd_extract(cfg, args):
    from .extract import extract_fighter
    arc = open_arc(cfg)
    for fighter in args.fighter:
        extract_fighter(arc, fighter, args.costume or ["c00"], os.path.join(cfg["output"], fighter, "files"))


def cmd_convert(cfg, args):
    from .convert import convert_fighter
    names = args.fighter
    if args.all:
        names = [n for n, _ in available_fighters(open_arc(cfg))]
    if not names:
        sys.exit("udv: name one or more fighters (see `udv fighters`), or use --all")
    failed = []
    for name in names:
        try:
            convert_fighter(cfg, name, args.costume, articles=not args.no_props, jobs=args.jobs,
                            sounds=not args.no_sounds)
        except Exception as e:                              # one fighter's problem does not stop the others
            failed.append(name)
            print("%s: FAILED: %s: %s" % (name, type(e).__name__, e))
            if not args.all:
                raise
    if failed:
        sys.exit("udv: %d fighter(s) failed: %s" % (len(failed), ", ".join(failed)))


def cmd_flow(cfg, args):
    from .flow import write_flow
    for name in args.fighter:
        write_flow(cfg, name, args.model, args.costume)


def cmd_check(cfg, args):
    from .check import check
    names = args.fighter
    if args.all or not names:
        index = os.path.join(cfg["output"], "index.json")
        if not os.path.exists(index):
            sys.exit("udv: nothing converted yet")
        import json
        with open(index, encoding="utf-8") as f:
            names = [e["name"] for e in json.load(f)["fighters"]]
    if check(cfg, names):
        sys.exit(1)


def cmd_flat(cfg, args):
    from .flat import flat_fighter
    for name in args.fighter:
        flat_fighter(cfg, name, args.costume, args.scale, args.only, args.jobs)


def cmd_serve(cfg, args):
    from .serve import serve
    serve(cfg, args.port or cfg["port"], cfg["host"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="udv", description="Read Super Smash Bros. Ultimate's data.arc and show its "
                                 "fighters in a browser.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="check the settings and the game data")
    sub.add_parser("fighters", help="list the fighters in the game data")
    p = sub.add_parser("extract", help="copy a fighter's files out of data.arc, named where possible")
    p.add_argument("fighter", nargs="+")
    p.add_argument("--costume", action="append", help="costume slot such as c00 (repeat for several; default c00)")
    p = sub.add_parser("convert", help="convert fighters for the viewer (models, textures, animations)")
    p.add_argument("fighter", nargs="*", help="internal names, as `udv fighters` lists them")
    p.add_argument("--all", action="store_true", help="every fighter in the game data")
    p.add_argument("--costume", action="append", help="only these costume slots (repeat; default all)")
    p.add_argument("--no-props", action="store_true", help="only the fighter's body, not its separate props")
    p.add_argument("--no-sounds", action="store_true", help="leave out the fighter's sound effects and voice")
    p.add_argument("-j", "--jobs", type=int, help="worker processes (default: up to 16)")
    p = sub.add_parser("flow", help="write FLOW.md: every animation of a converted fighter as pseudocode")
    p.add_argument("fighter", nargs="+")
    p.add_argument("--model", default="body", help="body (default) or a prop's name")
    p.add_argument("--costume", help="costume slot (default: the first)")
    p = sub.add_parser("check", help="check that the viewer can show everything converted (default: all)")
    p.add_argument("fighter", nargs="*")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("flat", help="draw flat sprites of a converted fighter (made for Mr. Game & Watch; "
                                    "needs Pillow)")
    p.add_argument("fighter", nargs="+")
    p.add_argument("--costume", action="append", help="costume slot (repeat; default: the first)")
    p.add_argument("--scale", type=int, default=24, help="pixels per model unit (default 24)")
    p.add_argument("--only", nargs="+", help="only these animations")
    p.add_argument("-j", "--jobs", type=int)
    p = sub.add_parser("serve", help="serve the viewer and the converted fighters on this computer")
    p.add_argument("--port", type=int, help="port (default: the settings', else 8000)")
    args = ap.parse_args(argv)
    try:
        cfg = config.load()
        {"info": cmd_info, "fighters": cmd_fighters, "extract": cmd_extract, "convert": cmd_convert,
         "flow": cmd_flow, "flat": cmd_flat, "check": cmd_check, "serve": cmd_serve}[args.command](cfg, args)
    except (config.ConfigError, SourceError, ArcError) as e:
        sys.exit("udv: %s" % e)


if __name__ == "__main__":
    main()
