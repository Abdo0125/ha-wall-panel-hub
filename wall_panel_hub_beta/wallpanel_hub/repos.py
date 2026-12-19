"""App repositories: F-Droid and GitHub Releases, as sources for the app library (packages.py;
docs/app-repos-plan.md).

The installer browses them from the Apps page and adds an app to the library; the hub downloads
it and checks it as an uploaded file is checked. It goes on no panel then: the installer picks its
panels later, in the library, and only those install it (silently where the panel app is Android's
device owner, with a tap on the panel elsewhere). A newer version is shown, and downloaded when the
installer asks for it; then the panels that have the app install it by themselves, and no other.

- F-Droid: its official repository only. Its index (index-v1.jar, some 19 MB holding some 80 MB of
  JSON) is downloaded at most once a day, and not again while unchanged (its ETag); it is read one
  app at a time, never whole in memory, into a small summary kept in cache/fdroid.json. Each .apk
  is checked against the SHA-256 the index gives. The index's own jar signature is not checked:
  HTTPS to f-droid.org stands for it.
- GitHub: a repository by its link, as Home Assistant adds add-on repositories. Its latest release
  that is neither a draft nor a pre-release, asked at most every 6 hours and then with its ETag
  (an answer "unchanged" does not count against GitHub's limit of 60 an hour). An optional token
  raises the limit; it is kept out of the backup and never shown or logged.
- One .apk per processor: the one each panel needs, by the ABIs it reported (packages.FALLBACK for
  one that did not say). An .apk for every processor is taken alone when the release has one.

repos.json (in the backup): {"fdroid": on, "github": [{"repo": "owner/name", "added": t}]}.
github_token.json (out of it), and cache/ (out of it: read again when missing).
"""

import asyncio
import hashlib
import io
import logging
import re
import shutil
import time
import uuid
import zipfile
from json import JSONDecodeError, JSONDecoder
from pathlib import Path

import aiohttp

from . import apk, packages
from .files import read_json, write_json
from .packages import FALLBACK, Refused

log = logging.getLogger(__name__)

FDROID = "https://f-droid.org/repo/"
FDROID_INDEX = FDROID + "index-v1.jar"
GITHUB_API = "https://api.github.com"
# Where a release's files are: nothing else is downloaded for a GitHub repository.
GITHUB_FILES = "https://github.com/"
FDROID_EVERY = 24 * 3600
GITHUB_EVERY = 6 * 3600
CHECK_EVERY = 6 * 3600
MAX_REPOS = 50
MAX_INDEX = 100 * 1024 * 1024
# A plain name: no address of the user's goes to GitHub with it.
HEADERS = {"User-Agent": "Dar-Hub", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
GITHUB_LINK = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?")
GITHUB_SHORT = re.compile(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
TOKEN = re.compile(r"[A-Za-z0-9_]{20,255}")
# Words in an .apk's file name that say its processor, first match wins (x86_64 before x86).
ABI_WORDS = (
    ("arm64-v8a", ("arm64-v8a", "arm64_v8a", "arm64", "aarch64", "armv8")),
    ("armeabi-v7a", ("armeabi-v7a", "armeabi_v7a", "armv7", "armv7a", "armeabi", "arm32")),
    ("x86_64", ("x86_64", "x86-64", "x64", "amd64")),
    ("x86", ("x86", "i686", "i386")),
)


def github_repo(link: str) -> str | None:
    """"owner/name" from a repository's link (or "owner/name" itself); None if it is not one."""
    link = (link or "").strip()
    m = GITHUB_LINK.fullmatch(link) or GITHUB_SHORT.fullmatch(link)
    if not m or m.group(2) in (".", ".."):
        return None
    return f"{m.group(1)}/{m.group(2)}"


def guess_abis(name: str) -> list[str]:
    """The processor an .apk's file name says, as [abi]; [] for one for every processor."""
    n = name.lower()
    if "universal" in n:
        return []
    for abi, words in ABI_WORDS:
        if any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", n) for w in words):
            return [abi]
    return []


def choose(candidates: list[dict], panels: list[list[str]]) -> list[dict]:
    """The .apk files to download: the one for every processor if there is one, else for each panel
    (its ABIs, in its order) the first that runs on it."""
    if not candidates:
        return []
    every = [c for c in candidates if not c["abis"]]
    if every:
        return [every[0]]
    chosen: list[dict] = []
    for abis in panels or [list(FALLBACK)]:
        for abi in abis or FALLBACK:
            c = next((c for c in candidates if abi in c["abis"]), None)
            if c:
                if c not in chosen:
                    chosen.append(c)
                break
    return chosen


def github_candidates(release: dict) -> list[dict]:
    """A release's .apk files, with the processor each is for; a debug build only if nothing else."""
    assets = release.get("assets") or []
    plain = [a for a in assets if "debug" not in a["name"].lower()] or assets
    out = []
    for a in plain:
        digest = a.get("digest") or ""
        out.append({"url": a["url"], "size": a.get("size") or 0, "name": a["name"], "abis": guess_abis(a["name"]),
                    "sha256": digest[7:] if digest.startswith("sha256:") else None})
    every = sorted((c for c in out if not c["abis"]), key=lambda c: ("universal" not in c["name"].lower(), len(c["name"])))
    return every[:1] + [c for c in out if c["abis"]] if every else out


def fdroid_candidates(app: dict) -> list[dict]:
    return [{"url": FDROID + v["apk"], "size": v["size"], "name": v["apk"], "abis": v["abis"], "sha256": v["sha256"]}
            for v in app["versions"]]


# ---- F-Droid's index, read one app at a time ----

class _Stream:
    """Values out of a JSON text read in pieces: at most one value (an app) whole in memory."""

    def __init__(self, text):
        self.text, self.buf, self.pos, self.eof = text, "", 0, False
        self.dec = JSONDecoder()

    def _more(self) -> bool:
        if self.eof:
            return False
        chunk = self.text.read(1 << 20)
        if not chunk:
            self.eof = True
            return False
        self.buf, self.pos = self.buf[self.pos:] + chunk, 0
        return True

    def peek(self) -> str:
        while True:
            while self.pos < len(self.buf) and self.buf[self.pos] in " \t\r\n":
                self.pos += 1
            if self.pos < len(self.buf) or not self._more():
                return self.buf[self.pos] if self.pos < len(self.buf) else ""

    def take(self, ch: str) -> bool:
        if self.peek() == ch:
            self.pos += 1
            return True
        return False

    def expect(self, ch: str) -> None:
        if not self.take(ch):
            raise ValueError(f"expected {ch!r}")

    def value(self):
        self.peek()
        while True:
            try:
                v, end = self.dec.raw_decode(self.buf, self.pos)
                # A number at the end of what is read may go on in the next piece.
                if end < len(self.buf) or self.eof:
                    self.pos = end
                    return v
            except JSONDecodeError:
                if self.eof:
                    raise
            if not self._more():
                v, self.pos = self.dec.raw_decode(self.buf, self.pos)
                return v

    def items(self):
        """An array's values, one by one."""
        self.expect("[")
        while not self.take("]"):
            yield self.value()
            self.take(",")

    def pairs(self):
        """An object's keys and values, one by one."""
        self.expect("{")
        while not self.take("}"):
            key = self.value()
            self.expect(":")
            yield key, self.value()
            self.take(",")


def _localized(app: dict, key: str) -> str:
    v = app.get(key)
    if isinstance(v, str) and v:
        return v
    loc = app.get("localized") if isinstance(app.get("localized"), dict) else {}
    for lang in ("en-US", "en-GB", "en"):
        if isinstance(loc.get(lang), dict) and isinstance(loc[lang].get(key), str) and loc[lang][key]:
            return loc[lang][key]
    for d in loc.values():
        if isinstance(d, dict) and isinstance(d.get(key), str) and d[key]:
            return d[key]
    return ""


def _release(app: dict, versions: list) -> list[dict]:
    """The suggested release's files (one, or one per processor), newest first."""
    ok = [v for v in versions if isinstance(v, dict) and isinstance(v.get("apkName"), str) and "/" not in v["apkName"]
          and v.get("hashType") == "sha256" and isinstance(v.get("hash"), str) and isinstance(v.get("versionCode"), int)]
    if app["suggested"]:
        ok = [v for v in ok if v["versionCode"] <= app["suggested"]] or ok
    if not ok:
        return []
    best = max(ok, key=lambda v: v["versionCode"])
    group = sorted((v for v in ok if v.get("versionName") == best.get("versionName")), key=lambda v: -v["versionCode"])[:8]
    return [{"code": v["versionCode"], "name": str(v.get("versionName") or v["versionCode"])[:40], "apk": v["apkName"],
             "sha256": v["hash"].lower(), "size": v.get("size") if isinstance(v.get("size"), int) else 0,
             "min_sdk": v.get("minSdkVersion") if isinstance(v.get("minSdkVersion"), int) else None,
             "abis": [a for a in v.get("nativecode") or [] if isinstance(a, str) and packages.ABI.fullmatch(a)],
             "signer": v.get("signer") if isinstance(v.get("signer"), str) else None} for v in group]


def read_index(path: Path) -> dict[str, dict]:
    """F-Droid's index-v1.jar, as {package: {name, summary, suggested, versions}}. Blocking."""
    apps: dict[str, dict] = {}
    with zipfile.ZipFile(path) as z, z.open("index-v1.json") as raw:
        s = _Stream(io.TextIOWrapper(raw, encoding="utf-8"))
        for key, _ in _top(s):
            if key == "apps":
                for app in s.items():
                    pkg = app.get("packageName") if isinstance(app, dict) else None
                    if not isinstance(pkg, str) or not packages.PACKAGE.fullmatch(pkg):
                        continue
                    try:
                        code = int(app.get("suggestedVersionCode") or 0)
                    except (TypeError, ValueError):
                        code = 0
                    apps[pkg] = {"name": _localized(app, "name")[:80] or pkg, "summary": _localized(app, "summary")[:160],
                                 "suggested": code, "versions": []}
            elif key == "packages":
                for pkg, versions in s.pairs():
                    if pkg in apps and isinstance(versions, list):
                        apps[pkg]["versions"] = _release(apps[pkg], versions)
            else:
                s.value()
    return {pkg: a for pkg, a in apps.items() if a["versions"]}


def _top(s: _Stream):
    """The top object's keys; the caller reads each value."""
    s.expect("{")
    while not s.take("}"):
        key = s.value()
        s.expect(":")
        yield key, None
        s.take(",")


class Repos:
    def __init__(self, data_dir: Path, store, library: packages.Packages, session: aiohttp.ClientSession):
        self.store, self.library, self.session = store, library, session
        self.data_dir = data_dir
        self.file = data_dir / "repos.json"
        self.token_file = data_dir / "github_token.json"
        self.cache = data_dir / "cache"
        self.load()
        # F-Droid's summary, read from cache/fdroid.json when first needed.
        self.fdroid: dict[str, dict] | None = None
        self.fdroid_state = {"state": "idle", "error": None, "fetched": 0}
        self._fdroid_task: asyncio.Task | None = None
        # Each GitHub repository's latest release: {repo: {fetched, etag, release, error}}.
        self.github: dict[str, dict] = read_json(self.cache / "github.json") or {}
        # Downloads under way or failed: {key: {state, done, total, label, error}}.
        self.jobs: dict[str, dict] = {}
        self._tasks: set[asyncio.Task] = set()
        self.checked = 0
        library.picked = self._fill_soon

    # ---- what is set ----

    def load(self) -> None:
        doc = read_json(self.file)
        doc = doc if isinstance(doc, dict) else {}
        repos = [r for r in doc.get("github") or [] if isinstance(r, dict) and isinstance(r.get("repo"), str)
                 and github_repo(r["repo"]) == r["repo"]]
        self.settings = {"fdroid": doc.get("fdroid", True) is not False, "github": repos[:MAX_REPOS]}

    def _save(self) -> None:
        write_json(self.file, self.settings)

    def _token(self) -> str | None:
        doc = read_json(self.token_file, private=True)
        return doc.get("token") if isinstance(doc, dict) and isinstance(doc.get("token"), str) else None

    def set_token(self, token: str | None) -> None:
        if not token:
            self.token_file.unlink(missing_ok=True)
            return
        if not TOKEN.fullmatch(token):
            raise Refused("not a GitHub token")
        write_json(self.token_file, {"token": token}, private=True)

    def set_fdroid(self, on: bool) -> None:
        self.settings["fdroid"] = bool(on)
        self._save()

    async def add_github(self, link: str) -> dict:
        repo = github_repo(link)
        if repo is None:
            raise Refused("not a GitHub repository's link (https://github.com/owner/name)")
        if any(r["repo"].lower() == repo.lower() for r in self.settings["github"]):
            raise Refused("this repository is added already")
        if len(self.settings["github"]) >= MAX_REPOS:
            raise Refused("too many repositories")
        c = await self._github_latest(repo, force=True)
        if c.get("error") and not c.get("release"):
            self.github.pop(repo, None)
            raise Refused(c["error"])
        self.settings["github"].append({"repo": repo, "added": int(time.time())})
        self._save()
        return self.view()

    def remove_github(self, repo: str) -> None:
        self.settings["github"] = [r for r in self.settings["github"] if r["repo"] != repo]
        self._save()

    # ---- for the page ----

    def view(self) -> dict:
        return {
            "fdroid": {"enabled": self.settings["fdroid"], **self.fdroid_state,
                       "count": len(self.fdroid) if self.fdroid is not None else None},
            "github": [{"repo": r["repo"], "url": f"https://github.com/{r['repo']}", **self._release_view(r["repo"])}
                       for r in self.settings["github"]],
            "token_set": self._token() is not None,
            "jobs": [{"key": k, **v} for k, v in self.jobs.items()],
            "checked": self.checked,
        }

    def _release_view(self, repo: str) -> dict:
        c = self.github.get(repo) or {}
        rel = c.get("release")
        return {"error": c.get("error"), "fetched": c.get("fetched"),
                "release": {"tag": rel["tag"], "name": rel["name"], "published": rel.get("published"),
                            "apks": [a["name"] for a in rel["assets"]]} if rel else None,
                "in_library": any((e.get("source") or {}).get("repo") == repo for e in self.library.apps if not e.get("remove"))}

    def available(self, entry: dict) -> dict | None:
        """A newer version in the app's repository, if one is known: {version_name}."""
        src = entry.get("source") or {}
        if src.get("kind") == "fdroid" and self.fdroid:
            app = self.fdroid.get(entry["package"])
            if app and app["versions"] and app["versions"][0]["code"] > (src.get("release") or 0):
                return {"version_name": app["versions"][0]["name"]}
        elif src.get("kind") == "github":
            rel = (self.github.get(src.get("repo")) or {}).get("release")
            if rel and rel["assets"] and rel["tag"] != src.get("tag"):
                return {"version_name": rel["tag"]}
        return None

    async def search_fdroid(self, q: str) -> dict:
        """F-Droid's apps matching [q]; its index read first if needed (the answer says loading)."""
        if not self.settings["fdroid"]:
            raise Refused("F-Droid is turned off under Repositories")
        self._ensure_fdroid()
        if self.fdroid is None:
            return {**self.fdroid_state, "apps": []}
        q = (q or "").strip().lower()
        in_lib = {e["package"] for e in self.library.apps if not e.get("remove")}
        found = []
        for pkg, a in self.fdroid.items():
            name = a["name"].lower()
            if q and q not in name and q not in pkg.lower() and q not in a["summary"].lower():
                continue
            rank = (0 if name.startswith(q) else 1 if q in name else 2) if q else 0
            found.append((rank, name, pkg, a))
        found.sort(key=lambda x: (x[0], x[1]))
        return {**self.fdroid_state, "total": len(found), "apps": [
            {"package": pkg, "name": a["name"], "summary": a["summary"], "version_name": a["versions"][0]["name"],
             "abis": sorted({x for v in a["versions"] for x in v["abis"]}), "in_library": pkg in in_lib}
            for _, _, pkg, a in found[:60]]}

    # ---- F-Droid ----

    def _ensure_fdroid(self, force: bool = False) -> None:
        if self.fdroid is None:
            doc = read_json(self.cache / "fdroid.json")
            if isinstance(doc, dict) and isinstance(doc.get("apps"), dict):
                self.fdroid = doc["apps"]
                self.fdroid_state = {"state": "ready", "error": None, "fetched": doc.get("fetched") or 0}
        stale = time.time() - (self.fdroid_state.get("fetched") or 0) > FDROID_EVERY
        if (self.fdroid is None or stale or force) and not (self._fdroid_task and not self._fdroid_task.done()):
            if self.fdroid is None:
                # Said at once: the page shows it is reading, not that nothing is found.
                self.fdroid_state = {**self.fdroid_state, "state": "loading", "error": None}
            self._fdroid_task = asyncio.create_task(self._load_fdroid())

    async def _load_fdroid(self) -> None:
        meta = read_json(self.cache / "fdroid-meta.json") or {}
        jar = self.cache / "fdroid-index.jar"
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            headers = {"User-Agent": HEADERS["User-Agent"]}
            if meta.get("etag") and self.fdroid is not None:
                headers["If-None-Match"] = meta["etag"]
            async with self.session.get(FDROID_INDEX, headers=headers, timeout=aiohttp.ClientTimeout(total=600)) as r:
                if r.status == 304:
                    self.fdroid_state = {"state": "ready", "error": None, "fetched": time.time()}
                    self._save_fdroid()
                    return
                if r.status != 200:
                    raise Refused(f"F-Droid answered {r.status}")
                part = jar.with_suffix(".part")
                total = 0
                with open(part, "wb") as f:
                    async for chunk in r.content.iter_chunked(1 << 20):
                        total += len(chunk)
                        if total > MAX_INDEX:
                            raise Refused("F-Droid's index is larger than expected")
                        f.write(chunk)
                part.replace(jar)
                etag = r.headers.get("ETag")
            try:
                apps = await asyncio.to_thread(read_index, jar)
            finally:
                # The summary holds what is needed.
                jar.unlink(missing_ok=True)
            self.fdroid = apps
            self.fdroid_state = {"state": "ready", "error": None, "fetched": time.time()}
            write_json(self.cache / "fdroid-meta.json", {"etag": etag})
            self._save_fdroid()
            log.info("F-Droid's index read: %d apps", len(apps))
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, KeyError, zipfile.BadZipFile, Refused) as e:
            log.warning("F-Droid's index not read: %s", e)
            self.fdroid_state = {**self.fdroid_state, "state": "ready" if self.fdroid is not None else "error",
                                 "error": f"F-Droid's list was not read: {e}"}

    def _save_fdroid(self) -> None:
        write_json(self.cache / "fdroid.json", {"fetched": self.fdroid_state["fetched"], "apps": self.fdroid})

    async def _fdroid_ready(self) -> dict[str, dict]:
        self._ensure_fdroid()
        if self._fdroid_task and not self._fdroid_task.done() and self.fdroid is None:
            await self._fdroid_task
        if self.fdroid is None:
            raise Refused(self.fdroid_state.get("error") or "F-Droid's list is not read yet")
        return self.fdroid

    # ---- GitHub ----

    async def _github_latest(self, repo: str, force: bool = False) -> dict:
        c = self.github.get(repo) or {}
        now = time.time()
        if not force and c.get("release") and now - (c.get("fetched") or 0) < GITHUB_EVERY:
            return c
        headers = dict(HEADERS)
        if c.get("etag") and c.get("release"):
            headers["If-None-Match"] = c["etag"]
        token = self._token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            async with self.session.get(f"{GITHUB_API}/repos/{repo}/releases/latest", headers=headers,
                                        timeout=aiohttp.ClientTimeout(total=30)) as r:
                if r.status == 304:
                    c = {**c, "fetched": now, "error": None}
                elif r.status == 404:
                    c = {**c, "fetched": now, "error": "no such repository, or it has no release"}
                elif r.status in (403, 429):
                    c = {**c, "fetched": c.get("fetched") or 0,
                         "error": "GitHub's limit is reached: try again in an hour, or add a token under Repositories"}
                elif r.status == 401:
                    c = {**c, "error": "GitHub refused the token: change or clear it under Repositories"}
                elif r.status != 200:
                    c = {**c, "error": f"GitHub answered {r.status}"}
                else:
                    body = await r.json()
                    assets = [{"name": str(a.get("name"))[:200], "url": a.get("browser_download_url"), "size": a.get("size") or 0,
                               "digest": a.get("digest") if isinstance(a.get("digest"), str) else None}
                              for a in body.get("assets") or [] if isinstance(a, dict)
                              and str(a.get("name", "")).lower().endswith(".apk")
                              and str(a.get("browser_download_url", "")).startswith(GITHUB_FILES)]
                    tag = str(body.get("tag_name") or "")[:60]
                    c = {"fetched": now, "etag": r.headers.get("ETag"),
                         "release": {"tag": tag, "name": str(body.get("name") or tag)[:120],
                                     "published": body.get("published_at"), "assets": assets},
                         "error": None if assets else "its latest release has no .apk"}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            c = {**c, "error": f"GitHub was not reached: {e}"}
        self.github[repo] = c
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            write_json(self.cache / "github.json", self.github)
        except OSError:
            pass
        return c

    # ---- downloads ----

    def _panels_abis(self) -> list[list[str]]:
        return [self.library.panel_abis(pid) for pid in self.store.panels]

    async def _candidates(self, source: dict) -> tuple[list[dict], dict]:
        """The files of the source's current release, and the source as it will be stored."""
        if source["kind"] == "fdroid":
            app = (await self._fdroid_ready()).get(source["package"])
            if app is None:
                raise Refused("F-Droid no longer has this app")
            return fdroid_candidates(app), {"kind": "fdroid", "package": source["package"], "name": app["name"],
                                            "release": app["versions"][0]["code"]}
        repo = source["repo"]
        c = await self._github_latest(repo, force=True)
        rel = c.get("release")
        if not rel or not rel["assets"]:
            raise Refused(c.get("error") or "its latest release has no .apk")
        return github_candidates(rel), {"kind": "github", "repo": repo, "name": repo.split("/")[1], "tag": rel["tag"]}

    def start(self, key: str, label: str, work) -> dict:
        """[work] in the background, as a job the page follows."""
        if self.jobs.get(key, {}).get("state") == "downloading":
            raise Refused("this app is being downloaded already")
        job = {"state": "downloading", "done": 0, "total": 0, "label": label, "error": None}
        self.jobs[key] = job

        async def run():
            try:
                await work(job)
                self.jobs.pop(key, None)
            except Refused as e:
                job.update(state="failed", error=str(e))
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, apk.NotAnApp) as e:
                job.update(state="failed", error=f"not downloaded: {e}")
            except Exception as e:  # noqa: BLE001 (said on the page, and logged)
                log.exception("app from a repository not added")
                job.update(state="failed", error=str(e))
        task = asyncio.create_task(run())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return job

    def dismiss(self, key: str) -> None:
        if self.jobs.get(key, {}).get("state") != "downloading":
            self.jobs.pop(key, None)

    def add(self, kind: str, ref: str) -> dict:
        """An app of a repository into the library: F-Droid's by package, GitHub's by repository."""
        if kind == "fdroid":
            if not self.settings["fdroid"]:
                raise Refused("F-Droid is turned off under Repositories")
            if not packages.PACKAGE.fullmatch(ref or ""):
                raise Refused("not a package name")
            source, key = {"kind": "fdroid", "package": ref}, ref
            label = (self.fdroid or {}).get(ref, {}).get("name") or ref
        elif kind == "github":
            if not any(r["repo"] == ref for r in self.settings["github"]):
                raise Refused("add the repository first")
            source, key, label = {"kind": "github", "repo": ref}, f"github:{ref}", ref
        else:
            raise Refused("not a repository")
        return self.start(key, label, lambda job: self._fetch(source, job, newer=False, package=ref if kind == "fdroid" else None))

    def upgrade(self, package: str) -> dict:
        """The app's newer version from its repository."""
        e = self.library.get(package)
        if e is None or e.get("remove") or not e.get("source"):
            raise Refused("this app does not come from a repository")
        src = e["source"]
        return self.start(package, (self.fdroid or {}).get(package, {}).get("name") or package,
                          lambda job: self._fetch(src, job, newer=True, package=package))

    def upgrade_all(self) -> int:
        n = 0
        for e in list(self.library.apps):
            if not e.get("remove") and self.available(e) and self.jobs.get(e["package"], {}).get("state") != "downloading":
                self.upgrade(e["package"])
                n += 1
        return n

    async def _fetch(self, source: dict, job: dict, newer: bool, package: str | None) -> None:
        candidates, stored = await self._candidates(source)
        chosen = choose(candidates, self._panels_abis())
        if not chosen:
            raise Refused("no .apk in it runs on these panels' processors")
        job["total"] = sum(c["size"] or 0 for c in chosen)
        work = self.data_dir / "apps" / f".repo-{uuid.uuid4().hex}"
        work.mkdir(parents=True)
        try:
            paths = []
            for n, c in enumerate(chosen):
                dest = work / f"dl{n}.apk"
                await self._download(c, dest, job)
                paths.append((dest, c["abis"]))
            if len(chosen) == 1 and not chosen[0]["abis"]:
                found = await asyncio.to_thread(packages._read_app, [paths[0][0]], work / "app")
            else:
                found = await asyncio.to_thread(packages.read_variants, paths, work / "app")
            if package and found["package"] != package:
                raise Refused(f"the file is {found['package']}, not {package}")
            await self.library.from_repository(found, work / "app", stored, newer=newer)
        finally:
            await asyncio.to_thread(shutil.rmtree, work, True)

    async def _download(self, c: dict, dest: Path, job: dict) -> None:
        h = hashlib.sha256()
        size = 0
        async with self.session.get(c["url"], headers={"User-Agent": HEADERS["User-Agent"]},
                                    timeout=aiohttp.ClientTimeout(total=1800, sock_read=120)) as r:
            if r.status != 200:
                raise Refused(f"{c['name']}: the server answered {r.status}")
            with open(dest, "wb") as f:
                async for chunk in r.content.iter_chunked(1 << 20):
                    size += len(chunk)
                    if size > packages.MAX_SIZE:
                        raise Refused("the app is larger than allowed")
                    h.update(chunk)
                    f.write(chunk)
                    job["done"] += len(chunk)
        if c.get("sha256") and h.hexdigest() != c["sha256"].lower():
            raise Refused(f"{c['name']}: its SHA-256 is not the one its repository gives")

    # ---- now and then ----

    async def check(self, force: bool = False) -> None:
        """What is newer in the repositories of the library's apps; and, for an app with one .apk
        per processor, the file a newly paired panel needs, of the same release."""
        kinds = {(e.get("source") or {}).get("kind") for e in self.library.apps if not e.get("remove")}
        if "fdroid" in kinds and self.settings["fdroid"]:
            self._ensure_fdroid(force=force)
            if self._fdroid_task and not self._fdroid_task.done():
                await self._fdroid_task
        repos = {e["source"]["repo"] for e in self.library.apps if (e.get("source") or {}).get("kind") == "github"}
        for r in self.settings["github"]:
            if r["repo"] in repos or force:
                await self._github_latest(r["repo"], force=force)
        self.checked = time.time()
        for e in list(self.library.apps):
            await self.fill(e["package"])

    def _fill_soon(self, package: str) -> None:
        """[fill], in the background: the page's save does not wait for a repository."""
        task = asyncio.create_task(self.fill(package))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def fill(self, package: str) -> None:
        """For an app with one .apk per processor: the file a panel picked for it needs, of the same
        release, when none of those here runs on it."""
        e = self.library.get(package)
        if e is None or e.get("remove") or not e.get("variants") or e.get("files") or not e.get("source") \
                or self.available(e) or self.jobs.get(package, {}).get("state") == "downloading":
            return
        if any(self.library.variant_for(e, pid) is None for pid in self.library.targets(e)):
            try:
                candidates, _ = await self._candidates(e["source"])
                have = {a for v in e["variants"] for a in v["abis"]}
                if any(set(c["abis"]) - have for c in choose(candidates, self._panels_abis())):
                    self.start(package, package, lambda job, s=e["source"]: self._fetch(s, job, newer=False, package=package))
            except Refused as err:
                log.info("%s: no file for a picked panel's processor: %s", package, err)

    async def run(self) -> None:
        await asyncio.sleep(120)
        while True:
            try:
                await self.check()
            except Exception:  # noqa: BLE001 (next time)
                log.exception("the app repositories were not checked")
            await asyncio.sleep(CHECK_EVERY)

