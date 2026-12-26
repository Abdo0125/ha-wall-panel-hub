"""Card registry (schema/cards.json): which cards exist and what each one accepts.

The editor receives the registry as is and builds its card picker and property fields
from it. The app mirrors the kinds in CardKind (PanelLayout.kt).
"""

import json
import re
from pathlib import Path



def _load(name: str) -> dict:
    return json.loads((Path(__file__).parent / "schema" / name).read_text(encoding="utf-8"))


def _registry() -> dict:
    """cards.json, an option's "values_from" filled in: the light fittings and the 3D
    devices have their own registries, with their names and pictures. Any card may show any of them:
    "fixtures" is all of them, a light's first (and its older values), "devices" the devices first."""
    registry = _load("cards.json")
    fixtures = _load("fixtures.json")
    pictures, devices = fixtures["renders"]["order"], list(_load("devices.json")["devices"])
    lists = {"fixtures": pictures + [k for k in fixtures["order"] if k not in pictures] + devices, "devices": devices + pictures}
    for spec in registry["cards"].values():
        for opt in spec.get("options", {}).values():
            if "values_from" in opt:
                opt["values"] = lists[opt.pop("values_from")]
    return registry


REGISTRY: dict = _registry()
KINDS: dict = REGISTRY["kinds"]
CARDS: dict = REGISTRY["cards"]

DOMAIN_KIND = {d: kind for kind, spec in KINDS.items() for d in spec["domains"]}
# The most a "map" option holds: a Home Assistant group may be larger than a card of its own.
MAP_MAX = 64
ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def kind_of(entity_id: str) -> str | None:
    """The kind of card an entity gets, or None if the panel has no card for its domain."""
    return DOMAIN_KIND.get(domain_of(entity_id))


def kind_of_card(card_type: str) -> str:
    return card_type.split(".", 1)[0]


def default_size(card_type: str) -> str:
    return CARDS[card_type]["default_size"]


def new_card(card_id: str, entity_id: str) -> dict:
    """The default card for an entity."""
    card_type = KINDS[kind_of(entity_id)]["default"]
    return {"id": card_id, "card": card_type, "entities": [entity_id], "size": default_size(card_type)}


def next_card_id(taken: set[str]) -> str:
    n = 1
    while f"c{n}" in taken:
        n += 1
    return f"c{n}"


def cards_of(layout: dict) -> list[dict]:
    """The pages' cards and my dashboard's."""
    cards = [c for p in layout.get("pages", []) for c in p.get("cards", [])]
    return cards + (layout.get("dashboard") or {}).get("cards", [])


def card_ids(layout: dict) -> set[str]:
    """Every card id in use (unique across the pages and my dashboard)."""
    return {c.get("id") for c in cards_of(layout)}


def card_entities(card: dict) -> list[str]:
    """Every entity the card shows: its own and those named in options (e.g. power_entity)."""
    spec = CARDS.get(card.get("card"), {}).get("options", {})
    extra = [v for k, v in (card.get("options") or {}).items()
             if spec.get(k, {}).get("type") == "entity" and isinstance(v, str)]
    return list(card.get("entities", [])) + extra


def _domains(card_type: str) -> list[str]:
    spec = CARDS[card_type]
    return spec["entities"].get("domains") or KINDS[kind_of_card(card_type)]["domains"]


FREE_SIZE = re.compile(r"^([1-9]|1[0-2])x[1-8]$")


def size_allowed(spec: dict, size) -> bool:
    """One of the card type's sizes; for a free-size type (free_size) any WxH from its min_size
    up to the 12x8 grid."""
    if size in spec["sizes"]:
        return True
    if not (spec.get("free_size", False) and isinstance(size, str) and FREE_SIZE.match(size)):
        return False
    w, h = (int(n) for n in size.split("x"))
    mw, mh = (int(n) for n in spec.get("min_size", "1x1").split("x"))
    return w >= mw and h >= mh


def check_card(card: dict) -> str | None:
    """What makes the card invalid against the registry, or None."""
    card_type = card.get("card")
    spec = CARDS.get(card_type)
    if spec is None:
        return f"unknown card type {card_type}"
    ents = card.get("entities", [])
    lo, hi = spec["entities"]["min"], spec["entities"]["max"]
    if not lo <= len(ents) <= hi:
        return f"{card_type} takes {lo}..{hi} entities, not {len(ents)}"
    domains = _domains(card_type)
    for e in ents:
        if "*" not in domains and domain_of(e) not in domains:
            return f"{card_type} cannot show {e}"
    if "size" in card and not size_allowed(spec, card["size"]):
        return f"{card_type} has no size {card['size']}"

    options = card.get("options") or {}
    known = spec.get("options", {})
    for key in options:
        if key not in known:
            return f"{card_type} has no option {key}"
    for key, opt in known.items():
        if key not in options:
            if opt.get("required"):
                return f"{card_type} needs option {key}"
            continue
        problem = _check_option(opt, options[key])
        if problem:
            return f"{card_type} option {key}: {problem}"
    if "needs_one" in spec and not any(options.get(key) for key in spec["needs_one"]):
        return f"{card_type} needs one of {', '.join(spec['needs_one'])}"
    return None


def offered_options(card: dict, features_of, values_of=lambda entity, attribute: []) -> dict:
    """What a card's settings offer, for every card type: the panel and the designer draw this and
    decide nothing. {key: {"values": [...], "enabled": [...]}}, the values only for an option that
    has some, "enabled" only for an enum drawn from a set ("of": the values chosen there).
    [features_of] gives an entity's features (catalog.features), [values_of] what Home Assistant
    lists in one of its attributes (a "list" option: an AC's modes).

    An option is left out when it means nothing for this card: "requires" a feature of its device,
    of any of its devices with "any_device", of all of them with "all_devices"; "not_empty": the set
    it depends on has values chosen.
    "or_empty" offers it anyway when that set was emptied: a dimmer made a plain switch takes a
    plain switch's options. "from_size" and "to_size": the card's size is between them, each way.
    "retired": values still valid, and drawn where they are stored, but offered no more (another
    value now shows the same).
    "group": offered only for a card of 2 or more devices (a group of sensors: its value).
    "members": offered only for a card that shows several devices, its own or those of a Home
    Assistant group: a choice for each of them ("map": {entity: value}).
    "chosen": once another option is set, its value decides instead of the device (a cover drawn as
    a garage door takes a garage door's colours).
    "not_when": a bool option offered and on does what this one would. "only_when": this one is
    about what a bool option offered and on shows, or another option at one of the values named.
    "not_feature": left out when the device does it by itself (a scene held to run wherever it shows).
    "needs_icon": only while the card shows an icon of Home Assistant's, its own or its device's: a
    light's glow or cone, which a light fitting's picture does not have (a group of the panel's own
    has a picture, whatever icons its lights have). "with_icon": what this
    option stands at while the card has such an icon (a cover keeps its drawing in its window).
    "when_set": only while one of the options named is set, to an entity of the domains named.
    What is stored for an option left out stays
    stored: a device may only be away, and a setting is never lost for that.
    """
    card_spec = CARDS.get(card.get("card"), {})
    spec = card_spec.get("options", {})
    entities = card.get("entities", [])
    stored = dict(card.get("options") or {})
    alone = len(entities) == 1
    icon = bool(card.get("icon"))
    if icon:
        stored |= {key: opt["with_icon"] for key, opt in spec.items() if "with_icon" in opt}
    drawn_icon = icon or ("fixture" not in stored and alone and "own_icon" in features_of(entities[0]))
    size = _cells(card.get("size") or card_spec.get("default_size", "1x1"))

    def can(opt: dict) -> bool:
        feature = opt["requires"]
        if opt.get("any_device"):
            return any(feature in features_of(e) for e in entities)
        if opt.get("all_devices"):
            return bool(entities) and all(feature in features_of(e) for e in entities)
        return alone and feature in features_of(entities[0])

    def fit(opt: dict) -> list:
        needs = opt.get("value_requires", {})
        return [v for v in opt["values"] if v not in needs or not alone or needs[v] in features_of(entities[0])]

    out: dict = {}
    for key, opt in spec.items():
        if opt.get("required"):
            continue
        if opt.get("group") and len(entities) < 2:
            continue
        if opt.get("members") and alone and "group" not in features_of(entities[0]):
            continue
        if "not_feature" in opt and alone and opt["not_feature"] in features_of(entities[0]):
            continue
        if opt.get("needs_icon") and not drawn_icon:
            continue
        emptied = "or_empty" in opt and stored.get(opt["or_empty"]) == []
        set_to = [stored[other] in values for other, values in opt.get("chosen", {}).items() if other in stored]
        if set_to:
            if not all(set_to):
                continue
        elif "requires" in opt and not emptied and not can(opt):
            continue
        if "not_empty" in opt and stored.get(opt["not_empty"]) == []:
            continue
        if "when_set" in opt and not _is_set(opt["when_set"], stored):
            continue
        if "from_size" in opt and not all(a <= b <= c for a, b, c in zip(_cells(opt["from_size"]), size, _cells(opt["to_size"]))):
            continue
        if opt["type"] == "set":
            values = fit(opt)
            if values:
                out[key] = {"values": values}
        elif opt["type"] == "list":
            values = [v for v in (values_of(entities[0], opt["from"]) if alone else []) if v not in opt.get("without", ())]
            if len(values) > 1:
                out[key] = {"values": values}
        elif "of" in opt:
            values = fit(spec[opt["of"]])
            enabled = [v for v in stored.get(opt["of"], values) if v in values]
            if len(enabled) > 1:
                out[key] = {"values": values, "enabled": enabled}
        elif "values" in opt:
            out[key] = {"values": [v for v in opt["values"] if v not in opt.get("retired", ())]}
        else:
            out[key] = {}

    def showing(rule) -> bool:
        if isinstance(rule, dict):
            return all(other in out and stored.get(other, spec[other].get("default")) in values for other, values in rule.items())
        return bool(rule in out and stored.get(rule, spec[rule].get("default")))

    for key, opt in spec.items():
        if ("not_when" in opt and showing(opt["not_when"])) or ("only_when" in opt and not showing(opt["only_when"])):
            out.pop(key, None)
    return out


def _is_set(rule: dict, stored: dict) -> bool:
    values = [stored[key] for key in rule["options"] if stored.get(key)]
    return any("domains" not in rule or domain_of(str(v)) in rule["domains"] for v in values)


def _cells(size: str) -> tuple[int, int]:
    width, height = size.split("x")
    return int(width), int(height)


def _check_option(opt: dict, value) -> str | None:
    kind = opt["type"]
    if kind == "bool":
        return None if isinstance(value, bool) else "must be true or false"
    if kind == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            return "must be a whole number"
        if value < opt.get("min", value) or value > opt.get("max", value):
            return f"must be {opt.get('min')}..{opt.get('max')}"
        return None
    if kind == "enum":
        return None if value in opt["values"] else f"must be one of {', '.join(opt['values'])}"
    if kind == "string":
        if not isinstance(value, str):
            return "must be text"
        return None if re.fullmatch(opt.get("pattern", ".*"), value) else "has the wrong format"
    if kind == "set":
        # Some of the values, each once (none: e.g. a light card with no pad).
        if not isinstance(value, list) or len(set(map(str, value))) != len(value):
            return "must be a list of distinct values"
        bad = [v for v in value if v not in opt["values"]]
        return f"must be among {', '.join(opt['values'])}" if bad else None
    if kind == "list":
        # Of the values Home Assistant gave; the device may name others later, so any short words.
        if not isinstance(value, list) or len(value) > 40 or len(set(map(str, value))) != len(value):
            return "must be a list of distinct values"
        return None if all(isinstance(v, str) and 0 < len(v) <= 40 for v in value) else "must be a list of words"
    if kind == "map":
        # A choice for each device the card shows; one that left the card, or is away, keeps its own.
        if not isinstance(value, dict) or not 0 < len(value) <= MAP_MAX:
            return f"must be 1..{MAP_MAX} choices by entity id"
        bad = [e for e in value if not ENTITY.match(e) or domain_of(e) not in opt["domains"]]
        if bad:
            return f"must name {'/'.join(opt['domains'])} entities, not {bad[0]}"
        return None if all(isinstance(v, str) and v in opt["values"] for v in value.values()) else "names a value there is not"
    if kind == "entity":
        if not isinstance(value, str) or not ENTITY.match(value):
            return "must be an entity id"
        return None if domain_of(value) in opt["domains"] else f"must be a {'/'.join(opt['domains'])} entity"
    return f"unknown option type {kind}"
