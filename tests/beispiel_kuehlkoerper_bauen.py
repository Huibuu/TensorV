"""Beispiel „Kühlkörper mit Leistungsbaustein“ bauen und rechnen (TM7, umgebaut WG1 v5.3.62, Doku 60 § 9a): erzeugt Geometrie,
Projekt, Rapid- und Exact-Ergebnis über die Oberfläche (wie ein Anwender) im Arbeitsordner (Ausgabe „ARBEITSORDNER“); von dort
nach beispiele/kuehlkoerper/ übernehmen.

    venv\\Scripts\\python.exe tests\\beispiel_kuehlkoerper_bauen.py [--nur-modell] [--ohne-exact]

Modell (mm): Aluminium-Kühlkörper 70 × 40 × 5 mm Grundplatte, 7 Rippen 2 × 40 × 20 mm, eine Schraubbohrung Ø 4 mm bei
(7|20) – fest eingespannt (Schraube). Leistungsbaustein 25 × 20 × 3 mm mit Kupferboden mittig unter der Grundplatte, darin
10 W Wärmequelle; Kontakt Baustein–Kühlkörper „Ohne Abheben“ (angedrückt, gleitet reibungsfrei) mit Wärmeleitpaste
h_c 20 000 W/(m²·K); der Baustein ist an seiner Seite x = 22,5 mm gehalten (Halter). Konvektion an allen freien Flächen des
Kühlkörpers h = 10 W/(m²·K), Umgebung 23 °C (freie Luft); übrige freie Flächen (Unterseite, Baustein) geben über die
Standard-Luft 7,5 W/(m²·K) ab; Bezugstemperatur 23 °C.
WG1 (Anwender): vorher Platine aus Epoxidharz (λ 0,2) mit der Quelle im ganzen Volumen – richtig gerechnet, aber fast
der ganze Temperaturunterschied lag in der 1,6 mm dünnen Platine, der Kühlkörper war einfarbig, die Platine über ihrer
Werkstoffgrenze und mechanisch frei (Paar „nur Wärme“), sie bog sich in den Kühlkörper (Doku 33 „## WG1“).
Ergebnis: Temperatur, Wärmebilanz (10 W), Spannung aus der Wärmedehnung."""
import json
import os
import shutil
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

from build123d import Align, Box, Compound, Cylinder, Pos, export_step                     # noqa: E402

ZIEL = os.path.join(ROOT, "beispiele", "kuehlkoerper")
NAME = "Kuehlkoerper"
MIN = (Align.MIN, Align.MIN, Align.MIN)


def modell(pfad):
    """STEP: Kühlkörper (Teil 1) und Leistungsbaustein (Teil 2)."""
    sink = Box(70, 40, 5, align=MIN)
    for i in range(7):
        sink = sink + Pos(14 + 8 * i, 0, 5) * Box(2, 40, 20, align=MIN)
    sink = sink - Pos(7, 20, 0) * Cylinder(2.0, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    baustein = Pos(22.5, 10, -3.0) * Box(25, 20, 3, align=MIN)          # WG1: Leistungsbaustein mittig unter der Grundplatte
    export_step(Compound(children=[sink, baustein]), pfad)


if "--nur-modell" in sys.argv:
    os.makedirs(ZIEL, exist_ok=True)
    modell(os.path.join(ZIEL, f"{NAME}_model.stp"))
    print("Modell geschrieben")
    sys.exit(0)

from PySide6.QtCore import Qt, QSettings                                                    # noqa: E402
from PySide6.QtTest import QTest                                                            # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox                        # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: print("Meldung:", a[1], str(a[2])[:300], flush=True)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
import src.main as M                                                                        # noqa: E402
from src.bc_arten import Art                                                                # noqa: E402
from src.geometry.importer import face_to_polydata                                          # noqa: E402

work = tempfile.mkdtemp(prefix="fem_kuehlkoerper_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def warte(bed, s=900):
    t = time.time()
    while not bed() and time.time() - t < s:
        app.processEvents()
        time.sleep(0.03)
    pump()


def kennzahlen(name):
    """Temperatur, Wärmebilanz und Spannung des gerade gezeigten Ergebnisses (für beispiel.json und Doku 60)."""
    from src.postprocessing import bericht as B
    d = B.sammle(w).get("waerme") or {}
    print(f"KENNZAHLEN {name}:", json.dumps(d, default=str, ensure_ascii=False)[:1800], flush=True)
    surf = getattr(w, "result_surface", None) if name == "rapid" else w._praezise_daten_anzeige()["surf"]
    for feld in ("Spannung Von-Mises (MPa)", "Temperatur (°C)"):
        if surf is not None and feld in surf.point_data:
            a = surf.point_data[feld]
            print(f"KENNZAHLEN {name} {feld}: min {float(a.min()):.4g} max {float(a.max()):.4g}", flush=True)


def ent(f, i):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


step = os.path.join(work, f"{NAME}.stp")
modell(step)
w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump()
w.on_import_cad(step)
pump()
teile = w.cad_parts
i_k = max(range(len(teile)), key=lambda i: teile[i]["shape"].center().Z)       # Kühlkörper liegt oben
i_p = 1 - i_k
print("Teile:", len(teile), "Kühlkörper =", i_k, "Baustein =", i_p, flush=True)

# Namen und Werkstoffe aus der Bibliothek (wie im Werkstofffenster gewählt)
from src import materials as MAT                                                            # noqa: E402
bib = MAT.bibliothek()


def lib(gruppe, name):
    return dict(bib[gruppe][name], name=name)


w.part_materials[i_k] = lib("Metalle", "Aluminium (Standard)")
w.part_materials[i_p] = lib("Metalle", "Kupfer")                          # WG1: Kupferboden des Bausteins
w.material = dict(w.part_materials[i_k])
w._apply_part_names(["Kühlkörper" if i == i_k else "Leistungsbaustein" for i in range(len(teile))])
w.setze_bezugstemperatur(23.0)

fk = teile[i_k]["shape"].faces()
fp = teile[i_p]["shape"].faces()
unten = [f for f in fk if abs(f.center().Z) < 1e-6 and f.geom_type.name == "PLANE"]
bohrung = [f for f in fk if f.geom_type.name == "CYLINDER"]
frei = [f for f in fk if f not in unten and f not in bohrung]
platine_oben = [f for f in fp if abs(f.center().Z) < 1e-6 and f.geom_type.name == "PLANE"]
print(f"Flächen: {len(frei)} frei (Konvektion), Bohrung {len(bohrung)}, Kontakt {len(unten)}/{len(platine_oben)}", flush=True)

# Schraube: Bohrung fest; Konvektion an allen freien Flächen des Kühlkörpers; Wärmequelle 10 W im Baustein
# WG1: Schraube als Zylinderlager tangential + axial (radial frei) – die Wärmedehnung bleibt frei; „Fest“ in der Bohrung
# behinderte sie (Rapid 170 MPa > Re 160 MPa an der Bohrung, nur Zwang ohne Aussage)
w._apply_bc_to_selection("support", "Zylindrisch (radial/tangential/axial)", "", "Zylindrisch (radial/tangential/axial)",
                         override_faces=[ent(f, i_k) for f in bohrung], extra={"cyl_lock": ["tangential", "axial"]})
w.waerme_anlegen(Art.KONVEKTION, 10.0, t_umgebung=23.0, faces=[ent(f, i_k) for f in frei])
w.setze_bauteil_quelle(i_p, 10.0)
# Kontakt Baustein – Kühlkörper „Ohne Abheben“ mit Wärmeleitpaste (h_c 20 000 W/(m²·K) = 20 mW/(mm²·K)), Fläche = Unterseite
# des Kühlkörpers / Oberseite des Bausteins; der Baustein ist an zwei Seiten (x = 22,5 und y = 10 mm) gleitend gehalten (nur
# senkrecht zur Seite gesperrt) – dehnt sich frei; „Fest“ auf einer Seite ergab Zwang 204 MPa > Re 60 MPa im Kupfer
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
for halter in ([f for f in fp if abs(f.center().X - 22.5) < 1e-6 and f.geom_type.name == "PLANE"],
               [f for f in fp if abs(f.center().Y - 10.0) < 1e-6 and f.geom_type.name == "PLANE"]):
    w._apply_bc_to_selection("support", GLEIT, "", GLEIT, override_faces=[ent(f, i_p) for f in halter])
w.contacts.clear()
w.contacts.append({"part_a": i_p, "part_b": i_k, "type": "no_separation", "mu": 0.2, "search": 0.5, "close_gap": 0.02,
                   "faces_a": [M.face_hash(f) for f in platine_oben], "faces_b": [M.face_hash(f) for f in unten], "h_c": 20.0})
w._refresh_contact_items()
w.res_spinbox.setValue(140)
pump()
w.set_modus("schnell")
pump()

# ------------------------------------------------------------------------------------------- Projekt speichern
proj = os.path.join(work, NAME, f"{NAME}.json")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (proj, ""))
assert w.save_project_files(), "Speichern fehlgeschlagen"
print("Projekt gespeichert:", w.project_file, flush=True)

# ------------------------------------------------------------------------------------------- Rapid
t0 = time.perf_counter()
w.on_solve()
pump(20)
warte(lambda: getattr(w, "computed_displacements", None) is not None and not getattr(w, "_solving", False), 900)
zeit_rapid = time.perf_counter() - t0
print(f"Rapid gerechnet in {zeit_rapid:.1f} s", flush=True)
kennzahlen("rapid")
vid_r = w.on_save_snapshot("Kühlkörper – Rapid")
print("Variante Rapid:", vid_r, flush=True)

# ------------------------------------------------------------------------------------------- Exact
if "--ohne-exact" not in sys.argv:
    QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
    pump(10)
    w.praezise_einst.update(feinheit="Mittel", stufe=3, fhg_max=150_000, threads=3)
    t0 = time.perf_counter()
    QTest.mouseClick(w.solve_btn, Qt.LeftButton)
    warte(lambda: not w._praezise_laeuft, 1800)
    zeit_exact = time.perf_counter() - t0
    print(f"Exact gerechnet in {zeit_exact:.1f} s, Ergebnis: {w.praezise_ergebnis is not None}", flush=True)
    kennzahlen("exact")
    vid_e = w.on_save_snapshot("Kühlkörper – Exact")
    print("Variante Exact:", vid_e, flush=True)
    w.save_project_files(direkt=True)                          # gespeichertes Exact-Ergebnis neben dem Projekt

json.dump({"rapid_s": zeit_rapid, "exact_s": locals().get("zeit_exact")},
          open(os.path.join(work, "zeiten.json"), "w"))
print("ARBEITSORDNER:", work, flush=True)
os._exit(0)
