"""جمع‌آوری کانفیگ‌های v2ray از منابع گیت‌هاب، تست پینگ و صدور برای v2rayN.

این ماژول خودش تونل نمی‌سازد؛ کانفیگ‌ها را پیدا، پینگ و مرتب می‌کند و به
صورت آبونمان (subscription) به کلیپ‌بورد می‌دهد تا در v2rayN وارد شود.
"""
from __future__ import annotations

import base64
import json
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from .bootstrap import apply_proxy_env

SUPPORTED = ("vless", "vmess", "trojan", "ss")
FETCH_LIMIT = 2 * 1024 * 1024
CONNECT_TIMEOUT = 2.0
WORKERS = 48

# (نام نمایشی، آدرس)
SOURCES = [
    ("V2RayAggregator",
     "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt"),
    ("Epodonios",
     "https://raw.githubusercontent.com/Epodonios/v2ray-configs/main/All_Configs_Sub.txt"),
    ("ALIILAPRO",
     "https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/sub.txt"),
    ("MhdiTaheri",
     "https://raw.githubusercontent.com/MhdiTaheri/V2rayCollector/main/sub/mix_base64.txt"),
    ("soroushmirzaei",
     "https://raw.githubusercontent.com/soroushmirzaei/telegram-configs-collector/main/protocols/vless"),
]

PROTOCOL_LABELS = {
    "vless": "VLESS",
    "vmess": "VMess",
    "trojan": "Trojan",
    "ss": "Shadowsocks",
}


@dataclass
class Node:
    raw: str
    scheme: str
    host: str
    port: int
    name: str = ""
    ping_ms: float = 0.0
    alive: bool = False

    @property
    def endpoint(self) -> str:
        return "%s:%d" % (self.host, self.port)

    @property
    def protocol(self) -> str:
        return PROTOCOL_LABELS.get(self.scheme, self.scheme.upper())

    @property
    def title(self) -> str:
        return self.name or self.endpoint


def _b64_decode(text: str) -> str:
    cleaned = re.sub(r"\s+", "", text).replace("-", "+").replace("_", "/")
    cleaned += "=" * (-len(cleaned) % 4)
    try:
        return base64.b64decode(cleaned, validate=False).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


def _split_host_port(text: str) -> tuple[str, int]:
    text = text.strip()
    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return "", 0
        host = text[1:end]
        rest = text[end + 1:]
        if rest.startswith(":") and rest[1:].isdigit():
            return host, int(rest[1:])
        return host, 0
    if "/" in text:
        text = text.split("/", 1)[0]
    host, _, port_text = text.rpartition(":")
    if not host or not port_text.isdigit():
        return text, 0
    return host, int(port_text)


def parse_uri(raw: str) -> Node | None:
    raw = raw.strip()
    if "://" not in raw:
        return None
    scheme = raw.split("://", 1)[0].lower()
    if scheme not in SUPPORTED:
        return None
    body = raw.split("://", 1)[1]

    if scheme == "vmess":
        try:
            data = json.loads(_b64_decode(body.split("#", 1)[0]))
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        host = str(data.get("add", "")).strip()
        port_text = str(data.get("port", "")).strip()
        if not host or not port_text.isdigit():
            return None
        port = int(port_text)
        if not 0 < port < 65536:
            return None
        name = str(data.get("ps", "")).strip()
        return Node(raw=raw, scheme="vmess", host=host, port=port,
                    name=name or ("%s:%d" % (host, port)))

    name = ""
    if "#" in body:
        body, _, fragment = body.partition("#")
        name = urllib.parse.unquote(fragment).strip()
    if "?" in body:
        body = body.split("?", 1)[0]

    if scheme == "ss" and "@" not in body:
        decoded = _b64_decode(body)
        if "@" not in decoded:
            return None
        host_part = decoded.rsplit("@", 1)[1]
    elif "@" in body:
        host_part = body.rsplit("@", 1)[1]
    else:
        return None

    host, port = _split_host_port(host_part)
    if not host or not 0 < port < 65536:
        return None
    return Node(raw=raw, scheme=scheme, host=host, port=port,
                name=name or ("%s:%d" % (host, port)))


def _fetch(url: str, timeout: float = 15.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(FETCH_LIMIT)
    return raw.decode("utf-8", "replace")


def extract(text: str) -> list[Node]:
    """همه‌ی کانفیگ‌های داخل یک متن یا آبونمان base64."""
    if "://" not in text:
        decoded = _b64_decode(text)
        if "://" in decoded:
            text = decoded
    nodes: list[Node] = []
    for line in text.splitlines():
        line = line.strip()
        if "://" not in line or len(line) > 4096:
            continue
        node = parse_uri(line)
        if node is not None:
            nodes.append(node)
    return nodes


def probe(node: Node) -> Node:
    """فقط بررسی می‌کند سرور زنده است و پینگ TCP می‌گیرد."""
    started = time.perf_counter()
    try:
        with socket.create_connection((node.host, node.port), CONNECT_TIMEOUT):
            node.ping_ms = (time.perf_counter() - started) * 1000.0
            node.alive = True
    except OSError:
        node.alive = False
        node.ping_ms = 0.0
    return node


def to_subscription(nodes) -> str:
    payload = "\n".join(node.raw for node in nodes)
    return base64.b64encode(payload.encode("utf-8")).decode("ascii")


def run(proxy: str, limit: int, extra_sources, stop_event: threading.Event,
        emit) -> None:
    if proxy:
        apply_proxy_env(proxy)

    urls = list(SOURCES) + [("منبع شما", url) for url in extra_sources]
    seen: set[str] = set()
    nodes: list[Node] = []

    emit("status", "دریافت کانفیگ‌ها از منابع…")
    for index, (label, url) in enumerate(urls, 1):
        if stop_event.is_set() or len(nodes) >= limit:
            break
        emit("source", "منبع %d از %d — %s" % (index, len(urls), label))
        try:
            text = _fetch(url)
        except Exception as exc:  # noqa: BLE001
            emit("log", "%s پاسخ نداد: %s" % (label, exc))
            continue
        parsed = extract(text)
        fresh = 0
        for node in parsed:
            key = "%s|%s|%d" % (node.scheme, node.host, node.port)
            if key in seen:
                continue
            seen.add(key)
            nodes.append(node)
            fresh += 1
            if len(nodes) >= limit:
                break
        emit("log", "%s: %d کانفیگ (%d تازه)" % (label, len(parsed), fresh))

    emit("found", len(nodes))
    if not nodes:
        emit("done", (0, 0))
        return

    emit("status", "تست پینگ %d کانفیگ…" % len(nodes))
    alive = 0
    tested = 0
    pool = ThreadPoolExecutor(max_workers=WORKERS)
    futures = [pool.submit(probe, node) for node in nodes]
    try:
        for future in as_completed(futures):
            if stop_event.is_set():
                for pending in futures:
                    pending.cancel()
                break
            tested += 1
            try:
                node = future.result()
            except Exception:  # noqa: BLE001
                continue
            if node.alive:
                alive += 1
                emit("result", node)
            if tested % 25 == 0:
                emit("counters", (tested, alive, len(nodes)))
    finally:
        for pending in futures:
            pending.cancel()
        pool.shutdown(wait=False)

    emit("counters", (tested, alive, len(nodes)))
    emit("done", (tested, alive))
