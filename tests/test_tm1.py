# testart: gpu
"""Paket TM1 (Temperaturmodul, Eingabe): Werkstoff mit λ und c, Wärme-Einheiten, Wärme-Randbedingungen auf Flächen
(Anlegen über den Dialog wie im GUI, Baum, Eigenschaftsfeld, Lastfalltabelle, Speichern/Laden, Rückgängig), Bezugs- und
Anfangstemperatur, Prüfliste, altes Projekt unverändert, Mechanik ignoriert die Wärme.
Aufruf: venv/Scripts/python.exe tests/test_tm1.py"""
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QLineEdit, QMessageBox, QPushButton
from PySide6.QtCore import QEvent

app = QApplication(sys.argv)
work = tempfile.mkdtemp(prefix="fem_tm1_")
os.environ["FEM_WERKSTOFF_DATEI"] = os.path.join(work, "werkstoffe_eigene.json")

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


# ---------------------------------------------------------------------------------------------- 1) Einheiten
from src import units as UN

check("Einheiten: 50 W/(m·K) -> 50", UN.intern(50, "LAM") == 50.0, UN.intern(50, "LAM"))
check("Einheiten: 50 W/(m²K) -> 0,05", abs(UN.intern(50, "H") - 0.05) < 1e-15, UN.intern(50, "H"))
check("Einheiten: 10 W -> 10 000", UN.intern(10, "P") == 10000.0, UN.intern(10, "P"))
check("Einheiten: 1000 W/m² -> 1", UN.intern(1000, "Q") == 1.0, UN.intern(1000, "Q"))
check("Einheiten: Rückweg Anzeige", UN.anzeige(0.05, "H") == 50.0 and UN.anzeige(10000.0, "P") == 10.0
      and UN.anzeige(1.0, "Q") == 1000.0, "")
check("Einheiten: Texte", [UN.einheit(a) for a in ("LAM", "H", "Q", "P", "Tc")] == ["W/(m·K)", "W/(m²·K)", "W/m²", "W", "°C"],
      [UN.einheit(a) for a in ("LAM", "H", "Q", "P", "Tc")])
check("Einheiten: Wärmeeinheiten bleiben im Meter-System", (UN.setze({"laenge": "m"}), UN.einheit("H"), UN.zuruecksetzen())[1]
      == "W/(m²·K)")

# ---------------------------------------------------------------------------------------------- 2) Bibliothek, Prüfung
from src import materials as MT

rohdaten = json.load(open(MT._MITGELIEFERT, encoding="utf-8"))["kategorien"]
alle = {n: w for k in rohdaten.values() for n, w in k.items()}
db = {n: w for k in MT.bibliothek().values() for n, w in k.items() if not w.get("eigen")}
fehlt = [n for n in alle if not (db[n].get("lam", 0) > 0 and db[n].get("c", 0) > 0 and str(alle[n].get("lam_quelle", "")).strip())]
check("Bibliothek: jeder Werkstoff hat lam, c und lam_quelle", not fehlt and len(alle) == 28, f"{len(alle)} Werkstoffe, fehlt: {fehlt}")
check("Bibliothek: Werte im erlaubten Bereich", all(0 < w["lam"] < 2000 and 0 < w["c"] < 1e5 for w in db.values()), "")
check("Bibliothek: Baustahl 54 / 440, Aluminium 190 / 910",
      db["Baustahl (S235JR)"]["lam"] == 54.0 and db["Baustahl (S235JR)"]["c"] == 440.0
      and db["Aluminium (Standard)"]["lam"] == 190.0 and db["Aluminium (Standard)"]["c"] == 910.0, "")
check("Bibliothek: Quellen nennen die Norm", "1993-1-2" in alle["Baustahl (S235JR)"]["lam_quelle"]
      and "1999-1-2" in alle["Aluminium (Standard)"]["lam_quelle"] and "10088-1" in alle["Edelstahl (V2A/V4A)"]["lam_quelle"], "")
for name, bad in (("lam 0", {"lam": 0.0}), ("lam 2000", {"lam": 2000.0}), ("lam negativ", {"lam": -1.0}),
                  ("c 0", {"c": 0.0}), ("c 1e5", {"c": 1e5})):
    try:
        MT.eigenen_speichern("Test" + name, {"E": 1000.0, "nu": 0.3, "rho": 1.0, **bad})
        check(f"Prüfung: {name} wird abgelehnt", False)
    except ValueError as e:
        check(f"Prüfung: {name} wird abgelehnt", "Ungültiger Wert" in str(e), str(e)[:60])
MT.eigenen_speichern("TM1-Eigen", {"E": 1000.0, "nu": 0.3, "rho": 1.0, "lam": 12.5, "c": 777.0})
eig = {n: w for k in MT.bibliothek().values() for n, w in k.items()}["TM1-Eigen"]
check("Eigener Werkstoff: lam und c gespeichert und gelesen", eig["lam"] == 12.5 and eig["c"] == 777.0, f"{eig.get('lam')} {eig.get('c')}")

# ---------------------------------------------------------------------------------------------- 3) Kennungen
from src.bc_arten import Art, WAERMEARTEN, art_aus_text, typ_von_art, TEXTE, schrittzahl

check("Kennungen: fünf Wärmearten (TM6: dazu Strahlung), Typ thermal", len(WAERMEARTEN) == 5 and all(typ_von_art(a) == "thermal" for a in WAERMEARTEN), "")
check("Kennungen: Text -> Art", all(art_aus_text("thermal", TEXTE[a]) is a for a in WAERMEARTEN), "")
check("Kennungen: Lastschritte erlaubt", schrittzahl([{"type": "thermal", "art": Art.TEMP_FLAECHE, "value": 80.0,
                                                          "schritte": {"1": 0.5, "2": 1.0}, "subtype": ""}]) == 2, "")

# ---------------------------------------------------------------------------------------------- 4) Oberfläche
import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
from src.geometry.importer import face_to_polydata
from build123d import Box, Cylinder, Pos, Compound, export_step

plate = Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10)
pin = Pos(30, 0, 0) * Cylinder(5.9, 30)
step_path = os.path.join(work, "baugruppe.step")
export_step(Compound([plate, pin]), step_path)
meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0

w = M.MainWindow()
w.on_import_cad(step_path)
check("Import: 2 Bauteile", len(w.cad_parts) == 2, len(w.cad_parts))
check("Standard: Bezugstemperatur 23 °C, keine Anfangstemperaturen", w._bezugstemperatur() == 23.0 and not w.part_t0, "")
check("Band: Wärme-Gruppe mit dem Knopf „Wärme definieren“ (TB2: ein Fenster statt Menü) und dem Knopf „Umgebung (Luft)“, Bezugsknopf im Werkstoff-Band",
      len(w.waerme_btns) == 1 and "definieren" in w.waerme_btn.text() and w.waerme_btn.menu() is None
      and "Luft" in w.waerme_luft_btn.text() and not hasattr(w, "temp_btn") and "23" in w.bezug_btn.text(), w.bezug_btn.text())


def ent(f, i):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


faces = w.cad_parts[0]["shape"].faces()
f_xmin = min(faces, key=lambda f: f.center().X)
f_xmax = max(faces, key=lambda f: f.center().X)
f_ymax = max(faces, key=lambda f: f.center().Y)
f_zmax = max(faces, key=lambda f: f.center().Z)

# Dialog wie im GUI: exec wird ersetzt, trägt die Eingaben in die echten Felder des Dialogs ein und bestätigt
eingabe = {}
dialoge = {}                                  # Dialog je Art-Nummer (TM6: Richtwerte nur bei Konvektion und Strahlung)


def fake_exec(self):
    if self.windowTitle() == "Wärme definieren":
        combo = self.findChildren(QComboBox)[0]
        combo.setCurrentIndex(eingabe["i"])
        edits = self.findChildren(QLineEdit)
        edits[0].setText(eingabe["wert"])
        if "t" in eingabe:
            edits[1].setText(eingabe["t"])
        eingabe["dialog"] = self
        dialoge[eingabe["i"]] = self
        return QDialog.Accepted
    return QDialog.Accepted


QDialog.exec = fake_exec


def legen(flaeche, i, wert, t=None):
    eingabe.clear()
    eingabe.update(i=i, wert=wert, **({} if t is None else {"t": t}))
    w.selected_faces = [ent(flaeche, 0)]
    w.on_apply_waerme(i)
    app.processEvents()


def baumtexte():
    return [w.setup_model.item(r, 0).text() for r in range(w.setup_model.rowCount())]


n0 = len(w.bcs)
legen(f_xmin, 0, "80")
legen(f_xmax, 1, "10", "20")
legen(f_ymax, 2, "25")
legen(f_zmax, 3, "1000")
th = [b for b in w.bcs if b.get("type") == "thermal"]
check("Dialog: vier Wärme-Randbedingungen angelegt", len(th) == 4 and len(w.bcs) == n0 + 4, f"{len(th)}")
check("Dialog: Arten", [b["art"] for b in th] == [Art.TEMP_FLAECHE, Art.KONVEKTION, Art.WAERMESTROM, Art.WAERMESTROMDICHTE],
      [str(b["art"]) for b in th])
check("Dialog: interne Werte (°C, mW/(mm²K), mW, mW/mm²)",
      th[0]["value"] == 80.0 and abs(th[1]["value"] - 0.01) < 1e-15 and th[2]["value"] == 25000.0 and th[3]["value"] == 1.0
      and th[1]["t_umgebung"] == 20.0, [b["value"] for b in th])
texte = baumtexte()
check("Baum: Zeilen mit Symbol-Text", any(t == "Wärme [T = 80 °C]" for t in texte)
      and any(t == "Wärme [h = 10 W/(m²·K), T∞ = 20 °C]" for t in texte) and any(t == "Wärme [P = 25 W]" for t in texte)
      and any(t == "Wärme [q = 1000 W/m²]" for t in texte), str([t for t in texte if t.startswith("Wärme")]))
check("Baum: Randbedingungen mit Flächen und Markierung", all(b.get("faces") and b["key"] in w.actors for b in th), "")
check("Konvektion: Richtwerte im Dialog", dialoge[1].findChildren(QComboBox)[1].count() == 4, "")
meldungen.clear()
w.selected_faces = [ent(f_xmin, 0)]
eingabe.clear()
eingabe.update(i=1, wert="0", t="20")
w.on_apply_waerme(1)
check("Dialog: Konvektion mit h = 0 wird abgelehnt", len([b for b in w.bcs if b.get("type") == "thermal"]) == 4
      and any("größer als 0" in m[2] for m in meldungen), str(meldungen[-1:]))
eingabe.clear()
eingabe.update(i=2, wert="0")
w.on_apply_waerme(2)
check("Dialog: Heizleistung 0 wird abgelehnt", len([b for b in w.bcs if b.get("type") == "thermal"]) == 4, "")
try:
    w.waerme_anlegen(Art.TEMP_FLAECHE, -300.0, faces=[ent(f_xmin, 0)])
    check("Temperatur unter dem absoluten Nullpunkt wird abgelehnt", False)
except ValueError as e:
    check("Temperatur unter dem absoluten Nullpunkt wird abgelehnt", "Bereich" in str(e), str(e)[:50])
w.clear_selection()

# Mechanik sieht die Wärme nie; Wärmeliste hat sie
check("Mechanik: _bcs_for_load_case ohne Wärme", all(b.get("type") != "thermal" for b in w._bcs_for_load_case(1)), "")
check("Wärmerechnung: 4 Wärme-Randbedingungen im Lastfall 1", len(w._waerme_bcs_fuer_lastfall(1)) == 4, "")

# Eigenschaftsfeld: Baumzeile wählen, Wert ändern, Anwenden
key_h = th[1]["key"]
row = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r, 0).data() == key_h)
w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
app.processEvents()
app.sendPostedEvents(None, QEvent.DeferredDelete)
pw = w.prop_layout.parentWidget()
edits = [e for e in pw.findChildren(QLineEdit)]
combos = [c for c in pw.findChildren(QComboBox)]
check("Eigenschaftsfeld: Art, Wert, Richtwerte, Umgebungstemperatur",
      len(combos) >= 2 and combos[0].currentIndex() == 1 and edits[0].text() == "10" and edits[1].text() == "20",
      f"{[c.currentIndex() for c in combos]} {[e.text() for e in edits]}")
edits[0].setText("25")
edits[1].setText("30")
next(b for b in pw.findChildren(QPushButton) if b.text() == "Anwenden").click()
app.processEvents()
bc_h = next(b for b in w.bcs if b.get("key") == key_h)
check("Eigenschaftsfeld: Anwenden ändert h und T∞", abs(bc_h["value"] - 0.025) < 1e-15 and bc_h["t_umgebung"] == 30.0
      and any(t == "Wärme [h = 25 W/(m²·K), T∞ = 30 °C]" for t in baumtexte()), f"{bc_h['value']} {bc_h['t_umgebung']}")
check("Eigenschaftsfeld: Zahl der Randbedingungen bleibt", len([b for b in w.bcs if b.get("type") == "thermal"]) == 4, "")

# Lastfalltabelle: Wert je Lastfall, 0 = aus
bc_t = th[0]
w.bcs[w.bcs.index(bc_t)]["load_cases"] = {"1": 80.0, "2": 0.0}
w._extra_case_columns = 2
w._sync_load_case_columns()
app.processEvents()
r_t = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r, 0).data() == bc_t["key"])
zellen = [w.setup_model.item(r_t, c).text() if w.setup_model.item(r_t, c) is not None else None for c in (1, 2)]
check("Lastfalltabelle: Zelle je Lastfall (80 / 0)", zellen == ["80", "0"], str(zellen))
w.setup_model.item(r_t, 2).setText("50")
app.processEvents()
check("Lastfalltabelle: Eingabe 50 in LF 2 gespeichert", float(bc_t["load_cases"].get("2", -1)) == 50.0, str(bc_t.get("load_cases")))
check("Lastfalltabelle: LF 1 und LF 2 liefern Temperatur 80 bzw. 50",
      [b["value"] for b in w._waerme_bcs_fuer_lastfall(1) if b["art"] == Art.TEMP_FLAECHE] == [80.0]
      and [b["value"] for b in w._waerme_bcs_fuer_lastfall(2) if b["art"] == Art.TEMP_FLAECHE] == [50.0], "")
bc_t["load_cases"]["2"] = 0.0
check("Lastfalltabelle: 0 = aus", not [b for b in w._waerme_bcs_fuer_lastfall(2) if b["art"] == Art.TEMP_FLAECHE], "")
bc_t.pop("load_cases")
w._extra_case_columns = 0
w._sync_load_case_columns()

# Konvektion: h je Lastfall (T∞ bleibt)
bc_h["load_cases"] = {"1": 0.025, "2": 0.05}      # Tabellenwerte stehen intern (mW/(mm²K))
c2 = [b for b in w._waerme_bcs_fuer_lastfall(2) if b["art"] == Art.KONVEKTION][0]
check("Konvektion: h je Lastfall, T∞ bleibt", abs(c2["value"] - 0.05) < 1e-12 and c2["t_umgebung"] == 30.0, f"{c2['value']}")
bc_h.pop("load_cases")

# Lastschritte: Faktor wie Lasten
bc_q = th[3]
bc_q["schritte"] = {"1": 0.5, "2": 1.0}
check("Lastschritte: Zahl der Schritte aus Wärme-Faktoren", w.schrittzahl_modell() == 2, w.schrittzahl_modell())
bc_q.pop("schritte")

# Prüfliste
# TW1 (N15): der Standardwerkstoff hat jetzt λ, c, α – dann gibt es keinen Punkt „λ fehlt“ (der alte Standard ohne Wärmewerte
# erzeugt ihn wie zuvor; die Prüfungen unten laufen mit diesem alten Werkstoff)
pl0 = w._pruefpunkte()
check("Standardwerkstoff hat λ: kein Punkt „Wärmeleitfähigkeit fehlt“ (TW1, N15)",
      (w.material.get("lam") or 0) > 0 and not any("Wärmeleitfähigkeit" in p.text for p in pl0),
      str([p.text[:60] for p in pl0][:3]))
material_standard = dict(w.material)
w.material = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}
pl = w._pruefpunkte()
txt = [p.text for p in pl]
# TR1 hat den Hinweis „Temperaturverteilung in Rapid folgt“ durch die Prüfungen der Wärmerechnung ersetzt (wie TM2 in
# Exact); nur Wärme-Randbedingungen = reine Temperaturrechnung (kein „Keine Lagerung“/„Keine Last“)
check("Prüfliste Rapid (seit TR1): kein Hinweis „Rapid folgt“, dafür „λ fehlt“ mit Handgriff „Werkstoff öffnen“",
      not any("Rapid folgt" in t for t in txt)
      and any("Wärmeleitfähigkeit" in p.text and p.beheben and p.beheben[0] == "Werkstoff öffnen" for p in pl), str(txt[:3]))
check("Prüfliste Rapid, nur Wärme (seit TR1): kein „Keine Lagerung“, kein „Keine Last“",
      not any("Keine Lagerung" in t or "Keine Last" in t for t in txt), str(txt))
w.set_modus("praezise")
pl2 = w._pruefpunkte()
# TM2 hat den Hinweis „wird noch nicht gerechnet“ durch die Prüfungen der Wärmerechnung ersetzt (λ fehlt → Fehler mit Handgriff)
check("Prüfliste Exact (seit TM2): kein „noch nicht gerechnet“, dafür „λ fehlt“ mit Handgriff „Werkstoff öffnen“",
      not any("noch nicht gerechnet" in p.text for p in pl2)
      and any("Wärmeleitfähigkeit" in p.text and p.beheben and p.beheben[0] == "Werkstoff öffnen" for p in pl2),
      str([p.text[:50] for p in pl2][:3]))
w.set_modus("schnell")
w.material = material_standard

# Bezugs- und Anfangstemperatur
check("Bezugstemperatur setzen", w.setze_bezugstemperatur(30.0) and w._bezugstemperatur() == 30.0 and "30" in w.bezug_btn.text(), "")
check("Anfangstemperatur: Standard = Bezug", w._anfangstemperatur(0) == 30.0, "")
w.setze_anfangstemperatur(1, 45.0)
check("Anfangstemperatur je Bauteil", w._anfangstemperatur(1) == 45.0 and w._anfangstemperatur(0) == 30.0, "")
try:
    w.setze_bezugstemperatur(-400.0)
    check("Bezugstemperatur unter 0 K wird abgelehnt", False)
except ValueError:
    check("Bezugstemperatur unter 0 K wird abgelehnt", True)

# Bauteil-Eigenschaften: λ, c, Anfangstemperatur, Text ΔT
w._show_part_properties(0)
app.sendPostedEvents(None, QEvent.DeferredDelete)
labels = [lb.text() for lb in w.prop_layout.parentWidget().findChildren(type(w.prop_label))]
check("Bauteilfeld: λ und c aus dem Werkstoff", any("Wärmeleitfähigkeit λ" in t for t in labels), str([t for t in labels if "Wärme" in t]))
check("Bauteilfeld: ΔT als „des Bauteils, nur Wärmedehnung“ beschriftet (TB2, N55)", any("Temperaturänderung ΔT des Bauteils, nur Wärmedehnung" in t for t in labels), str([t for t in labels if "ΔT" in t]))

# Speichern und Laden
proj = os.path.join(work, "proj.json")
data = w._collect_project_data("m.step")
check("Projekt: Wärme-Randbedingungen und Bezug/Anfang gespeichert",
      sum(1 for b in data["bcs"] if b["type"] == "thermal") == 4 and data["waerme"]["bezugstemperatur"] == 30.0
      and data["waerme"]["anfangstemperatur"] == {"1": 45.0}, str(data.get("waerme")))
check("Projekt: Konvektion mit T∞ gespeichert", any(b.get("t_umgebung") == 30.0 for b in data["bcs"] if b["type"] == "thermal"), "")
dialog_antwort = {}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "p", "p.json"), ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (dialog_antwort["open"], ""))
os.makedirs(os.path.join(work, "p"), exist_ok=True)
QMessageBox.clickedButton = lambda self: [b for b in self.buttons() if b.text().startswith("Nur")][0] if self.buttons() else None
w.on_save_project()
gespeichert = os.path.join(work, "p", "p", "p.json")
if not os.path.exists(gespeichert):
    gespeichert = os.path.join(work, "p", "p.json")
check("Speichern: Projektdatei da", os.path.exists(gespeichert), gespeichert)
vor = json.dumps([{k: b[k] for k in ("art", "value", "subtype", "t_umgebung", "hashes") if k in b} for b in w.bcs
                  if b.get("type") == "thermal"], sort_keys=True)
w2 = M.MainWindow()
w2.load_project_file(gespeichert)
app.processEvents()
nach = json.dumps([{k: b[k] for k in ("art", "value", "subtype", "t_umgebung", "hashes") if k in b} for b in w2.bcs
                   if b.get("type") == "thermal"], sort_keys=True)
check("Laden: vier Wärme-Randbedingungen, gleiche Werte", len([b for b in w2.bcs if b.get("type") == "thermal"]) == 4
      and vor == nach, f"{len(w2.bcs)}")
check("Laden: Bezug 30 °C, Anfangstemperatur Bauteil 2 = 45 °C", w2._bezugstemperatur() == 30.0 and w2._anfangstemperatur(1) == 45.0
      and w2._anfangstemperatur(0) == 30.0, f"{w2._bezugstemperatur()} {w2.part_t0}")
# WB1 (N70): die Anfangstemperatur des Bauteils steht seitdem als eigene Zeile `wteil_t0_1` im Baum – gezählt werden die vier
# Wärme-Randbedingungen (Schlüssel `bc_…`), die Zeile der Anfangstemperatur wird zusätzlich geprüft
_zeilen2 = [(str(w2.setup_model.item(r, 0).data()), w2.setup_model.item(r, 0).text()) for r in range(w2.setup_model.rowCount())]
check("Laden: Baumzeilen und Markierungen", sum(1 for k, t in _zeilen2 if k.startswith("bc_") and t.startswith("Wärme [")) == 4
      and any(k == "wteil_t0_1" and "45 °C" in t for k, t in _zeilen2)
      and all(b["key"] in w2.actors for b in w2.bcs if b.get("type") == "thermal"), str([t for k, t in _zeilen2 if t.startswith("Wärme [")]))
w2.close()

# Rückgängig / Wiederholen
w.ru_verlauf()
n_ru = len(w._ru_undo)
bc_loesch = th[2]
w.setup_tree.setCurrentIndex(w.setup_model.index(next(r for r in range(w.setup_model.rowCount())
                                                       if w.setup_model.item(r, 0).data() == bc_loesch["key"]), 0))
w.on_delete_bc()
app.processEvents()
check("Löschen: Wärme-Randbedingung entfernt, Zeile weg",
      len([b for b in w.bcs if b.get("type") == "thermal"]) == 3 and "Wärme [P = 25 W]" not in baumtexte(), "")
check("Löschen: gebucht", len(w._ru_undo) == n_ru + 1 and "Randbedingung gelöscht" in w.ru_verlauf()[0][-1], str(w.ru_verlauf()[0][-1:]))
w.ru_rueckgaengig()
app.processEvents()
check("Rückgängig: Randbedingung zurück mit Fläche und Zeile", len([b for b in w.bcs if b.get("type") == "thermal"]) == 4
      and "Wärme [P = 25 W]" in baumtexte() and all(b["key"] in w.actors for b in w.bcs if b.get("type") == "thermal"), "")
w.ru_wiederholen()
app.processEvents()
check("Wiederholen: wieder gelöscht", len([b for b in w.bcs if b.get("type") == "thermal"]) == 3, "")
w.ru_rueckgaengig()
app.processEvents()
vorher_bezug = w._bezugstemperatur()
w.setze_bezugstemperatur(40.0)
app.processEvents()
w.ru_rueckgaengig()
app.processEvents()
check("Rückgängig: Bezugstemperatur", w._bezugstemperatur() == vorher_bezug, f"{w._bezugstemperatur()}")
w.ru_wiederholen()
check("Wiederholen: Bezugstemperatur", w._bezugstemperatur() == 40.0, f"{w._bezugstemperatur()}")

# Werkstoffdialog: zwei Felder, Übernahme in den Werkstoff, Speichern als eigener Werkstoff
check("Werkstoffdialog: Felder λ und c vorhanden (Quelltext)", "Wärmeleitfähigkeit λ (W/(m·K)):" in open(
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "fenster", "bauteile.py"), encoding="utf-8").read(), "")
from src.fenster.bauteile import BauteileMixin
from src.ui.input_check import parse_number


class _Feld:
    def __init__(self, t):
        self._t = t

    def text(self):
        return self._t


class _Haken:
    def isChecked(self):
        return False


v = BauteileMixin._material_aus_feldern(_Feld("210000"), _Feld("0.3"), _Feld("7.85"), _Feld("235"), _Feld(""), _Haken(),
                                        _Feld("12"), _Feld("54"), _Feld("440"))
check("Werkstoffdialog: Felder -> Werkstoff (λ, c)", v.get("lam") == 54.0 and v.get("c") == 440.0 and abs(v["alpha"] - 1.2e-5) < 1e-12, str(v))
v = BauteileMixin._material_aus_feldern(_Feld("210000"), _Feld("0.3"), _Feld("7.85"), _Feld("235"), _Feld(""), _Haken(),
                                        _Feld(""), _Feld(""), _Feld(""))
check("Werkstoffdialog: leere Felder = nicht angegeben", "lam" not in v and "c" not in v, str(v))
try:
    BauteileMixin._material_aus_feldern(_Feld("210000"), _Feld("0.3"), _Feld("7.85"), _Feld("235"), _Feld(""), _Haken(),
                                        _Feld(""), _Feld("5000"), _Feld(""))
    check("Werkstoffdialog: λ = 5000 wird abgelehnt", False)
except ValueError:
    check("Werkstoffdialog: λ = 5000 wird abgelehnt", True)

# Mechanik rechnet mit Wärme-Randbedingungen genau wie ohne (kleine Rechnung)
w3 = M.MainWindow()
w3.on_import_cad(step_path)
fs = w3.cad_parts[0]["shape"].faces()
fa = min(fs, key=lambda f: f.center().X)
fb = max(fs, key=lambda f: f.center().X)
w3._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(fa, 0)])
w3._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0], "Vektor [0.0, 0.0, -500.0] N",
                          override_faces=[ent(fb, 0)])
w3.material = {"E": 70000.0, "nu": 0.34, "rho": 2.7, "lam": 200.0}    # λ: seit TR1 rechnet Rapid die Wärme mit
w3.res_spinbox.setValue(20)
w3.cut_cell_checkbox.setChecked(False)
w3.on_voxelize()
w3.on_solve()
u_ohne = np.array(w3.computed_displacements).copy()
w3.waerme_anlegen(Art.TEMP_FLAECHE, 80.0, faces=[ent(max(fs, key=lambda f: f.center().Z), 0)])
w3.waerme_anlegen(Art.KONVEKTION, 10.0, 20.0, faces=[ent(max(fs, key=lambda f: f.center().Y), 0)])
# Seit TR2 (v5.3.29) wirkt das berechnete Temperaturfeld als Wärmedehnung in der Mechanik (Doku 47 „Temperaturfeld“) – die
# Annahme „Wärme ändert die Mechanik nie“ (TM1/TR1) gilt nicht mehr. Ohne α (hier nicht gesetzt) meldet die Rechnung das klar
# (kein stilles Nullergebnis), mit α ändert sich die Verformung gegenüber der Rechnung ohne Wärme.
meldungen.clear()
w3._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))   # Fehlerdialog mitschreiben
w3.on_solve()
txt_a = " ".join(str(m) for m in meldungen)
check("Mechanik mit Wärme-Randbedingungen, Werkstoff ohne α: klare Meldung statt stillem Ergebnis",
      "Wärmeausdehnungskoeffizient α" in txt_a, txt_a[:160])
w3.material = dict(w3.material, alpha=23e-6)
w3.on_solve()
u_mit = np.array(w3.computed_displacements)
check("Mechanik mit Wärme-Randbedingungen und α: Wärmedehnung wirkt (Verschiebung ändert sich, gleiche Form)",
      u_ohne.shape == u_mit.shape and np.abs(u_ohne).max() > 0 and not np.allclose(u_ohne, u_mit, rtol=1e-6, atol=1e-9)
      and "temperatur_feld" in (w3.computed_results or {}), f"max ohne {np.abs(u_ohne).max():.4e}, mit {np.abs(u_mit).max():.4e}")
# TM2: der Exact-Auftrag führt die Wärme getrennt (auftrag.waerme, eigene Wärmerechnung); die Mechanik
# (auftrag.randbedingungen) sieht sie weiterhin nie
from src.praezise.auftrag import auftrag_aus_projekt                                          # noqa: E402
a3 = auftrag_aus_projekt(w3._praezise_daten())
check("Mechanik: Wärme-Randbedingungen nicht in der Liste der Mechanik, auch nicht im Exact-Auftrag (dort getrennt)",
      all(b.get("type") != "thermal" for b in w3._mechanik_bcs()) and any(b.get("type") == "thermal" for b in w3.bcs)
      and all(r.typ != "thermal" for r in a3.randbedingungen) and len(a3.waerme) == 2, f"{len(a3.waerme)} Wärme")
w3.close()

# Altes Projekt lädt unverändert (Projekt ohne „waerme“, ohne Wärme-Randbedingungen)
alt_pfad = r"<Referenzordner>\P18_Schnapphaken"
alt_json = None
if os.path.isdir(alt_pfad):
    for dp, _, fn in os.walk(alt_pfad):
        for f in fn:
            if f.endswith(".json") and alt_json is None:
                try:
                    d_ = json.load(open(os.path.join(dp, f), encoding="utf-8"))
                    if isinstance(d_, dict) and "bcs" in d_ and "cad_path" in d_:
                        alt_json = os.path.join(dp, f)
                except Exception:
                    pass
if alt_json:
    w4 = M.MainWindow()
    meldungen.clear()
    w4.load_project_file(alt_json)
    app.processEvents()
    check("Altes Projekt (P18): lädt, Bezug 23 °C, keine Wärme-Randbedingungen",
          len(w4.cad_parts) >= 1 and w4._bezugstemperatur() == 23.0 and not w4.part_t0
          and not [b for b in w4.bcs if b.get("type") == "thermal"] and "waerme" not in w4._collect_project_data(""),
          f"{len(w4.cad_parts)} Bauteile, {len(w4.bcs)} Randbedingungen")
    w4.close()
else:
    check("Altes Projekt (P18) nicht vorhanden – Ersatz: Projekt ohne waerme-Schlüssel", "waerme" not in
          M.MainWindow()._collect_project_data(""), "")

w.close()
print("\nGESAMT:", "ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
