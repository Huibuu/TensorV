# testart: gpu
"""Paket TW1 (Temperatur Nacharbeit, Befunde N15, N16, N17, N18 der Nutzerprüfung NP1, v5.3.36).

N15  Standardwerkstoff mit λ, c, α, T_max (Altprojekt wird beim Laden ergänzt); Meldung ohne λ nennt Bauteil und Werkstoff.
N17  Wärmeabfuhr an Luft ist Standard (Rapid und Exact): freie Flächen je Bauteil, Modellbaum-Eintrag, Prüfliste, Speichern/
     Laden, Handrechnung Kühlrippe (Stab mit Konvektion an Mantel und Spitze) gegen beide Modi, Prüfbaugruppe-ähnliche Baugruppe
     (Temperaturgefälle, Wärmebilanz), „wärmedicht“ reproduziert den Befund „alles 70 °C“.
N16  Ein Knopf „Temperatur“ mit Menü (auch bei gewähltem Bauteil).
N18  Rapid ohne E(T): Größenordnung des Unterschieds (Doku 60).
Aufruf: venv/Scripts/python.exe tests/test_tw1.py"""
import json
import math
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

app = QApplication.instance() or QApplication(sys.argv)
from build123d import Box, Compound, Pos, export_step

import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
from src import materials as MT
from src import waerme_luft as WL
from src.bc_arten import Art
from src.geometry.importer import face_to_polydata

work = tempfile.mkdtemp(prefix="fem_tw1_")
ok = True
T_START = time.perf_counter()
NUR_OFFSCREEN = "--ohne-rechnung" in sys.argv


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


# ---------------------------------------------------------------------------------------------- 1) N15 Standardwerkstoff
std = MT.standard_werkstoff()
bib = MT.bibliothek()["Metalle"]["Baustahl (S235JR)"]
check("N15: Standardwerkstoff = Baustahl S235JR mit λ, c, α, T_max aus der Bibliothek",
      all(std.get(k) == bib.get(k) for k in ("E", "nu", "rho", "Re", "alpha", "lam", "c", "t_max")) and std["lam"] == 54.0, str(std))
check("N15: alter Standard (nur E, ν, ρ, Re) wird erkannt, ein anderer Werkstoff nicht",
      MT.ist_alter_standard({"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0})
      and not MT.ist_alter_standard({"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0, "lam": 54.0})
      and not MT.ist_alter_standard({"E": 70000.0, "nu": 0.33, "rho": 2.7}), "")

# ---------------------------------------------------------------------------------------------- 2) Datenmodell Luft
check("Luft: Standard an, 7,5 W/(m²·K), Umgebung = Bezug", WL.standard() == {"aktiv": True, "h": 7.5, "t_umgebung": None, "ausnahmen": []}
      and WL.umgebung(WL.standard(), 23.0) == 23.0 and abs(WL.h_intern(WL.standard()) - 0.0075) < 1e-12, "")
check("Luft: nur Abweichungen kommen in die Projektdatei", WL.fuer_projekt(WL.standard()) is None
      and WL.fuer_projekt({"aktiv": False})["aktiv"] is False, "")
check("Luft: ungültige Angaben fallen auf den Standard zurück",
      WL.bereinigt({"h": -3, "t_umgebung": "abc", "ausnahmen": [["x"], [1, "h1"], [1, "h1"]]})
      == {"aktiv": True, "h": 7.5, "t_umgebung": None, "ausnahmen": [[1, "h1"]]}, "")
check("Luft: Text im Modellbaum", "Konvektion an Luft (Standard)" in WL.kurztext(WL.standard()) and "wärmedicht" in WL.kurztext({"aktiv": False}), "")

# ---------------------------------------------------------------------------------------------- 3) Modelle
meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
QDialog.exec = lambda self: QDialog.Accepted

stab_step = os.path.join(work, "stab.step")
export_step(Pos(50, 5, 5) * Box(100, 10, 10), stab_step)
platte = Pos(20, 20, 5) * Box(40, 40, 10)
block = Pos(20, 20, 15) * Box(20, 20, 10)
baug_step = os.path.join(work, "baugruppe.step")
export_step(Compound([platte, block]), baug_step)


def ent(f, i):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


def neues_fenster(step, res=24):
    w = M.MainWindow()
    w._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))
    w.on_import_cad(step)
    w.res_spinbox.setValue(res)
    return w


def flaeche(w, p, pred):
    return min(w.cad_parts[p]["shape"].faces(), key=pred)


# Baugruppe: Platte 40×40×10, Block 20×20×10 darauf (Verbund), 70 °C auf der Blockoberseite
wb = neues_fenster(baug_step, 45)
check("Baugruppe: 2 Bauteile, 1 Kontakt (Verbund)", len(wb.cad_parts) == 2 and len(wb.contacts) == 1, f"{len(wb.cad_parts)} {len(wb.contacts)}")
check("Standardwerkstoff am Fenster: λ vorhanden (N15)", (wb.material.get("lam") or 0) > 0, str(wb.material))
f_top_block = max(wb.cad_parts[1]["shape"].faces(), key=lambda f: f.center().Z)
wb.waerme_anlegen(Art.TEMP_FLAECHE, 70.0, faces=[ent(f_top_block, 1)])
bcs_luft = wb._luft_bcs_fuer_rechnung()
fl = {b["part_idx"]: b["face_mesh"].area for b in bcs_luft}
check("Luft Rapid: je Bauteil eine Konvektions-Randbedingung (Typ thermal, Art Konvektion)",
      len(bcs_luft) == 2 and all(b["type"] == "thermal" and b["art"] == Art.KONVEKTION for b in bcs_luft), str(sorted(fl)))
check("Luft Rapid: Block frei = 4 Seiten (Oberseite hat eigene Temperatur, Unterseite im Kontakt): 800 mm²",
      rel(fl.get(1, 0.0), 800.0) < 0.03, f"{fl.get(1, 0.0):.1f}")
check("Luft Rapid: Platte frei = Unterseite + 4 Seiten + Oberseite ohne Blockfläche: 4400 mm²",
      rel(fl.get(0, 0.0), 4400.0) < 0.03, f"{fl.get(0, 0.0):.1f}")
check("Luft Rapid: Wert h = 7,5 W/(m²·K) = 0,0075 mW/(mm²·K), T∞ = Bezug 23 °C",
      all(abs(b["value"] - 0.0075) < 1e-12 and b["t_umgebung"] == 23.0 for b in bcs_luft), "")

wb._baum_pflegen()
zeilen = [wb.setup_model.item(r, 0).text() for r in range(wb.setup_model.rowCount())
          if wb.setup_model.item(r, 0) is not None and wb.setup_model.item(r, 0).data() == "luft_standard"]
check("Modellbaum: Eintrag „Konvektion an Luft (Standard)“", len(zeilen) == 1 and "7,5" in zeilen[0], str(zeilen))
pl = wb._pruefpunkte()
check("Prüfliste: Hinweis auf die Wärmeabfuhr an Luft, kein Fehler „Temperatur unbestimmt“",
      any("Luft" in p.text and p.stufe == "hinweis" for p in pl) and not any("Mindestens eine Fläche" in p.text for p in pl),
      str([(p.stufe, p.text[:40]) for p in pl][:4]))

# N16: ein Knopf „Temperatur“ mit Menü; geht auch ohne Fläche (Bauteil gewählt / nichts gewählt) und zeigt die Standard-Luft
from PySide6.QtWidgets import QToolButton
wn = neues_fenster(stab_step, 14)
check("N16 (TB2): Knopf „Wärme definieren“ öffnet ein Fenster (kein Menü), daneben „Umgebung (Luft)“",
      wn.waerme_btn.menu() is None and "definieren" in wn.waerme_btn.text() and "Luft" in wn.waerme_luft_btn.text(), "")
wn.setup_tree.setCurrentIndex(wn.setup_model.index(0, 0))            # Bauteil im Baum gewählt, keine Fläche
meldungen.clear()
wn.on_apply_waerme(1)
f_n16 = wn._bf_register().get("waerme")                                       # BF2: kein Meldungsfenster mehr, das Bedienfenster fragt
check("N16: „Konvektion …“ ohne gewählte Fläche fragt nach der Fläche (keine Ausnahme)",
      any("Flächen" in str(m) for m in meldungen) or (f_n16 is not None and "Flächen" in (f_n16.auswahl_text.text() + f_n16.meldung.text())),
      str(meldungen[:1]) + (f_n16.auswahl_text.text() if f_n16 is not None else ""))
wn.waerme_luft_btn.click()
cur = wn.setup_model.itemFromIndex(wn.setup_tree.currentIndex().siblingAtColumn(0))
check("N16 (TB2): Knopf „Umgebung (Luft)“ wählt den Baumeintrag und zeigt dessen Eigenschaftsfeld",
      cur is not None and cur.data() == "luft_standard" and wn.prop_layout.rowCount() >= 5, str(None if cur is None else cur.text()))

# ändern, Speichern und Laden
wb.luft_setzen(h=12.0, t_umgebung=18.0)
n_dicht = wb.luft_flaechen_waermedicht(faces=[ent(max(wb.cad_parts[0]["shape"].faces(), key=lambda f: f.center().Z), 0)])
check("Luft ändern: h 12, T∞ 18 °C, eine Fläche wärmedicht", wb._luft()["h"] == 12.0 and wb._luft()["t_umgebung"] == 18.0 and n_dicht == 1, str(wb._luft()))
b2 = {b["part_idx"]: b["face_mesh"].area for b in wb._luft_bcs_fuer_rechnung()}
check("Luft Rapid: wärmedichte Plattenoberseite entfällt (Platte 3200 mm²)", rel(b2.get(0, 0.0), 3200.0) < 0.03, f"{b2.get(0, 0.0):.1f}")
try:
    wb.luft_setzen(h=0.0)
    abgelehnt = False
except ValueError:
    abgelehnt = True
check("Luft ändern: h = 0 wird abgelehnt", abgelehnt, "")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "p", "p.json"), ""))
wb.on_save_project()
daten = json.load(open(os.path.join(work, "p", "p.json"), encoding="utf-8"))
check("Speichern: waerme.luft in der Projektdatei", (daten.get("waerme") or {}).get("luft", {}).get("h") == 12.0, str((daten.get("waerme") or {}).get("luft")))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (os.path.join(work, "p", "p.json"), ""))
w2 = M.MainWindow()
w2._show_error_dialog = lambda *a, **k: None
w2.on_load_project()
check("Laden: Luft-Angaben und wärmedichte Fläche kommen zurück", w2._luft()["h"] == 12.0 and w2._luft()["t_umgebung"] == 18.0
      and len(w2._luft()["ausnahmen"]) == 1, str(w2._luft()))
w2.bcs = [b for b in w2.bcs if b.get("type") != "thermal"]
w2._baum_pflegen()
check("Modellbaum: ohne Wärme-Randbedingungen kein Luft-Eintrag",
      not any(w2.setup_model.item(r, 0) is not None and w2.setup_model.item(r, 0).data() == "luft_standard"
              for r in range(w2.setup_model.rowCount())), "")
wb.luft_setzen(aktiv=True, h=7.5, t_umgebung=None)
wb.luft_flaechen_waermedicht(faces=[ent(max(wb.cad_parts[0]["shape"].faces(), key=lambda f: f.center().Z), 0)], waermedicht=False)
check("Luft zurücksetzen: Standard (nichts in der Projektdatei)", wb._luft() == WL.standard() and wb._waerme_projekt() is None
      or "luft" not in (wb._waerme_projekt() or {}), str(wb._waerme_projekt()))

# Altprojekt: Standardwerkstoff ohne Wärmewerte wird beim Laden ergänzt
alt = json.load(open(os.path.join(work, "p", "p.json"), encoding="utf-8"))
alt["material"] = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}
alt.pop("waerme", None)
json.dump(alt, open(os.path.join(work, "p", "alt.json"), "w", encoding="utf-8"))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (os.path.join(work, "p", "alt.json"), ""))
w3 = M.MainWindow()
w3._show_error_dialog = lambda *a, **k: None
w3.on_load_project()
check("N17 Altprojekt mit Wärme-Randbedingungen: Hinweis beim Laden, dass freie Flächen jetzt Wärme an Luft abgeben",
      "Luft" in w3.statusBar().currentMessage() and "Außenflächen" in w3.statusBar().currentMessage(), w3.statusBar().currentMessage()[:100])
check("N15 Altprojekt: Standard ohne Wärmewerte bekommt λ, c, α beim Laden; Luft = Standard",
      w3.material.get("lam") == 54.0 and w3.material.get("c") == 440.0 and w3.material.get("alpha") and w3._luft() == WL.standard(), str(w3.material))

# N15: Rechnung ohne λ bricht klar ab (Bauteil- und Werkstoffname)
w4 = neues_fenster(stab_step, 14)
w4.part_materials[0] = {"E": 70000.0, "nu": 0.33, "rho": 2.7, "name": "Eigener ohne λ"}
w4.waerme_anlegen(Art.TEMP_FLAECHE, 70.0, faces=[ent(min(w4.cad_parts[0]["shape"].faces(), key=lambda f: f.center().X), 0)])
w4.on_voxelize()
meldungen.clear()
w4.on_solve()
txt = " ".join(str(m) for m in meldungen)
check("N15: ohne λ klare Meldung mit Bauteil- und Werkstoffname (nie still)",
      "Wärmeleitfähigkeit" in txt and "Eigener ohne λ" in txt and w4.cad_parts[0]["name"] in txt, txt[:200])

if NUR_OFFSCREEN:
    print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
    print("\nGESAMT:", "ALLE PASS" if ok else "FEHLER")
    sys.exit(0 if ok else 1)

# ---------------------------------------------------------------------------------------------- 4) Rapid: Kühlrippe
# Stab 100×10×10, λ 54 (Standard), 70 °C an der Stirnfläche x = 0, Luft h 7,5 / 23 °C an Mantel UND Spitze:
# θ(L)/θ_b = 1 / (cosh(mL) + (h/(mλ))·sinh(mL)), m = √(h·P/(λ·A)) (P = 0,04 m, A = 1e-4 m²)
h_, lam_, L_, a_ = 7.5, 54.0, 0.1, 0.01
m_ = math.sqrt(h_ * 4 * a_ / (lam_ * a_ * a_))
T_SPITZE = 23.0 + 47.0 / (math.cosh(m_ * L_) + h_ / (m_ * lam_) * math.sinh(m_ * L_))
T_MITTE = 23.0 + 47.0 * (math.cosh(m_ * L_ / 2) + h_ / (m_ * lam_) * math.sinh(m_ * L_ / 2)) / (
    math.cosh(m_ * L_) + h_ / (m_ * lam_) * math.sinh(m_ * L_))
print(f"Handrechnung Kühlrippe: m = {m_:.3f} 1/m, T(Spitze) = {T_SPITZE:.3f} °C, T(Mitte) = {T_MITTE:.3f} °C", flush=True)


def stab_rapid(luft_an, res=40):
    w = neues_fenster(stab_step, res)
    w.waerme_anlegen(Art.TEMP_FLAECHE, 70.0, faces=[ent(min(w.cad_parts[0]["shape"].faces(), key=lambda f: f.center().X), 0)])
    if not luft_an:
        w.luft_setzen(aktiv=False)
    w.on_voxelize()
    t0 = time.perf_counter()
    w.on_solve()
    return w, time.perf_counter() - t0


def t_entlang(w, x):
    """Temperatur am Stab bei x (Knoten im Abstand ≤ 1,2 Voxel zur Achse, Mittel)."""
    r = w.computed_results
    vox = w.actors["voxel"][0].mapper.GetInput()
    P = np.asarray(vox.points)
    T = np.asarray(r["nodal_temperature"])
    pitch = float(w.pitch)
    sel = (np.abs(P[:, 0] - x) < 0.6 * pitch) & (np.abs(P[:, 1] - 5) < 3.5) & (np.abs(P[:, 2] - 5) < 3.5)
    return float(np.nanmean(T[sel])) if np.any(sel) else float("nan")


wa, dt_a = stab_rapid(True)
r_a = wa.computed_results
check("Rapid Kühlrippe: Wärmerechnung gelaufen (Temperatur und Bilanz)", r_a is not None and "nodal_temperature" in r_a
      and "waermebilanz" in r_a, f"{dt_a:.1f} s")
Tmin, Tmax = float(np.nanmin(r_a["nodal_temperature"])), float(np.nanmax(r_a["nodal_temperature"]))
check("Rapid Kühlrippe mit Standard-Luft: Spitze wie Handrechnung (≤ 1,5 % der Temperaturdifferenz θ_b)",
      abs(Tmin - T_SPITZE) / 47.0 < 0.015, f"{Tmin:.3f} gegen {T_SPITZE:.3f} °C, Max {Tmax:.3f}")
bil = r_a["waermebilanz"]
luft_z = [z for z in bil["zeilen"] if "Luft" in z["anzeige"]]
check("Rapid Kühlrippe: Wärmebilanz weist die Luft aus und schließt (< 3 %)", len(luft_z) == 1 and bil["abweichung_prozent"] < 3.0,
      f"{[(z['anzeige'][:30], round(z['watt'], 3)) for z in bil['zeilen']]} Abw. {bil['abweichung_prozent']:.2f} %")
# Energiebilanz von Hand: Q = √(hPλA)·θ_b·(sinh(mL) + (h/mλ)cosh(mL))/(cosh(mL) + (h/mλ)sinh(mL))
Q_ref = math.sqrt(h_ * 4 * a_ * lam_ * a_ * a_) * 47.0 * (math.sinh(m_ * L_) + h_ / (m_ * lam_) * math.cosh(m_ * L_)) / (
    math.cosh(m_ * L_) + h_ / (m_ * lam_) * math.sinh(m_ * L_))
q_temp = [z for z in bil["zeilen"] if z["art"] == "temp_flaeche"]
check("Rapid Kühlrippe: Wärmestrom an der 70-°C-Fläche = Handrechnung (≤ 3 %)", len(q_temp) == 1 and rel(q_temp[0]["watt"], Q_ref) < 0.03,
      f"{q_temp[0]['watt']:.4f} gegen {Q_ref:.4f} W" if q_temp else "keine Zeile")
wd, dt_d = stab_rapid(False)
Tmin_d = float(np.nanmin(wd.computed_results["nodal_temperature"]))
check("Rapid wärmedicht (Luft aus): alles 70 °C – der Befund N17 ist die erwartete Physik ohne Wärmeabfuhr",
      abs(Tmin_d - 70.0) < 0.05, f"min {Tmin_d:.3f} °C")

# ---------------------------------------------------------------------------------------------- 5) Rapid: Baugruppe
# Platte aus Kunststoff (λ 0,2): sonst ist die kleine Stahlbaugruppe bei h = 7,5 praktisch isotherm (Biot-Zahl ~ 1e-3)
wb.part_materials[0] = {"E": 2500.0, "nu": 0.35, "rho": 1.1, "lam": 0.2, "c": 1400.0, "alpha": 8e-5, "name": "Kunststoff (λ 0,2)"}
wb.on_voxelize()
t0 = time.perf_counter()
wb.on_solve()
dt_b = time.perf_counter() - t0
rb = wb.computed_results
T = np.asarray(rb["nodal_temperature"])
vox = wb.actors["voxel"][0].mapper.GetInput()
P = np.asarray(vox.points)
t_block = float(np.nanmean(T[(P[:, 2] > 19.0) & (P[:, 2] < 20.5)]))
t_unten = float(np.nanmean(T[(P[:, 2] < 1) & (P[:, 0] < 5) & (P[:, 1] < 5)]))       # Plattenecke unten
t_rand = float(np.nanmean(T[(P[:, 2] > 4) & (P[:, 2] < 6) & (P[:, 0] < 2) & (P[:, 1] < 2)]))
check("Rapid Baugruppe: Block 70 °C, Plattenrand deutlich kälter (Temperaturgefälle statt „alles 70 °C“)",
      t_block > 69.0 and t_rand < 40.0 and 23.0 < t_unten < 45.0, f"Block {t_block:.2f}, Plattenecke unten {t_unten:.2f}, Rand {t_rand:.2f} °C ({dt_b:.1f} s)")
bil_b = rb["waermebilanz"]
check("Rapid Baugruppe: Wärmebilanz schließt (< 3 %), zwei Luft-Zeilen (je Bauteil)",
      bil_b["abweichung_prozent"] < 3.0 and len([z for z in bil_b["zeilen"] if "Luft" in z["anzeige"]]) == 2,
      f"{bil_b['abweichung_prozent']:.2f} %, {[z['anzeige'][:34] for z in bil_b['zeilen']]}")

# ---------------------------------------------------------------------------------------------- 6) Exact: Kühlrippe und Baugruppe
from src.fem_api import praezise_rechnen

QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "pe", "stab.json"), ""))
wa.save_project_files(False)
t0 = time.perf_counter()
e = praezise_rechnen(os.path.join(work, "pe", "stab", "stab.json"), h_max=4.0)
dt_e = time.perf_counter() - t0
Te = np.asarray(e.lastfall().felder["nodal_temperature"])
check("Exact Kühlrippe mit Standard-Luft: Spitze wie Handrechnung (≤ 1 % von θ_b)", abs(float(np.nanmin(Te)) - T_SPITZE) / 47.0 < 0.01,
      f"{float(np.nanmin(Te)):.3f} gegen {T_SPITZE:.3f} °C ({dt_e:.1f} s)")
check("Rapid gegen Exact (Kühlrippe, Spitzentemperatur): ≤ 5 % von θ_b", abs(Tmin - float(np.nanmin(Te))) / 47.0 < 0.05,
      f"Rapid {Tmin:.3f}, Exact {float(np.nanmin(Te)):.3f}")
bil_e = e.lastfall().felder["waermebilanz"]
check("Exact Kühlrippe: Wärmebilanz weist die Luft aus und schließt (< 1 %)",
      len([z for z in bil_e["zeilen"] if "Luft" in z["anzeige"]]) == 1 and bil_e["abweichung_prozent"] < 1.0,
      f"{bil_e['abweichung_prozent']:.3f} %")
wd.luft_setzen(aktiv=False)
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "pd", "stab.json"), ""))
wd.save_project_files(False)
e2 = praezise_rechnen(os.path.join(work, "pd", "stab", "stab.json"), h_max=4.0)
check("Exact wärmedicht (Luft aus): alles 70 °C", abs(float(np.nanmin(e2.lastfall().felder["nodal_temperature"])) - 70.0) < 0.05, "")

wb.luft_setzen(aktiv=True, h=7.5, t_umgebung=None)
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "pb", "baug.json"), ""))
wb.save_project_files(False)
t0 = time.perf_counter()
eb = praezise_rechnen(os.path.join(work, "pb", "baug", "baug.json"), h_max=2.0)
dt_eb = time.perf_counter() - t0
fe = eb.lastfall().felder
Teb = np.asarray(fe["nodal_temperature"])
Pe = np.asarray(eb.lastfall().knoten) if hasattr(eb.lastfall(), "knoten") else None
bil_eb = fe["waermebilanz"]
check("Exact Baugruppe: Temperaturgefälle (min < 40 °C, max 70 °C), Bilanz schließt (< 2 %), zwei Luft-Zeilen",
      float(np.nanmax(Teb)) > 69.9 and float(np.nanmin(Teb)) < 40.0 and bil_eb["abweichung_prozent"] < 2.0
      and len([z for z in bil_eb["zeilen"] if "Luft" in z["anzeige"]]) == 2,
      f"min {float(np.nanmin(Teb)):.2f} max {float(np.nanmax(Teb)):.2f} Abw. {bil_eb['abweichung_prozent']:.2f} % ({dt_eb:.1f} s)")
q_r = {z["anzeige"][:14]: z["watt"] for z in bil_b["zeilen"] if z["art"] == "temp_flaeche"}
q_e = {z["anzeige"][:14]: z["watt"] for z in bil_eb["zeilen"] if z["art"] == "temp_flaeche"}
wr, we = list(q_r.values())[0], list(q_e.values())[0]
check("Rapid gegen Exact (Baugruppe, Wärmestrom an der 70-°C-Fläche): ≤ 5 %", rel(wr, we) < 0.05, f"Rapid {wr:.4f} W, Exact {we:.4f} W")

# ---------------------------------------------------------------------------------------------- 7) N18: Rapid ohne E(T)
# Kunststoff mit Datensätzen 23 °C: E 2 200 MPa, 70 °C: E 1 300 MPa (eigene Daten; die Bibliothek hat nur 23 °C), Stab 100 × 10 × 10 mm,
# an x = 0 fest, am Ende 5 N nach −z, beide Stirnflächen 70 °C und Umgebung 70 °C (überall 70 °C). Biegung: u = F·L³/(3·E·I), I = 833,3 mm⁴
ABS_T = {"E": 2200.0, "nu": 0.35, "rho": 1.05, "alpha": 8e-5, "lam": 0.2, "c": 1400.0, "Re": 40.0, "name": "ABS mit E(T)",
         "temperatur_daten": [{"T": 23.0, "E": 2200.0, "nu": 0.35}, {"T": 70.0, "E": 1300.0, "nu": 0.35}]}
F_N, I_MM4 = 5.0, 10.0 * 10.0 ** 3 / 12.0


def stab_biegung(res):
    w = neues_fenster(stab_step, res)
    w.material = dict(ABS_T)
    fs = w.cad_parts[0]["shape"].faces()
    f0, f1 = min(fs, key=lambda f: f.center().X), max(fs, key=lambda f: f.center().X)
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(f0, 0)])
    w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F_N], f"Vektor [0.0, 0.0, -{F_N}] N", override_faces=[ent(f1, 0)])
    w.waerme_anlegen(Art.TEMP_FLAECHE, 70.0, faces=[ent(f0, 0)])
    w.waerme_anlegen(Art.TEMP_FLAECHE, 70.0, faces=[ent(f1, 0)])
    w.luft_setzen(t_umgebung=70.0)                                  # Umgebung 70 °C: der ganze Stab bleibt bei 70 °C
    return w


wr70 = stab_biegung(40)
check("N18 Prüfliste Rapid: Hinweis „Rapid rechnet den E-Modul nur bei 23 °C“ mit Größenordnung",
      any("E-Modul nur bei 23" in p.text and "69 %" in p.text for p in wr70._pruefpunkte()),
      str([p.text[:90] for p in wr70._pruefpunkte() if "E-Modul" in p.text]))
wr70.on_voxelize()
meldungen.clear()
wr70.on_solve()
res70 = wr70.computed_results
vox = wr70.actors["voxel"][0].mapper.GetInput()
P = np.asarray(vox.points)
uz_r = float(np.mean(np.asarray(res70["displacements"])[P[:, 0] > 100.0 - 0.5 * float(wr70.pitch), 2]))
T70 = float(np.nanmean(np.asarray(res70["nodal_temperature"])))
warn = [w_ for w_ in (res70.get("model_warnings") or []) if "E(T)" in str(w_.get("title", ""))]
th_z = 8e-5 * (70.0 - 23.0) * 5.0                                   # Wärmedehnung in z am Ende (Stirnfläche mittig, z = 5 mm über der Einspannung)
u_23 = -F_N * 100.0 ** 3 / (3 * 2200.0 * I_MM4) + th_z
u_70 = -F_N * 100.0 ** 3 / (3 * 1300.0 * I_MM4) + th_z
check("N18 Rapid: Stab überall 70 °C, Durchbiegung wie Handrechnung mit E(23 °C) (≤ 5 %)", abs(T70 - 70.0) < 0.1 and rel(uz_r, u_23) < 0.05,
      f"T {T70:.2f} °C, u_z Rapid {uz_r:.4f} mm, Hand E(23) {u_23:.4f}, Hand E(70) {u_70:.4f}")
check("N18 Rapid: Modellwarnung „Rapid ohne E(T)“ mit Abweichung ≈ −41 %", len(warn) == 1 and "−41 %" in warn[0]["text"].replace("-", "−"),
      str(warn[0]["text"][:200]) if warn else str(meldungen[:2]))
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "pn", "abs.json"), ""))
wr70.save_project_files(False)
t0 = time.perf_counter()
e18 = praezise_rechnen(os.path.join(work, "pn", "abs", "abs.json"), h_max=4.0)
fe18 = e18.lastfall().felder
xe = e18.netz.knoten
uz_e = float(np.mean(np.asarray(fe18["displacements"])[xe[:, 0] > 100.0 - 1e-6, 2]))
check("N18 Exact: E(70 °C) je Element – Durchbiegung wie Handrechnung mit E(70 °C) (≤ 5 %)", rel(uz_e, u_70) < 0.05,
      f"u_z Exact {uz_e:.4f} mm, Hand E(70) {u_70:.4f} ({time.perf_counter() - t0:.1f} s)")
diff = 100.0 * (abs(uz_r) / abs(uz_e) - 1.0)
check("N18 Größenordnung: Rapid ohne E(T) fällt gegenüber Exact um rund E(70)/E(23) − 1 = −41 % zu klein aus", abs(diff + 41.0) < 6.0,
      f"Rapid/Exact − 1 = {diff:+.1f} % (u_Rapid {uz_r:.4f}, u_Exact {uz_e:.4f} mm)")

print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
print("\nGESAMT:", "ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
