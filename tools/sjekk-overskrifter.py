#!/usr/bin/env python3
"""Sjekker at teksten blir mindre og står lenger inn for hvert nivå på en side.

Bruk:  python3 tools/sjekk-overskrifter.py [--lenker] [--bilde <fil>] <fil eller adresse> [flere …]
Filer som åpnes i Claude-appen (de som har «window.claude» i koden), vises og måles slik appen viser dem: appen forstørrer all tekst. Et element som
endrer skriften (fet, tallformat, em, inherit) uten å ha en størrelse i px eller rem, forstørres en gang til oppå det den arver. Det samme gjelder tekst med endret bokstavavstand, også når størrelsen er fast, og kulepunktene i lister.
--bilde <fil> lagrer et bilde av hele siden i mobilbredde, slik appen viser den.
--lenker skriver i tillegg ut lenkene på siden: «LENKE <adresse> | <teksten den står på>».
Kjøres når tekststørrelser, overskrifter eller oppsett er endret, eller noe nytt er lagt til, før siden legges ut. Avslutter med 1 når den finner feil.
Sidene åpnes i mobilbredde og stor bredde, med alle faner åpnet og alt utvidet.

Måler: søkemerket (ingen luft på sidene), grupper (overskrift mot alt inni), overskrifter inni en gruppe (mot det som følger),
innledningen øverst i en gruppe (større enn alle overskriftene under, minst like stor som navn på rammer og kolonner, og større enn teksten) og kolonneoverskrifter (mot cellene i samme
kolonne). Alle linjene i en overskrift måles hver for seg. Nedtrekkslister måles bare mot innledningen. Knapper, andre felt, søketreff og grafer er ikke med.
Grupper inni grupper: undergruppens overskrift skal være mindre enn og stå lenger inn enn gruppens.
Tekst i en gruppe skal aldri stå lenger ut til venstre enn overskriften.
Fanger ikke: plassering ellers og linjebryting. Det må ses på bilder av siden.
Sider som henter dataene sine fra Claude (Jobbtavla), er tomme her og må måles med prøvedata.
"""
import functools, glob, http.server, os, re, sys, threading
from playwright.sync_api import sync_playwright

JS = r'''(app) => {
const UT = "button,.btn,.pill,.pills,.more,input,select,textarea,svg,mark,.sum,.grow,.addrow,.resetrow,.allrow,.controls,script,style,template";
const px = e => parseFloat(getComputedStyle(e).fontSize), fet = e => +getComputedStyle(e).fontWeight || 400;
const synlig = e => e.getClientRects().length > 0;
const egen = e => [...e.childNodes].some(n => n.nodeType === 3 && n.nodeValue.trim());
const tekst = e => e.textContent.replace(/\s+/g, " ").trim().slice(0, 45);
const alle = r => [r, ...r.querySelectorAll("*")].filter(e => egen(e) && synlig(e) && !e.closest(UT));
const feil = new Map();
function mal(hode, deler, slag){
  if(!hode || !synlig(hode)) return;
  /* Hver linje i overskriften må være stor nok, ikke bare den største. Antallet, det som står i parentes, og rene symboler er unntatt */
  const H = alle(hode).filter(e => !/^(\(.*\)|\d+)$/.test(tekst(e)) && /[\p{L}\p{N}#]/u.test(tekst(e))); if(!H.length) return;
  const s = Math.min(...H.map(px)), w = Math.max(...H.map(fet));
  for(const d of deler) for(const e of alle(d)){
    const stor = px(e) > s + .05, feit = fet(e) > w;
    if(stor || feit){ const k = slag + " «" + tekst(hode) + "»"; if(!feil.has(k)) feil.set(k, `${s.toFixed(1)}px/${w} – under står «${tekst(e)}» med ${px(e).toFixed(1)}px/${fet(e)}`); }
  }
}
document.querySelectorAll(".sec").forEach(s => { const h = s.querySelector(":scope > .sh"), b = s.querySelector(":scope > .sb"); if(h && b) mal(h, [b], "Gruppe"); });
document.querySelectorAll("section.fold").forEach(s => { const h = s.querySelector(":scope > h2"), b = s.querySelector(":scope > .sbody"); if(h && b) mal(h, [b], "Gruppe"); });
document.querySelectorAll("details").forEach(d => { const h = d.querySelector(":scope > summary"); if(h) mal(h, [...d.children].filter(x => x !== h), "Gruppe"); });
document.querySelectorAll("h3:not(.sh),h4,h5,.bn").forEach(h => { if(h.closest(UT + ",summary,.sh")) return;
  const D = []; let n = h.nextElementSibling; while(n && !/^H[1-5]$/.test(n.tagName) && !n.matches(".sec,details,.bn")){ D.push(n); n = n.nextElementSibling; } mal(h, D, "Overskrift"); });
/* Tekst som står øverst i en gruppe: større enn alle overskriftene under, minst like stor som navn på rammer og kolonner, og større enn vanlig tekst */
document.querySelectorAll(".sb,.sbody").forEach(b => { const f = [...b.children].find(e => synlig(e) && !e.matches(UT)); if(!f || !f.matches("p,ul,.lead,.fork") || !f.nextElementSibling) return;
  const s = Math.min(...alle(f).map(px)), D = []; for(let n = f.nextElementSibling; n; n = n.nextElementSibling) D.push(...alle(n));
  const e = D.find(e => e.closest(".sh,summary,.bn,h2,h3,h4,h5,th") ? px(e) > (e.closest(".sh,summary,h2,h3") ? s - .05 : s + .05) : px(e) > s - (app ? .3 : .95));
  if(e) feil.set("Innledning «" + tekst(f) + "»", `${s.toFixed(1)}px – under står «${tekst(e)}» med ${px(e).toFixed(1)}px`);
  /* Nedtrekkslistene i gruppen skal verken være større eller fetere enn innledningen */
  const w = Math.max(...alle(f).map(fet)), v = [...b.querySelectorAll("select")].find(e => synlig(e) && (px(e) > s + .05 || fet(e) > w));
  if(v) feil.set("Innledning mot nedtrekksliste «" + tekst(f) + "»", `${s.toFixed(1)}px/${w} – under står en nedtrekksliste med ${px(v).toFixed(1)}px/${fet(v)}`); });
document.querySelectorAll("table").forEach(t => { const R = [...t.rows], h = R[0]; if(!h || !h.cells.length || ![...h.cells].every(c => c.tagName === "TH")) return;
  [...h.cells].forEach(th => { if(tekst(th)) mal(th, R.slice(1).filter(r => !r.closest("tfoot") && !r.matches(".tot,.sumrad")).map(r => r.cells[th.cellIndex]).filter(Boolean), "Kolonne"); }); });
/* Søkemerket: bare så bredt som treffet */
{ const m = document.createElement("mark"); m.className = "q"; m.textContent = "x"; document.body.append(m); const c = getComputedStyle(m);
  if([c.paddingLeft, c.paddingRight, c.marginLeft, c.marginRight].some(v => parseFloat(v))) feil.set("Søkemerket", `har luft på sidene (padding ${c.paddingLeft}, margin ${c.marginLeft}) – skal være 0`); m.remove(); }
const GR = ".sec,section.fold,details", hodet = g => g.querySelector(":scope > .sh,:scope > h2,:scope > summary");
const venstre = e => { const n = [...e.childNodes].find(n => n.nodeType === 3 && n.nodeValue.trim()), o = document.createRange(); o.selectNodeContents(n); return Math.min(...[...o.getClientRects()].map(x => x.left)); };
const kant = r => { const A = alle(r).filter(e => getComputedStyle(e).textAlign.match(/^(start|left)$/)); return A.length ? Math.min(...A.map(venstre)) : null; };
document.querySelectorAll(GR).forEach(g => {
  const h = hodet(g); if(!h || !synlig(h) || !alle(h).length) return;
  const x = venstre(alle(h)[0]), s = px(alle(h)[0]), over = g.parentElement.closest(GR), oh = over && hodet(over), navn = "«" + tekst(h) + "»";
  if(oh && synlig(oh) && alle(oh).length){ const o = alle(oh)[0];
    if(venstre(o) > x - 1) feil.set("Innrykk " + navn, `står ikke lenger inn enn «${tekst(oh)}» (${x.toFixed(0)} mot ${venstre(o).toFixed(0)}px)`);
    if(px(o) < s + .05) feil.set("Nivå " + navn, `er ikke mindre enn «${tekst(oh)}» (${s}px mot ${px(o)}px)`); }
  [...g.children].filter(c => c !== h).forEach(c => { const k = kant(c); if(k !== null && k < x - 1) feil.set("Innrykk under " + navn, `teksten står lenger ut enn overskriften (${k.toFixed(0)} mot ${x.toFixed(0)}px)`); });
});
/* Tabeller og tekst som går utenfor siden til høyre */
const bred = document.documentElement.clientWidth;
document.querySelectorAll(".sb table,.sbody table,.chart").forEach(t => { if(!synlig(t)) return; const h = t.getBoundingClientRect().right; let p = t.parentElement; while(p && !/auto|scroll/.test(getComputedStyle(p).overflowX)) p = p.parentElement;
  if(!p && h > bred + 1) feil.set("Bredde «" + tekst(t) + "»", `går ${(h - bred).toFixed(0)}px utenfor siden`); });
/* Antallet i parentes skal ikke være større enn overskriften det står i */
document.querySelectorAll(".sh small,summary small").forEach(e => { if(synlig(e) && tekst(e) && px(e) > px(e.parentElement) + .05) feil.set("Antall «" + tekst(e.parentElement) + "»", `${px(e).toFixed(1)}px mot ${px(e.parentElement).toFixed(1)}px i overskriften`); });
return {lenker: [...document.querySelectorAll("a[href]")].filter(a => /^https?:/.test(a.href)).map(a => [a.href, tekst(a) || a.title || a.getAttribute("aria-label") || ""]), tabeller: document.querySelectorAll("table").length, grupper: document.querySelectorAll(".sec,details,section.fold").length, feil: [...feil]};
}'''

def chrome():
    f = glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome") + [p for p in ("/usr/bin/google-chrome", "/usr/bin/chromium") if os.path.exists(p)]
    return f[0] if f else None

def apne_alt(g):
    for _ in range(3):
        b = g.locator("button:visible", has_text="Åpne alle")
        if not b.count(): break
        try: b.first.click(timeout=1500)
        except Exception: break
        g.wait_for_timeout(400)
    g.evaluate('document.querySelectorAll("details").forEach(d => d.open = true)')
    g.wait_for_timeout(300)

K = 1.35
def som_appen(html):
    """Skriver om stilreglene slik at en vanlig nettleser viser siden som Claude-appen."""
    egne = []
    def regel(m):
        velger, d = m.group(1), m.group(2)
        if velger.strip().startswith(("@", "from", "to")) or "font" not in d and "--t:" not in d: return m.group(0)
        def str_(x):
            n, e = float(x.group(2)), x.group(3)
            return f"{x.group(1)}{n * K:.4f}{e}"
        ny = re.sub(r"((?:font-size|--t): *)([0-9.]+)(px|rem|em|%)", str_, d)
        ny = re.sub(r"((?:^|;)\s*font: *[^;]*?)([0-9.]+)(px|rem|em)", str_, ny)
        ny = re.sub(r"font-size: *inherit", f"font-size:{K}em", ny)
        if re.search(r"(^|;)\s*letter-spacing: *(?!0[;}]|0$|normal)", d):   # endret bokstavavstand gir en forstørring til, også når størrelsen er fast
            ny = re.sub(r"(font-size: *)([0-9.]+)(px|rem|em)", str_, ny) if "font-size" in ny else re.sub(r"((?:^|;)\s*font: *[^;]*?)([0-9.]+)(px|rem|em)", str_, ny) if re.search(r"(^|;)\s*font:", ny) else ny + f";font-size:{K}em"
        ut = f"{velger}{{{ny}}}"
        if "font-size" not in d and re.search(r"(^|;)\s*font(-weight|-style|-variant-numeric|-family)?:", d) and "body" not in velger:
            if "::" not in velger: egne.append(f":where({velger.strip()}){{font-size:{K}em}}")
        return ut
    def stil(m):
        grunn = "" if stil.forst else f":where(b,strong,.sh .ht){{font-size:{K}em}}:where(small){{font-size:{K * .8333:.3f}em}}li::marker{{font-size:{K}em}}"
        stil.forst = True; egne.clear()
        css = re.sub(r"/\*.*?\*/", "", m.group(2), flags=re.S)
        css = re.sub(r"([^{}]+)\{([^{}]*)\}", regel, css)
        return m.group(1) + grunn + "".join(egne) + css + m.group(3)
    stil.forst = False
    # «<style» kan også stå som tekst i et skript; skriptene skal være urørt
    html = "".join(d if d.startswith("<script") else re.sub(r"(<style[^>]*>)(.*?)(</style>)", stil, d, flags=re.S) for d in re.split(r"(<script\b.*?</script>)", html, flags=re.S))
    js = """<script>(() => { const K = %s, gang = v => String(v).replace(/^([0-9.]+)px$/, (m, n) => n * K + "px"), D = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "style");
      Object.defineProperty(HTMLElement.prototype, "style", {configurable:true, set(v){ D.set.call(this, v); }, get(){ return new Proxy(D.get.call(this), {
        set(t, n, v){ t[n] = n === "fontSize" ? gang(v) : n === "cssText" ? v.replace(/font-size:([0-9.]+)px/, (m, x) => `font-size:${x * K}px`) : v; return true; },
        get(t, n){ if(n === "setProperty") return (x, v, i) => t.setProperty(x, x === "--t" ? gang(v) : v, i || ""); const v = t[n]; return typeof v === "function" ? v.bind(t) : n === "fontSize" ? v.replace(/^([0-9.]+)px$/, (m, x) => x / K + "px") : v; }}); }}); })()</script>""" % K
    return re.sub(r"(<head[^>]*>|<meta charset[^>]*>|^)", lambda m: m.group(1) + js, html, count=1)

def adresse(s, app=False):
    """En fil åpnes gjennom en liten lokal tjener, så siden får lest datafilene ved siden av."""
    if s.startswith("http"): return s
    mappe, fil = os.path.split(os.path.abspath(s))
    class Stille(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if not app or self.path.strip("/") != fil: return super().do_GET()
            ut = som_appen(open(s, encoding="utf8").read()).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(ut)
    t = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Stille, directory=mappe))
    threading.Thread(target=t.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{t.server_port}/{fil}"

def i_appen(s): return not s.startswith("http") and "window.claude" in open(s, encoding="utf8").read()

def main(sider, vis_lenker=False, bilde=None):
    funn = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome())
        for s in sider:
            app = i_appen(s); adr, lenker = adresse(s, app), {}
            for bredde in (402, 1000):
                g = b.new_page(viewport={"width": bredde, "height": 900}); g.goto(adr); g.wait_for_timeout(1500)
                r = {"grupper": 0, "tabeller": 0, "feil": []}
                faner = g.locator('[role="tab"]:visible').count()
                for i in range(max(1, faner)):
                    if faner: g.locator('[role="tab"]:visible').nth(i).click(); g.wait_for_timeout(300)
                    apne_alt(g); d = g.evaluate(JS, app)
                    for a, navn in d["lenker"]:
                        if not a.startswith("http://127.0.0.1"): lenker.setdefault(a, navn)
                    r["grupper"] += d["grupper"]; r["tabeller"] += d["tabeller"]; r["feil"] += [x for x in d["feil"] if x not in r["feil"]]
                funn += len(r["feil"])
                print(f"{s} ({bredde}px): {r['grupper']} grupper, {r['tabeller']} tabeller, {len(r['feil'])} feil")
                for k, v in r["feil"]: print(f"  {k}: {v}")
                if not r["grupper"] and not r["tabeller"]: print("  OBS: fant ingenting å måle på denne siden")
                if bilde and bredde == 402: g.screenshot(path=bilde, full_page=True)
                g.close()
            if vis_lenker:
                for a, navn in lenker.items(): print(f"  LENKE {a} | {navn}")
    return 1 if funn else 0

if __name__ == "__main__":
    arg, bilde = sys.argv[1:], None
    if "--bilde" in arg: i = arg.index("--bilde"); bilde = arg[i + 1]; del arg[i:i + 2]
    sider = [a for a in arg if a != "--lenker"]
    if not sider: sys.exit(__doc__)
    sys.exit(main(sider, "--lenker" in arg, bilde))
