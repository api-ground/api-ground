"""Tiny network helpers (no third-party dependencies)."""

from __future__ import annotations

import ipaddress
import socket


def local_ip_addresses() -> list[str]:
    """Best-effort list of this machine's LAN IPv4 addresses, private ones first."""
    found: list[str] = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))  # no packet is sent for UDP connect
            found.append(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addr = info[4][0]
            if addr not in found:
                found.append(addr)
    except OSError:
        pass
    good = [ip for ip in found if not ip.startswith("127.")]
    good.sort(key=lambda ip: 0 if ipaddress.ip_address(ip).is_private else 1)
    return good or ["127.0.0.1"]


def primary_lan_ip() -> str:
    ips = local_ip_addresses()
    return ips[0] if ips else "127.0.0.1"
