"""Tiny SMTP sink for tests: accepts any mail and appends it to /out/mail.log.
Only used by tests/compose.test.yml; never part of the production stack."""
import asyncio
import os

OUT = os.environ.get("OUT", "/out/mail.log")


async def handle(r: asyncio.StreamReader, w: asyncio.StreamWriter):
    def send(line: str):
        w.write((line + "\r\n").encode())
    send("220 sink ESMTP")
    await w.drain()
    data_mode, buf = False, []
    while True:
        line = await r.readline()
        if not line:
            break
        s = line.decode(errors="replace").rstrip("\r\n")
        if data_mode:
            if s == ".":
                with open(OUT, "a") as f:
                    f.write("\n".join(buf) + "\n=====\n")
                data_mode, buf = False, []
                send("250 queued")
            else:
                buf.append(s)
        else:
            cmd = s.split(" ", 1)[0].upper()
            if cmd in ("EHLO", "HELO"):
                send("250 sink")
            elif cmd == "DATA":
                data_mode = True
                send("354 go")
            elif cmd == "QUIT":
                send("221 bye")
                await w.drain()
                break
            else:
                send("250 ok")
        await w.drain()
    w.close()


async def main():
    srv = await asyncio.start_server(handle, "0.0.0.0", 2525)
    async with srv:
        await srv.serve_forever()

asyncio.run(main())
