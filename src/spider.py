"""پروکسی‌یاب (اسپایدر): جمع‌آوری پروکسی‌های عمومی، تست پینگ و سرعت، انتخاب بهترین."""
from __future__ import annotations

import re
import socket
import ssl
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from .bootstrap import apply_proxy_env
from .connection import http_connect, socks5_connect

TARGET_HOST = "www.youtube.com"
TARGET_PORT = 443

CONNECT_TIMEOUT = 1.5
TUNNEL_TIMEOUT = 2.5
DEEP_TIMEOUT = 4.0
WORKERS = 64
SPEED_BYTES = 131072
SPEED_BUDGET = 5.0
FETCH_LIMIT = 512 * 1024

RE_ENDPOINT = re.compile(r"\b((?:\d{1,3}\.){3}\d{1,3}):(\d{2,5})\b")

# (پروتکل، آدرس، نام نمایشی)
SOURCES = [
    ("socks5h",
     "https://api.proxyscrape.com/v4/free-proxy-list/get"
     "?request=display_proxies&protocol=socks5&format=text",
     "proxyscrape / socks5"),
    ("http",
     "https://api.proxyscrape.com/v4/free-proxy-list/get"
     "?request=display_proxies&protocol=http&format=text",
     "proxyscrape / http"),
    ("socks5h",
     "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
     "TheSpeedX / socks5"),
    ("http",
     "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
     "TheSpeedX / http"),
    ("socks5h",
     "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt",
     "monosans / socks5"),
    ("http",
     "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
     "monosans / http"),
    ("socks5h",
     "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
     "hookzof / socks5"),
    ("socks5h", "https://www.proxy-list.download/api/v1/get?type=socks5",
     "proxy-list.download / socks5"),
    ("http", "https://www.proxy-list.download/api/v1/get?type=http",
     "proxy-list.download / http"),
    ("socks5h",
     "https://cdn.jsdelivr.net/gh/TheSpeedX/PROXY-List@master/socks5.txt",
     "jsDelivr / socks5"),
]


@dataclass
class ProxyResult:
    scheme: str
    host: str
    port: int
    ping_ms: float = 0.0
    tls_ms: float = 0.0
    speed_kbps: float = 0.0
    youtube: bool = False
    note: str = ""

    @property
    def url(self) -> str:
        return "%s://%s:%d" % (self.scheme, self.host, self.port)

    @property
    def endpoint(self) -> str:
        return "%s:%d" % (self.host, self.port)

    @property
    def score(self) -> float:
        base = 10000.0 / (self.ping_ms + 50.0)
        if self.youtube:
            base += 60.0
        if self.speed_kbps:
            base += min(self.speed_kbps, 5000.0) / 40.0
        return base


def _is_public(host: str) -> bool:
    try:
        first, second = host.split(".")[0], host.split(".")[1]
        a, b = int(first), int(second)
    except (ValueError, IndexError):
        return False
    if a in (0, 10, 127):
        return False
    if a == 172 and 16 <= b <= 31:
        return False
    if a == 192 and b == 168:
        return False
    if a == 169 and b == 254:
        return False
    return a < 224


def _fetch_source(url: str, timeout: float = 12.0) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (ProxyFinder)"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(FETCH_LIMIT)
    return raw.decode("utf-8", "replace")


def _parse(text: str, scheme: str) -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    for match in RE_ENDPOINT.finditer(text):
        host, port_text = match.group(1), match.group(2)
        try:
            port = int(port_text)
        except ValueError:
            continue
        if not 0 < port < 65536:
            continue
        parts = host.split(".")
        if len(parts) != 4 or any(int(p) > 255 for p in parts):
            continue
        found.append((host, port, scheme))
    return found


def _open_tunnel(sock: socket.socket, scheme: str, host: str, port: int) -> None:
    if scheme.startswith("socks5"):
        socks5_connect(sock, host, port)
    else:
        http_connect(sock, host, port)


def _throughput(tls: ssl.SSLSocket) -> float:
    """چند کیلوبایت در ثانیه واقعاً از یوتیوب می‌آید."""
    request = (
        "GET / HTTP/1.1\r\nHost: %s\r\nUser-Agent: Mozilla/5.0\r\n"
        "Accept-Encoding: gzip\r\nConnection: close\r\n\r\n" % TARGET_HOST
    )
    tls.sendall(request.encode("ascii"))
    tls.settimeout(2.0)
    total = 0
    started = time.perf_counter()
    while total < SPEED_BYTES:
        try:
            chunk = tls.recv(16384)
        except (OSError, ssl.SSLError):
            break
        if not chunk:
            break
        total += len(chunk)
        if time.perf_counter() - started > SPEED_BUDGET:
            break
    elapsed = max(time.perf_counter() - started, 0.001)
    return (total / 1024.0) / elapsed


def probe(candidate: tuple[str, int, str], deep: bool) -> ProxyResult | None:
    """یک پروکسی را تست می‌کند؛ None یعنی حتی TCP هم وصل نشد."""
    host, port, scheme = candidate
    started = time.perf_counter()
    try:
        sock = socket.create_connection((host, port), CONNECT_TIMEOUT)
    except OSError:
        return None

    result = ProxyResult(scheme, host, port,
                         ping_ms=(time.perf_counter() - started) * 1000.0)
    tls: ssl.SSLSocket | None = None
    try:
        sock.settimeout(TUNNEL_TIMEOUT)
        _open_tunnel(sock, scheme, TARGET_HOST, TARGET_PORT)

        context = ssl.create_default_context()
        tls_started = time.perf_counter()
        tls = context.wrap_socket(sock, server_hostname=TARGET_HOST)
        sock = None  # type: ignore[assignment]
        tls.getpeercert()
        result.tls_ms = (time.perf_counter() - tls_started) * 1000.0
        result.youtube = True

        if deep:
            result.speed_kbps = _throughput(tls)
    except (OSError, ssl.SSLError, ValueError) as exc:
        result.note = str(exc)[:70]
    finally:
        for resource in (tls, sock):
            if resource is not None:
                try:
                    resource.close()
                except OSError:
                    pass

    return result


def run(proxy_hint: str, max_count: int, deep_top: int,
        stop_event: threading.Event, emit) -> None:
    """کل فرآیند: جمع‌آوری، تست، تست سرعت، اعلام نتایج."""
    if proxy_hint:
        apply_proxy_env(proxy_hint)

    candidates: list[tuple[str, int, str]] = []
    seen: set[tuple[str, int]] = set()

    emit("status", "جمع‌آوری فهرست پروکسی‌ها از منابع عمومی…")
    for index, (scheme, url, label) in enumerate(SOURCES, 1):
        if stop_event.is_set():
            break
        emit("source", "منبع %d از %d — %s" % (index, len(SOURCES), label))
        try:
            text = _fetch_source(url)
        except Exception as exc:  # noqa: BLE001
            emit("log", "%s پاسخ نداد: %s" % (label, exc))
            continue

        parsed = _parse(text, scheme)
        fresh = 0
        for host, port, item_scheme in parsed:
            key = (host, port)
            if key in seen or not _is_public(host):
                continue
            seen.add(key)
            candidates.append((host, port, item_scheme))
            fresh += 1
        emit("log", "%s: %d مورد، %d تازه" % (label, len(parsed), fresh))
        if len(candidates) >= max_count:
            break

    candidates = candidates[:max_count]
    emit("found", len(candidates))
    if not candidates:
        emit("done", (0, 0, 0))
        return

    emit("status", "تست %d پروکسی…" % len(candidates))
    results: list[ProxyResult] = []
    tested = 0
    alive = 0

    pool = ThreadPoolExecutor(max_workers=WORKERS)
    futures = [pool.submit(probe, candidate, False) for candidate in candidates]
    try:
        for future in as_completed(futures):
            if stop_event.is_set():
                for pending in futures:
                    pending.cancel()
                break
            tested += 1
            try:
                result = future.result()
            except Exception:  # noqa: BLE001
                result = None
            if result is not None:
                alive += 1
                results.append(result)
                emit("result", result)
            if tested % 25 == 0:
                emit("counters", (tested, alive, len(candidates)))
    finally:
        for pending in futures:
            pending.cancel()
        pool.shutdown(wait=False)

    emit("counters", (tested, alive, len(candidates)))

    if stop_event.is_set() or not results:
        emit("done", (tested, alive, len(results)))
        return

    # تست سرعت فقط روی بهترین‌ها، تا کل کار کند نشود.
    best = sorted((r for r in results if r.youtube), key=lambda r: r.ping_ms)
    best = best[:max(1, deep_top)]
    if not best:
        emit("done", (tested, alive, len(results)))
        return

    emit("status", "تست سرعت روی %d پروکسی برتر…" % len(best))
    for index, item in enumerate(best, 1):
        if stop_event.is_set():
            break
        emit("status", "تست سرعت %d از %d — %s" % (index, len(best), item.endpoint))
        upgraded = probe((item.host, item.port, item.scheme), True)
        if upgraded is not None and upgraded.youtube:
            emit("update", upgraded)
        else:
            emit("log", "تست سرعت %s ناموفق بود." % item.endpoint)

    emit("done", (tested, alive, alive))
