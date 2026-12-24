"""Adding and changing the intercom's devices one at a time, doors, monitors and phones: the same
for the add-on's page and for a panel's settings (docs/intercom-devices-plan.md). Who may is
checked by each of them (web.py, project_settings.allowed)."""

import logging

from . import door_brands, door_video
from .intercom import EVERYONE, OPENER, IntercomInvalid
from .intercom import addresses as own_addresses

log = logging.getLogger(__name__)


async def view(gateway, secrets: bool = False) -> dict:
    """The devices, and what a new one is chosen from. [secrets]: the add-on's page also gets the call
    password of a device on the hub's own server, to be typed in that device; a panel never does."""
    ic, store = gateway.intercom, gateway.store
    registered = await ic.registered()
    registrations = await ic.registrations()
    servers = {s["id"]: s for s in ic.servers}
    devices = []
    for target, x in ic.devices():
        found = ic.device_view(target, x)
        if target.startswith("door:"):
            found["linked"] = bool(registered.get(x["username"]))
            if secrets:
                found["password"] = x["password"]
                found["registered"] = registered.get(x["username"])
        else:
            found["linked"] = registrations.get(servers[x["via"]]["username"]) == "Registered"
        if secrets and (x.get("open") or {}).get("kind") == "http":
            found["open"]["url"] = x["open"]["url"]
        devices.append(found)
    cameras, openers = await _entities(gateway)
    return {
        "enabled": bool(ic.settings["enabled"]), "installed": bool(ic.binary), "running": ic.running(),
        "devices": devices,
        "brands": door_brands.offered(),
        "servers": [{"id": s["id"], "name": s["name"], "server": s["server"], "user": s["user"],
                     "linked": registrations.get(s["username"]) == "Registered"} for s in ic.servers],
        # What is typed in a device that registers with the hub.
        "sip": {"addresses": await own_addresses(), "port": ic.sip_port, "everyone": EVERYONE},
        "panels": [{"id": pid, "name": p.name, "number": ic.accounts.get(pid, {}).get("number")}
                   for pid, p in store.panels.items()],
        "cameras": cameras,
        "openers": openers,
        "video": bool(ic.video and ic.video.binary),
    }


async def _entities(gateway) -> tuple[list[dict], list[dict]]:
    """Home Assistant's cameras, and what may open a door there."""
    if gateway.catalog is None:
        return [], []
    try:
        entities = (await gateway.catalog.get())["entities"]
    except Exception:  # HA restarting: the rest still shows
        return [], []
    found = [{"entity_id": e["entity_id"], "name": e.get("name") or e["entity_id"]} for e in entities]
    return ([e for e in found if e["entity_id"].startswith("camera.")], [e for e in found if OPENER.fullmatch(e["entity_id"])])


async def _applied(gateway) -> None:
    await gateway.intercom.apply()
    # HA's doors follow (their devices, Open buttons).
    if gateway.speakers is not None:
        await gateway.speakers.changed()


async def save(gateway, wanted, who: str) -> str:
    """The device's target. Raises IntercomInvalid."""
    if not isinstance(wanted, dict):
        raise IntercomInvalid("a device is needed")
    target = gateway.intercom.save_device(wanted)
    log.info("%s %s the intercom's %s", who, "changed" if wanted.get("id") else "added", target)
    await _applied(gateway)
    return target


async def remove(gateway, target: str, who: str) -> None:
    """Raises KeyError for a device that is not there."""
    gateway.intercom.remove_device(target)
    log.info("%s removed the intercom's %s", who, target)
    await _applied(gateway)


async def check(gateway, wanted) -> dict:
    """What the door answers with what was entered, nothing saved and nothing opened."""
    if not isinstance(wanted, dict):
        raise IntercomInvalid("a device is needed")
    station, video = gateway.intercom.for_check(wanted)
    return await door_video.check(gateway.session, station, video)
