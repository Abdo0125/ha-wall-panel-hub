"""A panel's own settings, edited on the panel itself with the panel permission (docs/parity.md,
phase 4a): its name and place, the return time from other apps, the allowed apps, the
permissions of each role, its own PINs, and unpairing. The add-on edits the same things."""

from .access import role_caps
from .config import DEFAULT_ACCESS, DEFAULTS, ConfigInvalid
from .pins import hash_pin
from .room_menu import Unknown
from .store import Store

ROLES = ("guest", "user", "installer")
# Each role above the one before it.
RANK = {role: i for i, role in enumerate(ROLES)}
# Every permission there is, in the add-on's order.
ALL_CAPS = list(dict.fromkeys(c for caps in DEFAULT_ACCESS.values() for c in caps))


class Refused(Exception):
    """A change this panel's role may not make; the message says why."""


def allowed(store: Store, panel_id: str, pin: str | None) -> str:
    """The role at the panel, if it holds the panel permission."""
    role = store.role_for(panel_id, pin)
    if "panel" not in role_caps(store.effective_config(panel_id), role):
        raise Refused("this needs the panel permission")
    return role


def get(store: Store, panel_id: str, areas: list[dict], installed: list[dict], role: str = "installer") -> dict:
    """What the page shows: the panel's own values, and what they fall back to. [role]: who opened
    it, for the roles whose permissions it shows to change."""
    panel = store.panels[panel_id]
    doc = store.get_panel_config(panel_id)
    eff = store.effective_config(panel_id)
    site = store.get_site()
    return {
        "name": panel.name,
        "area_id": panel.area_id,
        "areas": [{"id": a["id"], "name": a["name"]} for a in areas],
        "app_return_seconds": (doc.get("overrides") or {}).get("app_return_seconds"),
        "project_app_return_seconds": (site.get("defaults") or {}).get("app_return_seconds", 300),
        # The full lock, on a panel whose app is the device owner (docs/kiosk-plan.md, K3).
        "kiosk_lock": (doc.get("overrides") or {}).get("kiosk_lock"),
        "project_kiosk_lock": (site.get("defaults") or {}).get("kiosk_lock", DEFAULTS["kiosk_lock"]),
        "maintenance_minutes": (doc.get("overrides") or {}).get("maintenance_minutes"),
        "project_maintenance_minutes": (site.get("defaults") or {}).get("maintenance_minutes", DEFAULTS["maintenance_minutes"]),
        "adb_open": (doc.get("overrides") or {}).get("adb_open"),
        "project_adb_open": (site.get("defaults") or {}).get("adb_open", DEFAULTS["adb_open"]),
        "apps": list(doc.get("apps") or []),
        "installed_apps": installed,
        "access": eff["access"],
        "caps": ALL_CAPS,
        # The roles [role] changes, lowest first: the panel shows those only.
        "roles": [r for r in ROLES if r in below(role)],
        "installer_pin_own": bool(doc.get("installer_pin")),
        "user_pin_own": bool(doc.get("user_pin")),
        "project_installer_pin": bool(site.get("installer_pin")),
    }


def below(role: str) -> set[str]:
    """The roles whose permissions and PIN [role] changes: those under it; every role for the
    installer (docs/audit-6-settings.md, item 1)."""
    return set(ROLES) if role == "installer" else {r for r in ROLES if RANK[r] < RANK[role]}


def update(store: Store, panel_id: str, role: str, changes: dict, area_ids: set[str]) -> bool:
    """Applies what was changed. No role takes the panel permission away from itself here:
    the way back would be lost on this panel (the add-on can still). Returns whether every
    panel's settings changed (a room's icon, with the project permission)."""
    name = str(changes.get("name") or "").strip()[:60]
    if "name" in changes and not name:
        raise Refused("a panel needs a name")
    area = changes.get("area_id") or None
    if area is not None and area not in area_ids:
        raise Refused("unknown room")
    doc = store.get_panel_config(panel_id)
    # Own values, or None for the project's (the schema checks them on save).
    for key, kind in (("app_return_seconds", int), ("kiosk_lock", bool), ("maintenance_minutes", int), ("adb_open", bool)):
        if key not in changes:
            continue
        overrides = dict(doc.get("overrides") or {})
        value = changes[key]
        if value is None:
            overrides.pop(key, None)
        elif kind is bool:
            if not isinstance(value, bool):
                raise Refused(f"{key} is true or false")
            overrides[key] = value
        else:
            overrides[key] = int(value)
        doc["overrides"] = overrides
    if "apps" in changes:
        doc["apps"] = list(changes["apps"] or [])
    if "access" in changes:
        access = changes["access"] or {}
        if not isinstance(access, dict) or not access or not set(access) <= set(ROLES):
            raise Refused("access is guest, user and installer")
        before = store.effective_config(panel_id)["access"]
        # A role not sent keeps its permissions (apps up to 0.46.3 left out one at its defaults).
        asked = {r: [c for c in dict.fromkeys(access.get(r, before.get(r, []))) if c in ALL_CAPS] for r in ROLES}
        # A role changes the roles below it, and in them only the permissions it holds itself:
        # the rest stays as it was (no one gives themselves or another the project, or takes the
        # installer's permissions away).
        mine = role_caps(store.effective_config(panel_id), role)
        mine_below = {r: mine if r in below(role) else set() for r in ROLES}
        clean = {r: [c for c in ALL_CAPS if (c in asked[r] if c in mine_below[r] else c in before.get(r, []))] for r in ROLES}
        if "panel" not in clean[role]:
            raise Refused("you would lose the panel permission on this panel; change it from the add-on")
        doc["access"] = clean
        doc["access_known"] = ALL_CAPS
    store.save_panel_config(panel_id, doc)  # validated first: ConfigInvalid, and nothing changed
    if "name" in changes:
        store.rename(panel_id, name)
    if "area_id" in changes:
        store.place(panel_id, area)
    try:
        if "menu_rooms" in changes:
            store.set_menu_rooms(panel_id, changes["menu_rooms"])
        icon = changes.get("room_icon")
        if isinstance(icon, dict):
            project = "project" in role_caps(store.effective_config(panel_id), role)
            return store.set_room_icon(panel_id, str(icon.get("room") or ""), icon.get("icon"), project)
    except Unknown as e:
        raise Refused(str(e)) from e
    return False


def set_pin(store: Store, panel_id: str, which: str, new_pin: str | None, role: str = "installer") -> None:
    """This panel's own PIN for a role (hashed here, never kept as typed), or None for the project's.
    The installer's PIN is changed by the installer only."""
    if which not in ("installer", "user"):
        raise Refused("role must be installer or user")
    if which == "installer" and role != "installer":
        raise Refused("only the installer changes the installer PIN")
    if which == "user" and role == "guest":
        raise Refused("only the user or the installer changes the user PIN")
    doc = store.get_panel_config(panel_id)
    if new_pin:
        doc[f"{which}_pin"] = hash_pin(str(new_pin))
    else:
        doc.pop(f"{which}_pin", None)
    store.save_panel_config(panel_id, doc)


__all__ = ["Refused", "ConfigInvalid", "allowed", "get", "update", "set_pin"]
