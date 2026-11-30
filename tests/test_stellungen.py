# testart: cpu
"""Stellungen des großen Gleitens (KS6, Doku 25 § 19.8, Doku 13): Modul postprocessing/stellungen.py ohne Rechnung und ohne
Oberfläche. Aufruf:  venv\\Scripts\\python.exe tests\\test_stellungen.py

  1. Speicher: Einträge, Ausdünnen bei Überschreiten der Obergrenze (gleichmäßig, Anfang bleibt), Zähler
  2. Bildfolge: Stellungen vor dem Lastschritt, Zwischenbilder nur ohne Stellungen, Zahl der Bilder
  3. Flächenzuordnung: Knotenfeld auf Punkte (trilinear, wie VoxelFieldMapper), Verschiebungsgrößen aus u
  4. Beschriftung
"""
import os
import sys

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.postprocessing import stellungen as ST                       # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


# ------------------------------------------------------------------------------------------------ 1 Speicher
print("== 1 Speicher", flush=True)
sp = ST.StellungsSpeicher(1000, max_bytes=12 * 1000 * 10)             # höchstens 10 Stellungen
u = np.zeros((1000, 3))
for j in range(1, 6):
    sp.add(1, j, 6, u + j, normalkraft=1.0 * j)
check("Fünf Teilschritte: fünf Stellungen, float32, Anteil j/n", len(sp.liste) == 5 and sp.liste[0]["u"].dtype == np.float32
      and abs(sp.liste[2]["anteil"] - 0.5) < 1e-12 and sp.liste[4]["normalkraft"] == 5.0)
check("Wert wird kopiert (spätere Änderung wirkt nicht zurück)", float(sp.liste[0]["u"].max()) == 1.0)
alle = list(sp.liste)
for k in range(2, 9):
    for j in range(1, 6):
        sp.add(k, j, 6, u + 10 * k + j)
check("40 Teilschritte, Grenze 10: nie mehr als 10 im Speicher", len(sp.liste) <= 10 and sp.gesehen == 5 + 35,
      f"{len(sp.liste)} von {sp.gesehen}")
check("Ausdünnen gleichmäßig: erste Stellung bleibt, Schritte verteilt", sp.liste[0] is alle[0]
      and len({e["schritt"] for e in sp.liste}) >= 5, str(sorted({e["schritt"] for e in sp.liste})))
check("von_schritt liefert nur diesen Schritt", all(e["schritt"] == 3 for e in sp.von_schritt(3)))
verworfen = [e for e in alle if id(e) in sp._weg]
check("behalten() entfernt die ausgedünnten Einträge, fremde (Zwischenspeicher) bleiben",
      all(e not in sp.behalten(alle) for e in verworfen) and len(sp.behalten(alle + [{"x": 1}])) == len(alle) - len(verworfen) + 1)
check("Speicher in Bytes", sp.nbytes == 12 * 1000 * len(sp.liste))

# ------------------------------------------------------------------------------------------------ 2 Bildfolge
print("== 2 Bildfolge", flush=True)


def eintrag(k, j, n):
    return {"schritt": k, "teil": j, "n_teil": n, "anteil": j / n, "u": np.zeros((4, 3), np.float32)}


s1 = {"stellungen": [eintrag(1, j, 3) for j in (1, 2)]}
s2 = {"stellungen": []}
s3 = {"stellungen": [eintrag(3, j, 4) for j in (1, 2, 3)]}
voll = dict(s3, schritte=[s1, s2])
check("Zahl der Stellungen im Lastfall", ST.gesamtzahl(voll) == 5 and ST.gesamtzahl(None) == 0 and ST.gesamtzahl({}) == 0)
f0 = ST.wiedergabefolge(voll, 0)
check("Folge ohne Zwischenbilder: 3 Lastschritte + 5 Stellungen", len(f0) == 8 and sum(b["art"] == "voll" for b in f0) == 3)
check("Reihenfolge: Stellungen vor ihrem Lastschritt, auch vor Schritt 1", [(b["art"], b["k"]) for b in f0][:3] ==
      [("stellung", 1), ("stellung", 1), ("voll", 1)] and f0[-1] == {"art": "voll", "k": 3})
f8 = ST.wiedergabefolge(voll, 8)
zw = [b for b in f8 if b["art"] == "zwischen"]
check("Zwischenbilder nur in der Lücke ohne Stellungen (Schritt 1 → 2): 7 Bilder", len(zw) == 7 and all(b["k"] == 1 for b in zw),
      f"{len(zw)}")
check("Zwischenbilder-Anteile j/8", [round(b["t"], 3) for b in zw] == [round(j / 8, 3) for j in range(1, 8)])
check("Ohne Stellungen wie bisher: (n−1)·z+1 mit Zwischenbildern, n ohne",
      len(ST.wiedergabefolge(None, 8, n=10)) == 9 * 8 + 1 and len(ST.wiedergabefolge(None, 0, n=10)) == 10)
check("stellungen=False lässt sie weg", len(ST.wiedergabefolge(voll, 0, stellungen=False)) == 3)

# ------------------------------------------------------------------------------------------------ 3 Flächenzuordnung
print("== 3 Flächenzuordnung", flush=True)


class MapperAttrappe:
    """Zwei Würfel nebeneinander, Knoten wie VTK_VOXEL (Bit 0 = x, 1 = y, 2 = z)."""
    cells = np.array([[0, 1, 3, 4, 6, 7, 9, 10], [1, 2, 4, 5, 7, 8, 10, 11]])

    def locate(self, q, part=None):
        q = np.asarray(q)
        cell = np.where(q[:, 0] <= 1.0, 0, 1)
        cell = np.where((q[:, 0] < 0) | (q[:, 0] > 2) | (q[:, 1] < 0) | (q[:, 1] > 1) | (q[:, 2] < 0) | (q[:, 2] > 1), -1, cell)
        loc = np.stack([q[:, 0] - np.where(cell == 1, 1.0, 0.0), q[:, 1], q[:, 2]], axis=1)
        return cell, np.clip(loc, 0, 1), np.zeros(len(q))


# Knotenkoordinaten: Index = i + 3·(j + 2·k)  (i = 0…2, j = 0…1, k = 0…1)
xyz = np.array([[i, j, k] for k in range(2) for j in range(2) for i in range(3)], dtype=float)
# die Zellen oben sind nach (i, j, k)-Reihenfolge der Ecken angegeben: Ecke c = x + 2y + 4z → Knoten i + 3(j + 2k)
cells = np.array([[(i0 + (c & 1)) + 3 * ((c >> 1 & 1) + 2 * (c >> 2 & 1)) for c in range(8)] for i0 in (0, 1)])
MapperAttrappe.cells = cells
pts = np.array([[0.25, 0.5, 0.5], [1.5, 0.2, 0.8], [2.5, 0.5, 0.5], [1.0, 0.0, 0.0]])
g = ST.gewichte(MapperAttrappe(), pts)
check("Gewichte: Summe 1 im Netz, 0 außerhalb", np.allclose(g[1].sum(axis=1), [1, 1, 0, 1]), str(g[1].sum(axis=1)))
lin = 2.0 * xyz[:, 0] - 3.0 * xyz[:, 1] + 0.5 * xyz[:, 2]               # trilinear exakt reproduziert
auf = ST.auf_punkte(g, lin)
soll = 2.0 * pts[:, 0] - 3.0 * pts[:, 1] + 0.5 * pts[:, 2]
check("Lineares Knotenfeld wird exakt auf die Punkte gebracht", np.allclose(auf[[0, 1, 3]], soll[[0, 1, 3]], atol=1e-5)
      and auf[2] == 0.0, str(auf))
vek = ST.auf_punkte(g, np.stack([xyz[:, 0], 0 * xyz[:, 0], xyz[:, 2]], axis=1))
soll_v = np.stack([pts[:, 0], 0 * pts[:, 0], pts[:, 2]], axis=1)
check("Vektorfeld (n, 3) wie Skalar", np.allclose(vek[[0, 1, 3]], soll_v[[0, 1, 3]], atol=1e-5))
un = np.zeros((12, 3), dtype=np.float32)
un[:, 0], un[:, 2] = 3.0, 4.0
check("Verschiebung (mm) = Betrag", np.allclose(ST.verschiebungsfeld("Verschiebung (mm)", un), 5.0))
check("Verschiebung Z (mm) = Komponente", np.allclose(ST.verschiebungsfeld("Verschiebung Z (mm)", un), 4.0))
Rz = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
check("Komponenten im Modellsystem (v = Rᵀ·v′, Drehung des Gitters)", np.allclose(ST.verschiebungsfeld("Verschiebung Y (mm)", un, Rz), -3.0)
      and np.allclose(ST.verschiebungsfeld("Verschiebung X (mm)", un, Rz), 0.0))
check("Andere Größen: keine gerechneten Werte (None)", ST.verschiebungsfeld("Spannung Von-Mises (MPa)", un) is None)
check("Größen, die in der Ausgangslage null sind", ST.beginnt_bei_null("Spannung Von-Mises (MPa)")
      and ST.beginnt_bei_null("Verschiebung (mm)") and not ST.beginnt_bei_null("Sicherheit (-)"))

# ------------------------------------------------------------------------------------------------ 4 Text
print("== 4 Beschriftung", flush=True)
b = f0[0]
b["e"]["normalkraft"], b["e"]["reibkraft"] = 12.3, 0.0
check("Stellungstext nennt Lastschritt, Stellung und Normalkraft",
      "Lastschritt 1 von 3" in ST.bildtext(b, 3) and "Stellung 1 von 3" in ST.bildtext(b, 3) and "12,3" not in ST.bildtext(b, 3)
      and "12.3" in ST.bildtext(b, 3))
check("Lastschritt- und Zwischentext", ST.bildtext({"art": "voll", "k": 2}, 3) == "Lastschritt 2 von 3"
      and "interpoliert" in ST.bildtext({"art": "zwischen", "k": 1, "t": 0.5}, 3))

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
