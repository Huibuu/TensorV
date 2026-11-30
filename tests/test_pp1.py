# testart: gpu
"""PP1: Bericht als PowerPoint (Doku 49, vorlagen/LIESMICH.md).

Teil A (ohne Rechnung): Vorlage vollständig und neu erzeugbar; eigene Vorlage (geänderte Farbe, .potx, Beispielfolie,
umbenannte/fehlende Layouts und Platzhalter, fehlende oder fremde Datei) mit Rückfall und Meldung.
Teil B (Rapid, wie im GUI über fem_api.Projekt): Kragbalken T02 mit einem und zwei Lastfällen, Kontaktfall K3,
Materialstudie; Exact aus den gespeicherten Ergebnissen der Beispiele Schnapphaken (Kontakt) und Kühlkörper (Wärme):
Folienfolge, Platzhalter gefüllt, keine leeren Platzhalter, Dezimalkomma, Kennwerte wie im Ergebnis, Fenster unverändert.
Teil C: Knopf, Einstellung „PowerPoint-Vorlage“, veraltetes Ergebnis.
Aufruf: venv\\Scripts\\python.exe tests\\test_pp1.py [--behalten ORDNER] [--nur A|N195]  (beide ohne Rechnung)"""
import os
import re
import shutil
import sys
import tempfile
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "vorlagen"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from src import bericht_pptx as P                                     # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                                     # noqa: BLE001
    pass

ok = True
n_ok = n_alle = 0


def check(name, cond, info=""):
    global ok, n_ok, n_alle
    ok &= bool(cond)
    n_alle += 1
    n_ok += bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


VM = "Spannung Von-Mises (MPa)"
U = "Verschiebung (mm)"
CASES = os.path.join(ROOT, "validation", "cases")
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")


# ----------------------------------------------------------------------------------------------- Hilfen
def folien(pfad):
    """Je Folie (Layoutname, [Texte], Zahl Bilder, Zahl Tabellen, [leere Platzhalter])."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    out = []
    for s in Presentation(pfad).slides:
        texte, bilder, tabellen, leer = [], 0, 0, []
        for f in s.shapes:
            if f.has_text_frame:
                texte.append(f.text_frame.text)
                if not f.text_frame.text.strip():
                    leer.append(f.name)
            elif getattr(f, "has_table", False) and f.has_table:
                tabellen += 1
                texte += [z.text for r in f.table.rows for z in r.cells]
                leer += [f"{f.name} Zelle" for r in f.table.rows for z in r.cells if not z.text.strip()]
            elif f.shape_type in (MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.PLACEHOLDER) and hasattr(f, "image"):
                bilder += 1
            else:
                leer.append(f.name)
        out.append((s.slide_layout.name, texte, bilder, tabellen, leer))
    return out


def punktzahlen(fs):
    """Dezimalzahlen mit Punkt in den Folientexten (ohne Titelfolie: dort stehen Datum und Programmversion)."""
    return [t for f in fs[1:] for t in f[1]
            if re.search(r"(?<![\w.])\d+\.\d+(?![\w.])", t.replace("Apache License 2.0", ""))]      # Lizenzname


def titel(fs):
    return [f[1][0] if f[1] else "" for f in fs]


def finde(fs, anfang):
    return [f for f in fs if f[1] and f[1][0].startswith(anfang)]


def akzent(pfad):
    """Akzentfarbe 1 des Designs einer .pptx."""
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    blob = Presentation(pfad).slide_master.part.part_related_by(RT.THEME).blob.decode("utf-8")
    m = re.search(r'accent1>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', blob)
    return m.group(1).upper() if m else None


def abwandeln(ziel, farbe=None, ohne_layout=None, umbenennen=None, beispielfolie=False, ohne_platzhalter=None):
    """Kopie der mitgelieferten Vorlage mit gezielten Änderungen (wie ein Anwender sie in PowerPoint vornähme)."""
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    prs = Presentation(P.VORLAGE_STANDARD)
    if farbe:
        teil = prs.slide_master.part.part_related_by(RT.THEME)
        teil._blob = re.sub(rb'(accent1>\s*<a:srgbClr val=")[0-9A-F]{6}', rb"\g<1>" + farbe.encode(), teil.blob)
    for layout in list(prs.slide_layouts):
        if layout.name == ohne_layout:
            prs.slide_layouts.remove(layout)
        elif umbenennen and layout.name == umbenennen[0]:
            layout._element.cSld.set("name", umbenennen[1])
        if ohne_platzhalter and layout.name == ohne_platzhalter[0]:
            for ph in list(layout.placeholders):
                if ph.name == ohne_platzhalter[1]:
                    ph._element.getparent().remove(ph._element)
    if beispielfolie:
        s = prs.slides.add_slide(prs.slide_layouts[0])
        s.placeholders[0].text = "Beispielfolie des Anwenders"
    prs.save(ziel)
    return ziel


def probeplan(work):
    """Folienliste mit jedem Layout (ohne Rechnung)."""
    from PIL import Image
    bild = os.path.join(work, "probe.png")
    Image.new("RGB", (800, 440), (200, 210, 220)).save(bild)
    tab = {"kopf": ["a", "b"], "zeilen": [["1", "2,5"]], "rechts": (1,)}
    return [{"layout": "Titel", "titel": "Probe", "untertitel": "u", "angaben": ["x"]},
            {"layout": "Abschnitt", "titel": "Abschnitt", "untertitel": "u"},
            {"layout": "Bild groß", "titel": "Bild", "bild": bild, "unterschrift": "u"},
            {"layout": "Bild und Text", "titel": "Bild und Text", "bild": bild, "text": ["eins", "zwei"]},
            {"layout": "Tabelle", "titel": "Tabelle", "tabelle": tab, "unterschrift": None},
            {"layout": "Bewertung", "titel": "Bewertung", "ampel": ("gruen", "Grün"), "text": ["gut"], "tabelle": tab},
            {"layout": "Text", "titel": "Text", "text": ["eins", "zwei"], "unterschrift": "u"},
            {"layout": "Bild mit Nahaufnahmen", "titel": "Nah", "bild": bild, "unterschrift": "u",
             "nahaufnahmen": [(bild, f"Stelle {i}") for i in (1, 2, 3, 4)]}]


# ----------------------------------------------------------------------------------------------- Teil A
def teil_a(work):
    from pptx import Presentation
    import erzeuge_vorlage as E
    prs = Presentation(P.VORLAGE_STANDARD)
    check("Vorlage: alle Layouts und Platzhalter vorhanden", not P.fehlendes(prs), P.fehlendes(prs))
    namen = [layout.name for layout in prs.slide_layouts]
    check("Vorlage: genau die acht Layouts, keine Beispielfolie", namen == list(P.LAYOUTS) and len(prs.slides) == 0, namen)
    check("Vorlage: Akzentfarbe des Programms, Format 16:9",
          akzent(P.VORLAGE_STANDARD) == "0078D4" and abs(prs.slide_width / prs.slide_height - 16 / 9) < 1e-3, akzent(P.VORLAGE_STANDARD))
    neu = E.baue(os.path.join(work, "neu.pptx"))
    def baum(p):
        return [(layout.name, [(x.name, x.left, x.top, x.width, x.height) for x in layout.placeholders])
                for layout in Presentation(p).slide_layouts]
    check("Vorlage: aus dem Skript reproduzierbar (Layouts und Platzhalter wie beigelegt)", baum(neu) == baum(P.VORLAGE_STANDARD))

    plan = probeplan(work)
    ziel = os.path.join(work, "probe.pptx")
    P.schreibe(plan, ziel)
    fs = folien(ziel)
    check("Schreiben: je Eintrag eine Folie mit dem verlangten Layout", [f[0] for f in fs] == [p["layout"] for p in plan], [f[0] for f in fs])
    check("Schreiben: keine leeren Platzhalter (nicht gefüllte entfernt)", not any(f[4] for f in fs), [f[4] for f in fs])
    check("Schreiben: Bilder und Tabellen eingesetzt (letzte Folie: Hauptbild + 4 Nahaufnahmen)",
          sum(f[2] for f in fs) == 7 and fs[-1][2] == 5 and sum(f[3] for f in fs) == 2,
          f"{sum(f[2] for f in fs)} Bilder, {sum(f[3] for f in fs)} Tabellen")
    from pptx import Presentation as Pr
    pr = Pr(ziel)
    formen = [(f.left, f.top, f.width, f.height) for f in list(pr.slides)[-1].shapes if f.shape_type == 13]    # 13 = Bild
    check("Nahaufnahmen: alle auf der Folie, keine zwei überdecken sich",
          all(x >= 0 and y >= 0 and x + b <= pr.slide_width and y + h <= pr.slide_height for x, y, b, h in formen)
          and not any(a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
                      for i, a in enumerate(formen) for b in formen[i + 1:]), formen)

    check("ohne eigene Vorlage: mitgelieferte, keine Meldung", P.waehle_vorlage(None) == (P.VORLAGE_STANDARD, None))
    eigen = abwandeln(os.path.join(work, "eigen.pptx"), farbe="FF8800", beispielfolie=True)
    datei, meldung = P.waehle_vorlage(eigen)
    check("eigene Vorlage vollständig: wird verwendet, keine Meldung", datei == eigen and meldung is None, meldung)
    ziel = os.path.join(work, "mit_eigen.pptx")
    P.schreibe(plan, ziel, eigen)
    fs = folien(ziel)
    check("eigene Vorlage: geänderte Farbe übernommen, Beispielfolie entfernt",
          akzent(ziel) == "FF8800" and len(fs) == len(plan) and not any("Beispielfolie" in t for f in fs for t in f[1]), akzent(ziel))
    potx = os.path.join(work, "eigen.potx")
    with zipfile.ZipFile(eigen) as ein, zipfile.ZipFile(potx, "w") as aus:
        for i in ein.infolist():
            d = ein.read(i.filename)
            if i.filename == "[Content_Types].xml":
                d = d.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            aus.writestr(i, d)
    datei, meldung = P.waehle_vorlage(potx)
    ziel = os.path.join(work, "aus_potx.pptx")
    P.schreibe(plan, ziel, datei)
    check("eigene Vorlage als .potx: wird verwendet, Ergebnis ist eine .pptx", datei == potx and akzent(ziel) == "FF8800", meldung)
    klein = abwandeln(os.path.join(work, "klein.pptx"), umbenennen=("Bild groß", "bild gross"))
    check("Schreibweise: „bild gross“ gilt als „Bild groß“", P.waehle_vorlage(klein)[0] == klein, P.waehle_vorlage(klein)[1])
    for beschreibung, kw, soll in (
            ("Layout fehlt", {"ohne_layout": "Bewertung"}, "Layout „Bewertung“"),
            ("Layout umbenannt", {"umbenennen": ("Tabelle", "Meine Tabelle")}, "Layout „Tabelle“"),
            ("Platzhalter fehlt", {"ohne_platzhalter": ("Bild und Text", "Text")}, "Platzhalter „Text“ im Layout „Bild und Text“")):
        f = abwandeln(os.path.join(work, "kaputt.pptx"), **kw)
        datei, meldung = P.waehle_vorlage(f)
        check(f"{beschreibung}: Rückfall auf die mitgelieferte, Meldung nennt es",
              datei == P.VORLAGE_STANDARD and meldung and soll in meldung and "mitgelieferte" in meldung, repr(meldung))
    datei, meldung = P.waehle_vorlage(os.path.join(work, "gibtsnicht.pptx"))
    check("eigene Vorlage fehlt: Rückfall + Meldung", datei == P.VORLAGE_STANDARD and "nicht gefunden" in (meldung or ""), repr(meldung))
    fremd = os.path.join(work, "fremd.pptx")
    with open(fremd, "w", encoding="utf-8") as h:
        h.write("keine PowerPoint-Datei")
    datei, meldung = P.waehle_vorlage(fremd)
    check("fremde Datei: Rückfall + Meldung", datei == P.VORLAGE_STANDARD and "nicht lesen" in (meldung or ""), repr(meldung))


# ----------------------------------------------------------------------------------------------- Teil B und C
def pruefe_folien(name, fs):
    check(f"{name}: keine leeren Platzhalter oder Zellen", not any(f[4] for f in fs), [(i + 1, f[4]) for i, f in enumerate(fs) if f[4]])
    check(f"{name}: Dezimalkomma (keine Punktzahlen)", not punktzahlen(fs), punktzahlen(fs)[:5])
    bildfolien = [f for f in fs if f[0] in ("Bild groß", "Bild und Text")]
    leer = [f[1][:1] for f in fs[1:] if f[0] != "Abschnitt" and not (f[2] or f[3]) and sum(len(x) for x in f[1][1:]) < 60]
    check(f"{name}: keine leeren Folien (Bild, Tabelle oder Text)", not leer, leer)
    roh = [x for f in fs for x in f[1] if re.search(r"\d(\.\d+)?e[+-]\d|σ_vM|p_max", x)]
    check(f"{name}: keine Rechnerschreibweise („e-07“, „σ_vM“, „p_max“)", not roh, roh[:3])
    check(f"{name}: jede Bildfolie hat ein Bild", bildfolien and all(f[2] == 1 for f in bildfolien), [f[2] for f in bildfolien])


def teil_bc(work, behalten):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from src.fem_api import Projekt
    from src.postprocessing import bericht as B
    from src.fenster import bericht_pptx_ui as GUI
    from test_bericht import ansicht

    # ---------------------------------------------------------------- Kragbalken, ein Lastfall
    p = Projekt(os.path.join(CASES, "T02_Kragbalken_KraftVektor.json"))
    e = p.loese(aufloesung=48)
    w = p._w
    u_max, vm_max = e.maximum(U)[0], e.maximum(VM)[0]
    vorher = ansicht(w)
    ziel = os.path.join(work, "kragbalken.pptx")
    r = P.erstelle(w, ziel)
    nachher = ansicht(w)
    fs = folien(ziel)
    soll = ["Titel", "Bild und Text", "Bild und Text", "Bild groß", "Bild groß", "Bild mit Nahaufnahmen",
            "Bild mit Nahaufnahmen", "Tabelle", "Bild groß", "Bewertung", "Tabelle", "Text"]
    check("Kragbalken: Gliederung wie der PDF-Bericht (Modell, Lasten + hervorgehoben, Verschiebung, Von-Mises, Sicherheit, "
          "Lagerreaktionen als Tabelle und Bild, Bewertung, Hinweise, Verlässlichkeit)",
          [f[0] for f in fs] == soll and r["folien"] == len(soll), titel(fs))
    pruefe_folien("Kragbalken", fs)
    eine = lambda anfang: (finde(fs, anfang) or [("", ["fehlt"], 0, 0, [])])[0]
    kritisch = B._hotspots(w)
    vm = eine("Von-Mises-Spannung")
    check("Kragbalken: Von-Mises-Folie mit Übersicht und je kritischer Stelle (wie im PDF-Bericht) einer Nahaufnahme mit Wert",
          vm[2] == 1 + len(kritisch) and len(kritisch) >= 1
          and all(any(x.startswith(f"Stelle {h['nr']}: {B._z(h['vm'], 'S')} MPa") for x in vm[1]) for h in kritisch),
          f"{len(kritisch)} Stellen, {vm[1][1:3]}")
    check("Kragbalken: größte Verschiebung wie im Ergebnis", eine("Verschiebung")[1][0] == f"Verschiebung: max. {B._z(u_max, 'L')} mm",
          f"{eine('Verschiebung')[1][0]} / {u_max}")
    check("Kragbalken: größte Von-Mises-Spannung wie im Ergebnis", vm[1][0] == f"Von-Mises-Spannung: max. {B._z(vm_max, 'S')} MPa", vm[1][0])
    check("Kragbalken: Maxima mit Ort in der Bildunterschrift", all("Ort (" in "\n".join(eine(a)[1]) for a in ("Verschiebung", "Von-Mises")),
          eine("Verschiebung")[1])
    sf = min(z["sf"] for z in w._safety_summary if z.get("re"))
    stellen = B._hotspots(w, feld=B.SAFETY_NAME)
    check("Kragbalken: Sicherheitsfolie mit Nahaufnahmen der kritischsten Stellen (S je Stelle)",
          eine("Sicherheit")[0] == "Bild mit Nahaufnahmen" and eine("Sicherheit")[2] >= 2
          and any(x.startswith("Stelle 1: S = ") for x in eine("Sicherheit")[1]), f"{len(stellen)} {eine('Sicherheit')}")
    check("Kragbalken: Sicherheitsbild mit der kleinsten Sicherheit", eine("Sicherheit")[2] >= 2
          and eine("Sicherheit")[1][0] == f"Sicherheit gegen Fließen: kleinste {B.fmt_zahl(sf, 3)}", eine("Sicherheit")[1])
    fz = w.computed_results["support_reactions"][0]["force"][2]
    lager = eine("Lagerreaktionen")
    check("Kragbalken: Lagerreaktionen als Tabelle mit Wert des Ergebnisses und Kräftebilanz",
          lager[3] == 1 and B.kurz_zahl(fz) in lager[1] and any("Kräftebilanz: aufgebracht" in x for x in lager[1]),
          f"{fz} {lager[1]}")
    alles = "\n".join(x for f in fs for x in f[1])
    check("Titelfolie: Programmversion, Modus Rapid und Einheiten", B.programmversion() in "\n".join(fs[0][1])
          and "Rapid" in "\n".join(fs[0][1]) and "Einheiten: Länge mm" in "\n".join(fs[0][1]), fs[0][1])
    check("Modellfolie: Werkstoff und Netz", "Netz:" in "\n".join(fs[1][1]) and "Voxel" in "\n".join(fs[1][1]), fs[1][1])
    check("Lastenfolie: Lager und Last aufgeführt", "Lager" in "\n".join(fs[2][1]) and "Last" in "\n".join(fs[2][1]), fs[2][1])
    bew = "\n".join(eine("Bewertung")[1])
    check("Bewertung: Ampel, kleinste Sicherheit wie im Programm und Formel",
          any(x.startswith(("Grün", "Gelb", "Rot")) for x in eine("Bewertung")[1]) and (B.fmt_zahl(sf, 3) in bew or sf >= 10)
          and "Sicherheit S = Festigkeit / größte Spannung" in bew, eine("Bewertung")[1])
    from src import haftung
    verl = "\n".join(eine("Verlässlichkeit")[1])
    check("Verlässlichkeit: Rechnung, Konvergenzstudie, Grenzen, Validierungsstand, Formeln, voller Haftungsausschluss",
          all(x in verl for x in ("Rechnung: konvergiert", "Konvergenzstudie:", "Grenzen des Verfahrens:", "alidier", "Formeln: σvM"))
          and all(a in verl for a in haftung.text()["absaetze"]), verl[:300])
    hinweise = [h["title"] for h in B.alle_hinweise(B.sammle(w))]
    tab = "\n".join(eine("Hinweise")[1])
    check("Hinweise: jeder Hinweis des PDF-Berichts steht in der Tabelle", hinweise and all(P.komma(h) in tab for h in hinweise), hinweise)
    check("wenig Text: höchstens 600 Zeichen je Textfeld (außer der Folie Verlässlichkeit), Grenzen nur einmal",
          max(len(x) for f in fs for x in f[1] if f[0] != "Text") <= 600 and alles.count("Grenzen des Verfahrens") == 1)
    check("Fenster nach dem Erstellen unverändert", vorher == nachher, [k for k in vorher if vorher[k] != nachher[k]])
    check("Dauer und Bildzahl gemeldet", r["bilder"] >= 5 and r["dauer_s"] > 0 and r["meldung"] is None, f"{r['bilder']} Bilder, {r['dauer_s']:.1f} s")
    if behalten:
        shutil.copy(ziel, os.path.join(behalten, "Kragbalken_Rapid.pptx"))

    # ---------------------------------------------------------------- Knopf, Einstellung, veraltet
    ini = QSettings(os.path.join(work, "einstellungen.ini"), QSettings.IniFormat)
    w._recent_settings = lambda: ini
    meld = []
    orig = (QFileDialog.getSaveFileName, QFileDialog.getOpenFileName, QMessageBox.warning, QMessageBox.information, QMessageBox.critical)
    try:
        for art in ("warning", "information", "critical"):
            setattr(QMessageBox, art, staticmethod(lambda *a, _n=art, **k: meld.append((_n, str(a[2])))))
        ziel = os.path.join(work, "knopf.pptx")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel, ""))
        check("Knopf „Bericht (PowerPoint)“ vorhanden, Menüeintrag „PowerPoint-Vorlage …“",
              "PowerPoint" in w.pptx_btn.text() and any("PowerPoint-Vorlage" in a.text() for a in w.settings_menu.actions()))
        w.pptx_btn.click()
        check("Knopf: Datei erstellt, Statuszeile, keine Meldung", os.path.isfile(ziel) and "PowerPoint gespeichert" in w.statusBar().currentMessage()
              and not meld, f"{w.statusBar().currentMessage()} {meld}")

        dlg = GUI.VorlageDialog(w)
        schlecht = abwandeln(os.path.join(work, "schlecht.pptx"), ohne_layout="Abschnitt")
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (schlecht, ""))
        dlg.waehlen()
        check("Vorlagenwahl: unbrauchbare Vorlage wird nicht übernommen, Meldung nennt das Layout",
              GUI.eigene_vorlage(w) == "" and meld and "Layout „Abschnitt“" in meld[-1][1] and "nicht übernommen" in meld[-1][1], meld[-1:])
        gut = abwandeln(os.path.join(work, "firma.pptx"), farbe="22AA55")
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (gut, ""))
        meld.clear()
        dlg.waehlen()
        check("Vorlagenwahl: brauchbare Vorlage gespeichert und angezeigt", GUI.eigene_vorlage(w) == gut and "firma.pptx" in dlg.aktuell.text() and not meld)
        os.remove(ziel)
        w.pptx_btn.click()
        check("Knopf mit eigener Vorlage: deren Farbe", os.path.isfile(ziel) and akzent(ziel) == "22AA55" and not meld, meld)
        os.remove(gut)
        os.remove(ziel)
        w.pptx_btn.click()
        check("eigene Vorlage inzwischen gelöscht: Datei mit mitgelieferter Vorlage + Meldung",
              os.path.isfile(ziel) and akzent(ziel) == "0078D4" and meld and "nicht gefunden" in meld[-1][1], meld[-1:])
        dlg.standard()
        check("„Mitgelieferte verwenden“ löscht die Einstellung", GUI.eigene_vorlage(w) == "" and not dlg.b_standard.isEnabled())

        w._set_results_stale(True, "Test")
        os.remove(ziel)
        meld.clear()
        w.pptx_btn.click()
        check("veraltetes Ergebnis: Warnung, keine Datei", not os.path.exists(ziel) and meld and "veraltet" in meld[-1][1], meld[-1:])
        w._set_results_stale(False)
    finally:
        (QFileDialog.getSaveFileName, QFileDialog.getOpenFileName, QMessageBox.warning, QMessageBox.information,
         QMessageBox.critical) = orig

    # ---------------------------------------------------------------- zwei Lastfälle
    last = [b for b in w.bcs if b.get("type") in ("support", "temperature") + w.LOAD_TYPES]
    # Zahl in der Lastfall-Tabelle = Wert der Hauptkomponente der Vektor-Last (mit Vorzeichen): -800 N bzw. -400 N in z
    w.set_load_case_table([[1.0, 1.0] if b["type"] == "support" else [-800.0, -400.0] for b in last])
    p.loese(aufloesung=48)
    idx = w.load_case_combo.currentIndex()
    ziel = os.path.join(work, "zwei.pptx")
    P.erstelle(w, ziel)
    fs = folien(ziel)
    je = ["Abschnitt", "Bild und Text", "Bild groß", "Bild groß", "Bild mit Nahaufnahmen", "Bild mit Nahaufnahmen", "Tabelle", "Bild groß",
          "Bewertung"]
    soll = ["Titel", "Bild und Text"] + 2 * je + ["Tabelle", "Text"]
    check("zwei Lastfälle: je Lastfall Abschnitt, Lasten, Ergebnisse, Bewertung", [f[0] for f in fs] == soll, [f[0] for f in fs])
    pruefe_folien("zwei Lastfälle", fs)
    um = [float(re.search(r"max\. ([\d,]+)", f[1][0]).group(1).replace(",", ".")) for f in finde(fs, "Verschiebung")]
    check("zwei Lastfälle: halbe Last → halbe Verschiebung", len(um) == 2 and abs(um[1] / um[0] - 0.5) < 0.005, um)
    check("zwei Lastfälle: Auswahl im Fenster unverändert", w.load_case_combo.currentIndex() == idx)
    lasten = ["\n".join(f[1][1:]) for f in finde(fs, "Lasten und Lager") if "hervorgehoben" not in f[1][0]]
    check("zwei Lastfälle: Lastenfolie nennt den Wert des Lastfalls (-800 N bzw. -400 N), nicht den Grundwert (-1000 N)",
          len(lasten) == 2 and "[0; 0; -800] N" in lasten[0] and "[0; 0; -400] N" in lasten[1] and not any("1000" in x for x in lasten), lasten)
    check("Vektoren eindeutig lesbar („;“ zwischen den Komponenten, Dezimalkomma, kein „-0“)",
          P.lesbar("Vektor [-0.0, 2.5, -1000.0] N") == "Vektor [0; 2,5; -1000] N" and P.lesbar("[-0.5] N") == "[-0,5] N",
          P.lesbar("Vektor [-0.0, 2.5, -1000.0] N"))
    p.schliessen()

    # ---------------------------------------------------------------- Kontakt
    p = Projekt(os.path.join(CASES, "K3_Kontakt_Bloecke_Druck.json"))
    p.loese(aufloesung=32)
    ziel = os.path.join(work, "kontakt.pptx")
    P.erstelle(p._w, ziel)
    fs = folien(ziel)
    pruefe_folien("Kontakt", fs)
    check("Kontakt: Druckbild und Tabelle der Kontaktkräfte",
          len(finde(fs, "Kontaktdruck: max.")) == 1 and finde(fs, "Kontaktdruck: max.")[0][2] >= 2 and len(finde(fs, "Kontaktkräfte")) == 1,
          titel(fs))
    kd = (finde(fs, "Kontaktdruck: max.") or [("", [], 0)])[0]
    check("Kontakt: Druckfolie mit Rahmen-Übersicht und je Druckspitze einer Nahaufnahme mit Wert",
          kd[0] == "Bild mit Nahaufnahmen" and kd[2] == 1 + sum(x.startswith("Stelle ") for x in kd[1]), kd)
    check("Kontakt: Modellfolie nennt die Kontakte", "Kontakte:" in "\n".join(finde(fs, "Modell")[0][1]), finde(fs, "Modell")[0][1])
    res = p._w.computed_results["contact"]["summary"][0]["resultant_force"]
    zellen = finde(fs, "Kontaktkräfte")[0][1]
    check("Kontakt: Tabelle mit der resultierenden Kontaktkraft des Programms",
          any(x.startswith("Resultierende") for x in zellen) and B._z(res, "F") in zellen, f"{zellen} / {res}")
    if behalten:
        shutil.copy(ziel, os.path.join(behalten, "Kontakt_Rapid.pptx"))
    p.schliessen()

    # ---------------------------------------------------------------- Materialstudie
    p = Projekt(os.path.join(CASES, "T02_Kragbalken_KraftVektor.json"))
    w = p._w
    w.materialstudie_anlegen(1, 0, [w.werkstoff_aus_liste("Aluminium (Standard)")])
    p.loese(aufloesung=48)
    ziel = os.path.join(work, "studie.pptx")
    P.erstelle(w, ziel)
    fs = folien(ziel)
    pruefe_folien("Materialstudie", fs)
    ms = finde(fs, "Materialstudie")
    check("Materialstudie: Vergleichstabelle mit beiden Werkstoffen direkt nach dem Modell (wie im PDF-Bericht)",
          len(ms) == 1 and fs[2] == ms[0] and any("Aluminium" in x for x in ms[0][1]) and any("S235" in x for x in ms[0][1]),
          ms[0][1] if ms else titel(fs))
    p.schliessen()

    # ------------------------------ Exact: gespeichertes Ergebnis des Schnapphakens (ohne ccx); Wärme: Kühlkörper in Rapid
    # (dessen gespeichertes Exact-Ergebnis gilt beim Öffnen als veraltet – Luftkühlung „Standard“ kam später dazu)
    for name, modus in (("schnapphaken", "Exact"), ("kuehlkoerper", "Rapid")):
        ordner = os.path.join(work, name)
        shutil.copytree(os.path.join(ROOT, "beispiele", name), ordner)
        p = Projekt(next(os.path.join(ordner, f) for f in os.listdir(ordner) if f.endswith(".json") and f != "beispiel.json"))
        if modus == "Exact":
            p._w.set_modus("praezise")
        else:
            p.loese()
        w = p._w
        ziel = os.path.join(work, name + ".pptx")
        P.erstelle(w, ziel)
        fs = folien(ziel)
        pruefe_folien(f"{modus} {name}", fs)
        check(f"{modus} {name}: Titelfolie nennt den Modus, Modellfolie die Netzart",
              modus in "\n".join(fs[0][1]) and ("Tetraeder" if modus == "Exact" else "Voxel") in "\n".join(finde(fs, "Modell")[0][1]),
              fs[0][1])
        if name == "schnapphaken":
            t = titel(fs)
            zellen = finde(fs, "Kontaktkräfte")[0][1]
            drucke = [z.get("max_pressure") for z in (w._praezise_felder().get("contact_summary") or []) if z]
            bestimmt = bool(drucke) and all(v is not None and v > 0 for v in drucke)
            soll_titel = f"Kontaktdruck: max. {B._z(max(drucke), 'S')} MPa" if bestimmt else "Kontaktdruck"
            check("Exact schnapphaken: Höchstdruck wie im Ergebnis (bzw. „nicht bestimmt“), nie „max. 0 MPa“",
                  soll_titel in t and (bestimmt or "nicht bestimmt" in zellen) and not any(x.startswith("Kontaktdruck: max. 0 ") for x in t),
                  f"{drucke} {t} {zellen}")
            ohne = P.kontaktwerte({"daten": {"kontaktkraefte": [{"index": 0, "normal_force": 3.0, "max_pressure": 0.0}]}})[0]
            check("Druckfeld 0 bei Normalkraft > 0 gilt als „nicht bestimmt“", ohne["pmax"] is None, ohne)
            druckfolie = "\n".join((finde(fs, "Kontaktdruck") or [("", [""])])[0][1])
            check("Exact schnapphaken: Unterschied zwischen Höchstwert und Farbskala erklärt (bzw. „nicht bestimmt“)",
                  "Einzelwert" in druckfolie if bestimmt else "nicht bestimmt" in druckfolie, druckfolie)
            hervor = "\n".join((finde(fs, "Lasten und Lager – hervorgehoben") or [("", [""])])[0][1])
            check("Exact schnapphaken: Bildunterschrift nennt das Lager mit dem Namen des Anwenders",
                  "Lager (Wurzel des Hakens)" in hervor and "Vektor" not in hervor, hervor)
            for anfang in ("Sicherheit gegen", "Kontaktdruck"):
                f_ = (finde(fs, anfang) or [("", [], 0)])[0]
                check(f"Exact schnapphaken: {anfang} … mit Nahaufnahmen", f_[0] == "Bild mit Nahaufnahmen" and f_[2] >= 2, f_[:3])
            ex = finde(fs, "Exact-Rechnung")
            check("Exact schnapphaken: Folie „Exact-Rechnung“ mit Lastschritten und Kontaktzustand",
                  len(ex) == 1 and "Inkremente" in "\n".join(ex[0][1]) and "Knoten geschlossen / haftend / gleitend" in "\n".join(ex[0][1]),
                  ex[0][1] if ex else t)
            k = w.praezise_ergebnis
            from src.postprocessing import praezise_auswertung as PA
            fr = PA.bericht_daten(k, w._praezise_lf)["kontakte"][0]["kraft_resultierende"]
            check("Exact schnapphaken: resultierende Kontaktkraft wie im Ergebnis", B._z(fr, "F") in zellen, f"{fr} {zellen}")
        else:
            check("Rapid kuehlkoerper: Wärmebilanz als Tabelle mit Summen",
                  bool(finde(fs, "Wärmebilanz")) and "Summe zugeführt" in finde(fs, "Wärmebilanz")[0][1], titel(fs))
            check("Rapid kuehlkoerper: Temperaturfolie mit Bereich", any(x.startswith("Temperatur: ") and "°C" in x for x in titel(fs)),
                  titel(fs))
        if behalten:
            shutil.copy(ziel, os.path.join(behalten, f"{name.capitalize()}_{modus}.pptx"))
        p.schliessen()


def teil_n195(work, behalten):
    """N195: Teilergebnis bzw. nicht konvergiert steht fett auf Titel- und Ergebnisfolien. Ohne Rechnung (gespeichertes
    Exact-Ergebnis des Schnapphakens); das Kennzeichen selbst wird in den Berichtsdaten nachgestellt."""
    from pptx import Presentation
    from src.fem_api import Projekt
    ordner = os.path.join(work, "n195")
    shutil.copytree(os.path.join(ROOT, "beispiele", "schnapphaken"), ordner)
    p = Projekt(os.path.join(ordner, "Schnapphaken.json"))
    p._w.set_modus("praezise")
    faelle = P.sammle_faelle(p._w, os.path.join(work, "n195_bilder"))

    def fett(f):
        return [r.text for s in f.shapes if s.has_text_frame for a in s.text_frame.paragraphs for r in a.runs if r.font.bold]

    def marken(art):
        ziel = os.path.join(work, "teil.pptx")
        P.schreibe(P.folien_plan(faelle), ziel)
        alle = list(Presentation(ziel).slides)
        return ziel, alle, [i for i, f in enumerate(alle) if f"{art} · " in fett(f)]

    ohne_marke = ("Modell", "Materialstudie", "Lasten und Lager", "Hinweise", "Konvergenzstudie", "Verlässlichkeit")

    def ergebnisfolien(alle):
        texte = [next((s.text_frame.text for s in f.shapes if s.has_text_frame), "") for f in alle]
        return [i for i, x in enumerate(texte) if i > 0 and not x.split(" · ")[-1].startswith(ohne_marke)]

    _ziel, alle, wo = marken("TEILERGEBNIS")
    check("ohne Teilergebnis: keine Marke auf den Folien", not wo and not any("TEILERGEBNIS" in t for f in alle for t in fett(f)))
    d = faelle[0]["daten"]
    for art, teil in (("TEILERGEBNIS", True), ("NICHT KONVERGIERT", False)):
        d["teilergebnis"], d["rechnung"]["konvergiert"] = teil, False
        ziel, alle, wo = marken(art)
        check(f"{art}: fett auf der Titelfolie", any(t.startswith(art) for t in fett(alle[0])), fett(alle[0]))
        soll = ergebnisfolien(alle)
        check(f"{art}: fett vor dem Titel jeder Ergebnis- und Bewertungsfolie, nicht auf Modell, Lasten, Hinweisen, Verlässlichkeit",
              wo == soll and len(wo) >= 6, f"markiert {[i + 1 for i in wo]}, Ergebnisfolien {[i + 1 for i in soll]} von {len(alle)}")
        if behalten and teil:
            shutil.copy(ziel, os.path.join(behalten, "Teilergebnis_nachgestellt.pptx"))
    p.schliessen()


def main():
    behalten = sys.argv[sys.argv.index("--behalten") + 1] if "--behalten" in sys.argv else None
    if behalten:
        os.makedirs(behalten, exist_ok=True)
    work = tempfile.mkdtemp(prefix="pp1_test_")
    try:
        nur = sys.argv[sys.argv.index("--nur") + 1] if "--nur" in sys.argv else None
        teil_a(work)
        if nur in (None, "N195"):
            teil_n195(work, behalten)
        if nur is None:
            teil_bc(work, behalten)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"{n_ok}/{n_alle} Prüfungen bestanden")
    print("ALLE TESTS OK" if ok else "FEHLER")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
