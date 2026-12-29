"""What the installer sets on a 3D place, apart from its file (docs/floor-3d-plan.md): which Home Assistant light
each drawn light is, its icon in each view, the views named at the bottom, and whether the lights are real.

Kept by the place's own id and its lights' and views' ids, so a newer file of the same place finds all of it
again, and another place starts with nothing. What names a light or a view the file has no more stays stored and is
not sent: the next file may have it back. It is in the project's backup; the file is not.

Nothing is linked by itself: every link is one the installer made."""

import math
import re
from pathlib import Path

from . import looks
from .files import read_json, write_json

FILE = "place3d_set.json"
MAX_PLACES = 20
# Lights only: a switch may be a door's relay, and the hub cannot tell.
LIGHT = re.compile(r"light\.[a-z0-9_]+")
ID = re.compile(r"[a-z0-9_-]{1,40}")
MDI = re.compile(r"mdi:[a-z0-9-]{1,60}")
FIELDS = ("name", "icon", "picture", "at")


class Invalid(ValueError):
    """A change that is not one; the message says why."""


def _field(key: str, v):
    """An icon's field as it is kept; raises Invalid."""
    if key == "name" and isinstance(v, str) and 0 < len(v.strip()) <= 60:
        return v.strip()
    if key == "icon" and isinstance(v, str) and MDI.fullmatch(v):
        return v
    if key == "picture" and isinstance(v, str):
        try:
            looks.check("scene.place", {"picture": v})
            return v
        except (looks.Unknown, ValueError) as e:
            raise Invalid("no such picture") from e
    if key == "at" and isinstance(v, list) and len(v) == 2 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and 0 <= x <= 1 for x in v):
        return [round(float(x), 4) for x in v]
    raise Invalid(f"the icon's {key} is not right")


def _link(v) -> str:
    if not isinstance(v, str) or not LIGHT.fullmatch(v):
        raise Invalid("only a light of Home Assistant's can be linked")
    return v


def check(doc) -> None:
    """place3d_set.json in a backup; raises Invalid."""
    places = doc.get("places") if isinstance(doc, dict) else None
    if not isinstance(places, dict):
        raise Invalid(f"{FILE} is not a list of places")
    for pid, one in places.items():
        if not ID.fullmatch(pid) or not isinstance(one, dict) or not isinstance(one.get("real", False), bool):
            raise Invalid(f"{FILE} has a place that is not one")
        links, icons, strip = one.get("links", {}), one.get("icons", {}), one.get("strip", [])
        if not isinstance(links, dict) or not isinstance(icons, dict) or not isinstance(strip, list) or not all(
                isinstance(v, str) for v in strip) or not all(isinstance(v, dict) for v in icons.values()):
            raise Invalid(f"{FILE}: the place {pid} is not right")
        for entity in links.values():
            _link(entity)
        for icon in (i for view in icons.values() for i in view.values()):
            if not isinstance(icon, dict) or not set(icon) <= set(FIELDS):
                raise Invalid(f"{FILE}: an icon of the place {pid} is not right")
            for key, v in icon.items():
                _field(key, v)


class PlaceSet:
    def __init__(self, data_dir: Path):
        self.file = data_dir / FILE
        self.places: dict[str, dict] = {}
        self.load()

    def load(self) -> None:
        doc = read_json(self.file) or {}
        try:
            check(doc)
            self.places = doc["places"]
        except Invalid:
            self.places = {}

    def shown(self, place: dict) -> dict:
        """What is set on [place] (its place.json), for the panels and the page: only what the file has now."""
        one = self.places.get(place["id"], {})
        lights = {x["id"] for x in place["lights"]}
        views = [v["id"] for v in place["views"]]
        out = {
            "real": one.get("real", False),
            "links": {k: e for k, e in one.get("links", {}).items() if k in lights},
            "icons": {v: kept for v, icons in one.get("icons", {}).items()
                      if v in views and (kept := {k: i for k, i in icons.items() if k in lights})},
        }
        chosen = one.get("strip")
        if chosen is not None:
            kept = [v for v in chosen if v in views]
            # None chosen stays none; all of them gone from the file is no choice any more.
            if kept or not chosen:
                out["strip"] = kept
        return out

    def lights(self, place: dict | None) -> frozenset[str]:
        """The lights of Home Assistant's that [place] switches: none while it is on trial."""
        shown = self.shown(place) if place else {"real": False}
        return frozenset(shown["links"].values()) if shown["real"] else frozenset()

    def change(self, place: dict, what: dict) -> None:
        """[what]: {"real": bool}, {"links": {light: entity or None}}, {"icons": [{"view", "light", field: value or
        None...}]}, {"strip": [view...] or None: the file's own}, or several. All of it, or Invalid and none."""
        if not isinstance(what, dict) or not what or not set(what) <= {"real", "links", "icons", "strip"}:
            raise Invalid("not a change of the place")
        lights = {x["id"] for x in place["lights"]}
        views = {v["id"] for v in place["views"]}
        one = self.places.get(place["id"], {})
        one = {**one, "links": dict(one.get("links", {})), "icons": {v: dict(i) for v, i in one.get("icons", {}).items()}}
        if "real" in what:
            if not isinstance(what["real"], bool):
                raise Invalid("real is yes or no")
            one["real"] = what["real"]
        if "links" in what:
            if not isinstance(what["links"], dict):
                raise Invalid("not a list of links")
            for light, entity in what["links"].items():
                if light not in lights:
                    raise Invalid(f"the place has no light {light}")
                if entity is None:
                    one["links"].pop(light, None)
                else:
                    one["links"][light] = _link(entity)
        if "icons" in what:
            if not isinstance(what["icons"], list) or len(what["icons"]) > 1000:
                raise Invalid("not a list of icons")
            for given in what["icons"]:
                view, light = (given.get("view"), given.get("light")) if isinstance(given, dict) else (None, None)
                if view not in views or light not in lights or not set(given) <= {"view", "light", *FIELDS}:
                    raise Invalid("the place has no such icon")
                icon = dict(one["icons"].get(view, {}).get(light, {}))
                for key in (k for k in FIELDS if k in given):
                    # One picture or one icon: the last chosen.
                    if key in ("icon", "picture") and given[key] is not None:
                        icon.pop("icon", None)
                        icon.pop("picture", None)
                    icon.pop(key, None)
                    if given[key] is not None:
                        icon[key] = _field(key, given[key])
                one["icons"].setdefault(view, {})[light] = icon
        if "strip" in what:
            strip = what["strip"]
            if strip is None:
                one.pop("strip", None)
            elif not isinstance(strip, list) or not all(isinstance(v, str) for v in strip) or len(set(strip)) != len(strip) or not set(strip) <= views:
                raise Invalid("the strip is a list of the place's views, each once")
            else:
                one["strip"] = list(strip)
        one["icons"] = {v: kept for v, icons in one["icons"].items() if (kept := {k: i for k, i in icons.items() if i})}
        self.places.pop(place["id"], None)
        # The latest changed last: the oldest goes first.
        self.places[place["id"]] = one
        while len(self.places) > MAX_PLACES:
            self.places.pop(next(iter(self.places)))
        write_json(self.file, {"places": self.places})
