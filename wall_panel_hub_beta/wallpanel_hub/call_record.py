"""One door call written down, from its ring to its end, to find why it fails (docs/audit-2-intercom.md).

Turned on from the intercom's page: every line Asterisk says is kept, each SIP message among them,
until the door's call is over (a door may go on for a while after the panel's side ends), or for
WAIT_S at most. Then the page tells in a line what happened and gives it as one text file. It is in
memory only, and replaced by the next one.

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
        self._stop: asyncio.TimerHandle | None = None
        self._tasks: set[asyncio.Task] = set()

    @property
    def active(self) -> bool:
        return self.state in ("waiting", "recording")

    async def start(self) -> None:
        self.state, self.lines, self.times, self.confirmed = "waiting", [], {}, None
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

    def feed(self, line: str) -> None:
        """A line Asterisk said, already without its secrets."""
        if not self.active:
            return
        now = time.time()
        if len(self.lines) < MAX_LINES:
            self.lines.append(f"{datetime.fromtimestamp(now).strftime('%H:%M:%S.%f')[:-3]} {line}")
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
        """As the page shows it: {"state", "lines", "rang", "answered_s", "confirmed", "ended_s"}, the
        times in seconds after it rang."""
        rang = self.times.get("rang")

        def after(what: str) -> float | None:
            return round(self.times[what] - rang, 1) if rang and what in self.times else None
        return {"state": self.state, "lines": len(self.lines), "rang": rang is not None,
                "answered_s": after("answered"), "confirmed": self.confirmed, "ended_s": after("ended")}

    def text(self, about: list[str]) -> str:
        """The file: [about] (versions), what happened, then every line."""
        v = self.view()
        said = {True: "yes", False: "no", None: "not known"}[v["confirmed"]]
        head = [*about, f"Started: {datetime.fromtimestamp(self.started).astimezone().isoformat(timespec='seconds')}",
                f"The door rang: {'yes' if v['rang'] else 'no'}",
                f"A panel answered after: {v['answered_s'] if v['answered_s'] is not None else '-'} s",
                f"The door confirmed the answer: {said}",
                f"Over after: {v['ended_s'] if v['ended_s'] is not None else '-'} s",
                "Passwords, sign-ins, call keys and door codes are removed. Addresses and numbers on the home network are not.", ""]
        return "\n".join(head + self.lines) + "\n"

    def name(self) -> str:
        return f"door-call-{datetime.fromtimestamp(self.started).strftime('%Y-%m-%d-%H%M')}.txt"
