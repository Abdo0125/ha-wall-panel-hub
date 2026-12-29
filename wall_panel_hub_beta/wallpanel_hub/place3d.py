"""The 3D place, on trial (docs/floor-3d-plan.md): the installer uploads one file of a place's pictures here, and
the large panels show it. Its lights are for show, in the panel's memory, until the installer links them to Home
Assistant's and turns them real (place3d_set.py).

The file is a zip that is never unpacked, here or on a panel: its pictures are read inside it, so no path from it
is ever written. It is checked whole before it takes the place of the one here (check); what is wrong with it comes
back as a code and its values, which the page says in the installer's language (designer.js, PLACE_WRONG).

In the Beta only (panel_app.place3d). It is out of the project's own backup file, for its size."""

import hashlib
import json
import logging
import re
import shutil
import struct
import zipfile
import zlib
from pathlib import Path

from .files import read_json, write_json
from .place3d_set import PlaceSet

log = logging.getLogger(__name__)

FORMAT = 1
MAX_SIZE = 100_000_000
MAX_FILES = 300
MAX_VIEWS = 24
MAX_LIGHTS = 16
MAX_SIDE = 2048
MAX_REPORT = 20_000
MAIN = "place.json"
NAME = re.compile(r"(?:[A-Za-z0-9_-]{1,60}/){0,4}[A-Za-z0-9_-]{1,60}\.(?:webp|png|json)")
ID = re.compile(r"[a-z0-9_-]{1,40}")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
CURVES = ("aces", "linear")
LANGS = ("en", "ar", "fr", "es")
# What a Mac adds to a zip by itself.
JUNK = re.compile(r"(?:__MACOSX/.*|(?:.*/)?\.DS_Store)")


class Wrong(ValueError):
    """What is wrong with the file: a code the page has words for, and their values."""

    def __init__(self, code: str, *args):
        super().__init__(f"{code}: {', '.join(map(str, args))}" if args else code)
        self.code, self.values = code, [str(a)[:120] for a in args]


def picture_size(head: bytes) -> tuple[int, int] | None:
    """Width and height of a WebP or a PNG, from its first bytes; None for anything else."""
    if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        return struct.unpack(">II", head[16:24])
    if head[:4] != b"RIFF" or head[8:12] != b"WEBP" or len(head) < 30:
        return None
    kind = head[12:16]
    if kind == b"VP8 ":
        w, h = struct.unpack("<HH", head[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if kind == b"VP8L":
        bits = struct.unpack("<I", head[21:25])[0]
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if kind == b"VP8X":
        return int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1
    return None


def _number(v, low: float, high: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high


def _shares(v, n: int) -> bool:
    """[n] shares of the picture, each 0 to 1."""
    return isinstance(v, list) and len(v) == n and all(_number(x, 0, 1) for x in v)


def _name(v, where: str) -> None:
    ok = isinstance(v, str) and 0 < len(v.strip()) <= 60 or (
        isinstance(v, dict) and v and set(v) <= set(LANGS) and all(isinstance(x, str) and 0 < len(x.strip()) <= 60 for x in v.values()))
    if not ok:
        raise Wrong("name", where)


def _listed(doc: dict, key: str, most: int, where: str) -> dict[str, dict]:
    """The items of a list, by their id."""
    items = doc.get(key)
    if not isinstance(items, list) or not items:
        raise Wrong("empty", key)
    if len(items) > most:
        raise Wrong("too_many", key, len(items), most)
    out = {}
    for n, item in enumerate(items, 1):
        given = item.get("id") if isinstance(item, dict) else None
        if not isinstance(given, str) or not ID.fullmatch(given):
            raise Wrong("id", f"{where} {n}")
        if given in out:
            raise Wrong("twice", f"{where} {given}")
        _name(item.get("name"), f"{where} {given}")
        out[given] = item
    return out


def check_place(doc, picture) -> dict:
    """place.json: raises Wrong, or tells what the page shows. [picture](name, where): raises Wrong unless
    the zip holds that picture; returns its size."""
    if not isinstance(doc, dict):
        raise Wrong("not_json")
    if doc.get("format") != FORMAT:
        raise Wrong("format", doc.get("format"), FORMAT)
    if not isinstance(doc.get("id"), str) or not ID.fullmatch(doc["id"]):
        raise Wrong("id", "place")
    _name(doc.get("name"), "place")
    tone = doc.get("tone")
    points = tone.get("points") if isinstance(tone, dict) else None
    table = (isinstance(points, list) and 2 <= len(points) <= 64
             and all(isinstance(p, list) and len(p) == 2 and _number(p[0], 0, 64) and _number(p[1], 0, 1) for p in points)
             and all(a[0] < b[0] for a, b in zip(points, points[1:])))
    if not isinstance(tone, dict) or not _number(tone.get("exposure", 1), 0.01, 100) or not (
            table if points is not None else tone.get("curve") in CURVES):
        raise Wrong("tone")
    lights = _listed(doc, "lights", MAX_LIGHTS, "light")
    icons = []
    for lid, light in lights.items():
        if not isinstance(light.get("color"), str) or not COLOR.fullmatch(light["color"]):
            raise Wrong("color", lid)
        icon = light.get("icon")
        if icon is not None and not isinstance(icon, str):
            raise Wrong("icon", lid)
        icons.append(icon)
    views = _listed(doc, "views", MAX_VIEWS, "view")
    size = None
    for vid, view in views.items():
        def same(name, scale, where):
            nonlocal size
            got = picture(name, where)
            size = size or got
            if got != size:
                raise Wrong("sizes", name, f"{got[0]}x{got[1]}", f"{size[0]}x{size[1]}")
            if not _number(scale, 0.001, 1000):
                raise Wrong("scale", where)
        same(view.get("night"), view.get("night_scale", 1), f"{vid}: night")
        back = view.get("back")
        if back is not None and (back not in views or back == vid):
            raise Wrong("unknown_view", vid, back)
        layers = view.get("layers", {})
        if not isinstance(layers, dict):
            raise Wrong("layer", vid, "layers")
        for lid, layer in layers.items():
            if lid not in lights:
                raise Wrong("unknown_light", vid, lid)
            if not isinstance(layer, dict):
                raise Wrong("layer", vid, lid)
            same(layer.get("file"), layer.get("scale", 1), f"{vid}: {lid}")
        for lid, point in (view.get("points") or {}).items():
            if lid not in lights:
                raise Wrong("unknown_light", vid, lid)
            if not _shares(point, 2):
                raise Wrong("point", vid, lid)
        for place in view.get("places") or []:
            to = place.get("view") if isinstance(place, dict) else None
            if to not in views or to == vid:
                raise Wrong("unknown_view", vid, to)
            area = place.get("area")
            if not _shares(area, 4) or area[0] >= area[2] or area[1] >= area[3]:
                raise Wrong("area", vid, to)
    if doc.get("start") not in views:
        raise Wrong("unknown_view", "start", doc.get("start"))
    strip = doc.get("strip", [])
    if not isinstance(strip, list) or len(set(map(str, strip))) != len(strip):
        raise Wrong("strip")
    for vid in strip:
        if vid not in views:
            raise Wrong("unknown_view", "strip", vid)
    return {"id": doc["id"], "name": doc["name"], "views": len(views), "lights": len(lights), "picture": list(size),
            "icons": icons}


def check(path: Path) -> dict:
    """The whole file, each of its bytes read: raises Wrong, or tells what it holds. Blocking."""
    if path.stat().st_size > MAX_SIZE:
        raise Wrong("too_large", MAX_SIZE // 1_000_000)
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir() and not JUNK.fullmatch(i.filename)]
            if len(infos) > MAX_FILES:
                raise Wrong("too_many", "files", len(infos), MAX_FILES)
            names = {i.filename: i for i in infos}
            if len(names) != len(infos):
                raise Wrong("twice", "file")
            for i in infos:
                if i.flag_bits & 1:
                    raise Wrong("locked")
                if not NAME.fullmatch(i.filename):
                    raise Wrong("file_name", i.filename)
            if MAIN not in names:
                inner = next((n for n in names if n.endswith("/" + MAIN)), None)
                raise Wrong("in_folder", inner.split("/")[0]) if inner else Wrong("no_main")
            # What it says it holds, then what it holds: a small zip may unpack to a huge file.
            if sum(i.file_size for i in infos) > 2 * MAX_SIZE:
                raise Wrong("too_large", 2 * MAX_SIZE // 1_000_000)
            sizes = {}
            for i in infos:
                try:
                    with z.open(i) as f:
                        head = f.read(64)
                        while f.read(1 << 20):
                            pass
                except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError) as e:
                    raise Wrong("damaged", i.filename) from e
                sizes[i.filename] = picture_size(head)
            if names[MAIN].file_size > 1024 * 1024:
                raise Wrong("too_large_main")
            try:
                doc = json.loads(z.read(MAIN).decode("utf-8-sig"))
            except (ValueError, RecursionError) as e:
                raise Wrong("not_json") from e
    except zipfile.BadZipFile as e:
        raise Wrong("not_zip") from e

    def picture(name, where):
        if not isinstance(name, str) or name not in sizes:
            raise Wrong("no_picture", where, name)
        got = sizes[name]
        if got is None:
            raise Wrong("not_picture", name)
        if not 16 <= min(got) <= max(got) <= MAX_SIDE:
            raise Wrong("picture_size", name, f"{got[0]}x{got[1]}", MAX_SIDE)
        return got

    found = check_place(doc, picture)
    # An icon not there is no fault: the panel draws a plain one, and the page says how many.
    found["icons_missing"] = sum(1 for i in found.pop("icons") if i is None or sizes.get(i) is None)
    return found


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


class Place3d:
    def __init__(self, data_dir: Path):
        self.dir = data_dir / "place3d"
        self.meta = self.dir / "place3d.json"
        # What each panel measured, as it sent it: in memory only.
        self.reports: dict[str, str] = {}
        # What is set on the place, apart from its file.
        self.set = PlaceSet(data_dir)
        self._doc: tuple[str, dict] | None = None
        # Told when the file or what is set changed (Gateway.notify_place3d).
        self.changed = None

    def _file(self, sha256: str) -> Path:
        return self.dir / f"place-{sha256[:16]}.zip"

    def here(self) -> dict | None:
        doc = read_json(self.meta)
        return doc if isinstance(doc, dict) and re.fullmatch(r"[0-9a-f]{64}", str(doc.get("sha256"))) \
            and self._file(doc["sha256"]).is_file() else None

    def file(self) -> Path | None:
        doc = self.here()
        return self._file(doc["sha256"]) if doc else None

    def offer(self) -> dict | None:
        """What the panels are told: the file to have, or None."""
        doc = self.here()
        return {k: doc[k] for k in ("sha256", "size", "name")} if doc else None

    def doc(self) -> dict | None:
        """The place.json of the file here, checked when it came; read from the file again only after a new one."""
        here = self.here()
        if here is None:
            return None
        if self._doc is None or self._doc[0] != here["sha256"]:
            with zipfile.ZipFile(self._file(here["sha256"])) as z:
                self._doc = here["sha256"], json.loads(z.read(MAIN).decode("utf-8-sig"))
        return self._doc[1]

    def shown(self) -> dict | None:
        """What is set on the place here, for the panels and the page."""
        doc = self.doc()
        return self.set.shown(doc) if doc else None

    def lights(self) -> frozenset[str]:
        """The lights of Home Assistant's the place switches: none on trial, and none with no file."""
        return self.set.lights(self.doc())

    def picture(self, name: str) -> bytes | None:
        """A picture inside the file, for the page. Blocking."""
        path = self.file()
        if path is None or not NAME.fullmatch(name) or name.endswith(".json"):
            return None
        try:
            with zipfile.ZipFile(path) as z:
                return z.read(name)
        except (KeyError, OSError, zipfile.BadZipFile):
            return None

    def take(self, upload: Path) -> dict:
        """[upload] checked, then in place of the file here; Wrong leaves that one. Blocking."""
        found = check(upload)
        found |= {"sha256": _sha256(upload), "size": upload.stat().st_size}
        # Each file under its own sum: whatever is cut short, what the panels are told fits the file.
        self.dir.mkdir(parents=True, exist_ok=True)
        upload.replace(self._file(found["sha256"]))
        write_json(self.meta, found)
        for old in self.dir.glob("place-*.zip"):
            if old != self._file(found["sha256"]):
                old.unlink(missing_ok=True)
        return found

    def remove(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
        self.reports.clear()

    def report(self, panel_id: str, text) -> bool:
        if not isinstance(text, str) or not text.strip():
            return False
        self.reports[panel_id] = text[:MAX_REPORT]
        return True
