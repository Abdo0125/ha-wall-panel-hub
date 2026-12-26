"""How a device looks on its cards (docs/looks-plan.md): one look each, the same everywhere.

A look is {"icon": "mdi:..."}, {"picture": key} or {"drawn": true} (a cover as its own drawing), or
several of them, as a card holds them: its icon and its picture's option ([OPTIONS]). The project's
device list keeps it, and every card about that device alone shows it. A card with a look of its
own keeps that one: the exception chosen for that card. A card of several devices has its own look
always, and gives it to none of them.

An app older than 0.108.0 knows a card's look only: it is sent each card with its device's
([dress]), and what it saves is read back ([undress])."""

import logging
import re

from .cards import CARDS, DOMAIN_KIND, KINDS, domain_of, kind_of, kind_of_card

log = logging.getLogger("wallpanel.looks")

# The options that hold a card's picture, by its kind; "picture" for the others. A cover's is what it
# is (cover_type), which moves with it, or any other picture: the first that knows it.
OPTIONS = {"light": ("fixture",), "cover": ("cover_type", "picture")}
DRAWN = "cover_look"
# These show something else than a device: they take no part.
APART = ("widget", "room", "app")
FIELDS = ("icon", "picture", "drawn")
_ICON = re.compile(r"mdi:[a-z0-9-]+")


class Unknown(ValueError):
    """Not a look its device can have."""


def _options(card: dict) -> tuple[str, ...]:
    return OPTIONS.get(kind_of_card(card.get("card") or ""), ("picture",))


def _holds(known: dict, names: tuple[str, ...], picture) -> str | None:
    """Which of the options [names] takes [picture], by the card's options [known]."""
    return next((n for n in names if picture in known.get(n, {}).get("values", ())), None)


def device_of(card: dict) -> str | None:
    """The device a card is about alone, as its own kind of card; None for any other card."""
    entities = card.get("entities") or []
    kind = kind_of_card(card.get("card") or "")
    if len(entities) != 1 or kind in APART or kind_of(entities[0]) != kind:
        return None
    return entities[0]


def look_of(source: dict) -> dict:
    """The look a card holds."""
    options = source.get("options") or {}
    look = {"icon": source.get("icon"), "picture": next((options[n] for n in reversed(_options(source)) if options.get(n)), None),
            "drawn": options.get(DRAWN) == "drawn"}
    return {k: v for k, v in look.items() if v}


def look_in(device: dict | None) -> dict:
    """The look the project's device list gives a device."""
    return {k: device[k] for k in FIELDS if (device or {}).get(k)}


def without(card: dict) -> dict:
    out = {k: v for k, v in card.items() if k not in ("icon", "options")}
    options = {k: v for k, v in (card.get("options") or {}).items() if k not in (*_options(card), DRAWN)}
    return {**out, **({"options": options} if options else {})}


def with_look(card: dict, look: dict) -> dict:
    out = without(card)
    known = CARDS.get(card.get("card"), {}).get("options", {})
    options = dict(out.get("options") or {})
    if look.get("picture") and (name := _holds(known, _options(card), look["picture"])):
        options[name] = look["picture"]
    if look.get("drawn") and DRAWN in known:
        options[DRAWN] = "drawn"
    return {**out, **({"icon": look["icon"]} if look.get("icon") else {}), **({"options": options} if options else {})}


def _each(layout: dict, change) -> dict:
    """[layout] with every card changed by [change]."""
    out = {**layout, "pages": [{**p, "cards": [change(c) for c in p.get("cards") or []]} for p in layout.get("pages") or []]}
    if layout.get("dashboard"):
        out["dashboard"] = {**layout["dashboard"], "cards": [change(c) for c in layout["dashboard"].get("cards") or []]}
    return out


def _speakers(card: dict) -> dict:
    """The pictures a card of several speakers gives them (option speaker_pictures)."""
    return (card.get("options") or {}).get("speaker_pictures") or {}


def _with_speakers(card: dict, pictures: dict) -> dict:
    options = {k: v for k, v in (card.get("options") or {}).items() if k != "speaker_pictures"}
    if pictures:
        options["speaker_pictures"] = pictures
    return {**{k: v for k, v in card.items() if k != "options"}, **({"options": options} if options else {})}


def dress(layout: dict, devices: dict) -> dict:
    """[layout] with its devices' looks on the cards that have none of their own."""
    def change(card: dict) -> dict:
        if card.get("card") == "media" and len(card.get("entities") or []) > 1:
            pictures = {e: devices[e]["picture"] for e in card["entities"] if (devices.get(e) or {}).get("picture")}
            return _with_speakers(card, {**pictures, **_speakers(card)}) if pictures else card
        look = look_in(devices.get(device_of(card) or ""))
        return with_look(card, look) if look and not look_of(card) else card
    return _each(layout, change)


def undress(layout: dict, devices: dict) -> dict:
    """[layout] as an older app saved it: a look that is its device's is the card's no more."""
    def change(card: dict) -> dict:
        if _speakers(card):
            return _with_speakers(card, {e: p for e, p in _speakers(card).items() if (devices.get(e) or {}).get("picture") != p})
        look = look_in(devices.get(device_of(card) or ""))
        return without(card) if look and look_of(card) == look else card
    return _each(layout, change)


def check(entity: str, look) -> dict:
    """[look] as kept for [entity]; {} for none (null): its automatic one."""
    if not look:
        return {}
    kind = DOMAIN_KIND.get(domain_of(entity))
    if kind is None or kind in APART or not isinstance(look, dict) or set(look) - set(FIELDS):
        raise Unknown(f"{entity} takes no such look")
    options = CARDS[KINDS[kind]["default"]].get("options", {})
    kept = {k: v for k, v in look.items() if v}
    if "icon" in kept and not (isinstance(kept["icon"], str) and _ICON.fullmatch(kept["icon"])):
        raise Unknown(f"{entity}: not an icon")
    if "picture" in kept and _holds(options, OPTIONS.get(kind, ("picture",)), kept["picture"]) is None:
        raise Unknown(f"{entity}: no such picture")
    if "drawn" in kept and (kept["drawn"] is not True or DRAWN not in options):
        raise Unknown(f"{entity} has no drawing")
    return kept


def put(devices: dict, looks: dict) -> dict:
    """The device list with [looks] ({entity: look, or null for none}) in it. Raises [Unknown]."""
    out = dict(devices)
    for entity, look in looks.items():
        kept = {k: v for k, v in (out.get(entity) or {}).items() if k not in FIELDS} | check(entity, look)
        if kept:
            out[entity] = kept
        else:
            out.pop(entity, None)
    return out


def _cards(layout: dict) -> tuple[list[dict], list[dict]]:
    return ([c for p in layout.get("pages") or [] for c in p.get("cards") or []],
            list((layout.get("dashboard") or {}).get("cards") or []))


def gather(devices: dict, layouts: list[dict]) -> dict:
    """The device list with the looks the cards of [layouts] had, from before a device had one. For
    each device the first there is of: its own card in a room (in the panels' and rooms' order), the
    icon the project gave it, its card on a dashboard, its picture among a group's speakers. A cover
    with no card of its own takes what its group was drawn as."""
    rooms = [c for layout in layouts for c in _cards(layout)[0]]
    boards = [c for layout in layouts for c in _cards(layout)[1]]
    found: dict[str, dict] = {e: look_in(d) for e, d in devices.items() if look_in(d)}
    said: dict[str, dict] = {}
    for card in rooms:
        entity = device_of(card)
        if entity and look_of(card):
            said.setdefault(entity, look_of(card))
    found |= said
    for card in boards:
        entity = device_of(card)
        if entity and look_of(card):
            found.setdefault(entity, look_of(card))
    alone = {device_of(c) for c in rooms + boards}
    for card in rooms + boards:
        for entity, picture in _speakers(card).items():
            found.setdefault(entity, {"picture": picture})
        drawn = {k: v for k, v in look_of(card).items() if k != "icon"}
        if kind_of_card(card.get("card") or "") == "cover" and len(card.get("entities") or []) > 1 and drawn:
            for entity in card["entities"]:
                if entity not in alone:
                    found.setdefault(entity, drawn)
    out = dict(devices)
    for entity, look in found.items():
        try:
            out = put(out, {entity: look})
        except Unknown as e:  # a picture there is no more, in a draft
            log.warning("look not kept: %s", e)
    return out


def chosen(layout: dict) -> dict:
    """The looks its cards have, by device: the first of each."""
    out: dict[str, dict] = {}
    for card in sum(_cards(layout), []):
        entity = device_of(card)
        if entity and look_of(card):
            out.setdefault(entity, look_of(card))
        for speaker, picture in _speakers(card).items():
            out.setdefault(speaker, {"picture": picture})
    return out


def bare(layout: dict, devices: dict, where: str) -> dict:
    """[layout] with every look given to the device list taken off its cards; one that differed is
    logged, so it can be chosen again for its card."""
    def change(card: dict) -> dict:
        entity = device_of(card)
        given = look_in(devices.get(entity or ""))
        if entity and look_of(card):
            if look_of(card) != given:
                log.info("%s: card %s of %s had %s, now its device's %s", where, card.get("id"), entity, look_of(card), given)
            return without(card)
        return _with_speakers(card, {}) if _speakers(card) else card
    return _each(layout, change)
