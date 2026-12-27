"""Paired panels, pairing requests, layouts and configuration, kept under the add-on's /data."""

import hashlib
import hmac
import json
import logging
import math
import re
import secrets
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from jsonschema import Draft202012Validator

from . import config as panel_config
from . import looks as device_looks
from . import room_menu
from .access import EditRefused, check_panel_edit, role_caps
from .cards import CARDS, card_entities, cards_of, check_card, kind_of_card
from .files import DAMAGED, read_json, remove, write_json
from .migrate import LayoutTooNew, LayoutTooOld, is_current, upgrade
from .pins import verify_pin
from .tls import pairing_code

log = logging.getLogger(__name__)

# Display settings that live in the panel configuration once a hub manages the panel.
DISPLAY = ("lang", "theme", "screensaver", "home_title")
# Every setting a panel takes from the project unless it has its own (the floors aside: they are
# named one by one). The schema's "settings" holds the same, and a test checks it.
SETTINGS = (*DISPLAY, "app_return_seconds", "kiosk_lock", "maintenance_minutes", "adb_open")
# The apps that pair with the hub, one per kind of device.
PLATFORMS = ("android", "esp32", "phone")
# The kinds of panel, each with its own app: a layout or a setting that depends on the screen's
# size goes to panels of the same type only. iPhone and Android phones share one.
TYPES = ("android_11", "android_4", "esp32_4", "phone")
DEFAULT_TYPE = {"android": "android_11", "esp32": "esp32_4", "phone": "phone"}


def _floor_icon(floor: dict) -> str:
    """HA's icon for a floor, else one by its level, as HA shows it."""
    if floor.get("icon"):
        return floor["icon"]
    return {-1: "mdi:home-floor-negative-1", 0: "mdi:home-floor-0", 1: "mdi:home-floor-1",
            2: "mdi:home-floor-2", 3: "mdi:home-floor-3"}.get(floor.get("level"), "mdi:home-floor-l")


def _type(platform: str, kind: str | None) -> str:
    return kind if kind in TYPES else DEFAULT_TYPE.get(platform, "android_11")

PAIRING_TTL_S = 600
MAX_PENDING = 10
# A setup from the add-on (provision.py): its token pairs the panel it was sent to, once, this long.
PROVISION_TTL_S = 600
# Wrong PINs a panel may send in PIN_LOCK_S before its PINs count for nothing that long, as the panel's
# own keypad does (docs/audit-6-settings.md, item 2).
PIN_TRIES = 5
PIN_LOCK_S = 60

_SCHEMA = json.loads((Path(__file__).parent / "schema" / "layout.schema.json").read_text(encoding="utf-8"))
_VALIDATOR = Draft202012Validator(_SCHEMA)


class LayoutInvalid(ValueError):
    pass


class LayoutConflict(Exception):
    """The panel's layout changed (e.g. edited on the panel) after the draft was started."""

    def __init__(self, current: dict | None):
        super().__init__("layout changed since the draft was started")
        self.current = current


def readable(layout: dict) -> dict:
    """[layout] in the current format, or refused with nothing stored: a format this add-on does
    not read is never saved as what could be made of it."""
    try:
        return upgrade(layout)
    except (LayoutTooNew, LayoutTooOld) as e:
        raise LayoutInvalid(str(e)) from e


def validate_layout(layout: dict) -> None:
    """The schema, then what it cannot express: unique card ids, and each card against the
    card registry (entity count and domains, size, options)."""
    errors = sorted(_VALIDATOR.iter_errors(layout), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        where = "/".join(str(p) for p in first.path) or "(root)"
        raise LayoutInvalid(f"{where}: {first.message}")
    seen: set[str] = set()
    groups = [(f"pages/{i}", page["cards"]) for i, page in enumerate(layout["pages"])]
    if "dashboard" in layout:
        groups.append(("dashboard", layout["dashboard"]["cards"]))
    for at, cards in groups:
        for j, card in enumerate(cards):
            where = f"{at}/cards/{j}"
            if card["id"] in seen:
                raise LayoutInvalid(f"{where}: card id {card['id']} is used twice")
            seen.add(card["id"])
            problem = check_card(card)
            if problem:
                raise LayoutInvalid(f"{where}: {problem}")


def without_lost_rooms(layout: dict) -> dict:
    """[layout] without the room cards whose room is no longer on the panel: a room deleted
    takes its cards on my dashboard and in other rooms with it."""
    rooms = {p.get("id") for p in layout.get("pages", [])}

    def keep(cards: list) -> list:
        return [c for c in cards if kind_of_card(c.get("card", "")) != "room" or (c.get("options") or {}).get("page") in rooms]

    out = {**layout, "pages": [{**p, "cards": keep(p.get("cards", []))} for p in layout.get("pages", [])]}
    if layout.get("dashboard"):
        out["dashboard"] = {**layout["dashboard"], "cards": keep(layout["dashboard"].get("cards", []))}
    return out


def layout_entities(layout: dict | None) -> set[str]:
    if not layout:
        return set()
    return {e for c in cards_of(layout) for e in card_entities(c)}


def layout_summary(layout: dict) -> str:
    """One line for the log: version, rooms and devices."""
    return (f"v{layout.get('version')}, {len(layout.get('pages', []))} rooms, "
            f"{len(layout_entities(layout))} devices")


def only_known(layout: dict, known: set[str]) -> dict:
    """[layout] without the cards showing a device HA does not have."""
    def keep(cards: list) -> list:
        return [c for c in cards if all(e in known for e in card_entities(c))]

    out = {**layout, "pages": [{**p, "cards": keep(p.get("cards", []))} for p in layout.get("pages", [])]}
    if layout.get("dashboard"):
        out["dashboard"] = {**layout["dashboard"], "cards": keep(layout["dashboard"].get("cards", []))}
    return out


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@dataclass
class Panel:
    id: str
    name: str
    model: str
    key_hash: str
    paired_at: float
    last_seen: float = 0.0
    # Room the panel is mounted in (an HA area id). Management data, not part of the layout.
    area_id: str | None = None
    # Which app the device runs: each has its own grid and card rules (docs/ui-plan.md, 5.3).
    platform: str = "android"
    # Which kind of panel (TYPES): Android 11" and 4" run the same platform.
    type: str = "android_11"
    # What the panel said last when it connected (wallpanel/device/report): its app, its Android,
    # whether it may install the hub's updates (app_updates.py), and whether its app is the
    # device owner (docs/kiosk-plan.md, K3).
    app_version_name: str | None = None
    app_version_code: int | None = None
    android_sdk: int | None = None
    can_install: bool = False
    device_owner: bool = False
    # Its processors (Android's SUPPORTED_ABIS, in its order; app 0.87.0): which .apk of an app
    # from a repository it gets (packages.py). Empty: not said.
    abis: list[str] = field(default_factory=list)
    # Its card grid, [columns, rows], as its screen lays it out (app 0.88.0): the designer draws
    # the same grid. Empty: not said (the designer takes a 10" panel's 12 x 8).
    grid: list[int] = field(default_factory=list)
    # Its screen [width, height] in dp, and its menu there: {"fit": rooms it has space for, "bottom":
    # a bar under the page, not at its side} (app 0.101.0, docs/side-menu-plan.md). Empty: not said.
    screen: list[int] = field(default_factory=list)
    menu: dict = field(default_factory=dict)
    # Connected on the hub's encrypted port once (docs/lan-tls-plan.md, 3.4): its key is refused on the
    # plain port from then on, Home Assistant's integration on this machine aside.
    tls: bool = False
    # The key handed to it on that first encrypted connection, until it says it saved it: its own key
    # may have been read on the plain port before, the new one never was.
    pending_key_hash: str | None = None
    # Last connected through Home Assistant's address (the integration), not on the LAN.
    via_ha: bool = False


@dataclass
class PairRequest:
    request_id: str
    panel_id: str
    name: str
    model: str
    code: str
    platform: str = "android"
    type: str = "android_11"
    created: float = field(default_factory=time.time)
    # Set once approved; handed to the panel a single time.
    key: str | None = None
    rejected: bool = False
    # Came through Home Assistant's address (the integration says so): from anywhere on the internet.
    via_ha: bool = False
    # Asked on the encrypted port: its key leaves on that port only.
    tls: bool = False
    # Pairing bound to the hub's pin (docs/lan-tls-plan.md, 5.2): the panel's SHA-256 of its nonce, the
    # hub's nonce (hex), and the code once the panel shows its nonce; until then [code] is "".
    commit: str | None = None
    nonce_hub: str | None = None


class PairingBusy(Exception):
    """Too many pairing requests through Home Assistant's address: the ones from the LAN stay."""


class NotRevealed(Exception):
    """A pairing bound to the pin has no code yet: the panel has not shown its nonce."""


# A SHA-256, or a 32-byte nonce, in hex.
HEX32 = re.compile(r"[0-9a-f]{64}")


@dataclass
class Provision:
    """A panel set up from the add-on over adb (docs/kiosk-plan.md, K4): its pairing comes with
    this token, given to the panel over adb only, and is approved at once under the name and room
    the installer gave."""
    token: str
    name: str
    area_id: str | None
    created: float = field(default_factory=time.time)
    # The panel it paired, once it did: the token is then spent.
    panel_id: str | None = None


class Store:
    def __init__(self, data_dir: Path):
        self.dir = data_dir
        self.layouts_dir = data_dir / "layouts"
        self.layouts_dir.mkdir(parents=True, exist_ok=True)
        # Editor drafts: changes not yet sent to the panel (the explicit "send", like ETS download).
        self.drafts_dir = data_dir / "drafts"
        self.drafts_dir.mkdir(parents=True, exist_ok=True)
        # Configuration: one site document, one document per panel.
        self.site_file = data_dir / "site.json"
        self.config_dir = data_dir / "config"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.panels_file = data_dir / "panels.json"
        self.panels: dict[str, Panel] = {}
        # What a panel is sent in place of its settings while a job works on it (adb_hold.py). Never stored.
        self.held: dict[str, dict] = {}
        # One more at each write: what was read from the files may have changed (gateway.py keeps
        # each panel's devices until then).
        self.generation = 0
        self.reload()
        # Pairing requests live in memory only: a restart simply asks the panel to retry.
        self.pending: dict[str, PairRequest] = {}
        # Setups from the add-on, by token: in memory only too.
        self.provisions: dict[str, Provision] = {}
        # Each PIN's role, checked once (a check takes the hub some 80 ms), by a key made from the
        # PIN with a secret of this run: the digits are not kept. Wrong PINs by panel, and the
        # panels whose PINs count for nothing until a time.
        self._pin_key = secrets.token_bytes(32)
        self._roles: dict[bytes, str] = {}
        self._wrong: dict[str, dict[bytes, float]] = {}
        self._locked: dict[str, float] = {}

    def reload(self) -> None:
        """The paired panels as the files say (at the start, and after a backup is restored)."""
        # Fields of a newer add-on (a backup restored, a step back) stay out: they stop nothing.
        known = {f.name for f in fields(Panel)}
        self.panels = {p["id"]: Panel(**{k: v for k, v in p.items() if k in known})
                       for p in read_json(self.panels_file) or []}
        self.generation += 1
        self._gather_looks()

    def _gather_looks(self) -> None:
        """Once for a project from before 0.98.0: the looks its cards had become their devices'
        (looks.gather). A draft's own choice waits in the draft, as a change not sent yet."""
        site = read_json(self.site_file)
        ids = list(dict.fromkeys([*map(self._safe, self.panels), *sorted(f.stem for f in self.layouts_dir.glob("*.json"))]))
        layouts = {pid: layout for pid in ids if (layout := self.get_layout(pid)) is not None}
        if (site or {}).get("looks_gathered"):
            return
        if site is None and not layouts:
            # A new project: nothing to gather, now or once it has cards.
            self._write(self.site_file, panel_config.new_site())
            return
        site = self.get_site()
        before = site.get("devices") or {}
        devices = device_looks.gather(before, list(layouts.values()))
        # The devices first: stopped half way, it begins again and finds them there.
        if devices != before:
            self.save_site({**site, "devices": devices})
        for pid, layout in layouts.items():
            plain = device_looks.bare(layout, devices, f"panel {pid}")
            if plain != layout:
                self._write(self._layout_file(pid), plain)
        for pid in sorted(f.stem for f in self.drafts_dir.glob("*.json")):
            draft = self.get_draft(pid)
            if draft is None or draft.get("looks"):
                continue
            chosen = {e: look for e, look in device_looks.chosen(draft["layout"]).items()
                      if look != device_looks.look_in(devices.get(e))}
            self.save_draft(pid, device_looks.bare(draft["layout"], devices, f"draft {pid}"), draft.get("base_version"),
                            {"devices": chosen} if chosen else None)
        self.save_site({**self.get_site(), "looks_gathered": True})

    # ---- persistence ----

    def _write(self, path: Path, data) -> None:
        write_json(path, data)
        self.generation += 1

    def _save_panels(self) -> None:
        self._write(self.panels_file, [asdict(p) for p in self.panels.values()])

    # ---- pairing ----

    def _expire(self) -> None:
        now = time.time()
        for rid in [r for r, p in self.pending.items() if now - p.created > PAIRING_TTL_S]:
            del self.pending[rid]

    def new_provision(self, name: str, area_id: str | None) -> str:
        """A token for one panel set up from the add-on (provision.py)."""
        now = time.time()
        for token in [t for t, p in self.provisions.items() if now - p.created > PROVISION_TTL_S]:
            del self.provisions[token]
        token = secrets.token_urlsafe(24)
        self.provisions[token] = Provision(token, name.strip()[:60], area_id or None)
        return token

    def provisioned(self, token: str) -> str | None:
        """The panel that paired with [token], if it did."""
        p = self.provisions.get(token)
        return p.panel_id if p else None

    def _provision(self, token: str | None) -> Provision | None:
        if not token:
            return None
        for t, p in self.provisions.items():
            if hmac.compare_digest(t, token):
                fresh = time.time() - p.created <= PROVISION_TTL_S and p.panel_id is None
                return p if fresh else None
        return None

    def request_pairing(self, panel_id: str, name: str, model: str, platform: str = "android",
                        kind: str | None = None, provision_token: str | None = None,
                        via_ha: bool = False, tls: bool = False, commit: str | None = None) -> PairRequest:
        self._expire()
        # One open request per panel: a retry replaces the previous one.
        for rid in [r for r, p in self.pending.items() if p.panel_id == panel_id]:
            del self.pending[rid]
        # Full: the oldest request through HA's address goes first. One from there never pushes out
        # a request from the LAN, so requests from the internet cannot crowd out the installer's panel
        # (docs/audit-9-security.md, item 3).
        while len(self.pending) >= MAX_PENDING:
            pool = [p for p in self.pending.values() if p.via_ha] or ([] if via_ha else list(self.pending.values()))
            if not pool:
                raise PairingBusy()
            del self.pending[min(pool, key=lambda p: p.created).request_id]
        req = PairRequest(
            request_id=secrets.token_urlsafe(16),
            panel_id=panel_id,
            # A panel that only knows its model (an emulator, a plain tablet) gets a name to rename.
            name=name[:60] if name and name != model and "built for" not in name else f"Panel {len(self.panels) + 1}",
            model=model[:60],
            code=f"{secrets.randbelow(1_000_000):06d}",
            platform=platform if platform in PLATFORMS else "android",
            type=_type(platform, kind),
            via_ha=via_ha,
            tls=tls,
        )
        # On the encrypted port, a panel that commits to a nonce gets a code made from the pin.
        if tls and isinstance(commit, str) and HEX32.fullmatch(commit):
            req.commit, req.nonce_hub, req.code = commit, secrets.token_hex(32), ""
        self.pending[req.request_id] = req
        # Set up from the add-on: the installer approved it by starting the setup.
        prov = self._provision(provision_token)
        if prov is not None:
            # Its pin came over adb with the token: no code to compare.
            req.commit = req.nonce_hub = None
            req.code = req.code or f"{secrets.randbelow(1_000_000):06d}"
            if prov.name:
                req.name = prov.name
            self.approve(req.request_id, area_id=prov.area_id)
            prov.panel_id = panel_id
            log.info("panel paired by its setup from the add-on")
        return req

    def reveal(self, request_id: str, nonce: str, spki: bytes) -> bool:
        """The panel's nonce for a pairing bound to the pin: True and its code made, if it is the one
        it committed to."""
        self._expire()
        req = self.pending.get(request_id)
        if req is None or req.commit is None or req.code or not HEX32.fullmatch(nonce or ""):
            return False
        if not hmac.compare_digest(hashlib.sha256(bytes.fromhex(nonce)).hexdigest(), req.commit):
            return False
        req.code = pairing_code(bytes.fromhex(nonce), bytes.fromhex(req.nonce_hub), spki)
        return True

    def approve(self, request_id: str, area_id: str | None = None) -> Panel:
        self._expire()
        req = self.pending[request_id]
        if not req.code:
            raise NotRevealed()
        key = secrets.token_urlsafe(32)
        panel = Panel(req.panel_id, req.name, req.model, _hash(key), time.time(), platform=req.platform, type=req.type,
                      tls=req.tls)
        # Paired again: it is still in its room.
        before = self.panels.get(panel.id)
        if before is not None:
            panel.area_id = before.area_id
        if area_id:
            panel.area_id = area_id
        self.panels[panel.id] = panel
        self._save_panels()
        req.key = key
        return panel

    def reject(self, request_id: str) -> None:
        if request_id in self.pending:
            self.pending[request_id].rejected = True

    def pairing_status(self, request_id: str, secure: bool = False) -> dict:
        self._expire()
        req = self.pending.get(request_id)
        if req is None:
            return {"status": "expired"}
        # Asked on the encrypted port: its key is never handed out on the plain one.
        if req.tls and not secure:
            return {"status": "pending"}
        if req.rejected:
            del self.pending[request_id]
            return {"status": "rejected"}
        if req.key:
            del self.pending[request_id]  # the key leaves the add-on once, then only its hash remains
            return {"status": "approved", "key": req.key, "panel_id": req.panel_id}
        return {"status": "pending"}

    # ---- panels ----

    def authenticate(self, key: str) -> Panel | None:
        """The panel with [key]: its own, or the one handed to it on the encrypted port and not yet
        said saved (the answer may have been lost)."""
        h = _hash(key)
        for panel in self.panels.values():
            if hmac.compare_digest(panel.key_hash, h):
                return panel
            if panel.pending_key_hash and hmac.compare_digest(panel.pending_key_hash, h):
                return panel
        return None

    def secure_connection(self, panel_id: str, key: str) -> str | None:
        """A panel connected on the encrypted port with [key] (docs/lan-tls-plan.md, 5.3). Returns a new
        key for it when its own may have crossed the plain port: its first encrypted connection, or one
        before it said it saved the last key handed out. Connecting with that key saves it."""
        panel = self.panels[panel_id]
        h = _hash(key)
        if panel.pending_key_hash and hmac.compare_digest(panel.pending_key_hash, h):
            self.key_saved(panel_id)
            return None
        if panel.tls and not panel.pending_key_hash:
            return None
        new = secrets.token_urlsafe(32)
        panel.tls, panel.pending_key_hash = True, _hash(new)
        self._save_panels()
        log.info("panel %s moved to the encrypted port: a new key handed to it", panel_id)
        return new

    def key_saved(self, panel_id: str) -> None:
        """The panel saved the key handed to it: that one alone opens from now on."""
        panel = self.panels.get(panel_id)
        if panel is None or not panel.pending_key_hash:
            return
        panel.key_hash, panel.pending_key_hash = panel.pending_key_hash, None
        self._save_panels()
        log.info("panel %s saved its new key: the old one no longer opens", panel_id)

    def seen(self, panel_id: str, via_ha: bool | None = None) -> None:
        if panel_id in self.panels:
            self.panels[panel_id].last_seen = time.time()
            if via_ha is not None:
                self.panels[panel_id].via_ha = via_ha
            self._save_panels()

    def save_device(self, panel_id: str, version_name: str | None, version_code: int | None,
                    sdk: int | None, can_install: bool, device_owner: bool = False, abis: list[str] | None = None) -> None:
        """What a panel said of itself when it connected: written only when it changed. [abis] None:
        not said (an older app), the ones known are kept."""
        panel = self.panels.get(panel_id)
        if panel is None:
            return
        now = (version_name, version_code, sdk, can_install, device_owner, panel.abis if abis is None else abis)
        if (panel.app_version_name, panel.app_version_code, panel.android_sdk, panel.can_install, panel.device_owner,
                panel.abis) != now:
            (panel.app_version_name, panel.app_version_code, panel.android_sdk, panel.can_install,
             panel.device_owner, panel.abis) = now
            self._save_panels()

    def save_grid(self, panel_id: str, grid: list[int]) -> None:
        """The panel's card grid, as it said when it connected: written only when it changed."""
        panel = self.panels.get(panel_id)
        if panel is not None and panel.grid != grid:
            panel.grid = grid
            self._save_panels()

    def save_screen(self, panel_id: str, screen: list[int], menu: dict | None) -> None:
        """The panel's screen in dp, and its menu there: written only when it changed."""
        panel = self.panels.get(panel_id)
        if panel is not None and (panel.screen, panel.menu) != (screen, menu or panel.menu):
            panel.screen, panel.menu = screen, menu or panel.menu
            self._save_panels()

    def rename(self, panel_id: str, name: str) -> None:
        self.panels[panel_id].name = name[:60]
        self._save_panels()

    def place(self, panel_id: str, area_id: str | None) -> None:
        self.panels[panel_id].area_id = area_id or None
        self._save_panels()

    def revoke(self, panel_id: str) -> None:
        self.panels.pop(panel_id, None)
        # Twice: the copy kept of the file must not bring a revoked panel back.
        self._save_panels()
        self._save_panels()
        self.delete_draft(panel_id)
        remove(self._config_file(panel_id))
        self.generation += 1

    # ---- layouts ----

    @staticmethod
    def _safe(panel_id: str) -> str:
        return "".join(c for c in panel_id if c.isalnum() or c in "-_")

    def _layout_file(self, panel_id: str) -> Path:
        return self.layouts_dir / f"{self._safe(panel_id)}.json"

    def _draft_file(self, panel_id: str) -> Path:
        return self.drafts_dir / f"{self._safe(panel_id)}.json"

    def _config_file(self, panel_id: str) -> Path:
        return self.config_dir / f"{self._safe(panel_id)}.json"

    def set_aside(self) -> list[str]:
        """The files that could not be read and were moved aside, damaged (files.py) or of another
        format (get_layout, get_draft), under the data folder: the add-on's page says so."""
        folders = (self.dir, self.layouts_dir, self.drafts_dir, self.config_dir)
        # A folder removed while the hub runs holds nothing set aside: the page still opens.
        found = [p for d in folders if d.is_dir() for p in d.iterdir() if p.suffix in (DAMAGED, ".unread")]
        return sorted(p.relative_to(self.dir).as_posix() for p in found)

    def clear_set_aside(self) -> None:
        for name in self.set_aside():
            (self.dir / name).unlink(missing_ok=True)

    # ---- configuration ----

    def get_site(self) -> dict:
        return read_json(self.site_file) or panel_config.new_site()

    def save_site(self, site: dict) -> dict:
        """Stores a new revision of the site document; every panel's effective config changes."""
        saved = {**site, "version": self.get_site()["version"] + 1}
        panel_config.validate("site", saved)
        self._write(self.site_file, saved)
        return saved

    def save_floors(self, catalog: dict) -> bool:
        """HA's floors with their areas, kept for the panels' rooms menu. A new revision only
        when they changed (a floor added, an area moved); True then."""
        floors = []
        for f in catalog.get("floors") or []:
            areas = [a["id"] for a in catalog.get("areas") or [] if a.get("floor_id") == f["id"]]
            if areas:
                floors.append({"id": f["id"], "name": f["name"], "icon": _floor_icon(f), "areas": areas})
        site = self.get_site()
        if floors == (site.get("floors") or []):
            return False
        self.save_site({**site, "floors": floors})
        return True

    def get_panel_config(self, panel_id: str) -> dict:
        return read_json(self._config_file(panel_id)) or panel_config.new_panel()

    def save_panel_config(self, panel_id: str, doc: dict) -> dict:
        saved = {**doc, "version": self.get_panel_config(panel_id)["version"] + 1}
        panel_config.validate("panel", saved)
        self._write(self._config_file(panel_id), saved)
        return saved

    def effective_config(self, panel_id: str) -> dict:
        panel = self.panels.get(panel_id)
        return panel_config.effective(self.get_site(), self.get_panel_config(panel_id), panel.name if panel else "")

    def sent_config(self, panel_id: str) -> dict:
        """What the panel is sent: its effective configuration, with its menu's rooms and every
        room's icon (room_menu.py), which follow its layout, and what a job holds (adb_hold.py)."""
        return {**self.effective_config(panel_id), **self.held.get(panel_id, {}),
                **room_menu.shown(self.get_site(), self.get_panel_config(panel_id), self.get_layout(panel_id))}

    def set_menu_rooms(self, panel_id: str, rooms) -> None:
        """The rooms in this panel's menu, in their order. Raises room_menu.Unknown."""
        kept = room_menu.rooms(rooms, self.get_layout(panel_id))
        self.save_panel_config(panel_id, {**self.get_panel_config(panel_id), "menu_rooms": kept})

    def set_room_icon(self, panel_id: str, room: str, icon: str | None, everywhere: bool) -> bool:
        """A room's icon in the menu: on every panel ([everywhere], no panel keeping its own), else on
        this one. None: the one its name says. Returns whether it is every panel's: a room with no
        name of its own never is. Raises room_menu.Unknown."""
        value = room_menu.icon_for(room, icon, self.get_layout(panel_id))
        return self._set_for_room("room_icons", panel_id, room, value, icon, everywhere)

    def set_room_picture(self, panel_id: str, room: str, kind: str | None, everywhere: bool) -> bool:
        """The picture on a room's card, as [set_room_icon] for its icon. None: Home Assistant's own,
        else the one its name says."""
        value = room_menu.picture_for(room, kind, self.get_layout(panel_id))
        return self._set_for_room("room_pictures", panel_id, room, value, value or room_menu.AUTO, everywhere)

    def _set_for_room(self, key: str, panel_id: str, room: str, value: str | None, own: str | None, everywhere: bool) -> bool:
        """[value] for [room] in settings.[key], None to keep nothing. [own]: what one panel keeps
        instead of nothing where the project gives the room another, or the project's would show."""
        everywhere = everywhere and room_menu.everywhere(room)

        def put(settings: dict | None, value: str | None) -> dict:
            given = {k: v for k, v in ((settings or {}).get(key) or {}).items() if k != room}
            if value:
                given[room] = value
            return {**{k: v for k, v in (settings or {}).items() if k != key}, **({key: given} if given else {})}

        if everywhere:
            site = self.get_site()
            self.save_site({**site, "defaults": put(site.get("defaults"), value)})
        project = (self.get_site().get("defaults") or {}).get(key) or {}
        for pid in self.panels if everywhere else [panel_id]:
            doc = self.get_panel_config(pid)
            overrides = put(doc.get("overrides"), None if everywhere else value or (own if room in project else None))
            if overrides != (doc.get("overrides") or {}):
                self.save_panel_config(pid, {**doc, "overrides": overrides})
        return everywhere

    def save_looks(self, panel_id: str, looks: dict, everywhere: bool) -> bool:
        """The looks chosen with a layout, once it is stored: {"devices": {entity: look, or null for
        its automatic one}, "rooms": {room: picture, or null}} (looks.py, room_menu.py). A device's is
        every panel's; a room's too when [everywhere]. Returns whether other panels may show a change.
        Raises looks.Unknown, room_menu.Unknown."""
        devices, rooms = looks.get("devices") or {}, looks.get("rooms") or {}
        site = self.get_site()
        before = site.get("devices") or {}
        after = device_looks.put(before, devices)
        if after != before:
            self.save_site({**site, "devices": after})
        shared = [self.set_room_picture(panel_id, room, kind, everywhere) for room, kind in rooms.items()]
        return after != before or any(shared)

    def _check_looks(self, looks: dict | None, layout: dict) -> None:
        """Refuses what [save_looks] would, before anything is stored."""
        if not looks:
            return
        if not isinstance(looks, dict) or not all(isinstance(looks.get(k) or {}, dict) for k in ("devices", "rooms")):
            raise LayoutInvalid("looks are given by device and by room")
        try:
            device_looks.put({}, looks.get("devices") or {})
            for room, kind in (looks.get("rooms") or {}).items():
                room_menu.picture_for(room, kind, layout)
        except (device_looks.Unknown, room_menu.Unknown) as e:
            raise LayoutInvalid(str(e)) from e

    # ---- drafts (editor) ----

    def get_draft(self, panel_id: str) -> dict | None:
        """{"layout": ..., "base_version": version of the sent layout it started from, "looks": those
        chosen with it (save_looks), if any}."""
        f = self._draft_file(panel_id)
        draft = read_json(f)
        if draft is None:
            return None
        layout = draft.get("layout") or {}
        if not is_current(layout):
            try:
                layout = upgrade(layout)
            except (LayoutTooNew, LayoutTooOld) as e:
                log.warning("panel %s: draft set aside: %s", panel_id, e)
                f.replace(f.with_suffix(".unread"))
                return None
        layout.pop("panel", None)
        draft["layout"] = layout
        return draft

    def save_draft(self, panel_id: str, layout: dict, base_version: int | None, looks: dict | None = None) -> None:
        # Not validated: a draft may be half done. Validation happens on send.
        self._write(self._draft_file(panel_id), {"layout": layout, "base_version": base_version, **({"looks": looks} if looks else {})})

    def delete_draft(self, panel_id: str) -> None:
        remove(self._draft_file(panel_id))

    def send_draft(self, panel_id: str, force: bool = False) -> dict:
        """Validates and stores the draft as the panel's layout. Raises LayoutConflict if the
        layout moved on since the draft began, unless forced."""
        draft = self.get_draft(panel_id)
        if draft is None:
            raise KeyError(panel_id)
        current = self.get_layout(panel_id)
        current_version = current["version"] if current else None
        if not force and current_version != draft.get("base_version"):
            raise LayoutConflict(current)
        # A room whose picture was chosen may have been deleted since.
        pages = {p.get("id") for p in draft["layout"].get("pages") or []}
        looks = draft.get("looks") or {}
        looks = {**looks, "rooms": {r: k for r, k in (looks.get("rooms") or {}).items() if r in pages}}
        self._check_looks(looks, draft["layout"])
        saved = self.save_layout(panel_id, draft["layout"])
        self.save_looks(panel_id, looks, True)
        self.delete_draft(panel_id)
        return saved

    def get_layout(self, panel_id: str) -> dict | None:
        f = self._layout_file(panel_id)
        layout = read_json(f)
        if layout is None:
            return None
        if not is_current(layout) or "panel" in layout:
            # Upgraded once, same version: the panel takes it for the change it is not.
            # Display settings move to the panel configuration.
            try:
                layout = self._move_display_settings(panel_id, upgrade(layout))
            except (LayoutTooNew, LayoutTooOld) as e:
                # Kept beside, unread: the panel's own copy can come back in its place.
                log.warning("panel %s: layout set aside: %s", panel_id, e)
                f.replace(f.with_suffix(".unread"))
                return None
            self._write(f, layout)
        return layout

    def _move_display_settings(self, panel_id: str, layout: dict) -> dict:
        """A layout's own display settings (lang, theme, screensaver) become the panel's
        configuration the first time; after that the configuration is the only source."""
        panel = layout.pop("panel", None) or {}
        overrides = {k: panel[k] for k in DISPLAY if k in panel}
        if overrides and not self._config_file(panel_id).exists():
            self.save_panel_config(panel_id, {**panel_config.new_panel(), "overrides": overrides})
        return layout

    def save_layout(self, panel_id: str, layout: dict) -> dict:
        """Stores a new revision. Its version is above both the stored and the submitted one."""
        current = self.get_layout(panel_id)
        layout = without_lost_rooms(self._move_display_settings(panel_id, readable(layout)))
        validate_layout(layout)
        version = max(layout.get("version", 1), current["version"] if current else 0) + 1
        saved = {**layout, "version": version}
        self._write(self._layout_file(panel_id), saved)
        return saved

    def drop_entity(self, entity_id: str) -> list[str]:
        """[entity_id] off every panel's cards, sent and drafted: one deleted from the project (a scene).
        A card that has none left, or fewer than it needs, goes. The panels whose sent layout changed."""
        def bare(layout: dict) -> dict | None:
            """None: it was not there."""
            if entity_id not in layout_entities(layout):
                return None

            def left(cards: list) -> list:
                out = []
                for c in cards:
                    if entity_id in c.get("entities", []):
                        ids = [e for e in c["entities"] if e != entity_id]
                        # Two scenes in a row are the least of it: one left is a scene's own card.
                        if c.get("card") == "scene.bar" and len(ids) == 1:
                            c = {**c, "card": "scene"}
                        elif len(ids) < CARDS.get(c.get("card"), {}).get("entities", {}).get("min", 1):
                            continue
                        c = {**c, "entities": ids}
                    out.append(c)
                return out

            out = {**layout, "pages": [{**p, "cards": left(p.get("cards", []))} for p in layout.get("pages", [])]}
            if layout.get("dashboard"):
                out["dashboard"] = {**layout["dashboard"], "cards": left(layout["dashboard"].get("cards", []))}
            return out

        changed = []
        for pid in self.panels:
            sent, draft = self.get_layout(pid), self.get_draft(pid)
            base = (draft or {}).get("base_version")
            if sent is not None and (without := bare(sent)) is not None:
                version = self.save_layout(pid, without)["version"]
                changed.append(pid)
                # A draft made from the layout sent goes on from this one.
                base = version if base == sent.get("version") else base
            if draft is not None:
                without = bare(draft["layout"])
                if without is not None or base != draft.get("base_version"):
                    self.save_draft(pid, without or draft["layout"], base, draft.get("looks"))
        return changed

    # ---- edits made on the panel ----

    def role_for(self, panel_id: str, pin: str | None) -> str:
        """Who is editing on the panel, from the PIN it sent. Until an installer PIN is set
        the panel is in setup and counts as the installer."""
        eff = self.effective_config(panel_id)
        if eff["installer_pin"] is None:
            return "installer"
        return self._pin_role(panel_id, pin, eff) if pin else "guest"

    def pin_refused(self, panel_id: str, pin: str | None) -> str | None:
        """Why [pin] does not open what asks for one on this panel, or None: the user's or the
        installer's does. With neither set nothing opens: it is never open without a word."""
        eff = self.effective_config(panel_id)
        if eff["installer_pin"] is None and eff["user_pin"] is None:
            return "pin_none"
        if not pin:
            return "pin_needed"
        if self._pin_role(panel_id, pin, eff) != "guest":
            return None
        return "pin_locked" if self.pin_lock_s(panel_id) else "pin_wrong"

    def pin_lock_s(self, panel_id: str) -> int:
        """How long the panel's PINs count for nothing still, after too many wrong ones."""
        return max(0, math.ceil(self._locked.get(panel_id, 0) - time.monotonic()))

    def _pin_role(self, panel_id: str, pin: str, eff: dict) -> str:
        now = time.monotonic()
        if self._locked.get(panel_id, 0) > now:
            return "guest"
        # The PINs set are in the key: a PIN changed is checked again.
        key = hmac.new(self._pin_key, json.dumps([panel_id, pin, eff["installer_pin"], eff["user_pin"]]).encode(),
                       hashlib.sha256).digest()
        role = self._roles.get(key)
        if role is None:
            role = ("installer" if verify_pin(pin, eff["installer_pin"])
                    else "user" if verify_pin(pin, eff["user_pin"]) else "guest")
            if len(self._roles) >= 256:
                self._roles.clear()
            self._roles[key] = role
        if role == "guest":
            # Different wrong PINs in the last PIN_LOCK_S: the same one sent again counts once.
            wrong = {k: t for k, t in self._wrong.get(panel_id, {}).items() if now - t < PIN_LOCK_S}
            wrong[key] = now
            self._wrong[panel_id] = wrong
            if len(wrong) >= PIN_TRIES:
                self._locked[panel_id] = now + PIN_LOCK_S
                del self._wrong[panel_id]
                log.warning("panel %s: %d wrong PINs in %d s, its PINs count for nothing for %d s",
                            panel_id, PIN_TRIES, PIN_LOCK_S, PIN_LOCK_S)
        return role

    def save_display_for_all(self, display: dict, allowed: tuple = DISPLAY) -> int:
        """Settings for every panel: the project's, and no panel keeps its own value for them any
        more. [allowed]: the display settings from a panel; any of SETTINGS from the add-on's
        page. Returns how many panels had their own value replaced."""
        keys = [k for k in allowed if k in display]
        site = self.get_site()
        defaults = dict(site.get("defaults") or {})
        for key in keys:
            defaults[key] = display[key]
        self.save_site({**site, "defaults": defaults})
        replaced = 0
        for pid in self.panels:
            doc = self.get_panel_config(pid)
            overrides = dict(doc.get("overrides") or {})
            if any(k in overrides for k in keys):
                replaced += 1
                for k in keys:
                    overrides.pop(k, None)
                self.save_panel_config(pid, {**doc, "overrides": overrides})
        return replaced

    def name_floor(self, panel_id: str, floor_id: str, name: str, everywhere: bool, icon: str | None = None) -> None:
        """A floor's name and icon on this panel, or the project's (and no panel keeps its own).
        Blank goes back to HA's; an icon of None stays as it is."""
        values = {"floor_names": name.strip()[:40]}
        if icon is not None:
            values["floor_icons"] = icon.strip()

        def put(settings: dict) -> dict:
            settings = dict(settings or {})
            for key, value in values.items():
                given = dict(settings.get(key) or {})
                if value:
                    given[floor_id] = value
                else:
                    given.pop(floor_id, None)
                settings[key] = given
            return settings

        if everywhere:
            site = self.get_site()
            self.save_site({**site, "defaults": put(site.get("defaults"))})
            for pid in self.panels:
                doc = self.get_panel_config(pid)
                overrides = dict(doc.get("overrides") or {})
                if any(floor_id in (overrides.get(k) or {}) for k in values):
                    for k in values:
                        overrides[k] = {f: v for f, v in (overrides.get(k) or {}).items() if f != floor_id}
                    self.save_panel_config(pid, {**doc, "overrides": overrides})
        else:
            doc = self.get_panel_config(panel_id)
            self.save_panel_config(panel_id, {**doc, "overrides": put(doc.get("overrides"))})

    def save_display_from_panel(self, panel_id: str, display: dict, before: dict | None = None) -> dict:
        """Theme, language and screensaver changed on the panel: stored as this panel's own
        settings, so the add-on shows them too. The gateway checked the display permission with
        the PIN the panel sent (docs/audit-9-security.md, item 6).
        [before]: what the panel had of each when the change was made. One that changed since (in
        the add-on, while the panel was away) stays as it is now: the newer wins
        (docs/audit-6-settings.md, item 5)."""
        if isinstance(before, dict):
            now = self.effective_config(panel_id)
            kept = [k for k in display if k in before and now.get(k) != before[k]]
            if kept:
                log.info("panel %s: %s changed meanwhile, kept as it is", panel_id, ", ".join(kept))
            display = {k: v for k, v in display.items() if k not in kept}
        doc = self.get_panel_config(panel_id)
        overrides = dict(doc.get("overrides") or {})
        for key in ("lang", "theme", "home_title"):
            if key in display:
                overrides[key] = display[key]
        if "screensaver" in display:
            overrides["screensaver"] = {**(overrides.get("screensaver") or {}), **display["screensaver"]}
        return self.save_panel_config(panel_id, {**doc, "overrides": overrides})

    def save_from_panel(self, panel_id: str, layout: dict, pin: str | None, known: set[str] | None = None,
                        looks: dict | None = None, members: set[str] = frozenset()) -> dict:
        """A layout edited on the panel: only changes the role may make (access.py), and only
        devices HA has ([known]: every entity HA has now; None when HA cannot say, then not
        checked). A panel with no layout yet is checked as an edit of an empty one, and keeps
        only HA's devices: a panel moved from another HA brings none of that one's. An edit
        begun on an older version than the stored one (the designer sent one meanwhile) is
        refused: LayoutConflict, nothing of the newer one lost.
        [looks]: those chosen with it (save_looks), of this panel's devices, [members] of its Home
        Assistant groups among them, and rooms."""
        current = self.get_layout(panel_id)
        sent = layout.get("version")
        if current is not None and isinstance(sent, int) and sent < current.get("version", 0):
            raise LayoutConflict(current)
        if current is None:
            layout = readable(layout)
            if known is not None:
                before = layout_entities(layout)
                layout = only_known(layout, known)
                dropped = before - layout_entities(layout)
                if dropped:
                    log.info("panel %s: first layout without devices this HA does not have: %s",
                             panel_id, ", ".join(sorted(dropped)[:5]))
        base = current if current is not None else {"pages": [], "dashboard": None, "floors": []}
        edited = {k: v for k, v in readable(layout).items() if k != "panel"}
        eff = self.effective_config(panel_id)
        allowed = {a["package"] for a in eff.get("apps", [])}
        sources = set(eff.get("sources", {}).values())
        caps = role_caps(eff, self.role_for(panel_id, pin))
        check_panel_edit(base, edited, caps, allowed, sources)
        self._check_looks(looks, edited)
        looks = looks or {}
        if looks.get("devices") and not caps & {"edit_cards", "devices"}:
            raise EditRefused("changing a device's look is not allowed on this panel")
        foreign = set(looks.get("devices") or {}) - layout_entities(edited) - members
        if foreign:
            raise EditRefused(f"not on this panel: {', '.join(sorted(foreign)[:5])}")
        if looks.get("rooms") and "rooms" not in caps:
            raise EditRefused("changing a room's picture needs the rooms permission")
        if known is not None:
            new = layout_entities(edited) - layout_entities(base)
            missing = sorted(new - known)
            if missing:
                raise EditRefused(f"not in this Home Assistant: {', '.join(missing[:5])}")
        saved = self.save_layout(panel_id, layout)
        self.save_looks(panel_id, looks, "project" in caps)
        return saved
