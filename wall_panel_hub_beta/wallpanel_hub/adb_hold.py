"""adb on a fully locked panel, open for one job of the management page (docs/kiosk-plan.md, 10).

The panel app keeps adb closed where it is the device owner (apps/PanelOwner.kt), and follows `adb_open`
of the configuration this hub sends it. While a job holds a panel, what the panel is sent says open: it
keeps that through the job's restarts, and closes adb as the job ends. Nothing is stored: a hub that
stops holds nothing, and the panel is told so as it links again.
"""

import asyncio
import contextlib
import logging

log = logging.getLogger(__name__)

OPEN_WAIT_S = 20
AGAIN_S = 4


class Held:
    """One job's hold. On a panel whose app does not close adb, or is away, it changes nothing."""

    def __init__(self, gateway=None, panel_id: str = ""):
        self.gateway, self.panel_id = gateway, panel_id
        panel = gateway.store.panels.get(panel_id) if gateway else None
        self.works = bool(getattr(panel, "device_owner", False))

    @property
    def wait(self) -> float:
        """How long adb may take to open: the panel is there, and was told."""
        return OPEN_WAIT_S if self.works and self.gateway.online(self.panel_id) else 0

    async def tell(self, **config) -> None:
        """What the panel is sent in place of its settings, for as long as the job holds it."""
        if not self.works:
            return
        held = self.gateway.store.held
        if config:
            held[self.panel_id] = config
        else:
            held.pop(self.panel_id, None)
        for conn in list(self.gateway.connections.get(self.panel_id, ())):
            with contextlib.suppress(Exception):  # a link that just went: told as it is back
                await conn.push_config()

    async def open(self) -> None:
        await self.tell(adb_open=True)

    async def ask(self) -> None:
        """Android asks on the panel to allow this hub. The full lock hides that question, and Android asks
        no other until it is answered or its adb starts anew: so anew, with the lock giving way meanwhile
        (a panel app before 0.115.2 does not know it, and hides the question)."""
        await self.again(adb_ask=True)

    async def again(self, **more) -> None:
        """Closed and open again: Android starts its adb anew."""
        await self.tell(adb_open=False, **more)
        await asyncio.sleep(AGAIN_S)
        await self.tell(adb_open=True, **more)


@contextlib.asynccontextmanager
async def hold(gateway, panel_id: str):
    held = Held(gateway, panel_id)
    await held.open()
    if held.works:
        log.info("adb of panel %s: open for a job from the page", panel_id)
    try:
        yield held
    finally:
        await held.tell()
        if held.works:
            log.info("adb of panel %s: as its settings say again", panel_id)
