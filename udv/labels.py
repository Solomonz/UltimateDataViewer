"""Readable titles and groups for animation file names ("c03attacks4s" -> "Forward smash", group "Smash attacks").

The names are the game's own file names; the titles here are a reading of them, the same for every fighter, so a
fighter's own move names are not known (a special move is "Neutral special", not its name for that fighter).
"""
import re

STEMS = {
    "wait1": "Idle 1", "wait2": "Idle 2", "wait3": "Idle 3", "wait4": "Idle 4", "wait5": "Idle 5",
    "waititem": "Idle, holding an item", "defaulteyelid": "Default face", "share": "Shared pose",
    "turn": "Turn around", "walkslow": "Walk, slow", "walkmiddle": "Walk, medium", "walkfast": "Walk, fast",
    "walkbraker": "Walk, stopping", "dash": "Dash start", "run": "Run", "runbraker": "Run, stopping",
    "turndash": "Dash turn", "turnrun": "Run turn", "turnrunbrake": "Run turn, braking",
    "jumpsquat": "Jump squat", "jumpf": "Jump, forward", "jumpb": "Jump, backward",
    "jumpaerialf": "Double jump, forward", "jumpaerialb": "Double jump, backward", "fall": "Fall",
    "fallf": "Fall, drifting forward", "fallb": "Fall, drifting backward", "fallaerial": "Fall after double jump",
    "fallaerialf": "Fall after double jump, forward", "fallaerialb": "Fall after double jump, backward",
    "fallspecial": "Helpless fall", "fallspecialf": "Helpless fall, forward", "fallspecialb": "Helpless fall, backward",
    "damagefall": "Tumble", "landingfallspecial": "Landing from helpless fall", "landinglight": "Landing, light",
    "landingheavy": "Landing, heavy", "squat": "Crouch down", "squatwait": "Crouching",
    "squatwaititem": "Crouching with an item", "squatrv": "Stand up from crouch", "squatf": "Crawl forward",
    "squatb": "Crawl backward", "guardon": "Shield up", "guard": "Shielding", "guardoff": "Shield down",
    "justshieldoff": "Perfect shield", "guarddamage": "Shield hit", "escapen": "Spot dodge",
    "escapef": "Roll forward", "escapeb": "Roll backward", "escapeair": "Air dodge",
    "escapeairslide": "Directional air dodge", "rebound": "Rebound (attacks clashed)",
    "attack11": "Jab 1", "attack12": "Jab 2", "attack13": "Jab 3", "attack100": "Rapid jab",
    "attack100start": "Rapid jab, start", "attack100sub": "Rapid jab (alternate)", "attackend": "Rapid jab, finisher",
    "attackdash": "Dash attack", "attacks3s": "Forward tilt", "attacks3hi": "Forward tilt, angled up",
    "attacks3lw": "Forward tilt, angled down", "attackhi3": "Up tilt", "attacklw3": "Down tilt",
    "attacks4s": "Forward smash", "attacks4hi": "Forward smash, angled up", "attacks4lw": "Forward smash, angled down",
    "attacks4charge": "Forward smash, charging", "attackhi4": "Up smash", "attackhi4charge": "Up smash, charging",
    "attacklw4": "Down smash", "attacklw4charge": "Down smash, charging", "attackairn": "Neutral air",
    "attackairf": "Forward air", "attackairb": "Back air", "attackairhi": "Up air", "attackairlw": "Down air",
    "landingairn": "Landing during neutral air", "landingairf": "Landing during forward air",
    "landingairb": "Landing during back air", "landingairhi": "Landing during up air",
    "landingairlw": "Landing during down air", "catch": "Grab", "catchdash": "Dash grab", "catchturn": "Pivot grab",
    "catchwait": "Holding the opponent", "catchattack": "Pummel", "catchcut": "Grab broken",
    "catchpull": "Pulling the opponent in", "throwf": "Forward throw", "throwb": "Back throw", "throwhi": "Up throw",
    "throwlw": "Down throw", "appealhir": "Up taunt", "appealhil": "Up taunt, facing left", "appealsr": "Side taunt",
    "appealsl": "Side taunt, facing left", "appeallwr": "Down taunt", "appeallwl": "Down taunt, facing left",
    "entryr": "Entrance", "entryl": "Entrance, facing left", "win1": "Victory pose 1",
    "win1wait": "Victory pose 1, held", "win2": "Victory pose 2", "win2wait": "Victory pose 2, held",
    "win3": "Victory pose 3", "win3wait": "Victory pose 3, held", "lose": "Clapping for the winner",
    "cliffcatch": "Ledge grab", "cliffwait": "Hanging on the ledge", "cliffattack": "Ledge attack",
    "cliffclimb": "Ledge climb", "cliffescape": "Ledge roll", "cliffjump1": "Ledge jump, start",
    "cliffjump2": "Ledge jump, rise", "furafura": "Dizzy (shield broken)", "furafurastartu": "Dizzy, getting up (face up)",
    "furafurastartd": "Dizzy, getting up (face down)", "furafuraend": "Dizzy, recovering",
    "sleepstart": "Falling asleep", "sleeploop": "Asleep", "sleepend": "Waking up", "ottotto": "Teetering at an edge",
    "ottottowait": "Teetering, held", "slip": "Trip", "slipwait": "Tripped, sitting", "slipstand": "Tripped, standing up",
    "slipattack": "Tripped, attack", "slipescapef": "Tripped, roll forward", "slipescapeb": "Tripped, roll backward",
    "slipdown": "Tripped, falling over", "passive": "Tech in place", "passivestandf": "Tech roll forward",
    "passivestandb": "Tech roll backward", "passivewall": "Wall tech", "passivewalljump": "Wall tech jump",
    "passiveceil": "Ceiling tech", "swim": "Swimming, still", "swimf": "Swimming forward", "swimrise": "Surfacing",
    "swimup": "Swimming up", "swimend": "Swimming, stopping", "swimturn": "Swimming, turning",
    "swimupdamage": "Swimming, hit", "swimdrown": "Drowning", "swimdrownout": "Drowned",
    "steppose": "Being footstooled", "stepjump": "Footstool jump", "stepfall": "Footstooled, falling",
    "stepback": "Footstool jump, backward", "stepairpose": "Being footstooled in the air",
    "missfoot": "Slipping off an edge", "pass": "Dropping through a platform", "stopceil": "Bumping a ceiling",
    "stopwall": "Bumping a wall", "walldamage": "Hitting a wall", "ceildamage": "Hitting a ceiling",
    "swallowed": "Swallowed", "camerahit": "Hitting the screen", "damageelec": "Electrocuted",
    "damageflyhi": "Launched upward", "damageflylw": "Launched low", "damageflyn": "Launched",
    "damageflytop": "Launched straight up", "damageflymeteor": "Spiked downward", "damageflyroll": "Launched, tumbling",
    "damageflyrollend": "Launched, tumble ending",
}
DAMAGE = {"damagehi": "Hit high", "damagelw": "Hit low", "damagen": "Hit", "damageair": "Hit in the air"}
DOWN = {"wait": "lying", "stand": "getting up", "attack": "getup attack", "forward": "rolling forward",
        "back": "rolling back", "bound": "bouncing", "damage": "hit while down", "spot": "getting up in place",
        "eat": "eaten while down"}
SPECIAL_SIDE = {"n": "Neutral special", "s": "Side special", "hi": "Up special", "lw": "Down special"}

GROUPS = [("a00", "Standing"), ("a01", "Walking and turning"), ("a02", "Dashing and running"), ("a03", "Jumping"),
          ("a04", "Falling"), ("a05", "Landing and crouching"), ("a06", "Footstools"), ("b0", "Shield and dodges"),
          ("c00", "Jabs and dash attack"), ("c01", "Tilts"), ("c02", "Tilts"), ("c03", "Smash attacks"),
          ("c04", "Smash attacks"), ("c05", "Air attacks"), ("d00", "Neutral special"), ("d01", "Side special"),
          ("d02", "Up special"), ("d03", "Down special"), ("d04", "Final Smash"), ("d", "Specials"),
          ("e00", "Grabs"), ("e01", "Throws and being thrown"), ("e0", "Being grabbed"), ("f00", "Taking hits"),
          ("f01", "Taking hits"), ("f02", "Taking hits"), ("f03", "Knocked down"), ("f04", "Knocked down"),
          ("f05", "Teching"), ("f", "Dizzy, asleep, swallowed"), ("g00", "Edges, walls and ceilings"),
          ("g01", "Ledge"), ("g02", "Ledge"), ("g03", "Tripping"), ("h", "Items"), ("i", "Swimming"),
          ("j", "Entrance, taunts and results"), ("k", "Ladders"), ("", "Other")]


def stem(name):
    """The name without its group prefix and extension: "c03attacks4s.nuanmb" -> "attacks4s"."""
    base = name.rsplit(".", 1)[0].lower()
    m = re.match(r"^[a-z]\d\d(.*)$", base)
    return m.group(1) if m else base


def group(name):
    base = name.lower()
    for prefix, title in GROUPS:
        if base.startswith(prefix):
            return title
    return "Other"


def title(name):
    s = stem(name)
    if s in STEMS:
        return STEMS[s]
    m = re.match(r"^(damagehi|damagelw|damagen|damageair)(\d)$", s)
    if m:
        return "%s %s" % (DAMAGE[m.group(1)], m.group(2))
    m = re.match(r"^down(wait|stand|attack|forward|back|bound|damage|spot|eat)(u|d)(\d?)$", s)
    if m:
        return "Knocked down (face %s), %s%s" % ("up" if m.group(2) == "u" else "down", DOWN[m.group(1)],
                                                (" " + m.group(3)) if m.group(3) else "")
    m = re.match(r"^special(air)?(n|s|hi|lw)(.*)$", s)
    if m:
        rest = m.group(3)
        return SPECIAL_SIDE[m.group(2)] + (" (air)" if m.group(1) else "") + (", " + rest if rest else "")
    m = re.match(r"^final(air)?(.*)$", s)
    if m:
        return "Final Smash" + (" (air)" if m.group(1) else "") + (", " + m.group(2) if m.group(2) else "")
    m = re.match(r"^(throw|thrown)(big|dx|girl)?(f|b|hi|lw)$", s)
    if m:
        side = {"f": "forward", "b": "back", "hi": "up", "lw": "down"}[m.group(3)]
        if m.group(1) == "throw":
            return "%s throw" % side.capitalize()
        return "Thrown %s%s" % (side, " (by a %s fighter)" % {"big": "big", "dx": "DX", "girl": "slim"}
                                [m.group(2)] if m.group(2) else "")
    return s


def camera(name):
    """"front" for animations the game shows from the front (the results screen's poses, hitting the screen, riding
    the Dragoon), else None (the game's side view)."""
    s = stem(name)
    if name.lower().startswith("j02") or s == "camerahit" or s.startswith("itemdragoon"):
        return "front"
    return None
