"""One event loop, one OS lab reservation and two local QEMU slots."""
import argparse
import asyncio
import fcntl
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

from aiohttp import web

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "scripts"))
import lab

IMAGE_HASH = "6b837404399dcd186580f7e52d3cd0614a23950f0bfc62c8f840e8fa638689a7"
USERS = ("student-a", "student-b", "student-c", "standby", "ta")
LIVE = ("starting", "ready", "stopping")
clock = time.monotonic
log = logging.getLogger("pilot")


@dataclass
class Request:
    owner: str
    id: str = field(default_factory=lambda: secrets.token_hex(16))
    state: str = "queued"
    created: float = field(default_factory=clock)
    seen: float = field(default_factory=clock)
    activity: float = field(default_factory=clock)
    started: float = 0
    ready: float = 0
    slot: int = 0
    cause: str = ""
    prompt: int = 0
    accepting: bool = False
    signalled: bool = False
    transcript: deque = field(default_factory=lambda: deque(maxlen=100))
    inbox: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(1))
    proc: object = None
    worker: object = None

    def summary(self):
        return dict(id=self.id, owner=self.owner, state=self.state, slot=self.slot,
                    wait=round((self.started or clock())-self.created, 2),
                    startup=round(self.ready-self.started, 2) if self.ready else None)


class Pilot:
    def __init__(self, home, origin, start, end, qemu):
        self.home, self.origin, self.start, self.end = home, origin, start, end
        self.qemu = qemu
        self.image = (ROOT / "lab.img").read_bytes()
        if hashlib.sha256(self.image).hexdigest() != IMAGE_HASH:
            raise ValueError("Unapproved lab image")
        self.codes = json.loads((home/"codes.json").read_text())
        self.auth = {}
        self.jobs = {}  # one current or most recently ended request per identity
        self.seats = {}
        self.closing = False
        self.grace, self.idle, self.warning = 180, 900, 60

    def reserved(self):
        return self.start <= time.time() < self.end

    def queue(self):
        reserved = self.reserved()
        return sorted((j for j in self.jobs.values() if j.state == "queued"),
                      key=lambda j: (reserved and j.owner == "standby", j.created))

    def join(self, user):
        job = self.jobs.get(user)
        if not job or job.state in ("failed", "ended"):
            job = self.jobs[user] = Request(user)
        self.allocate()
        return job

    def allocate(self):
        # No await from capacity check through insertion. Starting and stopping
        # VMs both hold slots. Only the worker's finalizer releases one.
        if self.closing:
            return
        for job in self.queue():
            if len(self.seats) == 2:
                break
            if clock()-job.seen >= self.grace:
                self.stop(job, "Disconnected")
                continue
            if self.reserved() and job.owner == "standby":
                continue
            job.slot = next(i for i in (1, 2) if i not in self.seats)
            self.seats[job.slot] = job
            job.state, job.started = "starting", clock()
            job.worker = asyncio.create_task(self.run(job))

    @staticmethod
    def signal_once(job):
        if job.proc and job.proc.returncode is None and not job.signalled:
            job.signalled = True
            try:
                job.proc.kill()
            except ProcessLookupError:
                pass

    def stop(self, job, cause):
        if job.state == "queued":
            job.state, job.cause = "ended", cause
        elif job.state in ("starting", "ready"):
            job.state, job.cause = "stopping", cause
            self.signal_once(job)
            if job.inbox.empty():
                job.inbox.put_nowait(None)

    async def run(self, j):
        failed = False
        try:
            with tempfile.TemporaryDirectory(dir=self.home, prefix="vm-") as scratch:
                base = Path(scratch)/"lab.img"
                base.write_bytes(self.image)
                base.chmod(0o400)
                try:
                    if j.cause:
                        return
                    j.proc = await asyncio.create_subprocess_exec(
                        sys.executable, "-I", str(ROOT/"guest_exec.py"), str(os.getpid()),
                        *self.qemu, "-machine", "pc-i440fx-9.2", "-cpu", "qemu32",
                        "-m", "64M", "-smp", "1", "-accel", "tcg", "-bios", "bios-256k.bin",
                        "-boot", "order=c,strict=on", "-display", "none", "-monitor", "none",
                        "-nic", "none", "-serial", "stdio", "-no-reboot",
                        "-drive", "file=lab.img,format=raw,if=ide,index=0,snapshot=on",
                        cwd=scratch, env=dict(os.environ, TMPDIR=scratch),
                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL, limit=1024)
                    if not j.cause:
                        await self.session(j)
                finally:
                    if j.proc:
                        self.signal_once(j)
                        await j.proc.wait()
        except Exception as exc:
            if not j.cause:
                failed = True
                j.cause = "Guest unavailable. Join again or contact the TA."
                log.warning("VM failed for %s (%s)", j.owner, type(exc).__name__)
        finally:
            j.proc = None
            j.accepting = False
            j.transcript.clear()
            j.inbox = asyncio.Queue(1)
            j.state = "failed" if failed else "ended"
            log.info("Released seat %s for %s after %.2fs (%s)", j.slot, j.owner,
                     clock()-j.started, j.cause)
            del self.seats[j.slot]
            j.slot = 0
            self.allocate()

    async def session(self, j):
        vm, requested = j.proc, False
        while not j.cause:
            async with asyncio.timeout(12):
                for _ in range(110):
                    raw = await vm.stdout.readline()
                    if not raw.endswith(b"\r\n") or len(raw) > 256:
                        raise RuntimeError("serial framing")
                    line = raw[:-2].decode("ascii")
                    if line == "@CLOSE":
                        j.cause = "Session ended"
                        return
                    if line == "@ASK":
                        break
                    if line == "@EXPORT1":
                        if not requested:
                            raise RuntimeError("unexpected export")
                        requested = False
                        await self.export(j)
                    else:
                        if line == "PAGE_ALLOC_OK":
                            j.transcript.clear()
                        else:
                            j.transcript.append(line)
                else:
                    raise RuntimeError("missing prompt")
            if j.cause:
                return
            if not j.ready:
                if "Type open to begin." not in j.transcript:
                    raise RuntimeError("guest not at course prompt")
                j.ready = j.activity = clock()
            j.state, j.accepting = "ready", True
            j.prompt += 1
            reply = await j.inbox.get()
            if reply is None or j.cause:
                return
            requested = reply == "export"
            vm.stdin.write(reply.encode("ascii")+b"\n")
            await vm.stdin.drain()

    async def export(self, j):
        frame = io.BytesIO()
        for _ in range(70):
            raw = await j.proc.stdout.readline()
            if not raw or len(raw) > 255:
                raise RuntimeError("invalid packet")
            frame.write(raw)
            if raw == b"@END\r\n":
                break
        frame.seek(0)
        try:
            data = lab.packet(frame)
            if len(self.files(j.owner)) >= 25:
                raise ValueError("quota")
            lab.save(self.home/"exports"/j.owner, data)
            reply = b"OK\n"
        except (ValueError, OSError):
            reply = b"ERR\n"
        j.proc.stdin.write(reply)
        await j.proc.stdin.drain()

    def files(self, user):
        return sorted(p.name for p in (self.home/"exports"/user).glob("cpu-*.json"))

    def sweep(self):
        for j in self.jobs.values():
            if j.state not in ("queued", "ready", "starting"):
                continue
            if j.proc and j.proc.returncode is not None:
                self.stop(j, "Guest exited")
            elif clock()-j.seen >= self.grace:
                self.stop(j, "Disconnected beyond grace period")
            elif j.state == "ready" and clock()-j.activity >= self.idle:
                self.stop(j, "Idle time expired")
        self.allocate()

    async def lifecycle(self, app):
        async def monitor():
            while True:
                self.sweep()
                await asyncio.sleep(1)
        timer = asyncio.create_task(monitor())
        yield
        self.closing = True
        timer.cancel()
        await asyncio.gather(timer, return_exceptions=True)
        for j in self.jobs.values():
            self.stop(j, "Service shutdown")
        await asyncio.gather(*(j.worker for j in list(self.seats.values())))

    def own(self, user, sid):
        job = self.jobs.get(user)
        if not job or job.id != sid:
            raise web.HTTPForbidden()
        return job

    def status(self, user):
        self.sweep()
        state = dict(user=user, reserved=self.reserved(), start=self.start, end=self.end,
                     occupied=len(self.seats), grace=self.grace, idle=self.idle)
        waiting = self.queue()
        if user == "ta":
            return dict(state, seats=[j.summary() for j in self.seats.values()],
                        queue=[j.summary() for j in waiting])
        j = self.jobs.get(user)
        if j:
            j.seen = clock()
            left = max(0, int(self.idle-(clock()-j.activity)))
            state["job"] = dict(j.summary(), cause=j.cause, transcript=list(j.transcript),
                                accepting=j.accepting, prompt=j.prompt,
                                warn=left if left <= self.warning and j.state == "ready" else None,
                                position=waiting.index(j)+1 if j in waiting else 0)
        return dict(state, files=self.files(user))

    async def route(self, req):
        path = req.path
        if req.method == "GET" and path in ("/", "/app.js", "/style.css"):
            return web.FileResponse(ROOT/"static"/(path[1:] or "index.html"))
        post = req.method == "POST"
        body = {}
        if post:
            if req.headers.get("Origin") != self.origin or req.content_type != "application/json":
                raise web.HTTPForbidden()
            try:
                body = await req.json()
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                raise web.HTTPBadRequest()
        if post and path == "/login":
            code = body.get("code")
            if not isinstance(code, str) or not code.isascii():
                raise web.HTTPForbidden()
            user = next((u for u in USERS if secrets.compare_digest(self.codes[u], code)), None)
            if not user:
                raise web.HTTPForbidden()
            token = secrets.token_urlsafe(32)
            self.auth[user] = (token, clock()+4*3600)
            result = web.json_response({"user": user})
            result.set_cookie("pilot", token, httponly=True, secure=self.origin.startswith("https:"),
                              samesite="Strict", path="/", max_age=14400)
            return result
        user = next((u for u, key in self.auth.items() if key[0] == req.cookies.get("pilot") and clock() < key[1]), None)
        if not user:
            raise web.HTTPUnauthorized()
        if post and path == "/logout":
            if user in self.jobs:
                self.stop(self.jobs[user], "Signed out")
            del self.auth[user]
            result = web.json_response({})
            result.del_cookie("pilot")
            return result
        if path == "/status" and not post:
            return web.json_response(self.status(user))
        if path == "/reset" and post:
            if user != "ta" or body.get("confirm") is not True:
                raise web.HTTPForbidden()
            job = next((j for j in self.seats.values() if j.id == body.get("id")), None)
            if not job:
                raise web.HTTPConflict()
            self.stop(job, "TA reset")
            return web.json_response(self.status(user))
        if user == "ta":
            raise web.HTTPForbidden()
        if path.startswith("/download/") and not post:
            name = path.removeprefix("/download/")
            if name not in self.files(user):
                raise web.HTTPForbidden()
            return web.Response(body=(self.home/"exports"/user/name).read_bytes(),
                                content_type="application/json",
                                headers={"Content-Disposition": 'attachment; filename="cpu-scheduling.json"'})
        if path.startswith("/session/") and not post:
            self.own(user, path.removeprefix("/session/"))
            return web.json_response(self.status(user))
        if path == "/join" and post:
            self.join(user)
        elif post and path in ("/quit", "/input", "/keep"):
            j = self.own(user, body.get("id"))
            if path == "/quit":
                self.stop(j, "Session ended")
            else:
                if j.state != "ready":
                    raise web.HTTPConflict()
                if path == "/input":
                    value = body.get("line")
                    if not isinstance(value, str) or not re.fullmatch(r"[ -~]{1,120}", value):
                        raise web.HTTPBadRequest()
                    if not j.accepting or j.prompt != body.get("prompt"):
                        raise web.HTTPConflict()
                    j.accepting = False
                    j.inbox.put_nowait(value)
                j.activity = clock()
        else:
            raise web.HTTPNotFound()
        return web.json_response(self.status(user))

    def app(self):
        @web.middleware
        async def security(req, handler):
            if req.headers.get("Host") != urlsplit(self.origin).netloc:
                raise web.HTTPForbidden()
            response = await handler(req)
            response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
            return response
        app = web.Application(client_max_size=2048, middlewares=[security])
        app.cleanup_ctx.append(self.lifecycle)
        app.router.add_get("/{tail:.*}", self.route, allow_head=False)
        app.router.add_post("/{tail:.*}", self.route)
        return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=Path("pilot-state"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--origin", help="One private HTTPS reverse proxy origin")
    parser.add_argument("--start", help="ISO 8601 including offset, defaults to launch")
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("-L", dest="roms", action="append", default=[])
    args = parser.parse_args()
    if os.geteuid() == 0 or args.minutes < 1:
        parser.error("Use a non-root account and a positive block length")
    start = datetime.fromisoformat(args.start) if args.start else datetime.now(timezone.utc)
    if not start.tzinfo or (args.origin and not re.fullmatch(r"https://[a-z0-9.-]+(:\d+)?", args.origin)):
        parser.error("Use an offset-aware time and a single HTTPS origin without trailing slash")
    os.umask(0o077)
    home = args.state.resolve()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if home.stat().st_mode & 0o077 or home.stat().st_uid != os.getuid():
        parser.error("State directory must be private and owned by the service user")
    lock = (home/"service.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    codes = home/"codes.json"
    if not codes.exists():
        with codes.open("x") as out:
            json.dump({u: secrets.token_urlsafe(18) for u in USERS}, out, indent=2)
    origin = args.origin or f"http://127.0.0.1:{args.port}"
    qemu = ["qemu-system-i386"]
    for directory in args.roms:
        qemu.extend(["-L", str(Path(directory).resolve())])
    logging.basicConfig(level=logging.INFO)
    host = Pilot(home, origin, start.timestamp(), start.timestamp()+60*args.minutes, qemu)
    print(f"Private pilot at {origin}. Operator codes in {codes}", flush=True)
    web.run_app(host.app(), host="127.0.0.1", port=args.port, access_log=None)
