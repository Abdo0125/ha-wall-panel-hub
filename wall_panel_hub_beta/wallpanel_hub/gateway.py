"""WebSocket gateway between panels and Home Assistant.

A panel speaks the normal HA WebSocket API to the hub, authenticated with its own key.
The hub opens its own connection to HA and forwards only what the panel may do:

- commands only on entities in the panel's layout and the devices of the Home Assistant groups of
  lights or covers in it, with the entity's own domain;
- state subscriptions limited to those entities, and the project's sources, read only;
- the states of those entities (get_states), and HA's rooms and devices (wallpanel/catalog/get) for a
  role that may add some;
- wallpanel/* commands (layout, configuration, card registry), answered by the hub itself;
- the pictures of its cameras (wallpanel/camera/*), fetched from HA's HTTP API by the hub;
- its speaker (wallpanel/speaker/*): its state for HA's integration, HA's commands to it.
- the intercom (wallpanel/intercom/*): its SIP to Asterisk (intercom.py), carried here.
- the project's own scenes (wallpanel/scenes/*, scenes.py): to a panel they are scenes among Home
  Assistant's, which the hub adds to the states and runs itself. Home Assistant never hears of them.

Layouts are stored in the current format (migrate.SCHEMA). A panel names the format its app
reads with "schema" in wallpanel/layout/subscribe or /get. An app older than migrate.OLDEST gets
app_too_old for its layout, and auth_ok tells every panel the hub's version and the formats it
serves (docs/audit-10-compat.md).

What a device can do is the hub's to say (catalog.features): it goes with each state to the panels,
and what a card's settings offer comes from cards.offered_options.

A device's look is the project's (looks.py), in the configuration. An app that knows it says "looks" in
wallpanel/layout/subscribe, and sends those chosen beside the layout it saves; an older one gets and
sends them on the cards.
"""

import asyncio
import base64
import ipaddress
import json
import logging
import re
import time

import aiohttp
from aiohttp import WSMsgType, web

from .airplay import AirPlayInvalid
from . import packages, place3d_set
from .packages import ABI as APK_ABI
from .app_updates import AppUpdates
from .intercom import DOMAIN, IntercomInvalid, cameras_of, networks
from .looks import dress, undress
from . import relay as sound
from . import device_setup, door_open
from .door_open import OpenFailed
from .door_video import hidden, is_door_video
from .access import EditRefused, role_caps
from .cards import REGISTRY, cards_of, kind_of_card, offered_options
from .custom_card import CustomCards
from .scenes import SceneFailed, SceneInvalid, Scenes, is_own
from .catalog import GROUP_DOMAINS, DeviceFeatures, device_types, features_of, group_members, values_of, with_types
from . import panel_settings, project_settings
from .config import ConfigInvalid
from .pins import PinInvalid
from .settings import HA_MAX_MESSAGE, VERSION
from .migrate import OLDEST, SCHEMA, for_app
from .store import LayoutConflict, LayoutInvalid, Store, layout_entities, layout_summary

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+")
PROVIDER = re.compile(PACKAGE.pattern + r"/[A-Za-z0-9_.$]+")
log = logging.getLogger(__name__)

READ_ONLY = {
    "get_states",
    "get_config",
    "ping",
    "unsubscribe_events",
}

# Services of another domain a panel may call on its own entities: asking HA to read
# the device again changes nothing.
READS = {("homeassistant", "update_entity")}

# A camera's video from HA, for the panel's own cameras: its HLS address (camera/stream)
# and a WebRTC session through HA's go2rtc (offer, candidates, ICE servers).
CAMERA_VIDEO = {"camera/stream", "camera/webrtc/offer", "camera/webrtc/candidate", "camera/webrtc/get_client_config"}

# The services a panel may call, by its device's type: what its cards do, nothing that writes
# files (camera.snapshot) or changes HA. A call that names other devices in its data (join) names
# the panel's own only (NAMED).
_ONOFF = {"turn_on", "turn_off", "toggle"}
SERVICES = {
    "light": _ONOFF,
    "switch": _ONOFF,
    "input_boolean": _ONOFF,
    "automation": _ONOFF,
    "fan": _ONOFF | {"set_percentage", "set_preset_mode", "oscillate", "set_direction"},
    "cover": {"open_cover", "close_cover", "stop_cover", "toggle", "set_cover_position", "open_cover_tilt",
              "close_cover_tilt", "stop_cover_tilt", "toggle_cover_tilt", "set_cover_tilt_position"},
    "climate": _ONOFF | {"set_temperature", "set_hvac_mode", "set_fan_mode", "set_swing_mode", "set_preset_mode",
                         "set_humidity"},
    "lock": {"lock", "unlock", "open"},
    # A player's buttons and volume, and playing with other speakers; nothing that plays a file.
    "media_player": _ONOFF | {"media_play_pause", "media_play", "media_pause", "media_next_track",
                              "media_previous_track", "volume_set", "volume_mute", "join", "unjoin"},
    "scene": {"turn_on"},
    "script": _ONOFF,
    "button": {"press"},
    "input_button": {"press"},
}

# Data that names devices besides the target: each must be the panel's own too, of the same kind.
NAMED = {("media_player", "join"): "group_members"}

# What never waits for a PIN (pin_refused): a stop, whatever moves or runs.
STOPS = {("cover", "stop_cover"), ("cover", "stop_cover_tilt"), ("script", "turn_off")}
# Cards that run something: the PIN each time. Another card's devices stay open so long after a command.
RUNS = ("scene", "script", "button")
PIN_OPEN_S = 60
# The command follows its PIN at once: the panel sends it again by itself.
PIN_ONCE_S = 15

# Commands that wait on HA, a camera or a door. Each runs on its own, up to MAX_SLOW at once, so the
# panel's taps, its SIP and its call's sound go on meanwhile; everything else is answered in order.
SLOW = {
    "camera/webrtc/offer",
    "wallpanel/camera/snapshot",
    "wallpanel/media/art",
    "wallpanel/area/picture",
    "wallpanel/catalog/get",
    "wallpanel/card/options",
    "wallpanel/card/run",
    "wallpanel/panel/get",
    "wallpanel/project/get",
    "wallpanel/intercom/subscribe",
    "wallpanel/intercom/open",
    "wallpanel/intercom/devices",
    "wallpanel/intercom/device/save",
    "wallpanel/intercom/device/remove",
    "wallpanel/intercom/device/check",
    "wallpanel/scenes/get",
    "wallpanel/scenes/devices",
    "wallpanel/scenes/save",
    "wallpanel/scenes/delete",
    "wallpanel/scenes/run",
}
MAX_SLOW = 8
# The app's kind on a screen of 600 dp and more: the panels that show the 3D place.
LARGE = "android_11"

# Targets that would reach entities beyond the ones listed.
WIDE_TARGETS = ("area_id", "device_id", "floor_id", "label_id")


def _ids(value) -> list[str]:
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def only_allowed(event: dict, allowed: set[str]) -> dict | None:
    """A subscribe_entities event cut to [allowed]: a subscription made before the panel's
    layout lost a device sends nothing more of it. None when nothing is left; whole states are
    answered even then, a subscription's first event says it is in place."""
    out = {}
    for key in ("a", "c"):
        if isinstance(event.get(key), dict):
            kept = {e: v for e, v in event[key].items() if e in allowed}
            if kept:
                out[key] = kept
    if isinstance(event.get("r"), list):
        kept = [e for e in event["r"] if e in allowed]
        if kept:
            out["r"] = kept
    if not out and event.get("a"):
        return {"a": {}}
    if not out and any(event.get(k) for k in ("c", "r")):
        return None
    return out


def check_command(msg: dict, allowed: set[str], readable: set[str] | None = None,
                  members: tuple[str, ...] = ()) -> tuple[dict | None, str | None]:
    """Returns (message to forward, None) or (None, reason it is refused). [readable]: the devices
    whose states the panel may follow, [allowed] and the project's sources; commands go to [allowed]
    only. [members]: the kinds of device a Home Assistant group of which the panel may have. Those
    asked for are followed before the hub knows their group, whose state comes in the same event:
    what goes to the panel is cut to [readable] then (only_allowed)."""
    kind = msg.get("type")
    readable = allowed if readable is None else readable

    if kind in READ_ONLY:
        return msg, None

    if kind == "subscribe_entities":
        wanted = _ids(msg.get("entity_ids")) or sorted(readable)
        # An empty list means "everything" to HA: never forward it.
        if not any(e in readable for e in wanted):
            return None, "empty"
        ids = [e for e in wanted if e in readable or e.split(".", 1)[0] in members]
        return {**msg, "entity_ids": ids}, None

    if kind in CAMERA_VIDEO:
        eid = msg.get("entity_id")
        if not (isinstance(eid, str) and eid.startswith("camera.") and eid in allowed):
            return None, "not a camera of this panel"
        # HLS only: the panel plays nothing else, and other formats would open other paths.
        return ({**msg, "format": "hls"} if kind == "camera/stream" else msg), None

    if kind == "call_service":
        target = msg.get("target") or {}
        data = msg.get("service_data") or {}
        if any(k in target or k in data for k in WIDE_TARGETS):
            return None, "only entity_id targets are allowed"
        ids = _ids(target.get("entity_id")) + _ids(data.get("entity_id"))
        if not ids:
            return None, "a target entity is required"
        for e in ids:
            if e not in allowed:
                return None, f"{e} is not on this panel"
            if (msg.get("domain"), msg.get("service")) in READS:
                continue
            if e.split(".", 1)[0] != msg.get("domain"):
                return None, f"{msg.get('domain')}.{msg.get('service')} cannot target {e}"
            if msg.get("service") not in SERVICES.get(msg.get("domain"), ()):
                return None, f"{msg.get('domain')}.{msg.get('service')} is not allowed for panels"
        named = NAMED.get((msg.get("domain"), msg.get("service")))
        if named:
            others = data.get(named)
            if not isinstance(others, list) or not others:
                return None, f"{named} is required"
            for e in others:
                if not (isinstance(e, str) and e in allowed and e.startswith(f"{msg.get('domain')}.")):
                    return None, f"{e} is not on this panel"
        return msg, None

    return None, f"{kind} is not allowed for panels"


class PanelConnection:
    def __init__(self, gateway: "Gateway", panel_id: str, ws: web.WebSocketResponse):
        self.gateway = gateway
        self.panel_id = panel_id
        # Connected through HA's address, not the home network's.
        self.via_ha = False
        self.address: str | None = None  # its own there
        self.ws = ws
        self.layout_subs: set[int] = set()
        self.config_subs: set[int] = set()
        # wallpanel/app/subscribe: the hub's offer of an app update (app_updates.py).
        self.app_subs: set[int] = set()
        # wallpanel/packages/subscribe: the other apps it should have (packages.py).
        self.package_subs: set[int] = set()
        # wallpanel/place3d/subscribe: the 3D place's file (place3d.py).
        self.place_subs: set[int] = set()
        # Layout format the panel's app reads, until it says.
        self.schema = SCHEMA
        # Its app takes a device's look from the configuration (looks.py); an older one gets it on the cards.
        self.looks = False
        # Its app reads a format older than this hub serves: no layout for it, only app_too_old.
        self.too_old = False
        # What each of its devices can do, added to the states going to it.
        self.features = DeviceFeatures(self.device_types)
        # The devices of each Home Assistant group it follows, as the groups' states say (learn).
        self.groups: dict[str, set[str]] = {}
        # Its subscribe_entities, for a change that does not come from HA.
        self.entity_subs: set = set()
        # Those whose first event, the whole states, has not come: the project's scenes go with it.
        self.first_event: set = set()
        # Those of the project's scenes alone: Home Assistant knows nothing of them.
        self.own_subs: set = set()
        self._types: tuple[int, dict] | None = None
        # Live cameras the panel watches, by the id of its wallpanel/camera/stream.
        self.streams: dict[int, asyncio.Task] = {}
        # The doors' own videos it watches by WebRTC (door_video.py): go2rtc's signalling, by the id of
        # its camera/webrtc/offer.
        self.videos: dict[int, aiohttp.ClientWebSocketResponse] = {}
        # Its SLOW commands running now.
        self.slow: set[asyncio.Task] = set()
        # wallpanel/speaker/subscribe: HA's commands to the panel's speaker go there.
        self.speaker_subs: set[int] = set()
        # wallpanel/intercom/subscribe: the panel's SIP WebSocket to Asterisk, by subscription.
        self.tunnels: dict[int, aiohttp.ClientWebSocketResponse] = {}
        # Subscriptions whose calls' sound comes through the hub (relay.py), and those calls by Call-ID.
        self.relayed: set[int] = set()
        self.relays: dict[str, sound.Relay] = {}
        self.frames: asyncio.Queue | None = None
        self.frames_task: asyncio.Task | None = None
        # [allowed] as last read, and what it was read from.
        self._allowed: tuple[tuple, set[str]] | None = None
        self._readable: tuple[tuple, set[str]] | None = None
        self._controlled: tuple[tuple, set[str]] | None = None
        # What a PIN opened here, by its key (pin_keys), and until when.
        self.opened: dict[str, float] = {}
        self._pin_cards: tuple[int, list[tuple[str, bool, set[str]]]] | None = None

    @property
    def allowed(self) -> set[str]:
        """The panel's devices: its layout's, and its doors' cameras. Read from the files again only
        after something was saved (each HA event and camera picture asks)."""
        ic = getattr(self.gateway, "intercom", None)
        read = (self.gateway.store.generation, id(ic), getattr(ic, "generation", None))
        if self._allowed is None or self._allowed[0] != read:
            self._allowed = read, layout_entities(self.gateway.store.get_layout(self.panel_id)) | self.door_cameras()
        return self._allowed[1]

    @property
    def readable(self) -> set[str]:
        """The devices whose states the panel follows: those it controls, and the project's sources
        (weather, outdoor temperature, power) for its top bar and screensaver, read only."""
        store = self.gateway.store
        read = store.generation, self.controlled
        if self._readable is None or self._readable[0] != read:
            sources = {v for v in (store.effective_config(self.panel_id).get("sources") or {}).values() if isinstance(v, str)}
            self._readable = read, self.controlled | sources
        return self._readable[1]

    @property
    def controlled(self) -> set[str]:
        """The devices the panel commands: its own ([allowed]), and those of the Home Assistant groups
        of lights, covers or speakers among them, which the group's card shows one by one. Only while the group
        is on the panel; a group inside a group is one device of it. Nothing else opens with it: what
        an edit or a camera may name stays [allowed]. With them, the lights of the 3D place."""
        allowed, place = self.allowed, self.place_lights()
        read = allowed, self.groups, place
        if self._controlled is None or self._controlled[0] != read:
            own = allowed | place
            self._controlled = read, own.union(*(m for g, m in self.groups.items() if g in own))
        return self._controlled[1]

    def place_lights(self) -> frozenset[str]:
        """The lights the installer linked in the 3D place, once it is real: every large panel shows it."""
        place, panel = self.gateway.place3d, self.gateway.store.panels.get(self.panel_id)
        return place.lights() if place is not None and panel is not None and panel.type == LARGE else frozenset()

    def learn(self, event: dict) -> None:
        """Which devices each group has now, from a subscribe_entities event of Home Assistant's."""
        groups = dict(self.groups)
        for eid, state in (event.get("a") or {}).items():
            groups[eid] = group_members(eid, state.get("a") or {})
        for eid, change in (event.get("c") or {}).items():
            attrs = (change.get("+") or {}).get("a") or {}
            if "entity_id" in attrs:
                groups[eid] = group_members(eid, attrs)
            elif "entity_id" in ((change.get("-") or {}).get("a") or []):
                groups.pop(eid, None)
        for eid in event.get("r") or []:
            groups.pop(eid, None)
        self.groups = {g: m for g, m in groups.items() if m}

    def members(self, entity_id: str) -> set[str]:
        """The device and, for a Home Assistant group of any kind, all those in it."""
        found, todo = set(), [entity_id]
        while todo:
            eid = todo.pop()
            if eid in found:
                continue
            found.add(eid)
            listed = self.features.attrs.get(eid, {}).get("entity_id")
            # A scene lists devices too: it is no group.
            if isinstance(listed, list) and not eid.startswith("scene."):
                todo += [m for m in listed if isinstance(m, str)]
        return found

    def pin_keys(self, ids: list[str]) -> dict[str, bool]:
        """What asks for a PIN among [ids], each by its key with whether it asks every time: the
        project's scenes that say so, and the devices of this panel's cards that do ("ask_pin"),
        wherever else on the panel they are, alone or in a Home Assistant group."""
        store = self.gateway.store
        if self._pin_cards is None or self._pin_cards[0] != store.generation:
            self._pin_cards = store.generation, [
                (c["id"], kind_of_card(c["card"]) in RUNS, set(c.get("entities", [])))
                for c in cards_of(store.get_layout(self.panel_id) or {}) if (c.get("options") or {}).get("ask_pin") is True]
        keys = {e: True for e in ids if (own := self.gateway.scenes.by_entity(e)) is not None and own["ask"] == "pin"}
        if not self._pin_cards[1]:
            return keys
        reached = set().union(*(self.members(e) for e in ids))
        for card_id, runs, entities in self._pin_cards[1]:
            if runs:
                keys |= {e: True for e in ids if e in entities}
            elif not reached.isdisjoint(set().union(*(self.members(e) for e in entities))):
                keys["card " + card_id] = False
        return keys

    def pin_refused(self, msg: dict) -> dict | None:
        """The answer to a command, allowed already, that waits for a PIN; None when it may go. The
        PIN comes by itself (wallpanel/pin/open), never with a command: none can reach HA."""
        domain, service = msg.get("domain"), msg.get("service")
        if msg.get("type") != "call_service" or (domain, service) in STOPS or (domain, service) in READS:
            return None
        data = msg.get("service_data") or {}
        ids = _ids((msg.get("target") or {}).get("entity_id")) + _ids(data.get("entity_id"))
        if (domain, service) in NAMED:
            ids += _ids(data.get(NAMED[domain, service]))
        keys, now = self.pin_keys(ids), time.monotonic()
        if any(self.opened.get(k, 0) <= now for k in keys):
            why = self.gateway.store.pin_refused(self.panel_id, None)
            log.info("panel %s: %s.%s waits for a PIN (%s)", self.panel_id, domain, service, why)
            return _error(msg.get("id"), why, "this asks for a PIN" if why == "pin_needed" else "this asks for a PIN, and none is set")
        for key, every_time in keys.items():
            if every_time:
                del self.opened[key]
            else:
                self.opened[key] = now + PIN_OPEN_S
        return None

    async def pin_open(self, mid, msg: dict) -> None:
        """wallpanel/pin/open: the PIN typed for the devices a command was refused for."""
        store, pin = self.gateway.store, msg.get("pin")
        why = store.pin_refused(self.panel_id, pin if isinstance(pin, str) else None)
        if why:
            answer = _error(mid, why, "the PIN was not accepted")
            answer["error"]["seconds"] = store.pin_lock_s(self.panel_id)
            await self.send(answer)
            return
        now = time.monotonic()
        for key, every_time in self.pin_keys([e for e in _ids(msg.get("entity_id")) if isinstance(e, str)]).items():
            self.opened[key] = now + (PIN_ONCE_S if every_time else PIN_OPEN_S)
        await self.send({"id": mid, "type": "result", "success": True, "result": None})

    def device_types(self) -> dict:
        """The types the project's device list gives (read again only after something was saved)."""
        store = self.gateway.store
        if self._types is None or self._types[0] != store.generation:
            self._types = store.generation, device_types(store.effective_config(self.panel_id))
        return self._types[1]

    def door_cameras(self) -> set[str]:
        """The cameras of the doors that ring this panel and of the project's devices (intercom)."""
        ic = getattr(self.gateway, "intercom", None)
        if ic is None or not ic.settings.get("enabled"):
            return set()
        return {c for target, x in ic.devices() if x.get("panels") is None or self.panel_id in x["panels"]
                for c in cameras_of(target, x).values() if c}

    async def project_settings(self, mid, kind: str, msg: dict) -> None:
        store = self.gateway.store
        try:
            role = project_settings.allowed(store, self.panel_id, msg.get("pin"))
            if kind == "wallpanel/project/get":
                entities = []
                if self.gateway.catalog is not None:
                    try:
                        entities = (await self.gateway.catalog.get())["entities"]
                    except Exception:  # HA restarting: the names and PINs still show
                        pass
                result = project_settings.get(store, entities)
            elif kind == "wallpanel/project/update":
                project_settings.update(store, msg.get("changes") or {})
                result = None
            else:
                project_settings.set_pin(store, str(msg.get("role") or ""), msg.get("new_pin"), role)
                result = None
        except project_settings.Refused as e:
            log.warning("panel %s: project settings refused: %s", self.panel_id, e)
            await self.send(_error(mid, "forbidden", str(e)))
            return
        except (ConfigInvalid, PinInvalid, ValueError, TypeError) as e:
            await self.send(_error(mid, "invalid_config", str(e)))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": result})
        if kind != "wallpanel/project/get":
            await self.gateway.notify_config()

    async def place_set(self, mid, msg: dict) -> None:
        """The 3D place's icons and strip, set on a panel (project permission): the same for every panel. Which light
        of Home Assistant's a drawn one is, and whether they are real, is set on the add-on's page only."""
        try:
            project_settings.allowed(self.gateway.store, self.panel_id, msg.get("pin"))
            place = self.gateway.place3d
            doc = place.doc() if place is not None else None
            if doc is None:
                await self.send(_error(mid, "not_found", "there is no 3D place"))
                return
            what = msg.get("changes")
            if isinstance(what, dict) and not set(what) <= {"icons", "strip"}:
                raise project_settings.Refused("the lights are linked on the add-on's page")
            place.set.change(doc, what)
        except project_settings.Refused as e:
            log.warning("panel %s: the 3D place's settings refused: %s", self.panel_id, e)
            await self.send(_error(mid, "forbidden", str(e)))
            return
        except place3d_set.Invalid as e:
            await self.send(_error(mid, "invalid_config", str(e)))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": None})
        await place.changed()

    async def panel_settings(self, mid, kind: str, msg: dict) -> None:
        store = self.gateway.store
        all_panels = False
        try:
            role = panel_settings.allowed(store, self.panel_id, msg.get("pin"))
            if kind == "wallpanel/panel/get":
                result = panel_settings.get(store, self.panel_id, await _areas(self.gateway),
                                            self.gateway.installed_apps.get(self.panel_id, []), role)
                if getattr(self.gateway, "airplay", None) is not None:
                    result["airplay"] = self.gateway.airplay.view(self.panel_id)
                if self.gateway.packages is not None:
                    result["packages"] = self.gateway.packages.for_settings(self.panel_id, self.gateway.app_names())
            elif kind == "wallpanel/panel/update":
                areas = {a["id"] for a in await _areas(self.gateway)}
                changes = msg.get("changes") or {}
                airplay = changes.get("airplay")
                if isinstance(airplay, dict) and getattr(self.gateway, "airplay", None) is not None:
                    try:
                        self.gateway.airplay.update(self.panel_id, airplay)
                    except AirPlayInvalid as e:
                        raise panel_settings.Refused(str(e)) from e
                # The add-on's managed apps on this panel or not (packages.py): {package: on}.
                managed = changes.get("packages")
                if isinstance(managed, dict) and self.gateway.packages is not None:
                    for pkg, on in managed.items():
                        try:
                            await self.gateway.packages.set_panel(str(pkg), self.panel_id, on is True)
                        except packages.Refused as e:
                            raise panel_settings.Refused(str(e)) from e
                own = {k: v for k, v in changes.items() if k not in ("airplay", "packages")}
                all_panels = panel_settings.update(store, self.panel_id, role, own, areas)
                result = None
            elif kind == "wallpanel/panel/pin":
                panel_settings.set_pin(store, self.panel_id, str(msg.get("role") or ""), msg.get("new_pin"), role)
                result = None
            else:
                # Unpaired: told first, then cut off; it pairs again from its connection page.
                await self.send({"id": mid, "type": "result", "success": True, "result": None})
                store.revoke(self.panel_id)
                # As from the add-on (web.revoke): its intercom account goes, and it rings for nothing.
                if getattr(self.gateway, "intercom", None) is not None:
                    await self.gateway.intercom.forget(self.panel_id)
                if getattr(self.gateway, "airplay", None) is not None:
                    self.gateway.airplay.forget(self.panel_id)
                    await self.gateway.airplay.apply()
                await self.gateway.disconnect(self.panel_id)
                return
        except panel_settings.Refused as e:
            log.warning("panel %s: panel settings refused: %s", self.panel_id, e)
            await self.send(_error(mid, "forbidden", str(e)))
            return
        except (ConfigInvalid, PinInvalid, ValueError, TypeError) as e:
            await self.send(_error(mid, "invalid_config", str(e)))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": result})
        if kind != "wallpanel/panel/get":
            await self.gateway.notify_config(None if all_panels else self.panel_id)

    def camera_allowed(self, entity_id: str) -> bool:
        return entity_id.startswith("camera.") and entity_id in self.allowed

    async def camera(self, mid, kind: str, msg: dict) -> None:
        """A camera of the panel's layout: its picture now, or its live picture as events."""
        if kind == "wallpanel/camera/stop":
            task = self.streams.pop(msg.get("subscription"), None)
            if task:
                task.cancel()
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            return
        eid = str(msg.get("entity_id") or "")
        if not self.camera_allowed(eid):
            await self.send(_error(mid, "unauthorized", "not a camera of this panel"))
            return
        if kind == "wallpanel/camera/snapshot":
            width = msg.get("width")
            width = width if isinstance(width, int) and 16 <= width <= 4096 else None
            try:
                picture = await self.gateway.camera_snapshot(eid, width)
            except Exception as e:  # HA restarting, camera offline...
                log.warning("camera %s picture failed: %s", eid, e)
                picture = None
            if picture is None:
                await self.send(_error(mid, "unavailable", "no picture from the camera"))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": picture})
            return
        if len(self.streams) >= MAX_STREAMS:
            await self.send(_error(mid, "busy", f"at most {MAX_STREAMS} live cameras at once"))
            return
        try:
            fps = min(max(float(msg.get("fps") or 5), 0.2), 10.0)
        except (TypeError, ValueError):
            fps = 5.0
        width = msg.get("width")
        width = width if isinstance(width, int) and 16 <= width <= 4096 else None
        await self.send({"id": mid, "type": "result", "success": True, "result": None})
        self.streams[mid] = asyncio.create_task(self.stream_camera(mid, eid, fps, width))

    async def stream_camera(self, sub: int, eid: str, fps: float, width: int | None) -> None:
        """Sends the camera's frames until stopped; then an event with "end" (the panel may ask again)."""
        reason = "ended"
        try:
            async for ctype, data in self.gateway.camera_frames(eid, fps, width):
                # Taken off the panel meanwhile: no more pictures.
                if not self.camera_allowed(eid):
                    reason = "not a camera of this panel"
                    break
                await self.send({"id": sub, "type": "event",
                                 "event": {"type": ctype, "data": base64.b64encode(data).decode()}})
        except asyncio.CancelledError:
            raise
        except Exception as e:  # HA restarting, camera offline...
            log.warning("camera %s stream failed: %s", eid, e)
            reason = str(e) or type(e).__name__
        finally:
            if self.streams.get(sub) is asyncio.current_task():
                del self.streams[sub]
        await self.send({"id": sub, "type": "event", "event": {"end": reason}})

    async def door_video(self, mid, kind: str, msg: dict) -> None:
        """A camera's video command for a door's own video (door_video.py): answered here as Home
        Assistant answers for its cameras, which knows nothing of this one."""
        eid, video = msg.get("entity_id"), self.gateway.door_video
        if video is None or eid not in self.allowed:
            await self.send(_error(mid, "unauthorized", "not a camera of this panel"))
            return
        if eid not in video.running_with:
            await self.send(_error(mid, "unavailable", "the hub has no video of this door"))
            return
        result = None
        if kind == "camera/webrtc/get_client_config":
            result = {"configuration": {"iceServers": []}}
        elif kind == "camera/stream":
            # Through HA's address the panel would ask HA for it: its pictures there.
            url = None if self.via_ha else video.hls_path(eid)
            if url is None:
                await self.send(_error(mid, "unavailable", "no such video through Home Assistant's address"))
                return
            result = {"url": url}
        elif kind == "camera/webrtc/candidate":
            session = str(msg.get("session_id"))
            ws = self.videos.get(int(session)) if session.isdecimal() else None
            candidate = (msg.get("candidate") or {}).get("candidate") if isinstance(msg.get("candidate"), dict) else None
            if ws is None or ws.closed or not isinstance(candidate, str):
                await self.send(_error(mid, "not_found", "no such session"))
                return
            await ws.send_json({"type": "webrtc/candidate", "value": candidate})
        else:
            if len(self.videos) >= MAX_STREAMS or not isinstance(msg.get("offer"), str):
                await self.send(_error(mid, "busy", f"at most {MAX_STREAMS} live cameras at once"))
                return
            try:
                ws = await video.connect(eid)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                await self.send(_error(mid, "unavailable", f"the door's video: {type(e).__name__}"))
                return
            self.videos[mid] = ws
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            # Its session is the offer's own id, on this connection only.
            await self.send({"id": mid, "type": "event", "event": {"type": "session", "session_id": str(mid)}})
            await ws.send_json({"type": "webrtc/offer", "value": msg["offer"]})
            asyncio.create_task(self._signals(mid, ws))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": result})

    async def _signals(self, sub: int, ws) -> None:
        """go2rtc's answer and candidates, as Home Assistant's events."""
        try:
            async for m in ws:
                if m.type != WSMsgType.TEXT:
                    break
                said = json.loads(m.data)
                kind, value = said.get("type"), said.get("value")
                if kind == "webrtc/answer":
                    event = {"type": "answer", "answer": value}
                elif kind == "webrtc/candidate":
                    event = {"type": "candidate", "candidate": {"candidate": value, "sdpMid": "0", "sdpMLineIndex": 0}}
                elif kind == "error":
                    # Its text may hold the door's address, with its password.
                    log.warning("panel %s: a door's video failed: %s", self.panel_id, hidden(str(value)))
                    event = {"type": "error", "code": "webrtc_offer_failed", "message": "the door gave no video"}
                else:
                    continue
                await self.send({"id": sub, "type": "event", "event": event})
        except ConnectionResetError:  # the panel gone
            pass
        finally:
            self.videos.pop(sub, None)
            await ws.close()

    async def end_video(self, sub) -> bool:
        """The panel looks no more (unsubscribe_events); False when [sub] is not one of these."""
        ws = self.videos.pop(sub, None)
        if ws is None:
            return False
        await ws.close()
        return True

    async def devices(self, mid, kind: str, msg: dict) -> None:
        """The intercom's devices, from a panel's settings (project permission; device_setup.py): no
        password goes to the panel, only whether there is one."""
        try:
            project_settings.allowed(self.gateway.store, self.panel_id, msg.get("pin"))
            if self.gateway.intercom is None:
                await self.send(_error(mid, "off", "the intercom is off"))
                return
            who = getattr(self.gateway.store.panels.get(self.panel_id), "name", self.panel_id)
            if kind == "wallpanel/intercom/devices":
                result = await device_setup.view(self.gateway)
            elif kind == "wallpanel/intercom/device/check":
                result = await device_setup.check(self.gateway, msg.get("device"))
            elif kind == "wallpanel/intercom/device/save":
                result = {"id": await device_setup.save(self.gateway, msg.get("device"), who)}
            else:
                await device_setup.remove(self.gateway, str(msg.get("target") or ""), who)
                result = None
        except project_settings.Refused as e:
            log.warning("panel %s: the intercom's devices refused: %s", self.panel_id, e)
            await self.send(_error(mid, "forbidden", str(e)))
            return
        except IntercomInvalid as e:
            await self.send(_error(mid, "invalid_config", str(e)))
            return
        except KeyError:
            await self.send(_error(mid, "not_found", "this device is no longer there"))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": result})

    def stop_streams(self) -> None:
        for task in self.streams.values():
            task.cancel()
        self.streams.clear()
        for ws in self.videos.values():
            asyncio.ensure_future(ws.close())
        self.videos.clear()
        for task in self.slow:
            task.cancel()
        for ws in self.tunnels.values():
            asyncio.ensure_future(ws.close())
        self.tunnels.clear()
        for r in self.relays.values():
            r.close()
        self.relays.clear()
        if self.frames_task is not None:
            self.frames_task.cancel()

    async def intercom(self, mid, kind: str, msg: dict) -> None:
        """SIP between the panel and Asterisk, as text both ways: the panel's messages in
        wallpanel/intercom/send, Asterisk's as events of its wallpanel/intercom/subscribe."""
        ic = self.gateway.intercom
        if kind == "wallpanel/intercom/subscribe":
            if ic is None or not ic.on():
                await self.send(_error(mid, "off", "the intercom is off"))
                return
            account = await ic.panel_account(self.panel_id)
            try:
                ws = await ic.connect(self.gateway.session)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                await self.send(_error(mid, "unavailable", f"Asterisk: {e}"))
                return
            self.tunnels[mid] = ws
            # The networks this machine is on: the panel sees if it has a path here for WebRTC.
            await self.send({"id": mid, "type": "result", "success": True,
                             "result": {**account, "domain": DOMAIN, "networks": await networks(), "sip_port": ic.sip_port}})
            asyncio.create_task(self._carry(mid, ws))
        elif kind == "wallpanel/intercom/contacts":
            if ic is None:
                await self.send(_error(mid, "off", "the intercom is off"))
                return
            names = {pid: p.name for pid, p in self.gateway.store.panels.items()}
            await self.send({"id": mid, "type": "result", "success": True,
                             "result": ic.directory(names, self.panel_id)})
        elif kind == "wallpanel/intercom/open":
            # {target}: a door's code comes back for the panel to send in its call; else opened here.
            result = await self.gateway.open_door(str(msg.get("target") or ""), self.panel_id)
            if isinstance(result, dict):
                await self.send({"id": mid, "type": "result", "success": True, "result": result})
            else:
                # The door said no: its user or password wrong (the add-on's settings), or as when
                # it opened a moment ago (its time between openings).
                code = ("denied" if re.search(r"answered 40[13]\b", result)
                        else "refused" if "answered 4" in result else "failed")
                await self.send(_error(mid, code, result))
        elif kind == "wallpanel/intercom/state":
            # {state, with?}: the panel's call, for HA; no answer.
            if self.gateway.speakers is not None:
                await self.gateway.speakers.call_state(self.panel_id, msg)
        elif kind == "wallpanel/intercom/mode":
            # {subscription, relay}: the panel's calls' sound through the hub, or by WebRTC.
            sub = msg.get("subscription")
            if sub not in self.tunnels or ic is None:
                await self.send(_error(mid, "closed", "no SIP connection"))
                return
            on = bool(msg.get("relay"))
            (self.relayed.add if on else self.relayed.discard)(sub)
            await ic.relay((await ic.panel_account(self.panel_id))["username"], on)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/intercom/send":
            sub = msg.get("subscription")
            ws = self.tunnels.get(sub)
            text = msg.get("sip")
            if ws is None or ws.closed or not isinstance(text, str) or len(text) > 65536:
                await self.send(_error(mid, "closed", "no SIP connection"))
                return
            if sub in self.relayed:
                text = await self._relayed(sub, text, from_panel=True)
            await ws.send_str(text)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        else:  # unsubscribe
            self.relayed.discard(msg.get("subscription"))
            ws = self.tunnels.pop(msg.get("subscription"), None)
            if ws is not None:
                await ws.close()
            await self.send({"id": mid, "type": "result", "success": True, "result": None})

    async def _carry(self, sub: int, ws) -> None:
        try:
            async for m in ws:
                if m.type != WSMsgType.TEXT:
                    break
                text = m.data
                if sub in self.relayed:
                    text = await self._relayed(sub, text, from_panel=False)
                await self.send({"id": sub, "type": "event", "event": {"sip": text}})
        except Exception as e:  # the panel gone...
            log.info("intercom for panel %s: %s", self.panel_id, e)
        finally:
            if self.tunnels.get(sub) is ws:
                del self.tunnels[sub]
                await ws.close()
                if not self.ws.closed:
                    await self.send({"id": sub, "type": "event", "event": {"end": "closed"}})

    async def _relayed(self, sub: int, text: str, from_panel: bool) -> str:
        """A SIP message of a relayed call: its sound's port opened, the panel's SDP given the
        hub's address, Asterisk's where to send; the port closed when the call ends."""
        cid = sound.call_id(text)
        if cid is None:
            return text
        if sound.has_sdp(text):
            relay = self.relays.get(cid)
            if relay is None:
                for old in [c for c, r in self.relays.items() if r.idle()]:
                    self.relays.pop(old).close()
                relay = self.relays[cid] = await sound.Relay.open(lambda payload, pt: self._frame(sub, cid, payload, pt))
            if from_panel:
                text = sound.with_address(text, relay.port)
            elif (port := sound.media_port(text)) is not None:
                relay.asterisk = (sound.HOST, port)
        if sound.ends(text) and (relay := self.relays.pop(cid, None)) is not None:
            relay.close()
        return text

    def frame(self, msg: dict) -> None:
        """wallpanel/intercom/rtp {call, pt, rtp}: a frame of the panel's sound; no answer."""
        relay = self.relays.get(msg.get("call"))
        data = msg.get("rtp")
        if relay is None or not isinstance(data, str) or len(data) > 2000:
            return
        try:
            relay.send(base64.b64decode(data), int(msg.get("pt") or 0))
        except (ValueError, TypeError):
            pass

    def _frame(self, sub: int, cid: str, payload: bytes, pt: int) -> None:
        # In order, and never more than a second behind: frames late are dropped.
        if self.frames is None:
            self.frames = asyncio.Queue(maxsize=50)
            self.frames_task = asyncio.create_task(self._send_frames())
        if not self.frames.full():
            self.frames.put_nowait({"id": sub, "type": "event",
                                    "event": {"rtp": base64.b64encode(payload).decode(), "pt": pt, "call": cid}})

    async def _send_frames(self) -> None:
        while not self.ws.closed:
            await self.send(await self.frames.get())

    async def send(self, data: dict) -> None:
        if not self.ws.closed:
            await self.ws.send_str(json.dumps(data, ensure_ascii=False))

    def layout_for_panel(self) -> dict | None:
        store = self.gateway.store
        layout = store.get_layout(self.panel_id)
        if layout is not None and not self.looks:
            layout = dress(layout, store.get_site().get("devices") or {})
        return None if layout is None else for_app(layout, self.schema)

    async def card_options(self, mid, msg: dict) -> None:
        """What a card's settings offer. A device not on this panel yet needs the permission that
        lists HA's devices: its features are that list's."""
        store = self.gateway.store
        card = msg.get("card") if isinstance(msg.get("card"), dict) else {}
        foreign = set(card.get("entities") or []) - self.allowed
        if foreign and not {"rooms", "devices"} & role_caps(store.effective_config(self.panel_id), store.role_for(self.panel_id, msg.get("pin"))):
            await self.send(_error(mid, "forbidden", "a device not on this panel needs the rooms or devices permission"))
            return
        if self.gateway.catalog is None:
            await self.send(_error(mid, "unavailable", "no Home Assistant connection"))
            return
        try:
            cat = with_types(await self.gateway.building(), self.device_types())
        except Exception as e:  # HA restarting...
            await self.send(_error(mid, "unavailable", str(e)))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": offered_options(card, features_of(cat), values_of(cat))})

    async def card_run(self, mid, msg: dict) -> None:
        """A button of a custom card: the panel names its card and the button, the hub the device,
        from the layout it keeps (custom_card.py)."""
        layout = self.gateway.store.get_layout(self.panel_id) or {}
        card = next((c for c in cards_of(layout) if c.get("id") == msg.get("card")), None)
        action = str(msg.get("action") or "")
        try:
            await self.gateway.custom.run(card or {}, action)
        except OpenFailed as e:
            log.warning("panel %s: %s of card %s not done: %s", self.panel_id, action, msg.get("card"), e)
            await self.send(_error(mid, "not_done", str(e)))
            return
        log.info("panel %s: %s of card %s", self.panel_id, action, card["id"])
        await self.send({"id": mid, "type": "result", "success": True, "result": None})

    async def scenes(self, mid, kind: str, msg: dict) -> None:
        """The project's scenes, from a panel: with the devices permission, which may already put any
        device on it. Changing one that other panels show needs the project permission."""
        store, scenes = self.gateway.store, self.gateway.scenes
        caps = role_caps(store.effective_config(self.panel_id), store.role_for(self.panel_id, msg.get("pin")))
        if "devices" not in caps:
            await self.send(_error(mid, "forbidden", "the scenes need the devices permission"))
            return
        given = msg.get("scene") if isinstance(msg.get("scene"), dict) else {}
        sid = given.get("id") if kind == "wallpanel/scenes/save" else msg.get("scene_id")
        own = scenes.by_id(sid)
        if kind in ("wallpanel/scenes/save", "wallpanel/scenes/delete") and own and "project" not in caps and \
                set(scenes.panels_with(own["entity_id"])) - {self.panel_id}:
            await self.send(_error(mid, "other_panels", "other panels show this scene: changing it needs the project permission"))
            return
        try:
            if kind == "wallpanel/scenes/get":
                result = {"scenes": await scenes.view()}
            elif kind == "wallpanel/scenes/devices":
                result = await scenes.devices()
            elif kind == "wallpanel/scenes/save":
                result = await scenes.save(given)
            elif kind == "wallpanel/scenes/delete":
                await self.gateway.delete_scene(str(sid))
                # Its cards went with it: an edit under way here goes on from this version.
                result = {"version": (store.get_layout(self.panel_id) or {}).get("version")}
            else:
                await scenes.run(str(sid))
                result = None
        except SceneInvalid as e:
            await self.send(_error(mid, "invalid_scene", str(e)))
            return
        except SceneFailed as e:
            await self.send(_error(mid, "unavailable", str(e)))
            return
        await self.send({"id": mid, "type": "result", "success": True, "result": result})

    async def run_scenes(self, mid, scenes: list[str], answer: bool) -> None:
        """scene.turn_on of the project's scenes, each on this panel (check_command)."""
        try:
            for eid in scenes:
                log.info("panel %s runs %s", self.panel_id, eid)
                await self.gateway.scenes.run(eid.rsplit("_", 1)[-1])
        except SceneFailed as e:
            log.warning("panel %s: %s not run: %s", self.panel_id, ", ".join(scenes), e)
            if answer:
                await self.send(_error(mid, "not_done", str(e)))
            return
        if answer:
            await self.send({"id": mid, "type": "result", "success": True, "result": None})

    def without_own(self, msg: dict) -> dict | None:
        """[msg], allowed already, as Home Assistant gets it: without the project's scenes, which the
        hub answers for. None when nothing of it is Home Assistant's."""
        kind, mid = msg.get("type"), msg.get("id")
        if kind == "subscribe_entities":
            theirs = [e for e in msg["entity_ids"] if not is_own(e)]
            self.entity_subs.add(mid)
            if theirs:
                self.first_event.add(mid)
                return {**msg, "entity_ids": theirs}
            self.own_subs.add(mid)
            self.spawn(self._answer_own_sub(mid))
            return None
        if kind == "unsubscribe_events" and msg.get("subscription") in self.own_subs:
            self.own_subs.discard(msg["subscription"])
            self.entity_subs.discard(msg["subscription"])
            self.spawn(self.send({"id": mid, "type": "result", "success": True, "result": None}))
            return None
        if kind != "call_service":
            return msg
        target, data = msg.get("target") or {}, msg.get("service_data") or {}
        ids = _ids(target.get("entity_id")) + _ids(data.get("entity_id"))
        own = list(dict.fromkeys(e for e in ids if is_own(e)))
        if not own:
            return msg
        theirs = [e for e in ids if not is_own(e)]
        if msg.get("domain") == "scene":
            self.spawn(self.run_scenes(mid, own, answer=not theirs))
        elif not theirs:  # read again (READS): the hub's are always as they are
            self.spawn(self.send({"id": mid, "type": "result", "success": True, "result": None}))
        if not theirs:
            return None
        return {**msg, "target": {**target, "entity_id": theirs}, "service_data": {k: v for k, v in data.items() if k != "entity_id"}}

    async def _answer_own_sub(self, mid) -> None:
        await self.send({"id": mid, "type": "result", "success": True, "result": None})
        await self.send({"id": mid, "type": "event", "event": self.features.add_to_event({"a": self.gateway.scenes.added(self.readable)})})

    async def push_scenes(self, event: dict) -> None:
        """What changed of the project's scenes: those this panel shows."""
        shown = self.readable
        event = {"a": {e: {**s, "a": dict(s["a"])} for e, s in (event.get("a") or {}).items() if e in shown},
                 "r": [e for e in event.get("r") or [] if e in self.features.attrs]}
        event = {k: v for k, v in event.items() if v}
        if not event:
            return
        event = self.features.add_to_event(event)
        for sub in self.entity_subs - self.first_event:
            await self.send({"id": sub, "type": "event", "event": event})

    async def push_config(self) -> None:
        config = self.gateway.store.sent_config(self.panel_id)
        for sub in list(self.config_subs):
            await self.send({"id": sub, "type": "event", "event": {"config": config}})
        # A device's type in the project's list changes what it can do.
        event = self.features.changed()
        for sub in list(self.entity_subs) if event else []:
            await self.send({"id": sub, "type": "event", "event": event})

    async def push_app(self) -> None:
        offer = self.gateway.updates.offer(self.panel_id)
        for sub in list(self.app_subs):
            await self.send({"id": sub, "type": "event", "event": {"offer": offer}})

    async def push_packages(self) -> None:
        packages = self.gateway.packages
        if packages is None:
            return
        event = {"packages": packages.for_panel(self.panel_id)}
        for sub in list(self.package_subs):
            await self.send({"id": sub, "type": "event", "event": event})

    async def push_place3d(self) -> None:
        place = self.gateway.place3d
        offer = place.offer() if place else None
        event = {"place": offer, **({"set": place.shown()} if offer else {})}
        for sub in list(self.place_subs):
            await self.send({"id": sub, "type": "event", "event": event})

    async def push_layout(self) -> None:
        layout = self.layout_for_panel()
        for sub in list(self.layout_subs):
            await self.send({"id": sub, "type": "event", "event": {"layout": layout}})

    async def dispatch(self, msg: dict) -> None:
        """A command the hub answers: a SLOW one goes on by itself, any other is answered now."""
        if msg.get("type") not in SLOW:
            await self.handle_local(msg)
        elif len(self.slow) >= MAX_SLOW:
            await self.send(_error(msg.get("id"), "busy", f"at most {MAX_SLOW} such requests at once"))
        else:
            self.spawn(self.handle_local(msg))

    def spawn(self, coro) -> None:
        """[coro] on its own, for as long as the panel is connected."""
        task = asyncio.create_task(self._alone(coro))
        self.slow.add(task)
        task.add_done_callback(self.slow.discard)

    async def _alone(self, coro) -> None:
        try:
            await coro
        except ConnectionResetError:  # the panel gone: its connection ends by itself
            pass

    async def handle_local(self, msg: dict) -> None:
        """wallpanel/* commands, answered by the hub. One that fails unexpectedly is answered
        with internal_error: the panel's connection (its cameras, its call) goes on."""
        try:
            await self._handle_local(msg)
        except (asyncio.CancelledError, ConnectionResetError):
            raise
        except Exception:
            log.exception("panel %s: %s failed", self.panel_id, msg.get("type"))
            await self.send(_error(msg.get("id"), "internal_error", "the hub could not do this"))

    async def _handle_local(self, msg: dict) -> None:
        mid, kind = msg.get("id"), msg.get("type")
        store = self.gateway.store
        # The layout format the panel's app reads.
        if kind in ("wallpanel/layout/get", "wallpanel/layout/subscribe") and isinstance(msg.get("schema"), int):
            self.schema = min(msg["schema"], SCHEMA)
            self.too_old = msg["schema"] < OLDEST
            self.looks = msg.get("looks") is True
        if kind == "wallpanel/layout/save" and isinstance((msg.get("layout") or {}).get("schema"), int):
            self.too_old = self.too_old or msg["layout"]["schema"] < OLDEST
        if self.too_old and kind in ("wallpanel/layout/get", "wallpanel/layout/subscribe", "wallpanel/layout/save"):
            # Served as it is, it would be refused as newer and the panel would stay silent on its last
            # layout; its edits would fail as if for any other reason (docs/audit-10-compat.md, item 2).
            log.warning("panel %s: its app reads layout format %s, this add-on serves %s and %s: update the app",
                        self.panel_id, msg.get("schema", (msg.get("layout") or {}).get("schema")), OLDEST, SCHEMA)
            await self.send(_error(mid, "app_too_old", f"this add-on serves layout formats {OLDEST} and {SCHEMA}: update the app"))
            return
        if kind == "wallpanel/layout/get":
            await self.send({"id": mid, "type": "result", "success": True,
                             "result": {"layout": self.layout_for_panel()}})
        elif kind == "wallpanel/layout/subscribe":
            self.layout_subs.add(mid)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.push_layout()
        elif kind == "wallpanel/layout/save":
            # The PIN entered on the panel says who edits: installer, user or guest.
            layout, looks = msg.get("layout") or {}, msg.get("looks") if self.looks else None
            try:
                if not self.looks:
                    layout = undress(layout, store.get_site().get("devices") or {})
                saved = store.save_from_panel(self.panel_id, layout, msg.get("pin"), await _known(self.gateway),
                                              looks, self.controlled)
            except LayoutInvalid as e:
                log.warning("panel %s layout invalid: %s", self.panel_id, e)
                await self.send(_error(mid, "invalid_layout", str(e)))
                return
            except EditRefused as e:
                log.warning("panel %s edit refused: %s", self.panel_id, e)
                await self.send(_error(mid, "forbidden", str(e)))
                return
            except LayoutConflict:
                log.warning("panel %s edit refused: the layout changed since it began", self.panel_id)
                await self.send(_error(mid, "conflict", "the layout changed since this edit began"))
                return
            log.info("panel %s layout saved from the panel (%s): %s", self.panel_id,
                     store.role_for(self.panel_id, msg.get("pin")), layout_summary(saved))
            await self.send({"id": mid, "type": "result", "success": True, "result": {"version": saved["version"]}})
            await self.gateway.notify_layout(self.panel_id)
            if looks:
                await self.gateway.notify_config()
        elif kind in ("wallpanel/panel/get", "wallpanel/panel/update", "wallpanel/panel/pin", "wallpanel/panel/unpair"):
            # This panel's own settings, from the panel itself (panel permission; docs/parity.md 4a).
            await self.panel_settings(mid, kind, msg)
        elif kind in ("wallpanel/project/get", "wallpanel/project/update", "wallpanel/project/pin"):
            # The project's settings, from a panel (project permission; docs/parity.md 4b).
            await self.project_settings(mid, kind, msg)
        elif kind == "wallpanel/config/floor":
            # A floor's name: on this panel with the rooms permission, for all with project.
            everywhere = msg.get("scope") == "all"
            need = "project" if everywhere else "rooms"
            if need not in role_caps(store.effective_config(self.panel_id), store.role_for(self.panel_id, msg.get("pin"))):
                await self.send(_error(mid, "forbidden", f"naming floors needs the {need} permission"))
                return
            try:
                icon = msg.get("icon")
                store.name_floor(self.panel_id, str(msg.get("floor_id") or ""), str(msg.get("name") or ""), everywhere,
                                 None if icon is None else str(icon))
            except ConfigInvalid as e:
                await self.send(_error(mid, "invalid_config", str(e)))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.gateway.notify_config(None if everywhere else self.panel_id)
        elif kind == "wallpanel/config/display" and msg.get("scope") == "all":
            # For every panel: the project permission, checked with the PIN entered.
            if "project" not in role_caps(store.effective_config(self.panel_id), store.role_for(self.panel_id, msg.get("pin"))):
                await self.send(_error(mid, "forbidden", "changing the project is not allowed on this panel"))
                return
            try:
                replaced = store.save_display_for_all(msg.get("display") or {})
            except ConfigInvalid as e:
                await self.send(_error(mid, "invalid_config", str(e)))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": {"replaced": replaced}})
            await self.gateway.notify_config()
        elif kind == "wallpanel/config/display":
            # This panel's display: the display permission, checked here with the PIN the panel sent, as
            # every change (docs/audit-9-security.md, item 6).
            if "display" not in role_caps(store.effective_config(self.panel_id), store.role_for(self.panel_id, msg.get("pin"))):
                await self.send(_error(mid, "forbidden", "changing the display is not allowed on this panel"))
                return
            try:
                store.save_display_from_panel(self.panel_id, msg.get("display") or {}, msg.get("before"))
            except ConfigInvalid as e:
                await self.send(_error(mid, "invalid_config", str(e)))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.gateway.notify_config(self.panel_id)
        elif kind == "wallpanel/apps/report":
            # The apps installed on the panel, so the add-on can offer them by name.
            apps = [
                {"package": a["package"], "label": str(a.get("label") or a["package"])[:80],
                 "version_code": a["version_code"] if isinstance(a.get("version_code"), int) else None}
                for a in (msg.get("apps") or [])[:300]
                if isinstance(a, dict) and isinstance(a.get("package"), str) and PACKAGE.fullmatch(a["package"])
            ]
            self.gateway.installed_apps[self.panel_id] = sorted(apps, key=lambda a: a["label"].lower())
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/widgets/report":
            # The widgets of the panel's installed apps, so the add-on can allow them by name.
            widgets = [
                {"provider": w["provider"], "label": str(w.get("label") or w["provider"])[:80]}
                for w in (msg.get("widgets") or [])[:300]
                if isinstance(w, dict) and isinstance(w.get("provider"), str) and PROVIDER.fullmatch(w["provider"])
            ]
            self.gateway.installed_widgets[self.panel_id] = sorted(widgets, key=lambda w: w["label"].lower())
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/device/report":
            # What the panel is: its app's version above all (app_updates.py).
            app = msg.get("app") if isinstance(msg.get("app"), dict) else {}
            name = app.get("version_name") if isinstance(app.get("version_name"), str) else None
            code = app.get("version_code") if isinstance(app.get("version_code"), int) else None
            sdk = msg.get("android_sdk") if isinstance(msg.get("android_sdk"), int) else None
            # Its processors (app 0.87.0): which .apk of an app from a repository it gets.
            abis = msg.get("abis")
            abis = [a for a in abis if isinstance(a, str) and APK_ABI.fullmatch(a)][:8] if isinstance(abis, list) else None
            self.gateway.updates.reported(self.panel_id, name[:40] if name else None, code, sdk, msg.get("can_install") is True,
                                          msg.get("device_owner") is True, abis)
            # Its card grid (app 0.88.0), for the designer to draw the same.
            grid = msg.get("grid") if isinstance(msg.get("grid"), dict) else {}
            cols, rows = grid.get("cols"), grid.get("rows")
            if all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 24 for n in (cols, rows)):
                self.gateway.store.save_grid(self.panel_id, [cols, rows])
            # Its screen in dp, and how many rooms its menu has space for (app 0.101.0).
            screen, menu = msg.get("screen"), msg.get("menu")
            if isinstance(screen, list) and len(screen) == 2 and all(type(n) is int and 100 <= n <= 10000 for n in screen):
                fit = menu.get("fit") if isinstance(menu, dict) else None
                self.gateway.store.save_screen(self.panel_id, screen,
                                               {"fit": fit, "bottom": menu.get("bottom") is True} if type(fit) is int and 0 <= fit <= 40 else None)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.push_app()
        elif kind == "wallpanel/app/subscribe":
            self.app_subs.add(mid)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.push_app()
        elif kind == "wallpanel/app/status":
            detail = msg.get("detail")
            self.gateway.updates.status(self.panel_id, str(msg.get("state")), str(detail)[:200] if detail else None)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/packages/subscribe":
            # The other apps this panel should have (packages.py, docs/kiosk-plan.md K6).
            self.package_subs.add(mid)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.push_packages()
        elif kind == "wallpanel/packages/status":
            packages, pkg = self.gateway.packages, msg.get("package")
            if packages is not None and isinstance(pkg, str):
                code, name, detail = msg.get("version_code"), msg.get("version_name"), msg.get("detail")
                packages.reported(self.panel_id, pkg, str(msg.get("state")), code if isinstance(code, int) else None,
                                  str(name)[:40] if name else None, str(detail)[:200] if detail else None)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/place3d/subscribe":
            # The 3D place's file, for a large panel (place3d.py): none where this hub has not the trial.
            self.place_subs.add(mid)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.push_place3d()
        elif kind == "wallpanel/place3d/set":
            await self.place_set(mid, msg)
        elif kind == "wallpanel/place3d/report":
            # What the panel measured there, sent by a tap on it.
            place = self.gateway.place3d
            kept = place is not None and place.report(self.panel_id, msg.get("text"))
            await self.send({"id": mid, "type": "result", "success": True, "result": {"kept": kept}})
        elif kind == "wallpanel/config/subscribe":
            self.config_subs.add(mid)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
            await self.push_config()
        elif kind == "wallpanel/catalog/get":
            # HA's rooms and devices, to add some on the panel: the panel's own get_states
            # only has its entities. With the rooms or devices permission.
            if not {"rooms", "devices"} & role_caps(store.effective_config(self.panel_id), store.role_for(self.panel_id, msg.get("pin"))):
                await self.send(_error(mid, "forbidden", "reading HA's rooms needs the rooms or devices permission"))
                return
            if self.gateway.catalog is None:
                await self.send(_error(mid, "unavailable", "no Home Assistant connection"))
                return
            try:
                cat = await self.gateway.building()
            except Exception as e:  # HA restarting...
                await self.send(_error(mid, "unavailable", str(e)))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": public(with_types(cat, self.device_types()))})
        elif kind == "wallpanel/area/picture":
            # HA's picture of one of this panel's rooms: the panel has no HA token.
            area = str(msg.get("area_id") or "")
            layout = store.get_layout(self.panel_id) or {"pages": []}
            if area not in {p["id"] for p in layout["pages"]}:
                await self.send(_error(mid, "unauthorized", "not a room of this panel"))
                return
            try:
                picture = await self.gateway.area_picture(area)
            except Exception as e:  # HA restarting...
                await self.send(_error(mid, "unavailable", str(e)))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": picture})
        elif kind in ("wallpanel/camera/snapshot", "wallpanel/camera/stream", "wallpanel/camera/stop"):
            await self.camera(mid, kind, msg)
        elif kind in CAMERA_VIDEO:
            await self.door_video(mid, kind, msg)
        elif kind in ("wallpanel/intercom/devices", "wallpanel/intercom/device/save", "wallpanel/intercom/device/remove",
                      "wallpanel/intercom/device/check"):
            await self.devices(mid, kind, msg)
        elif kind == "wallpanel/media/art":
            # A player's cover, for the players of this panel only (a group's speakers too: the group
            # itself has no cover): the panel has no HA token.
            eid = str(msg.get("entity_id") or "")
            if not (eid.startswith("media_player.") and eid in self.controlled):
                await self.send(_error(mid, "unauthorized", "not a player of this panel"))
                return
            try:
                art = await self.gateway.media_art(eid)
            except Exception as e:  # HA restarting, the player gone...
                log.info("media %s cover failed: %s", eid, e)
                art = None
            if art is None:
                await self.send(_error(mid, "unavailable", "no cover from the player"))
                return
            await self.send({"id": mid, "type": "result", "success": True, "result": art})
        elif kind in ("wallpanel/speaker/subscribe", "wallpanel/speaker/state"):
            # The panel as a speaker in HA (speakers.py): its state, and HA's commands as events.
            speakers = self.gateway.speakers
            if speakers is None or not await speakers.report(self.panel_id, msg.get("state")):
                await self.send(_error(mid, "invalid_state", "a speaker state is needed"))
                return
            if kind == "wallpanel/speaker/subscribe":
                self.speaker_subs.add(mid)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/intercom/rtp":
            self.frame(msg)
        elif kind in ("wallpanel/intercom/subscribe", "wallpanel/intercom/send", "wallpanel/intercom/unsubscribe",
                      "wallpanel/intercom/contacts", "wallpanel/intercom/mode", "wallpanel/intercom/open",
                      "wallpanel/intercom/state"):
            await self.intercom(mid, kind, msg)
        elif kind == "wallpanel/key/saved":
            # The key handed out in auth_ok is saved: the panel's old one no longer opens.
            self.gateway.store.key_saved(self.panel_id)
            await self.send({"id": mid, "type": "result", "success": True, "result": None})
        elif kind == "wallpanel/registry/get":
            await self.send({"id": mid, "type": "result", "success": True, "result": REGISTRY})
        elif kind == "wallpanel/card/options":
            await self.card_options(mid, msg)
        elif kind == "wallpanel/card/run":
            await self.card_run(mid, msg)
        elif kind == "wallpanel/pin/open":
            await self.pin_open(mid, msg)
        elif kind in ("wallpanel/scenes/get", "wallpanel/scenes/devices", "wallpanel/scenes/save", "wallpanel/scenes/delete",
                      "wallpanel/scenes/run"):
            await self.scenes(mid, kind, msg)
        else:
            await self.send(_error(mid, "unknown_command", f"{kind} is not known"))


async def _known(gateway) -> set[str] | None:
    """Every entity HA has now, to check a panel's layout by; None when HA cannot say (restarting)."""
    if gateway.catalog is None:
        return None
    try:
        return set((await gateway.building())["known"])
    except Exception:
        return None


def public(catalog: dict) -> dict:
    """The catalog as panels and the add-on's page get it (without every entity's id)."""
    return {k: v for k, v in catalog.items() if k != "known"}


async def _areas(gateway) -> list[dict]:
    """HA's rooms, for a panel's place; none without HA."""
    if gateway.catalog is None:
        return []
    try:
        return (await gateway.catalog.get())["areas"]
    except Exception:  # HA restarting...
        return []


class NoStream(Exception):
    """HA has no live stream for the camera."""


class MjpegFrames:
    """The JPEG pictures in an MJPEG stream, whatever its part boundary: HA announces
    "boundary=--frameboundary" but writes "--frameboundary", and cameras passed through
    have their own. A picture runs from its start marker for the part's Content-Length,
    or else to its end marker."""

    START, END = b"\xff\xd8", b"\xff\xd9"
    LIMIT = 8 * 1024 * 1024
    LENGTH = re.compile(rb"content-length:\s*(\d+)", re.I)

    def __init__(self) -> None:
        self.buf = b""

    def feed(self, chunk: bytes) -> list[bytes]:
        self.buf += chunk
        frames = []
        while True:
            start = self.buf.find(self.START)
            if start < 0:  # the part's headers so far: kept for its length
                break
            length = self.LENGTH.findall(self.buf[:start])
            if length:
                end = start + int(length[-1])
                if len(self.buf) < end:
                    break
            else:
                found = self.buf.find(self.END, start + 2)
                if found < 0:
                    break
                end = found + 2
            frames.append(self.buf[start:end])
            self.buf = self.buf[end:]
        if len(self.buf) > self.LIMIT:  # not a picture stream: start again
            self.buf = b""
        return frames


# Live cameras one panel may watch at once (each is a stream from HA).
MAX_STREAMS = 4
# A camera's or a room's picture from HA.
PICTURE_TIMEOUT = aiohttp.ClientTimeout(total=20)
# A cover larger than this is refused: a panel shows it a few hundred pixels wide.
MAX_ART = 4 * 1024 * 1024


def loopback(request: web.Request) -> bool:
    """From this machine: Home Assistant's integration, carrying a panel through HA's address."""
    try:
        return ipaddress.ip_address(request.remote or "").is_loopback
    except ValueError:
        return False


def refused_in_clear(panel, request: web.Request) -> bool:
    """A panel that moved to the encrypted port, asking on the plain one from the LAN: its key, its
    files and its sounds are refused there (docs/lan-tls-plan.md, 3.4)."""
    return panel is not None and panel.tls and not request.secure and not loopback(request)


def _error(mid, code: str, message: str) -> dict:
    return {"id": mid, "type": "result", "success": False, "error": {"code": code, "message": message}}


class Gateway:
    def __init__(self, settings, store: Store, session: aiohttp.ClientSession):
        self.settings = settings
        self.store = store
        self.session = session
        self.connections: dict[str, set[PanelConnection]] = {}
        # Reported by each panel when it connects; kept in memory only.
        self.installed_apps: dict[str, list[dict]] = {}
        self.installed_widgets: dict[str, list[dict]] = {}
        # The buttons of the panels' custom cards (custom_card.py).
        self.custom = CustomCards(session, lambda: self.ha_http, lambda: self.ha_auth)
        # The project's own scenes (scenes.py).
        self.scenes = Scenes(store.dir, store, session, lambda: self.ha_http, lambda: self.ha_auth)
        self.scenes.intercom, self.scenes.catalog = lambda: self.intercom, lambda: self.catalog
        self.scenes.on_event, self.scenes.on_looks = self.notify_scenes, self.notify_config
        # The app updates asked for in the add-on (app_updates.py).
        self.updates = AppUpdates(store)
        # The other apps managed from the add-on (packages.Packages).
        self.packages = None
        # The 3D place, on trial (place3d.Place3d); None where this hub has it not.
        self.place3d = None
        # Where apps for the library come from: F-Droid, GitHub (repos.Repos).
        self.repos = None
        # HA's building (catalog.CatalogCache), for panels that add rooms and devices.
        self.catalog = None
        # Rooms' pictures from HA, by area, until HA's picture changes.
        self.pictures: dict[str, dict] = {}
        # Panels as speakers in HA (speakers.Speakers).
        self.speakers = None
        # The intercom (intercom.Intercom).
        self.intercom = None
        # Panels as AirPlay speakers (airplay.AirPlay).
        self.airplay = None
        # The hub's certificate (tls.HubTls) and its encrypted port, once they serve.
        self.tls = None
        self.tls_port: int | None = None

    async def building(self, refresh: bool = False) -> dict:
        """HA's rooms and devices, with the project's own scenes among them."""
        return self.scenes.in_catalog(await self.catalog.get(refresh=refresh))

    async def notify_scenes(self, event: dict) -> None:
        """A scene of the project's changed, ran or was deleted: the panels that show it hear."""
        for conns in list(self.connections.values()):
            for conn in list(conns):
                try:
                    await conn.push_scenes(event)
                except ConnectionResetError:  # that panel gone
                    pass

    async def delete_scene(self, sid: str) -> None:
        """Deleted, its cards with it: the panels that showed it get their layout again."""
        for pid in await self.scenes.delete(sid):
            await self.notify_layout(pid)

    def tls_offer(self) -> dict:
        """The encrypted port and the hub's pin, told to panels (auth_ok, /api/info). For information:
        a panel trusts the pin it got over adb, bound to its pairing code, or on its first connection."""
        if self.tls is None or not self.tls_port:
            return {}
        return {"tls_port": self.tls_port, "spki": self.tls.pin}

    @property
    def door_video(self):
        """The doors' own video (door_video.DoorVideo), or None."""
        return getattr(self.intercom, "video", None)

    async def open_door(self, target: str, panel_id: str | None, calls: bool = True, who: str | None = None) -> dict | str:
        """Opens [target] for a panel (or HA, or the add-on's page [who]: panel_id None): {"opened"},
        or {"dtmf": code} for the panel to send in its call ([calls]); else why not. HA hears that it opened."""
        ic = self.intercom
        how = ic.opener(target, panel_id) if ic is not None else None
        if not how or how.get("kind", "none") == "none" or (how["kind"] == "dtmf" and not calls):
            return "this door does not open from here"
        who = who or ("Home Assistant" if panel_id is None else getattr(self.store.panels.get(panel_id), "name", panel_id))
        try:
            if how["kind"] == "dtmf":
                result = {"dtmf": how["code"]}
            elif how["kind"] == "door":
                await door_open.by_brand(self.session, how["station"], how.get("lock", 1))
                result = {"opened": True}
            elif how["kind"] == "http":
                await door_open.by_address(self.session, how["url"], how.get("user", ""), how.get("password", ""))
                result = {"opened": True}
            else:
                await door_open.by_device(self.session, self.ha_http, self.ha_auth, how["entity"])
                result = {"opened": True}
        except door_open.OpenFailed as e:
            log.warning("%s: door %s not opened: %s", who, target, e)
            return str(e)
        log.info("%s opens %s (%s)", who, target, how["kind"])
        if self.speakers is not None:
            await self.speakers.door_event(target, "opened", {"by": who, "how": how["kind"]})
        return result

    async def speaker_command(self, panel_id: str, command: dict) -> bool:
        """HA's command to a panel's speaker, to its connection that listens. False if none."""
        for conn in list(self.connections.get(panel_id, ())):
            for sub in list(conn.speaker_subs):
                await conn.send({"id": sub, "type": "event", "event": {"command": command}})
                return True
        return False

    async def area_picture(self, area_id: str) -> dict | None:
        """{"picture": HA's path, "type", "data" (base64)} of an area's picture, or None."""
        if self.catalog is None:
            return None
        area = next((a for a in (await self.catalog.get())["areas"] if a["id"] == area_id), None)
        path = (area or {}).get("picture")
        if not path:
            return None
        cached = self.pictures.get(area_id)
        if cached and cached["picture"] == path:
            return cached
        async with self.session.get(self.ha_http + path, headers=self.ha_auth, timeout=PICTURE_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            data = await resp.read()
        picture = {"picture": path, "type": resp.headers.get("Content-Type", "image/jpeg"),
                   "data": base64.b64encode(data).decode()}
        self.pictures[area_id] = picture
        return picture

    @property
    def ha_http(self) -> str:
        """HA's HTTP API beside its WebSocket: ws://supervisor/core/websocket -> http://supervisor/core."""
        return re.sub(r"/(api/)?websocket$", "", self.settings.ha_ws_url).replace("ws", "http", 1)

    @property
    def ha_auth(self) -> dict:
        return {"Authorization": f"Bearer {self.settings.ha_token}"}

    async def camera_still(self, entity_id: str, width: int | None = None) -> tuple[str, bytes] | None:
        """(type, bytes) of a camera's picture now (about [width] wide when the camera can), or None."""
        if is_door_video(entity_id):
            return await self.door_video.still(entity_id) if self.door_video is not None else None
        query = f"?width={width}" if width else ""
        async with self.session.get(f"{self.ha_http}/api/camera_proxy/{entity_id}{query}", headers=self.ha_auth,
                                    timeout=PICTURE_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            return resp.headers.get("Content-Type", "image/jpeg").split(";")[0], await resp.read()

    async def media_art(self, entity_id: str) -> dict | None:
        """{"type", "data" (base64)} of what a player plays now (its cover), or None."""
        async with self.session.get(f"{self.ha_http}/api/media_player_proxy/{entity_id}", headers=self.ha_auth,
                                    timeout=PICTURE_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            data = await resp.read()
            if not data or len(data) > MAX_ART:
                return None
            return {"type": resp.headers.get("Content-Type", "image/jpeg").split(";")[0],
                    "data": base64.b64encode(data).decode()}

    async def camera_snapshot(self, entity_id: str, width: int | None = None) -> dict | None:
        """{"type", "data" (base64)} of a camera's picture now, or None."""
        still = await self.camera_still(entity_id, width)
        return {"type": still[0], "data": base64.b64encode(still[1]).decode()} if still else None

    # A live stream that gives no picture this long is given up for the camera's pictures.
    FIRST_FRAME_S = 10
    # Those pictures at most this often: each one is asked of the camera itself, which a cheap one
    # cannot keep up with.
    STILLS_FPS = 2.0

    async def camera_frames(self, entity_id: str, fps: float, width: int | None = None):
        """A camera's live picture: (type, bytes), at most [fps] a second. From HA's MJPEG stream;
        when that gives nothing (HA's ffmpeg failing on the camera's RTSP...), from the
        camera's pictures one after the other, about [width] wide."""
        got = False
        try:
            if is_door_video(entity_id):
                raise NoStream("a door's own video")
            async for frame in self._mjpeg_frames(entity_id, fps):
                got = True
                yield frame
            return
        except (asyncio.TimeoutError, aiohttp.ServerTimeoutError, aiohttp.ClientPayloadError, NoStream) as e:
            if got:
                raise
            log.info("camera %s: no live stream (%s), its pictures instead", entity_id, e or type(e).__name__)
        loop = asyncio.get_running_loop()
        pace = min(fps, self.STILLS_FPS)
        while True:
            began = loop.time()
            still = await self.camera_still(entity_id, width)
            if still is None:
                raise RuntimeError("no picture from the camera")
            yield still
            await asyncio.sleep(max(0.0, 1 / pace - (loop.time() - began)))

    async def _mjpeg_frames(self, entity_id: str, fps: float):
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=self.FIRST_FRAME_S)
        async with self.session.get(f"{self.ha_http}/api/camera_proxy_stream/{entity_id}", headers=self.ha_auth,
                                    timeout=timeout) as resp:
            if resp.status != 200:
                raise NoStream(f"Home Assistant answered {resp.status}")
            loop = asyncio.get_running_loop()
            began = loop.time()
            last = None
            frames = MjpegFrames()
            async for chunk in resp.content.iter_any():
                found = frames.feed(chunk)
                if last is None and not found and loop.time() - began > self.FIRST_FRAME_S:
                    raise NoStream("no picture in the stream")
                for frame in found:
                    now = loop.time()
                    # Frames in between are read and dropped: the panel gets the newest at its pace.
                    if last is not None and now - last < 1 / fps:
                        continue
                    last = now
                    yield "image/jpeg", frame

    def online(self, panel_id: str) -> bool:
        return bool(self.connections.get(panel_id))

    def address(self, panel_id: str) -> str | None:
        """Its address on the home network, while it is connected there; None through HA's address."""
        return next((c.address for c in self.connections.get(panel_id, ()) if c.address), None)

    def app_too_old(self, panel_id: str) -> bool:
        """Connected with an app that reads a layout format this hub no longer serves."""
        return any(c.too_old for c in self.connections.get(panel_id, ()))

    async def notify_layout(self, panel_id: str) -> None:
        for conn in list(self.connections.get(panel_id, ())):
            await conn.push_layout()
            # Its menu's rooms and their icons follow the layout (room_menu.py).
            await conn.push_config()

    def call_taken(self) -> None:
        """A door's call was taken on another of its monitors: said to the panels, for the one it rang on."""
        for conns in list(self.connections.values()):
            for conn in list(conns):
                for sub in list(conn.tunnels):
                    conn.spawn(conn.send({"id": sub, "type": "event", "event": {"taken": True}}))

    async def notify_app(self, panel_id: str) -> None:
        """An update asked for: offered to the panel at once if it is connected."""
        for conn in list(self.connections.get(panel_id, ())):
            await conn.push_app()

    def app_names(self) -> dict[str, str]:
        """The names the panels gave their apps, by package."""
        names: dict[str, str] = {}
        for apps in self.installed_apps.values():
            for a in apps:
                names.setdefault(a["package"], a["label"])
        return names

    async def notify_packages(self, panels: list[str] | None = None) -> None:
        """A change in the managed apps: the lists of [panels] (all: None) again."""
        for pid, conns in list(self.connections.items()):
            if panels is None or pid in panels:
                for conn in list(conns):
                    await conn.push_packages()

    async def notify_place3d(self) -> None:
        for conns in list(self.connections.values()):
            for conn in list(conns):
                await conn.push_place3d()

    async def notify_config(self, panel_id: str | None = None) -> None:
        """New effective configuration for one panel, or for all (site change)."""
        # A panel renamed: its AirPlay name too.
        if getattr(self, "airplay", None) is not None:
            await self.airplay.apply()
        for pid, conns in list(self.connections.items()):
            if panel_id in (None, pid):
                for conn in list(conns):
                    await conn.push_config()
                    if panel_id is None and not conn.looks and conn.layout_subs:
                        # Its devices' looks reach an older app on the cards.
                        await conn.push_layout()

    async def disconnect(self, panel_id: str) -> None:
        """Used when a panel is revoked: its open connections close at once."""
        for conn in list(self.connections.get(panel_id, ())):
            await conn.ws.close(code=4001, message=b"revoked")

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        await ws.send_json({"type": "auth_required", "ha_version": "wall_panel_hub"})

        # ---- panel authentication ----
        try:
            first = await ws.receive_json(timeout=10)
        except Exception:
            await ws.close()
            return ws
        valid = isinstance(first, dict) and first.get("type") == "auth"
        key = str(first.get("access_token", "")) if valid else ""
        panel = self.store.authenticate(key) if valid else None
        if panel is None:
            await ws.send_json({"type": "auth_invalid", "message": "Unknown or revoked panel"})
            await ws.close()
            return ws
        if refused_in_clear(panel, request):
            log.warning("panel %s refused: it connects on the encrypted port only", panel.id)
            await ws.send_json({"type": "auth_invalid", "message": "Encrypted port only", "reason": "tls_required"})
            await ws.close()
            return ws

        # ---- upstream to Home Assistant ----
        try:
            upstream = await self.session.ws_connect(self.settings.ha_ws_url, heartbeat=30, max_msg_size=HA_MAX_MESSAGE)
            await upstream.receive_json(timeout=10)  # auth_required
            await upstream.send_json({"type": "auth", "access_token": self.settings.ha_token})
            ok = await upstream.receive_json(timeout=10)
            if ok.get("type") != "auth_ok":
                raise RuntimeError(f"Home Assistant refused the hub: {ok}")
        except Exception as e:
            log.error("cannot reach Home Assistant: %s", e)
            await ws.close(code=1011, message=b"home assistant unreachable")
            return ws

        # Its first connection on the encrypted port: a key that never crossed the plain one.
        new_key = self.store.secure_connection(panel.id, key) if request.secure else None
        conn = PanelConnection(self, panel.id, ws)
        conn.via_ha = loopback(request)
        conn.address = None if conn.via_ha else request.remote
        self.connections.setdefault(panel.id, set()).add(conn)
        self.store.seen(panel.id, via_ha=loopback(request))
        log.info("panel %s (%s) connected%s", panel.name, panel.id, ", encrypted" if request.secure else "")
        # The hub's version and the layout formats it serves: the panel knows before anything whether
        # one of them must be updated (docs/audit-10-compat.md, item 3).
        auth_ok = {"type": "auth_ok", "ha_version": ok.get("ha_version"),
                   "hub": {"version": VERSION, "schema": SCHEMA, "oldest": OLDEST}, **self.tls_offer()}
        if new_key:
            auth_ok["key"] = new_key
        await ws.send_json(auth_ok)
        if self.speakers is not None:
            await self.speakers.changed()

        # get_states asked by the panel: HA answers with every entity; the panel gets its own.
        state_requests: set = set()
        # The panel's subscribe_entities: their events carry only what its layout has now.
        entity_subs = conn.entity_subs

        async def from_ha():
            async for m in upstream:
                if m.type != WSMsgType.TEXT:
                    break
                if entity_subs and '"event"' in m.data:
                    msg = json.loads(m.data)
                    if msg.get("type") == "event" and msg.get("id") in entity_subs:
                        conn.learn(msg.get("event") or {})
                        event = only_allowed(msg.get("event") or {}, conn.readable)
                        if msg["id"] in conn.first_event:
                            conn.first_event.discard(msg["id"])
                            event = event or {}
                            event["a"] = {**(event.get("a") or {}), **self.scenes.added(conn.readable)}
                        if event is not None:
                            await ws.send_json({**msg, "event": conn.features.add_to_event(event)})
                        continue
                if state_requests and '"result"' in m.data:
                    msg = json.loads(m.data)
                    if msg.get("type") == "result" and msg.get("id") in state_requests:
                        state_requests.discard(msg["id"])
                        if isinstance(msg.get("result"), list):
                            allowed = conn.readable
                            msg["result"] = conn.features.add_to_states(
                                [s for s in msg["result"] if s.get("entity_id") in allowed] + self.scenes.states(allowed))
                        await ws.send_json(msg)
                        continue
                await ws.send_str(m.data)

        async def from_panel():
            async for m in ws:
                if m.type != WSMsgType.TEXT:
                    break
                # Unreadable: dropped, the connection goes on.
                try:
                    msg = json.loads(m.data)
                except ValueError:
                    msg = None
                if not isinstance(msg, dict):
                    log.warning("panel %s sent an unreadable message", panel.id)
                    continue
                kind = str(msg.get("type", ""))
                if kind.startswith("wallpanel/") or (kind in CAMERA_VIDEO and is_door_video(msg.get("entity_id"))):
                    await conn.dispatch(msg)
                    continue
                if kind == "unsubscribe_events" and await conn.end_video(msg.get("subscription")):
                    await conn.send({"id": msg.get("id"), "type": "result", "success": True, "result": None})
                    continue
                forward, reason = check_command(msg, conn.controlled, conn.readable, GROUP_DOMAINS)
                if forward is not None and (waits := conn.pin_refused(forward)) is not None:
                    await conn.send(waits)
                    continue
                if forward is not None:
                    forward = conn.without_own(forward)
                    if forward is None:
                        continue
                    if forward.get("type") == "get_states":
                        state_requests.add(forward.get("id"))
                    elif forward.get("type") == "unsubscribe_events":
                        entity_subs.discard(forward.get("subscription"))
                    await upstream.send_json(forward)
                elif reason == "empty":
                    # Nothing on the panel yet: answer like HA would for zero entities.
                    await conn.send({"id": msg.get("id"), "type": "result", "success": True, "result": None})
                    await conn.send({"id": msg.get("id"), "type": "event", "event": {"a": {}}})
                else:
                    log.warning("panel %s refused: %s", panel.id, reason)
                    await conn.send(_error(msg.get("id"), "unauthorized", reason))

        tasks = [asyncio.create_task(from_ha()), asyncio.create_task(from_panel())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # First: whatever fails below, the panel no longer counts as connected.
            self.connections.get(panel.id, set()).discard(conn)
            for t in tasks:
                t.cancel()
            conn.stop_streams()
            await upstream.close()
            await ws.close()
            self.store.seen(panel.id)
            log.info("panel %s disconnected", panel.id)
            if self.speakers is not None:
                if not any(c.speaker_subs for c in self.connections.get(panel.id, ())):
                    await self.speakers.gone(panel.id)
                else:
                    await self.speakers.changed()
        return ws
