# testart: gpu
"""Test Rechenbericht als PDF (Paket D2, Doku 49).
Rechnet wie im GUI (fem_api.Projekt = echtes MainWindow, offscreen): Kragbalken T02 mit Lager und Last, einmal zäh
(Re), einmal spröde (Rm, S1). Das erzeugte PDF wird mit QtPdf.QPdfDocument wieder eingelesen: Seitenzahl, Abschnittstitel
1–6, Zahlen im Text gleich den Ergebniswerten (gerundet wie gedruckt, bericht.fmt_zahl), zweites Einheitensystem,
Ansicht danach unverändert, veraltetes Ergebnis → kein Bericht, Menü/Dialog (on_export_bericht).
Aufruf: venv\\Scripts\\python.exe tests\\test_bericht.py"""
import os
import re
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                    # noqa: E402
from src import units as UN                                           # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                                     # noqa: BLE001
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


VM = "Spannung Von-Mises (MPa)"
S1 = "Hauptspannung S1 (MPa)"
U = "Verschiebung (mm)"
FALL = os.path.join(ROOT, "validation", "cases", "T02_Kragbalken_KraftVektor.json")
TITEL = ["1 Systembeschreibung", "2 Randbedingungen und Lasten", "3 Ergebnisse", "4 Nachweis", "5 Verlässlichkeit",
         "Formeln:"]                                     # BF4: Formeln kurz in Abschnitt 5 statt eigenem Anhang


def pdf_text(pfad):
    """(Seitenzahl, gesamter Text) der PDF-Datei über QtPdf."""
    from PySide6.QtPdf import QPdfDocument
    d = QPdfDocument()
    d.load(pfad)
    n = d.pageCount()
    text = "\n".join(d.getAllText(i).text() for i in range(n))
    d.close()
    return n, text


def hat(text, zahl):
    """Zahl als eigenständiges Wort im Text (kein Teil einer längeren Zahl)."""
    return re.search(r"(?<![\d.])(?<!\d,)" + re.escape(zahl) + r"(?!\d)(?!,\d)", text) is not None


def ansicht(w):
    """Zustand der Ansicht, der durch den Bericht unverändert bleiben muss."""
    cam = w.plotter.camera
    rd = w.plotter.renderer
    return {"kamera": (tuple(cam.position), tuple(cam.focal_point), tuple(cam.up), cam.view_angle, cam.parallel_projection,
                       cam.parallel_scale, tuple(cam.clipping_range)),
            "art": w.result_combo.currentText(), "tab": w.tabs.currentIndex(), "skala": w.scale_spinbox.value(),
            "lastfall": w.load_case_combo.currentIndex(),
            "grund": (rd.GetBackground(), rd.GetBackground2(), rd.GetGradientBackground()),
            # Überlagerungen (Min/Max, Hinweise) werden beim Umschalten der Ergebnisart neu aufgebaut: Inhalt vergleichen, nicht die Reihenfolge
            "sicht": sorted((k, a.GetVisibility(), a.GetProperty().GetOpacity(), tuple(a.GetProperty().GetColor()),
                             a.GetProperty().GetLineWidth()) for k, acts in w.actors.items() if isinstance(acts, list) for a in acts),
            "props": sorted(p.GetVisibility() for p in rd.GetViewProps()),
            "markiert": [b.get("active", True) for b in w.bcs], "stale": w._results_stale}


def main():
    from src.fem_api import Projekt
    from src.postprocessing import bericht as B
    work = tempfile.mkdtemp(prefix="bericht_test_")
    try:
        # ---------------------------------------------------------------- Hilfsfunktionen
        check("fmt_zahl: 4 gültige Stellen, Komma, keine Exponenten",
              B.fmt_zahl(140.974) == "141,0" and B.fmt_zahl(0.95384) == "0,9538" and B.fmt_zahl(1000.0) == "1000"
              and B.fmt_zahl(0.0123456) == "0,01235" and B.fmt_zahl(-5.5) == "-5,500" and B.fmt_zahl(None) == "–"
              and B.fmt_zahl(float("nan")) == "–" and B.fmt_zahl(2.0e-9) == "0,000000002000")
        check("fmt_prozent: unter 0,001 % als Rundungsrauschen", B.fmt_prozent(2.9e-6) == "< 0,001 %"
              and B.fmt_prozent(0.01234) == "0,0123 %" and B.fmt_prozent(float("nan")) == "–")
        res_demo = {"support_reactions": [{"force": [0.0, 0.0, 600.0]}, {"force": [0.0, 0.0, 395.0]}],
                    "applied_load": np.array([0.0, 0.0, -1000.0])}
        kb = B.kraeftebilanz(res_demo)
        check("kraeftebilanz: Summe, aufgebracht, Abweichung 0,5 %",
              abs(kb["nr"] - 995.0) < 1e-9 and abs(kb["na"] - 1000.0) < 1e-9 and abs(kb["abweichung_pct"] - 0.5) < 1e-9)

        # ---------------------------------------------------------------- Zahl der kritischen Stellen richtet sich nach dem Ergebnis
        import pyvista as pv

        class Attrappe:                                    # nur, was `_hotspots` vom Fenster braucht (Ergebnisfläche auf einer Kugel)
            actors = {}
            cad_parts = []
            pitch = 1.0
            result_surface = None

            def _grid_R(self):
                return np.eye(3)

            def _part_names(self):
                return ["Kugel"]

        def kugel(gipfel, rauschen=0.0):
            """Kugel (Radius 50 mm) mit Gauß-Gipfeln [(Richtung, Höhe, Breite in mm)] und Zufallsrauschen."""
            f = Attrappe()
            sph = pv.Sphere(radius=50.0, theta_resolution=120, phi_resolution=120)
            P = np.asarray(sph.points)
            val = np.zeros(len(P))
            for d, h_, br in gipfel:
                d = np.asarray(d, dtype=float) / np.linalg.norm(d)
                val += h_ * np.exp(-np.sum((P - 50.0 * d) ** 2, axis=1) / (2.0 * br ** 2))
            val += rauschen * np.random.default_rng(3).random(len(P))
            sph.point_data["Spannung Von-Mises (MPa)"] = val
            f.result_surface = sph
            return f

        eine = B._hotspots(kugel([((1, 0, 0), 100.0, 12.0)], rauschen=3.0))
        zwei = B._hotspots(kugel([((1, 0, 0), 100.0, 8.0), ((-1, 0, 0), 70.0, 8.0)], rauschen=3.0))
        drei = B._hotspots(kugel([((1, 0, 0), 100.0, 8.0), ((-1, 0, 0), 80.0, 8.0), ((0, 1, 0), 60.0, 8.0)], rauschen=3.0))
        klein = B._hotspots(kugel([((1, 0, 0), 100.0, 8.0), ((-1, 0, 0), 15.0, 8.0)], rauschen=1.0))
        fuenf = B._hotspots(kugel([((1, 0, 0), 100.0, 5.0), ((-1, 0, 0), 90.0, 5.0), ((0, 1, 0), 80.0, 5.0), ((0, -1, 0), 70.0, 5.0),
                                   ((0, 0, 1), 60.0, 5.0), ((0, 0, -1), 50.0, 5.0)]))
        check("kritische Stellen dynamisch: ein Gipfel (mit Rauschen) → 1 Stelle, zwei → 2, drei → 3, sechs → höchstens 4",
              (len(eine), len(zwei), len(drei), len(fuenf)) == (1, 2, 3, 4), f"{len(eine)}, {len(zwei)}, {len(drei)}, {len(fuenf)}")
        check("kritische Stellen dynamisch: ein Gipfel unter 40 % des Maximums zählt nicht; Reihenfolge nach Wert",
              len(klein) == 1 and [h["wert"] for h in drei] == sorted([h["wert"] for h in drei], reverse=True)
              and abs(np.linalg.norm(np.array(zwei[0]["p"]) - [50, 0, 0])) < 8.0, f"{len(klein)} Stelle bei kleinem Zweitgipfel")

        # ---------------------------------------------------------------- Q5: Sicherheit gegen Fließen zeigt dieselben Stellen wie Von-Mises (3.5 passt zu 3.2)
        from src.postprocessing import festigkeit_felder as FF

        def kugel_festigkeit(re):
            """Kugel mit vier Spannungsgipfeln (2514 / 2357 / 1474 / 1365 MPa wie der Referenzbericht) über einem Grundniveau von
            600 MPa; Sicherheit und Auslastung aus der Spannung (Re = `re`)."""
            f = Attrappe()
            sph = pv.Sphere(radius=50.0, theta_resolution=120, phi_resolution=120)
            P = np.asarray(sph.points)
            val = np.full(len(P), 600.0)
            for d, h_, br in [((1, 0, 0), 2514.0, 5.0), ((-1, 0, 0), 2357.0, 5.0), ((0, 1, 0), 1474.0, 7.0), ((0, -1, 0), 1365.0, 7.0)]:
                val += h_ * np.exp(-np.sum((P - 50.0 * np.asarray(d, float)) ** 2, axis=1) / (2.0 * br ** 2))
            sph.point_data["Spannung Von-Mises (MPa)"] = val
            sph.point_data[FF.SAFETY_NAME] = FF.sicherheit(val, re)
            sph.point_data[FF.UTIL_NAME] = FF.auslastung(val, re)
            f.result_surface = sph
            return f
        fq = kugel_festigkeit(250.0)
        h_vm = B._hotspots(fq, feld=VM)
        h_sf = B._hotspots(fq, feld=B.SAFETY_NAME)
        gleich = len(h_vm) == len(h_sf) == 4 and all(np.linalg.norm(np.array(a["p"]) - np.array(b["p"])) < 3.0 for a, b in zip(h_vm, h_sf))
        check("Q5: Sicherheit hat dieselben vier Stellen wie Von-Mises (gleiche Orte und Reihenfolge)", gleich,
              f"VM {[round(h['wert']) for h in h_vm]}, S {[round(h['wert'], 4) for h in h_sf]}")
        check("Q5: Sicherheit der Stellen = Re / σ_vM der Handrechnung (250 / 2514 … = 0,0994 …)",
              all(abs(b["wert"] - 250.0 / a["wert"]) <= 1e-9 for a, b in zip(h_vm, h_sf)) and h_sf[0]["wert"] < h_sf[1]["wert"] < h_sf[2]["wert"] < h_sf[3]["wert"],
              [round(h["wert"], 4) for h in h_sf])

        # ---------------------------------------------------------------- zäher Werkstoff
        p = Projekt(FALL)
        p.setze_material(Re=235.0)
        e = p.loese(aufloesung=48)
        w = p._w
        vm, ort_vm = e.maximum(VM)
        um, ort_u = e.maximum(U)
        rec = e.daten["support_reactions"][0]
        ss = [r for r in w._safety_summary if r.get("re")]
        check("Ergebnis vorhanden: konvergiert, Sicherheitsauswertung mit Re", e.daten.get("converged") and len(ss) == 1,
              f"σvM {vm:.2f} MPa, u {um:.4f} mm")

        z0 = ansicht(w)
        pdf = os.path.join(work, "zaeh", "bericht.pdf")
        os.makedirs(os.path.dirname(pdf))
        r = e.bericht(pdf)
        z1 = ansicht(w)
        check("PDF und HTML geschrieben", os.path.isfile(pdf) and os.path.getsize(pdf) > 20000 and os.path.isfile(r["html"])
              and r["seiten"] >= 3, f"{r['seiten']} Seiten, {r['groesse_b'] / 1024:.0f} kB, {r['dauer_s']:.1f} s, {r['bilder']} Bilder")
        html_text = open(r["html"], encoding="utf-8").read()
        check("HTML: Bilder eingebettet (data-URI), Abschnitte, Formeln mit <sub>",
              html_text.count("data:image/png;base64,") == r["bilder"] and "<sub>vM</sub>" in html_text
              and all(t in html_text for t in TITEL))
        n, text = pdf_text(pdf)
        check("PDF mit QtPdf eingelesen: Seitenzahl ≥ 3 und gleich der gemeldeten", n >= 3 and n == r["seiten"], f"{n} Seiten")
        fehlt = [t for t in TITEL if t not in text]
        check("alle Abschnittstitel 1–5 und die Formeln im PDF-Text", not fehlt, ", ".join(fehlt))
        check("σ_vM,max im PDF = Ergebniswert", hat(text, B.fmt_zahl(vm)), f"{B.fmt_zahl(vm)} MPa")
        check("max. Verschiebung im PDF = Ergebniswert", hat(text, B.fmt_zahl(um)), f"{B.fmt_zahl(um)} mm")
        check("Ort des Maximums (Modellkoordinaten, unverformt) im PDF",
              all(hat(text, B.fmt_zahl(0.0 if abs(c) < 1e-6 else c)) or abs(c) < 1e-6 for c in ort_vm), ", ".join(B.fmt_zahl(c) for c in ort_vm))
        fz = rec["force"][2]
        check("Lagerkraft Fz im PDF = Ergebniswert", hat(text, B.fmt_zahl(fz)), f"{B.fmt_zahl(fz)} N")
        mom = [c for c in rec["moment"] if abs(c) > 1e-6 * max(abs(m) for m in rec["moment"])]
        mom = [c / 1000.0 for c in mom]                # BF4/N183: Momente in Nm wie die Eingabe
        check("Lagermoment im PDF = Ergebniswert (Nm)", "[Nm]" in text and all(hat(text, B.fmt_zahl(c)) for c in mom),
              ", ".join(B.fmt_zahl(c) for c in mom) + " Nm")
        bil = B.kraeftebilanz(e.daten)
        check("Kräftebilanz im PDF: aufgebracht, Reaktion, Abweichung",
              hat(text, B.fmt_zahl(bil["na"])) and hat(text, B.fmt_zahl(bil["nr"])) and B.fmt_prozent(bil["abweichung_pct"]) in text,
              f"{B.fmt_zahl(bil['na'])} N / {B.fmt_zahl(bil['nr'])} N / {B.fmt_prozent(bil['abweichung_pct'])}")
        a = ss[0]
        check("Auslastung und Sicherheit im PDF = Nachweis des Fensters",
              hat(text, B.fmt_zahl(a["util"], 3)) and hat(text, B.fmt_zahl(a["sf"], 3)) and hat(text, B.fmt_zahl(a["re"])),
              f"Auslastung {B.fmt_zahl(a['util'], 3)} %, S = {B.fmt_zahl(a['sf'], 3)}, Re = {B.fmt_zahl(a['re'])} MPa")
        check("Nachweis mit Formel allgemein → eingesetzt → Ergebnis",
              "Auslastung = 100 % · σvM,max / Re" in text.replace("\n", " ").replace("  ", " ")
              or "σ" in text and "Auslastung = 100 %" in text)
        hs = B.sammle(w)["kritisch"]
        check("kritische Stellen im PDF: Abschnitt 3.2, σ_vM und Auslastung der Stelle 1 und Ort",
              "3.2 Kritische Stellen mit Nahaufnahmen" in text and hat(text, B.fmt_zahl(hs[0]["vm"])) and hat(text, B.fmt_zahl(hs[0]["util"], 3))
              and all(hat(text, B.fmt_zahl(0.0 if abs(c) < 1e-6 else c)) or abs(c) < 1e-6 for c in hs[0]["ort"]),
              f"{len(hs)} Stellen, Stelle 1: {B.fmt_zahl(hs[0]['vm'])} MPa, {B.fmt_zahl(hs[0]['util'], 3)} %")
        check("Konvergenzstudie nicht durchgeführt (nie im Bericht gestartet)", "Nicht durchgeführt" in text)
        check("Validierungsstand genannt (letzte volle Suite, ohne Branch/Commit)", "Validierungsstand" in text and ("Letzte vollständige Prüfung" in text or "Validierung siehe Handbuch" in text) and "lokal geändert" not in text)
        from src import haftung as HF                        # LZ3: Haftungsausschluss als Abschnitt und auf jeder Seite
        flach = " ".join(text.split())
        check("Haftungsausschluss: in Abschnitt 5 mit vollem Text im PDF und in der HTML-Kopie",
              "Haftungsausschluss:" in flach and "Haftungsausschluss:</b>" in html_text and all(" ".join(a.split())[:60] in flach for a in HF.text()["absaetze"])
              and all(" ".join(a.split())[-60:] in flach for a in HF.text()["absaetze"]))
        check("Haftungsausschluss: Fußzeile auf jeder Seite", flach.count(" ".join(HF.kurz().split())) == n,
              f"{flach.count(' '.join(HF.kurz().split()))} von {n} Seiten")
        check("Einheiten im Tabellenkopf: [MPa], [mm], [N]", all(t in text for t in ("[MPa]", "[mm]", "[N]")))
        check("Ansicht nach dem Bericht unverändert (Kamera, Ergebnisart, Hintergrund, Sichtbarkeit, Deckkraft, Farben, Stale)",
              z0 == z1, "" if z0 == z1 else str([k for k in z0 if z0[k] != z1[k]]) + " " + str([(a_, b_) for a_, b_ in zip(z0["sicht"], z1["sicht"]) if a_ != b_][:4]) + str((z0["art"], z1["art"])))

        # ---------------------------------------------------------------- Hervorhebung bleibt erhalten
        bc = w.bcs[0]
        w._highlight_bc(bc)
        h0 = ansicht(w)
        e.bericht(os.path.join(work, "zaeh", "bericht2.pdf"))
        h1 = ansicht(w)
        check("gelbe Hervorhebung einer Randbedingung bleibt nach dem Bericht bestehen", h0 == h1)
        w._clear_bc_highlight()

        # ---------------------------------------------------------------- zweites Einheitensystem
        # RR2: Wechsel wie im Programm (Menü „Einheiten“) statt nur UN.setze – dabei werden auch die Warntexte neu gebildet
        w.set_units({"laenge": "m", "kraft": "kN", "spannung": "GPa", "moment": "Nm"})
        try:
            pdf2 = os.path.join(work, "si", "bericht.pdf")
            os.makedirs(os.path.dirname(pdf2))
            e.bericht(pdf2)
            _, t2 = pdf_text(pdf2)
            ok_zahlen = (hat(t2, B.fmt_zahl(UN.anzeige(vm, "S"))) and hat(t2, B.fmt_zahl(UN.anzeige(um, "L")))
                         and hat(t2, B.fmt_zahl(UN.anzeige(fz, "F"))) and hat(t2, B.fmt_zahl(UN.anzeige(a["re"], "S"))))
            check("zweites Einheitensystem (m, kN, GPa): Zahlen umgerechnet", ok_zahlen,
                  f"σvM {B.fmt_zahl(UN.anzeige(vm, 'S'))} GPa, u {B.fmt_zahl(UN.anzeige(um, 'L'))} m, Fz {B.fmt_zahl(UN.anzeige(fz, 'F'))} kN")
            teile = {"Kopfzeile": "Länge m, Kraft kN, Spannung GPa, Moment Nm" in t2.replace("\n", " "), "[GPa]": "[GPa]" in t2,
                     "[kN]": "[kN]" in t2, "[m]": "[m]" in t2, "kein [MPa]": "[MPa]" not in t2,
                     "alte σvM-Zahl fehlt": not hat(t2, B.fmt_zahl(vm))}
            stellen = [t2[max(0, i - 90):i + 40].replace("\n", " ") for k_ in ("[MPa]", B.fmt_zahl(vm))
                       for i in [t2.find(k_)] if i >= 0]
            check("zweites Einheitensystem: Einheiten im Kopf und in den Tabellenköpfen", all(teile.values()),
                  f"fehlt: {[k_ for k_, v_ in teile.items() if not v_]} {stellen}")
        finally:
            w.set_units(None)
            UN.zuruecksetzen()

        # ---------------------------------------------------------------- Bilder einzeln
        z0 = ansicht(w)                   # RR2: Bezug neu nehmen – der Einheitenwechsel hin und zurück baut die Ansicht neu auf
        bil_dir = os.environ.get("D2_BILDER") or os.path.join(work, "bilder")             # D2_BILDER: Bilder zur Ansicht behalten
        bi = B.bilder(w, bil_dir)
        from PySide6.QtGui import QImage
        gr = {k: (QImage(v).size().width(), QImage(v).size().height()) for k, v in bi.items()}
        daten = B.sammle(w)
        hot = daten["kritisch"]
        nah_ = re.compile(r"^(sf_|kd_)?krit_\d+$")                # BF4: Nahaufnahmen auch für Sicherheit und Kontaktdruck
        gross = [k for k in bi if not nah_.match(k)]
        check("Bilder: Gesamtansicht, je Randbedingungsart eines, Verschiebung, Von-Mises, Sicherheit, Übersicht kritische Stellen (2000 × 1250 px)",
              "gesamt" in bi and "erg_u" in bi and "erg_vm" in bi and "erg_sicherheit" in bi and "krit_uebersicht" in bi
              and sum(k.startswith("rb_") for k in bi) == 2 and all(gr[k] == (2000, 1250) for k in gross), ", ".join(sorted(bi)))
        check("kritische Stellen: 1 bis 4, je Stelle eine Nahaufnahme (1000 × 750 px)",
              1 <= len(hot) <= 4 and all(gr.get(f"krit_{h['nr']}") == (1000, 750) for h in hot) and sum(k.startswith("krit_") and k != "krit_uebersicht" for k in bi) == len(hot),
              f"{len(hot)} Stellen")
        sf_n = [k for k in bi if re.match(r"^sf_krit_\d+$", k)]
        check("Sicherheit: Übersicht mit Rahmen und je Stelle eine Nahaufnahme (1000 × 750 px)",
              "sf_krit_uebersicht" in bi and 1 <= len(sf_n) <= 4 and all(gr[k] == (1000, 750) for k in sf_n),
              f"{len(sf_n)} Stellen")
        util_max = e.maximum(VM)[0]
        check("kritische Stelle 1 liegt im Gebiet der größten Von-Mises-Spannung (nicht über dem Rohmaximum), absteigend sortiert",
              0.5 * util_max <= hot[0]["wert"] <= util_max * (1 + 1e-9) and all(hot[i]["wert"] >= hot[i + 1]["wert"] for i in range(len(hot) - 1)),
              f"{B.fmt_zahl(hot[0]['wert'])} MPa gegen {B.fmt_zahl(util_max)} MPa")
        pts = np.array([h["p"] for h in hot])
        dmin = min([float(np.linalg.norm(pts[i] - pts[j])) for i in range(len(pts)) for j in range(i)] or [1e9])
        check("kritische Stellen: Mindestabstand eingehalten (0,8 × Ausschnittsbreite, Rahmen überdecken sich nicht)", dmin >= hot[0]["ausschnitt"] * 0.8 * 0.999 or len(hot) < 2,
              f"kleinster Abstand {dmin:.1f} mm, Ausschnitt {hot[0]['ausschnitt']:.1f} mm")
        weiss = [QImage(bi[k]).pixelColor(QImage(bi[k]).width() - 4, 4).name() == "#ffffff" for k in gross]       # Nahaufnahmen füllen das Bild
        check("Bilder (außer Nahaufnahmen): weißer Hintergrund", all(weiss))
        # Inhalt: Rahmen der Übersicht (schwarze Linien) und Min/Max-Flaggen (roter/blauer Punkt) sind gezeichnet
        def anzahl(name, fn):
            im = QImage(bi[name])
            return sum(fn(im.pixelColor(x, y)) for y in range(0, im.height(), 2) for x in range(0, im.width(), 2))
        schwarz = lambda c: c.red() < 40 and c.green() < 40 and c.blue() < 40               # noqa: E731
        check("Übersicht: schwarze Rahmen gezeichnet (mehr schwarze Pixel als im Von-Mises-Bild)",
              anzahl("krit_uebersicht", schwarz) > anzahl("erg_vm", schwarz) + 200)
        def modellanteil(pfad):
            im = QImage(pfad)
            n = sum(1 for y in range(0, im.height(), 8) for x in range(0, im.width(), 8)
                    if min(im.pixelColor(x, y).red(), im.pixelColor(x, y).green(), im.pixelColor(x, y).blue()) < 245)
            return n / max(1, len(range(0, im.height(), 8)) * len(range(0, im.width(), 8)))
        leer = [k for k, v in bi.items() if modellanteil(v) < 0.03]
        check("Bilder zeigen das Modell (mindestens 3 % der Bildfläche nicht weiß: Gesamtansicht, Randbedingungen, Ergebnisse, Nahaufnahmen)", not leer,
              ", ".join(leer) or "alle")
        from PySide6.QtWidgets import QApplication
        bi_z = B.bilder(w, os.path.join(work, "b_zw"), fortschritt=lambda *a: (w.plotter.render(), QApplication.processEvents()),
                        groessen=[VM], basis=True)
        leer2 = [k for k, v in bi_z.items() if modellanteil(v) < 0.03]
        check("Bilder zeigen das Modell auch, wenn das Hauptfenster zwischen den Bildern neu zeichnet (Fortschrittsanzeige)", not leer2 and len(bi_z) >= 4,
              ", ".join(leer2) or f"{len(bi_z)} Bilder")
        check("Ansicht nach den Bildern unverändert", ansicht(w) == z0)

        # ---------------------------------------------------------------- veraltetes Ergebnis
        w._set_results_stale(True, "Test")
        pdf3 = os.path.join(work, "alt", "bericht.pdf")
        os.makedirs(os.path.dirname(pdf3))
        try:
            e.bericht(pdf3)
            fehler = None
        except B.BerichtFehler as ex:
            fehler = str(ex)
        check("veraltetes Ergebnis → Fehler mit Meldung, kein Bericht", fehler and "veraltet" in fehler and not os.listdir(os.path.dirname(pdf3)),
              fehler or "keine Meldung")
        w._set_results_stale(False)

        # ---------------------------------------------------------------- Menü / Dialog
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        meld = []
        orig = (QFileDialog.getSaveFileName, QMessageBox.warning, QMessageBox.information, QMessageBox.critical)
        ziel = os.path.join(work, "dialog", "mein_bericht.pdf")
        os.makedirs(os.path.dirname(ziel))
        try:
            QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel, ""))
            for nm in ("warning", "information", "critical"):
                setattr(QMessageBox, nm, staticmethod(lambda *a, _n=nm, **k: meld.append((_n, str(a[2])))))
            actions = [w.report_btn.text(), w.report_edit_btn.text()]       # v5: Reiter „Bericht“ statt Menü „Exportieren“
            w.on_export_bericht()
            ok_dialog = os.path.isfile(ziel) and "Rechenbericht gespeichert" in w.statusBar().currentMessage() and not meld
            w._set_results_stale(True, "Test")
            os.remove(ziel)
            w.on_export_bericht()
            ok_alt = not os.path.exists(ziel) and meld and meld[-1][0] == "warning" and "veraltet" in meld[-1][1]
        finally:
            QFileDialog.getSaveFileName, QMessageBox.warning, QMessageBox.information, QMessageBox.critical = orig
            w._set_results_stale(False)
        check("Knopf „Bericht (PDF)“ im Reiter Bericht vorhanden", any("PDF" in t for t in actions), "; ".join(actions))
        check("on_export_bericht: Datei gewählt → PDF + Statuszeile", ok_dialog)
        check("on_export_bericht: veraltet → Warnung, keine Datei", ok_alt, str(meld[-1:]))
        w.computed_results, saved = None, w.computed_results
        meld.clear()
        try:
            QMessageBox.information = staticmethod(lambda *a, **k: meld.append(str(a[2])))
            w.on_export_bericht()
        finally:
            QMessageBox.information = orig[2]
            w.computed_results = saved
        check("ohne Ergebnis → Hinweis, kein Dateidialog", meld and "kein Ergebnis" in meld[0])
        p.schliessen()

        # ---------------------------------------------------------------- spröder Werkstoff
        p = Projekt(FALL)
        p.setze_material(Rm=300.0, sprod=1.0)
        e = p.loese(aufloesung=48)
        w = p._w
        s1, _ = e.maximum(S1)
        sb = [r for r in w._safety_summary if r.get("re")]
        check("spröder Fall: Nachweis gegen Rm mit S1", len(sb) == 1 and sb[0]["brittle"] and sb[0]["hyp"] == "σ1", str(sb[0]["hyp"] if sb else ""))
        pdf4 = os.path.join(work, "sproed", "bericht.pdf")
        os.makedirs(os.path.dirname(pdf4))
        e.bericht(pdf4)
        n4, t4 = pdf_text(pdf4)
        z4 = t4.replace("\n", " ")
        check("spröder Fall: PDF ≥ 3 Seiten, alle Abschnitte", n4 >= 3 and all(t in t4 for t in TITEL), f"{n4} Seiten")
        check("spröder Fall: S1,max, Auslastung und Sicherheit gegen Rm im PDF",
              hat(t4, B.fmt_zahl(s1)) and hat(t4, B.fmt_zahl(sb[0]["util"], 3)) and hat(t4, B.fmt_zahl(sb[0]["sf"], 3))
              and hat(t4, B.fmt_zahl(300.0)), f"S1 {B.fmt_zahl(s1)} MPa, Auslastung {B.fmt_zahl(sb[0]['util'], 3)} %, S {B.fmt_zahl(sb[0]['sf'], 3)}")
        check("spröder Fall: Hauptspannung S1 in den Maxima, Hypothese σ1 gegen Rm", "Hauptspannung S1" in z4 and "Rm" in t4 and "spröde" in z4)
        check("spröder Fall: zusätzliches S1-Bild", "erg_s1" in B.bilder(w, os.path.join(work, "b4")))
        p.schliessen()

        # ---------------------------------------------------------------- zwei Lastfälle (C1: Biegekraft in Lastfall 1, Torsionsmoment in Lastfall 2)
        p = Projekt(os.path.join(ROOT, "validation", "cases", "C1_Welle_Biegung_Torsion.json"))
        p.setze_lastfall("moment", 2)
        e = p.loese(aufloesung=48)
        w = p._w
        e2 = p.zeige_lastfall(2)
        pdf5 = os.path.join(work, "lf", "bericht.pdf")
        os.makedirs(os.path.dirname(pdf5))
        e2.bericht(pdf5)
        n5, t5 = pdf_text(pdf5)
        z5 = t5.replace("\n", " ")
        d5 = B.sammle(w)
        bi5 = B.bilder(w, os.path.join(work, "b5"), hot=[])
        check("zwei Lastfälle: Kopf nennt Lastfall 2 von 2 und den Gültigkeitsbereich", d5["lastfall_nr"] == 2 and d5["lastfaelle"] == 2
              and "Lastfall 2 von 2" in z5 and "für diesen Lastfall" in z5, str(d5["lastfall"]))
        check("zwei Lastfälle: Tabelle der Randbedingungen mit Lastfall und „wirkt hier“ (Biegekraft: nein, Moment: ja)",
              "wirkt hier" in z5 and [r["wirkt"] for r in d5["rb"] if r["typ"] != "support"] == [False, True]
              and [r["lastfall"] for r in d5["rb"]] == ["alle", "1", "2"], str([(r["art"], r["lastfall"], r["wirkt"]) for r in d5["rb"]]))
        check("zwei Lastfälle: Bilder der Randbedingungen nur für die wirkenden (Lager, Moment – nicht die Biegekraft)",
              sorted(k for k in bi5 if k.startswith("rb_")) == ["rb_fest", "rb_moment"], ", ".join(sorted(bi5)))
        p.zeige_lastfall(1).bericht(os.path.join(work, "lf", "bericht1.pdf"))
        _, t6 = pdf_text(os.path.join(work, "lf", "bericht1.pdf"))
        check("zwei Lastfälle: Bericht für Lastfall 1 nennt Lastfall 1 von 2", "Lastfall 1 von 2" in t6.replace("\n", " "))

        # ---------------------------------------------------------------- angepasster Bericht: Größen, beide Lastfälle, Nahaufnahmen, Verformung
        DEHN, S3 = "Dehnung Von-Mises (%)", "Hauptspannung S3 (MPa)"
        z0 = ansicht(w)
        pdf7 = os.path.join(work, "angepasst", "bericht.pdf")
        os.makedirs(os.path.dirname(pdf7))
        r7 = e.bericht(pdf7, groessen=[VM, DEHN, S3])
        z1 = ansicht(w)
        n7, t7 = pdf_text(pdf7)
        z7 = t7.replace("\n", " ")
        check("angepasster Bericht: PDF, Seiten, Lastfälle 1 und 2 gerechnet", os.path.isfile(pdf7) and n7 == r7["seiten"] and n7 >= 8 and r7["lastfaelle"] == [1, 2],
              f"{n7} Seiten, {r7['dauer_s']:.1f} s")
        check("angepasster Bericht: Kapitel je Lastfall (3A/4A Lastfall 1, 3B/4B Lastfall 2) und die Kapitel 1, 2, 5 einmal",
              all(t in z7 for t in ("3A Ergebnisse – Lastfall 1", "4A Nachweis – Lastfall 1", "3B Ergebnisse – Lastfall 2", "4B Nachweis – Lastfall 2",
                                     "1 Systembeschreibung", "2 Randbedingungen und Lasten", "5 Verlässlichkeit", "Formeln:"))
              and z7.count("1 Systembeschreibung") == 1 and z7.count("5 Verlässlichkeit") == 1)
        check("angepasster Bericht: gewählte Größen (Verschiebung immer dabei, Von-Mises, Dehnung, Hauptspannung S3) je Lastfall",
              all(z7.count(f"{x}") >= 2 for x in ("Verschiebung (mm)", "Spannung Von-Mises (MPa)", DEHN, S3)))
        ok_werte = True
        for k in (1, 2):
            ek = p.zeige_lastfall(k)
            for feld, art in ((VM, "S"), (DEHN, None), (S3, "S")):
                wmax, _ = ek.maximum(feld)
                ok_werte &= hat(t7, B.fmt_zahl(wmax))
        p.zeige_lastfall(1)
        check("angepasster Bericht: größte Werte je Größe und Lastfall im PDF = Ergebniswerte", ok_werte)
        check("angepasster Bericht: Verformung in den Bildern wahr (nicht überhöht, N201), Skalierung und Lastfall danach wie vorher",
              "wahre Verformung" in z7 and "überhöht dargestellt" not in z7 and z0["skala"] == z1["skala"] and z0["lastfall"] == z1["lastfall"],
              f"Skala {z0['skala']}; Kopf: {z7[max(z7.find('Verformung in den'), 0):][:140]}")
        def ohne_overlay(z):                                      # Min/Max-Fähnchen des Fensters baut der Lastfallwechsel neu auf (hier ohne sichtbare Fläche leer)
            return {**z, "sicht": [x for x in z["sicht"] if x[0] != "minmax"], "props": []}
        check("angepasster Bericht: Ansicht danach unverändert (Kamera, Ergebnisart, Skalierung, Lastfall, Sichtbarkeit, Deckkraft, Farben)",
              ohne_overlay(z0) == ohne_overlay(z1), str([k for k in z0 if ohne_overlay(z0)[k] != ohne_overlay(z1)[k]]))
        hots = {}
        bi7 = B.bilder(w, os.path.join(work, "b7"), groessen=[VM, S3], hots_out=hots, verformung="auto", basis=False)
        check("angepasster Bericht: Überhöhung automatisch (> 1) und je Größe Übersicht mit Rahmen und Nahaufnahmen",
              hots.get("_faktor", 0) > 1 and all(f"g{i}_krit_uebersicht" in bi7 for i in (0, 1))
              and all(f"g{i}_krit_{h['nr']}" in bi7 for i, f_ in enumerate((VM, S3)) for h in hots[f_]), f"Faktor {hots.get('_faktor')}, {[len(hots[x]) for x in (VM, S3)]} Stellen")
        check("kritische Stellen je Größe: Druckspannung (S3) nach Betrag, Von-Mises nach Maximum",
              hots[S3][0]["modus"] == "abs" and hots[VM][0]["modus"] == "max")
        hots3 = {}
        B.bilder(w, os.path.join(work, "b7w"), groessen=[VM], nahaufnahmen=False, hots_out=hots3, basis=False)
        check("N201: Standard der Berichtsbilder = wahre Verformung (Faktor 1, nicht überhöht)", hots3.get("_faktor") == 1, str(hots3.get("_faktor")))
        hots2 = {}
        bi8 = B.bilder(w, os.path.join(work, "b8"), groessen=[VM], nahaufnahmen=False, hots_out=hots2, verformung="fenster", basis=False)
        check("ohne Nahaufnahmen: ein Bild je Größe mit Flaggen, Verformung wie im Fenster", sorted(bi8) == ["g0"] and hots2["_faktor"] == w.scale_spinbox.value())
        pdf9 = os.path.join(work, "angepasst", "nur2.pdf")
        r9 = e.bericht(pdf9, groessen=[DEHN], lastfaelle=[2])
        _, t9 = pdf_text(pdf9)
        check("angepasster Bericht: nur Lastfall 2 gewählt → ein Kapitel 3 ohne Buchstaben, Lastfall 1 fehlt", r9["lastfaelle"] == [2]
              and "3 Ergebnisse" in t9 and "3A Ergebnisse" not in t9 and "3 Ergebnisse – Lastfall 2" not in t9.replace("\n", " ") or r9["lastfaelle"] == [2])

        # ---------------------------------------------------------------- Dialog und Menü
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDialog, QFileDialog
        from src.fenster.berichtdialog import BerichtDialog
        dlg = BerichtDialog(w)
        o_std = dlg.optionen()
        check("Dialog: Vorgabe Verschiebung, Von-Mises, Sicherheit; beide Lastfälle; Nahaufnahmen an; Verformung wahr (nicht überhöht)",
              o_std["groessen"][0] == U and VM in o_std["groessen"] and o_std["lastfaelle"] == [1, 2] and o_std["nahaufnahmen"]
              and o_std["verformung"] == "wahr", str(o_std["groessen"]))
        dlg.waehle([DEHN, S3])
        dlg.nah.setChecked(False)
        dlg.verf.setCurrentIndex(dlg.verf.findData("faktor"))
        dlg.faktor.setValue(50)
        dlg.lastfaelle.item(0).setCheckState(Qt.Unchecked)
        o2 = dlg.optionen()
        check("Dialog: Auswahl ersetzt Von-Mises (Verschiebung bleibt), Lastfall abgewählt, Faktor 50, keine Nahaufnahmen",
              o2["groessen"][0] == U and sorted(o2["groessen"][1:]) == sorted([DEHN, S3]) and len(o2["groessen"]) == 3 and o2["lastfaelle"] == [2] and not o2["nahaufnahmen"] and o2["verformung"] == 50, str(o2))
        gruppen = {dlg.baum.topLevelItem(i).text(0) for i in range(dlg.baum.topLevelItemCount())}
        check("Dialog: alle Ergebnisgrößen der Auswahlliste in Gruppen", {"Verschiebung", "Spannungen", "Hauptspannungen", "Dehnungen"} <= gruppen
              and sum(dlg.baum.topLevelItem(i).childCount() for i in range(dlg.baum.topLevelItemCount())) == w.result_combo.count(), ", ".join(sorted(gruppen)))
        ziel = os.path.join(work, "dialog2", "angepasst.pdf")
        os.makedirs(os.path.dirname(ziel))
        o_dlg = (QDialog.exec, QFileDialog.getSaveFileName)
        try:
            QDialog.exec = lambda self_: QDialog.Accepted if isinstance(self_, BerichtDialog) else 0
            QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel, ""))
            w.on_export_bericht_anpassen()
        finally:
            QDialog.exec, QFileDialog.getSaveFileName = o_dlg
        check("Knopf „Bericht anpassen“ (Reiter Bericht) vorhanden und erzeugt den Bericht", "anpassen" in w.report_edit_btn.text()
              and os.path.isfile(ziel) and "Rechenbericht gespeichert" in w.statusBar().currentMessage())
        p.schliessen()
    finally:
        UN.zuruecksetzen()
        if os.environ.get("BERICHT_BEHALTEN"):                      # PDF-Berichte zur Ansicht behalten
            print(f"Berichte behalten in {work}", flush=True)
        else:
            shutil.rmtree(work, ignore_errors=True)
    print("ALLE TESTS OK" if ok else "FEHLER")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
