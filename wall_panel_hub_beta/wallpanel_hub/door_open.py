"""Opening a door from a panel (intercom.py, "open"): by its make (door_brands.py), by an address of
the door station's own (with its user name and password: Digest or Basic, as it asks), or by
a device of Home Assistant's (a lock, a switch, a script...). A code sent during the call
(DTMF) is sent by the panel itself."""

import hashlib
import logging
import os
import re

import aiohttp
from yarl import URL

from . import door_brands

log = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=10)
# What each kind of device does to open.
SERVICES = {
    "lock": "unlock", "switch": "turn_on", "input_boolean": "turn_on", "script": "turn_on",
    "button": "press", "input_button": "press", "cover": "open_cover",
}


class OpenFailed(Exception):
    pass


def digest(challenge: str, method: str, url: str, user: str, password: str, uri: str | None = None) -> str:
    fields = dict(re.findall(r'(\w+)="?([^",]*)"?', challenge))
    realm, nonce = fields.get("realm", ""), fields.get("nonce", "")
    uri = uri or re.sub(r"^https?://[^/]+", "", url) or "/"
    algorithm = fields.get("algorithm", "MD5")
    h = hashlib.sha256 if algorithm.upper().startswith("SHA-256") else hashlib.md5

    def hx(s: str) -> str:
        return h(s.encode()).hexdigest()

    ha1, ha2 = hx(f"{user}:{realm}:{password}"), hx(f"{method}:{uri}")
    parts = [f'username="{user}"', f'realm="{realm}"', f'nonce="{nonce}"', f'uri="{uri}"', f"algorithm={algorithm}"]
    if "auth" in fields.get("qop", "").split(","):
        cnonce, nc = os.urandom(8).hex(), "00000001"
        parts += [f'response="{hx(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}")}"', "qop=auth", f"nc={nc}", f'cnonce="{cnonce}"']
    else:
        parts.append(f'response="{hx(f"{ha1}:{nonce}:{ha2}")}"')
    if "opaque" in fields:
        parts.append(f'opaque="{fields["opaque"]}"')
    return "Digest " + ", ".join(parts)


async def request(session: aiohttp.ClientSession, method: str, url: str, user: str = "", password: str = "",
                  body: str | None = None, ctype: str | None = None, read: int = 0, given: bool = False) -> tuple[int, str, bytes]:
    """(status, type, the first [read] bytes) of a door station's answer; signed in as it asks when it
    answers 401. A door's certificate is its own, signed by no one: taken as it is, on the home
    network; an address the installer wrote out ([given]) is checked, and followed where it leads."""
    headers = {"Content-Type": ctype} if ctype else {}
    more = {} if given else {"ssl": False}

    # Sent as written: a password in it escaped the way it was made, and the address Digest signs.
    target = URL(url, encoded=not given)

    async def ask(auth: str | None):
        async with session.request(method, target, data=body, timeout=TIMEOUT, allow_redirects=given,
                                   headers={**headers, **({"Authorization": auth} if auth else {})}, **more) as resp:
            data = b""
            while read and len(data) < read and (part := await resp.content.read(read - len(data))):
                data += part
            asks = resp.headers.getall("WWW-Authenticate", [])
            return resp.status, asks, resp.headers.get("Content-Type", "").split(";")[0], data

    try:
        status, asks, kind, data = await ask(None)
        if status == 401 and user:
            challenge = next((a for a in asks if a.lower().startswith("digest")), "")
            auth = digest(challenge, method, url, user, password, uri=target.raw_path_qs) if challenge else aiohttp.BasicAuth(user, password).encode()
            status, _, kind, data = await ask(auth)
        return status, kind, data
    except (aiohttp.ClientError, TimeoutError, ValueError) as e:
        # Not the error's own text: it may name the address, which may hold a password.
        raise OpenFailed(f"the door did not answer ({type(e).__name__})") from None


async def by_address(session: aiohttp.ClientSession, url: str, user: str = "", password: str = "") -> None:
    """GET [url]; signed in as the door asks when it answers 401."""
    status, _, _ = await request(session, "GET", url, user, password, given=True)
    if status >= 300:
        raise OpenFailed(f"the door answered {status}")


async def by_brand(session: aiohttp.ClientSession, station: dict, lock: int) -> None:
    """[lock] of a door whose make the hub knows. A second way is tried only when the door said it
    has no such address, never after one it may have obeyed or a password it refused."""
    ways = door_brands.openings(station, lock)
    if not ways:
        raise OpenFailed("this door's make has no opening of its own")
    for url, r in ways:
        status, _, _ = await request(session, r.method, url, station.get("user") or "", station.get("password") or "", r.body, r.type)
        if status < 300:
            return
        if status not in (404, 405, 500, 501):
            break
    raise OpenFailed(f"the door answered {status}")


async def by_device(session: aiohttp.ClientSession, ha_http: str, auth: dict, entity_id: str) -> None:
    service = SERVICES.get(entity_id.split(".", 1)[0])
    if service is None:
        raise OpenFailed(f"{entity_id} cannot open")
    await call(session, ha_http, auth, entity_id, service)


async def call(session: aiohttp.ClientSession, ha_http: str, auth: dict, entity_id: str, service: str) -> None:
    """[service] of the device's own domain, on it alone."""
    try:
        async with session.post(f"{ha_http}/api/services/{entity_id.split('.', 1)[0]}/{service}", headers=auth,
                                json={"entity_id": entity_id}, timeout=TIMEOUT) as resp:
            if resp.status >= 300:
                raise OpenFailed(f"Home Assistant answered {resp.status}")
    except (aiohttp.ClientError, TimeoutError) as e:
        raise OpenFailed(f"Home Assistant did not answer: {e}") from e
