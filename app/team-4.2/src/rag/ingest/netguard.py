"""Chặn SSRF khi nạp tài liệu từ URL: chỉ cho http/https tới địa chỉ công khai.

Giới hạn đã biết (chưa xử lý):
- Chuyển hướng HTTP không bị chặn: máy chủ công khai có thể trả 3xx về địa chỉ nội bộ,
  và trình tải mặc định (trafilatura) sẽ đi theo.
- DNS rebinding: tên miền được phân giải lúc kiểm và phân giải lại lúc tải, hai lần có thể
  cho hai địa chỉ khác nhau.
Muốn chặn kín phải tải bằng client riêng, ghim IP đã kiểm và kiểm lại từng bước chuyển hướng.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

from rag.ingest.loaders import is_url


def _resolve(host: str) -> list[str]:
    """Mọi địa chỉ IP mà `host` phân giải ra (IPv4 và IPv6)."""
    return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})


def assert_public_http_url(url: str, *, resolve: Callable[[str], list[str]] = _resolve) -> None:
    """Ném ValueError (tiếng Việt) nếu `url` không phải http(s) tới địa chỉ công khai."""
    if not is_url(url):
        raise ValueError("Chỉ nhận URL http/https")
    parts = urlsplit(url)
    host = parts.hostname
    if not host:
        raise ValueError("URL thiếu tên máy chủ")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL không được chứa tài khoản (user@)")
    try:
        addresses = resolve(host)
    except OSError as e:
        raise ValueError(f"Không phân giải được tên máy chủ {host!r}") from e
    if not addresses:
        raise ValueError(f"Không phân giải được tên máy chủ {host!r}")
    for raw in addresses:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            raise ValueError(f"Không nạp từ địa chỉ nội bộ hoặc không công khai ({raw})")
