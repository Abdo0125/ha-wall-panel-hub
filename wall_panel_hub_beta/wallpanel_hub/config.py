"""Panel configuration (schema/config.schema.json): behaviour and security, apart from the layout.

The add-on keeps one site document and one document per panel; a panel receives the
effective merge: its own value where set, else the site's, else the built-in default.
"""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

_SCHEMA = json.loads((Path(__file__).parent / "schema" / "config.schema.json").read_text(encoding="utf-8"))


def _validator(name: str) -> Draft202012Validator:
    return Draft202012Validator({**_SCHEMA, "$ref": f"#/$defs/{name}"})


_VALIDATORS = {name: _validator(name) for name in ("site", "panel", "effective")}


class ConfigInvalid(ValueError):
    pass


def validate(kind: str, doc: dict) -> None:
    errors = sorted(_VALIDATORS[kind].iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        where = "/".join(str(p) for p in first.path) or "(root)"
        raise ConfigInvalid(f"{where}: {first.message}")


DEFAULTS = {
    "lang": "en",
    "theme": "light",
    "screensaver": {"idle_seconds": 60, "dim_brightness": 10, "style": "sky", "weather": True, "moon": True},
    "app_return_seconds": 300,
    # Full lock and its maintenance time, where the app is the device owner (docs/kiosk-plan.md, K3).
    "kiosk_lock": True,
    "maintenance_minutes": 10,
    # adb closed after a device owner panel's setup, maintenance opens it (K4).
    "adb_open": False,
    "home_title": "",
}

# The user may not reorder unless the installer allows it for a panel. connection, display,
# brightness and system are the pages of the panel's settings screen. rooms, devices, panel and
# project: what the add-on edits, from the panel too (docs/parity.md); the installer's by default.
DEFAULT_ACCESS = {
    "guest": ["control", "apps"],
    "user": ["control", "apps", "edit_cards", "dashboard", "add_widgets", "brightness"],
    "installer": ["control", "apps", "edit_cards", "reorder", "dashboard", "add_widgets", "connection", "display", "brightness", "system",
                  "rooms", "devices", "panel", "project"],
}
SETTINGS_PAGES = ["connection", "display", "brightness", "system"]
# What the add-on offered before access_known was saved with the access (up to 0.11.0).
KNOWN_BEFORE = ["control", "apps", "edit_cards", "reorder", "settings"] + SETTINGS_PAGES


def _caps(caps: list) -> list:
    """The older "settings" becomes the settings pages; apps up to 0.5.0 still read "settings"."""
    out = [c for c in caps if c != "settings"]
    if "settings" in caps:
        out += [c for c in SETTINGS_PAGES if c not in out]
    if "connection" in out:
        out.append("settings")
    return out


def new_site() -> dict:
    return {"version": 1, "installer_pin": None, "user_pin": None, "defaults": {}, "looks_gathered": True}


def new_panel() -> dict:
    return {"version": 1}


def _setting(key: str, panel: dict, site: dict):
    for source in (panel.get("overrides") or {}, site.get("defaults") or {}):
        if key in source:
            return source[key]
    return DEFAULTS[key]


# A floor added on a panel, not in HA: its id starts with this, its name is all it has.
CUSTOM_FLOOR = "wp_"


def _floors(site: dict, panel: dict) -> list:
    """HA's floors, each under the name and icon given to it: this panel's, else the project's,
    else HA's. Then the floors added on the panels (CUSTOM_FLOOR ids named there), with no area."""
    def given(key: str) -> dict:
        return {**((site.get("defaults") or {}).get(key) or {}), **((panel.get("overrides") or {}).get(key) or {})}
    names, icons = given("floor_names"), given("floor_icons")
    ha = site.get("floors") or []
    known = {f["id"] for f in ha}
    added = [{"id": fid, "name": name, "areas": []} for fid, name in names.items()
             if fid.startswith(CUSTOM_FLOOR) and fid not in known and name]
    return [{**f, "name": names.get(f["id"]) or f["name"], **({"icon": icons[f["id"]]} if icons.get(f["id"]) else {})}
            for f in ha + added]


def effective(site: dict, panel: dict, name: str) -> dict:
    screensaver = {
        k: (panel.get("overrides") or {}).get("screensaver", {}).get(k,
            (site.get("defaults") or {}).get("screensaver", {}).get(k, DEFAULTS["screensaver"][k]))
        for k in DEFAULTS["screensaver"]
    }
    saved = panel.get("access") or {}
    known = set(panel.get("access_known") or KNOWN_BEFORE)
    access = {}
    for role, defaults in DEFAULT_ACCESS.items():
        if role not in saved:
            access[role] = _caps(list(defaults))
            continue
        # A permission newer than the saved access takes its default instead of "off".
        caps = _caps(list(saved[role]))
        access[role] = caps + [c for c in defaults if c not in known and c not in caps]
    # Control is never taken away: a panel that cannot be used is a support call.
    for caps in access.values():
        if "control" not in caps:
            caps.insert(0, "control")
    out = {
        "version": site["version"] + panel["version"],
        "name": name,
        "lang": _setting("lang", panel, site),
        "theme": _setting("theme", panel, site),
        "screensaver": screensaver,
        "app_return_seconds": _setting("app_return_seconds", panel, site),
        "kiosk_lock": _setting("kiosk_lock", panel, site),
        "maintenance_minutes": _setting("maintenance_minutes", panel, site),
        "adb_open": _setting("adb_open", panel, site),
        "home_title": _setting("home_title", panel, site),
        "installer_pin": panel.get("installer_pin") or site.get("installer_pin"),
        "user_pin": panel.get("user_pin") or site.get("user_pin"),
        "access": access,
        "apps": list(panel.get("apps") or []),
        "devices": dict(site.get("devices") or {}),
        "sources": dict(site.get("sources") or {}),
        "floors": _floors(site, panel),
    }
    validate("effective", out)
    return out
