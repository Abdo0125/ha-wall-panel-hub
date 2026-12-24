"""The doors' own video (docs/intercom-devices-plan.md): a door station's stream, or one by its
link, for the panels, with no camera of Home Assistant's.

go2rtc (as Home Assistant's own, from Alpine's packages, MIT) takes the door's RTSP and gives it
to the panel by WebRTC, or HLS where that fails, as it comes: nothing is decoded here, and the door
is asked only while someone looks. The hub alone talks to go2rtc, on a socket of its own.

To a panel such a video is a camera like Home Assistant's (video_id), asked by the same commands: an
app that knows nothing of this shows it. The door's address and password never leave the hub.
"""

import asyncio
import json
import logging
import os
import re
import secrets
import shutil
from pathlib import Path
from urllib.parse import unquote, urlsplit, urlunsplit

import aiohttp

from . import door_brands, door_open

log = logging.getLogger(__name__)

# The video itself goes from here to the panels (UDP and TCP).
WEBRTC_PORT = 18557
# Where there is no unix socket (a hub run on Windows, for a trial): this machine only.
API_PORT = 18558
PREFIX = "camera.dar_"
SECRET = re.compile(r"(rtsps?://)[^/@\s]*:[^/\s]*@")
STILL_MAX = 8 * 1024 * 1024
RTSP_TIMEOUT_S = 6
# A check's picture: with the streams after it, answered before a panel stops waiting (10 s).
CHECK_TIMEOUT_S = 4
# A frame comes with the video's next whole picture, a few seconds apart on some doors.
FRAME_TIMEOUT = aiohttp.ClientTimeout(total=12)


def video_id(target: str, sub: bool = False) -> str:
    """The camera a door's video is to a panel: "door:<id>" -> camera.dar_door_<id>."""
    return PREFIX + target.replace(":", "_") + ("_sub" if sub else "")


def is_door_video(entity_id) -> bool:
    return isinstance(entity_id, str) and entity_id.startswith(PREFIX)


def hidden(text: str) -> str:
    """[text] with no user name or password of a link."""
    return SECRET.sub(r"\1…@", text)


def sources(intercom) -> dict[str, str]:
    """The videos the hub serves: camera id -> RTSP address."""
    found = {}
    for target, x in intercom.devices():
        video = x.get("video") or {}
        if video.get("from") == "door":
            station = x.get("station") or {}
            links = door_brands.stream(station), door_brands.stream(station, sub=True)
        elif video.get("from") == "link":
            links = video.get("main"), video.get("sub")
        else:
            continue
        for sub, link in enumerate(links):
            if link:
                found[video_id(target, bool(sub))] = link
    return found


class DoorVideo:
    def __init__(self, data_dir: Path, intercom, session: aiohttp.ClientSession):
        self.root = data_dir / "go2rtc"
        self.intercom = intercom
        self.session = session
        self.binary = shutil.which("go2rtc")
        self.process: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task | None = None
        self.running_with: dict[str, str] = {}
        self._read: tuple[int, dict[str, str]] | None = None
        self.api = f"http://127.0.0.1:{API_PORT}" if os.name == "nt" else "http://go2rtc"
        self._own: aiohttp.ClientSession | None = None
        self._applying = asyncio.Lock()
        # HLS: a token for each video, for the panel's player, which has no login.
        self.tokens: dict[str, str] = {}

    # ---- what there is ----

    @property
    def videos(self) -> dict[str, str]:
        ic = self.intercom
        if not ic.settings.get("enabled"):
            return {}
        if self._read is None or self._read[0] != ic.generation:
            self._read = ic.generation, sources(ic)
        return self._read[1]

    # ---- go2rtc ----

    def config(self) -> dict:
        api = {"listen": f"127.0.0.1:{API_PORT}"} if os.name == "nt" else {"listen": "", "unix_listen": str(self.root / "api.sock")}
        return {
            "api": api, "rtsp": {"listen": ""}, "srtp": {"listen": ""}, "log": {"level": "warn"},
            # The home network only: no server outside is asked for this machine's address.
            "webrtc": {"listen": f":{WEBRTC_PORT}", "ice_servers": []},
            # The video alone: the call has the sound, and a door asked for its loudspeaker here
            # would leave the call without it.
            "streams": {name: [f"{link}#backchannel=0#media=video"] for name, link in self.videos.items()},
        }

    async def apply(self) -> None:
        """go2rtc as the doors say: started, started again with others, or stopped."""
        async with self._applying:
            await self._apply()

    async def _apply(self) -> None:
        wanted = self.videos
        self.tokens = {t: v for t, v in self.tokens.items() if v in wanted}
        if wanted == self.running_with and self.task and not self.task.done():
            return
        await self.stop()
        if not wanted:
            return
        if not self.binary:
            log.warning("a door has its own video, but go2rtc is not installed here: its pictures only")
            return
        self.running_with = dict(wanted)
        self.root.mkdir(parents=True, exist_ok=True)
        self.root.chmod(0o700)
        file = self.root / "go2rtc.json"
        file.touch(mode=0o600)
        file.write_text(json.dumps(self.config()), encoding="utf-8")
        file.chmod(0o600)
        self.task = asyncio.create_task(self._run(file))

    async def _run(self, file: Path) -> None:
        wait = 2
        while True:
            log.info("starting go2rtc for %s of the doors' videos", len(self.running_with))
            self.process = await asyncio.create_subprocess_exec(
                self.binary, "-config", str(file), stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            async for line in self.process.stdout:
                text = hidden(line.decode(errors="replace").rstrip())
                if text:
                    log.info("go2rtc: %s", text)
            code = await self.process.wait()
            log.warning("go2rtc stopped (%s); again in %s s", code, wait)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60)

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            self.task = None
        if self.process and self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 5)
            except asyncio.TimeoutError:
                self.process.kill()
        self.process = None
        self.running_with = {}
        if self._own is not None:
            await self._own.close()
            self._own = None

    def client(self) -> aiohttp.ClientSession:
        if os.name == "nt":
            return self.session
        if self._own is None or self._own.closed:
            self._own = aiohttp.ClientSession(connector=aiohttp.UnixConnector(str(self.root / "api.sock")))
        return self._own

    # ---- to a panel ----

    async def connect(self, entity_id: str) -> aiohttp.ClientWebSocketResponse:
        """go2rtc's signalling of one video (webrtc/offer, webrtc/candidate...)."""
        return await self.client().ws_connect(f"{self.api}/api/ws", params={"src": entity_id},
                                               timeout=aiohttp.ClientWSTimeout(ws_close=5))

    def hls_path(self, entity_id: str) -> str | None:
        """The path of a video's HLS on the panels' port, as Home Assistant's camera/stream gives one."""
        if entity_id not in self.running_with:
            return None
        token = next((t for t, v in self.tokens.items() if v == entity_id), None)
        if token is None:
            token = secrets.token_hex(16)
            self.tokens[token] = entity_id
        return f"/api/hls/{token}/master.m3u8"

    def hls_url(self, token: str, tail: str) -> tuple[str, dict] | None:
        """go2rtc's address for a file of that HLS, and its query; None when it is not one."""
        name = self.tokens.get(token)
        if name is None:
            return None
        if tail == "master.m3u8":
            return f"{self.api}/api/stream.m3u8", {"src": name}
        if re.fullmatch(r"hls/(playlist\.m3u8|segment\.ts)", tail):
            return f"{self.api}/api/{tail}", {}
        return None

    async def still(self, entity_id: str) -> tuple[str, bytes] | None:
        """(type, bytes) of the door's picture now: from the door itself, else a frame of its video."""
        target = entity_id[len(PREFIX):].removesuffix("_sub").replace("_", ":", 1)
        x = dict(self.intercom.devices()).get(target) or {}
        station = x.get("station") or {}
        url = door_brands.still(station) if (x.get("video") or {}).get("from") == "door" else None
        if url:
            try:
                found = await picture(self.session, url, station)
            except door_open.OpenFailed:
                found = None
            if found:
                return found
        if entity_id not in self.running_with:
            return None
        async with self.client().get(f"{self.api}/api/frame.jpeg", params={"src": entity_id}, timeout=FRAME_TIMEOUT) as resp:
            data = await resp.read() if resp.status == 200 else b""
        return ("image/jpeg", data) if data[:2] == b"\xff\xd8" else None


async def picture(session: aiohttp.ClientSession, url: str, station: dict) -> tuple[str, bytes] | None:
    status, kind, data = await door_open.request(session, "GET", url, station.get("user") or "", station.get("password") or "",
                                                 read=STILL_MAX)
    if status == 200 and data[:2] == b"\xff\xd8":
        return kind or "image/jpeg", data
    return None


# ---- the installer's check: what a stream's link gives ----


async def _ask(link: str, header: str | None) -> tuple[int, str, str]:
    """(status, WWW-Authenticate lines, body) of an RTSP DESCRIBE."""
    parts = urlsplit(link)
    clean = urlunsplit((parts.scheme, f"{parts.hostname}:{parts.port or 554}", parts.path, parts.query, ""))
    reader, writer = await asyncio.open_connection(parts.hostname, parts.port or (322 if parts.scheme == "rtsps" else 554))
    try:
        writer.write((f"DESCRIBE {clean} RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\nUser-Agent: Dar Hub\r\n"
                      + (f"Authorization: {header}\r\n" if header else "") + "\r\n").encode())
        await writer.drain()
        head = (await reader.readuntil(b"\r\n\r\n")).decode(errors="replace")
        status = int((re.match(r"RTSP/1\.\d (\d{3})", head) or [0, 0])[1])
        length = re.search(r"^content-length:\s*(\d+)", head, re.I | re.M)
        body = await reader.readexactly(min(int(length.group(1)), 65536)) if length else b""
        asks = "\n".join(re.findall(r"^www-authenticate:\s*(.+?)\s*$", head, re.I | re.M))
        return status, asks, body.decode(errors="replace")
    finally:
        writer.close()


async def check_stream(link: str) -> str:
    """"H264", "H265" or another codec's name; or why there is no video: "unreachable", "denied",
    "not_found" (the door knows no such stream)."""
    parts = urlsplit(link)
    if parts.scheme == "rtsps":
        return "unknown"
    user, password = unquote(parts.username or ""), unquote(parts.password or "")
    clean = urlunsplit((parts.scheme, f"{parts.hostname}:{parts.port or 554}", parts.path, parts.query, ""))
    try:
        async with asyncio.timeout(RTSP_TIMEOUT_S):
            status, asks, sdp = await _ask(link, None)
            if status == 401 and user:
                challenge = next((a for a in asks.splitlines() if a.lower().startswith("digest")), asks.splitlines()[0] if asks else "")
                header = (door_open.digest(challenge, "DESCRIBE", clean, user, password, uri=clean) if challenge.lower().startswith("digest")
                          else aiohttp.BasicAuth(user, password).encode())
                status, _, sdp = await _ask(link, header)
    except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError):
        return "unreachable"
    if status in (401, 403):
        return "denied"
    if status != 200:
        return "not_found"
    video = re.search(r"^m=video.*?(?=^m=|\Z)", sdp, re.S | re.M)
    codec = re.search(r"a=rtpmap:\d+ ([A-Za-z0-9-]+)", video.group(0)) if video else None
    return codec.group(1).upper() if codec else "not_found"


async def check(session: aiohttp.ClientSession, station: dict, video: dict) -> dict:
    """What a door answers with what the installer entered, before it is saved. Nothing is opened:
    {"video", "sub", "picture"}: each as check_stream says; picture: "ok", "denied", "unreachable", None."""
    door = video.get("from") == "door"
    main = door_brands.stream(station) if door else video.get("main") if video.get("from") == "link" else None
    sub = door_brands.stream(station, sub=True) if door else video.get("sub") if video.get("from") == "link" else None
    found = {"video": None, "sub": None, "picture": None}
    url = door_brands.still(station)
    if url:
        try:
            async with asyncio.timeout(CHECK_TIMEOUT_S):
                status, _, data = await door_open.request(session, "GET", url, station.get("user") or "", station.get("password") or "",
                                                          read=STILL_MAX)
            found["picture"] = "ok" if status == 200 and data[:2] == b"\xff\xd8" else "denied" if status in (401, 403) else "not_found"
        except (door_open.OpenFailed, asyncio.TimeoutError):
            return {**found, "picture": "unreachable"}
    # One after the other: a door that locks its account after a few wrong passwords is asked no more
    # once it has refused one.
    if main and found["picture"] != "denied":
        found["video"] = await check_stream(main)
        if sub and found["video"] not in ("denied", "unreachable"):
            found["sub"] = await check_stream(sub)
    elif main:
        found["video"] = "denied"
    return found
