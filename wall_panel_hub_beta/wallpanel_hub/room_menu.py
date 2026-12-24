"""The rooms in a panel's menu, and each room's icon there (docs/side-menu-plan.md).

A panel's own list of rooms (config.schema.json, panel.menu_rooms), and the icons of
schema/menu_icons.json: the one chosen for a room (settings.room_icons), else the one its Home
Assistant icon or its name says. The hub decides both; the panel and the add-on's page draw."""

import json
import re
import unicodedata
from pathlib import Path

ICONS = json.loads((Path(__file__).parent / "schema" / "menu_icons.json").read_text(encoding="utf-8"))["rooms"]
# A room that says nothing of itself.
ANY = "other"
# What a room can be, each with its picture (assets/panel/rooms); the other icons are only signs.
KINDS = {key for key, icon in ICONS.items() if "words" in icon} | {ANY}
MAX_ROOMS = 40
# The ids given to rooms whose name makes none: another panel's may be another room.
_UNNAMED = re.compile(r"(room|page)(_\d+)?")


class Unknown(ValueError):
    """Not one of the panel's rooms, or not an icon there is."""


def _words(text: str) -> list[str]:
    """[text]'s words with no accents, no Arabic article and one form of alef, ta marbuta and ya."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    plain = plain.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": None}))
    return [w[2:] if w.startswith("ال") and len(w) > 4 else w for w in re.findall(r"[^\W_]+", plain)]


_GUESSES = [(key, set(icon["mdi"]), [_words(w) for w in icon["words"]]) for key, icon in ICONS.items() if "words" in icon]


def _says(word: str, term: str) -> bool:
    """A short term is the whole word ("spa" is not in "spare"), a longer one its start."""
    return word == term if len(term) <= 3 else word.startswith(term)


def guess(title: str, icon: str | None = None) -> str:
    """What a room's icon in Home Assistant says it is, else its name; [ANY] when neither does."""
    name = (icon or "").removeprefix("mdi:")
    for key, mdi, _ in _GUESSES:
        if name in mdi:
            return key
    said = _words(title)
    for key, _, terms in _GUESSES:
        if any(all(any(_says(w, t) for w in said) for t in term) for term in terms):
            return key
    return ANY


def _pages(layout: dict | None) -> list[dict]:
    return (layout or {}).get("pages") or []


def shown(site: dict, panel: dict, layout: dict | None) -> dict:
    """What the panel is sent: its menu's rooms, those it has, in their order, every room's icon,
    and what every room is (its card's picture where Home Assistant has none): the icon chosen for
    it where that is a kind of room, else what it says of itself. A room deleted is in none."""
    pages = _pages(layout)
    ids = {p["id"] for p in pages}
    given = {**((site.get("defaults") or {}).get("room_icons") or {}), **((panel.get("overrides") or {}).get("room_icons") or {})}
    return {
        "menu_rooms": [r for r in panel.get("menu_rooms") or [] if r in ids],
        "room_icons": {p["id"]: given[p["id"]] if given.get(p["id"]) in ICONS else guess(p["title"], p.get("icon")) for p in pages},
        "room_kinds": {p["id"]: given[p["id"]] if given.get(p["id"]) in KINDS else guess(p["title"], p.get("icon")) for p in pages},
    }


def rooms(asked, layout: dict | None) -> list[str]:
    """The list to keep of [asked]: this panel's rooms, once each. One deleted meanwhile falls out."""
    if not isinstance(asked, list) or not all(isinstance(r, str) for r in asked):
        raise Unknown("menu_rooms is a list of rooms")
    ids = {p["id"] for p in _pages(layout)}
    return [r for r in dict.fromkeys(asked) if r in ids][:MAX_ROOMS]


def icon_for(room: str, icon, layout: dict | None) -> str | None:
    """[icon] as kept for [room]: None (nothing kept) for the one it has by itself."""
    page = next((p for p in _pages(layout) if p["id"] == room), None)
    if page is None:
        raise Unknown("not a room of this panel")
    if icon is None or icon == guess(page["title"], page.get("icon")):
        return None
    if icon not in ICONS:
        raise Unknown("no such icon")
    return icon


def everywhere(room: str) -> bool:
    """Whether [room]'s id says the same room on every panel."""
    return not _UNNAMED.fullmatch(room)
