# -*- coding: utf-8 -*-
# testart: gpu
"""BF4: schlanker Rechenbericht (Entscheid) und die Befunde N145, N150, N152, N158, N183, N184, N186,
N190, N195. Rechnung wie im Programm (Hauptfenster offscreen); Exact mit dem mitgelieferten Ergebnis (keine neue Rechnung).

Aufruf: venv\\Scripts\\python.exe tests\\test_bf4.py [--behalten ORDNER]   (~1,5 min)"""
import os
import re
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:  # noqa: BLE001
    pass

ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{info}]" if info else ""), flush=True)


def pdf_seiten(pfad):
    """Je Seite (Text, Anteil der Inhaltshöhe bis zur untersten bedruckten Zeile) über QtPdf."""
    from PySide6.QtCore import QSize
    from PySide6.QtPdf import QPdfDocument
    d = QPdfDocument()
    d.load(pfad)
    out = []
    for i in range(d.pageCount()):
        text = " ".join(d.getAllText(i).text().split())
        im = d.render(i, QSize(210, 297))                    # 1 Bildpunkt = 1 mm
        unten = 22
        for y in range(272, 22, -1):                          # Inhalt zwischen Kopf (22 mm) und Fußzeile (277 mm)
            if any(im.pixelColor(x, y).alpha() > 20 and im.pixelColor(x, y).lightness() < 235 for x in range(20, 192)):
                unten = y
                break
        out.append((text, (unten - 22) / 255.0))
    d.close()
    return out


def hoehe_nach_nachweis(B, daten, bilder):
    """Höhe aller Blöcke ab „5 Verlässlichkeit“ als Anteil einer Seite, gemessen wie beim Setzen des PDF."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    teile = B.html(daten, bilder, einbetten=False, bildbreite=650, skala=150 / 96.0, als_liste=True)
    pfad = os.path.join(tempfile.mkdtemp(prefix="bf4m_"), "m.pdf")
    w = QPdfWriter(pfad)
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    w.setResolution(150)
    mm = 150 / 25.4
    breite, hoehe = w.width() - 38 * mm, w.height() - 42 * mm
    d = QTextDocument()
    d.documentLayout().setPaintDevice(w)
    d.setDefaultFont(QFont(B._schrift(), 10))
    d.setDocumentMargin(0)
    i = next(i for i, t in enumerate(teile) if ">5 Verlässlichkeit<" in t)
    d.setTextWidth(breite)
    d.setHtml(teile[0] + "".join(teile[i:-1]) + teile[-1])
    return float(d.size().height()) / hoehe


def gemeinsam(name, seiten):
    gesamt = " ".join(t for t, _ in seiten)
    duenn = [i + 1 for i, (_, a) in enumerate(seiten[:-1]) if a < 0.45]
    check(f"{name}: keine leere oder fast leere Seite (jede außer der letzten zu ≥ 45 % gefüllt)", not duenn,
          f"{len(seiten)} Seiten, Füllung " + ", ".join(f"{a:.0%}" for _, a in seiten))
    check(f"{name}: auch die letzte Seite trägt nicht nur einen Rest (≥ 25 % gefüllt)", seiten[-1][1] >= 0.25,
          f"{seiten[-1][1]:.0%}")
    check(f"{name}: keine Zahl in Exponentenschreibweise", not re.search(r"\d[.,]?\d*e[+-]\d", gesamt),
          str(re.findall(r".{20}\d[.,]?\d*e[+-]\d+", gesamt)[:3]))
    check(f"{name}: Formelanhang und alte Abschnitte entfallen, Haftungsausschluss vorhanden",
          "Anhang" not in gesamt and "4.1 Rechnung" not in gesamt and "Haftungsausschluss:" in gesamt)
    return gesamt


def nummern_lueckenlos(html_text):
    kap = {}
    for k, n in re.findall(r"<h2[^>]*>([1-3])\.(\d+) ", html_text):
        kap.setdefault(k, []).append(int(n))
    return all(v == list(range(1, len(v) + 1)) for v in kap.values()), str(kap)


def main():
    behalten = sys.argv[sys.argv.index("--behalten") + 1] if "--behalten" in sys.argv else None
    t0 = time.perf_counter()
    from tests.test_kr4 import _fenster
    from src.postprocessing import bericht as B
    app, M, meld = _fenster()
    work = tempfile.mkdtemp(prefix="bf4t_")

    def projekt(ordner, datei):
        tmp = os.path.join(work, ordner)
        shutil.copytree(os.path.join(ROOT, "beispiele", ordner), tmp)
        w = M.MainWindow()
        w._show_error_dialog = lambda t, k, d="": meld.append(("critical", t, k))
        w._restoring_autosave = True
        w.load_project_file(os.path.join(tmp, datei))
        w._restoring_autosave = False
        w.show()
        w.resize(1500, 900)
        app.processEvents()
        return w

    def bericht(w, name):
        pdf = os.path.join(work, name + ".pdf")
        r = B.erstelle(w, pdf)
        if behalten:
            os.makedirs(behalten, exist_ok=True)
            shutil.copy(pdf, os.path.join(behalten, f"BF4_Beispielbericht_{name}.pdf"))
        return r, pdf_seiten(pdf), open(r["html"], encoding="utf-8").read()

    # ---------------------------------------------------------------- Rapid: Kragbalken
    w = projekt("kragbalken", "Kragbalken.json")
    w.on_solve()
    for _ in range(40):
        app.processEvents()
    w.tabs.setCurrentIndex(1)
    app.processEvents()
    r, seiten, h = bericht(w, "Kragbalken")
    text = gemeinsam("Rapid", seiten)
    check("Rapid: höchstens 6 Seiten (vorher 8) und unter 950 Wörter (vorher 1306)",
          len(seiten) <= 6 and len(text.split()) < 950, f"{len(seiten)} Seiten, {len(text.split())} Wörter")
    check("N150: Unterabschnitte lückenlos nummeriert", *nummern_lueckenlos(h))
    check("N183: Lagermomente in Nm", "[Nm]" in text and "[Nmm]" not in text)
    check("Nachweis wie bisher (Einleitung, Tabelle, Quelle), Rechnung mit Zahlen",
          all(s in text for s in ("Je Bauteil wird die größte Vergleichsspannung", "Quelle der größten Spannung", "Auslastung = 100 %")))
    daten = B.sammle(w)
    anteil = hoehe_nach_nachweis(B, daten, {})
    check("nach dem Nachweis höchstens eine halbe Seite (Kragbalken)", anteil <= 0.5, f"{anteil:.0%} einer Seite")
    vm = next(m for m in daten["maxima"] if m["kurz"] == "vm")
    if B._z(daten["vm_knoten"], "S") != B._z(vm["wert"], "S"):
        check("N152: Oberflächen- und Knotenwert in einem Satz", "größter Knotenwert" in text and B._z(daten["vm_knoten"], "S") in text)
    check("N195: ohne Teilergebnis keine Marke", "TEILERGEBNIS" not in text)
    teil = dict(daten, teilergebnis=True)
    th = B.html(teil, {})
    i3, i4, i5 = th.find(">3 Ergebnisse<"), th.find(">4 Nachweis<"), th.find(">5 Verlässlichkeit<")
    check("N195: Teilergebnis fett im Kopf und direkt am Anfang von 3 und 4",
          th.count("<b>TEILERGEBNIS") == 3 and th.find("<b>TEILERGEBNIS") < i3 and 0 < th.find("<b>TEILERGEBNIS", i3) - i3 < 200
          and 0 < th.find("<b>TEILERGEBNIS", i4) - i4 < 200 < i5 - i4, str(th.count("<b>TEILERGEBNIS")))
    kopf = w.ergebnis_karte_zeigen(5.0, "", True)
    check("N195: oberste Zeile der Ergebnisliste im Programm fett „TEILERGEBNIS …“",
          kopf is not None and kopf.text().startswith("● TEILERGEBNIS") and kopf.font().bold() and w.eval_model.item(0) is not None
          and w.eval_model.item(0).text() == kopf.text(), kopf.text() if kopf else "")
    k2 = w.ergebnis_karte_zeigen(5.0, "", False)
    check("N195: vollständiges Ergebnis ohne Marke", k2 is not None and "TEILERGEBNIS" not in k2.text() and not k2.font().bold())
    doppelt = dict(daten, hinweise=[{"level": "warnung", "title": "Probe A", "text": "Erster Satz. Zweiter Satz."}],
                   pruefung=[{"level": "warnung", "title": "Probe A", "text": "Erster Satz. Zweiter Satz."}],
                   praezise=None)
    check("N184: gleicher Hinweis nur einmal, alle in Abschnitt 5",
          [x["title"] for x in B.alle_hinweise(doppelt)] == ["Probe A"] and B.html(doppelt, {}).count("Probe A") == 1)
    w.close()

    # ---------------------------------------------------------------- Exact: Schnapphaken (mitgeliefertes Ergebnis)
    w = projekt("schnapphaken", "Schnapphaken.json")
    w.set_modus("praezise")
    for _ in range(30):
        app.processEvents()
    r, seiten, h = bericht(w, "Schnapphaken_Exact")
    text = gemeinsam("Exact", seiten)
    # 7 Seiten ohne, 8 mit den Nahaufnahmen zu Sicherheit und Kontaktdruck (Anwenderwunsch, v5.3.128)
    check("Exact: höchstens 8 Seiten mit Nahaufnahmen zu Sicherheit und Kontaktdruck (ohne BF4 13)", len(seiten) <= 8, f"{len(seiten)} Seiten, {len(text.split())} Wörter")
    check("N150: Unterabschnitte lückenlos nummeriert (Exact)", *nummern_lueckenlos(h))
    rest = text.replace("Referenzlauf (Rapid)", "")
    check("N145: keine Voxelangaben im Exact-Bericht", "Voxel" not in rest, str(re.findall(r".{30}Voxel.{10}", rest)[:3]))
    daten = B.sammle(w)
    anteil = hoehe_nach_nachweis(B, daten, {})
    check("nach dem Nachweis höchstens eine halbe Seite (Exact mit Kontakt-Hinweisen)", anteil <= 0.5, f"{anteil:.0%} einer Seite")
    check("N186: Werkstoff mit dem eigenen Namen, nicht „benutzerdefiniert“",
          all(b["werkstoff"] != "benutzerdefiniert" for b in daten["bauteile"]), str([b["werkstoff"] for b in daten["bauteile"]]))
    kd, sf = daten["kritisch_zusatz"].get("kd") or [], daten["kritisch_zusatz"].get("sf") or []
    check("Anwenderwunsch: Kontaktdruck mit Übersicht und Nahaufnahmen bei den Kontaktkräften",
          bool(kd) and "Kontaktdruck: Rahmen und Nummern" in h and h.find("Kontaktkräfte</h2>") < h.find("Kontaktdruck: Rahmen"),
          f"{len(kd)} Stellen, {[round(x['wert'], 1) for x in kd]}")
    check("Anwenderwunsch: Kontakt-Stellen nennen ihr Bauteil (zum Alleinzeigen)", all(x.get("teil") is not None for x in kd),
          str([x.get("teil") for x in kd]))
    check("Anwenderwunsch: Sicherheit mit Übersicht und Nahaufnahmen in 3.2, kein zweites Sicherheitsbild",
          bool(sf) and "Sicherheit gegen Fließen bzw. Bruch: Rahmen" in h and "(Flaggen: Größt- und Kleinstwert)</i>" in h
          and "Sicherheit gegen Fließen bzw. Bruch (Flaggen" not in h, f"{len(sf)} Stellen")
    check("N184: Hinweise der Exact-Rechnung stehen in Abschnitt 5",
          text.find("Kontakt unzuverlässig") > text.find("5 Verlässlichkeit") > 0 if daten["praezise"]["hinweise"] else True)
    fr = daten["kontaktkraefte"][0]
    wert = fr.get("resultant_force") if fr.get("resultant_force") is not None else fr.get("kraft_resultierende")
    if wert is not None:
        check("resultierende Kontaktkraft steht in der Tabelle", f">{B._z(wert, 'F')}<" in h, B._z(wert, "F"))
    w.close()

    # ---------------------------------------------------------------- Materialstudie (3 Werkstoffe)
    from tests import test_ms2 as T
    T.start()
    w, _neu = T._fenster_mit_studie(app)
    w.show()
    w.resize(1500, 900)
    T.pump(app, 20)
    w.on_solve()
    T.pump(app, 30)
    w.tabs.setCurrentIndex(1)
    T.pump(app, 20)
    r, seiten, h = bericht(w, "Materialstudie")
    text = gemeinsam("Materialstudie", seiten)
    namen = re.findall(r"3([A-C]) Ergebnisse – Lastfall (\d) – ([^<]+?)<", h)
    check("N190: je Lastfall ein Ergebnis- und Nachweiskapitel mit Werkstoff in der Überschrift",
          len(namen) == 3 and all(f"4{b} Nachweis" in h for b, _, _ in namen), str(namen))
    unter = re.findall(r"<i>([^<]*\((?:mm|MPa)\)[^<]*)</i>", h)
    check("N190: jede Ergebnis-Bildunterschrift nennt Lastfall und Werkstoff",
          len(unter) >= 6 and all(re.search(r"– Lastfall \d – \S", u) for u in unter), f"{len(unter)}: {unter[:2]}")
    check("Materialstudie: Titelbild vorhanden (kein leeres Platzhalterbild)",
          "Gesamtansicht des Modells" in text and h.count("data:image/png") >= 8, str(h.count("data:image/png")))
    check("Materialstudie: Erklärsatz zum Nachweis nur einmal", text.count("Je Bauteil wird die größte") == 1,
          str(text.count("Je Bauteil wird die größte")))
    check("Materialstudie: höchstens 11 Seiten (vorher 16)", len(seiten) <= 11, f"{len(seiten)} Seiten")
    w.close()

    # ---------------------------------------------------------------- Kontaktdruck: größter Druck, nicht größter Betrag
    check("Kontaktdruck: kritisch ist der größte Druck, auch wenn Zugwerte betragsmäßig größer sind",
          B._modus(B.NA.KONTAKTDRUCK, [-1.0, 0.1]) == "max" and B._modus("Spannung X (MPa)", [-1.0, 0.1]) == "abs")

    # ---------------------------------------------------------------- N158: Farbleiste
    import pyvista as pv
    pl = pv.Plotter(off_screen=True, window_size=(800, 500))
    B._skala_zahlen(pl, 23.0, 1410.0)
    marken = [pl.renderer.actors[f"skala_{i}"].GetInput() for i in range(5)]
    pl.close()
    check("N158: Farbleiste mit Komma bzw. ganzen Zahlen, ohne „e+03“ und ohne Punkt",
          marken[0] == "23,0" and marken[-1] == "1410" and not any("e+" in m or "." in m for m in marken), str(marken))

    print(f"\n{sum(ERG)}/{len(ERG)} bestanden ({time.perf_counter() - t0:.0f} s)", flush=True)
    from tests.prozessende import beenden
    beenden(0 if all(ERG) else 1)


if __name__ == "__main__":
    main()
