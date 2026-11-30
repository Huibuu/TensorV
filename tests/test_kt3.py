# -*- coding: utf-8 -*-
# testart: gpu
"""
KT3 (Runde P Teil 2, Welle 2; Befunde N84, N85, N88, N89, N90, N91 der Nutzerprüfung NP1, Doku 33 „## KT3“):
Kontakt am Schnapphaken – Suchabstand, Kontaktdruck der Gegenseite, Kontaktdialog, Anzeige bei unwirksamem Kontakt.

Referenzfall: Projekt des Nutzers „P18_Schnapphaken“ (<Referenzordner>, Kopie; Reibung μ 0,2, Suchabstand 4,0 mm, 9 + 7
Kontaktflächen, Verschiebung −5 mm, Rapid). Rechnung wie im Programm (Hauptfenster offscreen, Projekt laden, on_solve).
  A  Prüfliste: Referenz ohne „sehr groß“; ohne Flächenwahl Warnung mit gemessenem Abstand (0,173 mm) und Knopf
     „Auf 0.52 mm setzen“ (nie wirkungslos); ohne Suchabstand (früher „Automatisch“, Standard 0,114 mm) Warnung „keine
     Kontaktfläche … 0,173 mm auseinander“ mit Knopf (N84, N89, N90).
  B  Kontaktdialog: kein „Automatisch“, kein „Erweitert“, Knöpfe „Gewählte Flächen hinzufügen/entfernen“ ganz lesbar und
     sichtbar; fehlender Suchabstand zeigt den gerechneten Wert 0,114 mm statt 0,100 mm (N88, N90).
  C  Neuer Kontakt aus gewählten Flächen (Schräge ↔ Block-Radius): Suchabstand aus dem gemessenen Abstand (0,52 mm).
  D  Rechnung Referenz mit 3 Lastschritten (wie Befund B6): kein Kontaktdruck am unteren Radius der Hakenspitze, Druck
     der Gegenseite an der Berührstelle; Reibkraft/Normalkraft 0,2 ± 5 % (N85).
  E  Rechnung mit dem Vorschlag 0,52 mm (1 Lastschritt): Kontakt wirkt (Kräfte, μ), keine Meldung „ohne Kontaktfläche“.
  F  Anzeige: Kontaktdruck ohne Kontaktpunkte bzw. bei offenem Kontakt → „Kein Kontakt wirksam …“ (N91).
Dauer ca. 4 min (zwei Rapid-Rechnungen ~1,5–2 min).
"""
import os
import sys
import json
import time
import shutil
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
QUELLE = r"<Referenzordner>\P18_Schnapphaken"
ERG = []
MU = 0.2


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def kopie(n_schritte=1, such=None):
    """Projektordner kopieren (nie im Original arbeiten); optional Lastschritte/Suchabstand setzen."""
    ziel = tempfile.mkdtemp(prefix="test_kt3_")
    for f in os.listdir(QUELLE):
        if os.path.isfile(os.path.join(QUELLE, f)):
            shutil.copy2(os.path.join(QUELLE, f), ziel)
    pj = os.path.join(ziel, "P18_Schnapphaken.json")
    d = json.load(open(pj, encoding="utf-8"))
    for b in d["bcs"]:
        if b["type"] == "displacement" and n_schritte > 1:
            b["schritte"] = {str(j): j / n_schritte for j in range(1, n_schritte + 1)}
    if such is not None:
        for c in d["contacts"]:
            c["search"] = float(such)
    json.dump(d, open(pj, "w", encoding="utf-8"), ensure_ascii=False)
    return ziel, pj


def main():
    import numpy as np
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from src.fenster.ergebnis import CONTACT_RESULT_NAMES

    if not os.path.isdir(QUELLE):
        print(f"SKIP: Projekt {QUELLE} fehlt")
        return 0
    meldungen = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, a[1] if len(a) > 1 else "",
                                                                                      str(a[2]) if len(a) > 2 else ""))))
    from src.physics import solver as S
    fang = {}
    alt_init = S.WarpSolver.__init__

    def init_(self, *a, **k):
        alt_init(self, *a, **k)
        fang["solver"] = self
    S.WarpSolver.__init__ = init_
    w = M.MainWindow()
    w._show_error_dialog = lambda title, short_text, details="": meldungen.append(("critical", title, short_text))
    w.update_results_visualization = lambda *a, **k: None
    ordner = []

    def laden(n_schritte=1, such=None):
        z, pj = kopie(n_schritte, such)
        ordner.append(z)
        w.load_project_file(pj)
        app.processEvents()
        return w.contacts[0]

    def pruef():
        return [(p.stufe, p.text, p.beheben) for p in w._pruefpunkte_kontakt()]

    # ------------------------------------------------------------------ A  Prüfliste
    print("-- A Prüfliste Suchabstand", flush=True)
    c = laden()
    pp = pruef()
    check("A1 Referenz (4 mm, 9 + 7 gewählte Flächen): keine Meldung „sehr groß“",
          not any("sehr groß" in t for _, t, _ in pp), str(pp))
    check("A2 Referenz: keine Meldung „keine Kontaktfläche“", not any("keine Kontaktfläche" in t for _, t, _ in pp), str(pp))
    abst = w._kontaktflaechen_abstand(0, None, 1, None)
    check("A3 Startabstand Haken–Block gemessen 0,173 mm", abst is not None and abs(abst - 0.17321) < 1e-3, f"{abst}")
    c.pop("faces_a", None)
    c.pop("faces_b", None)
    pp = pruef()
    gross = [x for x in pp if "sehr groß" in x[1]]
    check("A4 ohne Flächenwahl, 4 mm: Warnung „sehr groß“ nennt Abstand und Abhilfe",
          gross and "0.173 mm auseinander" in gross[0][1] and "0.52 mm genügt" in gross[0][1], str(gross))
    check("A5 Knopf „Auf 0.52 mm setzen“ (statt „Automatisch“)", gross and gross[0][2] is not None
          and gross[0][2][0] == "Auf 0.52 mm setzen", str(gross[0][2] if gross else None))
    if gross and gross[0][2] is not None:
        gross[0][2][1]()
    check("A6 nach dem Knopf: Suchabstand 0,52 mm, Kontaktflächen werden gefunden, keine Warnung mehr",
          abs(float(c.get("search", 0)) - 0.52) < 1e-9 and not pruef(), f"{c.get('search')} {pruef()}")
    c = laden()
    c.pop("search", None)                                           # Zustand nach dem früheren Knopf „Automatisch“
    pp = pruef()
    leer = [x for x in pp if "keine Kontaktfläche" in x[1]]
    check("A7 ohne Suchabstand (Standard 0,114 mm): Warnung „keine Kontaktfläche innerhalb … 0.114 mm“ mit Abstand 0,173 mm",
          leer and "0.114 mm" in leer[0][1] and "0.173 mm auseinander" in leer[0][1], str(leer))
    check("A8 … mit Knopf „Auf 0.52 mm setzen“", leer and leer[0][2] is not None and leer[0][2][0] == "Auf 0.52 mm setzen",
          str(leer[0][2] if leer else None))

    # Exact: Suchabstand muss den Gleitweg abdecken (nur Flächen, die zu Beginn im Suchabstand liegen)
    c = laden()
    modus_alt = w.modus
    w.modus = "praezise"
    pp = [x for x in pruef() if "Exact nimmt nur" in x[1]]
    check("A9 Exact, Referenz 4 mm bei 5 mm Weg: kein Hinweis (Schräge, Oberseite, Rastfläche im Suchabstand)", not pp, str(pp))
    c["search"] = 0.52
    pp = [x for x in pruef() if "Exact nimmt nur" in x[1]]
    check("A10 Exact, Vorschlag 0,52 mm bei 5 mm Weg: Hinweis mit Knopf „Auf 5.2 mm setzen“",
          pp and pp[0][0] == "hinweis" and pp[0][2] is not None and pp[0][2][0] == "Auf 5.2 mm setzen", str(pp))
    w.modus = modus_alt
    check("A11 Rapid, 0,52 mm: kein Exact-Hinweis", not [x for x in pruef() if "Exact nimmt nur" in x[1]])

    # ------------------------------------------------------------------ B  Kontaktdialog
    print("-- B Kontaktdialog", flush=True)
    from src.physics.contact import default_search_distance
    std = default_search_distance([p["mesh"] for p in w.cad_parts])
    w.contacts[0].pop("search", None)                              # Zustand nach dem früheren Knopf „Automatisch“
    f = w._kontakt_aendern(0, None)
    app.processEvents()
    f.show()
    f.resize(440, f.sizeHint().height())
    app.processEvents()
    knoepfe = [b for b in f.findChildren(QPushButton) if b.isVisible()]
    texte = [b.text() for b in knoepfe]
    check("B1 kein Knopf „Automatisch“", "Automatisch" not in texte, str(texte))
    check("B2 kein „Erweitert“ (Fenster-Knopf aus, kein Knopf im Feld)",
          not f.erweitert_knopf.isVisible() and not any(t.startswith("Erweitert") for t in texte), str(texte))
    fl = [b for b in knoepfe if b.text() in ("Gewählte Flächen hinzufügen", "Gewählte Flächen entfernen")]
    check("B3 „Gewählte Flächen hinzufügen/entfernen“ sichtbar", len(fl) == 2, str(texte))
    ganz = [(b.text(), b.width(), b.fontMetrics().horizontalAdvance(b.text())) for b in fl]
    check("B4 beide Knöpfe ganz lesbar (Textbreite + Rand < Knopfbreite)",
          fl and all(tw + 12 <= bw for _, bw, tw in ganz), str(ganz))
    check("B5 kein unbeschrifteter Knopf", all(t.strip() not in ("", "·") for t in texte), str(texte))
    from PySide6.QtWidgets import QDoubleSpinBox
    sp = [s for s in f.findChildren(QDoubleSpinBox) if s.isVisible() and "Flächen beider Bauteile" in s.toolTip()]
    check("B6 Suchabstand ohne Wert zeigt den gerechneten Standard (0,114 mm statt 0,100 mm)",
          sp and abs(sp[0].value() - round(std, 3)) < 1e-6 and abs(std - 0.114) < 1e-3, f"{[s.value() for s in sp]} {std:.4f}")
    lb = [x.text() for x in f.findChildren(type(f.auswahl_text)) if x.isVisible() and "Kontaktflächen" in x.text()]
    check("B7 Kontaktflächen-Zeile ohne Umweg sichtbar", bool(lb) or any("Kontaktflächen" in t for t in
          [x.text() for x in f.findChildren(type(f.auswahl_text)) if x.isVisible()]), str(lb))
    f.abbrechen_und_schliessen()
    app.processEvents()

    # ------------------------------------------------------------------ C  Neuer Kontakt mit Vorschlag
    print("-- C neuer Kontakt", flush=True)
    c = laden()
    d0, d1 = w._flaechen_von_hash(0), w._flaechen_von_hash(1)
    h_schraege = next(h for h in d0 if h.startswith("PLANE_7.324"))
    h_radius = next(h for h in d1 if h.startswith("CYLINDER_1.257_19.912"))
    w.contacts = []
    w._refresh_contact_items()
    w.selected_faces = [{"face": d0[h_schraege], "hash": h_schraege, "part_idx": 0},
                        {"face": d1[h_radius], "hash": h_radius, "part_idx": 1}]
    r = w._kontakt_aus_auswahl(lambda t: meldungen.append(("melden", t, "")))
    check("C1 Kontakt angelegt", r is not False and len(w.contacts) == 1, str(w.contacts))
    check("C2 Suchabstand aus dem gemessenen Abstand (0,173 mm · 3 → 0,52 mm), nicht der Standard 0,114 mm",
          w.contacts and abs(float(w.contacts[0]["search"]) - 0.52) < 1e-9, f"{w.contacts[0].get('search') if w.contacts else None}")
    check("C3 neuer Kontakt: keine Prüflisten-Warnung", not pruef(), str(pruef()))

    # ------------------------------------------------------------------ D  Rechnung Referenz, 3 Lastschritte
    print("-- D Rechnung Referenz (Rapid, 3 Lastschritte, ca. 2 min)", flush=True)
    laden(3)
    meldungen.clear()
    t0 = time.perf_counter()
    w.computed_results = None
    w.on_solve()
    dt = time.perf_counter() - t0
    res = w.computed_results or {}
    schritte = list(res.get("schritte") or []) + [res]
    print(f"Rechnung {dt:.1f} s, {len(schritte)} Lastschritte", flush=True)
    check("D1 drei Lastschritte gerechnet", len(schritte) == 3 and res.get("converged", True), str(len(schritte)))
    pts = np.asarray(fang["solver"].voxel_mesh.points if "solver" in fang else np.zeros((0, 3)), dtype=np.float64)
    for k in (1, 2):
        r_ = schritte[k - 1]
        ck = r_.get("contact") or {}
        p = np.asarray(ck.get("pressure", []))
        xm = np.asarray(ck.get("master_points", np.zeros((0, 3))))
        traeger = p > 1e-3 * max(float(p.max()) if len(p) else 0.0, 1e-30)
        am_radius = traeger & (xm[:, 0] > 19.85) & (xm[:, 2] < 0.1) if len(xm) else traeger
        check(f"D2.{k} Lastschritt {k}: kein Gegenpunkt mit Druck am unteren Radius der Hakenspitze (x > 19,85, z < 0,1)",
              len(p) and traeger.any() and not am_radius.any(), f"{int(am_radius.sum())} von {int(traeger.sum())}")
        npc = np.asarray(r_.get("nodal_contact_pressure", []))
        if len(pts) == len(npc):
            mk = (npc > 1e-3 * npc.max()) & (pts[:, 0] > 19.85) & (pts[:, 2] < 0.1)
            check(f"D3.{k} Lastschritt {k}: Knotenfeld Kontaktdruck am unteren Radius 0", not mk.any(),
                  f"{int(mk.sum())} Knoten, max {float(npc[mk].max()) if mk.any() else 0:.3g} MPa")
        sm = (ck.get("summary") or [{}])[0]
        q = float(sm.get("friction_force", 0.0)) / max(float(sm.get("normal_force", 0.0)), 1e-30)
        check(f"D4.{k} Lastschritt {k}: Reibkraft/Normalkraft = μ ± 5 %", abs(q / MU - 1.0) <= 0.05,
              f"{q:.4f} (Fn {sm.get('normal_force', 0):.3f} N)")
        st = list(r_.get("stellungen") or [])
        qs = [float(e.get("reibkraft") or 0) / float(e["normalkraft"]) for e in st if float(e.get("normalkraft") or 0) > 0.5]
        check(f"D5.{k} Stellungen in Lastschritt {k} (Fn > 0,5 N): Reibkraft/Normalkraft = μ ± 5 %",
              qs and all(abs(x / MU - 1.0) <= 0.05 for x in qs), f"{len(qs)} Stellungen, {min(qs or [0]):.4f} … {max(qs or [0]):.4f}")
    check("D6 keine Meldung „ohne Kontaktfläche“", not any("ohne Kontaktfläche" in str(m) for m in meldungen), str(meldungen[:3]))

    # ------------------------------------------------------------------ F  Anzeige bei unwirksamem Kontakt (Ergebnis D)
    print("-- F Anzeige „kein Kontakt wirksam“", flush=True)
    voll = res
    w._sync_result_combo()
    if w.result_combo.findText("Kontaktdruck (MPa)") < 0:
        w.result_combo.addItem("Kontaktdruck (MPa)")
    w.result_combo.setCurrentText("Kontaktdruck (MPa)")
    w.computed_results = schritte[0]
    check("F1 Lastschritt 1 (Kontakt trägt): Bild normal", w.kontakt_unwirksam_text() is None, str(w.kontakt_unwirksam_text()))
    w.computed_results = schritte[2]
    t3 = w.kontakt_unwirksam_text() or ""
    check("F2 Lastschritt 3 (eingerastet, Druck ~1e−18 MPa): „Kein Kontakt wirksam in diesem Schritt“",
          t3.startswith("Kein Kontakt wirksam in diesem Schritt"), t3)
    if w.result_combo.findText("Kontaktspalt (mm)") < 0:
        w.result_combo.addItem("Kontaktspalt (mm)")
    w.result_combo.setCurrentText("Kontaktspalt (mm)")
    check("F3 Kontaktspalt bleibt bei offenem Kontakt ein Bild", w.kontakt_unwirksam_text() is None)
    w.computed_results = dict(schritte[2], contact={"pressure": np.zeros(0), "status": np.zeros(0)})
    t0_ = w.kontakt_unwirksam_text() or ""
    check("F4 keine Kontaktpunkte (Kontakt fand keine Fläche): „Kein Kontakt wirksam – …“ auch beim Spalt",
          t0_.startswith("Kein Kontakt wirksam –"), t0_)
    w.result_combo.setCurrentText("Kontaktdruck (MPa)")
    check("F5 … und beim Druck", (w.kontakt_unwirksam_text() or "").startswith("Kein Kontakt wirksam –"))
    check("F6 Kontaktgrößen der Liste bekannt", "Kontaktdruck (MPa)" in CONTACT_RESULT_NAMES)
    w.computed_results = voll

    # ------------------------------------------------------------------ E  Rechnung mit dem Vorschlag 0,52 mm
    print("-- E Rechnung mit Suchabstand 0,52 mm (Rapid, 1 Lastschritt, ca. 1,5 min)", flush=True)
    laden(1, such=0.52)
    meldungen.clear()
    t1 = time.perf_counter()
    w.computed_results = None
    w.on_solve()
    dt1 = time.perf_counter() - t1
    res = w.computed_results or {}
    st = list(res.get("stellungen") or [])
    fn = [float(e.get("normalkraft") or 0) for e in st]
    qs = [float(e.get("reibkraft") or 0) / x for e, x in zip(st, fn) if x > 0.5]
    print(f"Rechnung {dt1:.1f} s, {len(st)} Stellungen, Fn max {max(fn or [0]):.3f} N", flush=True)
    check("E1 Kontakt wirkt (Normalkraft in den Stellungen > 1 N)", max(fn or [0]) > 1.0, f"{max(fn or [0]):.3f} N")
    check("E2 Reibkraft/Normalkraft in den tragenden Stellungen (Fn > 0,5 N): Median μ ± 5 %",
          qs and abs(float(np.median(qs)) / MU - 1.0) <= 0.05, f"{len(qs)} Stellungen, Median {float(np.median(qs or [0])):.4f}")
    check("E3 eingerastet (Normalkraft am Ende 0)", fn and max(fn[-3:]) < 1e-3, str([round(x, 4) for x in fn[-3:]]))
    # Messung KT3: 4 mm / 1,0 / 0,5 mm Fn max 12,92 N (alle Stellungen gleich), 0,26 mm 20,69 N – Vorschlag nicht schlechter als 4 mm
    check("E5 Kraftspitze beim Einschnappen nicht größer als mit 4 mm (12,92 N)", max(fn or [0]) <= 12.93,
          f"{max(fn or [0]):.3f} N")
    check("E6 Stellung 34 wie beim Nutzer (2,87 N)", len(fn) > 33 and abs(fn[33] - 2.87) < 0.02, f"{fn[33] if len(fn) > 33 else None}")
    check("E4 keine Meldung „ohne Kontaktfläche“", not any("ohne Kontaktfläche" in str(m) for m in meldungen), str(meldungen[:3]))
    print(f"Dauer Rechnungen {dt:.1f} s + {dt1:.1f} s", flush=True)
    w.computed_results = None
    for z in ordner:
        shutil.rmtree(z, ignore_errors=True)
    print(f"\nGESAMT: {sum(ERG)}/{len(ERG)} bestanden", flush=True)
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(rc)
