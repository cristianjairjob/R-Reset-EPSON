"""Read-only, best-effort release check; never downloads or replaces EWR."""
import json
import re
from urllib.request import Request, urlopen

CURRENT = (1, 6, 2)
API = "https://api.github.com/repos/RxNaison/Epson-Waste-Reset/releases/latest"
RELEASES = "https://github.com/RxNaison/Epson-Waste-Reset/releases/tag/"
TIMEOUT = 4

def newer_release(payload, current=CURRENT):
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        return None
    tag = payload.get("tag_name")
    if not isinstance(tag, str):
        return None
    match = re.fullmatch(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})", tag)
    if not match:
        return None
    version = tuple(map(int, match.groups()))
    if version <= current:
        return None
    return (".".join(map(str, version)), RELEASES + tag)

def check_latest():
    try:
        request = Request(API, headers={"Accept": "application/vnd.github+json",
                                        "User-Agent": "R-Reset-release-check",
                                        "X-GitHub-Api-Version": "2022-11-28"})
        with urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            return None
        return newer_release(json.loads(raw))
    except Exception:
        # Offline, DNS, TLS, rate limit or malformed response: silent by design.
        return None
