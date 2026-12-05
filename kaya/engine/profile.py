"""Deployment profiles and the private-mode network guard (plan.md section 8 item 14).

`KAYA_PROFILE=private` forces every LLM role to the local Ollama model and disables web tools. `install_guard()`
wraps `socket.socket.connect` (and `connect_ex`) and `socket.create_connection` so only loopback addresses and
Unix sockets can be reached; anything else raises PrivateModeViolation and is appended to
`$KAYA_HOME/runs/private_violations.jsonl`.
"""
from __future__ import annotations

import ipaddress
import json
import socket
import sys
import time

from kaya.engine import config

_ORIG_CONNECT = socket.socket.connect
_ORIG_CONNECT_EX = socket.socket.connect_ex
_ORIG_CREATE = socket.create_connection
_INSTALLED = False
VIOLATIONS: list[dict] = []


class PrivateModeViolation(ConnectionError):
    """A private-profile process tried to reach a non-local host."""


class OfflineMode(RuntimeError):
    """A web tool was called in the private profile (web research is disabled there)."""


def is_private() -> bool:
    """True when the active profile is 'private'."""
    return config.profile() == "private"


def _is_local(host: str) -> bool:
    if host in ("localhost", "localhost.localdomain", "ip6-localhost"):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False  # an unresolved name: refuse (resolution itself would leak the query)


def _check(address) -> None:
    if isinstance(address, (str, bytes)):  # AF_UNIX path
        return
    host = address[0] if isinstance(address, tuple) and address else str(address)
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    if _is_local(str(host)):
        return
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "address": str(address)[:200]}
    VIOLATIONS.append(rec)
    try:
        with (config.runs_dir() / "private_violations.jsonl").open("a") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    print(f"[kaya.guard] blocked connection to {address!r} (private profile)", file=sys.stderr, flush=True)
    raise PrivateModeViolation(f"private profile: connection to {address!r} blocked (only loopback is allowed)")


def _guarded_connect(self, address):
    if self.family != socket.AF_UNIX:
        _check(address)
    return _ORIG_CONNECT(self, address)


def _guarded_connect_ex(self, address):
    if self.family != socket.AF_UNIX:
        _check(address)
    return _ORIG_CONNECT_EX(self, address)


def _guarded_create(address, *args, **kwargs):
    _check(address)
    return _ORIG_CREATE(address, *args, **kwargs)


def install_guard() -> None:
    """Allow only loopback and Unix-socket connections in this process. Idempotent."""
    global _INSTALLED
    if _INSTALLED:
        return
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]
    socket.create_connection = _guarded_create  # type: ignore[assignment]
    _INSTALLED = True


def uninstall_guard() -> None:
    """Restore normal networking (tests only)."""
    global _INSTALLED
    socket.socket.connect = _ORIG_CONNECT  # type: ignore[method-assign]
    socket.socket.connect_ex = _ORIG_CONNECT_EX  # type: ignore[method-assign]
    socket.create_connection = _ORIG_CREATE  # type: ignore[assignment]
    _INSTALLED = False


def guard_installed() -> bool:
    """True while the network guard is active."""
    return _INSTALLED


def apply_profile(name: str | None = None) -> str:
    """Set KAYA_PROFILE (if given) and install the guard for the private profile. Returns the active profile."""
    import os

    if name:
        os.environ["KAYA_PROFILE"] = name
    active = config.profile()
    if active == "private":
        install_guard()
    return active
