#!/usr/bin/env python3
"""Sjekker at teksten blir mindre og står lenger inn for hvert nivå på en side.

Bruk:  python3 tools/sjekk-overskrifter.py [--lenker] <fil eller adresse> [flere …]
Filer som åpnes i Claude-appen (de som har «window.claude» i koden), måles slik appen viser dem: appen forstørrer all tekst, og tekst med
relativ størrelse (em, %, rem, inherit) forstørres en gang til oppå det den arver. Størrelser i px forstørres bare én gang.
--lenker skriver i tillegg ut lenkene på siden: «LENKE <adresse> | <teksten den står på>».
Kjøres på alle sider som er endret, før de legges ut. Avslutter med 1 når den finner feil.
Sidene åpnes i mobilbredde og stor bredde, med alle faner åpnet og alt utvidet.

Måler: grupper (overskrift mot alt inni), overskrifter inni en gruppe (mot det som følger),
innledningen øverst i en gruppe (minst like stor som overskriftene under og minst 1px større enn teksten) og kolonneoverskrifter (mot cellene i samme
kolonne). Alle linjene i en overskrift måles hver for seg. Nedtrekkslister måles bare mot innledningen. Knapper, andre felt, søketreff og grafer er ikke med.
Grupper inni grupper: undergruppens overskrift skal være mindre enn og stå lenger inn enn gruppens.
Tekst i en gruppe skal aldri stå lenger ut til venstre enn overskriften.
Fanger ikke: plassering ellers og linjebryting. Det må ses på bilder av siden.
Sider som henter dataene sine fra Claude (Jobbtavla), er tomme her og må måles med prøvedata.
"""
import functools, glob, http.server, os, sys, threading
from playwright.sync_api import sync_playwright

JS = r'''(app) => {
const UT = "button,.btn,.pill,.pills,.more,input,select,textarea,svg,mark,.sum,.grow,.addrow,.resetrow,.allrow,.controls,script,style,template";
const maalt = e => parseFloat(getComputedStyle(e).fontSize);
/* Claude-appen: et element med egen skriftstørrelse forstørres. Er størrelsen relativ, regnes den av den allerede forstørrede teksten rundt */
const K = 1.35, UA = "small,button,input,select,textarea,big,sub,sup,code,pre,h1,h2,h3,h4,h5,h6", regler = [], husk = new Map();
const samle = L => { for(const r of L){ if(r.media && !matchMedia(r.media.mediaText).matches) continue; if(r.selectorText && r.style.fontSize) regler.push(r.selectorText); if(r.cssRules && r.cssRules.length) samle(r.cssRules); } };
if(app) for(const s of document.styleSheets){ try{ samle(s.cssRules); }catch(e){} }
const treffer = (e, s) => { try{ return e.matches(s); }catch(x){ return false; } };
function iApp(e){
  if(husk.has(e)) return husk.get(e);
  const p = e.parentElement; let v;
  if(!p) v = maalt(e) * K;
  else if(!(e.style.fontSize || e.matches(UA) || regler.some(s => treffer(e, s)))) v = iApp(p);
  else { const s = maalt(e), ps = maalt(p), f = p.style.getPropertyValue("font-size"), i = p.style.getPropertyPriority("font-size");
    p.style.setProperty("font-size", ps * 2 + "px", "important"); const relativ = Math.abs(maalt(e) - s) > .01;
    if(f) p.style.setProperty("font-size", f, i); else p.style.removeProperty("font-size");
    v = (relativ ? iApp(p) * s / ps : s) * K; }
  husk.set(e, v); return v;
}
const px = e => app ? iApp(e) : maalt(e), fet = e => +getComputedStyle(e).fontWeight || 400;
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
/* Tekst som står øverst i en gruppe: minst like stor som overskriftene under, og synlig større enn vanlig tekst (1px) */
document.querySelectorAll(".sb,.sbody").forEach(b => { const f = [...b.children].find(e => synlig(e) && !e.matches(UT)); if(!f || !f.matches("p,ul,.lead,.fork") || !f.nextElementSibling) return;
  const s = Math.min(...alle(f).map(px)), D = []; for(let n = f.nextElementSibling; n; n = n.nextElementSibling) D.push(...alle(n));
  const e = D.find(e => e.closest(".sh,.bn,h2,h3,h4,h5,th,summary") ? px(e) > s + .05 : px(e) > s - (app ? .3 : .95));
  if(e) feil.set("Innledning «" + tekst(f) + "»", `${s.toFixed(1)}px – under står «${tekst(e)}» med ${px(e).toFixed(1)}px`);
  /* Nedtrekkslistene i gruppen skal verken være større eller fetere enn innledningen */
  const w = Math.max(...alle(f).map(fet)), v = [...b.querySelectorAll("select")].find(e => synlig(e) && (px(e) > s + .05 || fet(e) > w));
  if(v) feil.set("Innledning mot nedtrekksliste «" + tekst(f) + "»", `${s.toFixed(1)}px/${w} – under står en nedtrekksliste med ${px(v).toFixed(1)}px/${fet(v)}`); });
document.querySelectorAll("table").forEach(t => { const R = [...t.rows], h = R[0]; if(!h || !h.cells.length || ![...h.cells].every(c => c.tagName === "TH")) return;
  [...h.cells].forEach(th => { if(tekst(th)) mal(th, R.slice(1).filter(r => !r.closest("tfoot") && !r.matches(".tot,.sumrad")).map(r => r.cells[th.cellIndex]).filter(Boolean), "Kolonne"); }); });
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

def adresse(s):
    """En fil åpnes gjennom en liten lokal tjener, så siden får lest datafilene ved siden av."""
    if s.startswith("http"): return s
    mappe, fil = os.path.split(os.path.abspath(s))
    class Stille(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    t = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Stille, directory=mappe))
    threading.Thread(target=t.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{t.server_port}/{fil}"

def i_appen(s): return not s.startswith("http") and "window.claude" in open(s, encoding="utf8").read()

def main(sider, vis_lenker=False):
    funn = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome())
        for s in sider:
            adr, lenker, app = adresse(s), {}, i_appen(s)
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
                g.close()
            if vis_lenker:
                for a, navn in lenker.items(): print(f"  LENKE {a} | {navn}")
    return 1 if funn else 0

if __name__ == "__main__":
    sider = [a for a in sys.argv[1:] if a != "--lenker"]
    if not sider: sys.exit(__doc__)
    sys.exit(main(sider, "--lenker" in sys.argv))
