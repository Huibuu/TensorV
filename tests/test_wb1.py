# testart: gpu
"""Paket WB1 (v5.3.77, Runde P Teil 2 Welle 2): Wärme am ganzen Bauteil und Anzeige (Befunde N70, N71, N73, N74, N77).

1. N71: „Bauteil auf Temperatur halten (°C)“ – zwei Stahlblöcke 20 × 10 × 10 mm hintereinander, Paar „nur Wärme“ mit
   h_c = 100 W/(m²·K) in der Fuge (Fläche 100 mm²):
   a) A auf 23 °C, B auf 50 °C gehalten, sonst wärmedicht: Q = h_c·A·27 K = 0,27 W, Sprung 27 K; die Wärmebilanz zeigt die
      Leistung über beide Bauteile (B +0,27 W, A −0,27 W).
   b) nur B auf 50 °C, A stellt sich ein (Konvektion an Luft 7,5 W/(m²·K), 23 °C auf den 900 mm² freien Flächen von A; die
      Endfläche von A trägt eine eigene Konvektion mit denselben Werten – N74): Handrechnung „Bauteil A gleich warm“
      (λ 54 ≫, Biot ≈ 0,01): T_A = (h_c·A_f·50 + h·A_s·23) / (h_c·A_f + h·A_s) = 39,12 °C, Q = h_c·A_f·(50 − T_A) = 0,109 W.
   Rapid ↔ Exact ↔ Hand je ±5 %.
2. N70: Wärmequelle, gehaltene Temperatur und Anfangstemperatur als Zeilen im Modellbaum; Doppelklick öffnet „Wärme
   definieren“ mit Bauteil und Art; Entf entfernt den Wert.
3. N73: Eigenschaftsfeld – Beschriftungen umbrechen, Anfangstemperatur nur, wenn gesetzt (mit „wirkt erst …“).
4. N74/N77: Bilanzzeile der Konvektion nennt das Bauteil; Fuge und Richtung mit den Bauteilnamen.
Aufruf: venv/Scripts/python.exe tests/test_wb1.py [--ohne-exact]"""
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
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QLabel, QLineEdit, QMessageBox, QPushButton

app = QApplication.instance() or QApplication(sys.argv)
from build123d import Box, Compound, Pos, export_step

import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge
from src.bc_arten import Art
from src.geometry.importer import face_to_polydata
from src.physics.contact import NUR_WAERME
from src.postprocessing.waermebilanz import text_zeilen

work = tempfile.mkdtemp(prefix="fem_wb1_")
OUT = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(OUT, exist_ok=True)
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


def foto(widget, name):
    pump(6)
    try:
        widget.grab().save(os.path.join(OUT, f"WB1_{name}.png"))
    except Exception:                                      # noqa: BLE001
        pass


meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
QDialog.exec = lambda self: QDialog.Accepted

L, A_F, A_S = 20.0, 100.0, 900.0          # mm, Fugenfläche mm², freie Fläche von A (4 Seiten 20×10 + Endfläche 10×10) mm²
H_C, H_L, T_U, T_B, T_A0 = 100.0, 7.5, 23.0, 50.0, 23.0
blk_step = os.path.join(work, "bloecke.step")
export_step(Compound([Pos(10, 5, 5) * Box(20, 10, 10), Pos(30, 5, 5) * Box(20, 10, 10)]), blk_step)


def ent(f, i):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


def bloecke(res=40):
    w = M.MainWindow()
    w.resize(1600, 950)
    w._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))
    w.on_import_cad(blk_step)
    w.res_spinbox.setValue(res)
    w.rename_part(0, "Block A")
    w.rename_part(1, "Block B")
    c = w.contacts[0]                            # Paar „nur Wärme“ mit endlichem Leitwert (keine Mechanik in der Fuge)
    c["type"] = NUR_WAERME
    c["h_c"] = H_C * 1e-3                         # intern mW/(mm²·K)
    return w


def zeile(bil, schluessel):
    return next((z for z in bil.get("zeilen", []) if z.get("schluessel") == schluessel), None)


def fuge(bil):
    f = bil.get("fugen") or []
    return f[0] if f else None


def exact(w, name):
    from src.fem_api import praezise_rechnen
    d = os.path.join(work, "ex_" + name)
    QFileDialog.getSaveFileName = staticmethod(lambda *a, _d=d, **k: (os.path.join(_d, "b.json"), ""))
    w.save_project_files(False)
    t0 = time.perf_counter()
    e = praezise_rechnen(os.path.join(d, "b", "b.json"), h_max=2.0)
    return e.lastfall().felder["waermebilanz"], time.perf_counter() - t0


# ---------------------------------------------------------------------------------------------- 1a) beide gehalten
print("== 1a A 23 °C / B 50 °C gehalten, sonst wärmedicht (Hand: Q = h_c·A·ΔT)", flush=True)
Q_a = H_C * A_F * 1e-6 * (T_B - T_A0)
w = bloecke()
w.luft_setzen(aktiv=False)
w.setze_bauteil_halten(0, T_A0)
w.setze_bauteil_halten(1, T_B)
check("Projektdaten: „halten“ im Wärmeabschnitt", (w._waerme_projekt() or {}).get("halten") == {"0": 23.0, "1": 50.0},
      str(w._waerme_projekt()))
pl = [p.text for p in w._pruefpunkte()]
check("Prüfliste: weder „Keine Wärmezufuhr“ noch „braucht eine Temperatur“ (gehaltene Bauteile reichen)",
      not any("Keine Wärmezufuhr" in t or "braucht eine Temperatur" in t for t in pl),
      str([t[:60] for t in pl if "Wärme" in t or "Temperatur" in t]))
w.on_voxelize()
t0 = time.perf_counter()
w.on_solve()
pump()
dt = time.perf_counter() - t0
r = w.computed_results or {}
if "nodal_temperature" not in r:
    print("Meldungen:", meldungen[-5:], flush=True)
bil = r.get("waermebilanz") or {"zeilen": []}
za, zb, fu = zeile(bil, "halten_0"), zeile(bil, "halten_1"), fuge(bil)
qa_r = za["watt"] if za else float("nan")
qb_r = zb["watt"] if zb else float("nan")
check("Rapid 1a: Bilanzzeile „Block B auf 50 °C gehalten“ = +Q Hand ±5 %", zb is not None and rel(qb_r, Q_a) < 0.05,
      f"{qb_r:.5f} gegen {Q_a:.5f} W ({dt:.1f} s); {zb['anzeige'] if zb else '-'}")
check("Rapid 1a: Bilanzzeile „Block A auf 23 °C gehalten“ = −Q Hand ±5 %", za is not None and rel(-qa_r, Q_a) < 0.05,
      f"{qa_r:.5f} W; {za['anzeige'] if za else '-'}")
T_ = r.get("nodal_temperature")
check("Rapid 1a: Temperatur 23 … 50 °C (Bauteile auf ihrem Wert)",
      T_ is not None and abs(float(T_.min()) - 23.0) < 0.05 and abs(float(T_.max()) - 50.0) < 0.05,
      "-" if T_ is None else f"{float(T_.min()):.3f} … {float(T_.max()):.3f} °C")
check("Rapid 1a: Fugensprung 27 K ±5 %", fu is not None and rel(fu["sprung_k"], T_A0 - T_B) < 0.05,
      f"{fu['sprung_k'] if fu else float('nan'):.3f} K")
check("N77 Rapid: Fuge mit Bauteilnamen, Richtung „Block A → Block B“",
      fu is not None and "Block A" in fu["anzeige"] and "Block B" in fu["anzeige"] and "Bauteil" not in fu["anzeige"]
      and any("Block A → Block B" in v for _t, v in text_zeilen(bil)), fu["anzeige"] if fu else "-")
if MIT_EXACT:
    try:
        be, dte = exact(w, "1a")
        za_e, zb_e = zeile(be, "halten_0"), zeile(be, "halten_1")
        qb_e = zb_e["watt"] if zb_e else float("nan")
        check("Exact 1a: Bilanzzeile Block B = +Q Hand ±5 %", zb_e is not None and rel(qb_e, Q_a) < 0.05, f"{qb_e:.5f} W ({dte:.1f} s)")
        check("Exact 1a: Bilanzzeile Block A = −Q Hand ±5 %", za_e is not None and rel(-za_e["watt"], Q_a) < 0.05,
              f"{za_e['watt'] if za_e else float('nan'):.5f} W")
        check("Rapid gegen Exact 1a ±5 %", rel(qb_r, qb_e) < 0.05, f"{qb_r:.5f} / {qb_e:.5f} W")
        fe = fuge(be)
        check("N77 Exact: Fuge mit Bauteilnamen", fe is not None and fe.get("name_a") == "Block A" and fe.get("name_b") == "Block B",
              fe["anzeige"] if fe else "-")
    except Exception as ex:                        # noqa: BLE001
        check("Exact 1a: gerechnet", False, repr(ex)[:300])
w.close()

# ---------------------------------------------------------------------------------------------- 1b) nur B gehalten
print("== 1b nur B auf 50 °C, A stellt sich ein (Luft 7,5 W/(m²·K), 23 °C)", flush=True)
k_f, k_s = H_C * A_F * 1e-6, H_L * A_S * 1e-6          # W/K
T_A = (k_f * T_B + k_s * T_U) / (k_f + k_s)
Q_b = k_f * (T_B - T_A)
w = bloecke()
w.setze_bauteil_halten(1, T_B)
ende_a = min(w.cad_parts[0]["shape"].faces(), key=lambda f: f.center().X)
w.waerme_anlegen(Art.KONVEKTION, H_L, t_umgebung=T_U, faces=[ent(ende_a, 0)])   # wie die Luft (N74: Zeile mit Namen)
w.on_voxelize()
t0 = time.perf_counter()
w.on_solve()
pump()
dt = time.perf_counter() - t0
r = w.computed_results or {}
bil = r.get("waermebilanz") or {"zeilen": []}
fu = fuge(bil)
q_r = abs(fu["watt"]) if fu else float("nan")
ta_r = fu["t_a"] if fu else float("nan")
check("Rapid 1b: Wärme über die Fuge = Hand ±5 %", rel(q_r, Q_b) < 0.05, f"{q_r:.5f} gegen {Q_b:.5f} W ({dt:.1f} s)")
check("Rapid 1b: Block A an der Fuge: Erwärmung T_A − 23 = Hand ±5 %", rel(ta_r - T_U, T_A - T_U) < 0.05,
      f"{ta_r:.3f} gegen {T_A:.3f} °C")
check("Rapid 1b: Wärme fließt von Block B nach Block A (A → B negativ)", fu is not None and fu["watt"] < 0, f"{fu['watt'] if fu else 0:.5f} W")
zk = next((z for z in bil["zeilen"] if z["art"] == Art.KONVEKTION.value and not str(z.get("schluessel", "")).startswith("luft")), None)
check("N74 Rapid: Konvektionszeile nennt das Bauteil („Konvektion an „Block A“ (h = 7,5 …)“)",
      zk is not None and "„Block A“" in zk["anzeige"] and "h = 7.5" in zk["anzeige"], zk["anzeige"] if zk else "-")
check("N74 Rapid: jede Abfuhrzeile nennt ein Bauteil", all("Block" in z["anzeige"] for z in bil["zeilen"]),
      str([z["anzeige"] for z in bil["zeilen"]]))
check("Rapid 1b: Bilanz geschlossen (Abweichung < 1 %)", bil.get("abweichung_prozent", 100.0) < 1.0, f"{bil.get('abweichung_prozent')}")
w.set_reiter(5) if hasattr(w, "set_reiter") else None
foto(w, "nachher_ergebnis_1b")
if MIT_EXACT:
    try:
        be, dte = exact(w, "1b")
        fe = fuge(be)
        q_e = abs(fe["watt"]) if fe else float("nan")
        check("Exact 1b: Wärme über die Fuge = Hand ±5 %", rel(q_e, Q_b) < 0.05, f"{q_e:.5f} gegen {Q_b:.5f} W ({dte:.1f} s)")
        check("Exact 1b: Erwärmung Block A = Hand ±5 %", fe is not None and rel(fe["t_a"] - T_U, T_A - T_U) < 0.05,
              f"{fe['t_a'] if fe else float('nan'):.3f} gegen {T_A:.3f} °C")
        check("Rapid gegen Exact 1b: Fugenstrom ±5 %", rel(q_r, q_e) < 0.05, f"{q_r:.5f} / {q_e:.5f} W")
        check("Exact 1b: Bilanz geschlossen (< 1 %; Luftabgabe der gehaltenen Knoten in der Zeile „gehalten“)",
              be.get("abweichung_prozent", 100.0) < 1.0, f"{be.get('abweichung_prozent')}")
        zke = next((z for z in be["zeilen"] if z["art"] == Art.KONVEKTION.value and not str(z.get("schluessel", "")).startswith("luft")), None)
        check("N74 Exact: Konvektionszeile nennt das Bauteil", zke is not None and "„Block A“" in zke["anzeige"],
              zke["anzeige"] if zke else "-")
    except Exception as ex:                        # noqa: BLE001
        check("Exact 1b: gerechnet", False, repr(ex)[:300])

# ---------------------------------------------------------------------------------------------- 1c) Verbund
print("== 1c Verbund (gemeinsames Netz): A auf 50 °C, B fest verbunden, Luft an allen freien Flächen", flush=True)
# Hand: Verbund ideal, Stahl – beide Blöcke nahezu 50 °C; Abgabe h·(900 + 900 mm²)·27 K (B ist an der freien Endfläche etwas
# kühler, daher etwas weniger)
Q_c = H_L * 2 * A_S * 1e-6 * (50.0 - T_U)
w3 = M.MainWindow()
w3._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))
w3.on_import_cad(blk_step)
w3.res_spinbox.setValue(40)
w3.setze_bauteil_halten(0, 50.0)
w3.on_voxelize()
t0 = time.perf_counter()
w3.on_solve()
pump()
dt = time.perf_counter() - t0
bil3 = (w3.computed_results or {}).get("waermebilanz") or {"zeilen": []}
z3 = zeile(bil3, "halten_0")
q3_r = z3["watt"] if z3 else float("nan")
check("Rapid 1c: Leistung „gehalten“ = Hand ±5 %, Bilanz geschlossen", rel(q3_r, Q_c) < 0.05 and bil3.get("abweichung_prozent", 100) < 1.0,
      f"{q3_r:.5f} gegen {Q_c:.5f} W, Abweichung {bil3.get('abweichung_prozent')} % ({dt:.1f} s)")
if MIT_EXACT:
    try:
        be3, dte = exact(w3, "1c")
        z3e = zeile(be3, "halten_0")
        q3_e = z3e["watt"] if z3e else float("nan")
        check("Exact 1c: Leistung „gehalten“ = Hand ±5 %, Bilanz geschlossen (Luftabgabe der gehaltenen Knoten nachgerechnet)",
              rel(q3_e, Q_c) < 0.05 and be3.get("abweichung_prozent", 100) < 1.0,
              f"{q3_e:.5f} gegen {Q_c:.5f} W, Abweichung {be3.get('abweichung_prozent')} % ({dte:.1f} s)")
        check("Rapid gegen Exact 1c ±5 %", rel(q3_r, q3_e) < 0.05, f"{q3_r:.5f} / {q3_e:.5f} W")
    except Exception as ex:                        # noqa: BLE001
        check("Exact 1c: gerechnet", False, repr(ex)[:300])
w3.close()

# ---------------------------------------------------------------------------------------------- 2) Modellbaum (N70)
print("== 2 Modellbaum: Wärmewerte der Bauteile als Zeilen", flush=True)
w.set_reiter(2)
w.setze_bauteil_quelle(0, 2.0)
w.setze_anfangstemperatur(0, 40.0)
w._baum_pflegen()
pump()


def baumzeilen():
    m = w.setup_model
    return {str(m.item(r, 0).data()): (m.item(r, 0).text(), r, w.setup_tree.isRowHidden(r, m.index(r, 0).parent()))
            for r in range(m.rowCount()) if m.item(r, 0) is not None}


bz = baumzeilen()
check("Zeile „Wärmequelle 2 W“ unter Block A, sichtbar im Reiter Lasten & Lager",
      "wteil_quelle_0" in bz and "2 W" in bz["wteil_quelle_0"][0] and not bz["wteil_quelle_0"][2], str(bz.get("wteil_quelle_0")))
check("Zeile „ganzes Bauteil auf 50 °C gehalten“ unter Block B",
      "wteil_halten_1" in bz and "50 °C" in bz["wteil_halten_1"][0], str(bz.get("wteil_halten_1")))
check("Zeile Anfangstemperatur 40 °C mit „wirkt erst bei zeitlichem Verlauf“",
      "wteil_t0_0" in bz and "40 °C" in bz["wteil_t0_0"][0] and "wirkt erst" in bz["wteil_t0_0"][0], str(bz.get("wteil_t0_0")))
r_p0, r_p1 = bz["part_0"][1], bz["part_1"][1]
check("Reihenfolge: Wärmezeilen stehen unter ihrem Bauteil (A-Zeilen zwischen Block A und Block B)",
      r_p0 < bz["wteil_quelle_0"][1] < r_p1 and r_p1 < bz["wteil_halten_1"][1], f"part_0 {r_p0}, quelle {bz['wteil_quelle_0'][1]}, part_1 {r_p1}, halten {bz['wteil_halten_1'][1]}")
foto(w, "nachher_baum")
try:
    w.setup_tree.grab().save(os.path.join(OUT, "WB1_nachher_baum_nur.png"))
except Exception:                                  # noqa: BLE001
    pass
f = w.bedienfenster_aendern("wteil_halten_1")
pump(6)
cmb = f.findChildren(QComboBox) if f is not None else []
bt = next((c for c in cmb if c.count() == 3 and c.itemText(0).startswith("Wärmequelle")), None)
bauteil_c = next((c for c in cmb if c.count() == 2 and c.itemText(0) == "Block A"), None)
val = next((e for e in (f.findChildren(QLineEdit) if f else []) if e.text() == "50"), None)
check("Doppelklick „gehalten“ öffnet „Wärme definieren“: Art „Bauteil auf Temperatur halten“, Bauteil Block B, Wert 50",
      bt is not None and bt.currentIndex() == 2 and bauteil_c is not None and bauteil_c.currentText() == "Block B" and val is not None,
      f"{bt.currentText() if bt else '-'} / {bauteil_c.currentText() if bauteil_c else '-'}")
try:
    f.grab().save(os.path.join(OUT, "WB1_nachher_fenster_halten.png"))
except Exception:                                  # noqa: BLE001
    pass
if val is not None:
    val.setText("45")
    check("Anwenden ändert die gehaltene Temperatur auf 45 °C, Baumzeile folgt",
          f.anwenden() and w.part_halten.get(1) == 45.0 and "45 °C" in baumzeilen()["wteil_halten_1"][0], str(w.part_halten))
    val.setText("")
    check("Feld leeren + Anwenden: Bauteil nicht mehr festgehalten, Zeile weg",
          f.anwenden() and 1 not in w.part_halten and "wteil_halten_1" not in baumzeilen(), str(w.part_halten))
    f.abbrechen_und_schliessen()
w._auswahl_loeschen(["wteil_quelle_0"])
check("Entf auf der Zeile Wärmequelle entfernt sie", 0 not in w.part_quelle and "wteil_quelle_0" not in baumzeilen(), str(w.part_quelle))

# ---------------------------------------------------------------------------------------------- 3) Eigenschaftsfeld (N73)
print("== 3 Eigenschaftsfeld Bauteil, Gruppe Temperatur", flush=True)
def prop_widgets():
    """Widgets, die gerade im Eigenschaftsfeld stehen (ohne schon entfernte)."""
    out = []
    lay = w.prop_layout
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it is not None and it.widget() is not None:
            out.append(it.widget())
    return out


def zeige_bauteil(pi):
    """Bauteil im Modellbaum wählen (wie ein Klick): Eigenschaftsfeld wird geleert und neu gefüllt."""
    w.setup_tree.clearSelection()
    pump()
    r = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == f"part_{pi}")
    w.setup_tree.setCurrentIndex(w.setup_model.index(r, 0))
    pump(6)


zeige_bauteil(0)
tx = {x.text(): x for x in prop_widgets() if isinstance(x, QLabel)}
lang = [t for t, x in tx.items() if any(s in t for s in ("Temperaturänderung ΔT", "Wärmekapazität c", "Wärmeleitfähigkeit λ"))]
check("Lange Beschriftungen (ΔT, λ, c) brechen um statt abgeschnitten zu werden",
      len(lang) >= 3 and all(tx[t].wordWrap() for t in lang), str([(t[:40], tx[t].wordWrap()) for t in lang]))
check("λ und c in getrennten Zeilen", not any("Wärmeleitfähigkeit" in t and "Wärmekapazität" in t for t in tx), "")
check("Anfangstemperatur gesetzt (40 °C): Hinweis „wirkt erst bei zeitlichem Verlauf“ + Knopf „entfernen“",
      any("Anfangstemperatur 40 °C" in t and "wirkt erst" in t for t in tx)
      and any(isinstance(b, QPushButton) and b.text() == "Anfangstemperatur entfernen" for b in prop_widgets()), "")
check("Feld „Temperatur halten (°C)“ vorhanden", any(t == "Temperatur halten (°C):" for t in tx), "")
foto(w, "nachher_eigenschaften")
w.setze_anfangstemperatur(0, w._bezugstemperatur())
zeige_bauteil(0)
check("Ohne Anfangstemperatur: kein Anfangstemperatur-Feld",
      not any(isinstance(x, (QLabel, QPushButton)) and "Anfangstemperatur" in x.text() for x in prop_widgets()), "")
check("Anfangstemperatur entfernt: Baumzeile weg", "wteil_t0_0" not in baumzeilen(), "")
w.close()

print(f"\nDauer {time.perf_counter() - T0:.0f} s", flush=True)
print("ERGEBNIS:", "ALLE OK" if ok else "FEHLER", flush=True)
sys.exit(0 if ok else 1)
