#!/usr/bin/env python3
"""Sjekker at ingenting på en side er større eller fetere enn overskriften over.

Bruk:  python3 tools/sjekk-overskrifter.py <fil eller adresse> [flere …]
Kjøres på alle sider som er endret, før de legges ut. Avslutter med 1 når den finner feil.
Sidene åpnes i mobilbredde og stor bredde, med alle faner åpnet og alt utvidet.

Måler: grupper (overskrift mot alt inni), overskrifter inni en gruppe (mot det som følger) og
kolonneoverskrifter (mot cellene i samme kolonne). Knapper, felt, søketreff og grafer er ikke med.
Fanger ikke: plassering, innrykk og linjebryting. Det må ses på bilder av siden.
Sider som henter dataene sine fra Claude (Jobbtavla), er tomme her og må måles med prøvedata.
"""
import glob, os, sys
from playwright.sync_api import sync_playwright

JS = r'''() => {
const UT = "button,.btn,.pill,.pills,.more,input,select,textarea,svg,mark,.sum,.grow,.addrow,.resetrow,.allrow,.controls,script,style,template";
const px = e => parseFloat(getComputedStyle(e).fontSize), fet = e => +getComputedStyle(e).fontWeight || 400;
const synlig = e => e.getClientRects().length > 0;
const egen = e => [...e.childNodes].some(n => n.nodeType === 3 && n.nodeValue.trim());
const tekst = e => e.textContent.replace(/\s+/g, " ").trim().slice(0, 45);
const alle = r => [r, ...r.querySelectorAll("*")].filter(e => egen(e) && synlig(e) && !e.closest(UT));
const feil = new Map();
function mal(hode, deler, slag){
  if(!hode || !synlig(hode)) return;
  const H = alle(hode); if(!H.length) return;
  const s = Math.max(...H.map(px)), w = Math.max(...H.map(fet));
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
document.querySelectorAll("table").forEach(t => { const R = [...t.rows], h = R[0]; if(!h || !h.cells.length || ![...h.cells].every(c => c.tagName === "TH")) return;
  [...h.cells].forEach(th => { if(tekst(th)) mal(th, R.slice(1).filter(r => !r.closest("tfoot") && !r.matches(".tot,.sumrad")).map(r => r.cells[th.cellIndex]).filter(Boolean), "Kolonne"); }); });
return {tabeller: document.querySelectorAll("table").length, grupper: document.querySelectorAll(".sec,details,section.fold").length, feil: [...feil]};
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

def main(sider):
    funn = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome())
        for s in sider:
            adr = s if s.startswith("http") else "file://" + os.path.abspath(s)
            for bredde in (402, 1000):
                g = b.new_page(viewport={"width": bredde, "height": 900}); g.goto(adr); g.wait_for_timeout(1500)
                r = {"grupper": 0, "tabeller": 0, "feil": []}
                faner = g.locator('[role="tab"]:visible').count()
                for i in range(max(1, faner)):
                    if faner: g.locator('[role="tab"]:visible').nth(i).click(); g.wait_for_timeout(300)
                    apne_alt(g); d = g.evaluate(JS)
                    r["grupper"] += d["grupper"]; r["tabeller"] += d["tabeller"]; r["feil"] += [x for x in d["feil"] if x not in r["feil"]]
                funn += len(r["feil"])
                print(f"{s} ({bredde}px): {r['grupper']} grupper, {r['tabeller']} tabeller, {len(r['feil'])} feil")
                for k, v in r["feil"]: print(f"  {k}: {v}")
                if not r["grupper"] and not r["tabeller"]: print("  OBS: fant ingenting å måle på denne siden")
                g.close()
    return 1 if funn else 0

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
