import subprocess, tempfile, pathlib, sys, json, time, urllib.request, http.cookiejar, socket
with tempfile.TemporaryDirectory() as root:
    state=pathlib.Path(root)
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    origin=f'http://127.0.0.1:{port}'
    def start():
        proc=subprocess.Popen([sys.executable,'pilot/service.py','--state',root,'--port',str(port),*sys.argv[1:]],stdout=subprocess.PIPE)
        assert b'Private pilot' in proc.stdout.readline()
        for _ in range(50):
            try:
                urllib.request.urlopen(origin).read()
                return proc
            except OSError: time.sleep(.1)
        proc.terminate()
        raise RuntimeError('startup failed')
    jar=http.cookiejar.CookieJar()
    client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    def call(path,body=None):
        req=urllib.request.Request(origin+path,json.dumps(body).encode() if body else None,{'Content-Type':'application/json','Origin':origin})
        return json.load(client.open(req,timeout=3))
    for i in range(2):
        proc=start()
        try:
            codes=json.loads((state/'codes.json').read_text())
            call('/login',{'code':codes['student-a']})
            if i:
                assert call('/download/'+name)==saved
                assert 'job' not in call('/status')
                print('PASS service restart, durable authorized export and no resurrected guest')
                break
            call('/join',{'ok':1})
            for line in ['open','ABAB','run','answer','A finishes before B.','export',None]:
                for _ in range(80):
                    status=call('/status')
                    if status['job']['accepting']: break
                    time.sleep(.05)
                else: raise RuntimeError(status['job']['state'])
                if line:
                    j=status['job']
                    call('/input',dict(id=j['id'],prompt=j['prompt'],line=line))
            [name]=status['files']
            saved=call('/download/'+name)
            assert len(saved['trace'])>5
        finally:
            proc.terminate()
            assert proc.wait(timeout=6)==0
        assert not list(state.glob('vm-*'))
        print('PASS CLI service SIGTERM cleaned running QEMU')
