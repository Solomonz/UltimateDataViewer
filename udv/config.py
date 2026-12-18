# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings: config.json at the top of this repository, or the file named by the UDV_CONFIG environment variable.

    {
      "game": {"data_arc": "/path/to/data.arc"},     the game's data.arc, dumped from your own copy
      "output": "output",                            where converted data goes (relative to the config file)
      "server": {"host": "127.0.0.1", "port": 8000}  where `udv serve` listens
    }

Instead of "data_arc", "opensmash_romfs_cfg" may name the romfs.cfg of an OpenSmash install
(dump/modules/romfs.cfg), which reads data.arc where OpenSmash keeps it.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = ("data_arc", "opensmash_romfs_cfg")


class ConfigError(Exception):
    pass


def config_path():
    return os.environ.get("UDV_CONFIG") or os.path.join(ROOT, "config.json")


def load():
    path = config_path()
    if not os.path.exists(path):
        raise ConfigError("No settings file at %s. Copy config.example.json to config.json and set the path to "
                          "your game data." % path)
    with open(path, encoding="utf-8") as f:
        try:
            cfg = json.load(f)
        except ValueError as e:
            raise ConfigError("%s is not valid JSON: %s" % (path, e))
    base = os.path.dirname(os.path.abspath(path))

    def resolve(p):
        p = os.path.expanduser(os.path.expandvars(p))
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))

    game = cfg.get("game") or {}
    source = {k: resolve(v) for k, v in game.items() if k in SOURCES and v}
    if len(source) != 1:
        raise ConfigError('Set exactly one of %s under "game" in %s.' % (" or ".join('"%s"' % s for s in SOURCES),
                                                                         path))
    server = cfg.get("server") or {}
    return {"source": source, "output": resolve(cfg.get("output") or "output"),
            "host": server.get("host", "127.0.0.1"), "port": int(server.get("port", 8000)), "file": path}
