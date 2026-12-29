"""Two HTTP servers.

- Panel API (LAN, panel_port, and encrypted on tls_port: docs/lan-tls-plan.md): discovery check,
  pairing, WebSocket gateway.
- Management UI (ingress_port): opened from the Home Assistant sidebar. Requests are
  accepted only from the Supervisor's ingress proxy, so the LAN cannot reach it.
"""

import asyncio
import base64
import ipaddress
import logging
import re
import shutil
import time
from pathlib import Path

import aiohttp
from aiohttp import web

from . import adb_hold, backup, boot_check, boot_logo, install_link, packages, panel_app, place3d, place3d_set, provision, room_menu
from .airplay import AirPlayInvalid
from .cards import REGISTRY, offered_options
from . import device_setup
from .intercom import ECHO, IntercomInvalid
from .intercom import addresses as intercom_addresses
from .catalog import CatalogCache, device_types, features_of, values_of, with_types
from .config import DEFAULT_ACCESS, ConfigInvalid
from .pins import PinInvalid, hash_pin
from .gateway import Gateway, public, refused_in_clear
from .scenes import SceneFailed, SceneInvalid
from .settings import VERSION
from .store import SETTINGS, LayoutConflict, LayoutInvalid, NotRevealed, PairingBusy, Store, layout_summary
from .uploads import PART, Refused, Uploads

STATIC = Path(__file__).parent / "static"
# Page files whose type the system may not know (aiohttp reads its own table once): the light
# fittings' pictures in static/fixtures/.
PAGE_FILE_TYPES = {".webp": "image/webp"}
# The page's files, under a path that changes with each version and has no "/static/" in it:
# Home Assistant's service worker (before 2026.10) kept any ".../static/..." file forever,
# whatever its "?v=", so an updated add-on showed its old page until the browser was cleared.
ASSETS = f"ui/{VERSION}/"
# The add-on's own icon, the one the add-on store shows: beside wallpanel_hub/ here and in the
# image (Dockerfile). The Beta add-on's folder holds the Beta one (tools/publish_addon.py), so each
# channel's page shows its own; one source, no copy in static/.
ICON = Path(__file__).parent.parent / "icon.png"
# The header the HA integration adds to a pairing request it forwards (docs/audit-9-security.md, item 3).
VIA_HEADER = "X-Wallpanel-Via"
log = logging.getLogger(__name__)


def panel_api(store: Store, gateway: Gateway, install: install_link.InstallLink | None = None) -> web.Application:
    app = web.Application(client_max_size=256 * 1024)

    async def info(_):
        return web.json_response({"service": "wall_panel_hub", "version": VERSION, **gateway.tls_offer()})

    async def pair(request: web.Request):
        try:
            body = await request.json()
            panel_id = str(body["panel_id"])[:64]
        except Exception:
            raise web.HTTPBadRequest(text="panel_id required")
        token = body.get("provision_token")
        # Set by the HA integration on what it forwards; a LAN client that sets it only lowers its own place.
        via_ha = request.headers.get(VIA_HEADER) == "ha"
        # On the encrypted port, the code is bound to the hub's pin when the panel commits to a nonce.
        secure = request.secure and gateway.tls is not None
        try:
            req = store.request_pairing(panel_id, str(body.get("name", "")), str(body.get("model", "")),
                                        str(body.get("platform", "android")), body.get("type"),
                                        token if isinstance(token, str) else None, via_ha,
                                        tls=secure, commit=body.get("commit") if secure else None)
        except PairingBusy:
            raise web.HTTPTooManyRequests(text="too many pairing requests, try again later")
        out = {"request_id": req.request_id, "code": req.code}
        if req.nonce_hub:
            out["nonce"] = req.nonce_hub
        return web.json_response(out)

    async def pair_reveal(request: web.Request):
        """The panel's nonce, on the connection it pinned: the code is made from it and the hub's pin."""
        if not request.secure or gateway.tls is None:
            raise web.HTTPNotFound()
        try:
            nonce = str((await request.json())["nonce"])
        except Exception:
            raise web.HTTPBadRequest(text="nonce required")
        if not store.reveal(request.match_info["rid"], nonce, gateway.tls.spki):
            raise web.HTTPBadRequest(text="not the nonce committed to")
        return web.json_response({"ok": True})

    async def pair_status(request: web.Request):
        return web.json_response(store.pairing_status(request.match_info["rid"], request.secure))

    async def media(request: web.Request):
        """A sound HA keeps (TTS, its media folder), handed to a panel on the add-on's network
        for HA's command to its speaker (speakers.py): only the paths handed out."""
        token = request.match_info["token"]
        path = gateway.speakers.media_path(token) if gateway.speakers else None
        if path is None or refused_in_clear(store.panels.get(gateway.speakers.media_panel(token) or ""), request):
            raise web.HTTPNotFound()
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=60)
        headers = dict(gateway.ha_auth)
        if "Range" in request.headers:
            headers["Range"] = request.headers["Range"]
        try:
            async with gateway.session.get(gateway.ha_http + path, headers=headers, timeout=timeout) as upstream:
                resp = web.StreamResponse(status=upstream.status, headers={
                    k: v for k, v in upstream.headers.items()
                    if k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Cache-Control")})
                await resp.prepare(request)
                async for chunk in upstream.content.iter_any():
                    await resp.write(chunk)
                await resp.write_eof()
                return resp
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            log.warning("sound for a panel failed: %s", e)
            raise web.HTTPBadGateway()

    async def integration(request: web.Request):
        if gateway.speakers is None:
            raise web.HTTPServiceUnavailable()
        return await gateway.speakers.handle(request)

    async def hls(request: web.Request):
        """HA's HLS video of a camera (camera/stream), for panels on the add-on's network.

        The address carries HA's own token for the stream, handed out to a panel for its own
        cameras only; HA serves these without a login too. Panels connected through HA's
        address fetch them from HA itself."""
        # Within the stream's own files: no step out of it.
        if any(part in ("", ".", "..") for part in request.match_info["tail"].split("/")):
            raise web.HTTPNotFound()
        token, tail = request.match_info["token"], request.match_info["tail"]
        url, query, session = f"{gateway.ha_http}/api/hls/{token}/{tail}", dict(request.query), gateway.session
        # A door's own video (door_video.py): from the hub's go2rtc, by the token the panel was given.
        video = gateway.door_video
        if video is not None and token in video.tokens:
            found = video.hls_url(token, tail)
            if found is None:
                raise web.HTTPNotFound()
            url, query, session = found[0], {**query, **found[1]}, video.client()
        timeout = aiohttp.ClientTimeout(total=60, sock_connect=10)
        try:
            async with session.get(url, params=query, timeout=timeout) as upstream:
                resp = web.StreamResponse(status=upstream.status, headers={
                    k: v for k, v in upstream.headers.items() if k in ("Content-Type", "Cache-Control")})
                await resp.prepare(request)
                async for chunk in upstream.content.iter_any():
                    await resp.write(chunk)
                await resp.write_eof()
                return resp
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            log.warning("camera video failed: %s", e)
            raise web.HTTPBadGateway()

    app.router.add_get("/api/info", info)
    app.router.add_get(r"/api/hls/{token:[a-f0-9]+}/{tail:[A-Za-z0-9_./-]+}", hls)
    app.router.add_post("/api/pair", pair)
    app.router.add_get(r"/api/pair/{rid:[A-Za-z0-9_-]{1,64}}", pair_status)
    app.router.add_post(r"/api/pair/{rid:[A-Za-z0-9_-]{1,64}}/reveal", pair_reveal)
    app.router.add_get("/api/websocket", gateway.handle)
    app.router.add_get(r"/api/media/{token:[a-f0-9]{32}}", media)

    async def airplay(request: web.Request):
        if getattr(gateway, "airplay", None) is None:
            raise web.HTTPNotFound()
        if refused_in_clear(store.panels.get(gateway.airplay.panel_of(request.match_info["token"]) or ""), request):
            raise web.HTTPNotFound()
        return await gateway.airplay.stream(request)

    app.router.add_get(r"/api/airplay/{token:[a-f0-9]{32}}", airplay)
    app.router.add_get("/api/integration", integration)

    # The install link (install_link.py): the page a new panel's browser opens, and the app's file.
    async def install_page(request: web.Request):
        code = request.match_info["code"]
        if install is None or panel_app.path() is None or not install.check(code):
            raise web.HTTPNotFound()
        return web.Response(text=install_link.page(code, request.headers.get("Accept-Language")),
                            content_type="text/html", headers={"Cache-Control": "no-store"})

    async def install_file(request: web.Request):
        path = panel_app.path()
        name = install_link.file_name()
        if install is None or path is None or not install.check(request.match_info["code"]) or request.match_info["name"] != name:
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={
            "Content-Type": panel_app.MIME,
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        })

    # An app update the hub offered this panel (app_updates.py): with the panel's key only.
    async def update_file(request: web.Request, dm: bool):
        key = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        panel = store.authenticate(key) if key else None
        if panel is None or refused_in_clear(panel, request):
            raise web.HTTPUnauthorized()
        offer = gateway.updates.offer(panel.id)
        path = panel_app.dm_path() if dm else panel_app.path()
        if offer is None or path is None or (dm and "dm" not in offer):
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={
            "Content-Type": "application/octet-stream" if dm else panel_app.MIME,
            "Cache-Control": "no-store",
        })

    async def update_apk(request: web.Request):
        return await update_file(request, dm=False)

    async def update_dm(request: web.Request):
        return await update_file(request, dm=True)

    app.router.add_get("/api/app/file", update_apk)
    app.router.add_get("/api/app/dm", update_dm)

    # A managed app's file (packages.py): with the panel's key, only of an app on its list.
    async def package_file(request: web.Request):
        key = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        panel = store.authenticate(key) if key else None
        if panel is None or refused_in_clear(panel, request):
            raise web.HTTPUnauthorized()
        found = gateway.packages.file_for(panel.id, request.match_info["package"], request.match_info["name"])             if gateway.packages is not None else None
        if found is None or not found.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(found, headers={"Content-Type": panel_app.MIME, "Cache-Control": "no-store"})

    app.router.add_get(r"/api/packages/{package:[A-Za-z0-9_.]+}/{name:[A-Za-z0-9_.]+\.apk}", package_file)

    # The 3D place's file (place3d.py): with the panel's key.
    async def place_file(request: web.Request):
        key = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        panel = store.authenticate(key) if key else None
        if panel is None or refused_in_clear(panel, request):
            raise web.HTTPUnauthorized()
        found = gateway.place3d.file() if gateway.place3d is not None else None
        if found is None:
            raise web.HTTPNotFound()
        return web.FileResponse(found, headers={"Content-Type": "application/zip", "Cache-Control": "no-store"})

    app.router.add_get("/api/place3d/file", place_file)

    app.router.add_get(r"/get/{code:[0-9]{1,8}}", install_page)
    app.router.add_get(r"/get/{code:[0-9]{1,8}}/{name}", install_file)
    return app


def _allowed(remote: str | None, networks: list) -> bool:
    try:
        ip = ipaddress.ip_address(remote or "")
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in n for n in networks)


def _page(name: str) -> web.Response:
    """A page that is never kept by the browser, its files under this version's path: after
    an update the browser loads the new scripts, as no cache has them under that path."""
    html = (STATIC / name).read_text(encoding="utf-8")
    html = re.sub(r'(src="|href="|url\(")static/', lambda m: m[1] + ASSETS, html)
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


@web.middleware
async def _keep_assets(request: web.Request, handler):
    """A version's files never change: the browser keeps them without asking again."""
    response = await handler(request)
    if request.path.startswith("/" + ASSETS):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


# Set one by one (store.name_floor, store.set_room_icon, store.save_looks), never by the page's forms: a form's save
# keeps them.
FLOOR_KEYS = ("floor_names", "floor_icons", "room_icons", "room_pictures")


def _with_floors(sent: dict | None, before: dict | None) -> dict:
    """[sent] (a page's defaults or overrides) with the floors' names and icons [before] had."""
    kept = {k: v for k, v in (before or {}).items() if k in FLOOR_KEYS}
    return {**{k: v for k, v in (sent or {}).items() if k not in FLOOR_KEYS}, **kept}


def _changed_meanwhile(doc: dict, body: dict) -> bool:
    """A page's save carries what it had for the fields it sends ("before"): one changed since,
    on a panel or in another window, is not overwritten (docs/audit-6-settings.md, item 4). The
    floors aside: a form never changes them."""
    before = body.get("before")
    if not isinstance(before, dict):
        return False
    def plain(value):
        return {k: v for k, v in value.items() if k not in FLOOR_KEYS} if isinstance(value, dict) else value
    return any(plain(doc.get(k)) != plain(before.get(k)) for k in body if k != "before" and k in before)


def _without_pins(doc: dict) -> dict:
    """PIN hashes stay in the hub (and on the panels); the page only learns whether one is set."""
    out = {k: v for k, v in doc.items() if k not in ("installer_pin", "user_pin")}
    out["installer_pin_set"] = bool(doc.get("installer_pin"))
    out["user_pin_set"] = bool(doc.get("user_pin"))
    return out


async def _page_file_types(request: web.Request, response: web.StreamResponse):
    """A page file served with its own type, the same on every system (PAGE_FILE_TYPES)."""
    kind = PAGE_FILE_TYPES.get(Path(request.path).suffix.lower())
    if kind and request.path.startswith("/" + ASSETS):
        response.content_type = kind


def management_ui(store: Store, gateway: Gateway, allowed: tuple[str, ...],
                  catalog: CatalogCache | None = None, browser=None, intercom=None,
                  install: install_link.InstallLink | None = None, provisioner=None) -> web.Application:
    networks = [ipaddress.ip_network(n) for n in allowed]

    @web.middleware
    async def ingress_only(request: web.Request, handler):
        if not _allowed(request.remote, networks):
            log.warning("management UI refused for %s", request.remote)
            raise web.HTTPForbidden(text=f"Open Wall Panels from the Home Assistant sidebar. ({request.remote})")
        return await handler(request)

    # A backup is the largest thing the page sends.
    app = web.Application(middlewares=[ingress_only, _keep_assets], client_max_size=backup.MAX_SIZE)

    async def index(_):
        return _page("index.html")


    # ---- layout editor ----

    async def editor_catalog(request: web.Request):
        if catalog is None:
            raise web.HTTPServiceUnavailable(text="no Home Assistant connection")
        try:
            cat = gateway.scenes.in_catalog(await catalog.get(refresh=request.query.get("refresh") == "1"))
            return web.json_response(public(with_types(cat, device_types(store.get_site()))))
        except Exception as e:  # HA down, auth... shown in the editor's message pane
            log.warning("catalog failed: %s", e)
            return web.json_response({"error": str(e)}, status=502)

    async def editor_cards(_):
        return web.json_response(REGISTRY)

    async def editor_card_options(request: web.Request):
        if catalog is None:
            raise web.HTTPServiceUnavailable(text="no Home Assistant connection")
        try:
            cat = with_types(gateway.scenes.in_catalog(await catalog.get()), device_types(store.get_site()))
        except Exception as e:  # HA down: the sheet says so
            log.warning("catalog failed: %s", e)
            return web.json_response({"error": str(e)}, status=502)
        return web.json_response(offered_options((await request.json()).get("card") or {}, features_of(cat), values_of(cat)))

    async def editor_state(_):
        return web.json_response({"panels": [
            {
                "id": p.id,
                "name": p.name,
                "model": p.model,
                "platform": p.platform,
                "type": p.type,
                "area_id": p.area_id,
                "online": gateway.online(p.id),
                "sent": store.get_layout(p.id),
                "draft": store.get_draft(p.id),
            }
            for p in sorted(store.panels.values(), key=lambda p: p.name)
        ]})

    def _panel(request: web.Request) -> str:
        pid = request.match_info["pid"]
        if pid not in store.panels:
            raise web.HTTPNotFound(text="unknown panel")
        return pid

    async def put_draft(request: web.Request):
        pid = _panel(request)
        body = await request.json()
        store.save_draft(pid, body["layout"], body.get("base_version"), body.get("looks"))
        return web.json_response({"ok": True})

    async def delete_draft(request: web.Request):
        store.delete_draft(_panel(request))
        return web.json_response({"ok": True})

    async def send_draft(request: web.Request):
        pid = _panel(request)
        force = bool((await request.json()).get("force")) if request.can_read_body else False
        looks = bool((store.get_draft(pid) or {}).get("looks"))
        try:
            saved = store.send_draft(pid, force=force)
        except KeyError:
            raise web.HTTPNotFound(text="nothing to send")
        except LayoutInvalid as e:
            log.warning("panel %s layout from the designer invalid: %s", pid, e)
            return web.json_response({"error": str(e)}, status=422)
        except LayoutConflict as e:
            return web.json_response({"conflict": True, "current": e.current}, status=409)
        log.info("panel %s layout saved from the designer: %s", pid, layout_summary(saved))
        await gateway.notify_layout(pid)
        if looks:
            await gateway.notify_config()
        return web.json_response({"version": saved["version"], "online": gateway.online(pid)})

    async def overview(_):
        now = time.time()
        requesting = {r.panel_id for r in store.pending.values() if not r.key and not r.rejected}
        discovered = [
            p for p in (browser.panels.values() if browser else [])
            if p["id"] not in store.panels and p["id"] not in requesting
        ]
        return web.json_response({
            "version": VERSION,
            # Which add-on this is (panel_app.channel): the Beta one says so in its page's name.
            "channel": panel_app.channel(),
            "boot_logo": panel_app.boot_logo(),
            "place3d": gateway.place3d is not None,
            "installer_pin_set": bool(store.get_site().get("installer_pin")),
            # Paired panels with no installer PIN, the project's or their own: anyone at them has every
            # permission, the full lock's release too (docs/audit-9-security.md, item 4).
            "open_panels": sorted(p.name for p in store.panels.values()
                                  if store.effective_config(p.id)["installer_pin"] is None),
            "set_aside": store.set_aside(),
            "discovered": sorted(discovered, key=lambda p: p["name"]),
            "panels": [
                {
                    "id": p.id,
                    "name": p.name,
                    "model": p.model,
                    "platform": p.platform,
                    "type": p.type,
                    "paired_at": p.paired_at,
                    "last_seen": p.last_seen,
                    "online": gateway.online(p.id),
                    # Encrypted on the LAN (docs/lan-tls-plan.md, 6), or through Home Assistant's address.
                    "tls": p.tls,
                    "via_ha": p.via_ha,
                    "layout_version": (store.get_layout(p.id) or {}).get("version"),
                    "app": gateway.updates.for_panel(p.id),
                    # Its card grid [columns, rows] (app 0.88.0); null: not said.
                    "grid": p.grid or None,
                    # Its screen in dp, and its menu's space for rooms (app 0.101.0); null: not said.
                    "screen": p.screen or None,
                    "menu": p.menu or None,
                    # Its app reads a layout format this add-on no longer serves (docs/audit-10-compat.md, 2).
                    "app_too_old": gateway.app_too_old(p.id),
                }
                for p in sorted(store.panels.values(), key=lambda p: p.name)
            ],
            "app": panel_app.info(),
            # The integration Home Assistant runs against the one this add-on carries (audit 10, item 5).
            "integration": gateway.speakers.integration() if gateway.speakers else None,
            "pending": [
                {"request_id": r.request_id, "panel_id": r.panel_id, "name": r.name, "model": r.model, "platform": r.platform, "type": r.type,
                 "code": r.code, "age": int(now - r.created), "via_ha": r.via_ha,
                 # Approving it takes the place of a paired panel: that panel's key stops working (item 7).
                 "replaces": store.panels[r.panel_id].name if r.panel_id in store.panels else None}
                for r in store.pending.values() if not r.key and not r.rejected
            ],
        })

    async def clear_set_aside(_):
        store.clear_set_aside()
        return web.json_response({"ok": True})

    # ---- the project in one file (backup.py) ----

    async def export_backup(_):
        name = f"wall-panel-hub-{time.strftime('%Y-%m-%d')}.zip"
        return web.Response(body=backup.export(store.dir), content_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    async def import_backup(request: web.Request):
        try:
            done = backup.restore(store.dir, await request.read())
        except backup.BackupInvalid as e:
            log.warning("backup not restored: %s", e)
            return web.json_response({"error": str(e)}, status=400)
        log.info("backup restored: %s panels, %s layouts (the project before is in %s)",
                 done["panels"], done["layouts"], backup.BEFORE)
        store.reload()
        if intercom is not None:
            intercom.load()
            await intercom.apply()
        if getattr(gateway, "airplay", None) is not None:
            gateway.airplay.load()
            await gateway.airplay.apply()
        gateway.scenes.load()
        if gateway.place3d is not None:
            gateway.place3d.set.load()
            await gateway.place3d.changed()
        if gateway.packages is not None:
            gateway.packages.load()
        if getattr(gateway, "repos", None) is not None:
            gateway.repos.load()
        # The backup's certificate, for the connections from now on: its panels trust that one.
        if gateway.tls is not None:
            gateway.tls.load()
        # Each panel connects again, as what the backup says it is (or is told it is not paired).
        for pid in list(gateway.connections):
            await gateway.disconnect(pid)
        return web.json_response(done)

    async def integration_secret(_):
        # For setting the integration up by hand: the Supervisor hands it over otherwise.
        return web.json_response({"secret": gateway.speakers.secret if gateway.speakers else None})

    # ---- intercom (intercom.py) ----

    async def intercom_view():
        registered = await intercom.registered()
        registrations = await intercom.registrations()

        def server(s: dict) -> dict:
            status = registrations.get(s["username"])
            shown = {k: v for k, v in s.items() if k not in ("secret", "talk")}
            return {**shown, "secret_set": bool(s.get("secret")), "registration": status, "monitor": intercom.monitor(s)}

        def door(d: dict) -> dict:
            return {**shown(d), "registered": registered.get(d["username"])}

        def shown(x: dict) -> dict:
            # A door station's sign-in and its video's links are in "devices", without what they hide.
            return {**{k: v for k, v in x.items() if k not in ("station", "video")},
                    "panels": x.get("panels"), "open": opening(x.get("open"))}

        def opening(o: dict | None) -> dict:
            # The door's own password stays in the add-on.
            o = o or {"kind": "none"}
            return {**{k: v for k, v in o.items() if k != "password"}, "password_set": bool(o.get("password"))}

        panels = [{"id": pid, "name": p.name,
                   "registered": registered.get(intercom.accounts.get(pid, {}).get("username", ""))}
                  for pid, p in store.panels.items()]
        return {
            "enabled": intercom.settings["enabled"],
            "sip_log": bool(intercom.settings.get("sip_log")),
            "installed": bool(intercom.binary),
            "running": intercom.running(),
            "sip_port": intercom.sip_port,
            "addresses": await intercom_addresses(),
            "echo": ECHO,
            "servers": [server(s) for s in intercom.servers],
            "numbers_via": intercom.settings.get("numbers_via"),
            "doors": [door(d) for d in intercom.doors],
            "contacts": [shown(c) for c in intercom.extra],
            "setup": await device_setup.view(gateway, secrets=True),
            "panels": panels,
        }

    async def get_intercom(_):
        if intercom is None:
            raise web.HTTPNotFound()
        return web.json_response(await intercom_view())

    async def put_intercom(request: web.Request):
        if intercom is None:
            raise web.HTTPNotFound()
        try:
            intercom.update(await _body(request))
        except IntercomInvalid as e:
            return _invalid(e)
        await intercom.apply()
        # HA's doors follow (their devices, Open buttons).
        if gateway.speakers is not None:
            await gateway.speakers.changed()
        return web.json_response(await intercom_view())

    async def save_device(request: web.Request):
        if intercom is None:
            raise web.HTTPNotFound()
        try:
            target = await device_setup.save(gateway, await _body(request), "the add-on's page")
        except IntercomInvalid as e:
            return _invalid(e)
        return web.json_response({**await intercom_view(), "saved": target})

    async def remove_device(request: web.Request):
        if intercom is None:
            raise web.HTTPNotFound()
        try:
            await device_setup.remove(gateway, request.match_info["target"], "the add-on's page")
        except KeyError:
            raise web.HTTPNotFound()
        return web.json_response(await intercom_view())

    async def check_device(request: web.Request):
        # Whether the door answers with what was typed: nothing is saved, nothing opens.
        if intercom is None:
            raise web.HTTPNotFound()
        try:
            return web.json_response(await device_setup.check(gateway, await _body(request)))
        except IntercomInvalid as e:
            return _invalid(e)

    async def device_password(request: web.Request):
        if intercom is None:
            raise web.HTTPNotFound()
        try:
            intercom.new_password(request.match_info["target"])
        except KeyError:
            raise web.HTTPNotFound()
        await intercom.apply()
        return web.json_response(await intercom_view())

    async def device_test(request: web.Request):
        # Rings the door's panels from here, to try them without anyone at the door.
        if intercom is None:
            raise web.HTTPNotFound()
        try:
            why = await intercom.test_call(request.match_info["target"])
        except KeyError:
            raise web.HTTPNotFound()
        if why:
            return web.json_response({"error": why}, status=409)
        return web.json_response({"ringing": True})

    async def get_record(_):
        # A door's call written down (call_record.py): waiting, going on, or done.
        if intercom is None:
            raise web.HTTPNotFound()
        return web.json_response(intercom.record.view())

    async def put_record(request: web.Request):
        if intercom is None:
            raise web.HTTPNotFound()
        if (await _body(request)).get("on"):
            if not intercom.running():
                return web.json_response({"error": "the intercom is not running"}, status=409)
            await intercom.record.start()
        else:
            await intercom.record.stop()
        return web.json_response(intercom.record.view())

    async def record_file(_):
        if intercom is None or intercom.record.started is None:
            raise web.HTTPNotFound()
        version = (await intercom.cli("core show version") or "").strip().split(" built by")[0]
        text = intercom.record.text([f"Dar Hub {VERSION}, {version or 'Asterisk not running'}"])
        return web.Response(text=text, content_type="text/plain", charset="utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{intercom.record.name()}"'})

    async def device_open(request: web.Request):
        # Opens the door as HA's Open button does (gateway.open_door); one opened in a call
        # only (its code in the call's sound) cannot open from here.
        if intercom is None:
            raise web.HTTPNotFound()
        target = request.match_info["target"]
        if target not in dict(intercom.devices()):
            raise web.HTTPNotFound()
        result = await gateway.open_door(target, None, calls=False, who="the add-on's page")
        if isinstance(result, str):
            return web.json_response({"error": result}, status=409)
        return web.json_response(result)

    async def approve(request: web.Request):
        try:
            panel = store.approve(request.match_info["rid"])
        except KeyError:
            raise web.HTTPNotFound(text="request expired")
        except NotRevealed:
            raise web.HTTPConflict(text="the panel has not shown its code yet")
        return web.json_response({"ok": True, "panel_id": panel.id})

    async def reject(request: web.Request):
        store.reject(request.match_info["rid"])
        return web.json_response({"ok": True})

    async def revoke(request: web.Request):
        pid = request.match_info["pid"]
        store.revoke(pid)
        await gateway.disconnect(pid)
        if intercom is not None:
            await intercom.forget(pid)
        if getattr(gateway, "airplay", None) is not None:
            gateway.airplay.forget(pid)
            await gateway.airplay.apply()
        if gateway.speakers:
            await gateway.speakers.gone(pid)
        return web.json_response({"ok": True})

    async def rename(request: web.Request):
        pid = request.match_info["pid"]
        if pid not in store.panels:
            raise web.HTTPNotFound()
        store.rename(pid, str((await request.json()).get("name", "")).strip() or "Panel")
        await gateway.notify_config(pid)
        if intercom is not None and pid in intercom.accounts:
            await intercom.apply()  # its name on its calls
        if gateway.speakers:
            await gateway.speakers.changed()
        return web.json_response({"ok": True})

    async def place(request: web.Request):
        pid = request.match_info["pid"]
        if pid not in store.panels:
            raise web.HTTPNotFound()
        store.place(pid, (await request.json()).get("area_id"))
        return web.json_response({"ok": True})

    # ---- configuration (project and panels) ----

    async def _body(request: web.Request) -> dict:
        try:
            body = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="JSON body required")
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="JSON object required")
        return body

    def _invalid(e: Exception):
        return web.json_response({"error": str(e)}, status=422)

    async def get_site(_):
        return web.json_response(_without_pins(store.get_site()))

    async def put_site(request: web.Request):
        body = await _body(request)
        site = store.get_site()
        if _changed_meanwhile(site, body):
            return web.json_response({"error": "changed meanwhile", "current": _without_pins(site)}, status=409)
        for key in ("name", "defaults", "devices", "sources"):
            if key in body:
                site[key] = _with_floors(body[key], site.get(key)) if key == "defaults" else body[key]
        try:
            saved = store.save_site(site)
        except ConfigInvalid as e:
            return _invalid(e)
        await gateway.notify_config()
        return web.json_response(_without_pins(saved))

    async def display_all(request: web.Request):
        """A panel's settings for every panel: the project's, replacing each panel's own."""
        body = await _body(request)
        try:
            replaced = store.save_display_for_all(body.get("display") or {}, SETTINGS)
        except ConfigInvalid as e:
            return _invalid(e)
        await gateway.notify_config()
        return web.json_response({"replaced": replaced})

    def _pin_value(body: dict):
        role = body.get("role")
        if role not in ("installer", "user"):
            raise web.HTTPBadRequest(text="role must be installer or user")
        pin = body.get("pin")
        return role, (hash_pin(str(pin)) if pin else None)

    async def site_pin(request: web.Request):
        try:
            role, value = _pin_value(await _body(request))
        except PinInvalid as e:
            return _invalid(e)
        store.save_site({**store.get_site(), f"{role}_pin": value})
        await gateway.notify_config()
        return web.json_response({"ok": True})

    async def get_panel_config(request: web.Request):
        pid = _panel(request)
        return web.json_response({
            "config": _without_pins(store.get_panel_config(pid)),
            "effective": _without_pins(store.sent_config(pid)),
            # Its rooms, for its menu's settings.
            "rooms": [{"id": r["id"], "title": r["title"]} for r in (store.get_layout(pid) or {}).get("pages", [])],
            "installed_apps": gateway.installed_apps.get(pid, []),
            "installed_widgets": gateway.installed_widgets.get(pid, []),
            # The presets the page offers for each PIN: the hub's own defaults per role.
            "access_presets": DEFAULT_ACCESS,
        })

    async def put_panel_config(request: web.Request):
        pid = _panel(request)
        body = await _body(request)
        doc = store.get_panel_config(pid)
        if _changed_meanwhile(doc, body):
            return web.json_response({"error": "changed meanwhile", "current": _without_pins(doc)}, status=409)
        for key in ("overrides", "access", "access_known", "apps"):
            if key == "overrides" and key in body:
                doc["overrides"] = _with_floors(body["overrides"], doc.get("overrides"))
            elif key in body:
                if body[key] is None:
                    doc.pop(key, None)
                else:
                    doc[key] = body[key]
        try:
            store.save_panel_config(pid, doc)
        except ConfigInvalid as e:
            return _invalid(e)
        await gateway.notify_config(pid)
        return web.json_response({"effective": _without_pins(store.effective_config(pid))})

    async def panel_pin(request: web.Request):
        """A PIN for this panel only, or null to use the project's again."""
        pid = _panel(request)
        try:
            role, value = _pin_value(await _body(request))
        except PinInvalid as e:
            return _invalid(e)
        doc = store.get_panel_config(pid)
        if value:
            doc[f"{role}_pin"] = value
        else:
            doc.pop(f"{role}_pin", None)
        store.save_panel_config(pid, doc)
        await gateway.notify_config(pid)
        return web.json_response({"ok": True})

    async def get_layout(request: web.Request):
        return web.json_response({"layout": store.get_layout(request.match_info["pid"])})

    async def area_picture(request: web.Request):
        """HA's picture of a room, for the designer's room cards (the page has no HA token)."""
        try:
            picture = await gateway.area_picture(request.match_info["aid"])
        except Exception as e:  # HA restarting...
            log.warning("area picture failed: %s", e)
            picture = None
        if not picture:
            raise web.HTTPNotFound()
        return web.Response(body=base64.b64decode(picture["data"]), content_type=picture["type"].split(";")[0],
                            headers={"Cache-Control": "max-age=86400"})

    async def camera_picture(request: web.Request):
        """A camera's picture now, for the designer's camera cards (the page has no HA token)."""
        eid = request.match_info["eid"]
        if not eid.startswith("camera."):
            raise web.HTTPNotFound()
        try:
            picture = await gateway.camera_snapshot(eid, 640)
        except Exception as e:  # HA restarting, camera offline...
            log.warning("camera picture failed: %s", e)
            picture = None
        if not picture:
            raise web.HTTPNotFound()
        return web.Response(body=base64.b64decode(picture["data"]), content_type=picture["type"],
                            headers={"Cache-Control": "no-store"})

    async def panel_menu(request: web.Request):
        """The rooms in this panel's menu ("rooms", with the ones the page had: "before"), or a room's
        icon there ("room", "icon"; null: the one its name says), on every panel. Answers what the
        panel is sent; 409 when the list was changed meanwhile, on the panel or in another window."""
        pid = _panel(request)
        body = await _body(request)
        every = False
        if "before" in body and body["before"] != store.sent_config(pid)["menu_rooms"]:
            return web.json_response({"error": "changed meanwhile"}, status=409)
        try:
            if "rooms" in body:
                store.set_menu_rooms(pid, body["rooms"])
            if "room" in body:
                every = store.set_room_icon(pid, str(body["room"]), body.get("icon"), True)
        except (ConfigInvalid, room_menu.Unknown) as e:
            return _invalid(e)
        await gateway.notify_config(None if every else pid)
        sent = store.sent_config(pid)
        return web.json_response({"menu_rooms": sent["menu_rooms"], "room_icons": sent["room_icons"]})

    async def panel_floor(request: web.Request):
        """A floor's name and icon on this panel, or for all panels (all); a new floor (wp_ id) too."""
        pid = _panel(request)
        body = await _body(request)
        try:
            icon = body.get("icon")
            store.name_floor(pid, str(body.get("floor_id") or ""), str(body.get("name") or ""), bool(body.get("all")),
                             None if icon is None else str(icon))
        except ConfigInvalid as e:
            return _invalid(e)
        await gateway.notify_config(None if body.get("all") else pid)
        return web.json_response({"ok": True})

    # Paths are relative in the page, so they work behind the ingress prefix.
    async def brand_icon(_request: web.Request) -> web.StreamResponse:
        if not ICON.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(ICON)

    app.router.add_get("/", index)
    # Before the static route, which would take the path.
    app.router.add_get("/" + ASSETS + "brand/icon.png", brand_icon)
    app.router.add_static("/" + ASSETS, STATIC)
    app.on_response_prepare.append(_page_file_types)
    app.router.add_get("/api/editor/catalog", editor_catalog)
    app.router.add_get("/api/editor/state", editor_state)
    app.router.add_get("/api/editor/cards", editor_cards)
    app.router.add_post("/api/editor/card_options", editor_card_options)
    app.router.add_get("/api/editor/area_picture/{aid}", area_picture)
    app.router.add_get("/api/editor/camera/{eid}", camera_picture)
    app.router.add_post("/api/panels/{pid}/floor", panel_floor)
    app.router.add_post("/api/panels/{pid}/menu", panel_menu)
    app.router.add_put("/api/editor/panels/{pid}/draft", put_draft)
    app.router.add_delete("/api/editor/panels/{pid}/draft", delete_draft)
    app.router.add_post("/api/editor/panels/{pid}/send", send_draft)
    app.router.add_get("/api/overview", overview)

    # The panel app this add-on carries, and the link that installs it on a new panel (D3).
    async def app_status(_):
        if install is None:
            return web.json_response({"app": panel_app.info(), "link": None})
        return web.json_response(install.status())

    async def open_link(_):
        if install is None or panel_app.path() is None:
            raise web.HTTPConflict(text="the panel app is not in this add-on")
        return web.json_response(install.open())

    async def close_link(_):
        if install is not None:
            install.close()
        return await app_status(None)

    # ---- setting up a panel over adb (provision.py, docs/kiosk-plan.md K4) ----

    async def provision_status(_):
        if provisioner is None:
            return web.json_response({"available": False, "jobs": []})
        return web.json_response({"available": provisioner.adb.available,
                                  "jobs": [j.view() for j in provisioner.jobs.values()]})

    async def provision_start(request: web.Request):
        if provisioner is None:
            raise web.HTTPNotFound()
        try:
            job = provisioner.start(await _body(request))
        except provision.Invalid as e:
            return _invalid(e)
        return web.json_response(job.view())

    async def provision_job(request: web.Request):
        job = provisioner.jobs.get(request.match_info["jid"]) if provisioner else None
        if job is None:
            raise web.HTTPNotFound()
        return web.json_response(job.view())

    async def provision_scan(_):
        if provisioner is None:
            raise web.HTTPNotFound()
        return web.json_response({"found": await provisioner.scan()})

    # A panel's boot logo: whether it could be ours, read only (boot_check.py); then ours put there, or
    # Android's put back, each by its own button (boot_logo.py). In the Beta only (panel_app.boot_logo).
    boot_choice = boot_logo.Choice(store.dir)
    boot_logos = boot_logo.BootLogo(provisioner, gateway) if provisioner else None

    async def boot_address(request: web.Request):
        pid = _panel(request)
        return web.json_response({"address": gateway.address(pid), "logo": boot_choice.view(pid)})

    async def boot_look(request: web.Request):
        panel = store.panels[_panel(request)]
        if provisioner is None:
            raise web.HTTPNotFound()
        try:
            async with adb_hold.hold(gateway, panel.id) as held:
                found = await boot_check.look(provisioner, str((await _body(request)).get("address") or ""), held)
        except provision.Invalid as e:
            return _invalid(e)
        except provision.Failed as e:
            log.info("boot logo check of %s: not read (%s)", panel.name, e.code)
            return web.json_response({"code": e.code, "detail": e.detail[:200]})
        log.info("boot logo check of %s: %s", panel.name, ", ".join(f"{k} {v}" for k, v in found.items()))
        return web.json_response(found)

    async def boot_logo_start(request: web.Request):
        pid = _panel(request)
        if boot_logos is None:
            raise web.HTTPNotFound()
        body = await _body(request)
        try:
            if body.get("action") == "put":
                boot_choice.keep(pid, body)
            job = boot_logos.start(pid, store.panels[pid].model, body)
        except provision.Invalid as e:
            return _invalid(e)
        log.info("boot logo of %s: %s, asked from the page", store.panels[pid].name, job.action)
        return web.json_response(job.view())

    async def boot_logo_job(request: web.Request):
        job = boot_logos.jobs.get(_panel(request)) if boot_logos else None
        if job is None:
            raise web.HTTPNotFound()
        return web.json_response(job.view())

    # App updates (D4): the installer asks, for a panel or for all that need it.
    async def update_panel(request: web.Request):
        pid = request.match_info["pid"]
        if pid not in store.panels:
            raise web.HTTPNotFound()
        if panel_app.path() is None:
            raise web.HTTPConflict(text="the panel app's file is not here yet")
        if gateway.updates.request(pid):
            await gateway.notify_app(pid)
        return web.json_response(gateway.updates.for_panel(pid))

    async def update_all(_):
        asked = [pid for pid in list(store.panels) if gateway.updates.request(pid)]
        for pid in asked:
            await gateway.notify_app(pid)
        return web.json_response({"asked": len(asked)})

    # ---- large files, in parts (uploads.py) ----

    uploads = Uploads(store.dir, packages.MAX_SIZE)

    async def start_upload(_):
        return web.json_response({"id": uploads.start(), "part": PART})

    async def upload_part(request: web.Request):
        try:
            n, at = int(request.match_info["n"]), int(request.query.get("at", "0"))
        except ValueError:
            raise web.HTTPBadRequest(text="which part?")
        try:
            return web.json_response({"size": await asyncio.to_thread(uploads.add, request.match_info["uid"], n, at, await request.read())})
        except Refused as e:
            return _invalid(e)

    # ---- the 3D place, on trial in the Beta (place3d.py) ----

    def _place() -> place3d.Place3d:
        if gateway.place3d is None:
            raise web.HTTPNotFound()
        return gateway.place3d

    async def get_place(_):
        pl = _place()
        return web.json_response({"place": pl.here(), "doc": pl.doc(), "set": pl.shown(), "max_size": place3d.MAX_SIZE, "reports": [
            {"panel": store.panels[pid].name, "text": text} for pid, text in pl.reports.items() if pid in store.panels]})

    async def upload_place(request: web.Request):
        """The place's file, sent in parts before (uploads.py); checked before it takes the place of the one here."""
        pl = _place()
        uid = (await _body(request)).get("upload")
        try:
            async with place_lock:
                found = await asyncio.to_thread(pl.take, uploads.files(uid)[0])
        except Refused as e:
            return _invalid(e)
        except place3d.Wrong as e:
            log.info("the 3D place's file refused: %s", e)
            return web.json_response({"code": e.code, "values": e.values}, status=422)
        finally:
            await asyncio.to_thread(uploads.drop, uid)
        log.info("the 3D place %s: %s views, %s lights", found["id"], found["views"], found["lights"])
        await pl.changed()
        return web.json_response(found)

    async def set_place(request: web.Request):
        """Its links, icons and strip, and whether its lights are real (place3d_set.py)."""
        pl = _place()
        doc = pl.doc()
        if doc is None:
            raise web.HTTPNotFound()
        try:
            pl.set.change(doc, await _body(request))
        except place3d_set.Invalid as e:
            return _invalid(e)
        await pl.changed()
        return web.json_response({"set": pl.shown()})

    async def place_picture(request: web.Request):
        """One of its pictures: its address has the file's sum, so the browser keeps it."""
        name = request.query.get("name", "")
        data = await asyncio.to_thread(_place().picture, name)
        if data is None:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type="image/png" if name.endswith(".png") else "image/webp",
                            headers={"Cache-Control": "private, max-age=86400"})

    async def remove_place(_):
        pl = _place()
        async with place_lock:
            await asyncio.to_thread(pl.remove)
        await pl.changed()
        return web.json_response({"place": None})

    place_lock = asyncio.Lock()

    # ---- other apps on the panels (packages.py, docs/kiosk-plan.md K6) ----

    def _packages() -> packages.Packages:
        if gateway.packages is None:
            raise web.HTTPNotFound()
        return gateway.packages

    async def list_packages(_):
        # The names the panels gave their apps, and those they have, to manage one already there.
        # With each app from a repository, a newer version its repository has, and the downloads.
        pk, rp = _packages(), getattr(gateway, "repos", None)
        apps = [{**pk.view(e), "update": rp.available(e) if rp else None}
                for e in sorted(pk.apps, key=lambda a: a["package"])]
        return web.json_response({"apps": apps, "names": gateway.app_names(), "max_size": packages.MAX_SIZE,
                                  "jobs": rp.view()["jobs"] if rp else []})

    async def upload_package(request: web.Request):
        """One app as files, sent in parts before (uploads.py): an .apk, its splits, or an .apks / .xapk bundle."""
        pk = _packages()
        body = await _body(request)
        uid, names = body.get("upload"), body.get("names")
        work = packages.work_dir(store.dir)
        try:
            sent = uploads.files(uid)
            if not isinstance(names, list) or len(names) != len(sent):
                return _invalid(packages.Refused("no file"))
            paths = []
            for n, (path, name) in enumerate(zip(sent, names)):
                suffix = Path(str(name)).suffix.lower()
                if suffix not in (".apk", ".apks", ".xapk"):
                    return _invalid(packages.Refused(f"{str(name)[:80]}: not an .apk, .apks or .xapk file"))
                paths.append(path.replace(work / f"upload{n}{suffix}"))
            return web.json_response(await pk.upload(paths, work))
        except (packages.Refused, Refused) as e:
            return _invalid(e)
        finally:
            await asyncio.to_thread(shutil.rmtree, work, True)
            await asyncio.to_thread(uploads.drop, uid)

    async def manage_package(request: web.Request):
        try:
            return web.json_response(await _packages().manage(str((await _body(request)).get("package") or "")))
        except packages.Refused as e:
            return _invalid(e)

    async def put_package(request: web.Request):
        try:
            return web.json_response(await _packages().update(request.match_info["package"], await _body(request)))
        except packages.Refused as e:
            return _invalid(e)

    async def remove_package(request: web.Request):
        try:
            return web.json_response(await _packages().remove(request.match_info["package"]))
        except packages.Refused as e:
            return _invalid(e)

    async def forget_package(request: web.Request):
        await _packages().forget(request.match_info["package"])
        return web.json_response({"ok": True})

    # ---- where apps come from: F-Droid and GitHub (repos.py, docs/app-repos-plan.md) ----

    def _repos():
        if getattr(gateway, "repos", None) is None:
            raise web.HTTPNotFound()
        return gateway.repos

    async def get_repos(_):
        return web.json_response(_repos().view())

    async def put_fdroid(request: web.Request):
        _repos().set_fdroid((await _body(request)).get("enabled") is not False)
        return web.json_response(_repos().view())

    async def add_github(request: web.Request):
        try:
            return web.json_response(await _repos().add_github(str((await _body(request)).get("link") or "")))
        except packages.Refused as e:
            return _invalid(e)

    async def remove_github(request: web.Request):
        _repos().remove_github(f"{request.match_info['owner']}/{request.match_info['name']}")
        return web.json_response(_repos().view())

    async def put_token(request: web.Request):
        # Kept out of the backup, never sent back: the page only learns whether one is set.
        token = (await _body(request)).get("token")
        try:
            _repos().set_token(str(token).strip() if token else None)
        except packages.Refused as e:
            return _invalid(e)
        return web.json_response(_repos().view())

    async def fdroid_apps(request: web.Request):
        try:
            return web.json_response(await _repos().search_fdroid(request.query.get("q", "")[:80]))
        except packages.Refused as e:
            return _invalid(e)

    async def add_from_repo(request: web.Request):
        body = await _body(request)
        try:
            return web.json_response(_repos().add(str(body.get("kind") or ""), str(body.get("ref") or "")))
        except packages.Refused as e:
            return _invalid(e)

    async def upgrade_package(request: web.Request):
        try:
            return web.json_response(_repos().upgrade(request.match_info["package"]))
        except packages.Refused as e:
            return _invalid(e)

    async def upgrade_all(_):
        return web.json_response({"started": _repos().upgrade_all()})

    async def check_repos(_):
        await _repos().check(force=True)
        return web.json_response(_repos().view())

    async def dismiss_job(request: web.Request):
        _repos().dismiss(str((await _body(request)).get("key") or ""))
        return web.json_response({"ok": True})

    app.router.add_get("/api/repos", get_repos)
    app.router.add_put("/api/repos/fdroid", put_fdroid)
    app.router.add_post("/api/repos/github", add_github)
    app.router.add_delete("/api/repos/github/{owner}/{name}", remove_github)
    app.router.add_put("/api/repos/token", put_token)
    app.router.add_get("/api/repos/fdroid/apps", fdroid_apps)
    app.router.add_post("/api/repos/add", add_from_repo)
    app.router.add_post("/api/repos/check", check_repos)
    app.router.add_post("/api/repos/jobs/dismiss", dismiss_job)
    app.router.add_post("/api/packages/update_all", upgrade_all)
    app.router.add_post("/api/packages/{package}/update", upgrade_package)

    app.router.add_get("/api/packages", list_packages)
    app.router.add_post("/api/packages", upload_package)
    app.router.add_post("/api/packages/manage", manage_package)
    app.router.add_put("/api/packages/{package}", put_package)
    app.router.add_post("/api/packages/{package}/remove", remove_package)
    app.router.add_delete("/api/packages/{package}", forget_package)

    app.router.add_post("/api/panels/{pid}/update", update_panel)
    app.router.add_post("/api/app/update_all", update_all)
    app.router.add_get("/api/app", app_status)
    app.router.add_post("/api/app/link", open_link)
    app.router.add_delete("/api/app/link", close_link)
    if panel_app.boot_logo():
        app.router.add_get("/api/panels/{pid}/boot", boot_address)
        app.router.add_post("/api/panels/{pid}/boot", boot_look)
        app.router.add_get("/api/panels/{pid}/boot/logo", boot_logo_job)
        app.router.add_post("/api/panels/{pid}/boot/logo", boot_logo_start)
    app.router.add_get("/api/place3d", get_place)
    app.router.add_post("/api/place3d", upload_place)
    app.router.add_put("/api/place3d", set_place)
    app.router.add_delete("/api/place3d", remove_place)
    app.router.add_get("/api/place3d/picture", place_picture)
    # A large file in parts, before what takes it (an app, a 3D place).
    app.router.add_post("/api/uploads", start_upload)
    app.router.add_post("/api/uploads/{uid}/{n}", upload_part)
    app.router.add_get("/api/provision", provision_status)
    app.router.add_post("/api/provision", provision_start)
    app.router.add_post("/api/provision/scan", provision_scan)
    app.router.add_get("/api/provision/{jid}", provision_job)
    app.router.add_post("/api/set_aside/clear", clear_set_aside)
    app.router.add_get("/api/backup", export_backup)
    app.router.add_post("/api/backup", import_backup)
    app.router.add_get("/api/integration/secret", integration_secret)
    # AirPlay: each panel's switch and password (airplay.py).
    def airplay_view() -> dict:
        ap = gateway.airplay
        return {"installed": bool(ap and ap.binary),
                "panels": [{"id": pid, "name": p.name, **(ap.view(pid) if ap else {})} for pid, p in store.panels.items()]}

    async def get_airplay(_):
        if gateway.airplay is None:
            raise web.HTTPNotFound()
        return web.json_response(airplay_view())

    async def put_airplay(request: web.Request):
        if gateway.airplay is None:
            raise web.HTTPNotFound()
        try:
            gateway.airplay.update(request.match_info["pid"], await _body(request))
        except AirPlayInvalid as e:
            return _invalid(e)
        await gateway.airplay.apply()
        return web.json_response(airplay_view())

    # The project's own scenes (scenes.py): made, changed, deleted and tried here as on a panel.
    async def get_scenes(_):
        return web.json_response({"scenes": await gateway.scenes.view()})

    async def scene_devices(_):
        try:
            return web.json_response(await gateway.scenes.devices())
        except SceneFailed as e:
            return web.json_response({"error": str(e)}, status=502)

    async def save_scene(request: web.Request):
        try:
            return web.json_response(await gateway.scenes.save(await _body(request)))
        except SceneInvalid as e:
            return _invalid(e)

    async def delete_scene(request: web.Request):
        try:
            await gateway.delete_scene(request.match_info["sid"])
        except SceneInvalid:
            raise web.HTTPNotFound(text="this scene was deleted")
        return web.json_response({"ok": True})

    async def run_scene(request: web.Request):
        try:
            await gateway.scenes.run(request.match_info["sid"])
        except SceneFailed as e:
            return web.json_response({"error": str(e)}, status=502)
        return web.json_response({"ok": True})

    app.router.add_get("/api/scenes", get_scenes)
    app.router.add_post("/api/scenes", save_scene)
    app.router.add_get("/api/scenes/devices", scene_devices)
    app.router.add_delete("/api/scenes/{sid}", delete_scene)
    app.router.add_post("/api/scenes/{sid}/run", run_scene)
    app.router.add_get("/api/airplay", get_airplay)
    app.router.add_put("/api/airplay/{pid}", put_airplay)
    app.router.add_get("/api/intercom", get_intercom)
    app.router.add_put("/api/intercom", put_intercom)
    app.router.add_get("/api/intercom/record", get_record)
    app.router.add_put("/api/intercom/record", put_record)
    app.router.add_get("/api/intercom/record/file", record_file)
    app.router.add_post("/api/intercom/devices", save_device)
    app.router.add_post("/api/intercom/devices/check", check_device)
    app.router.add_delete("/api/intercom/devices/{target}", remove_device)
    app.router.add_post("/api/intercom/devices/{target}/password", device_password)
    app.router.add_post("/api/intercom/devices/{target}/test", device_test)
    app.router.add_post("/api/intercom/devices/{target}/open", device_open)
    app.router.add_post("/api/pending/{rid}/approve", approve)
    app.router.add_post("/api/pending/{rid}/reject", reject)
    app.router.add_post("/api/panels/{pid}/revoke", revoke)
    app.router.add_post("/api/panels/{pid}/rename", rename)
    app.router.add_post("/api/panels/{pid}/area", place)
    app.router.add_get("/api/panels/{pid}/layout", get_layout)
    app.router.add_get("/api/site", get_site)
    app.router.add_put("/api/site", put_site)
    app.router.add_post("/api/site/pin", site_pin)
    app.router.add_post("/api/site/display_all", display_all)
    app.router.add_get("/api/panels/{pid}/config", get_panel_config)
    app.router.add_put("/api/panels/{pid}/config", put_panel_config)
    app.router.add_post("/api/panels/{pid}/pin", panel_pin)
    return app
