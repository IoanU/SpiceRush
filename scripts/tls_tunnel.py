"""Local TLS tunnel for the C++ bot (built without OpenSSL): plain TCP on 127.0.0.1 -> TLS to an https server.

    python scripts/tls_tunnel.py https://game.example.com [--port 18443]
    spicebot_cpp --server http://127.0.0.1:18443 --host-header game.example.com ...

scripts/run-champion.sh does both automatically when --server is https://. The tunnel copies bytes both
ways (no HTTP parsing), so keep-alive requests and the SSE stream pass through unbuffered; certificates
are verified against the system CA store with SNI = the server host. TCP_NODELAY on both sides; one
upstream TLS connection per local connection (the bot keeps its 3 connections alive: REST, sniper, SSE).
Python stdlib only.
"""
from __future__ import annotations

import argparse
import asyncio
import socket
import ssl
import sys
from urllib.parse import urlsplit


def _nodelay(writer: asyncio.StreamWriter) -> None:
    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError, asyncio.IncompleteReadError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


def make_handler(host: str, port: int, ctx: ssl.SSLContext):
    async def handle(lr: asyncio.StreamReader, lw: asyncio.StreamWriter) -> None:
        _nodelay(lw)
        try:
            # happy eyeballs: never wait for a dead IPv6 route (Windows "localhost" -> ::1 costs 2 s per connect)
            ur, uw = await asyncio.open_connection(host, port, ssl=ctx, server_hostname=host,
                                                   happy_eyeballs_delay=0.05, interleave=1)
        except Exception as e:  # noqa: BLE001
            print(f"[tls_tunnel] upstream {host}:{port} failed: {e}", file=sys.stderr, flush=True)
            lw.close()
            return
        _nodelay(uw)
        await asyncio.gather(_pipe(lr, uw), _pipe(ur, lw))
    return handle


def context(insecure: bool, cafile: str | None) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=cafile)
    if insecure:  # local tests against a self-signed server only
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def serve(url: str, listen_port: int, insecure: bool = False, cafile: str | None = None) -> None:
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        raise SystemExit(f"expected https://HOST[:PORT], got {url!r}")
    server = await asyncio.start_server(make_handler(u.hostname, u.port or 443, context(insecure, cafile)),
                                        "127.0.0.1", listen_port)
    print(f"[tls_tunnel] http://127.0.0.1:{listen_port} -> {url} (Host header: {u.netloc})", flush=True)
    async with server:
        await server.serve_forever()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", help="https://HOST[:PORT] of the game server")
    ap.add_argument("--port", type=int, default=18443, help="local plain-HTTP port (default 18443)")
    ap.add_argument("--cafile", help="extra CA bundle (e.g. a corporate TLS-inspection CA)")
    ap.add_argument("--insecure", action="store_true", help="skip certificate checks (local tests only)")
    a = ap.parse_args()
    try:
        asyncio.run(serve(a.url, a.port, a.insecure, a.cafile))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
