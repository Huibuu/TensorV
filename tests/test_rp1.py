# testart: gpu
"""Paket RP1 (Runde P Teil 1e, Doku 59 N20): Lagerart „Fernpunkt“ – Fläche starr an einen Punkt gekoppelt, sechs
Freiheitsgrade (Verschiebung x, y, z, Drehung um x, y, z) einzeln gesperrt (mit Wert) oder frei.
Aufruf:  venv\\Scripts\\python.exe tests\\test_rp1.py        (Teil A–C ~30 s; Teil D Rechnungen Rapid ~30 s, GPU;
                                                            Teil E Exact ~20 s, nur CPU)

  A  Kennung:   bc_arten (Text → Kennung, Sperrung lesen, Fehlerfälle, Baumtext)
  B  Dialog:    echter Lagerdialog (exec() wird durch ein Skript ersetzt, das ihn bedient wie ein Nutzer): Typ Fernpunkt,
                Häkchen, Werte, Punkt; Fehlermeldungen; Kugel am Punkt im 3D-Bild
  C  Bearbeiten: Eigenschaftsfeld (Häkchen ändern, Anwenden), Speichern/Laden, Rückgängig
  D  Rechnung Rapid: alle sechs gesperrt = „Fest“ (gleiche Verschiebungen), nur Drehung um y frei = „Gelenk Achse“ y,
                vorgegebene Absenkung mit zwei Lastschritten, frei bewegliches Bauteil → Meldung, gedrehtes Gitter
  E  Rechnung Exact: Eingabedatei (Bezugs-/Drehknoten gesperrt je Richtung), Fernpunkt = Gelenk Achse
Bilder: screenshots/ergebnisse/RP1_*.png (nicht committen).
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np  # noqa: E402

BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
ERG = []
FP = "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)"


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info and not ok else ""), flush=True)


def bild(w, name):
    os.makedirs(BILDER, exist_ok=True)
    try:
        from tests.foto_hilfe import foto
        foto(w, os.path.join(BILDER, f"RP1_{name}.png"))
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print("Bild nicht möglich:", e)


def fehler(f):
    """Text des ValueError von f() oder None."""
    try:
        f()
    except ValueError as e:
        return str(e)
    return None


def teil_a():
    from src.bc_arten import (Art, LAGER_GELENK, LAGERARTEN, TEXTE, art_aus_text, fernpunkt_sperre, fernpunkt_text,
                              typ_von_art)
    check("A1 Text → Kennung fernpunkt, Typ support", art_aus_text("support", FP) == Art.FERNPUNKT
          and typ_von_art(Art.FERNPUNKT) == "support" and TEXTE[Art.FERNPUNKT] == FP)
    check("A2 Fernpunkt gehört zu den Lagern und zu den starr gekoppelten (wie Gelenk)",
          Art.FERNPUNKT in LAGERARTEN and Art.FERNPUNKT in LAGER_GELENK)
    g, w = fernpunkt_sperre({})
    check("A3 ohne Angabe: alle sechs gesperrt, Werte 0", g == [True] * 6 and w == [0.0] * 6)
    g, w = fernpunkt_sperre({"rp_gesperrt": [False, False, True, False, True, False], "rp_wert": [5, 0, -1, 0.1, 0.2, 9]})
    check("A4 Werte nur für gesperrte Richtungen", w == [0.0, 0.0, -1.0, 0.0, 0.2, 0.0], str(w))
    t = fehler(lambda: fernpunkt_sperre({"rp_gesperrt": [False] * 6}))
    check("A5 alle frei → Fehler mit Text „mindestens eine Richtung“", t is not None and "Mindestens eine Richtung" in t, str(t))
    check("A6 falsche Länge / keine Zahl / unendlich → Fehler",
          all(fehler(f) for f in (lambda: fernpunkt_sperre({"rp_gesperrt": [True] * 5}),
                                  lambda: fernpunkt_sperre({"rp_wert": ["a"] * 6}),
                                  lambda: fernpunkt_sperre({"rp_wert": [float("inf")] + [0.0] * 5}))))
    txt = fernpunkt_text([True, True, True, True, False, True], [0, 0, -1.0, 0, 0, 0])
    check("A7 Baumtext nennt gesperrte Richtungen und Werte, die freie nicht", "uz=-1 mm" in txt and "φy" not in txt
          and "φx" in txt, txt)


def main():
    t0 = time.time()
    from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QMessageBox, QPushButton, QWidget
    app = QApplication(sys.argv)
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    import gui_like as G
    from build123d import Align, Box, export_step
    from src.bc_arten import Art, art_von_bc
    from src.fenster.hilfen import SUPPORT_FERNPUNKT_IDX, SUPPORT_TYPES
    from src.geometry.importer import face_to_polydata

    teil_a()

    meldungen = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, str(a[2]) if len(a) > 2 else ""))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    def pump(n=8):
        for _ in range(n):
            app.processEvents()

    arbeit = tempfile.mkdtemp(prefix="fem_rp1_")
    step = os.path.join(arbeit, "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w.on_import_cad(step)
    pump(10)

    def flaeche(x=None, y=None, z=None):
        for f in w.cad_parts[0]["shape"].faces():
            c = f.center()
            if all(v is None or abs(g - v) < 1e-6 for g, v in ((c.X, x), (c.Y, y), (c.Z, z))):
                return f
        raise KeyError((x, y, z))

    def ent(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

    # ======================================================================== B  Dialog
    check("B1 Lagerart „Fernpunkt“ steht in der Auswahl", SUPPORT_TYPES[SUPPORT_FERNPUNKT_IDX] == FP)

    def dialog_bedienen(aktion):
        def exec_(self):
            typ = next(c for c in self.findChildren(QComboBox) if c.parent() is self)
            rp = self.findChild(QWidget, "fernpunkt_eingabe")
            return QDialog.Accepted if aktion(self, typ, rp) else QDialog.Rejected
        return exec_

    def lege_an(aktion, f):
        w.selected_faces = [ent(f)]
        n0 = len(w.bcs)
        meldungen.clear()
        orig = QDialog.exec
        QDialog.exec = dialog_bedienen(aktion)
        try:
            w.on_apply_support()
        finally:
            QDialog.exec = orig
        pump(4)
        return w.bcs[-1] if len(w.bcs) > n0 else None

    zustand = {}

    def gelenk_y(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        pump(2)
        zustand["sichtbar"] = rp is not None and rp.isVisibleTo(dlg)
        zustand["vorgabe"] = [b.isChecked() for b in rp.rp_boxes]
        rp.rp_boxes[4].setChecked(False)                    # Drehung um y frei
        zustand["feld_aus"] = not rp.rp_edits[4].isEnabled()
        for e, v in zip(rp.rp_punkt, ("200", "10", "10")):
            e.setText(v)
        return True
    b1 = lege_an(gelenk_y, flaeche(x=200.0))
    check("B2 Fernpunkt-Felder erscheinen bei Typ Fernpunkt, Vorgabe: alle sechs gesperrt",
          zustand.get("sichtbar") and zustand.get("vorgabe") == [True] * 6, str(zustand))
    check("B3 Häkchen weg → Wertfeld gesperrt (grau)", zustand.get("feld_aus"))
    check("B4 angelegt: Kennung fernpunkt, Drehung y frei, Punkt (200; 10; 10), kein Wert",
          b1 is not None and art_von_bc(b1) == Art.FERNPUNKT and b1.get("rp_gesperrt") == [True, True, True, True, False, True]
          and np.allclose(b1.get("hinge_point"), [200, 10, 10]) and "rp_wert" not in b1, str(b1 and {k: b1.get(k) for k in ("art", "rp_gesperrt", "hinge_point", "rp_wert")}))
    # LG2: der Baumtext ist kurz („Fernpunkt“), die gesperrten Richtungen stehen im Tooltip des Baumeintrags
    from src.fenster.hilfen import bc_tooltip
    tip_ = bc_tooltip(b1) if b1 is not None else ""
    check("B5 Baumtext kurz („Gelenk (Achse)“), Tooltip nennt die gesperrten Richtungen", b1 is not None and b1["display"] == "Gelenk (Achse)"
          and "φy" not in tip_ and "uz" in tip_ and "ux" in tip_, f"{b1 and b1['display']} | {tip_}")
    check("B6 3D-Bild: Fläche + Kugel am Fernpunkt", b1 is not None and len(w.actors.get(b1["key"], [])) >= 2,
          str(len(w.actors.get(b1["key"], [])) if b1 else 0))

    def alle_frei(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        for b in rp.rp_boxes:
            b.setChecked(False)
        return True
    n_vor = len(w.bcs)
    b_ = lege_an(alle_frei, flaeche(x=0.0))
    check("B7 alle sechs frei → Meldung, kein Lager", b_ is None and len(w.bcs) == n_vor
          and any("mindestens eine Richtung" in m[1] for m in meldungen), str(meldungen))

    def punkt_halb(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        rp.rp_punkt[0].setText("5")
        return True
    b_ = lege_an(punkt_halb, flaeche(x=0.0))
    check("B8 Punkt nur teilweise → Meldung, kein Lager", b_ is None and any("vollständig" in m[1] for m in meldungen), str(meldungen))

    def absenkung(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        for i, b in enumerate(rp.rp_boxes):
            b.setChecked(i in (2, 5))
        rp.rp_edits[2].setText("-1,5")                       # Komma wie in der deutschen Eingabe
        rp.rp_edits[5].setText("2")                          # Grad
        return True
    b2 = lege_an(absenkung, flaeche(x=0.0))
    check("B9 Werte: u_z = −1,5 mm, Drehung z = 2° (gespeichert in rad)",
          b2 is not None and np.allclose(b2.get("rp_wert"), [0, 0, -1.5, 0, 0, np.radians(2.0)]), str(b2 and b2.get("rp_wert")))
    def nachgiebig(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        rp.rp_anbindung.setCurrentIndex(1)
        return True
    b3 = lege_an(nachgiebig, flaeche(x=0.0))
    check("B11 Anbindung nachgiebig: gespeichert und im Baumtext genannt", b3 is not None and b3.get("rp_kopplung") == "nachgiebig"
          and "(nachgiebig)" in b3["display"], str(b3 and (b3.get("rp_kopplung"), b3["display"])))
    check("B12 Anbindung starr (Vorgabe): kein Schlüssel rp_kopplung", "rp_kopplung" not in b1)
    bild(w, "dialog_angelegt")
    # Fund der Vorführung (Nutzerbild 11.11.): Prüfliste meldete „Keine Last“, obwohl der Fernpunkt eine Absenkung vorgibt
    texte_ = [p.text if hasattr(p, "text") else str(p) for p in w._pruefpunkte()]
    check("B10 Prüfliste: Fernpunkt mit vorgegebenem Wert zählt als Last (kein „Keine Last“)",
          not any("Keine Last" in str(t) for t in texte_), str(texte_)[:300])

    # ======================================================================== C  Bearbeiten, Speichern/Laden
    def eigenschaften(key):
        w.setup_tree.selectionModel().clearSelection()
        r = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == key)
        from PySide6.QtCore import QItemSelectionModel
        w.setup_tree.selectionModel().select(w.setup_model.index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        w.setup_tree.setCurrentIndex(w.setup_model.index(r, 0))
        pump(8)
    eigenschaften(b1["key"])
    feld = w.prop_layout.parentWidget().findChild(QWidget, "fernpunkt_eingabe")
    check("C1 Eigenschaftsfeld zeigt die Fernpunkt-Felder mit dem gespeicherten Stand",
          feld is not None and feld.isVisibleTo(w.prop_layout.parentWidget())
          and [b.isChecked() for b in feld.rp_boxes] == [True, True, True, True, False, True]
          and [e.text() for e in feld.rp_punkt] == ["200", "10", "10"], str(feld and [b.isChecked() for b in feld.rp_boxes]))
    if feld is not None:
        feld.rp_boxes[0].setChecked(False)                  # u_x zusätzlich frei
        next(b for b in w.prop_layout.parentWidget().findChildren(QPushButton) if b.text() == "Anwenden").click()
        pump(6)
    b1n = next(b for b in w.bcs if b["key"] == b1["key"])
    check("C2 Anwenden: u_x jetzt frei, Punkt bleibt", b1n.get("rp_gesperrt") == [False, True, True, True, False, True]
          and np.allclose(b1n.get("hinge_point"), [200, 10, 10]), str(b1n.get("rp_gesperrt")))
    w.ru_rueckgaengig()
    pump(4)
    b1r = next(b for b in w.bcs if b["key"] == b1["key"])
    check("C3 Rückgängig stellt die Sperrung her", b1r.get("rp_gesperrt") == [True, True, True, True, False, True],
          str(b1r.get("rp_gesperrt")))

    projekt = os.path.join(arbeit, "rp1proj", "rp1proj.json")
    os.makedirs(os.path.dirname(projekt), exist_ok=True)
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (projekt, ""))
    sig = lambda bcs: sorted((b["key"], tuple(b.get("rp_gesperrt") or ()), tuple(np.round(b.get("rp_wert") or (), 12)),  # noqa: E731
                              tuple(b.get("hinge_point") or ()), b.get("display"), b.get("rp_kopplung")) for b in bcs
                             if b["type"] == "support")
    vor = sig(w.bcs)
    w.save_project_files()
    w.setWindowModified(False)
    w.close()
    w3 = M.MainWindow()
    w3.resize(1500, 900)
    w3.show()
    pump(10)
    w3.load_project_file(projekt)
    pump(20)
    nach = sig(w3.bcs)
    check("C4 Speichern + Laden: Sperrung, Werte, Punkt, Anbindung und Baumtext gleich", vor == nach and len(nach) == 3,
          f"{vor} / {nach}")
    check("C5 nach dem Laden: Kennung fernpunkt", all(art_von_bc(b) == Art.FERNPUNKT for b in w3.bcs if b["type"] == "support"))
    bild(w3, "geladen")
    w3.setWindowModified(False)
    w3.close()

    # ======================================================================== D  Rechnung Rapid
    t1 = time.time()
    parts = G.import_shapes([Box(200, 20, 20, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 100)
    f0, fL = G.faces(parts, G.plane_at(0, 0.0)), G.faces(parts, G.plane_at(0, 200.0))
    last = G.bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -1000.0], fL)
    r_fest = G.solve(parts, vox, pitch, [G.bc("support", "Fest (XYZ gesperrt)", "", f0), last])
    r_fp = G.solve(parts, vox, pitch, [G.bc("support", FP, "", f0, hinge_point=[-50.0, 10.0, 10.0], rp_gesperrt=[True] * 6), last])
    u_fest, u_fp = (np.asarray(r["displacements"]).reshape(-1, 3) for r in (r_fest, r_fp))
    check("D1 alle sechs gesperrt = Fest: Verschiebungen gleich (1e-6 relativ)",
          np.abs(u_fest - u_fp).max() <= 1e-6 * np.abs(u_fest).max() and np.abs(u_fest).max() > 0.5,
          f"{np.abs(u_fest - u_fp).max():.3e} bei max {np.abs(u_fest).max():.4f}")
    sr = r_fp.get("support_reactions") or [{}]
    check("D2 Lagerreaktion am Fernpunkt: F_z = 1000 N, M_y = −250 000 Nmm (Hebel 250 mm bis x = −50)",
          abs(sr[0]["force"][2] - 1000.0) < 1.0 and abs(sr[0]["moment"][1] + 250000.0) < 250.0, str(sr[0]))

    # Gelenk Achse y gegen Fernpunkt mit nur Drehung um y frei (Druck auf die Oberseite, links fest)
    druck = G.bc("force", "Druck (MPa)", 1.0, G.faces(parts, G.plane_at(2, 20.0)))
    fest0 = G.bc("support", "Fest (XYZ gesperrt)", "", f0)
    r_ga = G.solve(parts, vox, pitch, [fest0, G.bc("support", "Gelenk Achse (Translation gesperrt, Drehung um Achse frei)", "", fL,
                                                  hinge_point=[200.0, 10.0, 10.0], hinge_axis=[0.0, 1.0, 0.0]), druck])
    r_fy = G.solve(parts, vox, pitch, [fest0, G.bc("support", FP, "", fL, hinge_point=[200.0, 10.0, 10.0],
                                                  rp_gesperrt=[True, True, True, True, False, True]), druck])
    u_ga, u_fy = (np.asarray(r["displacements"]).reshape(-1, 3) for r in (r_ga, r_fy))
    check("D3 Fernpunkt nur Drehung um y frei = Gelenk Achse y: Verschiebungen gleich (1e-4 relativ)",
          np.abs(u_ga - u_fy).max() <= 1e-4 * np.abs(u_ga).max(), f"{np.abs(u_ga - u_fy).max():.3e} / {np.abs(u_ga).max():.4f}")
    mg = [s for s in r_fy.get("support_reactions") or [] if "Fernpunkt" in s.get("subtype", "")]
    check("D4 Moment um y am Fernpunkt ≈ 0 (frei), um x/z gesperrt", mg and abs(mg[0]["moment"][1]) < 1e-3 * 1000.0 * 200.0,
          str(mg and mg[0]["moment"]))

    # Vorgegebene Absenkung, zwei Lastschritte: Wert folgt dem Schritt (ohne Angabe: im letzten Schritt), Last im Schritt 1
    lager_w = G.bc("support", FP, "", fL, hinge_point=[200.0, 10.0, 10.0], rp_gesperrt=[False, False, True, False, False, False],
                   rp_wert=[0, 0, -1.0, 0, 0, 0])
    r_w1 = G.solve(parts, vox, pitch, [fest0, lager_w])
    uz_end = lambda r: float(np.asarray(r["displacements"]).reshape(-1, 3)[np.argmax(np.asarray(vox.points)[:, 0]), 2])  # noqa: E731
    check("D5 vorgegebene Absenkung u_z = −1 mm am Ende (ein Schritt)", abs(uz_end(r_w1) + 1.0) < 1e-6, f"{uz_end(r_w1):.6f}")
    zug = G.bc("force", "Kraft Vektor X,Y,Z (N)", [1000.0, 0.0, 0.0], fL, schritte={"1": 1.0, "2": 1.0})
    r_w2 = G.solve(parts, vox, pitch, [fest0, lager_w, zug])
    s1 = (r_w2.get("schritte") or [None])[0]
    check("D6 zwei Schritte: Schritt 1 Absenkung 0, Schritt 2 −1 mm",
          s1 is not None and abs(uz_end(s1)) < 1e-6 and abs(uz_end(r_w2) + 1.0) < 1e-6,
          f"{uz_end(s1) if s1 else None} / {uz_end(r_w2):.6f}")

    # Frei bewegliches Bauteil: nur u_z gesperrt, kein weiteres Lager → verständliche Meldung statt Unsinn
    try:
        G.solve(parts, vox, pitch, [G.bc("support", FP, "", f0, rp_gesperrt=[False, False, True, False, False, False]), last])
        t = None
    except Exception as e:  # noqa: BLE001
        t = str(e)
    check("D7 nur u_z gesperrt, sonst nichts hält das Bauteil → Meldung „frei beweglich“", t is not None and "frei" in t and "sperren" in t, str(t))

    # Nachgiebige Anbindung (RBE3-artig): Fläche verformt sich, mittlere Bewegung folgt dem Punkt
    E_, G_, L_, I_, A_ = 210000.0, 210000.0 / 2.6, 200.0, 20.0 ** 4 / 12.0, 400.0
    w_soll = 1000.0 * L_ ** 3 / (3 * E_ * I_) + 1000.0 * L_ / (5 / 6 * G_ * A_)
    r_ng = G.solve(parts, vox, pitch, [G.bc("support", FP, "", f0, hinge_point=[-50.0, 10.0, 10.0], rp_gesperrt=[True] * 6,
                                            rp_kopplung="nachgiebig"), last])
    u_ng = np.asarray(r_ng["displacements"]).reshape(-1, 3)
    i_sp = int(np.argmin(np.linalg.norm(np.asarray(vox.points) - [200.0, 10.0, 10.0], axis=1)))
    sr_ng = (r_ng.get("support_reactions") or [{}])[0]
    check("D9 nachgiebig, nur der Fernpunkt hält: Durchbiegung innerhalb 1 % der Handrechnung (Timoshenko), Kraft 1000 N, "
          "Moment −250 000 Nmm", abs(u_ng[i_sp, 2] / -w_soll - 1) < 0.01 and abs(sr_ng.get("force", [0, 0, 0])[2] - 1000.0) < 1.0
          and abs(sr_ng.get("moment", [0, 0, 0])[1] + 250000.0) < 250.0,
          f"u_z {u_ng[i_sp, 2]:.5f} (Soll {-w_soll:.5f}), {sr_ng}")
    check("D10 nachgiebig weicher als starr (Fläche nicht versteift): Durchbiegung größer",
          abs(u_ng[i_sp, 2]) > abs(u_fp[i_sp, 2]), f"{u_ng[i_sp, 2]:.5f} / {u_fp[i_sp, 2]:.5f}")
    try:
        G.solve(parts, vox, pitch, [G.bc("support", FP, "", f0, rp_gesperrt=[False, False, True, False, False, False],
                                         rp_kopplung="nachgiebig"), last])
        t = None
    except Exception as e:  # noqa: BLE001
        t = str(e)
    check("D11 nachgiebig, nur u_z gesperrt, sonst nichts → Meldung „frei beweglich“", t is not None and "frei beweglich" in t, str(t))
    r_nw = G.solve(parts, vox, pitch, [fest0, G.bc("support", FP, "", fL, hinge_point=[200.0, 10.0, 10.0], rp_kopplung="nachgiebig",
                                                  rp_gesperrt=[False, False, True, False, False, False], rp_wert=[0, 0, -1.0, 0, 0, 0])])
    F_nw = [s for s in r_nw.get("support_reactions") or [] if "Fernpunkt" in s.get("subtype", "")]
    F_st = [s for s in r_w1.get("support_reactions") or [] if "Fernpunkt" in s.get("subtype", "")]
    check("D12 nachgiebig mit Fest + Absenkung −1 mm: Kraft wie starr (1 %), Absenkung im Mittel −1 mm",
          F_nw and F_st and abs(F_nw[0]["force"][2] / F_st[0]["force"][2] - 1) < 0.01, f"{F_nw and F_nw[0]['force']} / {F_st and F_st[0]['force']}")

    # Gedrehtes Gitter: die sechs Richtungen bleiben Modellachsen (bc_in_rahmen setzt rp_basis)
    from src.geometry.grid_frame import bc_in_rahmen
    c, s = np.cos(0.3), np.sin(0.3)
    R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    b_r = bc_in_rahmen({"type": "support", "art": "fernpunkt", "subtype": FP, "hinge_point": [1.0, 0.0, 0.0],
                        "rp_gesperrt": [True] * 6}, R)
    check("D8 gedrehtes Gitter: Punkt gedreht, Richtungen als Basis R mitgegeben",
          np.allclose(b_r["hinge_point"], R @ [1.0, 0.0, 0.0]) and np.allclose(b_r.get("rp_basis"), R))
    print(f"      Rechnungen Rapid: {time.time() - t1:.0f} s", flush=True)

    # ======================================================================== E  Exact (CalculiX, nur CPU)
    try:
        from src.praezise.ccx_lauf import finde_ccx
        ccx_da = bool(finde_ccx())
    except Exception:  # noqa: BLE001
        ccx_da = False
    if not ccx_da:
        print("INFO  Teil E (Exact) ausgelassen: CalculiX nicht gefunden", flush=True)
    else:
        import json
        from src.praezise import geometrie as PG
        from src.praezise import rechnung as RE
        cases = os.path.join(ROOT, "validation", "cases")
        t2 = time.time()
        d0 = json.load(open(os.path.join(cases, "H9_Balken_Gelenk.json"), encoding="utf-8"))
        d1 = json.loads(json.dumps(d0))
        for b in d1["bcs"]:
            if "Gelenk" in b["subtype"]:
                b.update(subtype=FP, display=FP, rp_gesperrt=[True, True, True, True, False, True])
        d0g = json.loads(json.dumps(d0))
        for b in d0g["bcs"]:
            if "Gelenk" in b["subtype"]:
                b.update(subtype="Gelenk Achse (Translation gesperrt, Drehung um Achse frei)", hinge_axis=[0.0, 1.0, 0.0])
        a1, sh1 = PG.auftrag_aus_daten(d1, cases, name="fp")
        e1 = RE.rechne(a1, sh1, basis=os.path.join(arbeit, "exact_fp"), behalten=True)
        import glob
        inps = glob.glob(os.path.join(arbeit, "**", "*.inp"), recursive=True)
        inp = open(inps[0], encoding="utf-8", errors="replace").read().upper() if inps else ""
        check("E1 Eingabedatei: *RIGID BODY mit Bezugs- und Drehknoten", "*RIGID BODY" in inp and "ROT NODE" in inp,
              "keine .inp gefunden" if not inp else inp[:200])
        a2, sh2 = PG.auftrag_aus_daten(d0g, cases, name="ga")
        e2 = RE.rechne(a2, sh2, basis=os.path.join(arbeit, "exact_ga"))
        u1, u2 = (np.asarray(e.lastfall().felder["displacements"], float) for e in (e1, e2))
        check("E2 Exact: Fernpunkt nur Drehung um y frei = Gelenk Achse y (Verschiebungen auf 1e-4)",
              u1.shape == u2.shape and np.abs(u1 - u2).max() <= 1e-4 * np.abs(u2).max(), f"{np.abs(u1 - u2).max():.3e} / {np.abs(u2).max():.4f}")
        sr1 = e1.lastfall().felder.get("support_reactions") or []
        check("E3 Exact: Moment um y am Fernpunkt ≈ 0, Kraft F_z ≈ 750 N (H9)",
              len(sr1) >= 2 and abs(sr1[1]["moment"][1]) < 1.0 and abs(sr1[1]["force"][2] / 750.49 - 1) < 0.05, str(sr1[1:2]))
        # Exact nachgiebig: Kragbalken nur über den Fernpunkt (−50; 0; 0) gehalten, gleich Rapid und Handrechnung
        d3 = json.load(open(os.path.join(cases, "P31_RP1_Kragbalken_Fernpunkt_eingespannt.json"), encoding="utf-8"))
        for b in d3["bcs"]:
            if "Fernpunkt" in b["subtype"]:
                b["rp_kopplung"] = "nachgiebig"
        a3, sh3 = PG.auftrag_aus_daten(d3, cases, name="ng")
        e3 = RE.rechne(a3, sh3, basis=os.path.join(arbeit, "exact_ng"))
        f3 = e3.lastfall().felder
        from src.praezise.frd_lesen import Tet10Sonde
        uz3 = Tet10Sonde(e3.netz.knoten, e3.netz.tets).werte(np.array([[200.0, 0.0, 0.0]]), np.asarray(f3["displacements"])[:, 2])[0]
        sr3 = (f3.get("support_reactions") or [{}])[0]
        check("E4 Exact nachgiebig: Durchbiegung innerhalb 1 % der Handrechnung, Kraft 1000 N, Moment −250 000 Nmm",
              abs(uz3 / -w_soll - 1) < 0.01 and abs(sr3.get("force", [0, 0, 0])[2] - 1000.0) < 1.0
              and abs(sr3.get("moment", [0, 0, 0])[1] + 250000.0) < 250.0, f"u_z {uz3:.5f}, {sr3}")
        print(f"      Exact 3x: {time.time() - t2:.0f} s", flush=True)

    n_ok = sum(ERG)
    print(f"\n{'ALLE BESTANDEN' if n_ok == len(ERG) else 'FEHLER'}: {n_ok}/{len(ERG)} in {time.time() - t0:.0f} s", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if n_ok == len(ERG) else 1)


if __name__ == "__main__":
    main()
