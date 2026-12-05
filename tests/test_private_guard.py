"""Private profile: the network guard blocks public hosts, allows loopback; web tools are off."""
from __future__ import annotations

import socket
import threading

import pytest

from kaya.engine import profile, webtools


@pytest.fixture
def guard(monkeypatch, state_dir):
    monkeypatch.setenv("KAYA_PROFILE", "private")
    profile.install_guard()
    yield
    profile.uninstall_guard()


def test_public_host_is_blocked(guard):
    with pytest.raises(profile.PrivateModeViolation):
        socket.create_connection(("93.184.216.34", 80), timeout=2)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with pytest.raises(profile.PrivateModeViolation):
        s.connect(("8.8.8.8", 53))
    s.close()
    with pytest.raises(profile.PrivateModeViolation):
        socket.create_connection(("example.com", 443), timeout=2)  # names other than localhost are refused
    assert profile.VIOLATIONS


def test_loopback_is_allowed(guard):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    t = threading.Thread(target=lambda: srv.accept()[0].close(), daemon=True)
    t.start()
    c = socket.create_connection(("127.0.0.1", port), timeout=2)
    c.close()
    srv.close()


def test_httpx_to_public_host_blocked(guard):
    import httpx

    with pytest.raises(Exception) as ei:
        httpx.get("http://93.184.216.34/", timeout=2)
    chain, e = [], ei.value
    while e is not None and len(chain) < 8:
        chain.append(type(e).__name__)
        e = e.__cause__ or e.__context__
    assert "PrivateModeViolation" in chain


def test_web_tools_off_in_private(guard):
    with pytest.raises(profile.OfflineMode):
        webtools.web_search("anything")
    with pytest.raises(profile.OfflineMode):
        webtools.web_fetch("https://example.org/")
