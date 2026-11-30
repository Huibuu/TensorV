# testart: gpu
"""Paket TB2 (Temperaturbedienkonzept 2, Befunde N16, N54, N55, N56, N59, N60, N61, N62 der Nutzerprüfung NP1, v5.3.72).

Entscheid: EIN Fenster „Wärme definieren“ (Wirkt auf: Fläche oder ganzes Bauteil), Bezugstemperatur nur im
Werkstoff-Band, Wärmeflächen violett mit Farblegende, Ergebnisbild und Skala nur in Rechnen/Ergebnisse/Bericht, konstantes
Temperaturfeld mit fester Spanne und Hinweis, „Keine Wärmezufuhr“ schon in der Prüfliste.

Arbeitet an einer Kopie des Beispiels Kühlkörper (altes Projektformat = Migration).
Aufruf: venv/Scripts/python.exe tests/test_tb2.py [--ohne-rechnung]"""
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLabel, QLineEdit, QMessageBox

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge
from src.bc_arten import Art
from src.fenster.reiter import DOCK_SEITE

ok = True
T0 = time.perf_counter()
MIT_RECHNUNG = "--ohne-rechnung" not in sys.argv
OUT = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(OUT, exist_ok=True)


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def pump(n=8):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
QDialog.exec = lambda self: QDialog.Accepted


def kk_fenster():
    """Fenster mit einer Arbeitskopie des Beispiels Kühlkörper (altes Projektformat)."""
    tmp = tempfile.mkdtemp(prefix="tb2_")
    ziel = os.path.join(tmp, "kk")
    shutil.copytree(os.path.join(ROOT, "beispiele", "kuehlkoerper"), ziel)
    w = M.MainWindow()
    w.resize(1600, 950)
    w._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))
    w._restoring_autosave = True
    w.load_project_file(os.path.join(ziel, "Kuehlkoerper.json"))
    w._restoring_autosave = False
    w.project_file = None
    w.setWindowModified(False)
    pump(10)
    return w


def foto(w, name):
    pump(6)
    try:
        w.grab().save(os.path.join(OUT, f"TB2_{name}.png"))
    except Exception:                                      # noqa: BLE001
        pass


def waehle_bauteil(w, pi):
    r = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == f"part_{pi}")
    w.setup_tree.setCurrentIndex(w.setup_model.index(r, 0))
    pump(6)


def texte(f):
    return [x.text() for x in f.findChildren(QLabel)]


# ---------------------------------------------------------------------------------------------- 1) Bänder: ein Ort
print("== 1 Bänder: ein Ort für Wärme", flush=True)
w = kk_fenster()
w.show()
check("Altprojekt (Beispiel Kühlkörper) lädt: 2 Bauteile, Konvektion, Quelle 10 W, Kontakt mit h_c",
      len(w.cad_parts) == 2 and any(b.get("type") == "thermal" for b in w.bcs)
      and abs(sum(w.part_quelle.values()) - 10000.0) < 1e-6 and any(c.get("h_c") for c in w.contacts),
      f"{len(w.cad_parts)} Bauteile, Quellen {w.part_quelle}")
check("N55: Knopf „Temperatur“ im Werkstoff-Band entfällt, „Bezug 23 °C“ bleibt der einzige Ort der Bezugstemperatur",
      not hasattr(w, "temp_btn") and "23" in w.bezug_btn.text(), w.bezug_btn.text())
check("N16: Gruppe Wärme = Knopf „Wärme definieren“ (kein Menü) + „Umgebung (Luft)“; die alte Menü-Liste ist weg",
      "definieren" in w.waerme_btn.text() and w.waerme_btn.menu() is None and "Luft" in w.waerme_luft_btn.text()
      and not hasattr(w, "waerme_menu") and not hasattr(w, "waerme_bezug_aktion"), "")
alle_knoepfe = {b.text().replace("\n", " ") for b in w.findChildren(type(w.waerme_btn))}
check("Namen ohne Doppelung: höchstens ein Knopf „Temperatur“ allein im ganzen Band-System (keiner)",
      sum(1 for t in alle_knoepfe if t.strip() == "Temperatur") == 0, str(sorted(t for t in alle_knoepfe if "emperatur" in t or "Bezug" in t)))

# ---------------------------------------------------------------------------------------------- 2) Fenster „Wärme definieren“
print("== 2 Fenster Wärme definieren", flush=True)
w.set_reiter(2)
w.clear_selection()
waehle_bauteil(w, 1)
f = w.on_apply_waerme()                                        # kein Flächen, Bauteil gewählt → Ganzes Bauteil
pump(6)
cmb = [c for c in f.findChildren(QComboBox)]
ziel_c = next(c for c in cmb if c.count() == 2 and c.itemText(0).startswith("Fläche"))
check("Auto: nur Bauteil gewählt, keine Fläche → „Wirkt auf“ = Ganzes Bauteil", ziel_c.currentIndex() == 1, ziel_c.currentText())
bt_c = next(c for c in cmb if c.count() == 3 and c.itemText(0).startswith("Wärmequelle"))   # WB1: dritte Art „Temperatur halten“
check("Bauteil-Arten: „Wärmequelle im Bauteil (W)“ und „Temperaturänderung ΔT … (nur Wärmedehnung)“",
      bt_c.itemText(0) == "Wärmequelle im Bauteil (W)" and "nur Wärmedehnung" in bt_c.itemText(1), str([bt_c.itemText(i) for i in range(2)]))
bauteil_c = next(c for c in cmb if c.count() == 2 and c.itemText(0) == "Kühlkörper")
check("Bauteil-Auswahl im Fenster steht auf dem im Baum gewählten Bauteil (Leistungsbaustein)", bauteil_c.currentText() == "Leistungsbaustein", bauteil_c.currentText())
wert = next(e for e in f.findChildren(QLineEdit) if e.isVisible() or True)
felder = [e for e in f.findChildren(QLineEdit)]
val = next(e for e in felder if e.text() == "10")
check("Wärmequelle: Feld zeigt den vorhandenen Wert 10 W des Bausteins (N60: im Fenster auffindbar)", val is not None, val.text())
val.setText("7")
check("Anwenden legt die Wärmequelle 7 W an (Bauteil Leistungsbaustein)", f.anwenden() and abs(w.part_quelle.get(1, 0.0) - 7000.0) < 1e-6, str(w.part_quelle))
bt_c.setCurrentIndex(1)
pump(4)
val = next(e for e in f.findChildren(QLineEdit) if e.text() in ("0", "0.0"))
val.setText("25")
check("ΔT 25 K anlegen (nur Wärmedehnung): Randbedingung „Temperaturänderung“ am Bauteil",
      f.anwenden() and w._temperatur_bc(1) is not None and abs(float(w._temperatur_bc(1)["value"]) - 25.0) < 1e-9, "")
w.setze_bauteil_temperatur(1, 0.0)
w.setze_bauteil_quelle(1, 10.0)
f.abbrechen_und_schliessen()
pump(4)
# Fläche gewählt → Fläche, fünf neue Namen
fl = min(w.cad_parts[0]["shape"].faces(), key=lambda x: x.center().Z)
w.selected_faces = [{"face": fl, "hash": M.face_hash(fl), "mesh": __import__("src.geometry.importer", fromlist=["x"]).face_to_polydata(fl), "part_idx": 0}]
f = w.on_apply_waerme()
pump(6)
cmb = [c for c in f.findChildren(QComboBox)]
ziel_c = next(c for c in cmb if c.count() == 2 and c.itemText(0).startswith("Fläche"))
art_c = next(c for c in cmb if c.count() == 5 and "Temperatur" in c.itemText(0))
check("Auto: Fläche gewählt → „Wirkt auf“ = Fläche; fünf Flächenarten in Alltagssprache",
      ziel_c.currentIndex() == 0 and [art_c.itemText(i) for i in range(5)] == [
          "Fläche auf Temperatur halten (°C)", "Wärmeabgabe an Luft/Wasser (Konvektion)", "Heizleistung auf der Fläche (W)",
          "Wärmestrom auf der Fläche (W/m²)", "Wärmeabstrahlung (Emissionsgrad, Umgebungstemperatur)"], str([art_c.itemText(i) for i in range(5)]))
n0 = len([b for b in w.bcs if b.get("type") == "thermal"])
val = next(e for e in f.findChildren(QLineEdit) if e.placeholderText() == "Wert eingeben")
val.setText("60")
check("Fläche auf 60 °C halten über das Fenster: neue Wärme-Randbedingung",
      f.anwenden() and len([b for b in w.bcs if b.get("type") == "thermal"]) == n0 + 1
      and any(b.get("art") == Art.TEMP_FLAECHE.value and abs(float(b["value"]) - 60.0) < 1e-9 for b in w.bcs), "")
foto(w, "nachher_dialog_flaeche")
try:
    f.grab().save(os.path.join(OUT, "TB2_nachher_dialog_flaeche_fenster.png"))
except Exception:                                          # noqa: BLE001
    pass
ziel_c.setCurrentIndex(1)
pump(4)
try:
    f.grab().save(os.path.join(OUT, "TB2_nachher_dialog_bauteil_fenster.png"))
except Exception:                                          # noqa: BLE001
    pass
f.abbrechen_und_schliessen()
w.clear_selection()
w.bcs[:] = [b for b in w.bcs if not (b.get("art") == Art.TEMP_FLAECHE.value)]
w._refresh_load_case_labels()
f = w.on_apply_waerme(0)                                   # alte Form des Aufrufs: Zahl = Flächenart
cmb = [c for c in f.findChildren(QComboBox)]
check("on_apply_waerme(0) öffnet weiter auf „Fläche“ (Aufruf wie bisher)", next(c for c in cmb if c.count() == 2 and c.itemText(0).startswith("Fläche")).currentIndex() == 0, "")
f.abbrechen_und_schliessen()

# ---------------------------------------------------------------------------------------------- 3) Prüfliste (N61)
print("== 3 Prüfliste: Keine Wärmezufuhr / Keine Last", flush=True)
pl = w._pruefpunkte()
check("Mit Wärmequelle 10 W: weder „Keine Wärmezufuhr“ noch „Keine Last“ (Wärmedehnung ist die Last)",
      not any("Keine Wärmezufuhr" in p.text for p in pl) and not any(p.text.startswith("Keine Last") for p in pl),
      str([p.text[:50] for p in pl]))
w.setze_bauteil_quelle(1, 0.0)
pl = w._pruefpunkte()
kz = [p for p in pl if "Keine Wärmezufuhr" in p.text]
check("Quelle 0, nur Luft/Konvektion bei 23 °C: Prüfliste meldet „Keine Wärmezufuhr“ vor der Rechnung (N61)", len(kz) == 1 and kz[0].stufe == "warnung", str([p.text[:60] for p in pl]))
check("… und nennt die Abhilfe (Wärmequelle, Heizleistung, Temperatur auf Fläche)", kz and "Wärmequelle" in kz[0].text and "Temperatur" in kz[0].text, "")
check("… zusätzlich weiter „Keine Last“ (kein Wärme, nichts verformt)", any(p.text.startswith("Keine Last") for p in pl), "")
w.luft_setzen(t_umgebung=40.0)
check("Luft 40 °C (Umgebung ≠ Bezug) gilt als Wärmezufuhr", w._waerme_zufuhr() is True and not any("Keine Wärmezufuhr" in p.text for p in w._pruefpunkte()), "")
w.luft_setzen(t_umgebung=None)
check("Zurück auf Bezugstemperatur: wieder keine Zufuhr", w._waerme_zufuhr() is False, "")

# ---------------------------------------------------------------------------------------------- 4) Farben und Legende (N56)
print("== 4 Farben und Legende der Randbedingungen", flush=True)
w.set_reiter(2)
pump(6)
zeilen = w._bc_legende_zeilen()
check("Legende nennt Lager (grün) und Wärme (violett), Last nicht (keine Last im Modell)",
      any("Lager" in z and "green" in z for z in zeilen) and any("Wärme" in z and w.BC_FARBEN["thermal"] in z for z in zeilen)
      and not any(">Last<" in z for z in zeilen), str(zeilen))
check("Wärmefarbe ist nicht Orange (Auswahlfarbe) und nicht Rot/Grün", w.BC_FARBEN["thermal"] not in ("orange", "darkorange", "red", "green")
      and w.BC_FARBEN["auswahl"] == "orange", w.BC_FARBEN["thermal"])
lab = getattr(w, "bauteil_legende", None)
check("Legende ist im Bild sichtbar (Reiter Lasten & Lager)", lab is not None and not lab.isHidden() and "Wärme" in lab.text(), "" if lab is None else lab.text()[:80])
# gezeichnete Wärmefläche: Farbe des Actors
farben = []
for b in w.bcs:
    if b.get("type") == "thermal" and b.get("key") in w.actors:
        for a in w.actors[b["key"]][:1]:
            farben.append(tuple(round(c, 2) for c in a.GetProperty().GetColor()))
r_, g_, b_ = (0xb4 / 255, 0x4b / 255, 0xf0 / 255)
check("Gezeichnete Wärmefläche im 3D-Bild violett (nicht dunkelorange)", farben and all(abs(c[0] - r_) < 0.02 and abs(c[2] - b_) < 0.02 for c in farben), str(farben))
foto(w, "nachher_lasten_waerme")

# ---------------------------------------------------------------------------------------------- 5) Rechnen: Ergebnis nur im Ergebnis-Reiter (N54), konstantes Feld (N62)
if MIT_RECHNUNG:
    print("== 5 Rechnen (Rapid, Kühlkörper, ca. 10 s je Rechnung)", flush=True)
    w.setze_bauteil_quelle(1, 10.0)
    t0 = time.perf_counter()
    w.on_voxelize()
    w.on_solve()
    pump(10)
    dt = time.perf_counter() - t0
    r = w.computed_results or {}
    check("Rapid gerechnet, Temperatur im Ergebnis", "waermebilanz" in r and w.result_combo.findText("Temperatur (°C)") >= 0, f"{dt:.1f} s")
    w.result_combo.setCurrentText("Temperatur (°C)")
    pump(10)
    w.set_reiter(5)
    pump(8)
    res = w.actors.get("results", [])
    bars = list(w.plotter.scalar_bars.values())
    check("Reiter Ergebnisse: Ergebnisbild und Farbskala sichtbar", res and all(a.GetVisibility() for a in res[:1]) and bars and all(b.GetVisibility() for b in bars),
          f"{len(res)} Actors, {len(bars)} Skalen")
    foto(w, "nachher_ergebnis_reiter_ergebnis")
    for k in (0, 1, 2, 3):
        w.set_reiter(k)
        pump(6)
        res = w.actors.get("results", [])
        bars = list(w.plotter.scalar_bars.values())
        check(f"N54: Reiter {k + 1} ({['Geometrie', 'Werkstoffe & Kontakte', 'Lasten & Lager', 'Netz & Modus'][k]}): Ergebnisbild und Skala ausgeblendet",
              not any(a.GetVisibility() for a in res) and not any(b.GetVisibility() for b in bars), "")
    foto(w, "nachher_ergebnis_nicht_im_netz_reiter")
    w.set_reiter(0)
    pump(6)
    foto(w, "nachher_ergebnis_nicht_in_geometrie")
    check("Zurück in Ergebnisse: Bild und Skala wieder da", (w.set_reiter(5) or True) and any(a.GetVisibility() for a in w.actors.get("results", []))
          and all(b.GetVisibility() for b in w.plotter.scalar_bars.values()), "")
    # konstantes Feld: Quelle 0 → alles 23,0 °C
    w.setze_bauteil_quelle(1, 0.0)
    t0 = time.perf_counter()
    w.on_solve()
    pump(10)
    dt = time.perf_counter() - t0
    r = w.computed_results or {}
    wb = r.get("waermebilanz") or {}
    mw = [m.get("title") for m in (r.get("model_warnings") or [])]
    check("N61 nach der Rechnung: Hinweis „Keine Wärmezufuhr“ im Ergebnis (Rapid)", wb.get("keine_zufuhr") is True and "Keine Wärmezufuhr" in mw, f"{mw} ({dt:.1f} s)")
    w.result_combo.setCurrentText("Temperatur (°C)")
    w.set_reiter(5)
    pump(10)
    res = w.actors.get("results", [])
    lo, hi = res[0].mapper.scalar_range
    titel = [b.GetTitle() for b in w.plotter.scalar_bars.values()]
    check("N62: konstantes Temperaturfeld → feste Spanne ±0,5 K (statt Rauschen über die ganze Skala)", abs((hi - lo) - 1.0) < 1e-6 and abs(0.5 * (hi + lo) - 23.0) < 0.01, f"{lo:.3f} … {hi:.3f}")
    check("N62: Titel der Skala nennt „Temperatur überall 23,0 °C“", any("überall 23,0 °C" in t for t in titel), str(titel))
    foto(w, "nachher_konstant_temperatur")
else:
    print("(Rechnungen ausgelassen: --ohne-rechnung)", flush=True)

print(f"\n{'ALLE PASS' if ok else 'FEHLER'} ({time.perf_counter() - T0:.0f} s)", flush=True)
sys.stdout.flush()
sys.exit(0 if ok else 1)          # sys.exit statt os._exit (os._exit endet mit Speicherfehler, rc 139)
