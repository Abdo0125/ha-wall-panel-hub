"""One door call written down, from its ring to its end, to find why it fails (docs/audit-2-intercom.md).

Turned on from the intercom's page: every line Asterisk says is kept, each SIP message among them,
until the door's call is over (a door may go on for a while after the panel's side ends), or for
WAIT_S at most. Then the page tells in a line what happened and gives it as one text file. It is in
memory only, and replaced by the next one.

The sound and picture packets (RTP) are counted, not kept: from and to which address, how many, and
when the first and the last went. They tell a door that is sent no sound from one that does not
listen to what it is sent.

What is secret is taken out of each line as Asterisk says it (redact), for this file and for the
add-on's log.
"""

import asyncio
import re
import time
from datetime import datetime

# Left on without a call.
WAIT_S = 15 * 60
# After the call's end here: the door's own end comes later when it did not take the answer.
TAIL_S = 20
MAX_LINES = 20_000
GONE = "(removed)"

# A sign-in, in either direction: its answer to the password can be tried against a list of them.
SIGN_IN = re.compile(r"^(\s*(?:Proxy-)?(?:Authorization|Authenticate)|\s*WWW-Authenticate|\s*Authentication-Info)\s*:.*$", re.I)
# A call's own keys, and a door's code sent in the call (SIP INFO).
KEYS = re.compile(r"^(\s*a=(?:ice-pwd:|crypto:\S+ \S+ )|\s*Signal\s*[=:]\s*)\S.*$", re.I)
CODE_ALONE = re.compile(r"^\s*[0-9*#A-D]\s*$")
# Asterisk's line for each packet ("rtp set debug on"); P2P: passed on between a call's two sides as it came.
PACKET = re.compile(r"(Got|Sent)\s+RTP (?:P2P )?packet\s+(?:from|to)\s+(\S+:\d+)(?: \(via ICE\))?\s+\(type (\d+),")
CODECS = {0: "PCMU", 8: "PCMA", 9: "G722"}
IN_A_LINK = re.compile(r"(\w+://)[^/@\s]+@")


def redact(line: str, secrets=()) -> str:
    """[line] without a password, a sign-in, a key or a door's code; [secrets]: the hub's own, wherever
    they are (not the short ones: they are found in numbers and names too, and Asterisk says none)."""
    if CODE_ALONE.match(line):
        return GONE
    line = SIGN_IN.sub(rf"\1: {GONE}", line)
    line = KEYS.sub(rf"\g<1>{GONE}", line)
    line = IN_A_LINK.sub(rf"\1{GONE}@", line)
    for s in secrets:
        if len(s) >= 6:
            line = line.replace(s, GONE)
    return line


class CallRecord:
    def __init__(self, listen):
        # listen(): Asterisk's SIP messages on or off, as [active] says (Intercom.sip_logger).
        self.listen = listen
        self.state = "off"  # off, waiting (for the door), recording (its call), done
        self.lines: list[str] = []
        self.started: float | None = None
        self.times: dict[str, float] = {}
        self.confirmed: bool | None = None
        # (sent or got, address, type) -> [packets, the first's time, the last's].
        self.packets: dict[tuple[str, str, int], list] = {}
        # Where the door says its sound and picture are, as its INVITE has it: {"host", "audio", "video"}.
        self.door: dict[str, str] = {}
        self._stop: asyncio.TimerHandle | None = None
        self._tasks: set[asyncio.Task] = set()

    @property
    def active(self) -> bool:
        return self.state in ("waiting", "recording")

    async def start(self) -> None:
        self.state, self.lines, self.times, self.confirmed = "waiting", [], {}, None
        self.packets, self.door = {}, {}
        self.started = time.time()
        self._in(WAIT_S)
        await self.listen()

    async def stop(self) -> None:
        if self.active:
            self._timer_off()
            self.state = "done"
            await self.listen()

    def _timer_off(self) -> None:
        if self._stop is not None:
            self._stop.cancel()
            self._stop = None

    def _in(self, seconds: float) -> None:
        """Over in [seconds]."""
        self._timer_off()

        def over() -> None:
            task = asyncio.get_running_loop().create_task(self.stop())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        self._stop = asyncio.get_running_loop().call_later(seconds, over)

    def packet(self, line: str) -> bool:
        """Whether [line] tells of a sound or picture packet: then it is counted, while recording."""
        m = PACKET.search(line)
        if m is None:
            return False
        if self.active:
            now = time.time()
            seen = self.packets.setdefault((m[1].lower(), m[2], int(m[3])), [0, now, now])
            seen[0] += 1
            seen[2] = now
        return True

    def _door_says(self, line: str) -> None:
        """Its INVITE's own lines, the last one before it rings."""
        if line.startswith("INVITE "):
            self.door = {}
        elif line.startswith("c=IN IP4 "):
            self.door.setdefault("host", line.split()[2])
        elif m := re.match(r"m=(audio|video) (\d+) ", line):
            self.door.setdefault(m[1], m[2])

    def feed(self, line: str) -> None:
        """A line Asterisk said, already without its secrets."""
        if not self.active:
            return
        now = time.time()
        if len(self.lines) < MAX_LINES:
            self.lines.append(f"{datetime.fromtimestamp(now).strftime('%H:%M:%S.%f')[:-3]} {line}")
        if self.state == "waiting":
            self._door_says(line)
        # The dialplan's own steps, as Asterisk tells them (intercom.extensions_conf).
        if "UserEvent(" in line and "WallpanelRing," in line:
            self.state = "recording"
            self.times.setdefault("rang", now)
            self._in(WAIT_S)
        elif "UserEvent(" in line and "WallpanelAnswered," in line:
            self.times.setdefault("answered", now)
        elif "UserEvent(" in line and "WallpanelEnd," in line:
            self.times["ended"] = now
            self._in(TAIL_S)
        elif "the caller confirmed the answer" in line:
            self.confirmed = True
        elif "the caller does not confirm the answer" in line and self.confirmed is None:
            self.confirmed = False

    def view(self) -> dict:
        """As the page shows it: {"state", "lines", "rang", "answered_s", "confirmed", "ended_s",
        "sent", "got"}, the times in seconds after it rang; the last two are the sound's packets to and
        from the door: {"packets", "first_s"}."""
        rang = self.times.get("rang")

        def after(what: str) -> float | None:
            return round(self.times[what] - rang, 1) if rang and what in self.times else None
        def sound(way: str) -> dict:
            port = f"{self.door.get('host')}:{self.door.get('audio')}"
            found = [v for (w, at, _), v in self.packets.items() if w == way and at == port]
            return {"packets": sum(v[0] for v in found),
                    "first_s": round(min(v[1] for v in found) - rang, 1) if found and rang else None}
        return {"sent": sound("sent"), "got": sound("got"), "state": self.state, "lines": len(self.lines), "rang": rang is not None,
                "answered_s": after("answered"), "confirmed": self.confirmed, "ended_s": after("ended")}

    def _packets(self) -> list[str]:
        """The packets, a line for each address and way."""
        start = self.times.get("rang") or self.started
        ports = {f"{self.door.get('host')}:{self.door[k]}": what for k, what in (("audio", "the door's sound"), ("video", "the door's picture"))
                 if k in self.door}
        lines = []
        for (way, at, kind), (count, first, last) in sorted(self.packets.items(), key=lambda x: x[1][1]):
            whose = f" ({ports[at]})" if at in ports else ""
            lines.append(f"  {'sent to' if way == 'sent' else 'came from'} {at}{whose}, type {kind}{f' {CODECS[kind]}' if kind in CODECS else ''}: "
                         f"{count} packets, the first at {first - start:.2f} s, the last at {last - start:.2f} s")
        return ["Sound and picture packets (RTP), in seconds after it rang; what one side of a call says may be told only as sent to the other:",
                *(lines or ["  none"])]

    def text(self, about: list[str]) -> str:
        """The file: [about] (versions), what happened, then every line."""
        v = self.view()
        said = {True: "yes", False: "no", None: "not known"}[v["confirmed"]]
        head = [*about, f"Started: {datetime.fromtimestamp(self.started).astimezone().isoformat(timespec='seconds')}",
                f"The door rang: {'yes' if v['rang'] else 'no'}",
                f"A panel answered after: {v['answered_s'] if v['answered_s'] is not None else '-'} s",
                f"The door confirmed the answer: {said}",
                f"Over after: {v['ended_s'] if v['ended_s'] is not None else '-'} s",
                *self._packets(),
                "Passwords, sign-ins, call keys and door codes are removed. Addresses and numbers on the home network are not.", ""]
        return "\n".join(head + self.lines) + "\n"

    def name(self) -> str:
        return f"door-call-{datetime.fromtimestamp(self.started).strftime('%Y-%m-%d-%H%M')}.txt"
