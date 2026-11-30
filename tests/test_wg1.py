# testart: gpu
"""Paket WG1 (Wärme gesamt prüfen, v5.3.62): Kontaktarten und Wärme, Anzeige, Hinweise.

1. Kontaktfenster: jede Kontaktart sagt sichtbar, was sie mechanisch UND thermisch macht (Anwender: „ein verbundener
   Kontakt sollte immer Wärme weiterleiten, da steht nicht, was er macht“).
2. Zwei Stahlblöcke 20 × 10 × 10 mm hintereinander, links 100 °C, rechts 20 °C, sonst wärmedicht: Wärmestrom und Sprung an
   der Fuge je Kontaktart in Rapid UND Exact gegen die Handrechnung (Reihenschaltung R = 2·L/(λA) + 1/(h_c·A)), ±5 %.
   Verbund leitet immer ideal; „überträgt Wärme“ aus = wärmedicht (Q = 0).
3. Nach einer Rechnung mit Wärme zeigt das Ergebnis zuerst die Temperatur (nicht die Spannung aus der Wärmedehnung).
4. Hinweis „Wärmequelle in schlecht leitendem Bauteil“ (Kühlkörper-Befund).
Aufruf: venv/Scripts/python.exe tests/test_wg1.py [--ohne-exact]"""
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QLabel, QMessageBox

app = QApplication.instance() or QApplication(sys.argv)
from build123d import Box, Compound, Pos, export_step

import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge
from src.bc_arten import Art
from src.geometry.importer import face_to_polydata
from src.fenster.hilfen import KONTAKT_WIRKUNG, kontakt_wirkung_text
from src.physics.contact import BONDED, NO_SEPARATION, FRICTIONLESS, FRICTIONAL, NUR_WAERME
from src.postprocessing.waermebilanz import quellen_hinweise

work = tempfile.mkdtemp(prefix="fem_wg1_")
ok = True
T0 = time.perf_counter()
MIT_EXACT = "--ohne-exact" not in sys.argv


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


def pump(n=8):
    for _ in range(n):
        app.processEvents()


meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
QDialog.exec = lambda self: QDialog.Accepted

# ---------------------------------------------------------------------------------------------- 1) Texte
print("== 1 Kontaktarten: Wirkung mechanisch und thermisch", flush=True)
check("Jede Kontaktart hat einen Text „Mechanisch: …“ und „Wärme: …“",
      all(k in KONTAKT_WIRKUNG and KONTAKT_WIRKUNG[k][0].startswith("Mechanisch:") and KONTAKT_WIRKUNG[k][1].startswith("Wärme:")
          for k in (BONDED, NO_SEPARATION, FRICTIONLESS, FRICTIONAL, NUR_WAERME)), "")
t_v = kontakt_wirkung_text(BONDED, waerme=False, h_c_anzeige="500")
check("Verbund: Wärme fließt immer vollständig (auch wenn Kästchen/h_c anders stünden)",
      "immer vollständig" in t_v and "NICHT" not in t_v and "500" not in t_v, t_v)
check("Ohne Abheben, Wärme aus: Text sagt wärmedicht", "NICHT" in kontakt_wirkung_text(NO_SEPARATION, waerme=False), "")
check("Reibungsfrei mit h_c 5000: Text nennt h_c", "5000" in kontakt_wirkung_text(FRICTIONLESS, True, "5000"), "")
check("Nur Wärme: Text sagt keine mechanische Wirkung", "keine Wirkung" in kontakt_wirkung_text(NUR_WAERME), "")

# ---------------------------------------------------------------------------------------------- 2) Zwei Blöcke
L, A_MM2 = 20.0, 100.0
blk_step = os.path.join(work, "bloecke.step")
export_step(Compound([Pos(10, 5, 5) * Box(20, 10, 10), Pos(30, 5, 5) * Box(20, 10, 10)]), blk_step)


def ent(f, i):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


def bloecke(res=40):
    w = M.MainWindow()
    w._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))
    w.on_import_cad(blk_step)
    w.res_spinbox.setValue(res)
    links = min(w.cad_parts[0]["shape"].faces(), key=lambda f: f.center().X)
    rechts = max(w.cad_parts[1]["shape"].faces(), key=lambda f: f.center().X)
    w.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(links, 0)])
    w.waerme_anlegen(Art.TEMP_FLAECHE, 20.0, faces=[ent(rechts, 1)])
    w.luft_setzen(aktiv=False)                     # wärmedicht: nur der Weg durch beide Blöcke
    return w


w0 = bloecke()
lam = float(w0.material.get("lam") or 0.0)         # Standardwerkstoff (Baustahl, λ 54 W/(m·K))
check("Zwei Blöcke: 2 Bauteile, 1 Kontakt (automatisch Verbund), λ vorhanden",
      len(w0.cad_parts) == 2 and len(w0.contacts) == 1 and w0.contacts[0].get("type") == BONDED and lam > 0, f"λ {lam}")

# --- 2a) Kontaktfenster am echten Kontakt: sichtbarer Text, folgt der Art
w0._show_contact_properties(0, None)
pump()
lbl = [x for x in w0.findChildren(QLabel) if x.objectName() == "kontakt_wirkung"]
cmb = [x for x in w0.findChildren(QComboBox) if x.count() == 5 and x.itemText(0) == "Verbund"]
check("Kontaktfenster: Wirkungstext sichtbar unter der Art (Verbund: Wärme immer vollständig)",
      len(lbl) >= 1 and "immer vollständig" in lbl[-1].text(), lbl[-1].text() if lbl else "kein Feld")
if lbl and cmb:
    cmb[-1].setCurrentIndex(4)                     # Nur Wärme
    pump()
    check("Kontaktfenster: Art „Nur Wärme“ → Text „keine Wirkung“ / „Wärme: fließt …“",
          "keine Wirkung" in lbl[-1].text() and "Wärme: fließt" in lbl[-1].text(), lbl[-1].text())
    cmb[-1].setCurrentIndex(0)
    pump()
w0.close()


def hand(h_c_w):
    """Wärmestrom (W) und Fugensprung (K) der Reihenschaltung; h_c in W/(m²·K), None = ideal."""
    R = 2 * (L * 1e-3) / (lam * A_MM2 * 1e-6) + (0.0 if h_c_w is None else 1.0 / (h_c_w * A_MM2 * 1e-6))
    Q = 80.0 / R
    return Q, (0.0 if h_c_w is None else Q / (h_c_w * A_MM2 * 1e-6))


FAELLE = [  # Name, Art, h_c (W/(m²·K)) oder None, Wärme an
    ("Verbund", BONDED, None, True),
    ("Ohne Abheben ideal", NO_SEPARATION, None, True),
    ("Ohne Abheben h_c 5000", NO_SEPARATION, 5000.0, True),
    ("Ohne Abheben wärmedicht", NO_SEPARATION, None, False),
    ("Reibungsfrei h_c 5000", FRICTIONLESS, 5000.0, True),
    ("Reibung h_c 5000", FRICTIONAL, 5000.0, True),
    ("Nur Wärme ideal", NUR_WAERME, None, True),
    ("Nur Wärme h_c 5000", NUR_WAERME, 5000.0, True),
]


def q_temp(bil):
    """Wärmestrom an der 100-°C-Fläche (W, + = zugeführt)."""
    z = [z_ for z_ in bil["zeilen"] if z_["art"] == "temp_flaeche" and z_["watt"] is not None]
    return max((z_["watt"] for z_ in z), default=float("nan"))


def sprung(bil):
    f = bil.get("fugen") or []
    return float(f[0]["sprung_k"]) if f else 0.0


print("== 2 Zwei Blöcke je Kontaktart: Rapid / Exact / Hand", flush=True)
from src.fem_api import praezise_rechnen

for name, art, hc, an in FAELLE:
    Qh, dth = hand(hc) if an else (0.0, 80.0)
    w = bloecke()
    c = w.contacts[0]
    c["type"] = art
    c.pop("h_c", None)
    c.pop("waerme", None)
    if hc is not None:
        c["h_c"] = hc * 1e-3                       # intern mW/(mm²·K)
    if not an:
        c["waerme"] = False
    w.on_voxelize()
    t0 = time.perf_counter()
    w.on_solve()
    pump()
    dt = time.perf_counter() - t0
    r = w.computed_results or {}
    bil = r.get("waermebilanz") or {"zeilen": []}
    Qr = q_temp(bil)
    if an:
        check(f"Rapid {name}: Wärmestrom = Hand ±5 %", rel(Qr, Qh) < 0.05, f"{Qr:.4f} gegen {Qh:.4f} W ({dt:.1f} s)")
        if hc is not None:
            check(f"Rapid {name}: Fugensprung = Hand ±5 %", rel(sprung(bil), dth) < 0.05, f"{sprung(bil):.3f} gegen {dth:.3f} K")
    else:
        check(f"Rapid {name}: kein Wärmestrom über die Fuge", abs(Qr) < 0.01 * hand(None)[0], f"{Qr:.5f} W")
    if MIT_EXACT:
        d = os.path.join(work, "ex_" + name.replace(" ", "_"))
        QFileDialog.getSaveFileName = staticmethod(lambda *a, _d=d, **k: (os.path.join(_d, "b.json"), ""))
        w.save_project_files(False)
        t0 = time.perf_counter()
        try:
            e = praezise_rechnen(os.path.join(d, "b", "b.json"), h_max=2.0)
            be = e.lastfall().felder["waermebilanz"]
            Qe = q_temp(be)
            dte = time.perf_counter() - t0
            if an:
                check(f"Exact {name}: Wärmestrom = Hand ±5 %", rel(Qe, Qh) < 0.05, f"{Qe:.4f} gegen {Qh:.4f} W ({dte:.1f} s)")
                if hc is not None:
                    check(f"Exact {name}: Fugensprung = Hand ±5 %", rel(sprung(be), dth) < 0.05, f"{sprung(be):.3f} gegen {dth:.3f} K")
                check(f"Rapid gegen Exact {name}: Wärmestrom ±5 %", rel(Qr, Qe) < 0.05, f"{Qr:.4f} / {Qe:.4f} W")
            else:
                check(f"Exact {name}: kein Wärmestrom über die Fuge", abs(Qe) < 0.01 * hand(None)[0], f"{Qe:.5f} W")
        except Exception as ex:                    # noqa: BLE001
            check(f"Exact {name}: gerechnet", False, repr(ex)[:300])
    w.close()

# ---------------------------------------------------------------------------------------------- 3) Temperatur zuerst
print("== 3 Ergebnis mit Wärme und Mechanik zeigt zuerst die Temperatur", flush=True)
w = bloecke()
links = min(w.cad_parts[0]["shape"].faces(), key=lambda f: f.center().X)
w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(links, 0)])
w.on_voxelize()
w.on_solve()
pump()
r = w.computed_results or {}
check("Wärme + Mechanik (Lager): Spannung gerechnet und Anzeige steht auf „Temperatur (°C)“",
      "nodal_stress_vm" in r and "nodal_temperature" in r and w.result_combo.currentText() == "Temperatur (°C)",
      f"{w.result_combo.currentText()} | Mechanik {'nodal_stress_vm' in r}")
w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
w.on_solve()
pump()
check("Zweite Rechnung: die vom Nutzer gewählte Größe bleibt (Spannung)",
      w.result_combo.currentText() == "Spannung Von-Mises (MPa)", w.result_combo.currentText())
w.close()

# ---------------------------------------------------------------------------------------------- 4) Hinweis Quelle
print("== 4 Hinweis Wärmequelle in schlecht leitendem Bauteil", flush=True)
h = quellen_hinweise([("Platine", 0.2, 10.0, 77.2, 106.2), ("Kühlkörper", 190.0, 0.0, 76.5, 78.4)])
check("Platine λ 0,2 mit 10 W und 29 K Spanne: ein Hinweis, nennt Bauteil, λ und Spanne",
      len(h) == 1 and "Platine" in h[0] and "0,2" in h[0] and "29,0 K" in h[0], h[0][:160] if h else "")
check("Gut leitendes Bauteil oder kleine Spanne: kein Hinweis",
      not quellen_hinweise([("Alu", 190.0, 10.0, 70.0, 95.0), ("Kunststoff", 0.2, 1.0, 30.0, 33.0)]), "")

print("== 5 Bilanz ohne Wärmezufuhr (Nutzerprotokoll 13.11.: „T 23 … 23 °C, Bilanz 100 %“)", flush=True)
from src.postprocessing.waermebilanz import summe, text_zeilen, warnung
b0 = summe([{"anzeige": "Luft", "art": "konvektion", "watt": 1.7e-10}, {"anzeige": "Konv.", "art": "konvektion", "watt": -4e-11}])
check("Nur Rechenrauschen (1e-10 W): Abweichung 0 %, keine Warnung „Netz feiner“, Hinweis „Keine Wärmezufuhr“",
      b0["abweichung_prozent"] == 0.0 and warnung(b0) is None and any("Keine Wärmezufuhr" in str(w_) for _, w_ in text_zeilen(b0)),
      f"{b0['abweichung_prozent']} %")
b1 = summe([{"anzeige": "Quelle", "art": "quelle", "watt": 10.0}, {"anzeige": "Konv.", "art": "konvektion", "watt": -9.5}])
check("Echte Bilanz unverändert: 10 W zu, 9,5 W ab → 5 %, Warnung", abs(b1["abweichung_prozent"] - 5.0) < 1e-9
      and warnung(b1) is not None and not b1.get("keine_zufuhr"), f"{b1['abweichung_prozent']} %")

print(f"Dauer {time.perf_counter() - T0:.0f} s", flush=True)
print("ALLE PASS" if ok else "MINDESTENS EIN FAIL", flush=True)
sys.stdout.flush()
sys.exit(0 if ok else 1)          # sys.exit statt os._exit (os._exit endet hier mit Speicherfehler, rc 139)
