# testart: gpu
# (braucht ein OpenGL-Fenster: auf dem GitHub-Läufer ohne Grafik Absturz 0xC0000005 nach 3 Prüfungen, TS1)
"""UA6 (U25, U26): Kontaktflächen wählen/anzeigen und starrer Körper – Oberfläche und Auftrag, ohne Rechnung.

Prüft am Hertz-Fall (K4-Geometrie, zwei Bauteile, reibungsfrei):
  1. Vorschlag der Kontaktflächen (kontakt.flaechen_vorschlag): genau die zugewandten Flächen (Zylindermantel ↔
     Oberseite des Blocks), keine Stirnflächen, die die Gegenseite nur an der Kante berühren.
  2. Eigenschaftsfeld des Kontakts: Text „Vorschlag“, Flächen farbig (zwei Bauteile durchscheinend + Flächen kräftig).
  3. Kontakt anlegen „erst Körper A, dann Körper B“: eine Fläche je Bauteil gewählt → Kontakt mit diesen Flächen; nur
     Körper A gewählt → Hinweis, kein Kontakt; Hinzufügen/Entfernen (KT3: kein „Automatisch“ mehr).
  4. Auftrag (auftrag_aus_projekt): gewählte Flächen → kontaktflaechen_a/b und flaechen_a/b (Netzverfeinerung);
     Werkstoff „starr“ → Werkstoff.starr; zwei starre Bauteile im Kontakt → Fehler.
  5. Rechendatei (InpSchreiber an einem kleinen Netz aus zwei Würfeln): *RIGID BODY über das starre Bauteil, Lager seiner
     Flächen am Bezugs-/Drehknoten (Stufenform ≤ 6 Zeilen), keine Randbedingung an abhängigen Knoten.
Bilder: screenshots/ua6/kontaktflaechen_*.png (nicht committen).

Aufruf: venv\\Scripts\\python.exe tests\\test_kontaktflaechen.py
"""
import json
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
BILDER = os.path.join(ROOT, "screenshots", "ua6")

ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info and not ok else ""), flush=True)


def bild(w, name):
    os.makedirs(BILDER, exist_ok=True)
    try:
        from tests.foto_hilfe import foto
        foto(w, os.path.join(BILDER, f"kontaktflaechen_{name}.png"))
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print("Bild nicht möglich:", e)


def teil_rechendatei():
    """Teil 5: zwei Würfel (Tet10), Würfel 1 starr und unten fest, Würfel 0 frei – InpSchreiber ohne ccx."""
    import numpy as np
    from src.praezise.auftrag import Auftrag, Bauteil, Flaeche, Kontaktpaar, Lastfall, Lastschritt, Randbedingung, Werkstoff
    from src.praezise.inp_schreiben import InpSchreiber, Netz
    from src.bc_arten import Art
    # zwei Würfel 0..1 und 0..1 versetzt in z um 1,0 (Spalt 0), je 6 Tet4 → Tet10 mit Mittelknoten
    def wuerfel(z0):
        P = np.array([[x, y, z0 + z] for z in (0, 1) for y in (0, 1) for x in (0, 1)], float)
        T = np.array([[0, 1, 3, 7], [0, 1, 7, 5], [0, 5, 7, 4], [0, 3, 2, 7], [0, 2, 6, 7], [0, 6, 4, 7]])
        return P, T
    P0, T0 = wuerfel(0.0)
    P1, T1 = wuerfel(1.0)
    P = np.vstack([P0, P1])
    T = np.vstack([T0, T1 + 8])
    kanten = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]
    mitte, knoten = {}, list(P)
    T10 = []
    for t in T:
        m = []
        for a, b in kanten:
            k = tuple(sorted((t[a], t[b])))
            if k not in mitte:
                mitte[k] = len(knoten)
                knoten.append(0.5 * (P[k[0]] + P[k[1]]))
            m.append(mitte[k])
        T10.append(list(t) + m)
    X = np.array(knoten)
    T10 = np.array(T10)
    teil = np.array([0] * 6 + [1] * 6)
    oben1 = np.nonzero(np.isclose(X[:, 2], 2.0))[0]
    unten0 = np.nonzero(np.isclose(X[:, 2], 0.0))[0]
    flaechen = [Flaeche(nummer=0, bauteil=1, hash="oben"), Flaeche(nummer=1, bauteil=0, hash="unten")]

    class N(Netz):
        def knoten_von(self, nummern):                   # nur Knotengruppen der beiden Lagerflächen nötig
            return np.unique(np.concatenate([oben1 if n == 0 else unten0 for n in nummern]).astype(np.int64))

        def schwerpunkt(self, nummern):
            return self.knoten[self.knoten_von(nummern)].mean(axis=0)
    netz = N(knoten=X, tets=T10, tet_teil=teil)
    w_starr = Werkstoff(starr=True)
    a = Auftrag(name="t", bauteile=[Bauteil(0, "Block"), Bauteil(1, "Stempel", werkstoff=w_starr)], flaechen=flaechen,
                randbedingungen=[Randbedingung(art=Art.FEST.value, typ="support",
                                               schluessel="L1", anzeige="Fest oben", flaechen=[0]),
                                 Randbedingung(art=Art.FEST.value, typ="support",
                                               schluessel="L2", anzeige="Fest unten", flaechen=[1])],
                kontakte=[Kontaktpaar(0, 1, art="bonded")], lastfaelle=[Lastfall(1)], lastschritte=[Lastschritt(1)])
    s = InpSchreiber(a, netz)
    s._starre_bauteile()
    check("Rechendatei: ein starrer Körper für den Stempel", len(s._starr) == 1 and s._starr_bauteil == {0: [1]},
          f"{s._starr_bauteil}")
    st = set(int(k) for k in s._nsets["ST0"])
    check("Rechendatei: Knotengruppe = alle Knoten des Stempels", st == set(np.unique(T10[teil == 1]).tolist()))
    for r in a.randbedingungen:
        s._lager(r, r.als_bc())
    rand, gl = s._zwang()
    ref, rot = s._starr[0][1], s._starr[0][2]
    an_ref = sorted((k, d) for k, d, _ in rand if k in (ref, rot))
    check("Rechendatei: Lager des starren Körpers = 6 Randwerte an Bezugs-/Drehknoten",
          an_ref == [(ref, 1), (ref, 2), (ref, 3), (rot, 1), (rot, 2), (rot, 3)], f"{an_ref}, Gleichungen {len(gl)}")
    abh = [k for k, _, _ in rand if k < len(X) and k in st]
    check("Rechendatei: keine Randwerte an abhängigen Knoten des starren Körpers", not abh, f"{abh[:5]}")
    unten = [k for k, _, _ in rand if k in set(unten0.tolist())]
    check("Rechendatei: Lager des verformbaren Blocks bleibt an seinen Knoten", len(unten) == 3 * len(unten0),
          f"{len(unten)} statt {3 * len(unten0)}")
    check("Rechendatei: Lagerreaktion am Bezugsknoten (RB0)", s.lager[0].get("dat_kraft") == "RB0"
          and "dat_kraft" not in s.lager[1], f"{[L.get('dat_kraft') for L in s.lager]}")


def main():
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    from src.praezise.kontakt import flaechen_vorschlag
    from src.praezise.geometrie import bauteile_laden

    # 1. Vorschlag
    t = bauteile_laden(os.path.join(ROOT, "validation", "cases", "K4_Hertz_Zylinder.stp"))
    ia, ib, fa, fb = flaechen_vorschlag(t[0]["shape"].wrapped, t[1]["shape"].wrapped, 0.5)
    from build123d import Face
    typ_a = [str(Face(f).geom_type).split(".")[-1] for f in fa]
    typ_b = [str(Face(f).geom_type).split(".")[-1] for f in fb]
    check("Vorschlag: Block genau 1 Fläche (Ebene oben)", typ_a == ["PLANE"], f"{ia} {typ_a}")
    check("Vorschlag: Zylinder genau 1 Fläche (Mantel)", typ_b == ["CYLINDER"], f"{ib} {typ_b}")

    # 2. Oberfläche
    with open(os.path.join(ROOT, "validation", "cases", "P14_Hertz_Zylinder.json"), encoding="utf-8") as f:
        daten = json.load(f)
    pdir = os.path.join(ROOT, "validation", "cases", "varianten")
    os.makedirs(pdir, exist_ok=True)
    daten["cad_path"] = os.path.join(ROOT, "validation", "cases", daten["cad_path"])
    pfad = os.path.join(pdir, "UA6_kontaktflaechen.json")
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    w = M.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.load_project_file(pfad)
    app.processEvents()
    check("Projekt geladen: 2 Bauteile, 1 Kontakt", len(w.cad_parts) == 2 and len(w.contacts) == 1,
          f"{len(w.cad_parts)} / {len(w.contacts)}")
    bild(w, "0_vorher_modell")

    def kontakt_waehlen():
        row = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()).startswith("contact_"))
        w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
        app.processEvents()
        from PySide6.QtCore import QEvent
        app.sendPostedEvents(None, QEvent.DeferredDelete)                  # alte Felder des vorigen Eintrags entfernen
        erw = w.prop_layout.parentWidget().findChild(QPushButton, "kontakt_erweitert")   # SL1: Kontaktflächen stehen unter „Erweitert ▸“
        if erw is not None:
            erw.setChecked(True)
            app.processEvents()

    def texte():
        return [lb.text() for lb in w.findChildren(QLabel) if lb.isVisible()]
    kontakt_waehlen()
    t_ = [x for x in texte() if "Vorschlag" in x]
    check("Eigenschaftsfeld: Vorschlag 1 + 1 Fläche", t_ and "1 an" in t_[0], f"{t_}")
    n_h = len(w._contact_highlight)
    # UA8 (U118, Anwenderwunsch): die Bauteile werden grau gezeigt, nur die 2 Kontaktflächen tragen Blau/Orange
    # (vorher: 2 durchscheinende Bauteil-Überlagerungen + 2 Flächen = 4 Akteure)
    grau = [tuple(round(v, 2) for v in w.actors["cad"][2 * i].prop.color.float_rgb) for i in range(len(w.cad_parts))]
    check("Anzeige: 2 Kontaktflächen hervorgehoben, Bauteile grau", n_h == 2 and w._cad_ist_grau
          and all(g[0] == g[1] == g[2] for g in grau), f"{n_h} {grau}")
    bild(w, "1_vorschlag")

    # 3. Kontakt anlegen: erst A, dann B (Kontakt existiert → bekommt die Flächen)
    dA = w._flaechen_von_hash(0)
    dB = w._flaechen_von_hash(1)
    hA = next(h for h in dA if h.startswith("PLANE") and h.split("_")[-1] == "0.000")
    hB = next(h for h in dB if h.startswith("CYLINDER"))
    from src.geometry.importer import face_to_polydata
    w.selected_faces = [{"face": dA[hA], "hash": hA, "mesh": face_to_polydata(dA[hA]), "part_idx": 0}]
    import src.fenster.bauteile as B
    meldungen = []
    B.QMessageBox.information = staticmethod(lambda *a, **k: meldungen.append(a[2] if len(a) > 2 else ""))
    fragen_ = []                                          # KB2 (N21): bestehender Kontakt anderer Art als Verbund → Rückfrage
    B.QMessageBox.question = staticmethod(lambda *a, **k: (fragen_.append(str(a[2])), B.QMessageBox.Yes)[1])
    w.on_add_contact()
    fk_ = w._bf_register().get("kontakt")                 # BF2: der Hinweis steht im Bedienfenster statt im Meldungsfenster
    if fk_ is not None and fk_.meldung.text():
        meldungen.append(fk_.meldung.text())
    check("Nur Körper A gewählt: Hinweis „Körper B dazuwählen“, nichts geändert",
          meldungen and "Körper B" in meldungen[-1] and "faces_a" not in w.contacts[0], f"{meldungen[-1:]}")
    w.selected_faces.append({"face": dB[hB], "hash": hB, "mesh": face_to_polydata(dB[hB]), "part_idx": 1})
    w.on_add_contact()
    c = w.contacts[0]
    check("A dann B: Kontakt bekommt die gewählten Flächen (Rückfrage wegen der Kontaktart, mit Ja)",
          c.get("faces_a") == [hA] and c.get("faces_b") == [hB] and len(fragen_) == 1 and len(w.contacts) == 1,
          f"{c} {fragen_}")
    kontakt_waehlen()
    t_ = [x for x in texte() if "Von Hand" in x]
    check("Eigenschaftsfeld: „Von Hand gewählt“", bool(t_), f"{texte()[:8]}")
    bild(w, "2_von_hand")
    knopf = {b.text(): b for b in w.findChildren(QPushButton) if b.isVisible()}
    # Entfernen der letzten Fläche einer Seite → Hinweis, Wahl bleibt
    w.selected_faces = [{"face": dB[hB], "hash": hB, "mesh": face_to_polydata(dB[hB]), "part_idx": 1}]
    knopf["Gewählte Flächen entfernen"].click()
    check("Entfernen der letzten Fläche: Hinweis, Wahl bleibt", w.contacts[0].get("faces_b") == [hB]
          and "mindestens eine" in meldungen[-1], f"{meldungen[-1:]}")
    # Hinzufügen einer weiteren Fläche des Blocks
    hA2 = next(h for h in dA if h != hA)
    w.selected_faces = [{"face": dA[hA2], "hash": hA2, "mesh": face_to_polydata(dA[hA2]), "part_idx": 0}]
    knopf["Gewählte Flächen hinzufügen"].click()
    check("Hinzufügen: zweite Fläche am Block", w.contacts[0].get("faces_a") == [hA, hA2], f"{w.contacts[0].get('faces_a')}")
    # Auftrag mit Handwahl
    from src.praezise.geometrie import auftrag_aus_daten
    d2 = w._collect_project_data(os.path.abspath(w.cad_path))
    a, _ = auftrag_aus_daten(d2, pdir)
    k = a.kontakte[0]
    nrA = [f.nummer for f in a.flaechen if f.hash == hA]
    check("Auftrag: kontaktflaechen_a/b und flaechen_a/b aus der Wahl",
          len(k.kontaktflaechen_a) == 2 and len(k.kontaktflaechen_b) == 1 and k.flaechen_a == k.kontaktflaechen_a
          and nrA and nrA[0] in k.kontaktflaechen_a, f"{k}")
    w.findChildren(QPushButton)  # noqa
    knopf = {b.text(): b for b in w.findChildren(QPushButton) if b.isVisible()}
    # KT3 (N88, Anwenderwunsch): kein Knopf „Automatisch“ mehr (verwarf die Wahl ohne Rückfrage, Suchabstand blieb) – ein
    # Kontakt ohne Wahl entsteht nur noch über die Kontakterkennung; hier wie ein solcher Kontakt nachgestellt
    check("KT3: kein Knopf „Automatisch“ im Kontakt", "Automatisch" not in knopf, str(sorted(knopf)))
    w.contacts[0].pop("faces_a", None)
    w.contacts[0].pop("faces_b", None)
    a, _ = auftrag_aus_daten(w._collect_project_data(os.path.abspath(w.cad_path)), pdir)
    check("Auftrag automatisch: keine Wahl", not a.kontakte[0].kontaktflaechen_a and not a.kontakte[0].flaechen_a)

    # 4. Werkstoff starr
    w.part_materials[1] = {**w.material, "starr": True}
    a, _ = auftrag_aus_daten(w._collect_project_data(os.path.abspath(w.cad_path)), pdir)
    check("Werkstoff starr im Auftrag", a.bauteile[1].werkstoff.starr and not a.bauteile[0].werkstoff.starr)
    check("Auftrag mit einem starren Bauteil ohne Fehler", not a.pruefen(), f"{a.pruefen()}")
    w.part_materials[0] = {**w.material, "starr": True}
    a, _ = auftrag_aus_daten(w._collect_project_data(os.path.abspath(w.cad_path)), pdir)
    check("Zwei starre Bauteile im Kontakt: Fehler", any("beide Bauteile sind starr" in x for x in a.pruefen()),
          f"{a.pruefen()}")
    w.part_materials.clear()
    w.close()

    teil_rechendatei()
    n = len(ERG)
    print(f"\n{sum(ERG)}/{n} PASS", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if all(ERG) else 1)


if __name__ == "__main__":
    main()
