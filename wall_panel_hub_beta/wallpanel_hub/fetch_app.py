"""Gets the panel app this add-on carries from the add-on's own GitHub release (panel_app.py).

Once when the add-on's image is built (Dockerfile), and again by the running hub (AppFile) if the
image has no file or a damaged one: the release may not have been reached, or not have been
complete yet, at the moment the image was built. A file must match panel_app.json (size and
SHA-256), else it is not kept. A failure stops neither the build nor the hub: the page says the
file is not here and why (panel_app.info()).

    python3 -m wallpanel_hub.fetch_app
"""

import asyncio
import hashlib
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

import aiohttp

from . import panel_app
from .settings import VERSION

log = logging.getLogger(__name__)

# After a failed try, the next one comes this much later; the last, again and again.
PAUSES_S = (60, 120, 300, 900, 1800)
# A whole file that is not the right one: the next would most likely be the same, and it is big.
WRONG_FILE_S = 6 * 3600
# No limit on the whole download (a slow line), only on a silent server.
TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)


class NotFetched(Exception):
    """Why a file is not here, in a word the page knows (designer.js appMissing): "offline",
    "not_found", "http", "wrong_file", "disk", or "other"."""

    def __init__(self, reason: str, detail: str = "", whole: bool = False):
        super().__init__(f"{reason} {detail}".strip())
        self.reason, self.detail, self.whole = reason, detail, whole


async def fetch(session: aiohttp.ClientSession, url: str, expected: dict, dest: Path, progress=None) -> None:
    """Downloads [url] to [dest], there only once whole and checked. NotFetched if it is not."""
    tmp = None
    try:
        async with session.get(url, timeout=TIMEOUT) as resp:
            if resp.status != 200:
                raise NotFetched("not_found" if resp.status == 404 else "http", str(resp.status))
            size, digest = expected["size"], hashlib.sha256()
            # Another size is not the file: known before it is downloaded.
            if resp.content_length is not None and resp.content_length != size:
                raise NotFetched("wrong_file", f"{resp.content_length} bytes, not {size}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(dir=dest.parent)
            tmp, got = Path(name), 0
            with os.fdopen(handle, "wb") as f:
                async for chunk in resp.content.iter_chunked(1 << 16):
                    got += len(chunk)
                    if got > size:
                        raise NotFetched("wrong_file", f"more than {size} bytes")
                    digest.update(chunk)
                    f.write(chunk)
                    if progress:
                        progress(got)
            if got != size or digest.hexdigest() != expected["sha256"]:
                raise NotFetched("wrong_file", "another SHA-256" if got == size else f"{got} bytes, not {size}",
                                 whole=got == size)
            os.replace(tmp, dest)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        raise NotFetched("offline", str(e) or type(e).__name__) from e
    except OSError as e:
        raise NotFetched("disk", e.strerror or str(e)) from e
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def is_expected(path: Path, expected: dict) -> bool:
    """[path] is the file, by its size and SHA-256. Blocking: run off the event loop."""
    try:
        if path.stat().st_size != expected["size"]:
            return False
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                digest.update(chunk)
        return digest.hexdigest() == expected["sha256"]
    except OSError:
        return False


class AppFile:
    """Keeps the app's file here while the hub runs: checks the image's, and fetches it if need be.

    What it fetches is in [folder] (/data/panel_app), named by its SHA-256, so an earlier add-on's
    file is never taken for this one's. The folder is out of Home Assistant's backups
    (backup_exclude in config.yaml) and of the project's (backup.py): the hub can fetch it again.
    """

    def __init__(self, session: aiohttp.ClientSession, folder: Path, sleep=asyncio.sleep):
        self.session, self.folder, self._sleep = session, folder, sleep

    async def run(self) -> None:
        app = panel_app.expected()
        if not app or panel_app.overridden():
            return
        wanted = [("apk", app, panel_app.BUNDLED, panel_app.release_url(VERSION, app["version_name"]))]
        if app.get("dm"):
            wanted.append(("dm", app["dm"], panel_app.BUNDLED_DM, panel_app.dm_release_url(VERSION, app["version_name"])))
        await asyncio.to_thread(self._check, wanted)
        tries = 0
        while missing := [w for w in wanted if w[0] not in panel_app.found]:
            pause = PAUSES_S[min(tries, len(PAUSES_S) - 1)]
            tries += 1
            for kind, expected, _, url in missing:
                try:
                    await self._get(kind, expected, url)
                except Exception as e:
                    if not isinstance(e, NotFetched):  # not foreseen: said in the log, and tried again too
                        log.exception("the panel app's file: fetching it failed")
                        e = NotFetched("other", type(e).__name__)
                    if e.whole:
                        pause = WRONG_FILE_S
                    if kind == "apk":
                        panel_app.missing = {"state": "waiting", "reason": e.reason, "detail": e.detail,
                                             "next_at": int(time.time() + pause)}
                    log.warning("the panel app's file is not here (%s) from %s: next try in %d min", e, url, pause // 60)
                    # The .dm alone is of no use, and what stopped one stops the other.
                    break
            else:
                return
            await self._sleep(pause)

    def _path(self, kind: str, expected: dict) -> Path:
        return self.folder / f"{expected['sha256']}.{kind}"

    def _check(self, wanted: list) -> None:
        """The files here already: the image's, else the ones fetched before. The rest of [folder] goes."""
        keep = set()
        for kind, expected, bundled, _ in wanted:
            for path in (bundled, self._path(kind, expected)):
                if is_expected(path, expected):
                    panel_app.found[kind] = path
                    keep.add(path)
                    break
        for path in self.folder.glob("*") if self.folder.is_dir() else ():
            if path not in keep:
                try:
                    path.unlink()
                except OSError as e:
                    log.warning("%s not removed: %s", path, e)

    async def _get(self, kind: str, expected: dict, url: str) -> None:
        dest = self._path(kind, expected)

        def progress(got: int) -> None:
            # By steps of 5: the page draws again on each change.
            panel_app.missing = {"state": "downloading", "percent": got * 100 // expected["size"] // 5 * 5}

        if kind == "apk":
            progress(0)
        await fetch(self.session, url, expected, dest, progress if kind == "apk" else None)
        panel_app.found[kind] = dest
        log.info("the panel app's %s fetched from %s", kind, url)


async def build() -> None:
    """For the image: one try, kept where the image has it."""
    app = panel_app.expected()
    if not app:
        print("no panel_app.json: the add-on is built without the panel app")
        return
    async with aiohttp.ClientSession(trust_env=True) as session:
        try:
            await fetch(session, panel_app.release_url(VERSION, app["version_name"]), app, panel_app.BUNDLED)
            print(f"panel app {app['version_name']} fetched")
            # Its profile, compiled at install on the panel (D4): the app updates without it too.
            if app.get("dm"):
                await fetch(session, panel_app.dm_release_url(VERSION, app["version_name"]), app["dm"], panel_app.BUNDLED_DM)
                print("its .dm fetched")
        except NotFetched as e:
            # Never a failed build: the hub works without the file, and tries again when it runs.
            print(f"panel app not fetched ({e}): the hub fetches it when it runs")


if __name__ == "__main__":
    asyncio.run(build())
    sys.exit(0)
