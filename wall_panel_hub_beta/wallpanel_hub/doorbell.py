"""Doors' calls as Home Assistant events (intercom part B5).

Asterisk's dialplan (intercom.extensions_conf) tells of each door's call in UserEvents, read
here through Asterisk's manager (AMI: 127.0.0.1 only, a secret new each run of the hub):
WallpanelRing when it comes, WallpanelAnswered when a panel takes it, WallpanelEnd when it
ends. Each becomes an event of whose call it is (its target: a door, a device of an external
server; a server's own when its number is not known): ring, answered (by which panel), missed.
Heard whether or not a panel is connected: HA's notification matters most when no one is at a
panel.
"""

import asyncio
import logging
import time

from .intercom import AMI_PORT, AMI_USER

log = logging.getLogger(__name__)

BACKOFF_S = (2, 5, 10, 30)
# Calls followed at once, at most (a call whose end was not heard is dropped at last).
MAX_CALLS = 50


def parse(block: str) -> dict[str, str]:
    """An AMI message ("Key: value" lines) as a dict; the first of a key repeated."""
    out: dict[str, str] = {}
    for line in block.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            out.setdefault(key.strip(), value.strip())
    return out


def spoken(c: dict, now: float) -> str:
    """Whether what the panel sent the door held speech, in one line for the log."""
    spoke = c.get("spoke", 0) + (now - c["speaks"] if c.get("speaks") else 0)
    # Speech may be heard just before the call is told answered.
    whole = max(now - c["since"], spoke)
    if not spoke and not c.get("speaks"):
        return f"the panel's sound to the door held no speech in {whole:.1f} s: silence all through"
    return f"the panel's sound to the door held speech for {spoke:.1f} s of {whole:.1f} s"


class Doorbell:
    def __init__(self, intercom, emit, panel_name):
        self.intercom = intercom
        # emit(target, event, data): to HA (Speakers.door_event).
        self.emit = emit
        self.panel_name = panel_name
        # Calls ringing or taken, by Asterisk's linkedid: {"target", "answered"}, and where the
        # panel's sound is listened to: "since" (when), "spoke" (seconds), "speaks" (since when, now).
        self.calls: dict[str, dict] = {}

    async def restarted(self) -> None:
        """Asterisk heard again (it restarted, or the hub lost it): a call ringing then ended
        unheard; one not taken is told missed."""
        calls, self.calls = self.calls, {}
        for c in calls.values():
            if not c["answered"]:
                await self.emit(c["target"], "missed", {"status": "restart"})

    async def handle(self, ev: dict) -> None:
        name = ev.get("UserEvent")
        call = ev.get("Call") or ""
        if name == "WallpanelRing":
            # The same call through a second extension: told once.
            if not call or call in self.calls:
                return
            number = ev.get("Number") or None
            target = ev.get("Target") or ""
            while len(self.calls) >= MAX_CALLS:
                del self.calls[next(iter(self.calls))]
            self.calls[call] = {"target": target, "answered": False}
            await self.emit(target, "ring", {"number": number})
        elif name == "WallpanelAnswered":
            c = self.calls.get(call)
            if c is None or c["answered"]:
                return
            c["answered"] = True
            if ev.get("Several") == "1":
                c["since"] = time.monotonic()
            pid = self.intercom.panel_of(ev.get("Panel") or "")
            await self.emit(c["target"], "answered", {"panel": self.panel_name(pid) if pid else None})
        elif name == "WallpanelEnd":
            c = self.calls.pop(call, None)
            if c is not None and "since" in c:
                log.info("intercom: %s", spoken(c, time.monotonic()))
            if c is not None and not c["answered"]:
                await self.emit(c["target"], "missed", {"status": ev.get("Status") or None})

    def talking(self, ev: dict) -> None:
        """A panel in a call started or stopped speaking (Asterisk's TALK_DETECT)."""
        c = self.calls.get(ev.get("Linkedid") or "")
        if c is None:
            return
        if ev["Event"] == "ChannelTalkingStart":
            c["speaks"] = time.monotonic()
        elif c.pop("speaks", None):
            c["spoke"] = c.get("spoke", 0) + int(ev.get("Duration") or 0) / 1000

    async def run(self) -> None:
        """Listens to Asterisk while it runs; again after each restart of it."""
        attempt = 0
        while True:
            if not self.intercom.running():
                await asyncio.sleep(2)
                continue
            writer = None
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", AMI_PORT), 5)
                await asyncio.wait_for(reader.readline(), 5)  # Asterisk Call Manager/x
                writer.write(f"Action: Login\r\nUsername: {AMI_USER}\r\nSecret: {self.intercom.ami_secret}\r\n"
                             "Events: user,call\r\n\r\n".encode())
                await writer.drain()
                while True:
                    first = parse((await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).decode(errors="replace"))
                    if "Response" in first:
                        break
                if first["Response"] != "Success":
                    log.warning("Asterisk's manager refused the hub: %s", first.get("Message"))
                    raise ConnectionError
                log.info("doorbell: hearing the doors' calls")
                attempt = 0
                await self.restarted()
                while True:
                    ev = parse((await reader.readuntil(b"\r\n\r\n")).decode(errors="replace"))
                    if (ev.get("Event") or "").startswith("ChannelTalking"):
                        self.talking(ev)
                    elif ev.get("Event") == "UserEvent":
                        try:
                            await self.handle(ev)
                        except Exception:
                            log.exception("doorbell: %s not told", ev.get("UserEvent"))
            except (OSError, ConnectionError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                pass
            finally:
                if writer is not None:
                    writer.close()
            await asyncio.sleep(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])
            attempt += 1
