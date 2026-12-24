"""A custom card's buttons (docs/custom-cards-plan.md): each works a device named in the card's own
options. A garage door's relay is a push button: turned on, then off again a second later. That off is
the hub's to guarantee, whatever becomes of the panel that asked."""

import asyncio
import logging

from . import door_open
from .cards import CARDS, domain_of, kind_of_card
from .door_open import OpenFailed

log = logging.getLogger(__name__)

ACTIONS = ("start", "open", "close", "stop")
# How long a relay is held, as a finger holds a button.
PULSE = 1.0
# The off is tried again while Home Assistant does not answer.
RELEASE_WAITS = (0.5, 1, 2, 5, 10, 30)
HELD = ("switch", "input_boolean")


class CustomCards:
    def __init__(self, session, ha_http, ha_auth):
        self.session = session
        self.ha_http, self.ha_auth = ha_http, ha_auth
        # The relays held now: entity id to the event that lets go early, and the task that does.
        self.held: dict[str, tuple[asyncio.Event, asyncio.Task]] = {}

    async def run(self, card: dict, action: str) -> None:
        """Works the device in [action]'s place on [card]; raises OpenFailed when it was not."""
        if kind_of_card(card.get("card", "")) != "custom" or action not in ACTIONS:
            raise OpenFailed("no such card or button on this panel")
        options = card.get("options") or {}
        entity = options.get(f"{action}_entity")
        if not entity:
            raise OpenFailed(f"this card has no {action} button")
        if entity in self.held:
            raise OpenFailed("pressed a moment ago")
        # Never two relays of one door at once: the one held is let go first.
        others = [options.get(f"{a}_entity") for a in ACTIONS]
        await self._let_go([e for e in others if e in self.held])
        if entity in self.held:  # Another panel pressed it meanwhile.
            raise OpenFailed("pressed a moment ago")
        pulse = options.get("pulse", CARDS[card["card"]]["options"]["pulse"]["default"])
        if pulse and domain_of(entity) in HELD:
            early = asyncio.Event()
            pressed = asyncio.get_running_loop().create_future()
            self.held[entity] = (early, asyncio.create_task(self._press(entity, early, pressed)))
            # The press goes on by itself: this panel may leave meanwhile.
            error = await asyncio.shield(pressed)
            if error:
                raise error
        else:
            await door_open.by_device(self.session, self.ha_http(), self.ha_auth(), entity)

    async def _press(self, entity: str, early: asyncio.Event, pressed: asyncio.Future) -> None:
        try:
            error = None
            try:
                await door_open.by_device(self.session, self.ha_http(), self.ha_auth(), entity)
            except OpenFailed as e:
                error = e  # It may have turned on all the same (no answer in time): let go below too.
            if not pressed.done():
                pressed.set_result(error)
            try:
                await asyncio.wait_for(early.wait(), PULSE)
            except TimeoutError:
                pass
            for wait in (*RELEASE_WAITS, None):
                try:
                    await door_open.call(self.session, self.ha_http(), self.ha_auth(), entity, "turn_off")
                    return
                except OpenFailed as e:
                    log.warning("%s not turned off yet: %s", entity, e)
                    if wait is None:
                        log.error("%s may still be on", entity)
                    else:
                        await asyncio.sleep(wait)
        finally:
            self.held.pop(entity, None)

    async def _let_go(self, entities: list[str]) -> None:
        tasks = []
        for entity in entities:
            early, task = self.held[entity]
            early.set()
            tasks.append(task)
        if tasks:
            _, late = await asyncio.wait(tasks, timeout=5)
            if late:
                raise OpenFailed("the other relay did not turn off")

    async def close(self) -> None:
        """The hub stops: what is held is let go."""
        try:
            await self._let_go(list(self.held))
        except OpenFailed as e:
            log.error("on stopping: %s", e)
