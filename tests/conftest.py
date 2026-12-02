"""Offline test isolation from developer credentials and external services.

Tests explicitly set their own environment and use FakeProvider/MockTransport.
The MCP timeout test intentionally uses a local loopback server, which remains
allowed. HTTPX mocks do not touch sockets and are unaffected by this guard.
"""

import ipaddress
import os
import socket

import dotenv.main
import pytest


@pytest.fixture(autouse=True)
def offline_environment(monkeypatch):
    # Patch the shared implementation, including previously imported
    # `from dotenv import load_dotenv` aliases. Never read the real .env.
    monkeypatch.setattr(dotenv.main.DotEnv, "set_as_environment_variables", lambda self: False)
    for name in list(os.environ):
        if name.startswith(("OPENAI_", "ALTRUAGENT_", "STACKELBERG_", "POKECHAMP_", "AGENT_")):
            monkeypatch.delenv(name, raising=False)

    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_getaddrinfo = socket.getaddrinfo

    def allow_loopback(host):
        if isinstance(host, bytes):
            host = host.decode("ascii", errors="replace")
        if host == "localhost":
            return
        try:
            if ipaddress.ip_address(str(host).split("%", 1)[0]).is_loopback:
                return
        except ValueError:
            pass
        pytest.fail("External network is disabled in offline tests; inject a fake provider or HTTPX MockTransport.")

    def connect(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            allow_loopback(address[0])
        return original_connect(sock, address)

    def connect_ex(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            allow_loopback(address[0])
        return original_connect_ex(sock, address)

    def getaddrinfo(host, *args, **kwargs):
        if host is not None:
            allow_loopback(host)
        return original_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
