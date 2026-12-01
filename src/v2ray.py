"""اتصال واقعی به کانفیگ انتخاب‌شده‌ی v2ray با اجرای هسته‌ی Xray.

کانفیگ (vless / vmess / trojan / shadowsocks) به فایل config.json هسته تبدیل
می‌شود، هسته روی 127.0.0.1 یک درگاه SOCKS و یک درگاه HTTP باز می‌کند و برنامه
از همان به‌عنوان پروکسی دانلود استفاده می‌کند.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.parse
import zipfile
from pathlib import Path

from . import bootstrap

CORE_URLS = [
    "https://github.com/XTLS/Xray-core/releases/latest/download/Xray-windows-64.zip",
    "https://github.com/v2fly/v2ray-core/releases/latest/download/v2ray-windows-64.zip",
]
CORE_NAMES = ("xray.exe", "v2ray.exe")
CORE_FILES = {"xray.exe", "v2ray.exe", "geoip.dat", "geosite.dat"}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

SS_METHODS = {
    "aes-128-gcm",
    "aes-256-gcm",
    "chacha20-poly1305",
    "xchacha20-poly1305",
    "2022-blake3-aes-128-gcm",
    "2022-blake3-aes-256-gcm",
    "2022-blake3-chacha20-poly1305",
    "none",
}
SS_RENAMES = {
    "chacha20-ietf-poly1305": "chacha20-poly1305",
    "xchacha20-ietf-poly1305": "xchacha20-poly1305",
}

MANUAL_HELP = (
    "اگر GitHub در دسترس نبود، فایل xray.exe را کنار خود برنامه یا در پوشه‌ای "
    "که با «ابزارها از پوشه‌ی دلخواه» انتخاب کرده‌اید بگذارید."
)


# ---------- تبدیل کانفیگ به تنظیمات هسته ----------
def _b64(text: str) -> str:
    cleaned = "".join(text.split()).replace("-", "+").replace("_", "/")
    cleaned += "=" * (-len(cleaned) % 4)
    try:
        return base64.b64decode(cleaned, validate=False).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


def _query(text: str) -> dict:
    found = {}
    for key, value in urllib.parse.parse_qsl(text or "", keep_blank_values=True):
        found.setdefault(key.lower(), value)
    return found


def _split(raw: str) -> tuple[str, str]:
    """رشته‌ی uri را به بدنه (بدون # و ?) و رشته‌ی پرس‌وجو تقسیم می‌کند."""
    body = raw.split("://", 1)[1]
    body = body.partition("#")[0]
    if "?" in body:
        body, _, query = body.partition("?")
    else:
        query = ""
    return body, query


def _stream(options: dict) -> dict | None:
    """بخش streamSettings هسته از روی پارامترهای کانفیگ."""
    network = (options.get("net") or "tcp").lower()
    if network == "splithttp":
        network = "xhttp"
    if network not in ("tcp", "ws", "grpc", "http", "h2", "xhttp"):
        return None
    if network == "h2":
        network = "http"

    stream: dict = {"network": network}
    security = (options.get("security") or "none").lower()
    sni = (options.get("sni") or "").strip()
    host = (options.get("host") or "").strip()

    if security == "reality":
        public_key = (options.get("pbk") or "").strip()
        if not public_key:
            return None  # reality بدون کلید عمومی کار نمی‌کند
        stream["security"] = "reality"
        stream["realitySettings"] = {
            "serverName": sni or host,
            "fingerprint": (options.get("fp") or "chrome").strip(),
            "publicKey": public_key,
            "shortId": (options.get("sid") or "").strip(),
            "spiderX": (options.get("spx") or "").strip(),
        }
    elif security == "tls":
        tls: dict = {
            "serverName": sni or host,
            "allowInsecure": bool(options.get("insecure")),
            "fingerprint": (options.get("fp") or "chrome").strip(),
        }
        alpn = [item.strip() for item in (options.get("alpn") or "").split(",")
                if item.strip()]
        if alpn:
            tls["alpn"] = alpn
        stream["security"] = "tls"
        stream["tlsSettings"] = tls

    path = options.get("path") or "/"
    if network == "ws":
        ws: dict = {"path": path, "headers": {}}
        if host:
            ws["headers"]["Host"] = host
        stream["wsSettings"] = ws
    elif network == "grpc":
        stream["grpcSettings"] = {
            "serviceName": (options.get("service") or path or "").strip("/")
        }
    elif network == "http":
        http: dict = {"path": path}
        if host:
            http["host"] = [item.strip() for item in host.split(",") if item.strip()]
        stream["httpSettings"] = http
    elif network == "xhttp":
        xhttp: dict = {"path": path, "mode": (options.get("mode") or "auto")}
        if host:
            xhttp["host"] = host
        stream["xhttpSettings"] = xhttp
    elif network == "tcp":
        header = (options.get("header") or "none").lower()
        if header == "http":
            stream["tcpSettings"] = {
                "header": {
                    "type": "http",
                    "request": {
                        "path": [path],
                        "headers": {"Host": [host or ""]},
                    },
                }
            }
    return stream


def _vless(node) -> dict | None:
    body, query = _split(node.raw)
    user_id = urllib.parse.unquote(body.rpartition("@")[0]).strip()
    if not user_id:
        return None
    params = _query(query)
    options = {
        "net": params.get("type") or "tcp",
        "security": params.get("security") or "none",
        "sni": params.get("sni") or params.get("peer") or "",
        "host": params.get("host") or "",
        "path": params.get("path") or "/",
        "fp": params.get("fp") or "",
        "alpn": params.get("alpn") or "",
        "pbk": params.get("pbk") or "",
        "sid": params.get("sid") or "",
        "spx": params.get("spx") or "",
        "header": params.get("headertype") or "none",
        "mode": params.get("mode") or "",
        "service": params.get("servicename") or "",
        "insecure": (params.get("allowinsecure") or "").lower() in ("1", "true"),
    }
    stream = _stream(options)
    if stream is None:
        return None
    user: dict = {"id": user_id, "encryption": "none"}
    flow = (params.get("flow") or "").strip()
    if flow:
        user["flow"] = flow
    return {
        "protocol": "vless",
        "tag": "proxy",
        "settings": {
            "vnext": [{"address": node.host, "port": node.port, "users": [user]}]
        },
        "streamSettings": stream,
    }


def _vmess(node) -> dict | None:
    body = node.raw.split("://", 1)[1].split("#", 1)[0]
    try:
        data = json.loads(_b64(body))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    address = str(data.get("add") or "").strip()
    user_id = str(data.get("id") or "").strip()
    port_text = str(data.get("port") or "").strip()
    if not address or not user_id or not port_text.isdigit():
        return None
    port = int(port_text)
    if not 0 < port < 65536:
        return None
    options = {
        "net": str(data.get("net") or "tcp"),
        "security": "tls" if str(data.get("tls") or "").lower() == "tls" else "none",
        "sni": str(data.get("sni") or ""),
        "host": str(data.get("host") or ""),
        "path": str(data.get("path") or "/"),
        "fp": str(data.get("fp") or ""),
        "alpn": str(data.get("alpn") or ""),
        "header": str(data.get("type") or "none"),
    }
    stream = _stream(options)
    if stream is None:
        return None
    try:
        alter_id = int(str(data.get("aid") or "0").strip() or 0)
    except ValueError:
        alter_id = 0
    return {
        "protocol": "vmess",
        "tag": "proxy",
        "settings": {
            "vnext": [{
                "address": address,
                "port": port,
                "users": [{
                    "id": user_id,
                    "alterId": alter_id,
                    "security": str(data.get("scy") or "auto"),
                }],
            }]
        },
        "streamSettings": stream,
    }


def _trojan(node) -> dict | None:
    body, query = _split(node.raw)
    password = urllib.parse.unquote(body.rpartition("@")[0]).strip()
    if not password:
        return None
    params = _query(query)
    options = {
        "net": params.get("type") or "tcp",
        "security": params.get("security") or "tls",
        "sni": params.get("sni") or params.get("peer") or "",
        "host": params.get("host") or "",
        "path": params.get("path") or "/",
        "fp": params.get("fp") or "",
        "alpn": params.get("alpn") or "",
        "header": params.get("headertype") or "none",
        "service": params.get("servicename") or "",
        "insecure": (params.get("allowinsecure") or "").lower() in ("1", "true"),
    }
    stream = _stream(options)
    if stream is None:
        return None
    return {
        "protocol": "trojan",
        "tag": "proxy",
        "settings": {
            "servers": [{
                "address": node.host,
                "port": node.port,
                "password": password,
            }]
        },
        "streamSettings": stream,
    }


def _shadowsocks(node) -> dict | None:
    body, query = _split(node.raw)
    params = _query(query)
    if params.get("plugin"):
        return None  # افزونه‌ی بیرونی لازم دارد که همراه هسته نیست
    if "@" in body:
        userinfo = body.rpartition("@")[0]
    else:
        text = _b64(body)
        if "@" not in text:
            return None
        userinfo = text.rsplit("@", 1)[0]
    credentials = userinfo if ":" in userinfo else _b64(userinfo)
    if ":" not in credentials:
        return None
    method, _, password = credentials.partition(":")
    method = SS_RENAMES.get(method.strip().lower(), method.strip().lower())
    if method not in SS_METHODS:
        return None
    server = {
        "address": node.host,
        "port": node.port,
        "method": method,
        "password": password,
    }
    if method.startswith("2022"):
        server["uot"] = True
    return {
        "protocol": "shadowsocks",
        "tag": "proxy",
        "settings": {"servers": [server]},
    }


BUILDERS = {
    "vless": _vless,
    "vmess": _vmess,
    "trojan": _trojan,
    "ss": _shadowsocks,
}


def to_outbound(node) -> dict | None:
    """کانفیگ را به بخش outbound هسته تبدیل می‌کند، یا None اگر پشتیبانی نشود."""
    builder = BUILDERS.get(getattr(node, "scheme", ""))
    if builder is None:
        return None
    try:
        return builder(node)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None


def build_config(outbound: dict, socks_port: int, http_port: int) -> dict:
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {
                "tag": "socks-in",
                "protocol": "socks",
                "listen": "127.0.0.1",
                "port": socks_port,
                "settings": {"auth": "noauth", "udp": True},
            },
            {
                "tag": "http-in",
                "protocol": "http",
                "listen": "127.0.0.1",
                "port": http_port,
                "settings": {},
            },
        ],
        "outbounds": [
            outbound,
            {"tag": "direct", "protocol": "freedom"},
            {"tag": "block", "protocol": "blackhole"},
        ],
    }


# ---------- هسته‌ی Xray ----------
def core_path(core_dir: Path) -> Path | None:
    for name in CORE_NAMES:
        path = core_dir / name
        if path.is_file():
            return path
    return None


def _extract(archive: Path, target: Path) -> list[str]:
    names: list[str] = []
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename).name
            if name not in CORE_FILES:
                continue
            with zf.open(info) as src, open(target / name, "wb") as dst:
                shutil.copyfileobj(src, dst)
            names.append(name)
    return names


def ensure_core(core_dir: Path, log, progress, proxy: str = "",
                extra_dir: str = "") -> Path:
    """هسته‌ی Xray را آماده می‌کند: از کنار برنامه، پوشه‌ی کاربر، یا دانلود."""
    core_dir.mkdir(parents=True, exist_ok=True)
    existing = core_path(core_dir)
    if existing is not None:
        return existing

    sources = [bootstrap.app_dir()]
    if extra_dir:
        sources.append(Path(extra_dir))
    for source in sources:
        if not source.is_dir():
            continue
        for name in CORE_NAMES:
            candidate = source / name
            if candidate.is_file():
                shutil.copy2(candidate, core_dir / name)
                log("هسته از %s کپی شد (%s)." % (source, name))
                found = core_path(core_dir)
                if found is not None:
                    return found

    if proxy:
        bootstrap.apply_proxy_env(proxy)
    archive = core_dir / "core.zip"
    try:
        bootstrap.fetch(CORE_URLS, archive, log, progress, "هسته‌ی Xray")
        log("استخراج هسته…")
        names = _extract(archive, core_dir)
        log("استخراج شد: " + ", ".join(names))
    except RuntimeError as exc:
        raise RuntimeError("%s\n\n%s" % (exc, MANUAL_HELP)) from exc
    finally:
        for leftover in (archive, archive.with_name(archive.name + ".part")):
            try:
                leftover.unlink()
            except OSError:
                pass

    found = core_path(core_dir)
    if found is None:
        raise RuntimeError("فایل اجرایی هسته بعد از استخراج پیدا نشد.\n\n" + MANUAL_HELP)
    return found


# ---------- تونل ----------
def _free_ports(count: int) -> list[int]:
    holders: list[socket.socket] = []
    ports: list[int] = []
    try:
        for _ in range(count):
            holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            holder.bind(("127.0.0.1", 0))
            holders.append(holder)
            ports.append(holder.getsockname()[1])
    finally:
        for holder in holders:
            try:
                holder.close()
            except OSError:
                pass
    return ports


def _port_open(port: int, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


class Tunnel:
    """یک هسته‌ی Xray که تا زمان قطع شدن با یک کانفیگ خاص کار می‌کند."""

    def __init__(self, core_dir: Path, work_dir: Path) -> None:
        self.core_dir = Path(core_dir)
        self.work_dir = Path(work_dir)
        self.process: subprocess.Popen | None = None
        self.socks_port = 0
        self.http_port = 0
        self.node = None
        self._log_handle = None
        self.log_path = self.work_dir / "core.log"

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def proxy_url(self) -> str:
        if not self.http_port:
            return ""
        return "http://127.0.0.1:%d" % self.http_port

    @property
    def socks_url(self) -> str:
        if not self.socks_port:
            return ""
        return "socks5h://127.0.0.1:%d" % self.socks_port

    def start(self, node, core: Path, log) -> None:
        self.stop()
        outbound = to_outbound(node)
        if outbound is None:
            raise RuntimeError(
                "این کانفیگ با هسته‌ی داخلی پشتیبانی نمی‌شود (%s).\n"
                "کانفیگ دیگری انتخاب کنید یا آن را در v2rayN وارد کنید."
                % getattr(node, "protocol", "?")
            )

        self.work_dir.mkdir(parents=True, exist_ok=True)
        ports = _free_ports(2)
        if len(ports) < 2:
            raise RuntimeError("درگاه خالی برای تونل پیدا نشد.")
        self.socks_port, self.http_port = ports

        config_path = self.work_dir / "config.json"
        config_path.write_text(
            json.dumps(build_config(outbound, self.socks_port, self.http_port),
                       ensure_ascii=False, indent=2),
            "utf-8",
        )
        try:
            self._log_handle = open(self.log_path, "w", encoding="utf-8",
                                    errors="replace")
        except OSError:
            self._log_handle = None

        log("اجرای هسته: %s" % core)
        try:
            self.process = subprocess.Popen(
                [str(core), "run", "-c", str(config_path)],
                cwd=str(self.core_dir),
                stdout=self._log_handle if self._log_handle else subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError as exc:
            self.stop()
            raise RuntimeError("اجرای هسته ممکن نشد: %s" % exc) from exc

        self.node = node
        deadline = time.time() + 12
        while time.time() < deadline:
            if self.process.poll() is not None:
                detail = self.last_error()
                self.stop()
                raise RuntimeError(
                    "هسته بلافاصله بسته شد؛ یعنی این کانفیگ کار نمی‌کند.\n%s"
                    % (detail or "بدون پیام")
                )
            if _port_open(self.http_port):
                log("تونل روی %s آماده شد." % self.proxy_url)
                return
            time.sleep(0.25)

        detail = self.last_error()
        self.stop()
        raise RuntimeError(
            "تونل در ۱۲ ثانیه آماده نشد.\n%s" % (detail or "بدون پیام")
        )

    def last_error(self) -> str:
        try:
            text = self.log_path.read_text("utf-8", "replace")
        except OSError:
            return ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return "\n".join(lines[-6:])

    def stop(self) -> None:
        if self.process is not None:
            try:
                self.process.terminate()
                self.process.wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    self.process.kill()
                except Exception:  # noqa: BLE001
                    pass
            self.process = None
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None
        self.socks_port = 0
        self.http_port = 0
        self.node = None
