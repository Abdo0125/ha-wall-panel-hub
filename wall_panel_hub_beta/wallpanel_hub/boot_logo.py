"""Our logo on a panel's boot screen, in Android's place, over adb (docs/kiosk-plan.md, 10).

Only the installer's button starts it, never an update or the hub by itself. It works on a maker's
test build (userdebug), whose adb may become root, and only where the panel starts with changed files:

- A fully locked panel opens its adb for this job alone, through its restarts, and closes it as the job
  ends or fails (adb_hold.py). No touch on the panel, unless its Android asks to allow this hub.
- The maker's file is never lost. Android writes such a change in a layer over the partition where it
  can, and a file already there is kept beside ours ([KEPT]) until it is put back.
- A partition whose files Android verifies is touched only when the bootloader says it is unlocked: a
  locked one would not start any more. Then nothing was changed yet, and nothing is.
- The picture before Android's own (the maker's, in the boot partition) stays: a mistake there leaves a
  panel that does not start.

The page draws the picture for the panel's screen and sends it as a PNG; [archive] makes Android's boot
animation of it. Nothing the installer types reaches the panel's shell but a checked address.
"""

import asyncio
import base64
import binascii
import hashlib
import io
import json
import logging
import re
import struct
import time
import zipfile
import zlib
from pathlib import Path

from . import adb_hold, boot_check
from .provision import Failed, Invalid, address

log = logging.getLogger(__name__)

STEPS = ("connect", "read", "open", "write", "restart", "check")
MAX_PICTURE = 4 * 1024 * 1024
MAX_SIDE = 4096
KEPT = ".dar-original"
TEMP = "/data/local/tmp/dar-boot-logo.zip"
ROOT_WAIT_S = 30
BACK_WAIT_S = 300
AGAIN_WAIT_S = 30
POLL_S = 2
# Where a panel's Android looks, as its own library says; a maker may have added a place.
PLACE = re.compile(r"/[a-z0-9_]+(?:/[a-z0-9_.]+)*/bootanimation(?:-dark)?\.zip")


# ---- the picture ----

def picture(text) -> bytes:
    """The PNG the page drew, or Invalid: whole, 8 bits, and no larger than a screen."""
    try:
        data = base64.b64decode(str(text or "").removeprefix("data:image/png;base64,"), validate=True)
    except (binascii.Error, ValueError):
        raise Invalid("picture: a PNG") from None
    if len(data) > MAX_PICTURE:
        raise Invalid("picture: too large")
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise Invalid("picture: a PNG")
    at, kinds = 8, []
    while at + 12 <= len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        if data[at + 8 + size:at + 12 + size] != struct.pack(">I", zlib.crc32(kind + body)):
            break
        kinds.append(kind)
        at += 12 + size
        if kind == b"IEND":
            break
    if not kinds or kinds[0] != b"IHDR" or kinds[-1] != b"IEND" or b"IDAT" not in kinds:
        raise Invalid("picture: a whole PNG")
    width, height, depth, colour = struct.unpack(">IIBB", data[16:26])
    if not (16 <= width <= MAX_SIDE and 16 <= height <= MAX_SIDE) or depth != 8 or colour not in (2, 6):
        raise Invalid("picture: 8 bits, 16 to 4096 pixels")
    return data


def colour(text) -> str:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(text or "")):
        raise Invalid("background: #rrggbb")
    return str(text).lower()


def archive(png: bytes, background: str) -> bytes:
    """Android's bootanimation.zip: one picture at the middle of the screen, until Android is up. Its files
    are stored, never compressed, as Android wants."""
    width, height = struct.unpack(">II", png[16:24])
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for name, data in (("desc.txt", f"{width} {height} 10\np 0 0 part0 {background}\n".encode()), ("part0/0.png", png)):
            z.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)), data)
    return out.getvalue()


# ---- what the installer chose, for the next panel too ----

class Choice:
    """The logo of this project: the page's own picture (none: Dar Panel's), its size and background, and
    how each panel's is turned."""

    def __init__(self, data_dir: Path):
        self.file = data_dir / "boot_logo.json"

    def view(self, panel_id: str) -> dict:
        try:
            kept = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            kept = {}
        return {"picture": kept.get("picture"), "size": kept.get("size", 45), "background": kept.get("background", "#000000"),
                "turn": kept.get("turns", {}).get(panel_id, 0)}

    def keep(self, panel_id: str, body: dict) -> None:
        own, size, turn = body.get("picture"), body.get("size"), body.get("turn")
        if own is not None:
            picture(own)
        if type(size) is not int or not 10 <= size <= 100 or turn not in (0, 90, 180, 270):
            raise Invalid("size: 10 to 100; turn: 0, 90, 180 or 270")
        background = colour(body.get("background"))
        try:
            turns = json.loads(self.file.read_text("utf-8")).get("turns", {})
        except (OSError, ValueError):
            turns = {}
        fresh = self.file.with_suffix(".tmp")
        fresh.write_text(json.dumps({"picture": own, "size": size, "background": background,
                                     "turns": {**turns, panel_id: turn}}), "utf-8")
        fresh.replace(self.file)


# ---- the panel ----

# Beside a file: every logo of ours by its md5, one a line, so ours is known whatever was cut short. A file
# kept beside is the maker's, always: it is never written over, and it is the one put back.
_OURS = "now=$(md5sum $F 2>/dev/null | cut -d' ' -f1); ours() { [ -n \"$now\" ] && grep -qx \"$now\" $M 2>/dev/null; }; "


def _names(place: str) -> str:
    return f"F={place}; K={place}{KEPT}; M={place}{boot_check.MARK}; N={place}.dar-new; L=$M.new; "


def put_script(place: str, md5: str) -> str:
    """Ours at [place]. The maker's own file there is moved beside it first, in one move; the mark names
    ours before it comes in, with one move too, once it is whole. Cut at any point, the maker's file is
    there, and [undo_script] and another put still know which file is whose."""
    folder = place.rsplit("/", 1)[0]
    return (f"{_names(place)}[ -d {folder} ] || {{ mkdir -p {folder} && chmod 755 {folder}; }}; "
            f"cp {TEMP} $N && chmod 644 $N && [ \"$(md5sum $N | cut -d' ' -f1)\" = {md5} ] || {{ rm -f $N; echo DAR_FULL; exit 0; }}; "
            f"{_OURS}if [ -e $F ] && [ ! -e $K ] && ! ours; then mv -f $F $K && sync || {{ rm -f $N; echo DAR_FULL; exit 0; }}; fi; "
            f"{{ cat $M 2>/dev/null; echo {md5}; }} > $L && chmod 644 $L && sync && mv -f $L $M && sync && "
            "mv -f $N $F && sync && echo DAR_DONE")


def undo_script(place: str) -> str:
    """The maker's file back at [place], or none where there was none. With none kept, a file there that is
    not ours (an update brought it) stays."""
    return (f"{_names(place)}{_OURS}if [ -e $K ]; then mv -f $K $F; elif ours; then rm -f $F; fi; sync; "
            "[ -e $K ] || { rm -f $N $L; rm -f $M; sync; [ -e $M ] || echo DAR_DONE; }")


class Job:
    def __init__(self, panel_id: str, serial: str, action: str, model: str):
        self.panel_id, self.serial, self.action, self.model = panel_id, serial, action, model
        self.steps = {s: {"state": "pending"} for s in STEPS}
        self.state = "running"
        self.held = adb_hold.Held()
        self.root = False  # its adb is root now: until its next start

    def step(self, name: str, state: str, code: str = "", detail: str = "") -> None:
        self.steps[name] = {"state": state, **({"code": code} if code else {}), **({"detail": detail[:200]} if detail else {})}

    def view(self) -> dict:
        return {"action": self.action, "steps": self.steps, "state": self.state}


class BootLogo:
    def __init__(self, provisioner, gateway=None):
        self.provisioner, self.adb, self.gateway = provisioner, provisioner.adb, gateway
        self.jobs: dict[str, Job] = {}
        self._tasks: set[asyncio.Task] = set()

    def start(self, panel_id: str, model: str, body: dict) -> Job:
        """{address, action: "put" or "undo"} and for "put" {drawn: the PNG for this screen, background}."""
        serial = "{}:{}".format(*address(str(body.get("address") or "")))
        action = body.get("action")
        if action not in ("put", "undo"):
            raise Invalid("action: put or undo")
        data = archive(picture(body.get("drawn")), colour(body.get("background"))) if action == "put" else b""
        if not self.adb.available:
            raise Invalid("adb is not in this add-on")
        busy = [j.address for j in self.provisioner.jobs.values() if j.state == "running"]
        busy += [j.serial for j in self.jobs.values() if j.state == "running"]
        if serial in busy or (panel_id in self.jobs and self.jobs[panel_id].state == "running"):
            raise Invalid("this panel is being set up now")
        job = self.jobs[panel_id] = Job(panel_id, serial, action, model)
        task = asyncio.create_task(self._run(job, data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return job

    async def _run(self, job: Job, data: bytes) -> None:
        async with self.provisioner.looking, adb_hold.hold(self.gateway, job.panel_id) as job.held:
            await self._steps(job, data)

    def links(self, job: Job) -> set:
        """The panel's links to this hub now: another one means its app started again."""
        return set(self.gateway.connections.get(job.panel_id, ())) if self.gateway else set()

    async def _connect(self, job: Job, step: str) -> None:
        await boot_check.connect(self.adb, job.serial, job.held, lambda: job.step(step, "running", "allow_on_panel"))

    async def _steps(self, job: Job, data: bytes) -> None:
        current = "connect"
        try:
            job.step(current, "running")
            await self._connect(job, current)
            job.step(current, "done")
            current = "read"
            job.step(current, "running")
            found = await self._read(job)
            places = await self._places(job, found)
            job.step(current, "done")
            current = "open"
            job.step(current, "running")
            await self._open(job, found, places)
            job.step(current, "done")
            current = "write"
            job.step(current, "running")
            await self._write(job, places, data)
            job.step(current, "done")
            current = "restart"
            job.step(current, "running")
            await self._restart(job)
            job.step(current, "done")
            current = "check"
            job.step(current, "running")
            await self._check(job, places, data)
            job.step(current, "done")
            job.state = "done"
            log.info("boot logo of %s: %s, done", job.serial, job.action)
        except Failed as e:
            job.step(current, "failed", e.code, e.detail)
            job.state = "failed"
            log.warning("boot logo of %s: %s stopped at %s: %s %s", job.serial, job.action, current, e.code, e.detail[:200])
        except Exception as e:  # never left running
            job.step(current, "failed", "error", str(e))
            job.state = "failed"
            log.exception("boot logo of %s failed", job.serial)
        finally:
            if job.root:  # stopped before a restart: its adb is no longer root
                try:
                    await self.adb.run("-s", job.serial, "unroot", timeout=20)
                except Failed:
                    pass
            await boot_check.disconnect(self.adb, job.serial)

    async def _shell(self, job: Job, command: str, timeout: float = 30) -> str:
        return await self.adb.shell(job.serial, command, timeout=timeout)

    async def _read(self, job: Job) -> dict:
        found = await boot_check.read(self.adb, job.serial)
        if job.model and found["model"] and job.model != found["model"]:
            raise Failed("other_panel", found["model"])
        if found["build"] != "open":
            raise Failed("locked_build", found["type"])
        if job.action == "put" and found["guarded"]:
            raise Failed("guarded")
        await self._root(job)
        return found

    async def _root(self, job: Job) -> None:
        """adb as root. The panel's adb starts again for it, so the link is made again."""
        if (await self._shell(job, "id -u")).strip() == "0":
            return
        job.root = True
        out = await self.adb.run("-s", job.serial, "root", timeout=20)
        if "cannot" in out or "not allowed" in out or "disabled" in out:
            raise Failed("no_root", out.splitlines()[-1])
        until = time.monotonic() + ROOT_WAIT_S
        while time.monotonic() < until:
            await asyncio.sleep(1)
            try:
                await boot_check.connect(self.adb, job.serial)
                if (await self._shell(job, "id -u")).strip() == "0":
                    return
            except Failed:
                pass
        raise Failed("no_root", out.splitlines()[-1] if out else "")

    async def _places(self, job: Job, found: dict) -> list[str]:
        """The files to change: every one the panel has where its Android looks (a maker may look in its own
        order), or else the first usual place. To undo: where our mark is, or a file kept beside ours."""
        if job.action == "undo":
            seen = await self._shell(job, "ls " + " ".join(f + end for f in boot_check.FILES for end in (boot_check.MARK, KEPT)) + " 2>/dev/null")
            places = [f for f in boot_check.FILES if {f + boot_check.MARK, f + KEPT} & set(seen.split())]
            if not places:
                raise Failed("nothing_there")
            return places
        said = await self._shell(job, "strings /system/lib64/libbootanimation.so /system/lib/libbootanimation.so "
                                      "/system/bin/bootanimation 2>/dev/null")
        looked = [w for w in dict.fromkeys(said.split()) if PLACE.fullmatch(w)] or list(boot_check.FILES)
        # A file kept beside counts as there: a put cut short had just moved it.
        there = {f.removesuffix(KEPT) for f in (await self._shell(job, "ls " + " ".join(
            f + end for f in looked for end in ("", KEPT)) + " 2>/dev/null")).split()}
        dark = (await self._shell(job, "getprop ro.boot.theme")).strip() == "1"
        looked = [w for w in looked if dark or not w.endswith("-dark.zip")]
        have = [w for w in looked if w in there]
        # Android's own update holds it, or a place this hub would not find again to undo it.
        if any(w.startswith("/apex/") or w not in boot_check.FILES for w in have):
            raise Failed("other_place", " ".join(have))
        if have:
            return have
        first = "/product/media/bootanimation-dark.zip" if dark else "/product/media/bootanimation.zip"
        return [first if first in looked else "/system/media/bootanimation.zip"]

    async def _open(self, job: Job, found: dict, places: list[str]) -> None:
        """The partitions of [places] made writable, with a restart when Android asks for one."""
        parts = list(dict.fromkeys("/" + p.split("/")[1] for p in places))
        for part in parts:
            verified = (await self._shell(job, f"getprop partition.{part[1:]}.verified")).strip()
            off = "disabled" in await self._shell(job, "avbctl get-verity")
            if verified and not off and found["guarded"] is not False:
                raise Failed("guarded", part)
        if await self._remount(job, parts):
            await self._restart(job)
            await self._root(job)
            if await self._remount(job, parts):
                raise Failed("not_writable", " ".join(parts))

    async def _remount(self, job: Job, parts: list[str]) -> bool:
        """True when the panel must restart first."""
        restart = False
        for part in parts:
            out = await self._shell(job, f"remount {part}; echo DAR_CODE=$?", timeout=90)
            if "DAR_CODE=0" not in out:
                raise Failed("not_writable", next((l for l in out.splitlines() if "DAR_CODE" not in l), ""))
            restart = restart or "reboot your device" in out
        return restart

    async def _write(self, job: Job, places: list[str], data: bytes) -> None:
        if job.action == "put":
            fresh = self.provisioner.store.dir / "boot_logo.zip"
            fresh.write_bytes(data)
            try:
                out = await self.adb.run("-s", job.serial, "push", str(fresh), TEMP, timeout=60)
            finally:
                fresh.unlink(missing_ok=True)
            if "pushed" not in out:
                raise Failed("not_written", out.splitlines()[-1] if out else "")
        md5 = hashlib.md5(data).hexdigest()
        for place in places:
            out = await self._shell(job, put_script(place, md5) if job.action == "put" else undo_script(place), timeout=60)
            if "DAR_DONE" not in out:
                # As it was: what was done before this place is taken back too. One that did not fit changed nothing.
                if job.action == "put":
                    for p in places[:places.index(place) + ("DAR_FULL" not in out)]:
                        await self._shell(job, undo_script(p))
                raise Failed("not_written", out.splitlines()[-1] if out else "")
        await self._shell(job, f"rm -f {TEMP}")

    async def _restart(self, job: Job) -> None:
        """Restarted, and up again: another boot id, and Android says it is done."""
        ask = "cat /proc/sys/kernel/random/boot_id; getprop sys.boot_completed"
        before = (await self._shell(job, ask)).split()[:1]
        links, opened = self.links(job), None
        try:
            await self._shell(job, "sync; reboot", timeout=15)
        except Failed:
            pass  # the link went with it
        job.root = False
        until = time.monotonic() + BACK_WAIT_S
        while time.monotonic() < until:
            await asyncio.sleep(POLL_S)
            # Its app is back and adb still is not: closed and opened once more, as by hand on the panel.
            if job.held.works and self.links(job) - links:
                opened = opened or time.monotonic()
                if time.monotonic() - opened > AGAIN_WAIT_S:
                    await job.held.again()
                    opened = time.monotonic()
            try:
                await self.adb.run("connect", job.serial, timeout=10)
                said = (await self._shell(job, ask, timeout=10)).split()
            except Failed:
                continue
            if len(said) == 2 and len(said[0]) == 36 and said[:1] != before and said[1] == "1":
                return
        # It may be up with its adb closed: its app came back to this hub.
        raise Failed("back_no_adb" if self.links(job) - links else "not_back")

    async def _check(self, job: Job, places: list[str], data: bytes) -> None:
        for place in places:
            now = (await self._shell(job, f"md5sum {place}")).split()[:1]
            ours = now == [hashlib.md5(data).hexdigest()]
            mark = await self._shell(job, f"ls {place}{boot_check.MARK} 2>/dev/null")
            if (job.action == "put") != ours or (job.action == "undo" and mark):
                raise Failed("not_kept", place)
