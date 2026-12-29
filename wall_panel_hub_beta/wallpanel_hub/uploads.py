"""Large files from the add-on's page, sent in parts.

Home Assistant's Supervisor reads each request to an add-on's page whole, 16 MiB at most, and answers 413 to a
larger one (supervisor/api, MAX_CLIENT_SIZE). So the page sends a file in parts of PART bytes, one request each,
and then says what they are: an app (packages.py) or a 3D place (place3d.py).

A part says where it goes in its file: one sent again, its answer lost, takes its own place."""

import re
import shutil
import time
import uuid
from pathlib import Path

PART = 4 * 1024 * 1024
MAX_FILES = 40
MAX_AT_ONCE = 4
# One left half way (the page closed) goes after this long.
KEPT_S = 3600


class Refused(ValueError):
    """A part that has no place: its upload is gone, it leaves a hole, or it is past what may be sent."""


class Uploads:
    def __init__(self, data_dir: Path, most: int):
        """[most]: the bytes of one upload, all its files together."""
        self.dir, self.most = data_dir / "uploads", most
        self.used: dict[str, float] = {}
        # What a stop left half way.
        shutil.rmtree(self.dir, ignore_errors=True)

    def start(self) -> str:
        now = time.monotonic()
        for old in [u for u, at in self.used.items() if now - at > KEPT_S]:
            self.drop(old)
        while len(self.used) >= MAX_AT_ONCE:
            self.drop(min(self.used, key=self.used.get))
        uid = uuid.uuid4().hex
        (self.dir / uid).mkdir(parents=True)
        self.used[uid] = now
        return uid

    def _dir(self, uid) -> Path:
        if not isinstance(uid, str) or uid not in self.used:
            raise Refused("this upload is gone: send the file again")
        return self.dir / uid

    def add(self, uid: str, n: int, at: int, data: bytes) -> int:
        """[data] at [at] of the upload's file [n]: that file's size now. Blocking."""
        folder = self._dir(uid)
        path = folder / f"f{n}"
        size = path.stat().st_size if path.exists() else 0
        if not 0 <= n < MAX_FILES or not 0 <= at <= size:
            raise Refused("a part is missing: send the file again")
        others = sum(f.stat().st_size for f in folder.iterdir() if f != path)
        if others + at + len(data) > self.most:
            raise Refused("the file is larger than allowed")
        with open(path, "r+b" if path.exists() else "wb") as f:
            f.seek(at)
            f.write(data)
            f.truncate()
        self.used[uid] = time.monotonic()
        return at + len(data)

    def files(self, uid) -> list[Path]:
        """The upload's files, whole, in their order."""
        found = sorted(self._dir(uid).iterdir(), key=lambda f: int(re.sub(r"\D", "", f.name)))
        if not found or [f.name for f in found] != [f"f{n}" for n in range(len(found))]:
            raise Refused("a file is missing: send it again")
        return found

    def drop(self, uid) -> None:
        if isinstance(uid, str) and self.used.pop(uid, None) is not None:
            shutil.rmtree(self.dir / uid, ignore_errors=True)
