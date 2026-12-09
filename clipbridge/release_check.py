"""Find official releases compatible with the running ClipBridge edition."""
import platform
import re
import sys

PROJECT = "yhc1001/ClipBridge"
RELEASES = f"https://api.github.com/repos/{PROJECT}/releases?per_page=20"
MAX_RESPONSE = 2 * 1024 * 1024
TAG = re.compile(r"v(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})")


def edition_asset(*, installed=False):
    if sys.platform == "win32":
        return "ClipBridge-UAC-setup-x64.msi" if installed else "ClipBridge.exe"
    architecture = platform.machine().lower()
    if sys.platform == "darwin":
        return {"arm64": "ClipBridge-macOS-arm64.zip", "x86_64": "ClipBridge-macOS-intel.zip"}.get(architecture)
    if sys.platform.startswith("linux") and architecture == "x86_64":
        return "ClipBridge-linux-x86_64.tar.gz"
    return None


def select_release(releases, current, asset):
    if not isinstance(releases, list):
        raise ValueError("Unexpected GitHub release response")
    installed = TAG.fullmatch("v" + current)
    if not installed:
        raise ValueError("Invalid installed version")
    latest = tuple(map(int, installed.groups()))
    result = None
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
            continue
        tag = release.get("tag_name")
        match = TAG.fullmatch(tag) if isinstance(tag, str) else None
        if not match:
            continue
        version = tuple(map(int, match.groups()))
        assets = release.get("assets")
        if version > latest and isinstance(assets, list) and any(
            isinstance(item, dict) and item.get("name") == asset and item.get("state") == "uploaded"
            for item in assets
        ):
            latest, result = version, tag
    return result


def release_page(tag):
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise ValueError("Invalid release tag")
    return f"https://github.com/{PROJECT}/releases/tag/{tag}"
