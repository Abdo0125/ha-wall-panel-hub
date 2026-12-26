"""The project's own scenes (docs/scenes-plan.md): kept in the hub, like the groups made on a panel;
nothing is made in Home Assistant for them. A scene holds devices with the value each takes. To the
panels it is one more scene entity, "scene.dar_hub_<id>", so any app shows it and runs it; the hub runs it,
with one command for all the devices that take the same value.

What a scene may hold is decided here alone, and again as it runs: every cover, a garage or a gate too,
but not the relays that open a door (the intercom's, a garage card's), and a lock is only ever locked.
What it asks before it runs ("ask") goes to the panels as a feature; the PIN is the hub's to check
(PanelConnection.pin_refused).
"""

import asyncio
import logging
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

from . import looks
from .cards import KINDS, cards_of, domain_of, kind_of_card
from .catalog import OWN_SCENE, device_types, features, id_words
from .files import read_json, write_json

log = logging.getLogger(__name__)

FILE = "scenes.json"
PREFIX = "scene.dar_hub_"
ID = re.compile(r"[0-9a-f]{8}")
ICON = re.compile(r"mdi:[a-z0-9-]{1,60}")
MAX_SCENES = 100
MAX_DEVICES = 300
MAX_NAME = 40
DEFAULT_ICON = "mdi:palette-outline"

# A cover of one of these opens a way in: a new scene that opens one starts by asking first.
DOORS = ("garage", "gate", "door")
# Why a device is left out, as the pages say it.
OPENER, KIND = "opener", "kind"
# What a scene asks before it runs: nothing, a yes, or a PIN.
ASKS = NOTHING, CONFIRM, PIN = "none", "confirm", "pin"
# Why a scene's device did not follow.
MISSING, UNAVAILABLE, REFUSED, NO_ANSWER = "missing", "unavailable", "refused", "no_answer"

# The panel waits six seconds for a scene's answer: it is told by then, the rest goes on.
ANSWER_S = 4
TIMEOUT = aiohttp.ClientTimeout(total=15)
# Devices of a refused command tried by themselves, this many at once.
AT_ONCE = 10


class SceneInvalid(ValueError):
    """A scene that cannot be kept as it was sent; the message says why."""


class SceneFailed(Exception):
    """Home Assistant did none of it."""


def is_own(entity_id) -> bool:
    return isinstance(entity_id, str) and OWN_SCENE.fullmatch(entity_id) is not None


# ---- a device's value ----

def _in(value, low: float, high: float) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and low <= value <= high


def value_of(entity_id: str, state: str | None, attrs: dict, can: list[str]) -> dict | None:
    """What a scene would keep of the device as it is now; None when it cannot say (away). [can]: its
    features (catalog.features)."""
    if state in (None, "unavailable", "unknown"):
        return None

    def number(key: str) -> float | None:
        v = attrs.get(key)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    domain = domain_of(entity_id)
    if domain == "light":
        if state != "on":
            return {"on": False}
        value: dict = {"on": True}
        level, mode, hs = number("brightness"), attrs.get("color_mode"), attrs.get("hs_color")
        if "dimming" in can and level is not None:
            value["brightness"] = max(1, min(100, round(level / 255 * 100)))
        if mode == "color_temp" and number("color_temp_kelvin") is not None:
            value["kelvin"] = round(number("color_temp_kelvin"))
        elif mode in ("hs", "xy", "rgb", "rgbw", "rgbww") and isinstance(hs, (list, tuple)) and len(hs) == 2:
            value["hs"] = [round(hs[0], 1), round(hs[1], 1)]
        return value
    if domain in ("switch", "input_boolean"):
        return {"on": state == "on"}
    if domain == "fan":
        value = {"on": state == "on"}
        speed = number("percentage")
        if state == "on" and "speeds" in can and speed:
            value["percentage"] = round(speed)
        return value
    if domain == "cover":
        value = {}
        at, tilt = number("current_position"), number("current_tilt_position")
        if "tilt_only" not in can:
            if "position" in can and at is not None:
                value["position"] = round(at)
            else:
                value["open"] = state in ("open", "opening")
        if "tilt" in can and tilt is not None:
            value["tilt"] = round(tilt)
        return value or None
    if domain == "climate":
        value = {"mode": state}
        if state != "off":
            for key, attr in (("temperature", "temperature"), ("low", "target_temp_low"), ("high", "target_temp_high")):
                if number(attr) is not None:
                    value[key] = number(attr)
            if attrs.get("fan_mode"):
                value["fan"] = str(attrs["fan_mode"])
        return value
    if domain == "media_player":
        value = {"on": state in ("playing", "buffering", "on")}
        level = number("volume_level")
        if value["on"] and "volume" in can and level is not None:
            value["volume"] = round(level * 100)
        return value
    if domain == "lock":
        return {"locked": True}
    return None


# What a value holds, by the device's domain: each key with what it may be, a type or a range.
_PCT = (0, 100)
_FIELDS: dict[str, dict] = {
    "light": {"on": bool, "brightness": (1, 100), "kelvin": (1000, 12000), "hs": "hs"},
    "switch": {"on": bool},
    "input_boolean": {"on": bool},
    "fan": {"on": bool, "percentage": (1, 100)},
    "cover": {"open": bool, "position": _PCT, "tilt": _PCT},
    "climate": {"mode": str, "temperature": (-50, 150), "low": (-50, 150), "high": (-50, 150), "fan": str},
    "media_player": {"on": bool, "volume": _PCT},
    # Locked, and nothing else: no scene unlocks.
    "lock": {"locked": "locked"},
}
_REQUIRED = {"light": "on", "switch": "on", "input_boolean": "on", "fan": "on", "climate": "mode",
             "media_player": "on", "lock": "locked"}


def _fits(kind, v) -> bool:
    if kind is bool:
        return isinstance(v, bool)
    if kind is str:
        return isinstance(v, str) and 0 < len(v) <= 40
    if kind == "locked":
        return v is True
    if kind == "hs":
        return isinstance(v, (list, tuple)) and len(v) == 2 and _in(v[0], 0, 360) and _in(v[1], 0, 100)
    return kind is not None and _in(v, *kind)


def check_value(entity_id: str, value) -> dict:
    """[value] as it is kept, or SceneInvalid."""
    domain = domain_of(entity_id) if isinstance(entity_id, str) else ""
    known = _FIELDS.get(domain)
    if known is None:
        raise SceneInvalid(f"{entity_id} cannot be in a scene")
    if not isinstance(value, dict) or not value:
        raise SceneInvalid(f"{entity_id} has no value")
    for key, v in value.items():
        if not _fits(known.get(key), v):
            raise SceneInvalid(f"{entity_id}: {key} cannot be {v!r}")
    need = _REQUIRED.get(domain)
    if need and need not in value:
        raise SceneInvalid(f"{entity_id}: {need} is missing")
    if "kelvin" in value and "hs" in value:
        raise SceneInvalid(f"{entity_id}: a colour or a white, not both")
    return dict(value)


def _commands(entity_id: str, value: dict, can: list[str]) -> list[tuple[int, str, dict]]:
    """(step, service, data) for one device: what must follow another command goes a step later."""
    domain = domain_of(entity_id)
    if domain == "light" and value["on"]:
        data = {}
        if "brightness" in value:
            data["brightness_pct"] = value["brightness"]
        if "kelvin" in value:
            data["color_temp_kelvin"] = value["kelvin"]
        if "hs" in value:
            data["hs_color"] = value["hs"]
        return [(0, "turn_on", data)]
    if domain == "fan" and value["on"] and "percentage" in value:
        return [(0, "turn_on", {"percentage": value["percentage"]})]
    if domain in ("light", "fan", "switch", "input_boolean"):
        return [(0, "turn_on" if value["on"] else "turn_off", {})]
    if domain == "cover":
        out = []
        at = value.get("position", None if "open" not in value else 100 if value["open"] else 0)
        # The ends by their own commands: every cover has them.
        if at is not None:
            out.append((0, "open_cover", {}) if at == 100 else (0, "close_cover", {}) if at == 0
                       else (0, "set_cover_position", {"position": at}))
        if "tilt" in value:
            out.append((1, "set_cover_tilt_position", {"tilt_position": value["tilt"]}))
        return out
    if domain == "climate":
        out = [(0, "set_hvac_mode", {"hvac_mode": value["mode"]})]
        if value["mode"] != "off":
            if "low" in value and "high" in value:
                out.append((1, "set_temperature", {"target_temp_low": value["low"], "target_temp_high": value["high"]}))
            elif "temperature" in value:
                out.append((1, "set_temperature", {"temperature": value["temperature"]}))
            if "fan" in value:
                out.append((2, "set_fan_mode", {"fan_mode": value["fan"]}))
        return out
    if domain == "media_player":
        if not value["on"]:
            return [(0, "turn_off" if "power" in can else "media_pause", {})]
        out = [(0, "media_play" if "play_pause" in can else "turn_on", {})]
        if "volume" in value:
            out.append((1, "volume_set", {"volume_level": value["volume"] / 100}))
        return out
    return [(0, "lock", {})] if domain == "lock" else []


def calls(devices: dict[str, dict], features_of=lambda e: []) -> list[list[tuple[str, str, dict, list[str]]]]:
    """The scene as commands, step by step: in each, one (domain, service, data, devices) for all
    those that take the same."""
    steps: dict[int, dict] = {}
    for eid, value in devices.items():
        for step, service, data in _commands(eid, value, features_of(eid)):
            key = (domain_of(eid), service, repr(sorted(data.items())))
            steps.setdefault(step, {}).setdefault(key, (data, []))[1].append(eid)
    return [[(domain, service, data, ids) for (domain, service, _), (data, ids) in steps[s].items()] for s in sorted(steps)]


# ---- what a scene may not hold ----

def openers(store, intercom) -> set[str]:
    """The devices that open a door: the intercom's, and those the panels' garage cards press."""
    found = {x["open"]["entity"] for _, x in (intercom.devices() if intercom is not None else ())
             if (x.get("open") or {}).get("entity")}
    for pid in store.panels:
        for layout in (store.get_layout(pid), (store.get_draft(pid) or {}).get("layout")):
            for card in cards_of(layout or {}):
                if kind_of_card(card.get("card", "")) == "custom":
                    found |= {v for k, v in (card.get("options") or {}).items() if k.endswith("_entity") and isinstance(v, str)}
    return found


def left_out(entity_id: str, opening: set[str]) -> str | None:
    """Why this device goes in no scene, or None. A lock may: it is only ever locked."""
    domain = domain_of(entity_id)
    if domain not in _FIELDS:
        return KIND
    if domain == "lock":
        return None
    return OPENER if entity_id in opening else None


def why_not(entity_id: str, entities: dict[str, dict], opening: set[str], inside: tuple = ()) -> str | None:
    """[left_out] of a device, and of a Home Assistant group's own devices: a group with the door's
    relay in it opens it too."""
    e = entities.get(entity_id) or {}
    why = left_out(entity_id, opening)
    if why or domain_of(entity_id) == "lock":
        return why
    listed = (e.get("attributes") or {}).get("entity_id")
    for m in listed if isinstance(listed, list) else ():
        if isinstance(m, str) and m != entity_id and m not in inside:
            if why_not(m, entities, opening, (*inside, entity_id)) == OPENER:
                return OPENER
    return None


# ---- the scenes ----

class Scenes:
    """The scenes kept, what the panels are told of them, and running them."""

    def __init__(self, data_dir: Path, store, session=None, ha_http=lambda: "", ha_auth=dict):
        self.file = data_dir / FILE
        self.store = store
        self.session, self.ha_http, self.ha_auth = session, ha_http, ha_auth
        # The intercom and HA's catalog (catalog.CatalogCache), once they are there.
        self.intercom = lambda: None
        self.catalog = lambda: None
        # Told what changed, as a subscribe_entities event, for the panels that follow it.
        self.on_event = None
        # Told when a scene's look changed: it is in the project's device list, as any device's (looks.py).
        self.on_looks = None
        self.running: dict[str, asyncio.Task] = {}
        self.load()

    def load(self) -> None:
        self.scenes: dict[str, dict] = {}
        for s in (read_json(self.file) or {}).get("scenes") or []:
            try:
                self.scenes[s["id"]] = {**checked(s), "id": s["id"], "ran": s.get("ran"), "missed": dict(s.get("missed") or {}),
                                        "names": {str(k): str(n) for k, n in (s.get("names") or {}).items()}}
            except (SceneInvalid, KeyError, TypeError, ValueError) as e:
                log.warning("a scene was not read: %s", e)

    def _write(self) -> None:
        write_json(self.file, {"scenes": list(self.scenes.values())})

    def by_entity(self, entity_id: str) -> dict | None:
        return self.scenes.get(entity_id[len(PREFIX):]) if is_own(entity_id) else None

    def by_id(self, sid) -> dict | None:
        """The scene and its "entity_id", or None."""
        s = self.scenes.get(sid) if isinstance(sid, str) else None
        return s and {**s, "entity_id": PREFIX + sid}

    # -- as Home Assistant would tell them --

    @staticmethod
    def _attrs(s: dict) -> dict:
        attrs = {"friendly_name": s["name"], "icon": s["icon"]}
        if s["hold"]:
            attrs["hold"] = True
        if s["ask"] != NOTHING:
            attrs["ask"] = s["ask"]
        if s["missed"]:
            attrs["missed"] = len(s["missed"])
        return attrs

    def states(self, wanted) -> list[dict]:
        """Those of [wanted] as get_states has them."""
        return [{"entity_id": e, "state": s["ran"] or "unknown", "attributes": self._attrs(s)}
                for e in sorted(wanted) if (s := self.by_entity(e)) is not None]

    def added(self, wanted) -> dict:
        """Those of [wanted] as subscribe_entities adds them."""
        return {s["entity_id"]: {"s": s["state"], "a": s["attributes"]} for s in self.states(wanted)}

    def in_catalog(self, catalog: dict) -> dict:
        """[catalog] with the project's scenes among HA's: in a room when all their devices are in it."""
        if not self.scenes:
            return catalog
        area = {e["entity_id"]: e.get("area_id") for e in catalog["entities"]}
        own = []
        for sid, s in self.scenes.items():
            rooms = {area.get(e) for e in s["devices"]}
            eid, attrs = PREFIX + sid, self._attrs(s)
            own.append({
                "entity_id": eid, "name": s["name"], "area_id": rooms.pop() if len(rooms) == 1 else None,
                "type": "scene", "controllable": KINDS["scene"]["controllable"], "state": s["ran"] or "unknown",
                "device_class": None, "unit": None, "icon": s["icon"], "features": features(eid, attrs), "attributes": attrs,
            })
        return {**catalog, "entities": sorted(catalog["entities"] + own, key=lambda e: (e["name"].lower(), e["entity_id"])),
                "known": sorted([*catalog.get("known", []), *(e["entity_id"] for e in own)])}

    # -- for the pages --

    async def _entities(self, refresh: bool = False) -> dict[str, dict]:
        """HA's devices by id; empty when HA cannot say."""
        cache = self.catalog()
        if cache is None:
            return {}
        try:
            cat = await cache.get(refresh=refresh)
        except Exception as e:  # HA restarting...
            log.info("scenes: no devices from Home Assistant: %s", e)
            return {}
        return {e["entity_id"]: e for e in cat["entities"]}

    def _guard(self, entities: dict[str, dict]):
        """Why a device goes in no scene, or None, by [entities]."""
        opening = openers(self.store, self.intercom())
        return lambda eid: why_not(eid, entities, opening)

    def _look(self, sid: str) -> dict:
        return looks.look_in((self.store.get_site().get("devices") or {}).get(PREFIX + sid))

    def _wear(self, sid: str, look: dict | None) -> bool:
        """[look] as the scene's in the project's device list; None: its icon alone. Whether it changed."""
        site = self.store.get_site()
        before = site.get("devices") or {}
        after = looks.put(before, {PREFIX + sid: look})
        if after != before:
            self.store.save_site({**site, "devices": after})
        return after != before

    def panels_with(self, entity_id: str) -> list[str]:
        """The panels that show it, by id."""
        return [pid for pid in self.store.panels
                if any(entity_id in c.get("entities", []) for c in cards_of(self.store.get_layout(pid) or {}))]

    async def view(self) -> list[dict]:
        """Every scene with its devices, their rooms and what is wrong with them now."""
        entities = await self._entities()
        guard = self._guard(entities)

        def wrong(eid: str) -> str | None:
            e = entities.get(eid)
            if e is None:
                return MISSING
            return guard(eid) or (UNAVAILABLE if e.get("state") == "unavailable" else None)

        out = []
        for sid, s in self.scenes.items():
            devices = []
            for eid, value in s["devices"].items():
                e = entities.get(eid) or {}
                why = wrong(eid) if entities else None
                devices.append({"entity_id": eid, "name": e.get("name") or s.get("names", {}).get(eid) or id_words(eid), "area_id": e.get("area_id"),
                                "value": value, **({"problem": why} if why else {})})
            # As its cards show it, chosen here or in a card's settings.
            look = self._look(sid)
            out.append({"id": sid, "entity_id": PREFIX + sid, "name": s["name"], "icon": look.get("icon") or s["icon"],
                        "picture": look.get("picture"), "hold": s["hold"], "ask": s["ask"],
                        "ran": s["ran"], "missed": s["missed"], "devices": devices, "panels": self.panels_with(PREFIX + sid)})
        return sorted(out, key=lambda s: s["name"].lower())

    async def devices(self) -> dict:
        """What a scene may keep, each with its value now (none for one that is away), and what is left
        out because it opens a door. "door": a garage, a gate or a door among the covers. Read from HA as asked: a scene keeps what is so now."""
        entities = await self._entities(refresh=True)
        if not entities:
            raise SceneFailed("no Home Assistant connection")
        guard, types = self._guard(entities), device_types(self.store.get_site())
        found, out = [], []
        for eid, e in entities.items():
            why = guard(eid)
            if why == KIND:
                continue
            row = {"entity_id": eid, "name": e["name"], "area_id": e.get("area_id")}
            if why:
                out.append({**row, "why": why})
                continue
            attrs, can = e.get("attributes") or {}, e.get("features") or []
            row |= {"features": can, "value": value_of(eid, e.get("state"), attrs, can)}
            if domain_of(eid) == "cover" and (types.get(eid) or e.get("device_class")) in DOORS:
                row["door"] = True
            if domain_of(eid) == "climate":
                row |= {"modes": [str(m) for m in attrs.get("hvac_modes") or []], "min": attrs.get("min_temp", 7),
                        "max": attrs.get("max_temp", 35), "step": attrs.get("target_temp_step") or 0.5}
            found.append(row)
        return {"devices": found, "left_out": out, "most": MAX_DEVICES, "asks": list(ASKS), "pictures": True}

    async def save(self, given: dict) -> dict:
        """A new scene (no "id"), or another in the place of the one with it. Raises SceneInvalid."""
        scene = checked(given)
        sid = given.get("id")
        entities = await self._entities()
        guard = self._guard(entities)
        # Read after the wait for HA: one deleted meanwhile stays deleted.
        old = self.scenes.get(sid) if sid is not None else None
        if sid is not None and old is None:
            raise SceneInvalid("this scene was deleted")
        if old is None and len(self.scenes) >= MAX_SCENES:
            raise SceneInvalid(f"at most {MAX_SCENES} scenes")
        for eid in scene["devices"]:
            # One that is away, or opens a door since, stays as it was: the hub skips it as the scene runs.
            if old and eid in old["devices"]:
                continue
            if guard(eid):
                raise SceneInvalid(f"{eid} opens a door: it cannot be in a scene")
            if entities and eid not in entities:
                raise SceneInvalid(f"{eid} is not in this Home Assistant")
        # An app from before "ask" says nothing of it: the scene goes on asking what it asked.
        if old and "ask" not in given:
            scene["ask"] = old["ask"]
        picture = given.get("picture")
        if picture:
            try:
                looks.check(PREFIX + "0" * 8, {"picture": picture})
            except looks.Unknown as e:
                raise SceneInvalid("no such picture") from e
        # What it shows is what was chosen last. An app from before the pictures says nothing of them: the
        # look stays unless another icon was chosen there.
        same = old is not None and "picture" not in given and scene["icon"] in (old["icon"], self._look(sid).get("icon"))
        sid = sid or secrets.token_hex(4)
        missed = {k: v for k, v in (old or {}).get("missed", {}).items() if k in scene["devices"]}
        # What they are called, for one Home Assistant no longer has.
        known = (old or {}).get("names", {})
        names = {e: n for e in scene["devices"] if (n := (entities.get(e) or {}).get("name") or known.get(e))}
        self.scenes[sid] = {**scene, "id": sid, "ran": (old or {}).get("ran"), "missed": missed, "names": names}
        self._write()
        log.info("scene %s saved: %s devices", sid, len(scene["devices"]))
        worn = not same and self._wear(sid, {"picture": picture} if picture else None)
        await self._tell(sid)
        if worn and self.on_looks:
            await self.on_looks()
        return {"id": sid, "entity_id": PREFIX + sid}

    async def delete(self, sid: str) -> list[str]:
        """Gone from the project and from every panel's cards. Returns the panels whose layout changed."""
        if self.scenes.pop(sid, None) is None:
            raise SceneInvalid("this scene was deleted")
        self._write()
        changed = self.store.drop_entity(PREFIX + sid)
        self._wear(sid, None)
        log.info("scene %s deleted, its cards from %s panels", sid, len(changed))
        if self.on_event:
            await self.on_event({"r": [PREFIX + sid]})
        return changed

    async def _tell(self, sid: str) -> None:
        if self.on_event:
            await self.on_event({"a": self.added([PREFIX + sid])})

    # -- running --

    async def run(self, sid: str) -> None:
        """Runs it. Back once Home Assistant has taken every command, or in ANSWER_S with the rest going
        on. Raises SceneFailed when it did nothing of it. Asked again while it runs: the same run."""
        if sid not in self.scenes:
            raise SceneFailed("this scene was deleted")
        task = self.running.get(sid)
        if task is None:
            at = datetime.now(timezone.utc).isoformat()
            task = self.running[sid] = asyncio.create_task(self._run(sid, self.scenes[sid]["devices"], at))
            task.add_done_callback(lambda t: self._over(sid, t))
            done, _ = await asyncio.wait({task}, timeout=ANSWER_S)
            if not done:
                # Many devices, or a slow one: the panels are told now, and what missed it once it is known.
                await self._ran(sid, at, {})
        else:
            done, _ = await asyncio.wait({task}, timeout=ANSWER_S)
        if done:
            task.result()

    def _over(self, sid: str, task: asyncio.Task) -> None:
        if self.running.get(sid) is task:
            del self.running[sid]
        if not task.cancelled() and task.exception() is not None:
            log.warning("scene %s: %s", sid, task.exception())

    async def _run(self, sid: str, given: dict[str, dict], at: str) -> None:
        devices = dict(given)
        # As last read: a scene does not wait for the whole home to be read again.
        last = {e["entity_id"]: e for e in ((getattr(self.catalog(), "value", None) or {}).get("entities") or [])}
        last = last or await self._entities()
        guard = self._guard(last)
        missed: dict[str, str] = {}
        for eid in list(devices):
            why = guard(eid)
            if why:
                log.warning("scene %s: %s opens a door, left as it is", sid, eid)
            elif domain_of(eid) == "cover" and eid not in last:
                # Not known to have no door's relay in it: nothing is sent to it.
                why = MISSING
            if why:
                missed[eid] = why
                del devices[eid]
        for step in calls(devices, lambda e: (last.get(e) or {}).get("features") or []):
            for refused in await asyncio.gather(*(self._send(*c) for c in step)):
                missed |= refused
        after = await self._states()
        for eid, value in devices.items() if after is not None else ():
            state, attrs = after.get(eid, (None, {}))
            if state is None:
                missed[eid] = MISSING
            elif state == "unavailable":
                missed[eid] = UNAVAILABLE
            elif eid in missed and value_of(eid, state, attrs, (last.get(eid) or {}).get("features") or []) == value:
                # It refused what it already does (a silent speaker told to pause).
                del missed[eid]
        nothing = all(e in missed for e in given)
        if missed:
            log.warning("scene %s: %s of its devices did not follow: %s", sid, len(missed),
                        ", ".join(f"{e} ({why})" for e, why in sorted(missed.items())[:10]))
        if nothing and (self.scenes.get(sid) or {}).get("ran") != at:
            raise SceneFailed("Home Assistant did nothing of this scene")
        await self._ran(sid, at, missed)

    async def _ran(self, sid: str, at: str, missed: dict[str, str]) -> None:
        scene = self.scenes.get(sid)
        if scene is None:
            return
        self.scenes[sid] = {**scene, "ran": at, "missed": {e: why for e, why in missed.items() if e in scene["devices"]}}
        self._write()
        await self._tell(sid)

    async def _send(self, domain: str, service: str, data: dict, ids: list[str]) -> dict[str, str]:
        """One command for [ids]; refused, each by itself. Those that did not take it, with why."""
        status = await self._post(domain, service, {**data, "entity_id": ids})
        if status is None:
            return dict.fromkeys(ids, NO_ANSWER)
        if status < 300:
            return {}
        if len(ids) == 1 or status in (401, 403):
            return dict.fromkeys(ids, REFUSED)
        gate = asyncio.Semaphore(AT_ONCE)

        async def alone(eid: str) -> dict[str, str]:
            async with gate:
                answer = await self._post(domain, service, {**data, "entity_id": [eid]})
            return {} if answer is not None and answer < 300 else {eid: NO_ANSWER if answer is None else REFUSED}

        log.info("scene: %s.%s refused for %s devices together, sent one by one", domain, service, len(ids))
        return {e: why for part in await asyncio.gather(*(alone(e) for e in ids)) for e, why in part.items()}

    async def _post(self, domain: str, service: str, body: dict) -> int | None:
        """Home Assistant's answer; None when there was none."""
        try:
            async with self.session.post(f"{self.ha_http()}/api/services/{domain}/{service}", headers=self.ha_auth(),
                                         json=body, timeout=TIMEOUT) as resp:
                return resp.status
        except (aiohttp.ClientError, TimeoutError) as e:
            log.warning("scene: no answer to %s.%s: %s", domain, service, e or type(e).__name__)
            return None

    async def _states(self) -> dict[str, tuple[str, dict]] | None:
        """Every device's state and attributes now; None when Home Assistant does not say."""
        try:
            async with self.session.get(f"{self.ha_http()}/api/states", headers=self.ha_auth(), timeout=TIMEOUT) as resp:
                if resp.status == 200:
                    return {s["entity_id"]: (str(s.get("state")), s.get("attributes") or {}) for s in await resp.json()}
                log.info("scene: the devices were not read after it: %s", resp.status)
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as e:
            log.info("scene: the devices were not read after it: %s", e or type(e).__name__)
        return None

    async def close(self) -> None:
        """The hub stops: what is being sent goes out first."""
        if self.running:
            await asyncio.wait(list(self.running.values()), timeout=5)


def checked(given) -> dict:
    """A scene as it is kept: its name, its icon, whether it is held to run, what it asks first, its devices."""
    if not isinstance(given, dict):
        raise SceneInvalid("not a scene")
    name = given.get("name")
    name = " ".join(name.split())[:MAX_NAME] if isinstance(name, str) else ""
    if not name:
        raise SceneInvalid("a scene needs a name")
    icon = given.get("icon") or DEFAULT_ICON
    if not isinstance(icon, str) or not ICON.fullmatch(icon):
        raise SceneInvalid("not an icon")
    devices = given.get("devices")
    if not isinstance(devices, dict) or not devices:
        raise SceneInvalid("a scene needs a device")
    if len(devices) > MAX_DEVICES:
        raise SceneInvalid(f"at most {MAX_DEVICES} devices")
    ask = given.get("ask", NOTHING)
    if ask not in ASKS:
        raise SceneInvalid(f"a scene asks one of {', '.join(ASKS)}")
    return {"name": name, "icon": icon, "hold": given.get("hold") is True, "ask": ask,
            "devices": {e: check_value(e, v) for e, v in devices.items()}}


def check(doc) -> None:
    """scenes.json in a backup."""
    if not isinstance(doc, dict) or not isinstance(doc.get("scenes", []), list):
        raise SceneInvalid("scenes.json is not a list of scenes")
    for s in doc.get("scenes", []):
        if not isinstance(s, dict) or not ID.fullmatch(str(s.get("id"))):
            raise SceneInvalid("scenes.json has a scene with no id")
        checked(s)
