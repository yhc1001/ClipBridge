import pytest

from clipbridge.release_check import release_page, select_release


def release(version, *names, draft=False, prerelease=False):
    return {"tag_name": version, "draft": draft, "prerelease": prerelease,
            "assets": [{"name": name, "state": "uploaded"} for name in names]}


def test_selects_newest_compatible_stable_release():
    win = "ClipBridge-UAC-setup-x64.msi"
    mac = "ClipBridge-macOS-arm64.zip"
    entries = [
        release("v1.7.0", win, mac),
        release("v1.9.0", win, draft=True),
        release("v2.0.0", win, mac, prerelease=True),
        release("v1.11.0", win),
        release("v1.99.0/../../outside", win),
        release("v1.8.0", win, mac),
    ]
    assert select_release(entries, "1.6.8", win) == "v1.11.0"
    assert select_release(entries, "1.6.8", mac) == "v1.8.0"
    assert select_release(entries, "1.8.0", mac) is None
    assert select_release(entries, "1.6.8", "ClipBridge.exe") is None


def test_ignores_urls_from_release_metadata():
    entry = release("v1.6.9", "ClipBridge.exe")
    entry["html_url"] = "https://example.invalid/download"
    tag = select_release([entry], "1.6.8", "ClipBridge.exe")
    assert release_page(tag) == "https://github.com/yhc1001/ClipBridge/releases/tag/v1.6.9"
    with pytest.raises(ValueError):
        release_page("https://example.invalid/download")
