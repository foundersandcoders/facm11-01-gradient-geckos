from __future__ import annotations

import socket

import pytest

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


class NetworkBlockedError(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect
    real_create = socket.create_connection

    def host_of(address) -> str:
        return address[0] if isinstance(address, tuple) else str(address)

    def guarded_connect(self, address):
        if host_of(address) not in LOCAL_HOSTS:
            raise NetworkBlockedError(f"unit tests must not reach {address}; use a fake")
        return real_connect(self, address)

    def guarded_create(address, *args, **kwargs):
        if host_of(address) not in LOCAL_HOSTS:
            raise NetworkBlockedError(f"unit tests must not reach {address}; use a fake")
        return real_create(address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "create_connection", guarded_create)
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
