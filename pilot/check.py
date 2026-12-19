"""Real loopback Chromium and QEMU acceptance test with disposable synthetic identities."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import time
from aiohttp import web
from playwright.async_api import async_playwright
from service import Pilot, USERS

evidence = Path(sys.argv[1]).resolve()
evidence.mkdir(parents=True, exist_ok=True)
qemu = sys.argv[2:] or ["qemu-system-i386"]


async def api(page, path, body=None, expected=200):
    code, result = await page.evaluate("""async ([url,body])=>{
      const r=await fetch(url,body ? {method:'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
      return [r.status, r.ok ? await r.json():null];
    }""", [path,body])
    assert code == expected, (path,code,expected)
    return result


async def until(test):
    async with asyncio.timeout(16):
        while not test():
            await asyncio.sleep(.04)


async def exercise(browser, host, home):
    async def login(name):
        p = await browser.new_page(viewport={"width":1280,"height":940})
        p.set_default_timeout(14000)
        p.on("pageerror", lambda err: print("JS error",err))
        await p.goto(host.origin)
        await p.fill("#code",host.codes[name])
        await p.click("#access button")
        await p.wait_for_selector("#workspace")
        return p

    a,b,c,d,ta = await asyncio.gather(*(login(u) for u in USERS))
    jobs=host.jobs
    def ready(user):
        return user in jobs and jobs[user].ready and jobs[user].state=="ready"
    outsider = await browser.new_page()
    await outsider.goto(host.origin)
    await api(outsider,"/status",None,401)
    await api(outsider,"/join",{},401)
    await api(outsider,"/login",{"code":"wrong"},403)
    await outsider.close()
    print("PASS anonymous access and invalid login denied")
    await api(a,"/status")
    await asyncio.gather(a.click("#join"),b.click("#join"))
    await until(lambda:ready("student-a") and ready("student-b"))
    await c.click("#join")
    await c.wait_for_selector("text=Queue #1")
    ja,jb,jc = [jobs[k] for k in USERS[:3]]
    assert jc.state=="queued" and len(host.seats)==2
    assert ja.proc.pid!=jb.proc.pid
    print("A, B active; C queued",[(j.owner,j.slot,j.summary()['startup'],j.state) for j in (ja,jb,jc)])
    await c.screenshot(path=evidence/"queue.png",full_page=True)
    await ta.wait_for_selector("text=Waiting · student-c")
    await ta.screenshot(path=evidence/"ta.png",full_page=True)
    duplicates = await asyncio.gather(*(api(a,"/join",{}) for _ in range(8)))
    assert all(r["job"]["id"]==ja.id for r in duplicates)
    assert len(host.seats)==2 and len(host.queue())==1
    print("PASS duplicate admission x8")
    async def send(p,line,expected):
        await p.fill("#line",line)
        await p.press("#line","Enter")
        await p.wait_for_function("s=>document.querySelector('#prompt').textContent.startsWith(s)",arg=expected)
    await send(a,"open","Prediction")
    await send(a,"ABAB","Type run")
    await send(a,"run","Commands")
    await a.wait_for_function("()=>document.querySelector('#output').textContent.includes('A->B expire')")
    await a.screenshot(path=evidence/"guest.png",full_page=True)
    await send(a,"answer","Short answer")
    answer="B continues because A is done. Private A."
    await send(a,answer,"Commands")
    await a.context.set_offline(True)
    await asyncio.sleep(2)
    await a.context.set_offline(False)
    await a.reload()
    await a.wait_for_selector("#line")
    assert (await api(a,"/status"))["job"]["id"]==ja.id
    await a.fill("#line","draft")
    await a.press("#line","Enter")
    await a.wait_for_function("s=>document.querySelector('#output').textContent.includes(s)",arg=answer)
    print("PASS short disconnect and reload preserved guest draft")
    await a.fill("#line","export")
    await a.press("#line","Enter")
    await a.wait_for_selector("#files a")
    url = await a.get_attribute("#files a","href")
    async with a.expect_download() as download:
        await a.click("#files a")
    await (await download.value).save_as(evidence/"submission.json")
    data=json.loads((evidence/"submission.json").read_bytes())
    assert data["answer"]==answer and data["trace"]==[s for s in ja.transcript if s.startswith("IRQ0 ")]
    print("PASS actual download",len(data["trace"]),"events",data["trace"][2])
    for p,path,body in [(b,"/session/"+ja.id,None),(b,url,None),(ta,url,None),
                        (b,"/reset",{"id":ja.id,"confirm":True}),(b,"/quit",{"id":ja.id}),
                        (b,"/input",{"id":ja.id,"prompt":ja.prompt,"line":"draft"}),
                        (ta,"/session/"+ja.id,None),(ta,"/join",{})]:
        await api(p,path,body,403)
        print("403", "TA" if p==ta else "B", path.split("/")[1])
    assert answer not in str(await api(b,"/status"))
    old=ja.proc
    a.once("dialog",lambda x:x.accept())
    await a.click("#quit")
    await until(lambda:ready("student-c"))
    assert old.returncode is not None and jc.proc.pid!=old.pid and jc.slot==1+(jb.slot==1)
    assert "Draft: (empty)" in str(jc.transcript) and answer not in str(jc.transcript)
    await c.wait_for_selector("#line")
    await c.screenshot(path=evidence/"fresh.png",full_page=True)
    print("PASS A reaped, C fresh; C wait",jc.summary()["wait"],"startup",jc.summary()["startup"])
    await api(a,url)
    await api(c,url,None,403)
    old=jb.proc
    ta.once("dialog",lambda x:x.accept())
    await ta.click("text=Reset student-b")
    await until(lambda:jb.state=="ended")
    assert old.returncode is not None and len(host.seats)==1
    print("PASS TA reset B, C still active")
    await api(d,"/join",{})
    assert jobs["standby"].state=="queued" and len(host.seats)==1
    host.end=time.time()-1
    await until(lambda:ready("standby"))
    host.end=time.time()+3600
    assert ready("standby") and ready("student-c")
    print("PASS standby held for block, admitted after, no preemption")
    await api(d,"/quit",{"id":jobs["standby"].id})
    await until(lambda:len(host.seats)==1)
    host.qemu=["/usr/bin/false"]
    await api(a,"/join",{})
    await until(lambda:jobs["student-a"].state=="failed")
    assert len(host.seats)==1
    host.qemu=qemu
    print("PASS failed executable start released reservation")
    await api(b,"/join",{})
    await until(lambda:ready("student-b"))
    jb=jobs["student-b"]
    await b.context.close()
    jb.seen-=host.grace+1
    await until(lambda:jb.state=="ended")
    assert jb.cause=="Disconnected beyond grace period"
    jc.activity-=host.idle-30
    assert (await api(c,"/status"))["job"]["warn"]<=30
    await api(c,"/keep",{"id":jc.id})
    assert (await api(c,"/status"))["job"]["warn"] is None
    jc.activity-=host.idle+1
    await until(lambda:not host.seats)
    assert jc.cause=="Idle time expired"
    print("PASS simulated elapsed disconnect and idle warning, extension, expiry")
    b=await login("student-b")
    await asyncio.gather(*(api(p,"/join",{}) for p in (a,b,c)))
    await until(lambda: len(host.seats)==2 and all(j.state=="ready" for j in host.seats.values()))
    assert len(host.queue())==1
    print("PASS simultaneous three-way admission",[(j.owner,j.state) for j in jobs.values()])
    host.end=time.time()-1
    await api(d,"/join",{})
    first,second=host.queue()
    assert first.created<second.created
    for target in [first,second]:
        old=next(iter(host.seats.values()))
        await api(ta,"/reset",{"id":old.id,"confirm":True})
        await until(lambda:target.state=="ready")
        assert old.state=="ended"
    print("PASS FIFO promotion through two releases")
    for j in list(host.seats.values()):
        await api(ta,"/reset",{"id":j.id,"confirm":True})
    await until(lambda:not host.seats)
    assert not list(home.glob("vm-*"))
    print("PASS no active VMs or scratch directories")
    await api(a,"/join",{})
    await until(lambda:ready("student-a"))
    guest=jobs["student-a"]
    await api(a,"/input",{"id":guest.id,"prompt":guest.prompt,"line":"end"})
    await until(lambda:guest.state=="ended")
    assert not host.seats and not list(home.glob("vm-*"))
    print("PASS guest serial end releases seat")
    await api(a,"/join",{})
    await until(lambda:ready("student-a"))
    jobs["student-a"].proc.kill()
    await until(lambda:not host.seats)
    assert not list(home.glob("vm-*"))
    print("PASS unexpected QEMU exit reclaimed")


async def main(home):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        (home/"codes.json").write_text(json.dumps({u:secrets.token_urlsafe() for u in USERS}))
        host=Pilot(home,origin,time.time()-5,time.time()+3600,qemu)
        runner=web.AppRunner(host.app())
        await runner.setup()
        await web.SockSite(runner,sock).start()
        try:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(executable_path=os.getenv("CHROMIUM","/usr/bin/chromium"))
                print("Loopback Chromium",browser.version,"uid",os.geteuid())
                try:
                    await exercise(browser,host,home)
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as scratch:
        asyncio.run(main(Path(scratch)))
