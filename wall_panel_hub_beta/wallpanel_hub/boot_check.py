"""Whether a panel's boot logo could be ours: a look at its Android over adb (docs/kiosk-plan.md, 10).

The installer presses Check in the management page. The hub reads and changes nothing: fixed commands
(`getprop`, `ls` and `wm size`), never root, a remount, a restart or a file written. A fully locked panel
opens its adb for the look alone (adb_hold.py). It may ask once to allow this hub's adb, as for any adb. Putting the logo there is boot_logo.py.
"""

import asyncio
import re
import time

from .adb_hold import Held
from .provision import Failed, Invalid, address

# Where Android looks for its boot animation, first to last (AOSP's BootAnimation.cpp), then where
# makers put it.
FILES = tuple(f"{folder}/{name}.zip" for folder in (
    "/apex/com.android.bootanimation/etc", "/product/media", "/oem/media", "/system/media", "/vendor/media", "/odm/media")
    for name in ("bootanimation", "bootanimation-dark"))
# Left beside our logo (boot_logo.py): it says the file is ours.
MARK = ".dar-logo"
COMMANDS = ("getprop", "ls " + " ".join((*FILES, *(f + MARK for f in FILES))) + " 2>/dev/null", "wm size")
READY_WAIT_S = 6
ALLOW_WAIT_S = 60


def parse(props: str, files: str, size: str = "") -> dict:
    """What the commands say. "build": "open" (a maker's test build: adb may become root), "locked"
    (a shop build), or "unknown"; "guarded": the bootloader is locked, so Android checks its files as it
    starts (None: not said). "ours": our logo is there. "screen": its pixels, as the panel starts."""
    p = dict(re.findall(r"^\[([^\]]+)\]: \[([^\]]*)\]", props, re.M))
    kind, debuggable = p.get("ro.build.type", ""), p.get("ro.debuggable", "")
    build = "open" if debuggable == "1" or kind in ("userdebug", "eng") else "locked" if kind == "user" or debuggable == "0" else "unknown"
    state, flash, verified = (p.get(f"ro.boot.{k}", "") for k in ("vbmeta.device_state", "flash.locked", "verifiedbootstate"))
    guarded = (False if state == "unlocked" or flash == "0" or verified == "orange"
               else True if state == "locked" or flash == "1" or verified in ("green", "yellow") else None)
    screen = re.search(r"Physical size: (\d+)x(\d+)", size)
    found = files.split()
    return {
        "build": build, "type": kind, "debuggable": debuggable, "guarded": guarded, "verified": verified,
        "model": f"{p.get('ro.product.manufacturer', '')} {p.get('ro.product.model', '')}".strip(),
        "android": p.get("ro.build.version.release", ""), "firmware": p.get("ro.build.display.id", ""),
        "files": [f for f in found if f in FILES],
        "ours": any(f + MARK in found for f in FILES),
        "screen": [int(screen[1]), int(screen[2])] if screen else None,
    }


async def look(provisioner, text: str, held: Held | None = None) -> dict:
    """[check] of the panel whose address the installer sent; Invalid when it is none, or is being set up."""
    serial = "{}:{}".format(*address(text))
    if any(j.state == "running" and j.address == serial for j in provisioner.jobs.values()):
        raise Invalid("this panel is being set up now")
    async with provisioner.looking:
        return await check(provisioner.adb, serial, held)


async def _reach(adb, serial: str, wait: float) -> None:
    """Something answers as adb at [serial], within [wait] s where it is still opening."""
    until = time.monotonic() + wait
    while True:
        out = await adb.run("connect", serial, timeout=15)
        if "connected to" in out or "authenticate" in out:
            return
        if time.monotonic() >= until:
            raise Failed("closed" if re.search(r"refused|10061", out) else "unreachable", out.splitlines()[-1] if out else "")
        await asyncio.sleep(1)


async def connect(adb, serial: str, held: Held | None = None, asking=lambda: None) -> None:
    """The link to the panel at [serial] ("ip:port"), or Failed: closed (nothing listens there),
    unreachable, not_allowed (it asks to allow this hub), timeout, no_adb. A panel [held] for this gets
    the time to open its adb. [asking] is called when Android asks on the panel to allow this hub."""
    held = held or Held()
    await _reach(adb, serial, held.wait)
    started, asked = time.monotonic(), False
    while True:
        state = await adb.run("-s", serial, "get-state", timeout=10)
        if state.strip() == "device":
            break
        unknown = "unauthorized" in state
        if time.monotonic() - started > (ALLOW_WAIT_S if unknown or asked else READY_WAIT_S):
            raise Failed("not_allowed" if unknown else "unreachable", state)
        if unknown and not asked:
            asked = True
            asking()
            if held.works:
                # The lock hid the question, and Android waits for its answer: asked anew, seen this time.
                await disconnect(adb, serial)
                await held.ask()
                await _reach(adb, serial, held.wait)
        await asyncio.sleep(1)
    if asked:
        await held.open()


async def disconnect(adb, serial: str) -> None:
    """The hub keeps no link to the panel."""
    try:
        await adb.run("disconnect", serial, timeout=10)
    except Failed:
        pass


async def read(adb, serial: str) -> dict:
    said = [await adb.shell(serial, c, timeout=20) for c in COMMANDS]
    found = parse(*said)
    if not found["android"]:
        raise Failed("no_answer", said[0].splitlines()[-1] if said[0] else "")
    return found


async def check(adb, serial: str, held: Held | None = None) -> dict:
    """The look at the panel at [serial], or Failed as [connect] says, or no_answer."""
    try:
        await connect(adb, serial, held)
        return await read(adb, serial)
    finally:
        await disconnect(adb, serial)
