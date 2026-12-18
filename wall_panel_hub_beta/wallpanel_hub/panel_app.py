"""The panel app this add-on carries (docs/distribution-plan.md, D2).

One release is the add-on and the app built with it, so a panel never gets an app newer than
its hub. The app file (about 21 MB) is not kept in the add-on's repository: it is a GitHub
release asset, fetched once when the add-on's image is built (fetch_app.py), then served on the
local network with no internet needed. panel_app.json, next to this file, says which app that is,
and the dex metadata (.dm) that goes with it: installed with the app, Android compiles at install.
"""

import json
import os
from pathlib import Path

MANIFEST = Path(__file__).parent / "panel_app.json"
# Where the image keeps the app (Dockerfile). On a PC (tools/run-hub-dev.ps1): $WALLPANEL_APP,
# with its .dm beside it as $WALLPANEL_APP_DM.
BUNDLED = Path("/app/panel_app/WallPanel.apk")
BUNDLED_DM = Path("/app/panel_app/WallPanel.dm")
# The repository this add-on is published in: its releases hold the app. Both channels are add-ons
# of it; channel.json says which one this is (tools/publish_addon.py writes it in the published
# copy only, so none here in the main repository: the stable channel).
CHANNEL = Path(__file__).parent / "channel.json"
REPO = "Abdo0125/ha-wall-panel-hub"
MIME = "application/vnd.android.package-archive"


def expected() -> dict | None:
    """The app this add-on carries: version_name, version_code, sha256, size, and dm {sha256, size}."""
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def channel() -> dict:
    """"stable" or "beta" (docs/distribution-plan.md, 2a)."""
    try:
        got = json.loads(CHANNEL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = {}
    return "beta" if got.get("name") == "beta" else "stable"


def tag(addon_version: str, name: str | None = None) -> str:
    """The release of [addon_version] in [name]'s channel (this add-on's by default)."""
    return f"{'beta-' if (name or channel()) == 'beta' else ''}v{addon_version}"


def releases() -> str:
    return f"https://github.com/{REPO}/releases/download"


def asset_name(version_name: str) -> str:
    return f"WallPanel-{version_name}.apk"


def dm_asset_name(version_name: str) -> str:
    return f"WallPanel-{version_name}.dm"


def release_url(addon_version: str, version_name: str) -> str:
    """The app's file in the add-on's own release (made by tools/publish_addon.py)."""
    return f"{releases()}/{tag(addon_version)}/{asset_name(version_name)}"


def dm_release_url(addon_version: str, version_name: str) -> str:
    return f"{releases()}/{tag(addon_version)}/{dm_asset_name(version_name)}"


def _here(env: str, bundled: Path) -> Path | None:
    override = os.environ.get(env)
    found = Path(override) if override else bundled
    return found if found.is_file() else None


def path() -> Path | None:
    """The app's file here, if the image has it."""
    return _here("WALLPANEL_APP", BUNDLED)


def dm_path() -> Path | None:
    """Its .dm here, if the image has it: the app installs without it, only compiled later."""
    return _here("WALLPANEL_APP_DM", BUNDLED_DM)


def info() -> dict:
    """For the management page: which app, and whether the file is here to hand out."""
    app = expected() or {}
    return {
        "version_name": app.get("version_name"),
        "version_code": app.get("version_code"),
        "size": app.get("size"),
        "available": path() is not None,
    }
