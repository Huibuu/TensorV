# testart: ccx
"""Netz des Exact-Modus (UA2, Doku 51 § 6.1–6.3): Grundfeinheit, erweiterte Einstellungen, Kontaktnetz, Netz merken.
Aufruf: venv/Scripts/python.exe tests/test_netz_praezise.py [--ohne-gmsh]

Prüft:
 1. Grundfeinheit: „Mittel“ = Standard der Steuerung (bisherige Netze), Grob gröber und Fein feiner in jedem
    Geometrieterm, h_max = Diagonale/Teiler, erweiterte Einstellungen haben Vorrang, Fehler bei unbekannter Feinheit.
 2. Größenfeld Platte mit Loch auf Block (wie test_praezise 13): Voranschlag Grob ≤ ½ Mittel, Fein ≥ 1,5 × Mittel.
 3. Verfeinerung an gewählten Flächen: h an der Fläche, Wachstum nach außen, Ursache „Vorgabe von Hand“, fehlende Fläche.
 4. Kontaktflächen: h_k = h_max/Teiler je Feinheit, „aus“, „von Hand“.
 5. Prüfsumme: gleich bei gleicher Eingabe und bei anderer Last/Reibung; verschieden bei anderer Geometrie, Steuerung,
    Kontaktart (Verbund), Voxelergebnis. Merkspeicher hält die letzten 2.
 6. Dialog „Erweiterte Einstellungen“ und Knopf in den Exact-Einstellungen: Werte hin und zurück, Zusammenfassung,
    Regler ohne Rapid-Ergebnis gesperrt, Schätzungstext mit Obergrenze.
 7. Mit Gmsh (Rechensperre!): Netz merken – zweites Vernetzen ohne Gmsh, gleiches Netz; Kontaktnetz P16 automatisch:
    Nebenseite feiner als Hauptseite, bisher (aus) gleich grob. Mit CalculiX: rechne_gesteuert zweimal (Kragbalken T02) –
    zweite Rechnung ohne Vernetzen, gleiches Ergebnis.
"""
import os
import sys
# TR3 (Entscheid): Geschwindigkeitsprüfungen laufen nur auf dem eigenen Rechner; auf GitHub gilt nur „läuft und rechnet richtig“
AUF_GITHUB = os.environ.get("GITHUB_ACTIONS") == "true"
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import testhelfer  # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np

from src.praezise import auftrag as A
from src.praezise import netzsteuerung as NS

CASES = os.path.join(ROOT, "validation", "cases")
GMSH = "--ohne-gmsh" not in sys.argv
ERGEBNIS = []


def check(name, cond, info=""):
    ERGEBNIS.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'} {name} | {info}", flush=True)


# ---------------------------------------------------------------------------------------------------------------------
print("=== 1) Grundfeinheit ===")
st0 = NS.Steuerung()
geo = ("elemente_dicke", "elemente_dicke_membran", "elemente_kreis", "kontakt_elemente", "kontakt_teiler")
mittel = NS.steuerung_aus(NS.feinheit_werte("Mittel"))
grob, fein = NS.steuerung_aus(NS.feinheit_werte("Grob")), NS.steuerung_aus(NS.feinheit_werte("Fein"))
check("Mittel = Standard der Steuerung (Geometrieterme, Innenkante), Krümmung 12 = Netzvorgaben",
      all(getattr(mittel, k) == getattr(st0, k) for k in geo) and mittel.faktor_innenkante == st0.faktor_innenkante
      and mittel.kruemmung == A.Netzvorgaben().kruemmung, {k: getattr(mittel, k) for k in geo})
check("Grob gröber, Fein feiner in jedem Geometrieterm",
      all(getattr(grob, k) < getattr(mittel, k) < getattr(fein, k) for k in geo + ("kruemmung",))
      and grob.faktor_innenkante > mittel.faktor_innenkante > fein.faktor_innenkante)
w = NS.feinheit_werte("Grob", 2, 100.0, fhg_max=200_000, h_max=3.0, elemente_dicke=None)
check("h_max = Diagonale/Teiler (Grob /10), erweiterte Werte haben Vorrang, None zählt nicht, Stufe übernommen",
      NS.feinheit_werte("Fein", 3, 100.0)["h_max"] == 2.5 and w["h_max"] == 3.0 and w["elemente_dicke"] == 1.0
      and w["fhg_max"] == 200_000 and NS.steuerung_aus(w).fehlerziel == NS.STUFEN[2]["fehlerziel"], w)
try:
    NS.feinheit_werte("Extrafein")
    ok = False
except ValueError:
    ok = True
check("unbekannte Grundfeinheit → ValueError", ok)
check("steuerung_aus({'feinheit': 'Grob', 'elemente_kreis': 30}): Feinheit, einzelne Werte überschreiben",
      NS.steuerung_aus({"feinheit": "Grob", "elemente_kreis": 30}).elemente_kreis == 30
      and NS.steuerung_aus({"feinheit": "Grob"}).elemente_dicke == 1.0)

# ---------------------------------------------------------------------------------------------------------------------
print("\n=== 2) Größenfeld je Grundfeinheit ===")
from build123d import Align as Al, Box as Bx, Cylinder as Cy, Pos as Po
teil = Bx(40, 40, 1, align=(Al.MIN, Al.MIN, Al.MIN)) + Bx(10, 10, 10, align=(Al.MIN, Al.MIN, Al.MIN)) \
    - Po(25, 25, 0.5) * Cy(2.0, 4)
diag = float(np.linalg.norm(np.subtract(*reversed(NS.huellquader([teil])))))
fhg = {}
for f in ("Grob", "Mittel", "Fein"):
    fd = NS.groessenfeld(A.Auftrag(name="geo"), [teil],
                         steuerung=NS.steuerung_aus(NS.feinheit_werte(f, 3, diag, fhg_max=10_000_000)))
    fhg[f] = fd.info["fhg_schaetzung"]
check("Voranschlag Grob ≤ ½ Mittel, Fein ≥ 1,5 × Mittel (vorher Grob ≈ Mittel, weil die Wand bestimmt)",
      fhg["Grob"] <= 0.5 * fhg["Mittel"] and fhg["Fein"] >= 1.5 * fhg["Mittel"], {k: round(v) for k, v in fhg.items()})

# ---------------------------------------------------------------------------------------------------------------------
print("\n=== 3) Verfeinerung an gewählten Flächen ===")
from src.praezise.geometrie import face_hash
oben = max(teil.faces(), key=lambda f: f.center().Z)                # Deckfläche des Blocks z = 10
vg = [{"hashes": [face_hash(oben), "gibt_es_nicht"], "h": 0.4, "wachstum": 1.2}]
fd = NS.groessenfeld(A.Auftrag(name="geo"), [teil], steuerung=NS.Steuerung(h_max=4.0, flaechen=vg))
h_an = float(fd.werte_an([[5.0, 5.0, 10.0]])[0])
h_3 = float(fd.werte_an([[5.0, 5.0, 7.0]])[0])
code = int(fd.ursache[tuple(np.round((np.array([5.0, 5.0, 10.0]) - fd.ursprung) / fd.schritt).astype(int))])
k = fd.info["flaechen_vorgaben"][0]
check("Fläche: h ≈ 0,4 an der Fläche, 3 mm tiefer ≤ 0,4 + 0,2·3 (Kegel), Ursache 12, 1 gefunden / 1 fehlt",
      h_an <= 0.4 * 1.15 and h_3 <= 0.4 + 0.2 * 3.0 + 0.1 and code == 12 and k["flaechen"] == 1 and k["fehlen"] == 1,
      f"h {h_an:.3f} / {h_3:.3f}, Ursache {code}, {k}")
fd0 = NS.groessenfeld(A.Auftrag(name="geo"), [teil], steuerung=NS.Steuerung(h_max=4.0))
check("ohne Vorgabe dort gröber (Block, Übergang)", float(fd0.werte_an([[5.0, 5.0, 10.0]])[0]) > 2 * h_an,
      f"{float(fd0.werte_an([[5.0, 5.0, 10.0]])[0]):.3f}")

# ---------------------------------------------------------------------------------------------------------------------
print("\n=== 4) Kontaktflächen ===")
from src.praezise.geometrie import auftrag_aus_projektdatei
p16 = os.path.join(CASES, "P16_Rutschgrenze_Gleiten.json")


def kontakt_info(**st_):
    a_, s_ = auftrag_aus_projektdatei(p16)
    d_ = float(np.linalg.norm(np.subtract(*reversed(NS.huellquader(s_)))))
    return NS.groessenfeld(a_, s_, steuerung=NS.steuerung_aus(NS.feinheit_werte("Mittel", 3, d_, **st_))).info["kontakt"]


ki = kontakt_info()
p_ = next(iter(ki["paare"].values()), {})
check("ohne Kontakt keine Kontaktgrößen", fd0.info["kontakt"]["paare"] == {} and fd0.info["kontakt"]["h_k"] is None)
gg_ = "a" if p_.get("neben") == "b" else "b"
check("P16 automatisch (Mittel): Nebenseite = örtliche Größe/3, Hauptseite min(2·h, örtlich), zugewandte Flächen "
      "(je 1 von 5 Kandidaten)", len(ki["paare"]) == 1 and p_["wahl"] == "zugewandt"
      and abs(p_["h_neben"] - p_["h_ort_" + p_["neben"]] / 3.0) < 1e-9
      and abs(p_["h_haupt"] - min(2.0 * p_["h_neben"], p_["h_ort_" + gg_])) < 1e-9
      and len(p_["fl_a"]) == 1 and len(p_["fl_b"]) == 1, p_)
a_h, s_h = auftrag_aus_projektdatei(p16)
kp_ = next(k_ for k_ in a_h.kontakte if k_.art != "bonded")
kp_.flaechen_a, kp_.flaechen_b = list(p_["fl_a"]) + [0], list(p_["fl_b"])
d_h = float(np.linalg.norm(np.subtract(*reversed(NS.huellquader(s_h)))))
kv_ = next(iter(NS.groessenfeld(a_h, s_h, steuerung=NS.steuerung_aus(NS.feinheit_werte("Mittel", 3, d_h))
                                ).info["kontakt"]["paare"].values()))
check("Kontaktflächen von Hand (flaechen_a/b vor dem Vernetzen, UA6) haben Vorrang vor der Automatik",
      kv_["wahl"] == "von Hand" and kv_["fl_a"] == sorted(list(p_["fl_a"]) + [0]), kv_)
ka, kh = kontakt_info(kontakt_teiler=0), kontakt_info(kontakt_h=0.25)
check("Kontaktflächen aus → keine Paare; von Hand 0,25 mm auf der Nebenseite",
      ka["paare"] == {} and kh["von_hand"] and next(iter(kh["paare"].values()))["h_neben"] == 0.25, kh)

# ---------------------------------------------------------------------------------------------------------------------
print("\n=== 5) Prüfsumme und Merkspeicher ===")
from src.praezise.geometrie import auftrag_aus_projektdatei
pfad = os.path.join(CASES, "P16_Rutschgrenze_Gleiten.json")
a1, s1 = auftrag_aus_projektdatei(pfad)
st = NS.steuerung_aus(NS.feinheit_werte("Mittel", 3, 100.0))
p1 = NS.pruefsumme_netz(a1, s1, steuerung=st)
a2, s2 = auftrag_aus_projektdatei(pfad)
for lf in a2.lastfaelle:
    lf.name = lf.name + " geändert"
for b in a2.bauteile:
    b.werkstoff.E = 1.0
reib = [k for k in a2.kontakte if k.art != "bonded"]
for k_ in reib:
    k_.mu = 0.77
check("gleich bei gleicher Eingabe, anderen Lastfällen, Werkstoffen, Reibwerten",
      NS.pruefsumme_netz(a2, s2, steuerung=st) == p1 and len(reib) > 0)
st2 = NS.steuerung_aus(NS.feinheit_werte("Grob", 3, 100.0))
a3, s3 = auftrag_aus_projektdatei(pfad)
a3.kontakte[[i for i, k_ in enumerate(a3.kontakte) if k_.art != "bonded"][0]].art = "bonded"
a4, s4 = auftrag_aus_projektdatei(pfad)
s4 = [Po(0.5, 0, 0) * s4[0]] + list(s4[1:])
vox = NS.VoxelDaten(punkte=np.zeros((2, 3)), rahmen=np.zeros((2, 3)), spannung=np.zeros((2, 6)), vm=np.zeros(2))
check("verschieden bei anderer Steuerung, Kontaktart (Verbund), Geometrie, mit Voxelergebnis",
      len({p1, NS.pruefsumme_netz(a1, s1, steuerung=st2), NS.pruefsumme_netz(a3, s3, steuerung=st),
           NS.pruefsumme_netz(a4, s4, steuerung=st), NS.pruefsumme_netz(a1, s1, voxel=vox, steuerung=st)}) == 5)
NS.netz_speicher_leeren()
for i in range(3):
    NS.netz_merken(NS.NetzVorrat(pruefsumme=str(i), netz=None, info={}))
check("Merkspeicher hält die letzten 2", NS.netz_gemerkt("0") is None and NS.netz_gemerkt("2") is not None
      and NS.netz_gemerkt("1") is not None)
NS.netz_speicher_leeren()

# ---------------------------------------------------------------------------------------------------------------------
print("\n=== 6) Dialoge ===")
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from src.ui import netz_einstellungen as NE
from src.ui import praezise_fenster as PF
erw = {"h_max": 2.0, "h_min": 0.1, "elemente_dicke": 3.0, "elemente_dicke_membran": 1.5, "kruemmung": 24.0,
       "elemente_kreis": 48.0, "wachstum": 1.3, "kontakt_h": 0.2, "flaechen": [{"hashes": ["x", "y"], "h": 0.3,
                                                                                 "wachstum": 1.2}]}
d = NE.NetzEinstellungen(None, erw, auswahl=[("z", "z")])
check("Erweitert: Werte hin und zurück", d.werte() == erw, d.werte())
d._flaechen_dazu()
d.kontakt.setCurrentText("aus")
w = d.werte()
check("Gewählte Fläche hinzufügen, Kontakt aus → kontakt_teiler 0", len(w["flaechen"]) == 2
      and w["flaechen"][1]["hashes"] == ["z"] and w.get("kontakt_teiler") == 0 and "kontakt_h" not in w, w)
d.setzen({})
check("„Alles automatisch“ → leeres dict; Zusammenfassung", d.werte() == {}
      and NE.zusammenfassung({}).startswith("alles automatisch") and "2 Flächenverfeinerung" in NE.zusammenfassung(w),
      NE.zusammenfassung(w))
pe = PF.PraeziseEinstellungen(None, {"feinheit": "Grob", "aus_voxel": True, "netz_erweitert": erw}, False, "",
                              lambda w_: ("", False))
pe2 = PF.PraeziseEinstellungen(None, {"aus_voxel": True}, True, "", lambda w_: ("", False))
check("Exact-Einstellungen: netz_erweitert in werte(), Knopf da, Regler ohne Rapid-Ergebnis gesperrt, mit frei",
      pe.werte()["netz_erweitert"] == erw and pe.erweitert_btn.text().startswith("Erweiterte")
      and not pe.stufe.isEnabled() and pe2.stufe.isEnabled() and "Rapid-Ergebnis" in pe.stufe_text.text())
fk = NS.Groessenfeld(ursprung=np.zeros(3), schritt=1.0, h=np.ones((2, 2, 2), np.float32), ursache=np.zeros((2, 2, 2), np.int8),
                     info={"fhg_schaetzung": 500_000, "fhg_schaetzung_roh": 900_000})
t, warn = NE.schaetzung_text(fk, 500_000)
t2, warn2 = NE.schaetzung_text(NS.Groessenfeld(ursprung=np.zeros(3), schritt=1.0, h=np.ones((2, 2, 2)),
                                               ursache=np.zeros((2, 2, 2), np.int8),
                                               info={"fhg_schaetzung": 54_000, "fhg_schaetzung_roh": 54_000}), 500_000)
check("Schätzung: Elemente ≈ FHG/5,4; Obergrenze erreicht → Warnung mit Zahl ohne Obergrenze",
      warn and "900 000" in t and not warn2 and "10 000 Elemente" in t2, f"{t} | {t2}")

# ---------------------------------------------------------------------------------------------------------------------
if GMSH:
    print("\n=== 7) Mit Gmsh/CalculiX (Rechensperre!) ===")
    from src.praezise import ccx_lauf as C
    NS.netz_speicher_leeren()
    a, s = auftrag_aus_projektdatei(pfad)
    werte = NS.feinheit_werte("Mittel", 3, 100.0, fhg_max=500_000)
    t0 = time.perf_counter()
    v1 = NS.vernetze_gesteuert(a, s, steuerung=werte)
    t1 = time.perf_counter() - t0
    a, s = auftrag_aus_projektdatei(pfad)
    t0 = time.perf_counter()
    v2 = NS.vernetze_gesteuert(a, s, steuerung=werte)
    t2 = time.perf_counter() - t0
    check("Netz merken: zweites Vernetzen ohne Gmsh (wiederverwendet), dasselbe Netz, < 1 s",
          not v1.info["wiederverwendet"] and v2.info["wiederverwendet"] and v2.netz is v1.netz and (t2 < 1.0 or AUF_GITHUB)
          and NS.netz_gemerkt(v1.pruefsumme).info["wiederverwendet"] is False,
          f"{t1:.1f} s → {t2:.2f} s, {v1.info['guete']['fhg']} FHG")

    def seiten(v):
        out = {}
        for kd in v.info.get("kontakte") or []:
            for seite in ("a", "b"):
                tri = np.vstack([v.netz.flaechen_tri[n] for n in kd[seite] if n in v.netz.flaechen_tri])
                P = v.netz.knoten[tri[:, :3]]
                out[(kd["index"], seite, kd.get("neben_netz"))] = float(np.mean(
                    [np.linalg.norm(P[:, i] - P[:, (i + 1) % 3], axis=1).mean() for i in range(3)]))
        return out
    sa = seiten(v1)
    a, s = auftrag_aus_projektdatei(pfad)
    sb = seiten(NS.vernetze_gesteuert(a, s, steuerung=dict(werte, kontakt_teiler=0), merken=False))
    neben = [h for (i, se, nb), h in sa.items() if nb == se]
    haupt = [h for (i, se, nb), h in sa.items() if nb and nb != se]
    check("Kontaktnetz automatisch (P16): Nebenseite feiner als Hauptseite und feiner als bisher (ohne Verfeinerung)",
          neben and haupt and max(neben) < min(haupt) and max(neben) < min(sb.values()),
          f"neben {[round(x, 2) for x in neben]}, haupt {[round(x, 2) for x in haupt]}, bisher "
          f"{[round(x, 2) for x in sb.values()]} mm")
    if C.finde_ccx() if hasattr(C, "finde_ccx") else False:
        NS.netz_speicher_leeren()
        pk = os.path.join(CASES, "T02_Kragbalken_KraftVektor.json")
        if os.path.isfile(pk):
            erg = []
            for _ in range(2):
                a, s = auftrag_aus_projektdatei(pk)
                t0 = time.perf_counter()
                e, _f = NS.rechne_gesteuert(a, s, steuerung=NS.feinheit_werte("Grob", 3, 100.0))
                erg.append((e, time.perf_counter() - t0))
            u1 = erg[0][0].lastfaelle[min(erg[0][0].lastfaelle)].felder["displacements"]
            u2 = erg[1][0].lastfaelle[min(erg[1][0].lastfaelle)].felder["displacements"]
            # gleiches Netz → gleiches Ergebnis bis auf die Rundung der Ausgabe von CalculiX (gemessen 1·10⁻¹⁰ mm)
            check("rechne_gesteuert zweimal: zweite Rechnung ohne Vernetzen, gleiches Ergebnis (≤ 10⁻⁸ relativ)",
                  not erg[0][0].netz_info.get("wiederverwendet") and erg[1][0].netz_info.get("wiederverwendet")
                  and np.abs(np.asarray(u1) - np.asarray(u2)).max() <= 1e-8 * np.abs(np.asarray(u1)).max(),
                  f"{erg[0][1]:.1f} s → {erg[1][1]:.1f} s, Vernetzen {erg[0][0].zeiten.get('vernetzen', 0):.1f} s → "
                  f"{erg[1][0].zeiten.get('vernetzen', 0):.2f} s")
else:
    testhelfer.ausgelassen("7) Netz wiederverwenden", "--ohne-gmsh", pflicht=False)

print(f"\nERGEBNIS: {sum(ERGEBNIS)} / {len(ERGEBNIS)} PASS", flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if all(ERGEBNIS) else 1)
