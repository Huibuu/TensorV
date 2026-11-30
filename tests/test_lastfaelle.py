# testart: gpu
"""Lastfälle in der normalen Rechnung (ab v3.15.0, dokumentation/11_randbedingungen.md § Lastfälle).
Aufruf: venv\\Scripts\\python.exe tests\\test_lastfaelle.py      (läuft in der Validierungs-Suite mit, GPU)

Validierungsfall C1 (Welle, Biegekraft + Torsionsmoment) über die Python-Schnittstelle, also über das echte Programm:
Torsionsmoment in Lastfall 2. Geprüft: zwei Ergebnisse, Auswahl in der Auswertung, „[LF 2]“ im Baum; Superposition
(linear): Verschiebung LF 1 + LF 2 = beide Lasten in einem Lastfall; Umschalten zeigt das Ergebnis des Lastfalls;
Lastfall wird mit dem Projekt gespeichert und geladen; „Alle vergleichen“ zeigt (seit SP1 ohne Variante im Projekt, temporärer Ordner)
beide im Vergleichsfenster.
"""
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from src.fem_api import Projekt                                         # noqa: E402

RES = 60
work = tempfile.mkdtemp(prefix="fem_lastfaelle_")
try:
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "C1_Welle_Biegung_Torsion.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "c1.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))

    # Referenz: beide Lasten in einem Lastfall (wie bisher)
    p = Projekt(proj)
    w = p._w
    check("Ohne Angabe: ein Lastfall, keine Auswahl", p.lastfaelle == [1])
    p.loese(aufloesung=RES)
    u_both = np.asarray(w.computed_results["displacements"]).reshape(-1, 3).copy()
    check("Ohne Angabe: Auswahl „Lastfall“ verborgen", not w.load_case_widget.isVisibleTo(w))

    # Torsion in Lastfall 2
    p.setze_lastfall("Drehmoment", 2)
    check("Lastfälle 1 und 2, Baum zeigt „[LF 2]“", p.lastfaelle == [1, 2]
          and any("[LF 2]" in w.setup_model.item(r).text() for r in range(w.setup_model.rowCount())),
          [w.setup_model.item(r).text() for r in range(w.setup_model.rowCount())])
    p.loese(aufloesung=RES)
    res = w.load_case_results
    check("Lösen: beide Lastfälle gerechnet, Auswahl sichtbar mit 2 Einträgen",
          sorted(res) == [1, 2] and w.load_case_widget.isVisibleTo(w) and w.load_case_combo.count() == 2,
          [w.load_case_combo.itemText(i) for i in range(w.load_case_combo.count())])
    u1 = np.asarray(res[1]["displacements"]).reshape(-1, 3)
    u2 = np.asarray(res[2]["displacements"]).reshape(-1, 3)
    sup = float(np.max(np.abs(u1 + u2 - u_both)) / np.max(np.abs(u_both)))
    check("Superposition: u(LF 1) + u(LF 2) = u(beide Lasten) (±1e-6 relativ)", sup < 1e-6, f"{sup:.1e}")
    e2 = p.zeige_lastfall(2)
    shown = np.asarray(w.computed_results["displacements"]).reshape(-1, 3)
    check("Umschalten auf Lastfall 2: Ergebnis = Lastfall 2, Anzeige neu (Torsion: u_z ≈ 0 gegen Biegung)",
          np.array_equal(shown, u2) and w.load_case_combo.currentData() == 2
          and float(np.max(np.abs(u2[:, 0]))) < 0.2 * float(np.max(np.abs(u1[:, 0]))),
          f"max |u_x| LF 1 {np.max(np.abs(u1[:, 0])):.4f}, LF 2 {np.max(np.abs(u2[:, 0])):.4f} mm")
    vm2 = e2.maximum("Spannung Von-Mises (MPa)")[0]
    p.zeige_lastfall(1)
    vm1 = p.zeige_lastfall(1).maximum("Spannung Von-Mises (MPa)")[0]
    check("Maximum je Lastfall verschieden (Biegung / Torsion)", abs(vm1 - vm2) > 0.05 * max(vm1, vm2),
          f"LF 1 {vm1:.1f}, LF 2 {vm2:.1f} MPa")

    # speichern und laden
    gespeichert = p.speichern()                     # ohne Dialog (Python-Schnittstelle), Projektordner wie im GUI
    check("Speichern über die Schnittstelle ohne Dialog", gespeichert is not None and os.path.exists(gespeichert),
          gespeichert)
    p.schliessen()
    p = Projekt(gespeichert)
    w = p._w
    check("Projekt gespeichert und geladen: Lastfall der Torsion bleibt 2", p.lastfaelle == [1, 2]
          and [int(b.get("load_case") or 1) for b in w.bcs if b.get("type") == "force"] == [1, 2])
    p.loese(aufloesung=RES)

    # Alle vergleichen (SP1, N11): beide Lastfälle im Vergleichsfenster, aber NICHTS im Variantenordner des Projekts –
    # sie liegen nur in einem temporären Ordner, der beim Schließen des Fensters verschwindet
    from src.postprocessing.result_snapshot import ResultStore, project_store_dir
    n_vor = len(ResultStore(project_store_dir(w.project_file)).list())
    vids = w.on_compare_load_cases()
    cw = getattr(w, "_compare_window", None)
    check("Alle vergleichen: 2 Lastfälle „Lastfall 1/2 …“, beide im Vergleichsfenster angezeigt",
          vids is not None and len(vids) == 2 and cw is not None and sorted(cw._checked_ids()) == sorted(vids)
          and len(cw._views) == 2, vids)
    tmp = getattr(cw, "temp_ordner", None)
    check("Alle vergleichen legt im Projekt keine Variante an (SP1, N11)",
          len(ResultStore(project_store_dir(w.project_file)).list()) == n_vor and tmp and os.path.isdir(tmp)
          and os.path.dirname(tmp) != project_store_dir(w.project_file),
          f"{n_vor} -> {len(ResultStore(project_store_dir(w.project_file)).list())}, {tmp}")
    cw.close()
    check("Alle vergleichen: temporärer Ordner nach dem Schließen des Fensters gelöscht (SP1)",
          not os.path.exists(tmp), tmp)
    w.on_compare_results()                           # Vergleichsfenster auf dem Variantenordner des Projekts
    cw = getattr(w, "_compare_window", None)
    # Zwischenspeichern mit mehreren Lastfällen (v3.16.0): Auswahl, gemeinsam gespeichert, im Vergleich einzeln schaltbar
    from PySide6.QtCore import Qt, QTimer
    QTimer.singleShot(0, lambda: w._lc_snapshot_dialog[0].accept())
    sel_ok = w.load_case_snapshot_dialog("Probe")
    boxes = w._lc_snapshot_dialog[2]
    check("Zwischenspeichern: Dialog listet alle Lastfälle mit Kästchen (alle angehakt)",
          sel_ok is not None and len(boxes) == w.load_case_combo.count() == 2 and all(b.isChecked() for b in boxes)
          and sel_ok[1] == [0, 1], [b.text() for b in boxes])
    gv = w._save_load_case_snapshots("x", choice=("Beide LF", [0, 1]))
    if cw is not None:
        cw.reload_list()
        heads = [cw.list.item(i) for i in range(cw.list.count()) if cw.list.item(i).data(Qt.UserRole + 1) == "Beide LF"]
        kids = cw._group_items("Beide LF")
        if heads:
            heads[0].setCheckState(Qt.Checked)           # Kopfzeile: beide an
        both = sorted(cw._checked_ids())
        if kids:
            kids[0].setCheckState(Qt.Unchecked)          # einen Lastfall ausblenden
        one = cw._checked_ids()
        check("Zwischenspeichern: beide Lastfälle als eine Gruppe, im Vergleich einzeln ausblendbar",
              gv is not None and len(gv) == 2 and len(heads) == 1 and len(kids) == 2 and both == sorted(gv)
              and one == [kids[1].data(Qt.UserRole)] and heads[0].checkState() == Qt.PartiallyChecked
              and len(cw._views) == 1, f"{gv} {both} {one}")
        cw.close()

    # Vektor je Lastfall, Namen, Beschriftung mit dem wirksamen Wert (v3.16.0, Rückmeldung Nutzer)
    from src.ui.load_case_table import bc_in_case, parse_entry
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    f_bc = next(b for b in w.bcs if b.get("type") == "force" and "Drehmoment" not in str(b.get("subtype")))
    row = next(r for r, b in w._load_case_rows() if b is f_bc)
    w.setup_model.item(row, 2).setText("0; 500; 0")          # wie Eintippen in die Zelle „LF 2“
    app.processEvents()
    v2 = bc_in_case(f_bc, 2)
    w.setup_model.item(row, 1).setText("2")                   # einzelne Zahl: Richtung wie definiert, Wert 2
    app.processEvents()
    v1 = bc_in_case(f_bc, 1)
    t2 = w._load_case_title(2)
    check("Lastfall-Zelle: „x; y; z“ = Vektor in diesem Lastfall, Zahl skaliert die Richtung; Titel mit wirksamem Wert",
          v2 is not None and v2["value"] == [0.0, 500.0, 0.0] and v1 is not None and v1["value"] == [2.0, 0.0, 0.0]
          and "500" in t2 and parse_entry("1,5", True) == 1.5 and parse_entry("1, 2, 3", True) == [1.0, 2.0, 3.0],
          f"{v2 and v2['value']} {v1 and v1['value']} | {t2}")
    w.set_load_case_name(1, "Biegung")
    hdr = w.setup_model.horizontalHeaderItem(1).text()
    check("Lastfall benennen: Spaltenkopf und Titel (Lösen-Menü, Auswahl) mit Namen",
          hdr == "LF 1: Biegung" and w._load_case_title(1) == "Lastfall 1: Biegung"
          and w._collect_project_data("x.stp").get("load_case_names") == {"1": "Biegung"}, hdr)
    p.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
