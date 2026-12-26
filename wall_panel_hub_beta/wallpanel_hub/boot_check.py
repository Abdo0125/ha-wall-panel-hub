"""Whether a panel's boot logo could be ours: a look at its Android over adb (docs/kiosk-plan.md, 10).

The installer presses Check in the management page. The hub reads and changes nothing: two fixed
commands (`getprop` and `ls`), never root, a remount, a restart or a file written. The panel may ask
once to allow this hub's adb, as for any adb.
"""

import asyncio
import re

from .provision import Failed, Invalid, address

# Where Android looks for its boot animation, first to last (AOSP's BootAnimation.cpp), then where
# makers put it.
FILES = tuple(f"{folder}/{name}.zip" for folder in (
    "/apex/com.android.bootanimation/etc", "/product/media", "/oem/media", "/system/media", "/vendor/media", "/odm/media")
    for name in ("bootanimation", "bootanimation-dark"))
COMMANDS = ("getprop", "ls " + " ".join(FILES))
READY_WAIT_S = 6


def parse(props: str, files: str) -> dict:
    """What the two commands say. "build": "open" (a maker's test build: adb may become root), "locked"
    (a shop build), or "unknown"; "guarded": the bootloader is locked, so Android checks its files as it
    starts (None: not said)."""
    p = dict(re.findall(r"^\[([^\]]+)\]: \[([^\]]*)\]", props, re.M))
    kind, debuggable = p.get("ro.build.type", ""), p.get("ro.debuggable", "")
    build = "open" if debuggable == "1" or kind in ("userdebug", "eng") else "locked" if kind == "user" or debuggable == "0" else "unknown"
    state, flash, verified = (p.get(f"ro.boot.{k}", "") for k in ("vbmeta.device_state", "flash.locked", "verifiedbootstate"))
    guarded = (False if state == "unlocked" or flash == "0" or verified == "orange"
               else True if state == "locked" or flash == "1" or verified in ("green", "yellow") else None)
    return {
        "build": build, "type": kind, "debuggable": debuggable, "guarded": guarded, "verified": verified,
        "model": f"{p.get('ro.product.manufacturer', '')} {p.get('ro.product.model', '')}".strip(),
        "android": p.get("ro.build.version.release", ""), "firmware": p.get("ro.build.display.id", ""),
        "files": [f for f in files.split() if f in FILES],
    }


async def look(provisioner, text: str) -> dict:
    """[check] of the panel whose address the installer sent; Invalid when it is none, or is being set up."""
    serial = "{}:{}".format(*address(text))
    if any(j.state == "running" and j.address == serial for j in provisioner.jobs.values()):
        raise Invalid("this panel is being set up now")
    async with provisioner.looking:
        return await check(provisioner.adb, serial)


async def check(adb, serial: str) -> dict:
    """The look at the panel at [serial] ("ip:port"), or Failed: closed (nothing listens there),
    unreachable, not_allowed (it asks to allow this hub), timeout, no_adb, no_answer."""
    try:
        out = await adb.run("connect", serial, timeout=15)
        if "connected to" not in out:
            last = out.splitlines()[-1] if out else ""
            if "authenticate" in out:
                raise Failed("not_allowed", last)
            raise Failed("closed" if re.search(r"refused|10061", out) else "unreachable", last)
        for _ in range(READY_WAIT_S):
            state = await adb.run("-s", serial, "get-state", timeout=10)
            if state.strip() == "device":
                break
            await asyncio.sleep(1)
        else:
            raise Failed("not_allowed" if "unauthorized" in state else "unreachable", state)
        props, files = [await adb.shell(serial, c, timeout=20) for c in COMMANDS]
        found = parse(props, files)
        if not found["android"]:
            raise Failed("no_answer", props.splitlines()[-1] if props else "")
        return found
    finally:
        # The hub keeps no link to the panel.
        try:
            await adb.run("disconnect", serial, timeout=10)
        except Failed:
            pass
