"""Windows desktop entry point. Share the same simulator and controllers as Start.cmd."""
import json
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler

from server import Lab, serve, zou_available, ROOT


def check(url):
    local = build_opener(ProxyHandler({}))
    def call(method, **data):
        req = Request(url+'api/'+method, json.dumps(data).encode(),
                      {'Content-Type':'application/json','Origin':url.rstrip('/')})
        with local.open(req,timeout=90) as res:
            return json.load(res)
    with local.open(url,timeout=5) as res:
        assert b'CarLab' in res.read()
    info = call('info')
    params = dict(info['race'],mode='lucky') if info['lucky'] else info['race'] if info['final'] else {'mode':'vision'}
    initial = call('new',params=params)
    result = call('next', id=initial['id'], count=5)
    assert result['frames'][-1]['i']==5 and result['frames'][-1]['overlay']
    print(initial['params']['map'],initial['params']['mode'],result['summary']['frames'])
    call('exit')


def main():
    test = sys.argv[1:] == ['--check']
    final = zou_available()
    lab = Lab(final=final,prefer_zou=final,desktop=True)
    server = serve(lab)
    url = 'http://'+server.addr+'/'
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        if test:
            check(url)
            thread.join(5)
            assert not thread.is_alive()
            return
        browser = None
        for root in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
            if not os.getenv(root):
                continue
            for binary in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
                exe = Path(os.environ[root])/binary
                if not exe.is_file():
                    continue
                profile = ROOT/'.cache'/('app-'+exe.stem)
                browser = subprocess.Popen([str(exe),'--app='+url,'--user-data-dir='+str(profile),
                                            '--disable-background-mode','--no-first-run',
                                            '--no-default-browser-check','--start-maximized'])
                break
            if browser:
                break
        if browser is None:
            if not webbrowser.open(url):
                raise RuntimeError('找不到浏览器，请安装 Edge 或 Chrome。')
            thread.join()
        else:
            # The isolated app profile has its own process, independent of normal tabs.
            while thread.is_alive() and browser.poll() is None:
                thread.join(.5)
            if thread.is_alive() and browser.returncode:
                raise RuntimeError('浏览器窗口未能正常打开，请尝试 Start.cmd。')
    finally:
        server.shutdown()
        server.server_close()
        with lab.lock:
            lab.close()


if __name__=='__main__':
    main()
