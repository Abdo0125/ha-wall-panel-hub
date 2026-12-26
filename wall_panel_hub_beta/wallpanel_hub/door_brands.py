"""What the hub knows of each make of door station (docs/intercom-devices-plan.md): its video's
addresses, its picture, and the request that opens it, all made from the door's address and one
user name and password. Both the add-on's page and the panel's settings take the makes from here.

Where each comes from:
- Dahua: RTSP and its streams from Dahua's own wiki (RTSP via VLC); accessControl.cgi from its HTTP API.
- Akuvox: both ways to open and both streams from Akuvox's knowledge base.
- Hikvision: RTSP from Hikvision's support site; opening by ISAPI as its users report it (Hikvision
  publishes none for door stations): not on every model.
"""

import re
from dataclasses import dataclass
from urllib.parse import quote

ADDRESS = re.compile(r"(https?://)?([A-Za-z0-9.-]{1,253})(:\d{1,5})?/?")


@dataclass(frozen=True)
class Request:
    """One request to a door station; [body] with its type for those that take one."""
    path: str
    method: str = "GET"
    body: str | None = None
    type: str | None = None


@dataclass(frozen=True)
class Brand:
    id: str
    name: str
    # Its streams' paths on RTSP, and its picture's; None: not known, the installer gives a link.
    main: str | None = None
    sub: str | None = None
    still: Request | None = None
    # What opens lock {n}: tried in order, the next only when the door does not know the one before.
    opens: tuple[Request, ...] = ()
    # Most installers leave the door on its own call server, its indoor monitors going on as they
    # were, the hub one more of them.
    own_server: bool = False
    # The account an indoor monitor usually has there, and the door's own number.
    account: str = ""
    number: str = ""
    # How the main monitor's account ends. Its other monitors take their settings from that one by the
    # make's own protocol, which the hub does not speak: with one of them as the main monitor, a real
    # door heard nobody (docs/audit-2-intercom.md). So the hub is to be the main one.
    main_monitor: str = ""


BRANDS = {b.id: b for b in (
    Brand("dahua", "Dahua",
          main="/cam/realmonitor?channel=1&subtype=0", sub="/cam/realmonitor?channel=1&subtype=1",
          still=Request("/cgi-bin/snapshot.cgi?channel=1"),
          opens=(Request("/cgi-bin/accessControl.cgi?action=openDoor&channel={n}&UserID=101&Type=Remote"),),
          own_server=True, account="9901#0", number="8001", main_monitor="#0"),
    Brand("akuvox", "Akuvox",
          main="/live/ch00_0", sub="/live/ch00_1",
          # The form every firmware takes, high security on or off; then the older one, off only.
          opens=(Request("/fcgi/OpenDoor?action=OpenDoor&DoorNum={n}"),
                 Request("/fcgi/do?action=OpenDoor&UserName={user}&Password={password}&DoorNum={n}"))),
    Brand("hikvision", "Hikvision",
          main="/Streaming/Channels/101", sub="/Streaming/Channels/102",
          still=Request("/ISAPI/Streaming/channels/101/picture"),
          opens=(Request("/ISAPI/AccessControl/RemoteControl/door/{n}", "PUT",
                         "<RemoteControlDoor><cmd>open</cmd></RemoteControlDoor>", "application/xml"),)),
    Brand("other", "SIP"),
)}
LOCKS = (1, 2)


def host_of(address: str) -> str:
    """The door's name or IP, without http:// and port."""
    m = ADDRESS.fullmatch(address or "")
    return m.group(2) if m else ""


def base_url(address: str) -> str:
    m = ADDRESS.fullmatch(address or "")
    return f"{m.group(1) or 'http://'}{m.group(2)}{m.group(3) or ''}" if m else ""


def stream(station: dict, sub: bool = False) -> str | None:
    """The RTSP address of a door's stream, signed in: a secret, for the hub's own use."""
    brand = BRANDS.get(station.get("brand") or "")
    path = (brand.sub if sub else brand.main) if brand else None
    host = host_of(station.get("address") or "")
    if not path or not host:
        return None
    user, password = station.get("user") or "", station.get("password") or ""
    sign = f"{quote(user, safe='')}:{quote(password, safe='')}@" if user else ""
    return f"rtsp://{sign}{host}:554{path}"


def still(station: dict) -> str | None:
    """The address of the door's picture now (signed in apart: door_open.request)."""
    brand = BRANDS.get(station.get("brand") or "")
    base = base_url(station.get("address") or "")
    return base + brand.still.path if brand and brand.still and base else None


def openings(station: dict, lock: int) -> list[tuple[str, Request]]:
    """(address, request) of each way to open [lock], in the order they are tried."""
    brand = BRANDS.get(station.get("brand") or "")
    base = base_url(station.get("address") or "")
    if not brand or not base:
        return []
    fill = {"n": lock, "user": quote(station.get("user") or "", safe=""), "password": quote(station.get("password") or "", safe="")}
    return [(base + r.path.format(**fill), r) for r in brand.opens]


def offered() -> list[dict]:
    """The makes as the add-on's page and the panel's settings offer them."""
    return [{"id": b.id, "name": b.name, "video": b.main is not None, "opens": bool(b.opens),
             "own_server": b.own_server, "account": b.account, "number": b.number,
             "main_monitor": b.main_monitor} for b in BRANDS.values()]
