"""HTTP fetching shared by collectors (spec §8.1): robots.txt (cached 24 h), 1 request / 2 s per
domain, 20 s timeout, 3 retries with exponential backoff, conditional GET (ETag/Last-Modified)."""
from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from ..cache import KV
from ..config import settings

TIMEOUT = 20
RETRIES = 3
DOMAIN_INTERVAL_S = 2.0
ROBOTS_TTL_S = 24 * 3600

_domain_locks: dict[str, threading.Lock] = {}
_domain_last: dict[str, float] = {}
_robots: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}
_global = threading.Lock()


class RobotsDisallowed(Exception):
    pass


@dataclass
class RawItem:
    """One collected article before normalization."""
    source_id: int
    url: str
    title: str
    body: str = ""
    published_at: datetime | None = None
    author: str | None = None
    image_url: str | None = None
    language: str | None = None
    raw: dict = field(default_factory=dict)


def _throttle(domain: str) -> None:
    with _global:
        lock = _domain_locks.setdefault(domain, threading.Lock())
    with lock:
        wait = _domain_last.get(domain, 0.0) + DOMAIN_INTERVAL_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _domain_last[domain] = time.monotonic()


def robots_allows(url: str) -> bool:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return True
    base = f"{p.scheme}://{p.netloc}"
    now = time.time()
    cached = _robots.get(base)
    if not cached or now - cached[0] > ROBOTS_TTL_S:
        rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(f"{base}/robots.txt", headers={"User-Agent": settings().user_agent})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                rp.parse(r.read().decode("utf-8", "ignore").splitlines())   # type: ignore[union-attr]
        except Exception:
            rp = None          # no/unreadable robots.txt -> allowed
        _robots[base] = (now, rp)
        cached = _robots[base]
    rp = cached[1]
    return True if rp is None else rp.can_fetch(settings().user_agent, url)


def fetch(url: str, conditional: bool = False) -> bytes | None:
    """GET with politeness rules. Returns None on 304 Not Modified. Local paths are read directly
    (fixtures)."""
    if "://" not in url:
        return Path(url).read_bytes()
    if url.startswith("file://"):
        return Path(urlparse(url).path).read_bytes()
    if not robots_allows(url):
        raise RobotsDisallowed(url)
    kv = KV("http") if conditional else None
    headers = {"User-Agent": settings().user_agent, "Accept": "*/*"}
    if kv:
        state = kv.get(url) or {}
        if state.get("etag"):
            headers["If-None-Match"] = state["etag"]
        if state.get("last_modified"):
            headers["If-Modified-Since"] = state["last_modified"]
    domain = urlparse(url).netloc
    delay = 2.0
    for attempt in range(RETRIES + 1):
        _throttle(domain)
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                body = r.read()
                if kv:
                    kv.set(url, {"etag": r.headers.get("ETag"), "last_modified": r.headers.get("Last-Modified")})
                return body
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return None
            if e.code < 500 and e.code != 429:
                raise
            if attempt == RETRIES:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == RETRIES:
                raise
        time.sleep(delay)
        delay *= 2
    return None
