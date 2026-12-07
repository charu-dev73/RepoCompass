import socket
import urllib.request

import httpx


class NetworkAccessAttempted(AssertionError):
    pass


def _deny(*args, **kwargs):
    raise NetworkAccessAttempted("network access is not allowed in benchmark tests")


async def _deny_async(*args, **kwargs):
    raise NetworkAccessAttempted("network access is not allowed in benchmark tests")


def install_no_network_guard(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "get", _deny)
    monkeypatch.setattr(httpx, "stream", _deny)
    monkeypatch.setattr(httpx.Client, "request", _deny)
    monkeypatch.setattr(httpx.Client, "send", _deny)
    monkeypatch.setattr(httpx.AsyncClient, "request", _deny_async)
    monkeypatch.setattr(httpx.AsyncClient, "send", _deny_async)
    monkeypatch.setattr(socket.socket, "connect", _deny)
    monkeypatch.setattr(socket.socket, "connect_ex", _deny)
    monkeypatch.setattr(socket, "create_connection", _deny)
    monkeypatch.setattr(urllib.request, "urlopen", _deny)
