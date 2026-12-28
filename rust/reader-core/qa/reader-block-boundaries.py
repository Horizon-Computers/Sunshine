import pathlib, threading, functools, tempfile, time, json
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
# MPL-2.0. Isolated QA only; does not change the shipping extension.
# Usage: python reader-block-boundaries.py /path/to/repository /path/to/chromium
import hashlib, shutil, subprocess, sys
if len(sys.argv)!=3:
    raise SystemExit("usage: reader-block-boundaries.py REPOSITORY CHROMIUM")
repo=pathlib.Path(sys.argv[1]).resolve()
exe=pathlib.Path(sys.argv[2]).resolve()
temp=tempfile.TemporaryDirectory(prefix="sunshine-reader-block-qa-")
root=pathlib.Path(temp.name)
stock=root/"stock"
expected={'_locales/en/messages.json': '0a7b46f6c1edb44cd1e641b7a2853b4facba6bc8', '_locales/fr/messages.json': 'cac07a742c0984e0214523ac447be71be542f023', 'background.js': 'de397918b32bdeaf19aaefc5b12fe86648e332aa', 'lib.js': '096813bfa017f6027b697853b77d0f1bb8d61989', 'manifest.json': 'bbb4feedad54774dacd9c4812f89f302a4df4734', 'reader.js': '23fc86aac677be47c954f0e9e861b1817705fa06'}
for rel,sha in expected.items():
    source=repo/"extensions/sunshine-reader"/rel
    data=source.read_bytes()
    actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if actual!=sha:
        raise RuntimeError("Pinned stock source changed: "+rel)
    target=stock/rel
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(data)
tree=root/"patch-tree"
path=tree/"extensions/sunshine-reader/reader.js"
path.parent.mkdir(parents=True)
shutil.copyfile(stock/"reader.js",path)
patch=pathlib.Path(__file__).resolve().with_name("reader-block-boundaries.patch")
subprocess.run(["git","apply","--check",str(patch)],cwd=tree,check=True)
subprocess.run(["git","apply",str(patch)],cwd=tree,check=True)
candidate=root/"candidate"
candidate.mkdir()
shutil.copyfile(path,candidate/"reader.js")
fixtures = {
 'adjacent': '<p>'+' '.join(['alpha']*150)+'</p><p>'+' '.join(['beta']*150)+'</p>',
 'whitespace': '<p>'+' '.join(['alpha']*150)+'</p>\n<p>'+' '.join(['beta']*150)+'</p>',
 'inline': '<p>'+' '.join(['alpha']*299)+' <strong>beta</strong></p>',
 'short': '<p>One short article.</p>',
 'inline-join': '<p>'+' '.join(['alpha']*298)+' <strong>be</strong>ta</p>',
}
for name,body in fixtures.items(): (root/(name+'.html')).write_text('<!doctype html><meta charset=utf-8><title>Reader QA</title><article>'+body+'</article>')
class Handler(SimpleHTTPRequestHandler):
 def log_message(self, fmt,*args): pass
httpd=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(root)))
threading.Thread(target=httpd.serve_forever,daemon=True).start()
base='http://127.0.0.1:'+str(httpd.server_port)
with sync_playwright() as p:
 # DOM regression with exact reader.js and lib.js; only extension URL/i18n and closed-shadow observation are mocked.
 browser=p.chromium.launch(executable_path=str(exe),headless=True)
 for variant in ['stock','candidate']:
  js=(root/variant/'reader.js').read_text()
  page=browser.new_page()
  page.route('**/*',lambda route: route.continue_() if route.request.url.startswith(base+'/') else route.abort())
  errors=[]; requests=[]; page.on('pageerror',lambda e: errors.append(str(e))); page.on('request',lambda r: requests.append(r.url))
  labels={}
  for name in fixtures:
   page.goto(base+'/'+name+'.html')
   page.evaluate("""() => { window.chrome = {...window.chrome, runtime:{getURL:(p)=>location.origin+'/stock/'+p},i18n:{getMessage:(key,subs)=>key==='minRead'?subs[0]+' min':key}}; const old=Element.prototype.attachShadow; Element.prototype.attachShadow=function(o){const r=old.call(this,o); if(this.id==='sunshine-reader-host') window.qaShadow=r; return r;} }""")
   page.add_script_tag(content=js)
   page.wait_for_function("window.qaShadow?.querySelector('.meta')?.textContent?.endsWith('min')")
   labels[name]=page.evaluate("window.qaShadow.querySelector('.meta').textContent.split(' · ')[1]")
   assert page.locator('#sunshine-reader-host').count()==1
   page.keyboard.press('Escape'); assert page.locator('#sunshine-reader-host').count()==0
   assert page.evaluate('document.documentElement.style.overflow')==''
  print(variant,json.dumps(labels), 'page_errors',errors, 'external_requests',[r for r in requests if not r.startswith(base+'/')]); assert not errors; assert all(r.startswith(base+'/') for r in requests)
  assert labels==({'adjacent':'1 min','whitespace':'2 min','inline':'2 min','short':'1 min','inline-join':'1 min'} if variant=='stock' else {'adjacent':'2 min','whitespace':'2 min','inline':'2 min','short':'1 min','inline-join':'1 min'})
  page.close()
 browser.close()
httpd.shutdown()
temp.cleanup()
