"""Pytest plugin: permit only loopback sockets during N09 synthetic tests."""

from __future__ import annotations

import ipaddress
import socket
import subprocess


_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_real_getaddrinfo = socket.getaddrinfo
_real_gethostbyname = socket.gethostbyname
_real_sendto = socket.socket.sendto


def _is_loopback(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", errors="ignore")
    if not isinstance(host, str):
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _guard_connect(self, address):
    host = address[0] if isinstance(address, tuple) and address else address
    if not _is_loopback(host):
        raise OSError("N09 offline test guard: non-loopback network access blocked")
    return _real_connect(self, address)


def _guard_connect_ex(self, address):
    host = address[0] if isinstance(address, tuple) and address else address
    if not _is_loopback(host):
        raise OSError("N09 offline test guard: non-loopback network access blocked")
    return _real_connect_ex(self, address)


def _guard_getaddrinfo(host, *args, **kwargs):
    if not _is_loopback(host):
        raise OSError("N09 offline test guard: external DNS lookup blocked")
    return _real_getaddrinfo(host, *args, **kwargs)


def _guard_gethostbyname(host):
    if not _is_loopback(host):
        raise OSError("N09 offline test guard: external DNS lookup blocked")
    return _real_gethostbyname(host)


def _guard_sendto(self, data, address):
    host = address[0] if isinstance(address, tuple) and address else address
    if not _is_loopback(host):
        raise OSError("N09 offline test guard: non-loopback UDP access blocked")
    return _real_sendto(self, data, address)


def _blocked_child(*_args, **_kwargs):
    raise OSError("N09 offline test guard: child processes are disabled")


def pytest_configure():
    socket.socket.connect = _guard_connect
    socket.socket.connect_ex = _guard_connect_ex
    socket.socket.sendto = _guard_sendto
    socket.getaddrinfo = _guard_getaddrinfo
    socket.gethostbyname = _guard_gethostbyname
    subprocess.Popen = _blocked_child
