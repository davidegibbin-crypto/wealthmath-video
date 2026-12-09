"""Build the hosted (dash.mywealthmath.com) copy of the WealthMath Dashboard artifact.

Usage: python3 -I make_hosted.py <artifact index.html> <out dir>
Strips the data baked into the page (all real data comes from /api/data behind
Cloudflare Access), adds a small shim that stands in for window.claude, a web
app manifest and icons, so the page opens full screen from the phone's Home.
"""
import re, sys, pathlib

src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
h = src.read_text(encoding="utf-8")

def sub(pattern, repl, flags=re.S, count=1):
    global h
    new, n = re.subn(pattern, lambda m: repl, h, count=count, flags=flags)
    if n != count:
        sys.exit(f"pattern not found: {pattern[:60]}")
    h = new

# Baked data -> neutral defaults (the real values arrive from /api/data).
sub(r"const AFF=\{aggiornato:.*?\n\]\};", "const AFF={aggiornato:0,programmi:[]};")
sub(r"let goal=\{checkedAt:.*?\};", "let goal={checkedAt:0,iscritti:0,follower:{yt:0,tt:0,ig:0},oreVisione:0,entrateMeseEur:0,entrateTotaliEur:0};")
sub(r"let tipDay=\{data:.*?\]\};", "let tipDay=null;")
sub(r"let sales=\{checkedAt:.*?\};", "let sales={checkedAt:0,ordini:0,incassoEur:0,visite:0,ordiniLista:[]};")
sub(r"let site=\{checkedAt:.*?giorni:\[\]\};", "let site={checkedAt:0,email:{},giorni:[]};")
sub(r"const VISITE0=\[.*?\];", "const VISITE0=[];")
sub(r"let prog=\{aggiornato:.*?\]\};(?=\nlet queue)", "let prog={aggiornato:0,eventi:[],ricorrenti:[]};")
sub(r'<div class="conta" id="conta">.*?</div></div>', '<div class="conta" id="conta"></div>')
h = h.replace('setStatus("Dati salvati (live non disponibile qui)",false)', 'setStatus("Aggiornata ogni ora",true)')

HEAD = """<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#0f1b4d">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="WealthMath">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="icon" href="/icon-192.png">
<meta name="robots" content="noindex,nofollow">
"""
h = h.replace('<meta name="viewport" content="width=device-width, initial-scale=1">',
              '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cure">'.replace("cure", "cover") + "\n" + HEAD, 1)

CSS = """
/* Versione su dash.mywealthmath.com */
.tip-day .tip-ap:not(.done){display:none}
.tip-day .tip-ap.done button{display:none}
@media(max-width:899px){body{padding-top:env(safe-area-inset-top)}main{padding-bottom:calc(92px + env(safe-area-inset-bottom))}.pnav{bottom:calc(8px + env(safe-area-inset-bottom))!important}}
</style>"""
h = h.replace("</style>", CSS, 1)

SHIM = r"""<script>
/* Al posto di window.claude: i dati arrivano da /api/data (Cloudflare Access + KV). Sola lettura. */
(()=>{let D={},subs=[],ready=false;
async function load(){try{const r=await fetch('/api/data',{cache:'no-store',credentials:'same-origin'});if(r.ok){D=await r.json();ready=true;subs.slice().forEach(f=>{try{f()}catch(e){console.warn(e)}})}}catch(e){}}
function on(f){subs.push(f);if(ready)setTimeout(f,0);return()=>{subs=subs.filter(x=>x!==f)}}
const ro=async()=>{throw new Error('sola lettura')};
function docRef(p){return{onSnapshot:cb=>on(()=>{const v=D[p];cb({exists:v!=null,id:p.split('/').pop(),data:()=>v})}),set:ro,update:ro,delete:ro,get:async()=>{const v=D[p];return{exists:v!=null,data:()=>v}}}}
function colRef(c){return{doc:id=>docRef(c+'/'+id),onSnapshot:cb=>on(()=>{const docs=Object.keys(D).filter(k=>k.startsWith(c+'/')&&k.indexOf('/',c.length+1)<0).map(k=>({id:k.slice(c.length+1),data:()=>D[k]}));cb({docs,metadata:{fromCache:false}})})}}
const db={collection:colRef,doc:docRef};
window.claude={use:async k=>k==='db'?db:null};
load();setInterval(load,120000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()});
})();
</script>
<script>
{
const ORG="""
assert h.count('<script>\n{\nconst ORG=') == 1, "main script start not found"
h = h.replace('<script>\n{\nconst ORG=', SHIM, 1)

out.mkdir(parents=True, exist_ok=True)
(out / "index.html").write_text(h, encoding="utf-8")
(out / "manifest.webmanifest").write_text("""{
  "name": "WealthMath Dashboard",
  "short_name": "WealthMath",
  "start_url": "/",
  "scope": "/",
  "display": "standalone",
  "background_color": "#f6f7fd",
  "theme_color": "#0f1b4d",
  "icons": [
    {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
    {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}
  ]
}
""", encoding="utf-8")
print("ok", len(h))
