"""O1 shim: proxy Kiri's docker socket and add SizeRw/SizeRootFs to container inspect
responses (Kiri 0.3.0 ignores ?size=1; cri-dockerd derefs a nil SizeRw and panics).
Every proxied request is forced to Connection: close so one client conn = one request.
Runs inside a throwaway container: listens on /shim/docker.sock, upstream /var/run/docker.sock."""

import asyncio
import json
import os
import re

UP = "/var/run/docker.sock"
LISTEN = "/shim/docker.sock"
INSPECT = re.compile(rb"^GET /(v[\d.]+/)?containers/[^/]+/json")
n_patched = 0


def dechunk(b):
    out, i = b"", 0
    while True:
        j = b.index(b"\r\n", i)
        size = int(b[i:j].split(b";")[0], 16)
        if size == 0:
            return out
        out += b[j + 2 : j + 2 + size]
        i = j + 2 + size + 2


async def pipe(r, w):
    try:
        while True:
            d = await r.read(65536)
            if not d:
                break
            w.write(d)
            await w.drain()
    except Exception:
        pass
    finally:
        try:
            if w.can_write_eof():
                w.write_eof()
        except Exception:
            pass


async def handle(cr, cw):
    global n_patched
    try:
        head = await cr.readuntil(b"\r\n\r\n")
    except Exception:
        cw.close()
        return
    lines = head.split(b"\r\n")
    hdrs = [l for l in lines[1:] if l]
    upgrade = any(l.lower().startswith(b"upgrade:") for l in hdrs)
    if not upgrade:
        hdrs = [l for l in hdrs if not l.lower().startswith(b"connection:")]
        hdrs.append(b"Connection: close")
    ur, uw = await asyncio.open_unix_connection(UP)
    uw.write(lines[0] + b"\r\n" + b"\r\n".join(hdrs) + b"\r\n\r\n")
    await uw.drain()
    if INSPECT.match(lines[0]):
        resp = await ur.read(-1)
        h, _, body = resp.partition(b"\r\n\r\n")
        hl = h.lower()
        if b"transfer-encoding: chunked" in hl:
            body = dechunk(body)
        try:
            j = json.loads(body)
            if isinstance(j, dict) and "Id" in j and j.get("SizeRw") is None:
                j["SizeRw"] = 0
                j["SizeRootFs"] = 0
                body = json.dumps(j).encode()
                n_patched += 1
                if n_patched in (1, 10, 100, 1000):
                    print("patched", n_patched, flush=True)
        except Exception:
            pass
        keep = [
            x
            for x in h.split(b"\r\n")
            if not x.lower().startswith(
                (b"content-length", b"connection", b"transfer-encoding")
            )
        ]
        cw.write(
            b"\r\n".join(keep)
            + b"\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body)
            + body
        )
        await cw.drain()
        cw.close()
        uw.close()
        return
    up = asyncio.create_task(pipe(cr, uw))
    await pipe(ur, cw)
    if not upgrade:
        up.cancel()
    else:
        await up
    for w in (cw, uw):
        try:
            w.close()
        except Exception:
            pass


async def main():
    if os.path.exists(LISTEN):
        os.unlink(LISTEN)
    srv = await asyncio.start_unix_server(handle, LISTEN, limit=1 << 20)
    os.chmod(LISTEN, 0o660)
    print("listening", LISTEN, flush=True)
    async with srv:
        await srv.serve_forever()


asyncio.run(main())
