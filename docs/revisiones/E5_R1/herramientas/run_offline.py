"""Ejecuta un script de pruebas sin cargar .env y sin acceso a red.

Uso: python -I run_offline.py <directorio_prototype> <script.py> [args unittest...]
"""
import os
import runpy
import socket
import sys

import dotenv

# No cargar credenciales: los módulos llaman a load_dotenv() al importarse.
dotenv.load_dotenv = lambda *args, **kwargs: False


LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _is_local(address):
    host = address[0] if isinstance(address, tuple) and address else address
    return host in LOCAL_HOSTS


def _blocked(target):
    raise RuntimeError(
        f"Acceso a red externo bloqueado durante las pruebas simuladas: {target!r}"
    )


_connect = socket.socket.connect
_connect_ex = socket.socket.connect_ex
_getaddrinfo = socket.getaddrinfo
_create_connection = socket.create_connection


def _guard_connect(self, address):
    # El bucle asyncio de Windows usa un socketpair por loopback.
    if not _is_local(address):
        _blocked(address)
    return _connect(self, address)


def _guard_connect_ex(self, address):
    if not _is_local(address):
        _blocked(address)
    return _connect_ex(self, address)


def _guard_getaddrinfo(host, *args, **kwargs):
    if host not in LOCAL_HOSTS:
        _blocked(host)
    return _getaddrinfo(host, *args, **kwargs)


def _guard_create_connection(address, *args, **kwargs):
    if not _is_local(address):
        _blocked(address)
    return _create_connection(address, *args, **kwargs)


socket.socket.connect = _guard_connect
socket.socket.connect_ex = _guard_connect_ex
socket.getaddrinfo = _guard_getaddrinfo
socket.create_connection = _guard_create_connection

root, script, *rest = sys.argv[1:]
os.chdir(root)
sys.path.insert(0, root)
sys.argv = [script, *rest]
runpy.run_path(script, run_name="__main__")
