# testart: cpu
"""UA9 (Nutzerwünsche 04.11.2026, Doku 57 § 4 U111–U113, U105, U133, U134, U129).
Aufruf: venv/Scripts/python.exe tests/test_ua9.py

Prüft ohne GPU:
- Beispiel des Nutzers (Datenformat R5): Schritt 1 Weg −5/0/0 mm, Schritt 2 „frei“ in x (0/0 bleiben fest) und
  zusätzlich Kraft 5/0/0 N im Schritt 2 → Schrittzahl 2, freie Richtungen je Schritt, Faktoren je Schritt.
- U111: je Lastfall die Komponenten aus der Tabelle (bc_in_case), nicht der Dialogwert (Kleiderhaken 2 mm / −5 mm).
- U133: Querkontraktionszahl ν nur 0 … unter 0,5; Eingabeprüfung „nu“ (input_check).
- R5: „frei“ mit falscher Anzahl Angaben → SchrittFehler mit Text.
"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src import bc_arten as BA  # noqa: E402
from src.ui.input_check import check_text  # noqa: E402
from src.ui.load_case_table import bc_in_case, case_vector  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok = ok and bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


# --- 1. Beispiel des Nutzers: Schritt 1 Weg −5/0/0, Schritt 2 frei in x + Kraft 5/0/0 N ---
weg = {"type": "displacement", "subtype": "Verschiebung Vektor", "display": "Weg", "art": "verschiebung_vektor",
       "value": [-5.0, 0.0, 0.0],
       "schritte": {"1": {"faktor": 1.0, "frei": [False, False, False]},
                    "2": {"faktor": 1.0, "frei": [True, False, False]}}}
kraft = {"type": "force", "subtype": "Kraft Vektor", "display": "Kraft 5/0/0", "art": "kraft_vektor",
         "value": [5.0, 0.0, 0.0], "schritte": {"2": 1.0}}
bcs = [weg, kraft]

check("Beispiel: Schrittzahl = 2", BA.schrittzahl(bcs) == 2, BA.schrittzahl(bcs))
check("Beispiel: Schritt 1 nichts frei", BA.schritt_frei(weg, 1) is None, BA.schritt_frei(weg, 1))
check("Beispiel: Schritt 2 frei in x", BA.schritt_frei(weg, 2) == [True, False, False], BA.schritt_frei(weg, 2))
check("Beispiel: Weg Faktor Schritt 1 = 1", BA.schritt_faktor(weg, 1, 2) == 1.0)
check("Beispiel: Kraft Schritt 1 = 0 N", BA.schritt_faktor(kraft, 1, 2) == 0.0)
check("Beispiel: Kraft Schritt 2 = 1 (5 N)", BA.schritt_faktor(kraft, 2, 2) == 1.0)
check("Beispiel: Schritt-Angaben gelten (keine Fehlermeldung)", BA.pruefe_schritte(weg) is None and
      BA.pruefe_schritte(kraft) is None)

# Standard ohne Angaben: letzter Schritt = 1 (Kraft ohne Tabelle)
ohne = {"type": "force", "subtype": "Kraft", "value": 10.0}
check("Ohne Angaben: Faktor im letzten Schritt 1", BA.schritt_faktor(ohne, 2, 2) == 1.0 and
      BA.schritt_faktor(ohne, 1, 2) == 0.0)

# Zahl statt dict bleibt gültig (gemischte Tabelle)
gemischt = {"type": "displacement", "subtype": "Verschiebung Vektor", "value": [-5.0, 0.0, 0.0],
            "schritte": {"1": 0.5, "2": {"faktor": 1.0, "frei": [True, False, False]}}}
check("Gemischt: Zahl in Schritt 1 + dict in Schritt 2", BA.schritt_faktor(gemischt, 1, 2) == 0.5 and
      BA.schritt_frei(gemischt, 2) == [True, False, False] and BA.schritt_frei(gemischt, 1) is None)

# „frei“ mit falscher Anzahl → klarer Fehler (kein stiller Standard)
falsch = {"type": "displacement", "subtype": "Verschiebung Vektor", "value": [-5.0, 0.0, 0.0],
          "schritte": {"2": {"faktor": 1.0, "frei": [True, False]}}}
try:
    BA.pruefe_schritte(falsch)
    check("frei mit 2 statt 3 Angaben → SchrittFehler", False)
except BA.SchrittFehler as e:
    check("frei mit 2 statt 3 Angaben → SchrittFehler", "drei" in str(e), str(e))

# „frei“ an einer Kraft ist ungültig (nur Wegvorgaben)
frei_kraft = {"type": "force", "subtype": "Kraft Vektor", "art": "kraft_vektor", "value": [5.0, 0.0, 0.0],
              "schritte": {"2": {"faktor": 1.0, "frei": [True, False, False]}}}
try:
    BA.pruefe_schritte(frei_kraft)
    check("frei an einer Kraft → SchrittFehler", False)
except BA.SchrittFehler as e:
    check("frei an einer Kraft → SchrittFehler", "frei" in str(e), str(e))

# --- 2. U111: Kleiderhaken – Dialog 2 mm, Lastfall-Tabelle −5 mm → je Lastfall die Tabelle ---
haken = {"type": "displacement", "subtype": "Verschiebung Vektor", "value": [2.0, 0.0, 0.0],
         "load_case": 1, "load_cases": {"1": [-5.0, 0.0, 0.0], "2": [0.0, 0.0, 0.0]}}
v1 = case_vector(haken, 1)
check("U111: Lastfall 1 = Tabellenwert −5 (nicht Dialog 2)", [float(c) for c in v1] == [-5.0, 0.0, 0.0], v1)
b1 = bc_in_case(haken, 1)
check("U111: bc_in_case Lastfall 1 rechnet mit −5", b1 is not None and [float(c) for c in b1["value"]] == [-5.0, 0.0, 0.0],
      None if b1 is None else b1.get("value"))

# --- 3. U133: Querkontraktionszahl ---
check("ν = 0,3 gültig", check_text("0,3", "nu") is None)
check("ν = 0 gültig", check_text("0", "nu") is None)
check("ν = 0,6 unplausibel", check_text("0,6", "nu") is not None)
check("ν = −2 unplausibel", check_text("-2", "nu") is not None)
check("ν = 0,5 unplausibel (unter 0,5 verlangt)", check_text("0,5", "nu") is not None)
check("E ≤ 0 unplausibel (positiv)", check_text("0", "positiv") is not None)

# --- 4. Fenster (ohne Rechnung): Anzeige je Lastfall, Temperatur löschen, Lastfall entfernen ---
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402
from src.fem_api import Projekt  # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ua9_")
try:
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "C1_Welle_Biegung_Torsion.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "c1.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    p = Projekt(proj)
    w = p._w
    p.setze_lastfall("Drehmoment", 2)
    mo = next(b for b in w.bcs if b.get("art") == "moment" or "Drehmoment" in str(b.get("subtype")))
    # Kleiderhaken-Fall: gespeicherter Wert (Dialog) und Lastfall-Tabelle widersprechen sich
    mo["load_cases"] = {"1": [0.0, 0.0, 0.0], "2": [0.0, 0.0, 250.0]}
    w._refresh_load_case_labels()
    texte = [w.setup_model.item(r).text() for r in range(w.setup_model.rowCount())]
    w._sync_load_case_columns()
    r_mo = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r, 0).data() == mo.get("key"))
    zeile = w.setup_model.item(r_mo, 0).text()
    zelle2 = w.setup_model.item(r_mo, 2).text()
    check("U111: Seitenleiste vorne nur der Name (keine Werte), Wert je Lastfall in der Spalte",
          zeile.startswith("Drehmoment") and "250" not in zeile and "100" not in zeile and "250" in zelle2,
          f"{zeile} | {zelle2}")
    check("U111: Lastfalltitel 2 zeigt 250", "250" in w._load_case_title(2), w._load_case_title(2))

    # Ansicht „Lastfall · Schritt“ im Band + Lastpfeile (Anwenderwunsch)
    kb = next(b for b in w.bcs if b["type"] == "force" and "Kraft" in b["subtype"])
    kb["schritte"] = {"1": 0.0, "2": 1.0}
    w._refresh_load_case_labels()
    liste = w._ansicht_liste()
    check("Ansicht: Liste = Lastfälle × Schritte (2 × 2)", liste == [(1, 1), (1, 2), (2, 1), (2, 2)], liste)
    check("Ansicht: Standard Lastfall 1, Schritt 1", (w.ansicht_lf, w.ansicht_schritt) == (1, 1))
    check("Ansicht: Kraft in Schritt 1 = 0 → kein Pfeil", len(w.actors[kb["key"]]) == 1, len(w.actors[kb["key"]]))
    w.ansicht_weiter(1)
    check("Ansicht: Weiter schaltet auf Lastfall 1, Schritt 2", (w.ansicht_lf, w.ansicht_schritt) == (1, 2))
    check("Ansicht: Kraft in Schritt 2 → Pfeil gezeichnet", len(w.actors[kb["key"]]) == 2, len(w.actors[kb["key"]]))
    check("Ansicht: Text nennt die Kraft und das Lager", "Kraft" in w._ansicht_text(1, 2) and "Lager" in w._ansicht_text(1, 2),
          w._ansicht_text(1, 2))
    w.ansicht_weiter(-1)
    w.ansicht_weiter(-1)
    check("Ansicht: Zurück vor Lastfall 1/Schritt 1 springt ans Ende (2/2)", (w.ansicht_lf, w.ansicht_schritt) == (2, 2),
          (w.ansicht_lf, w.ansicht_schritt))
    w.ansicht_lf, w.ansicht_schritt = 1, 1
    w._ansicht_aktualisieren()
    kb.pop("schritte", None)
    w._refresh_load_case_labels()

    # Pfeil bei Kraft Normal: 0 N kein Pfeil, +5 N zur Fläche hin, −5 N von der Fläche weg (Nutzerbefund 05.11.)
    import numpy as np
    kb["art"], kb["subtype"], kb["value"] = "kraft_normal", "Kraft Normal (N)", 5.0
    kb.pop("load_cases", None)
    kb["schritte"] = {"1": 0.0, "2": 1.0, "3": -1.0}
    w._refresh_load_case_labels()
    fl = kb["faces"][0]
    nv = fl.normal_at(fl.center())
    nrm = np.array([nv.X, nv.Y, nv.Z])
    mitte = np.array(kb["face_mesh"].center_of_mass())

    def pfeil_kopf(schritt):
        """None (kein Pfeil), „innen“ (Spitze an der Fläche = drückt) oder „aussen“ (Spitze von der Fläche weg = zieht)."""
        w.ansicht_lf, w.ansicht_schritt = 1, schritt
        w._ansicht_aktualisieren()
        akt = w.actors[kb["key"]]
        if len(akt) < 2:
            return None
        pts = np.asarray(akt[1].mapper.dataset.points) - mitte
        t = pts @ nrm
        r = np.linalg.norm(pts - np.outer(t, nrm), axis=1)
        lang = abs(t).max()
        kopf_t = abs(t[int(np.argmax(r))])                 # größter Radius = Ansatz des Pfeilkopfs
        return "aussen" if kopf_t > 0.5 * lang else "innen"
    check("Pfeil Kraft Normal: Schritt 1 (0 N) kein Pfeil", pfeil_kopf(1) is None)
    check("Pfeil Kraft Normal: Schritt 2 (+5 N) Spitze an der Fläche (drückt)", pfeil_kopf(2) == "innen", pfeil_kopf(2))
    check("Pfeil Kraft Normal: Schritt 3 (−5 N) Pfeil dreht um (Spitze weg von der Fläche)", pfeil_kopf(3) == "aussen",
          pfeil_kopf(3))
    w.ansicht_lf, w.ansicht_schritt = 1, 1
    kb.pop("schritte", None)
    kb["art"], kb["subtype"], kb["value"] = "kraft_vektor", "Kraft Vektor X,Y,Z (N)", [1000.0, 0.0, 0.0]
    w._refresh_load_case_labels()

    # U134: Lastfall entfernen macht das Ergebnis veraltet
    gemerkt = []
    w._mark_results_stale = lambda grund="": gemerkt.append(grund)
    w.remove_load_case_column()
    check("U134: Lastfall entfernen meldet 'veraltet'", any("Lastfall" in g for g in gemerkt), gemerkt)
    w.add_load_case_column()
    check("U134: Lastfall hinzufügen meldet 'veraltet'", sum("Lastfall" in g for g in gemerkt) == 2, gemerkt)

    # U129: Entf löscht auch einen Temperatureintrag
    p.setze_temperatur(None, 40.0)
    w._temperatur_zeilen_sync()
    zeilen = [r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r).data() or "").startswith("bc_temperatur")]
    check("U129: Temperatur steht im Baum", len(zeilen) == 1, zeilen)
    if zeilen:
        w.setup_tree.setCurrentIndex(w.setup_model.index(zeilen[0], 0))
        w.on_delete_bc()
        rest = [b for b in w.bcs if b.get("type") == "temperature"]
        check("U129: Entf entfernt den Temperatureintrag", not rest, rest)
    # U105/U133: Prüfliste – Kraft + Verschiebung auf einer Fläche, Kraft 0
    w.bcs[:] = [{"type": "support", "subtype": "Fest (XYZ gesperrt)", "art": "fest", "value": "", "hashes": [9], "active": True},
                {"type": "displacement", "subtype": "Verschiebung Vektor", "art": "verschiebung_vektor",
                 "value": [-5.0, 0.0, 0.0], "display": "Weg", "hashes": [1], "active": True},
                {"type": "force", "subtype": "Kraft Vektor", "art": "kraft_vektor", "value": [5.0, 0.0, 0.0],
                 "display": "Kraft", "hashes": [1], "active": True}]
    texte = [str(pp.text if hasattr(pp, "text") else pp) for pp in w._pruefpunkte()]
    check("U105: Prüfliste meldet Kraft + Verschiebung auf einer Fläche", any("derselben Fläche" in t for t in texte), texte)
    w.bcs[1]["schritte"] = {"1": 1.0, "2": {"faktor": 1.0, "frei": [True, False, False]}}
    texte = [str(pp.text if hasattr(pp, "text") else pp) for pp in w._pruefpunkte()]
    check("U105: mit „frei“ in einem Schritt keine Meldung", not any("derselben Fläche" in t for t in texte), texte)
    w.bcs[2]["value"] = [0.0, 0.0, 0.0]
    texte = [str(pp.text if hasattr(pp, "text") else pp) for pp in w._pruefpunkte()]
    check("U133: Prüfliste meldet Kraft 0", any("den Wert 0" in t for t in texte), texte)

    # U112: Lastschritt-Tabelle – drei Felder (X, Y, Z) und „frei“ je Richtung
    from src.fenster.lastschritte import LastschrittDialog, vektor_text  # noqa: E402
    weg2 = {"type": "displacement", "subtype": "Verschiebung Vektor", "art": "verschiebung_vektor",
            "value": [-5.0, 0.0, 0.0], "display": "Weg"}
    kraft2 = {"type": "force", "subtype": "Kraft Vektor", "art": "kraft_vektor", "value": [5.0, 0.0, 0.0],
              "display": "Kraft"}
    dlg = LastschrittDialog(w, [("Weg", weg2, True), ("Kraft", kraft2, True)])
    dlg.setze_vektor(0, 1, [-5.0, 0.0, 0.0], [False, False, False])        # Schritt 1: −5 / 0 / 0
    dlg.setze_vektor(0, 2, [0.0, 0.0, 0.0], [True, False, False])          # Schritt 2: frei / 0 / 0
    dlg.setze_faktor(1, 2, 1.0)                                         # Kraft 5 N im Schritt 2
    check("U112: Zelle Schritt 1 „-5;0;0 mm“", dlg.zellen_text()[0][1].replace("−", "-") == "-5;0;0 mm",
          dlg.zellen_text()[0])
    check("U112: Zelle Schritt 2 „x frei · y 0 mm · z 0 mm“ (LS3/N83: gesperrt und frei beschriftet)",
          dlg.zellen_text()[0][2] == "x frei · y 0 mm · z 0 mm", dlg.zellen_text()[0])
    check("U112: gespeichert Faktor 1 / frei x in Schritt 2", BA.schritt_frei(dlg._arbeit[0], 2) == [True, False, False]
          and BA.schritt_frei(dlg._arbeit[0], 1) is None and BA.schritt_faktor(dlg._arbeit[0], 1, 2) == 1.0,
          dlg._arbeit[0].get("schritte"))
    check("U112: Weg-Zelle nicht als Text editierbar", not (dlg.tabelle.item(0, 2).flags() & Qt.ItemIsEditable))
    check("U112: Prüfung des Dialogs ohne Fehler", dlg.pruefen() is None, dlg.pruefen())
    dlg.setze_vektor(0, 1, [-2.5, 0.0, 0.0], [False, False, False])        # halber Weg = Faktor 0,5
    check("U112: Eingabe −2,5 mm = Faktor 0,5", BA.schritt_faktor(dlg._arbeit[0], 1, 2) == 0.5)
    try:
        dlg.setze_vektor(0, 2, [-5.0, 3.0, 0.0], [False] * 3)
        check("U112: Richtung mit Basiswert 0 bekommt Wert → abgewiesen", False)
    except BA.SchrittFehler:
        check("U112: Richtung mit Basiswert 0 bekommt Wert → abgewiesen", True)
    schief = {**weg2, "value": [-4.0, 2.0, 0.0]}
    dlg2 = LastschrittDialog(w, [("Weg", schief, True)])
    try:
        dlg2.setze_vektor(0, 1, [-4.0, 1.0, 0.0], [False] * 3)
        check("U112: anderes Verhältnis der Richtungen → abgewiesen", False)
    except BA.SchrittFehler:
        check("U112: anderes Verhältnis der Richtungen → abgewiesen", True)
    dlg2.setze_vektor(0, 1, [-2.0, 1.0, 0.0], [False] * 3)
    check("U112: gleiches Verhältnis (halber Weg) = Faktor 0,5", BA.schritt_faktor(dlg2._arbeit[0], 1, 1) == 0.5)
    dlg2.close()
    dlg.setze_vektor(1, 1, [0.0, 0.0, 0.0], [False] * 3)                # Kraft Schritt 1: 0;0;0 N
    dlg.setze_vektor(1, 2, [5.0, 0.0, 0.0], [False] * 3)                # Kraft Schritt 2: 5;0;0 N
    check("U112: Kraft je Schritt als Komponenten (0;0;0 N / 5;0;0 N)",
          dlg.zellen_text()[1][1:3] == ["0;0;0 N", "5;0;0 N"], dlg.zellen_text()[1])
    try:
        dlg.setze_faktor(1, 2, 1.0, [True, False, False])
        check("U112: frei an einer Kraft abgewiesen", False)
    except BA.SchrittFehler:
        check("U112: frei an einer Kraft abgewiesen", True)
    dlg.setze_vektor(0, 2, [0.0, 0.0, 0.0], [True, False, False])
    dlg.gleichmaessig(0)
    check("U112: gleichmäßig k/n (0,5 / 1) und frei bleibt", BA.schritt_faktor(dlg._arbeit[0], 1, 2) == 0.5
          and BA.schritt_faktor(dlg._arbeit[0], 2, 2) == 1.0
          and BA.schritt_frei(dlg._arbeit[0], 2) == [True, False, False], dlg._arbeit[0].get("schritte"))
    check("vektor_text: alles frei", vektor_text({**weg2, "schritte": {"1": {"faktor": 0.0, "frei": [True] * 3}}}, 1, 1)
          == "x frei · y frei · z frei")
    dlg.close()
    # Zahlenlasten (Kraft Normal, Druck, Verschiebung Normal, Temperatur): wirkender Wert mit Einheit je Schritt
    kn = {"type": "force", "subtype": "Kraft Normal (N)", "art": "kraft_normal", "value": 5.0, "display": "5.0 N"}
    dr = {"type": "force", "subtype": "Druck (MPa)", "art": "druck", "value": 2.0, "display": "2.0 MPa"}
    vn = {"type": "displacement", "subtype": "Verschiebung Normal (mm)", "art": "verschiebung_normal", "value": 0.5,
          "display": "0.5 mm"}
    tb = BA.temperatur_bc(None, 40.0)
    d3 = LastschrittDialog(w, [("x", kn, True), ("x", dr, True), ("x", vn, True), ("x", tb, True)])
    d3.setze_faktor(0, 1, 5.0)
    d3.setze_faktor(0, 2, -1.0)
    t3 = d3.zellen_text()
    check("Kraft Normal: Schritt 1 „25 N“, Schritt 2 „-5 N“ (Wert statt Faktor)", t3[0][1:3] == ["25 N", "-5 N"], t3[0])
    check("Schritt 2: Druck „2 MPa“, Verschiebung „0,5 mm“, Temperatur „40 K“; Schritt 1 ohne Eingabe „0 MPa“",
          t3[1][2] == "2 MPa" and t3[2][2] == "0,5 mm" and t3[3][2] == "40 K" and t3[1][1] == "0 MPa", t3[1:])
    d3.tabelle.item(0, 2).setText("-10 N")
    check("Wert in die Zelle tippen („-10 N“) = Faktor −2", BA.schritt_faktor(d3._arbeit[0], 2, 2) == -2.0,
          d3._arbeit[0].get("schritte"))
    d3.tabelle.item(0, 1).setText("7,5")
    check("Wert ohne Einheit („7,5“) = Faktor 1,5", BA.schritt_faktor(d3._arbeit[0], 1, 2) == 1.5)
    w.bcs[:] = [kn, dr, vn]
    namen = [z[0] for z in w._schritt_zeilen()]
    check("Zeilennamen ohne Wert (Kraft Normal, Druck, Verschiebung Normal)",
          namen[:3] == ["Kraft Normal", "Druck", "Verschiebung Normal"], namen)
    d3.close()
    # weitere Vektor-Lasten: Lagerlast, Remote-Kraft, Punktlast, Kantenlast, Starre Kopplung, Schwerkraft
    def vb(art, sub, wert, typ="force"):
        return {"type": typ, "subtype": sub, "art": art, "value": wert, "display": sub}
    zeilen4 = [("x", vb("lagerlast", "Lagerlast Vektor X,Y,Z (N)", [0.0, 0.0, 100.0]), True),
               ("x", vb("fernlast", "Remote-Kraft Vektor X,Y,Z (N)", [10.0, 0.0, 0.0]), True),
               ("x", vb("punktlast", "Punktlast Vektor X,Y,Z (N)", [0.0, 20.0, 0.0]), True),
               ("x", vb("kantenlast", "Kantenlast Vektor X,Y,Z (N)", [0.0, 0.0, -30.0]), True),
               ("x", vb("starre_kopplung", "Starre Kopplung Vektor X,Y,Z (N)", [5.0, 5.0, 0.0]), True),
               ("Schwerkraft", vb("schwerkraft", "Schwerkraft", [0.0, 0.0, -9.81], "gravity"), True)]
    d4 = LastschrittDialog(w, zeilen4)
    t4 = [z[1] for z in d4.zellen_text()]
    check("Alle Vektor-Lasten zeigen den Wert mit Einheit", t4 == ["0;0;100 N", "10;0;0 N", "0;20;0 N", "0;0;-30 N", "5;5;0 N",
                                                                  "0;0;-9,81 m/s²"], t4)
    d4.setze_vektor(5, 1, [0.0, 0.0, -4.905], [False] * 3)
    check("Schwerkraft halb: Faktor 0,5", abs(BA.schritt_faktor(d4._arbeit[5], 1, 1) - 0.5) < 1e-9)
    d4.close()
finally:
    shutil.rmtree(work, ignore_errors=True)

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
