import pytest

import httpx
import socket

from benchmark.tests.no_network import NetworkAccessAttempted


def test_network_guard_blocks_httpx_get():
    with pytest.raises(NetworkAccessAttempted):
        httpx.get("https://example.invalid")


def test_network_guard_blocks_socket_connection():
    with pytest.raises(NetworkAccessAttempted):
        socket.create_connection(("example.invalid", 443))
