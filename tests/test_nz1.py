# testart: gpu
"""
NZ1 (Doku 33 „NZ1“, Doku 57 § 6): Netzgrenzen des Exact-Netzes aus dem Rapid-Ergebnis.

Prüft: Reglerstufen und Grundfeinheit (Tabellen), Speichervorprüfung (Obergrenze der Freiheitsgrade folgt dem freien
Arbeitsspeicher, nie Abbruch durch ein zu großes Netz), und mit einer echten Rapid-Rechnung (P3, Kragbalken, ~7 s) alle fünf
Stufen: kein Fehler, Freiheitsgrade steigen mit der Stufe, nie über der Obergrenze, Standard klein genug.

Aufruf: venv\\Scripts\\python.exe tests\\test_nz1.py     (GPU für den Rapid-Teil, ~1,5 min)
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from src.praezise import netzsteuerung as NS

print("=== 1) Tabellen ===")
zs = [NS.stufe_steuerung(s) for s in range(1, 6)]
check("Stufen: Fehlerziel fällt, Mindestbezug fällt nicht, Standard 3 = 0,04 / 0,7",
      all(a.fehlerziel > b.fehlerziel and a.bezug_anteil >= b.bezug_anteil for a, b in zip(zs, zs[1:]))
      and NS.STUFE_STANDARD == 3 and zs[2].fehlerziel == 0.04 and zs[2].bezug_anteil == 0.7,
      [(z.fehlerziel, z.bezug_anteil) for z in zs])
g, m, f = (NS.steuerung_aus(NS.feinheit_werte(x)) for x in ("Grob", "Mittel", "Fein"))
check("Elemente über die Kontaktbreite: Grob < Mittel < Fein, Mittel = Standard der Steuerung, höchstens 5",
      g.kontakt_elemente < m.kontakt_elemente < f.kontakt_elemente <= 5 and m.kontakt_elemente == NS.Steuerung().kontakt_elemente,
      (g.kontakt_elemente, m.kontakt_elemente, f.kontakt_elemente))

print("=== 2) Speichergrenze ===")
g48k, g48 = NS.fhg_grenze_speicher(4.8, True), NS.fhg_grenze_speicher(4.8, False)
check("4,8 GB frei (UA8-Abbruch bei 274 000): mit Kontakt unter 274 000, ohne Kontakt größer als mit",
      g48k < 274_000 and g48 > g48k, (g48k, g48))
check("16 GB frei: Standardobergrenze 500 000 wird nicht begrenzt (auch mit Kontakt)",
      NS.fhg_grenze_speicher(16.0, True) >= 500_000, NS.fhg_grenze_speicher(16.0, True))
check("fast kein Speicher: nie unter der Mindestgröße, nie negativ", NS.fhg_grenze_speicher(0.5, True) == NS.FHG_MIN_SPEICHER)
check("mehr freier Speicher → nie weniger Freiheitsgrade",
      all(NS.fhg_grenze_speicher(a) <= NS.fhg_grenze_speicher(b) for a, b in ((2, 3), (4, 8), (8, 16))))

import psutil
echt = psutil.virtual_memory


def frei(gb):
    return lambda: types.SimpleNamespace(available=int(gb * 2 ** 30))


def auftrag(kontakt):
    return types.SimpleNamespace(netz=types.SimpleNamespace(fhg_max=500_000), rechnung=types.SimpleNamespace(grosse_verformung=False),
                                 kontakte=[types.SimpleNamespace(art="frictional" if kontakt else "bonded")])


try:
    psutil.virtual_memory = frei(4.8)
    s1 = NS._steuerung_fertig(auftrag(True), NS.feinheit_werte("Mittel", 3, 100.0, speicher_pruefen=True))
    s2 = NS._steuerung_fertig(auftrag(True), NS.feinheit_werte("Mittel", 3, 100.0))
    psutil.virtual_memory = frei(16.0)
    s3 = NS._steuerung_fertig(auftrag(True), NS.feinheit_werte("Mittel", 3, 100.0, speicher_pruefen=True))
finally:
    psutil.virtual_memory = echt
check("Vorprüfung bei 4,8 GB frei: Obergrenze gesenkt, Meldung nennt freien Speicher und neue Grenze",
      s1.fhg_max == NS.fhg_grenze_speicher(4.8, True) < 500_000 and "4,8 GB" in s1.speicher_hinweis.replace(".", ",")
      and f"{s1.fhg_max:,}".replace(",", " ") in s1.speicher_hinweis, s1.speicher_hinweis)
check("ohne Schalter (Suite, Tests) bleibt die Obergrenze unverändert und reproduzierbar", s2.fhg_max == 500_000 and not s2.speicher_hinweis)
check("bei 16 GB frei keine Begrenzung, keine Meldung", s3.fhg_max == 500_000 and not s3.speicher_hinweis)

print("=== 3) Rapid → Netz, alle Stufen (P3 Kragbalken) ===")
from src.fem_api import Projekt
from src.praezise.geometrie import auftrag_aus_projektdatei

pfad = os.path.join(ROOT, "validation", "cases", "P3_Kragbalken_KraftVektor.json")
vox = NS.voxel_aus_ergebnis(Projekt(pfad, erlaube_grosses_netz=True).loese())
fhg = {}
for stufe in range(1, 6):
    a, shapes = auftrag_aus_projektdatei(pfad)
    lo, hi = NS.huellquader(shapes)
    import numpy as np
    w = NS.feinheit_werte("Mittel", stufe, float(np.linalg.norm(hi - lo)), fhg_max=500_000)
    a.netz.h_max, a.netz.fhg_max = w["h_max"], w["fhg_max"]
    try:
        v = NS.vernetze_gesteuert(a, shapes, voxel=vox, steuerung=w, merken=False)
        fhg[stufe] = int(v.info["guete"]["fhg"])
    except Exception as e:                                   # noqa: BLE001
        check(f"Stufe {stufe} vernetzt ohne Fehler", False, e)
        fhg[stufe] = None
check("alle Stufen vernetzen, Freiheitsgrade steigen mit der Stufe, nie über der Obergrenze",
      None not in fhg.values() and all(fhg[i] < fhg[i + 1] for i in range(1, 5)) and max(fhg.values()) <= 500_000, fhg)
check("Standard (Stufe 3) von P3 höchstens 40 000 Freiheitsgrade (vorher 98 082), Stufe 1 kleiner als Stufe 3",
      fhg[3] <= 40_000 and fhg[1] < fhg[3], fhg)

print("=== 4) Kontaktfall P18 (Rapid → Netz) ===")
pfad18 = os.path.join(ROOT, "validation", "cases", "P18_Schnapphaken.json")
vox18 = NS.voxel_aus_ergebnis(Projekt(pfad18, erlaube_grosses_netz=True).loese())
f18 = {}
for fein, stufe in (("Grob", 1), ("Grob", 3), ("Mittel", 3)):
    a, shapes = auftrag_aus_projektdatei(pfad18)
    lo, hi = NS.huellquader(shapes)
    w = NS.feinheit_werte(fein, stufe, float(np.linalg.norm(hi - lo)), fhg_max=500_000)
    a.netz.h_max, a.netz.fhg_max = w["h_max"], w["fhg_max"]
    try:
        f18[(fein, stufe)] = int(NS.vernetze_gesteuert(a, shapes, voxel=vox18, steuerung=w, merken=False).info["guete"]["fhg"])
    except Exception as e:                                   # noqa: BLE001
        check(f"P18 {fein} Stufe {stufe} vernetzt ohne Fehler", False, e)
# EX6 (N198, Entscheid „Grob etwas aufweichen, eher 1 h“): Kontaktrundungen (Blockrundung r 0,2, über die
# der Haken gleitet) fein – Grob r/3, Mittel r/4 – plus Gleitstreifen der Gegenseite; vorher Grenzen 40 000 / 80 000 mit
# grob facettierter Rundung (Spannung neben statt an der Kontaktstelle). Gemessen 97 485 / 102 798 / 167 097 (Grob mit r/2:
# 59 292 / 64 206, Druck über Spalt nach dem Rollentausch), Grenzen +15 %.
check("P18 mit Kontakt: Grob Stufe 1 < Grob Stufe 3 < Mittel; Grob Stufe 3 höchstens 120 000, Mittel höchstens 190 000 "
      "(vorher Grob 274 065 … 496 923; ohne Kontaktrundung 17 928 / 25 860 / 41 571, mit EX6 97 485 / 102 798 / 167 097)",
      len(f18) == 3 and f18[("Grob", 1)] < f18[("Grob", 3)] < f18[("Mittel", 3)] and f18[("Grob", 3)] <= 120_000
      and f18[("Mittel", 3)] <= 190_000, f18)
# Kontaktfaktoren abgeschaltet (Fehlerziel ×1, Kontaktelemente ×1, Teiler unbegrenzt) = Standard ohne Kontakt-Sonderfall: größer.
# EX6: beide Netze ohne Kontaktrundung (kontakt_rundung_teiler 0) – die Rundung ist in beiden gleich fein und gehört nicht zu den
# NZ1-Kontaktfaktoren, die hier geprüft werden (mit ihr 168 507 gegen 102 798, Faktor 1,64)
a, shapes = auftrag_aus_projektdatei(pfad18)
lo, hi = NS.huellquader(shapes)
w = NS.feinheit_werte("Grob", 3, float(np.linalg.norm(hi - lo)), fhg_max=500_000, kontakt_rundung_teiler=0.0)
a.netz.h_max, a.netz.fhg_max = w["h_max"], w["fhg_max"]
f_m = int(NS.vernetze_gesteuert(a, shapes, voxel=vox18, steuerung=w, merken=False).info["guete"]["fhg"])
a, shapes = auftrag_aus_projektdatei(pfad18)
w = NS.feinheit_werte("Grob", 3, float(np.linalg.norm(hi - lo)), fhg_max=500_000, kontakt_fehlerfaktor=1.0,
                      kontakt_elemente_faktor=1.0, kontakt_teiler_rapid=99.0, kontakt_rundung_teiler=0.0)
a.netz.h_max, a.netz.fhg_max = w["h_max"], w["fhg_max"]
f_b = int(NS.vernetze_gesteuert(a, shapes, voxel=vox18, steuerung=w, merken=False).info["guete"]["fhg"])
check("Kontaktfaktoren abgeschaltet (Standard ohne Kontakt-Sonderfall): Netz mehr als doppelt so groß wie mit (Grob Stufe 3, "
      "beide ohne Kontaktrundung)", f_b > 2 * f_m, f"ohne Sonderfall {f_b} gegen Kontakt-Standard {f_m}")

print("\n" + ("ALLE PASS" if ok else "FEHLER"))
sys.exit(0 if ok else 1)
