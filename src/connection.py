"""تشخیص پروکسی محلی و تست عبور از فیلترینگ.

برنامه پروکسی نمی‌سازد؛ از تونلی که کاربر روی دستگاهش روشن کرده
(مثل Clash، v2rayN، Tor یا هر VPN محلی) استفاده می‌کند.
"""
from __future__ import annotations

import socket
import ssl
import struct

TARGET_HOST = "www.youtube.com"
TARGET_PORT = 443

# پورت‌هایی که برنامه‌های رایج پروکسی روی 127.0.0.1 باز می‌کنند.
CANDIDATE_PORTS = [
    (1080, "socks5h"),    # SOCKS5 عمومی / v2ray
    (10808, "socks5h"),   # v2rayN
    (7891, "socks5h"),    # Clash
    (2080, "socks5h"),    # v2rayA
    (9050, "socks5h"),    # Tor
    (1081, "socks5h"),
    (1086, "socks5h"),
    (10809, "http"),      # v2rayN (http inbound)
    (7890, "http"),       # Clash (http)
    (8118, "http"),       # privoxy
    (8888, "http"),
    (8080, "http"),
]

SCHEMES = ("socks5h", "socks5", "socks4a", "socks4", "http", "https")


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise OSError("پروکسی اتصال را بست")
        data += chunk
    return data


def _socks5_tunnel(sock: socket.socket, host: str, port: int) -> None:
    sock.sendall(b"\x05\x01\x00")
    if _recv_exact(sock, 2) != b"\x05\x00":
        raise OSError("این پورت پروکسی SOCKS5 بدون رمز نیست")
    host_bytes = host.encode("idna")
    request = (
        b"\x05\x01\x00\x03"
        + bytes([len(host_bytes)])
        + host_bytes
        + struct.pack(">H", port)
    )
    sock.sendall(request)
    head = _recv_exact(sock, 4)
    if head[0] != 0x05:
        raise OSError("پاسخ نامعتبر از پروکسی SOCKS5")
    if head[1] != 0x00:
        raise OSError("پروکسی SOCKS5 اتصال به مقصد را رد کرد (کد %d)" % head[1])
    kind = head[3]
    if kind == 0x01:
        _recv_exact(sock, 4)
    elif kind == 0x03:
        _recv_exact(sock, _recv_exact(sock, 1)[0])
    elif kind == 0x04:
        _recv_exact(sock, 16)
    else:
        raise OSError("نوع آدرس در پاسخ SOCKS5 ناشناخته است")
    _recv_exact(sock, 2)


def _http_tunnel(sock: socket.socket, host: str, port: int) -> None:
    request = (
        "CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n"
        "Proxy-Connection: keep-alive\r\n\r\n" % (host, port, host, port)
    )
    sock.sendall(request.encode("ascii"))
    data = b""
    while b"\r\n\r\n" not in data and len(data) < 8192:
        chunk = sock.recv(1024)
        if not chunk:
            break
        data += chunk
    status = data.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    if " 200" not in status:
        raise OSError("پروکسی HTTP اتصال را نپذیرفت (%s)" % (status or "بدون پاسخ"))


# نام‌های عمومی برای استفاده در بخش‌های دیگر (مثل پروکسی‌یاب)
socks5_connect = _socks5_tunnel
http_connect = _http_tunnel


class ProxyInfo:
    __slots__ = ("scheme", "host", "port")

    def __init__(self, scheme: str, host: str, port: int) -> None:
        self.scheme = scheme
        self.host = host
        self.port = port

    @property
    def url(self) -> str:
        return "%s://%s:%d" % (self.scheme, self.host, self.port)

    def __repr__(self) -> str:
        return "ProxyInfo(%s)" % self.url


def parse_proxy(text: str) -> ProxyInfo | None:
    """«socks5h://127.0.0.1:1080» یا «127.0.0.1:1080» را به ProxyInfo تبدیل می‌کند."""
    raw = (text or "").strip()
    if not raw:
        return None
    scheme = "socks5h"
    if "://" in raw:
        scheme, raw = raw.split("://", 1)
        scheme = scheme.lower().strip()
    if scheme not in SCHEMES:
        return None
    raw = raw.strip().strip("/")
    if "@" in raw:  # نام کاربری/رمز فقط برای تست نادیده گرفته می‌شود
        raw = raw.split("@", 1)[1]
    if ":" not in raw:
        return None
    host, _, port_text = raw.rpartition(":")
    try:
        port = int(port_text)
    except ValueError:
        return None
    if not host or not 0 < port < 65536:
        return None
    return ProxyInfo(scheme, host, port)


def check(proxy_text: str = "", timeout: float = 8.0) -> tuple[bool, str]:
    """تست می‌کند که آیا یوتیوب از این مسیر (مستقیم یا با پروکسی) در دسترس است."""
    if proxy_text.strip():
        info = parse_proxy(proxy_text)
        if info is None:
            return False, "آدرس پروکسی معتبر نیست: %s" % proxy_text
    else:
        info = None
    label = "اتصال مستقیم" if info is None else "اتصال با %s" % info.url

    sock: socket.socket | None = None
    tls: ssl.SSLSocket | None = None
    try:
        if info is None:
            sock = socket.create_connection((TARGET_HOST, TARGET_PORT), timeout)
        else:
            sock = socket.create_connection((info.host, info.port), timeout)
            if info.scheme.startswith("socks"):
                _socks5_tunnel(sock, TARGET_HOST, TARGET_PORT)
            else:
                _http_tunnel(sock, TARGET_HOST, TARGET_PORT)

        context = ssl.create_default_context()
        tls = context.wrap_socket(sock, server_hostname=TARGET_HOST)
        sock = None  # مالکیت سوکت به لایه‌ی SSL منتقل شد
        tls.getpeercert()
        return True, "%s به یوتیوب وصل شد." % label
    except socket.timeout:
        return False, "%s: زمان انتظار تمام شد؛ پروکسی پاسخ نمی‌دهد." % label
    except ssl.SSLError as exc:
        return False, (
            "%s: وصل شد ولی دست‌دادن SSL شکست خورد (%s) — نشانه‌ی فیلتر شدن است."
            % (label, exc)
        )
    except socket.gaierror as exc:
        return False, "%s: نام دامنه حل نشد (%s) — DNS فیلتر است." % (label, exc)
    except OSError as exc:
        return False, "%s ناموفق بود: %s" % (label, exc)
    finally:
        for resource in (tls, sock):
            if resource is not None:
                try:
                    resource.close()
                except OSError:
                    pass


def _port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _is_socks5(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(b"\x05\x01\x00")
            return sock.recv(2) == b"\x05\x00"
    except OSError:
        return False


def _is_http_proxy(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            _http_tunnel(sock, TARGET_HOST, TARGET_PORT)
            return True
    except OSError:
        return False


def detect_local_proxy(progress=None) -> str:
    """اولین پروکسی محلی که یوتیوب را باز می‌کند برمی‌گرداند، وگرنه رشته‌ی خالی."""
    for port, scheme in CANDIDATE_PORTS:
        if progress:
            progress("بررسی پورت %d …" % port)
        if not _port_open("127.0.0.1", port):
            continue
        if scheme.startswith("socks") and _is_socks5("127.0.0.1", port):
            return "socks5h://127.0.0.1:%d" % port
        if _is_http_proxy("127.0.0.1", port):
            return "http://127.0.0.1:%d" % port
    return ""
