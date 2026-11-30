# testart: gpu
# (braucht ein OpenGL-Fenster, wie test_kontaktflaechen)
"""KT1 (Doku 59 N9, N12): Stirnflächen als Kontaktflächen wählen und Kontaktmarkierung bei Explosion.

Testbaugruppe (selbst gebaut): Platte 40×40×10 mm mit zwei Sackbohrungen (oben Ø10 mm × 5 mm tief, unten Ø10 mm × 3 mm tief)
und zwei Bolzen Ø9,8 mm, deren Stirnflächen genau auf dem Bohrungsgrund liegen (Stirnfläche ↔ Stirnfläche).
  1. Vorschlag (kontakt.flaechen_vorschlag): Stirnflächen und Mantel/Bohrungswand werden gefunden.
  2. Klick auf eine Stelle, an der zwei Flächen deckungsgleich liegen: erster Klick wählt die Fläche des einen Bauteils,
     Strg + Klick auf dieselbe Stelle die des anderen (vorher: immer nur das Bauteil mit der kleineren Nummer).
  3. „Kontakt anlegen“ mit den beiden Stirnflächen und danach „Gewählte Flächen hinzufügen“ für die übrigen Flächen
     (Bohrungswand ↔ Mantel): je Seite beliebig viele Flächen; Auftrag bekommt alle.
  4. Alle vier Kontaktflächen eines Bolzens (Stirnfläche, Mantel, Bohrungsgrund, Bohrungswand) in einem Kontakt.
  5. Explosion: die farbigen Kontaktflächen (blau/rot) wandern mit ihrem Bauteil; ohne Explosion unverändert.
Bilder: screenshots/ergebnisse/KT1_*.png (nicht committen).

Aufruf: venv\\Scripts\\python.exe tests\\test_kt1_stirnkontakt.py
"""
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")

ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info and not ok else ""), flush=True)


def bild(w, name):
    os.makedirs(BILDER, exist_ok=True)
    try:
        from tests.foto_hilfe import foto
        foto(w, os.path.join(BILDER, f"KT1_{name}.png"))
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print("Bild nicht möglich:", e)


def baugruppe(pfad):
    """Platte mit zwei Sackbohrungen und zwei Bolzen, Stirnflächen auf dem Bohrungsgrund → STEP."""
    from build123d import Align, Box, Compound, Cylinder, Pos, export_step
    A = (Align.CENTER, Align.CENTER, Align.MIN)
    platte = Box(40, 40, 10, align=A)
    platte -= Pos(0, 0, 5) * Cylinder(5.0, 5.0, align=A)                    # oben: Grund bei z = 5
    platte -= Pos(0, 0, 0) * Cylinder(5.0, 3.0, align=A)                     # unten: Grund bei z = 3
    bolzen1 = Pos(0, 0, 5) * Cylinder(4.9, 5.0, align=A)                     # Stirnfläche z = 5 auf dem Grund (oben)
    bolzen2 = Pos(0, 0, 0) * Cylinder(4.9, 3.0, align=A)                     # Stirnfläche z = 3 auf dem Grund (unten)
    export_step(Compound(children=[platte, bolzen1, bolzen2]), pfad)


def main():
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication.instance() or QApplication(sys.argv)
    import numpy as np
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    import src.fenster.bauteile as B
    from src.geometry.importer import face_to_polydata
    meldungen = []
    B.QMessageBox.information = staticmethod(lambda *a, **k: meldungen.append(a[2] if len(a) > 2 else ""))

    pfad = os.path.join(tempfile.mkdtemp(), "kt1_baugruppe.step")
    baugruppe(pfad)
    w = M.MainWindow()
    w.resize(1500, 950)
    w.show()
    w.on_import_cad(pfad)
    app.processEvents()
    check("Testbaugruppe geladen: 3 Bauteile", len(w.cad_parts) == 3, f"{len(w.cad_parts)}")
    # Reihenfolge der Bauteile feststellen: Platte = größtes Volumen
    vol = [p["shape"].volume for p in w.cad_parts]
    platte = int(np.argmax(vol))
    bolzen = [i for i in range(3) if i != platte]
    # oberer Bolzen = der mit der Schwerpunkthöhe > 5
    b_oben = max(bolzen, key=lambda i: w.cad_parts[i]["shape"].center().Z)
    b_unten = min(bolzen, key=lambda i: w.cad_parts[i]["shape"].center().Z)

    # 1. Vorschlag: Stirnflächen werden gefunden
    from src.praezise.kontakt import flaechen_vorschlag
    from build123d import Face
    _, _, fa, fb = flaechen_vorschlag(w.cad_parts[platte]["shape"].wrapped, w.cad_parts[b_oben]["shape"].wrapped, 0.5)
    typen_a = sorted(str(Face(f).geom_type).split(".")[-1] for f in fa)
    typen_b = sorted(str(Face(f).geom_type).split(".")[-1] for f in fb)
    check("Vorschlag Platte ↔ oberer Bolzen: Bohrungsgrund (Ebene) und Bohrungswand (Zylinder)",
          typen_a == ["CYLINDER", "PLANE"] and typen_b == ["CYLINDER", "PLANE"], f"{typen_a} {typen_b}")

    # 2. Klick auf deckungsgleiche Flächen: erst Platte, dann Bolzen (Strg), dann wieder abwählen
    punkt = (0.0, 0.0, 5.0)
    w._pick_teil = None
    w._process_pick(punkt, False)
    t1 = [f["part_idx"] for f in w.selected_faces]
    check("Klick auf den Bohrungsgrund wählt EINE Fläche", len(t1) == 1, f"{t1}")
    w._pick_teil = None
    w._process_pick(punkt, True)
    t2 = sorted(f["part_idx"] for f in w.selected_faces)
    check("Strg + Klick an derselben Stelle wählt die Stirnfläche des anderen Bauteils dazu",
          len(t2) == 2 and set(t2) == {platte, b_oben}, f"{t2} (Platte {platte}, Bolzen oben {b_oben})")

    w._pick_teil = None
    w._process_pick(punkt, True)
    check("Strg + Klick an der Stelle, wenn beide gewählt sind: beide Flächen wieder abgewählt", not w.selected_faces,
          f"{[f['part_idx'] for f in w.selected_faces]}")
    w._pick_teil = None
    w._process_pick(punkt, True)
    w._pick_teil = None
    w._process_pick(punkt, True)
    check("Danach wieder beide wählbar", sorted(f["part_idx"] for f in w.selected_faces) == sorted([platte, b_oben]))

    # 3. Kontakt anlegen mit den beiden Stirnflächen
    w.on_add_contact()
    idx = next((i for i, c in enumerate(w.contacts) if {c["part_a"], c["part_b"]} == {platte, b_oben}), None)
    c = w.contacts[idx] if idx is not None else {}
    check("Kontakt Platte ↔ Bolzen mit je einer Stirnfläche angelegt",
          idx is not None and len(c.get("faces_a", [])) == 1 and len(c.get("faces_b", [])) == 1
          and all(h.startswith("PLANE") for h in c.get("faces_a", []) + c.get("faces_b", [])), f"{c}")
    # weitere Flächen (Bohrungswand und Mantel) über „Gewählte Flächen hinzufügen“
    from src.fenster.hilfen import face_hash
    dA, dB = w._flaechen_von_hash(c["part_a"]), w._flaechen_von_hash(c["part_b"])
    c["type"] = "frictionless" if "frictionless" in B.CONTACT_TYPES else B.CONTACT_TYPES[1]
    zyl_a = [h for h in dA if h.startswith("CYLINDER") and abs(float(h.split("_")[1]) - 2 * np.pi * 5 * 5) < 1.0]
    zyl_b = [h for h in dB if h.startswith("CYLINDER")]
    check("Bohrungswand und Mantel gefunden", len(zyl_a) == 1 and len(zyl_b) == 1, f"{zyl_a} {zyl_b}")
    w.selected_faces = [{"face": dA[h], "hash": h, "mesh": face_to_polydata(dA[h]), "part_idx": c["part_a"]} for h in zyl_a] + \
                       [{"face": dB[h], "hash": h, "mesh": face_to_polydata(dB[h]), "part_idx": c["part_b"]} for h in zyl_b]
    w.setup_tree.clearSelection()
    row = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r).data() == f"contact_{idx}")
    w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
    app.processEvents()
    erw = next(iter(reversed([x for x in w.prop_layout.parentWidget().findChildren(QPushButton, "kontakt_erweitert") if x.isVisible()])), None)   # TN1 (RG-04): seit SL1 unter „Erweitert ▸“
    if erw is not None and not erw.isChecked():
        erw.setChecked(True)
        app.processEvents()
    knopf = {b.text(): b for b in w.findChildren(QPushButton) if b.isVisible()}
    knopf["Gewählte Flächen hinzufügen"].click()
    check("Alle vier Kontaktflächen des Bolzens im Kontakt (2 je Seite)",
          len(c.get("faces_a", [])) == 2 and len(c.get("faces_b", [])) == 2, f"{c.get('faces_a')} {c.get('faces_b')}")
    from src.praezise.geometrie import auftrag_aus_daten
    d2 = w._collect_project_data(pfad)
    a, _ = auftrag_aus_daten(d2, tempfile.mkdtemp())
    k = a.kontakte[0]
    check("Auftrag: je Seite zwei Kontaktflächen", len(k.kontaktflaechen_a) == 2 and len(k.kontaktflaechen_b) == 2, f"{k}")
    # „Kontakte neu erkennen“ findet das Paar ebenfalls
    n_alt = len(w.contacts)
    w.contacts.clear()
    w._detect_contacts(report=False)
    paare = {frozenset((c_["part_a"], c_["part_b"])) for c_ in w.contacts}
    check("Kontakte neu erkennen: Platte ↔ beide Bolzen", {frozenset((platte, b_oben)), frozenset((platte, b_unten))} <= paare,
          f"{paare}")
    w.contacts.clear()
    w.contacts.append(c)
    w._refresh_contact_items()
    # Auswahl nach Anlegen: Kontakt anzeigen (blau/rot)
    row = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r).data() == "contact_0")
    w.setup_tree.clearSelection()
    w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
    app.processEvents()
    n_h = len(w._contact_highlight)
    check("Kontaktflächen blau/rot hervorgehoben (4 Flächen)", n_h == 4, f"{n_h}")
    w.plotter.camera_position = [(90, -110, 45), (0, 0, 5), (0, 0, 1)]         # schräg von der Seite, für beide Bilder gleich
    bild(w, "ohne_explosion")

    # 5. Explosion: Markierung wandert mit
    def pos_marken():
        return [np.array(a.GetPosition()) for a in w._contact_highlight]
    ohne = pos_marken()
    check("Ohne Explosion: Markierungen unverschoben", all(np.allclose(p, 0) for p in ohne), f"{ohne}")
    w.explode_btn.setChecked(True)
    app.processEvents()
    off = w._explode_offsets()
    teile = [c["part_a"], c["part_a"], c["part_b"], c["part_b"]]
    mit = pos_marken()
    # Reihenfolge der Markierungen: erst Seite A, dann Seite B
    soll = [off[c["part_a"]]] * 2 + [off[c["part_b"]]] * 2
    check("Explosion: Markierungen folgen dem Versatz ihres Bauteils",
          len(mit) == 4 and all(np.allclose(p, s, atol=1e-9) for p, s in zip(mit, soll)) and np.linalg.norm(off[c["part_b"]]) > 1.0,
          f"{mit} soll {soll}")
    w.EXPLODE_FACTOR = 8.0                                                      # nur für das Bild: Versatz deutlich sichtbar
    w._apply_explosion()
    app.processEvents()
    mit8 = pos_marken()
    check("Explosion (Faktor 8): Markierungen folgen weiter", all(np.allclose(p, s_, atol=1e-9) for p, s_ in zip(
        mit8, [w._explode_offsets()[c["part_a"]]] * 2 + [w._explode_offsets()[c["part_b"]]] * 2)))
    bild(w, "mit_explosion")
    del w.EXPLODE_FACTOR
    w.explode_btn.setChecked(False)
    app.processEvents()
    check("Explosion aus: Markierungen wieder unverschoben", all(np.allclose(p, 0) for p in pos_marken()), f"{pos_marken()}")
    # Markierung eines ganzen Bauteils (Bauteil im Baum) folgt ebenfalls
    w.explode_btn.setChecked(True)
    app.processEvents()
    w._highlight_parts([(b_oben, "#0050ff")])
    pm = np.array(w._contact_highlight[0].GetPosition())
    check("Explosion: auch die Hervorhebung eines Bauteils folgt dem Versatz", np.allclose(pm, w._explode_offsets()[b_oben]),
          f"{pm}")
    w.explode_btn.setChecked(False)
    w.close()
    print(f"\n{sum(ERG)}/{len(ERG)} PASS", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if all(ERG) else 1)


if __name__ == "__main__":
    main()
