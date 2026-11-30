"""Bericht als PowerPoint (PP1, Doku 49 § „PowerPoint“) – zusätzlich zum PDF-Bericht.

Daten und Bilder kommen unverändert aus dem PDF-Bericht (`postprocessing/bericht.py`: `sammle`, `bilder`); hier entstehen
nur die Folien. Drei Schritte:
  1. `sammle_faelle`  – je Lastfall Berichtsdaten und Bilder (braucht das Hauptfenster mit Ergebnis),
  2. `folien_plan`    – daraus die Folienliste (reine Daten, ohne PowerPoint),
  3. `schreibe`       – Folienliste in eine Vorlage füllen (python-pptx).
Die Vorlage wird allein über Layout- und Platzhalternamen angesprochen (`LAYOUTS`); so funktionieren eigene Vorlagen mit
denselben Namen. Farben kommen aus dem Design der Vorlage (nur die Ampel hat feste Farben).

python-pptx wird erst bei Bedarf geladen, damit das Programm auch ohne diesen Baustein startet."""
import contextlib
import io
import os
import re
import tempfile
import time
import zipfile

from src import haftung, units as UN
from src.zahlformat import komma

_WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VORLAGEN_ORDNER = os.path.join(_WURZEL, "vorlagen")
VORLAGE_STANDARD = os.path.join(VORLAGEN_ORDNER, "TensorV_Bericht.pptx")

# Layoutname → benötigte Platzhalternamen (Vergleich ohne Groß-/Kleinschreibung, „ß“ = „ss“)
LAYOUTS = {
    "Titel": ("Titel", "Untertitel", "Angaben"),
    "Abschnitt": ("Titel", "Untertitel"),
    "Bild groß": ("Titel", "Bild", "Unterschrift"),
    "Bild und Text": ("Titel", "Bild", "Text"),
    "Tabelle": ("Titel", "Tabelle", "Unterschrift"),
    "Bewertung": ("Titel", "Ampel", "Text", "Tabelle"),
    "Bild mit Nahaufnahmen": ("Titel", "Bild", "Nahaufnahmen", "Unterschrift"),
    "Text": ("Titel", "Text", "Unterschrift"),
}
_FELD = {"titel": "Titel", "untertitel": "Untertitel", "angaben": "Angaben", "bild": "Bild", "unterschrift": "Unterschrift",
         "text": "Text", "tabelle": "Tabelle", "ampel": "Ampel", "nahaufnahmen": "Nahaufnahmen"}

AMPEL_FARBEN = {"gruen": ("2E7D32", "FFFFFF"), "gelb": ("F9A825", "000000"), "rot": ("C62828", "FFFFFF"),
                "grau": ("8A949E", "FFFFFF")}
_AMPEL_TEXT = {"gruen": "Grün", "gelb": "Gelb", "rot": "Rot"}
_AMPEL_SATZ = {"gruen": "Ausreichende Sicherheit (S ≥ 1,5).",
               "gelb": "Geringe Reserve (Sicherheit zwischen 1 und 1,5).",
               "rot": "Festigkeit überschritten (Sicherheit unter 1)."}
_TYP = {"support": "Lager", "force": "Last", "displacement": "Verschiebung", "temperature": "Temperaturänderung",
        "thermal": "Wärme"}
KONTAKTDRUCK = "Kontaktdruck (MPa)"

ZEILEN_TABELLE = 9          # Datenzeilen je Tabellenfolie
ZEILEN_TEXT = 7             # Zeilen im Textfeld neben einem Bild
ZEILEN_BEWERTUNG = 6
BILDGROESSE = (2000, 1100)


class VorlageFehler(RuntimeError):
    """Die Vorlage fehlt oder ist unbrauchbar (Meldung im Klartext)."""


class PptxFehlt(RuntimeError):
    """python-pptx ist nicht installiert."""


def _pptx():
    try:
        import pptx
        return pptx
    except ImportError as e:
        raise PptxFehlt("Für den Bericht als PowerPoint fehlt der Baustein „python-pptx“.\n"
                        "Bitte einmal nachinstallieren: venv\\Scripts\\python.exe -m pip install -r requirements.txt") from e


# ----------------------------------------------------------------------------------------------- Vorlage
def _norm(name):
    return " ".join(str(name or "").split()).casefold()


def oeffne_vorlage(pfad):
    """`Presentation` aus .pptx oder .potx (Vorlagendatei: Inhaltstyp wird im Speicher auf Präsentation gestellt)."""
    _pptx()
    from pptx import Presentation
    if not os.path.isfile(pfad):
        raise VorlageFehler(f"Die Vorlage wurde nicht gefunden: {pfad}")
    try:
        if os.path.splitext(pfad)[1].lower() == ".potx":
            puffer = io.BytesIO()
            with zipfile.ZipFile(pfad) as ein, zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as aus:
                for info in ein.infolist():
                    daten = ein.read(info.filename)
                    if info.filename == "[Content_Types].xml":
                        daten = daten.replace(b"presentationml.template.main+xml", b"presentationml.presentation.main+xml")
                    aus.writestr(info, daten)
            puffer.seek(0)
            return Presentation(puffer)
        return Presentation(pfad)
    except Exception as e:                                       # noqa: BLE001 – jede Ursache heißt: nicht lesbar
        raise VorlageFehler(f"Die Vorlage lässt sich nicht lesen (keine PowerPoint-Datei?): {pfad}") from e


def _layouts(prs):
    """{normierter Layoutname: (Layout, {normierter Platzhaltername: idx})} über alle Folienmaster."""
    out = {}
    for master in prs.slide_masters:
        for layout in master.slide_layouts:
            out.setdefault(_norm(layout.name), (layout, {_norm(p.name): p.placeholder_format.idx for p in layout.placeholders}))
    return out


def fehlendes(prs):
    """Was der Vorlage fehlt, als Klartextzeilen (leer = brauchbar)."""
    da = _layouts(prs)
    out = []
    for name, platzhalter in LAYOUTS.items():
        eintrag = da.get(_norm(name))
        if eintrag is None:
            out.append(f"Layout „{name}“")
            continue
        out += [f"Platzhalter „{p}“ im Layout „{name}“" for p in platzhalter if _norm(p) not in eintrag[1]]
    return out


def pruefe_vorlage(pfad):
    """Wie `fehlendes`, für eine Datei; nicht lesbar → VorlageFehler."""
    return fehlendes(oeffne_vorlage(pfad))


def waehle_vorlage(eigene=None):
    """(Pfad der zu verwendenden Vorlage, Meldung oder None): die eigene Vorlage, wenn sie vollständig ist, sonst die
    mitgelieferte mit einer verständlichen Begründung."""
    if not eigene:
        return VORLAGE_STANDARD, None
    ersatz = "\n\nEs wurde die mitgelieferte Vorlage verwendet."
    if not os.path.isfile(eigene):
        return VORLAGE_STANDARD, f"Die eigene PowerPoint-Vorlage wurde nicht gefunden:\n{eigene}{ersatz}"
    try:
        fehlt = pruefe_vorlage(eigene)
    except VorlageFehler as e:
        return VORLAGE_STANDARD, f"{e}{ersatz}"
    if fehlt:
        return VORLAGE_STANDARD, ("In der eigenen PowerPoint-Vorlage fehlt:\n" + "\n".join(f"• {f}" for f in fehlt)
                                  + "\n\nDie Namen stehen in vorlagen\\LIESMICH.md." + ersatz)
    return eigene, None


def _ohne_folien(prs):
    """Beispielfolien einer eigenen Vorlage entfernen (samt Abschnittsliste, die auf sie verweist)."""
    liste = prs.slides._sldIdLst
    for eintrag in list(liste):
        prs.part.drop_rel(eintrag.rId)
        liste.remove(eintrag)
    for el in list(prs.part._element.iter()):
        if isinstance(el.tag, str) and el.tag.rsplit("}", 1)[-1] in ("sectionLst", "custShowLst"):
            eltern = el.getparent()
            if eltern.tag.rsplit("}", 1)[-1] == "ext":
                el, eltern = eltern, eltern.getparent()
            eltern.remove(el)


# ----------------------------------------------------------------------------------------------- Schreiben
def _setze_text(form, text, groesse=None):
    from pptx.util import Pt
    zeilen = text if isinstance(text, (list, tuple)) else str(text).split("\n")
    tf = form.text_frame
    tf.text = "\n".join(str(z) for z in zeilen)
    tf.word_wrap = True
    if groesse:
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(groesse)


def _fett_rot(lauf, text):
    from pptx.dml.color import RGBColor
    lauf.text = text
    lauf.font.bold = True
    lauf.font.color.rgb = RGBColor.from_string(AMPEL_FARBEN["rot"][0])


def _markiere_titel(form, marke):
    """N195: Teilergebnis fett und rot vor den Folientitel setzen (kleinere Schrift, damit die Zeile passt)."""
    from pptx.util import Pt
    absatz = form.text_frame.paragraphs[0]
    rest = "".join(r.text for r in absatz.runs)
    absatz.text = ""
    _fett_rot(absatz.add_run(), f"{marke} · ")
    absatz.add_run().text = rest
    for r in absatz.runs:
        r.font.size = Pt(22)
        r.font.bold = True


def _warnzeile(form, text):
    """N195: eigene fette, rote Zeile unter dem Untertitel der Titelfolie."""
    _fett_rot(form.text_frame.add_paragraph().add_run(), text)


def _setze_bild(form, pfad):
    """Bild unverzerrt und unbeschnitten in die Fläche des Platzhalters einpassen."""
    links, oben, breite, hoehe = form.left, form.top, form.width, form.height
    bild = form.insert_picture(pfad)
    bild.crop_left = bild.crop_right = bild.crop_top = bild.crop_bottom = 0
    bx, by = bild.image.size
    f = min(breite / bx, hoehe / by)
    w, h = int(bx * f), int(by * f)
    bild.left, bild.top, bild.width, bild.height = int(links + (breite - w) / 2), int(oben + (hoehe - h) / 2), w, h


def _setze_tabelle(form, tab):
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt
    kopf, zeilen = tab["kopf"], tab["zeilen"]
    breite = form.width
    rahmen = form.insert_table(len(zeilen) + 1, len(kopf))
    t = rahmen.table
    anteile = tab.get("breiten") or [1] * len(kopf)
    for i, a in enumerate(anteile):
        t.columns[i].width = int(breite * a / sum(anteile))
    rechts = set(tab.get("rechts") or ())
    groesse = tab.get("schrift", 14)
    for z, werte in enumerate([kopf] + zeilen):
        for s, wert in enumerate(werte):
            zelle = t.cell(z, s)
            zelle.text = str(wert)
            for p in zelle.text_frame.paragraphs:
                p.alignment = PP_ALIGN.RIGHT if s in rechts else PP_ALIGN.LEFT
                for r in p.runs:
                    r.font.size = Pt(groesse)


def _setze_ampel(form, ampel):
    from pptx.dml.color import RGBColor
    stufe, text = ampel
    grund, schrift = AMPEL_FARBEN[stufe]
    form.fill.solid()
    form.fill.fore_color.rgb = RGBColor.from_string(grund)
    _setze_text(form, text)
    for p in form.text_frame.paragraphs:
        for r in p.runs:
            r.font.color.rgb = RGBColor.from_string(schrift)


def _setze_nahaufnahmen(slide, bereich, bilder):
    """Nahaufnahmen [(Bildpfad, Beschriftung)] in die Fläche `bereich` (links, oben, Breite, Höhe) legen: so viele Spalten,
    dass die Bilder möglichst groß werden; unter jedem seine Beschriftung. Der Platzhalter selbst wird nicht gefüllt, er
    gibt nur die Fläche vor (in eigenen Vorlagen verschiebbar)."""
    from PIL import Image
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Mm, Pt
    links, oben, breite, hoehe = bereich
    with Image.open(bilder[0][0]) as im:
        aspekt = im.width / im.height
    zeile, luecke = int(Mm(7)), int(Mm(2))
    n = len(bilder)

    def breite_bei(spalten):
        zeilen = (n + spalten - 1) // spalten
        return min((breite - (spalten - 1) * luecke) / spalten, ((hoehe - (zeilen - 1) * luecke) / zeilen - zeile) * aspekt)

    spalten = max(range(1, n + 1), key=breite_bei)
    zeilen = (n + spalten - 1) // spalten
    w = int(breite_bei(spalten))
    h = int(w / aspekt)
    x0 = int(links + (breite - spalten * w - (spalten - 1) * luecke) / 2)
    y0 = int(oben + (hoehe - zeilen * (h + zeile) - (zeilen - 1) * luecke) / 2)
    for i, (pfad, text) in enumerate(bilder):
        x, y = x0 + (i % spalten) * (w + luecke), y0 + (i // spalten) * (h + zeile + luecke)
        bild = slide.shapes.add_picture(pfad, x, y, w, h)
        bild.line.color.theme_color = 5                          # Akzent 1 der Vorlage als feiner Rahmen
        bild.line.width = Pt(0.75)
        feld = slide.shapes.add_textbox(x, y + h, w, zeile)
        tf = feld.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.text = text
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        tf.paragraphs[0].runs[0].font.size = Pt(11)


def schreibe(plan, pfad, vorlage=VORLAGE_STANDARD, titel="Bericht"):
    """Folienliste `plan` in `vorlage` füllen und nach `pfad` speichern. Nicht gefüllte Platzhalter werden entfernt."""
    prs = oeffne_vorlage(vorlage)
    fehlt = fehlendes(prs)
    if fehlt:
        raise VorlageFehler("In der Vorlage fehlt: " + ", ".join(fehlt))
    _ohne_folien(prs)
    layouts = _layouts(prs)
    for folie in plan:
        layout, idx = layouts[_norm(folie["layout"])]
        slide = prs.slides.add_slide(layout)
        formen = {p.placeholder_format.idx: p for p in slide.placeholders}
        gefuellt = set()
        for feld, name in _FELD.items():
            wert = folie.get(feld)
            if wert in (None, "", [], ()) or _norm(name) not in idx or name not in LAYOUTS[folie["layout"]]:
                continue
            i = idx[_norm(name)]
            form = formen[i]
            if feld == "nahaufnahmen":                           # Platzhalter gibt nur die Fläche vor und wird entfernt
                _setze_nahaufnahmen(slide, (form.left, form.top, form.width, form.height), wert)
                continue
            if feld == "bild":
                _setze_bild(form, wert)
            elif feld == "tabelle":
                _setze_tabelle(form, wert)
            elif feld == "ampel":
                _setze_ampel(form, wert)
            else:
                _setze_text(form, wert, folie.get("schrift_" + feld))
            if feld == "titel" and folie.get("marke"):
                _markiere_titel(form, folie["marke"])
            elif feld == "untertitel" and folie.get("warnung"):
                _warnzeile(form, folie["warnung"])
            gefuellt.add(i)
        for i, form in formen.items():
            if i not in gefuellt:
                form._element.getparent().remove(form._element)
    k = prs.core_properties
    k.title, k.author, k.last_modified_by, k.subject, k.comments = titel, "TensorV", "TensorV", "", ""
    import datetime
    jetzt = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
    k.created = k.modified = jetzt
    try:
        prs.save(pfad)
    except PermissionError as e:
        raise VorlageFehler(f"Die Datei lässt sich nicht schreiben (ist sie noch in PowerPoint geöffnet?): {pfad}") from e
    return len(plan)


# ----------------------------------------------------------------------------------------------- Folienplan
def _wert(x, art):
    from src.postprocessing import bericht as B
    return f"{B._z(x, art)} {UN.einheit(art)}"


def _teile(liste, n):
    return [liste[i:i + n] for i in range(0, len(liste), n)] or [[]]


def _tabellenfolien(titel, kopf, zeilen, rechts=(), breiten=None, unterschrift=None, schrift=14, je=ZEILEN_TABELLE):
    bloecke = _teile(zeilen, je)
    return [{"layout": "Tabelle", "titel": titel + (f" ({i + 1}/{len(bloecke)})" if len(bloecke) > 1 else ""),
             "tabelle": {"kopf": list(kopf), "zeilen": [list(z) for z in b], "rechts": tuple(rechts), "breiten": breiten,
                         "schrift": schrift},
             "unterschrift": unterschrift if i == len(bloecke) - 1 else None} for i, b in enumerate(bloecke)]


def _modus_name(d):
    return "Exact" if d.get("modus") == "praezise" else "Rapid"


def _titelfolie(faelle):
    d = faelle[0]["daten"]
    art = "Wärmerechnung" if d.get("nur_waerme") else "Festigkeitsrechnung"
    angaben = [f"{d['zeit']} · TensorV {d['version']}"]
    if d.get("modelldatei"):
        angaben.append(f"Modell: {d['modelldatei']}")
    angaben.append(f"Einheiten: Länge {UN.einheit('L')}, Kraft {UN.einheit('F')}, Spannung {UN.einheit('S')}, "
                   f"Moment {UN.einheit('M')}")
    if len(faelle) > 1:
        angaben.append(f"{len(faelle)} Lastfälle")
    marken = [m for m in (unvollstaendig(f["daten"]) for f in faelle) if m]
    warnung = None
    if marken:
        warnung = ("TEILERGEBNIS – nicht bis zur vollen Last gerechnet" if "TEILERGEBNIS" in marken
                   else "NICHT KONVERGIERT – Werte nicht verwenden")
    return {"layout": "Titel", "titel": d["projekt"], "untertitel": f"{art} – Modus {_modus_name(d)}", "angaben": angaben,
            "warnung": warnung}


def unvollstaendig(d):
    """Marke eines Lastfalls, dessen Ergebnis nicht vollständig ist: „TEILERGEBNIS“, „NICHT KONVERGIERT“ oder None."""
    if d.get("teilergebnis"):
        return "TEILERGEBNIS"
    return None if (d.get("rechnung") or {}).get("konvergiert", True) else "NICHT KONVERGIERT"


def _bauteilzeile(b):
    s = f"{b['name']}: {b['werkstoff']}"
    if b.get("festigkeit"):
        s += f" ({b['kennwert']} {_wert(b['festigkeit'], 'S')})"
    return s


def _netzzeile(n):
    from src.postprocessing import bericht as B
    if n.get("praezise"):
        return f"Netz: {n['elemente']} Tetraeder, mittlere Kante {_wert(n['h'], 'L')}"
    return f"Netz: {n['voxel']} Voxel, Kante {B._z(n['h'], 'L', 3)} {UN.einheit('L')}"


def _modellfolien(fall):
    d, bi = fall["daten"], fall["bilder"]
    teile = d["bauteile"]
    text = []
    zu_viele = len(teile) > ZEILEN_TEXT - 3
    if zu_viele:
        text.append(f"{len(teile)} Bauteile (siehe nächste Folie)")
    else:
        text += [_bauteilzeile(b) for b in teile]
    text.append(_netzzeile(d["netz"]))
    if d["kontakte"]:
        from src.physics.contact import TYPE_LABELS
        arten = []
        for c in d["kontakte"]:
            a = str(TYPE_LABELS.get(c["typ"], c["typ"]))
            if a not in arten:
                arten.append(a)
        text.append(f"Kontakte: {len(d['kontakte'])} ({', '.join(arten)})")
    bild = bi.get(fall["praefix"] + "netz") or bi.get(fall["praefix"] + "gesamt")
    folien = [{"layout": "Bild und Text", "titel": "Modell", "bild": bild, "text": [komma(t) for t in text]}]
    if zu_viele:
        from src.postprocessing import bericht as B
        folien += _tabellenfolien("Bauteile und Werkstoffe", ["Bauteil", "Werkstoff", f"E [{UN.einheit('S')}]",
                                                              f"Re bzw. Rm [{UN.einheit('S')}]"],
                                  [[b["name"], b["werkstoff"], B._z(b["E"], "S"),
                                    f"{B._z(b['festigkeit'], 'S')} ({b['kennwert']})" if b.get("festigkeit") else "–"] for b in teile],
                                  rechts=(2, 3), breiten=(3, 3, 2, 2))
    return folien


def lesbar(text):
    """Beschriftung einer Randbedingung für die Folie: Vektoren mit „;“ getrennt (sonst nicht vom Dezimalkomma zu
    unterscheiden), ohne „,0“, Dezimalkomma."""
    t = re.sub(r"\[([^\]]*)\]", lambda m: "[" + m.group(1).replace(", ", "; ") + "]", str(text))
    t = re.sub(r"(?<![\d.])(\d+)\.0(?![\d.])", r"\1", t)
    t = re.sub(r"(?<![\w.,])-0(?![\d.,])", "0", t)                # „-0“ aus skalierten Vektoren
    return komma(t)


def _bc_text(r):
    from src.bc_arten import Art
    from src.fenster.hilfen import bc_anzeige
    return bc_anzeige({"type": r["typ"], "subtype": r["subtype"], "value": r["value"],
                       "art": Art(r["art"]) if r["art"] else None, "display": r["display"]})


def _lasten(fall):
    """Wirkende Randbedingungen des Lastfalls als (Typ, Bezeichnung/Wert). Bei mehreren Lastfällen steht der Wert dieses
    Lastfalls aus der Lastfall-Tabelle da (`fall["werte"]`), nicht der Grundwert der Randbedingung."""
    from src.postprocessing import bericht as B
    d, werte = fall["daten"], fall.get("werte") or {}
    out = [(_TYP.get(r["typ"], r["typ"]), lesbar(werte.get(r["key"]) or _bc_text(r))) for r in d["rb"] if r["aktiv"] and r["wirkt"]]
    sw = d.get("schwerkraft") or {}
    if sw.get("an") and sw.get("g") and fall.get("schwerkraft_wirkt", True):
        out.append(("Schwerkraft", "g = (" + "; ".join(B.fmt_zahl(c, 4) for c in sw["g"]) + ") m/s²"))
    if not any(r["typ"] == "temperature" for r in d["rb"]):        # sonst stünde die Temperaturänderung doppelt da
        namen = [b["name"] for b in d["bauteile"]]
        for p, t in sorted((d.get("temperatur") or {}).items()):
            out.append(("Temperaturänderung", f"{namen[p] if p < len(namen) else p + 1}: ΔT = {B.fmt_zahl(t.get('dT'), 4)} K"))
    return out


def _lastfolien(fall, zusatz):
    d, bi = fall["daten"], fall["bilder"]
    lasten = _lasten(fall)
    titel = "Lasten und Lager" + zusatz
    zeilen = [f"{typ}: {text}" if not text.startswith(typ) else text for typ, text in lasten]
    zu_lang = len(zeilen) > ZEILEN_TEXT or any(len(z) > 90 for z in zeilen)
    if not zeilen:
        zeilen = ["Keine Lasten und Lager definiert."]
    elif zu_lang:
        zeilen = [f"{len(lasten)} Einträge (siehe nächste Folie)"]
    folien = [{"layout": "Bild und Text", "titel": titel, "bild": bi.get(fall["praefix"] + "gesamt"), "text": zeilen}]
    if zu_lang:
        folien += _tabellenfolien(titel + " – Liste", ["Art", "Bezeichnung / Wert"], [list(x) for x in lasten], breiten=(1, 4), schrift=13)
    if fall.get("rb_bild"):
        folien.append({"layout": "Bild groß", "titel": "Lasten und Lager – hervorgehoben" + zusatz, "bild": fall["rb_bild"],
                       "unterschrift": "Gelb hervorgehoben, von links: " + " | ".join(fall["rb_namen"])
                       + " · rote Pfeile = Lastrichtung", "schrift_unterschrift": 12})
    return folien


def _maximum(d, kurz):
    return next((m for m in d.get("maxima") or [] if m["kurz"] == kurz), None)


def _nahaufnahmen(fall):
    """[(Bild, Beschriftung)] der kritischsten Stellen (dieselben wie im PDF-Bericht, höchstens 4); leer, wenn es keine gibt."""
    from src.postprocessing import bericht as B
    d, bi, pre = fall["daten"], fall["bilder"], fall["praefix"]
    if not bi.get(pre + "krit_uebersicht"):
        return []
    out = []
    for h in d.get("kritisch") or []:
        bild = bi.get(pre + f"krit_{h['nr']}")
        if not bild:
            continue
        text = f"Stelle {h['nr']}"
        if h.get("vm") is not None:
            text += f": {_wert(h['vm'], 'S')}"
        elif h.get("util") is not None:
            text += f": Auslastung {B.fmt_zahl(h['util'], 3)} %"
        if h.get("bauteil") and len(d["bauteile"]) > 1:
            text += f" · {h['bauteil']}"
        out.append((bild, text))
    return out


def _ort(ort):
    """Ort im Modellsystem „(x; y; z) mm“ (Rundungsrauschen als 0)."""
    from src.postprocessing import bericht as B
    return "(" + "; ".join(B._z(0.0 if abs(c) < 1e-6 else c, "L") for c in ort) + f") {UN.einheit('L')}"


def _sf(v):
    from src.postprocessing import bericht as B
    return "mindestens 10" if v >= 10 else B.fmt_zahl(v, 3)


def _bilanzsatz(d):
    """Kräftebilanz in einem Satz, mit denselben Fällen wie im PDF-Bericht."""
    from src.postprocessing import bericht as B
    b = d["bilanz"]
    if b.get("momente_text"):
        return komma(f"Kräftebilanz (Momente um den Ursprung): {b['momente_text']}")
    if b.get("keine_last"):
        return "Kräftebilanz: keine mechanische Last (0 N), daher keine Abweichung."
    if b.get("unbestimmt"):
        return (f"Kräftebilanz: Reaktion {_wert(b['reaktion'], 'F')}; ohne Abweichung, weil die Last als Druck, Schwerkraft "
                "oder Temperatur wirkt.")
    auf = "Kraft an der Verschiebungsvorgabe" if b.get("art") == "verschiebung" else "aufgebracht"
    return (f"Kräftebilanz: {auf} {_wert(b['aufgebracht'], 'F')}, Reaktion {_wert(b['reaktion'], 'F')}, "
            f"Abweichung {B.fmt_prozent(b['abweichung_pct'])}.")


def _ohne_lagersatz(d):
    """Satz für Lastfälle ohne Lagerreaktionen (dann gibt es keine eigene Folie) oder None."""
    if d.get("nur_waerme") or d.get("lager"):
        return None
    if d.get("teilergebnis"):
        return "Lager- und Kontaktkräfte werden für ein Teilergebnis nicht ausgewiesen."
    return "Keine Lagerreaktionen vorhanden (kein festes Lager)."


def _lagerfolien(fall, zusatz):
    """Lagerreaktionen (Tabelle mit Kräftebilanz, 0-Regel wie im PDF-Bericht) und das Bild mit den Fenstern am Lager."""
    from src.fenster.lagerfenster import RAUSCH, RAUSCH_HINWEIS
    from src.postprocessing import bericht as B
    d, bi, pre = fall["daten"], fall["bilder"], fall["praefix"]
    if d.get("nur_waerme") or not d.get("lager"):
        return []
    um, fm = ("Nm", 1e-3) if UN.einheit("Mn") == "Nmm" else (UN.einheit("Mn"), 1.0)
    zeilen, null = [], False
    for r in d["lager"]:
        gf = max([abs(c) for c in r["kraft"]] + [1e-30])
        gm = max([abs(c) for c in r["moment"]] + [gf * 1.0])
        kr = [0.0 if abs(c) < RAUSCH * gf else c for c in r["kraft"]]
        mo = [0.0 if abs(c) < RAUSCH * gm else c for c in r["moment"]]
        null = null or any(c == 0.0 and a != 0.0 for c, a in zip(kr + mo, list(r["kraft"]) + list(r["moment"])))
        zeilen.append([r["subtype"] or "Lager", *[B.kurz_zahl(UN.anzeige(c, "F")) for c in kr],
                       *[B.kurz_zahl(fm * UN.anzeige(c, "Mn")) for c in mo]])
    kopf = ["Lager"] + [f"F{a} [{UN.einheit('F')}]" for a in "xyz"] + [f"M{a} [{um}]" for a in "xyz"]
    unter = ["Momente um den Flächenschwerpunkt des Lagers." + (f" {RAUSCH_HINWEIS}." if null else ""), _bilanzsatz(d)]
    folien = _tabellenfolien("Lagerreaktionen" + zusatz, kopf, zeilen, rechts=range(1, 7), breiten=[2.6] + [1.2] * 6,
                             unterschrift=unter, schrift=13)
    if bi.get(pre + "lager"):
        folien.append({"layout": "Bild groß", "titel": "Lagerreaktionen am Bauteil" + zusatz, "bild": bi[pre + "lager"],
                       "unterschrift": "Fenster am Lager mit Linie zum Bezugspunkt."})
    return folien


def _waermebilanzfolien(w, zusatz):
    """Wärmebilanz mit Fugen und Werkstoffgrenzen als Tabelle (leer ohne Bilanz)."""
    from src.postprocessing import bericht as B
    from src.postprocessing.waermebilanz import WARN_PROZENT, fugen_zeilen, grenz_zeilen
    wb = w.get("bilanz")
    if not wb or not wb.get("zeilen"):
        return []
    zeilen = [[komma(z["anzeige"]), "nicht bestimmt" if z["watt"] is None else komma(f"{z['watt']:+.4g} W")] for z in wb["zeilen"]]
    zeilen += [["Summe zugeführt", komma(f"{wb['zugefuehrt_w']:.4g} W")], ["Summe abgeführt", komma(f"{wb['abgefuehrt_w']:.4g} W")],
               ["Abweichung", B.fmt_prozent(wb["abweichung_prozent"])]]
    zeilen += [[komma(a), komma(b)] for a, b in list(grenz_zeilen(wb)) + list(fugen_zeilen(wb))]
    unter = ["+ = zugeführt, − = abgeführt. Fugen sind innere Ströme und zählen nicht in der Summe."]
    if wb["abweichung_prozent"] >= WARN_PROZENT:
        unter.append("Achtung: Die Bilanz weicht deutlich ab – meist ein zu grobes Netz; mit feinerem Netz nachrechnen.")
    return _tabellenfolien("Wärmebilanz" + zusatz, ["Fläche / Randbedingung", "Wärmestrom"], zeilen, rechts=(),
                           breiten=(2, 3), unterschrift=unter, schrift=12)


def _exactfolien(fall, zusatz):
    """Angaben der Exact-Rechnung wie der Unterabschnitt „Exact-Rechnung“ des PDF-Berichts (nur, was nicht schon auf den
    anderen Folien steht; im Rapid-Bericht mit Exact-Ergebnis auch Bild, Lager- und Kontaktkräfte)."""
    from src.postprocessing import bericht as B
    d = fall["daten"]
    pd = d.get("praezise")
    if not pd:
        return []
    praez = d.get("modus") == "praezise"
    bilder = fall.get("exact_bilder") or {}
    z = B.fmt_zahl
    kopf_titel = "Exact-Rechnung"
    text = []
    if not praez:
        n = pd["netz"]
        text.append(f"{n['art']}: {n['elemente']} Elemente, {n['knoten']} Knoten, {n['fhg']} Freiheitsgrade")
    besonders = [w for w in pd["werkstoffe"] if w["verhalten"] != "linear" or w.get("temperatur_daten")]
    if not besonders:
        text.append("Werkstoffgesetze: alle Bauteile linear-elastisch")
    else:
        for w in pd["werkstoffe"]:
            v = B._VERHALTEN.get(w["verhalten"], w["verhalten"])
            if w["verhalten"] == "elastisch_plastisch":
                v += f", {w['verfestigung']}e Verfestigung"
            if w["verhalten"] == "hyperelastisch":
                v += f" ({w['hyper_modell']})"
                if w["hyper_parameter"]:
                    v += ": " + "; ".join(f"{k} = {z(x, 4)}" for k, x in w["hyper_parameter"].items())
            if w.get("temperatur_daten"):
                v += f", {w['temperatur_daten']} Datensätze je Temperatur"
            text.append(f"{w['bauteil']}: {v}")
    kv = pd["konvergenz"]
    text.append(f"{len(pd['lastschritte'])} Lastschritt(e), große Verformungen {'ja' if pd['grosse_verformung'] else 'nein'}")
    text.append(f"{kv.get('inkremente', '–')} Inkremente, {kv.get('iterationen', '–')} Newton-Iterationen, "
                f"{kv.get('wiederholungen', '–')} Wiederholungen")
    text.append(f"CalculiX: {z(pd['zeit_s'], 3) + ' s' if pd['zeit_s'] else 'Zeit nicht erfasst'}, {z(pd['ram_mb'] / 1024.0, 3)} GB")
    text.append("Schrittweite (Start / kleinste / größte, höchstens Inkremente): " + "; ".join(
        f"{s['name'] or s['nummer']}: {z(s['start'], 3)} / {z(s['minimum'], 3)} / {z(s['maximum'], 3)}, {s['inkremente_max']}"
        for s in pd["lastschritte"]))
    plast = any(s.get("peeq_max") is not None for s in pd["schritte"])
    if len(pd["schritte"]) == 1 and not praez:
        s = pd["schritte"][0]
        text.append(f"u max {_wert(s['u_max'], 'L')}, σ von Mises max {_wert(s['vm_max'], 'S')}")
    art_t = {"bonded": "verbunden", "no_separation": "ohne Abheben", "frictionless": "reibungsfrei", "frictional": "Reibung"}
    echt = [c for c in pd["kontakte"] if c["art"] != "bonded" or c.get("normal_force") is not None]
    if echt:
        text.append("Knoten geschlossen / haftend / gleitend: " + "; ".join(
            f"Kontakt {c['index']} ({art_t.get(c['art'], c['art'])}"
            + (f", μ = {z(c['mu'], 3)}" if c["art"] == "frictional" else "")
            + f"): {c.get('knoten_geschlossen', '–')} / {c.get('knoten_haftend', '–')} / {c.get('knoten_gleitend', '–')}"
            for c in echt))
    if not pd["vergleich"]:
        text.append("Vergleich mit Rapid: kein aktuelles Rapid-Ergebnis zum selben Modell")
    text = [komma(t) for t in text]
    if bilder.get("pz_kraftweg"):
        folien = [{"layout": "Bild und Text", "titel": kopf_titel + zusatz, "bild": bilder["pz_kraftweg"], "text": text,
                   "schrift_text": 12}]
    else:
        folien = [{"layout": "Text", "titel": kopf_titel + zusatz, "text": text}]
    if len(pd["schritte"]) > 1:
        kopf = ["Lastschritt", f"u max [{UN.einheit('L')}]", f"σ von Mises max [{UN.einheit('S')}]"] + \
               (["ε plastisch max [%]", "Auslastung ε [%]"] if plast else []) + [f"Reaktion [{UN.einheit('F')}]"]
        zeilen = []
        for s in pd["schritte"]:
            zeile = [str(s["schritt"]), B._z(s["u_max"], "L"), B._z(s["vm_max"], "S")]
            if plast:
                zeile += [z(s.get("peeq_max"), 3), z(s.get("auslastung_peeq_max"), 3)]
            zeilen.append(zeile + [B._z(s.get("reaktion"), "F")])
        folien += _tabellenfolien("Ergebnisse je Lastschritt" + zusatz, kopf, zeilen, rechts=range(1, len(kopf)), schrift=13)
    for i, w in enumerate(pd["werkstoffe"]):
        if w["verhalten"] != "elastisch_plastisch" or not w["kennlinie"]:
            continue
        punkte = [[B._z(s, "S"), z(100.0 * e, 4)] for s, e in w["kennlinie"]]
        spalten = [f"σ wahr [{UN.einheit('S')}]", "ε plastisch [%]"]
        if bilder.get(f"pz_kennlinie_{i}"):
            folien.append({"layout": "Bild groß", "titel": f"Kennlinie {w['bauteil']}" + zusatz, "bild": bilder[f"pz_kennlinie_{i}"],
                           "unterschrift": "σ wahr / ε plastisch: " + "; ".join(f"{a} {UN.einheit('S')} / {b} %" for a, b in punkte),
                           "schrift_unterschrift": 11})
        else:
            folien += _tabellenfolien(f"Kennlinie {w['bauteil']}" + zusatz, spalten, punkte, rechts=(0, 1))
    if not praez:
        if bilder.get("pz_ergebnis"):
            folien.append({"layout": "Bild groß", "titel": "Exact: Von-Mises-Spannung" + zusatz, "bild": bilder["pz_ergebnis"],
                           "unterschrift": "Verformte Oberfläche des Tetraedernetzes."})
        if pd["lager"]:
            folien += _tabellenfolien("Exact: Lagerkräfte" + zusatz, ["Lager"] + [f"F{a} [{UN.einheit('F')}]" for a in "xyz"],
                                      [[r["anzeige"], *[B._z(c, "F") for c in r["force"]]] for r in pd["lager"]],
                                      rechts=(1, 2, 3))
        if echt:
            zeilen = []
            for c in echt:
                fn = c.get("normal_anzeige")
                fn = c.get("normal_force") if fn is None else fn
                zeilen.append([str(c["index"]), B._z(fn, "F"), B._z(c.get("kraft_resultierende"), "F"),
                               B._z(B._reib_null(c.get("friction_force"), c.get("normal_force")), "F"),
                               B._z(c.get("max_pressure"), "S")])
            folien += _tabellenfolien("Exact: Kontaktkräfte" + zusatz,
                                      ["Kontakt", f"Normalkraft (Summe) [{UN.einheit('F')}]", f"Resultierende [{UN.einheit('F')}]",
                                       f"Reibkraft [{UN.einheit('F')}]", f"max. Druck [{UN.einheit('S')}]"], zeilen,
                                      rechts=range(1, 5))
    if pd["schrauben"]:
        kopf = ["Schraube", f"Sollkraft [{UN.einheit('F')}]"] + [f"Schritt {k + 1} [{UN.einheit('F')}]" for k in range(len(pd["schritte"]))]
        folien += _tabellenfolien("Exact: Schrauben" + zusatz, kopf,
                                  [[str(i + 1), B._z(s["kraft"], "F"), *[B._z(f, "F") for f in s["verlauf"]]]
                                   for i, s in enumerate(pd["schrauben"])], rechts=range(1, len(kopf)), schrift=12)
    for vg in pd["vergleich"]:
        art = UN.feld_art(vg["feld"])
        einh = UN.feld_einheit(vg["feld"])
        zahl = (lambda x: z(UN.anzeige(x, art) if art else x, 4))
        folien += _tabellenfolien(
            "Vergleich Rapid – Exact" + zusatz, ["Stelle", f"Rapid [{einh}]", f"Exact [{einh}]", f"Differenz [{einh}]", "relativ [%]"],
            [[komma(t), zahl(s), zahl(p), zahl(dd), z(rel, 3)] for t, s, p, dd, rel in vg["tabelle"]], rechts=range(1, 5),
            unterschrift=komma(f"{UN.feld_anzeigename(vg['feld'])}: {vg['n']} Randknoten, Streuung der Differenz (RMS) "
                               f"{z(vg.get('rms_relativ'), 3)} %; Prozent vom größten Exact-Betrag."))
    if bilder.get("pz_vergleich"):
        folien.append({"layout": "Bild groß", "titel": "Differenz Exact − Rapid" + zusatz, "bild": bilder["pz_vergleich"],
                       "unterschrift": "Differenz der Von-Mises-Spannung."})
    return folien


def _sicherheit_nahaufnahmen(fall):
    """(Übersicht mit Rahmen, [(Bild, Beschriftung)]) der Stellen mit der kleinsten Sicherheit – wie im angepassten
    PDF-Bericht; (None, []) ohne solche Stellen."""
    bi, pre = fall.get("sicher_bilder") or {}, fall["praefix"] + "s_g0_"
    if not bi.get(pre + "krit_uebersicht"):
        return None, []
    out = []
    for h in fall.get("sicher_stellen") or []:
        bild = bi.get(pre + f"krit_{h['nr']}")
        if not bild:
            continue
        text = f"Stelle {h['nr']}: S = {_sf(h['wert'])}"
        if h.get("bauteil") and len(fall["daten"]["bauteile"]) > 1:
            text += f" · {h['bauteil']}"
        out.append((bild, text))
    return (bi[pre + "krit_uebersicht"], out) if out else (None, [])


def _ergebnisfolien(fall, zusatz):
    """Ergebnisse wie Abschnitt 3 des PDF-Berichts: Verschiebung, Von-Mises (mit Nahaufnahmen), S1, Sicherheit,
    Lagerreaktionen, Schraubenkräfte, Kontakt, Temperatur, Exact-Angaben."""
    from src.postprocessing import bericht as B
    d, bi, pre = fall["daten"], fall["bilder"], fall["praefix"]
    faktor = fall.get("faktor")
    verformt = f"Verformung {faktor}-fach überhöht" if faktor and faktor > 1 else None
    mehrteilig = len(d["bauteile"]) > 1
    folien = []

    def bildfolie(name, titel, teile):
        if bi.get(pre + name):
            folien.append({"layout": "Bild groß", "titel": titel + zusatz, "bild": bi[pre + name],
                           "unterschrift": " · ".join(t for t in teile if t) or None, "schrift_unterschrift": 12})

    for name, kurz, titel, art in (("erg_u", "u", "Verschiebung", "L"), ("erg_vm", "vm", "Von-Mises-Spannung", "S"),
                                   ("erg_s1", "s1", "Hauptspannung S1", "S")):
        m = _maximum(d, kurz)
        if m is None:
            continue
        uns = m.get("unsicherheit")
        teile = [f"Ort {_ort(m['ort'])}" + (f" an „{m['bauteil']}“" if m.get("bauteil") and mehrteilig else "")]
        if uns:
            rel = f" ({B.fmt_zahl(uns['rel'], 3)} %)" if uns.get("rel") is not None else ""
            teile.append(f"Unsicherheit am Ort ± {_wert(uns['abs'], 'S')}{rel}")
        teile.append(verformt)
        kn = d.get("vm_knoten")
        if kurz == "vm" and kn is not None and B._z(kn, "S") != B._z(m["wert"], "S"):
            teile.append(f"größter Knotenwert (Ergebnisliste) {_wert(kn, 'S')}")
        nah = _nahaufnahmen(fall) if kurz == "vm" else []
        if nah:                                                  # wie im PDF-Bericht: Übersicht mit Rahmen + Nahaufnahmen
            folien.append({"layout": "Bild mit Nahaufnahmen", "titel": f"{titel}: max. {_wert(m['wert'], art)}" + zusatz,
                           "bild": bi[pre + "krit_uebersicht"], "nahaufnahmen": nah, "schrift_unterschrift": 11,
                           "unterschrift": " · ".join(["Rahmen = Nahaufnahmen"] + [t for t in teile if t])})
        else:
            bildfolie(name, f"{titel}: max. {_wert(m['wert'], art)}", teile)
    sicher = [r for r in d.get("nachweis") or [] if r.get("re") is not None]
    if sicher:
        k = min(sicher, key=lambda r: r["sf"])
        titel = f"Sicherheit gegen {'Bruch' if k['brittle'] else 'Fließen'}: kleinste {_sf(k['sf'])}"
        uebersicht, nah = _sicherheit_nahaufnahmen(fall)
        if nah:                                                  # Anwenderwunsch: Nahaufnahmen wie bei Von-Mises
            folien.append({"layout": "Bild mit Nahaufnahmen", "titel": titel + zusatz, "bild": uebersicht, "nahaufnahmen": nah,
                           "unterschrift": " · ".join(t for t in ("Rahmen = Nahaufnahmen", "Feste Farbskala: Rot = kritisch",
                                                                  verformt) if t), "schrift_unterschrift": 11})
        else:
            bildfolie("erg_sicherheit", titel, ["Feste Farbskala: Rot = kritisch", verformt])
    folien += _lagerfolien(fall, zusatz)
    if d.get("schrauben") and not d.get("nur_waerme"):
        folien += _tabellenfolien("Schraubenkräfte" + zusatz, ["Schraube", f"Kraft [{UN.einheit('F')}]"],
                                  [[str(i + 1), B._z(f, "F")] for i, f in enumerate(d["schrauben"])], rechts=(1,))
    kontakte = kontaktwerte(fall)
    if kontakte:
        if fall.get("kontaktbild"):
            bestimmt = [r["pmax"] for r in kontakte if r["pmax"] is not None]
            if len(bestimmt) == len(kontakte):
                titel, unter = f"Kontaktdruck: max. {_wert(max(bestimmt), 'S')}", "Bauteil mit dem größten Druck; übrige Bauteile durchsichtig"
                if (fall.get("kontakt_feldmax") or 0.0) > 1.02 * UN.anzeige(max(bestimmt), "S"):
                    unter += (". Höchstwert wie in der Kontaktzeile des Programms (geglättet); die Farbskala reicht bis zum "
                              "größten Einzelwert.")
            else:
                titel, unter = "Kontaktdruck", ("Höchstwert nicht bestimmt: Das Bild zeigt nur, wo Druck wirkt – die Zahlen der "
                                                "Farbskala nicht als Kennwert verwenden.")
            nah = fall.get("kontakt_nah") or []
            folie = {"layout": "Bild mit Nahaufnahmen" if nah else "Bild groß", "titel": titel + zusatz,
                     "bild": fall["kontaktbild"], "unterschrift": unter, "schrift_unterschrift": 11 if nah else 12}
            if nah:
                folie["nahaufnahmen"] = nah
                folie["unterschrift"] = "Rahmen = Nahaufnahmen. " + unter
            folien.append(folie)
        zeilen = [[str(r["nr"]), B._z(r["normal"], "F"), B._z(r["resultierende"], "F") if r["resultierende"] is not None else "–",
                   B._z(B._reib_null(r["reib"], r["normal"]), "F"),
                   B._z(r["pmax"], "S") if r["pmax"] is not None else "nicht bestimmt"] for r in kontakte]
        kopf = ["Kontakt", f"Normalkraft (Summe) [{UN.einheit('F')}]", f"Resultierende [{UN.einheit('F')}]",
                f"Reibkraft [{UN.einheit('F')}]", f"max. Druck [{UN.einheit('S')}]"]
        if all(zeile[2] == "–" for zeile in zeilen):             # leere Spalte weglassen
            kopf = kopf[:2] + kopf[3:]
            zeilen = [zeile[:2] + zeile[3:] for zeile in zeilen]
        folien += _tabellenfolien("Kontaktkräfte" + zusatz, kopf, zeilen, rechts=range(1, len(kopf)))
    w = d.get("waerme")
    if w:
        bezug = f"Bezugstemperatur {B.fmt_zahl(w['bezug'], 4)} °C" if w.get("bezug") is not None else None
        quellen = ("Wärmequellen: " + "; ".join(f"{n} {B.fmt_zahl(v, 4)} W" for n, v in w["quellen"])) if w.get("quellen") else None
        if w.get("t_max") and w.get("t_min"):
            bildfolie("erg_temp", f"Temperatur: {B.fmt_zahl(w['t_min']['wert'], 4)} bis {B.fmt_zahl(w['t_max']['wert'], 4)} °C",
                      [f"Höchstwert bei {_ort(w['t_max']['ort'])}", bezug, quellen])
        if w.get("q_max"):
            bildfolie("erg_waerme", f"Wärmestrom: max. {B.fmt_zahl(w['q_max']['wert'], 4)} W/m²",
                      [f"Höchstwert bei {_ort(w['q_max']['ort'])}"])
        folien += _waermebilanzfolien(w, zusatz)
    return folien + _exactfolien(fall, zusatz)


def kontaktwerte(fall):
    """Je Kontakt {nr, normal, resultierende, reib, pmax} wie in der Kontaktzeile des Programms. `pmax` None = „nicht
    bestimmt“ (Druckfeld 0 trotz Normalkraft)."""
    out = []
    for r in fall["daten"].get("kontaktkraefte") or []:
        res = r.get("resultant_force")
        res = r.get("kraft_resultierende") if res is None else res
        if res is not None and res != res:
            res = None
        pmax = r.get("max_pressure")
        if pmax is None or pmax != pmax or (pmax <= 0.0 and (r.get("normal_force") or 0.0) > 1e-6):
            pmax = None
        out.append({"nr": (r.get("index") or 0) + 1, "normal": r.get("normal_force"), "resultierende": res,
                    "reib": r.get("friction_force"), "pmax": pmax})
    return out


def _warnungen(d):
    return [h for h in (d.get("hinweise") or []) + (d.get("pruefung") or []) if h.get("level") in ("fehler", "warnung")]


def bewertung(d):
    """(Stufe, Ampeltext, Sätze) eines Lastfalls aus den Berichtsdaten."""
    from src.postprocessing import bericht as B
    zeilen = d.get("nachweis") or []
    mit = [r for r in zeilen if r.get("re") is not None]
    if not d["rechnung"]["konvergiert"] or d.get("teilergebnis"):
        return "grau", "Nicht belastbar", ["Die Rechnung ist nicht vollständig – Werte nicht verwenden."]
    if not mit:
        return "grau", "Kein Nachweis", ["Für den Werkstoff ist keine Festigkeit hinterlegt."]
    schlecht = min(mit, key=lambda r: r["sf"])
    stufe = B.ampel(schlecht["sf"])
    sf = B.fmt_zahl(schlecht["sf"], 3)
    if schlecht["sf"] >= 10:
        sf = "mindestens 10"
    wo = f" („{schlecht['part']}“)" if len(zeilen) > 1 else ""
    saetze = [_AMPEL_SATZ[stufe], f"Kleinste Sicherheit gegen {'Bruch' if schlecht['brittle'] else 'Fließen'}: {sf}{wo}"]
    if len(mit) < len(zeilen):
        saetze.append(f"{len(zeilen) - len(mit)} Bauteil(e) ohne Festigkeitswert nicht bewertet.")
    if _warnungen(d):
        saetze.append("Gilt nur zusammen mit den Hinweisen am Ende.")
    return stufe, f"{_AMPEL_TEXT[stufe]} · S = {sf}", saetze


def _bewertungsfolien(fall, zusatz):
    from src.postprocessing import bericht as B
    d = fall["daten"]
    if d.get("nur_waerme"):
        return []
    stufe, ampeltext, saetze = bewertung(d)
    kopf = ["Bauteil", f"Spannung max. [{UN.einheit('S')}]", f"Re bzw. Rm [{UN.einheit('S')}]", "Auslastung [%]", "Sicherheit [-]"]
    zeilen = []
    for r in d.get("nachweis") or []:
        if r.get("re") is None:
            zeilen.append([r["part"], "–", "–", "–", "–"])
        else:
            zeilen.append([r["part"], B._z(r["vm_max"], "S"), B._z(r["re"], "S"), B.fmt_zahl(r["util"], 3),
                           B.fmt_zahl(r["sf"], 3) + (" (gekappt)" if r["sf"] >= 10 else "")])
    mit = [r for r in d.get("nachweis") or [] if r.get("re") is not None]
    if mit:
        saetze.append("Sicherheit S = Festigkeit / größte Spannung (gekappt bei 10); Auslastung = Spannung / Festigkeit.")
    if any(r.get("brittle") for r in mit):
        saetze.append("Spröde Werkstoffe: nur die Zugseite (σ1 gegen Rm) nachgewiesen.")
    quellen = {r.get("quelle") or ("Netzknoten" if d.get("modus") == "praezise" else "Voxelknoten") for r in mit}
    if len(quellen) == 1:
        saetze.append(f"Quelle der größten Spannung: {next(iter(quellen))}.")
    folie = {"layout": "Bewertung", "titel": "Bewertung" + zusatz, "ampel": (stufe, ampeltext), "text": saetze,
             "schrift_text": 13}
    weitere = []
    breiten = (3, 2, 2, 1.5, 1.5)
    if zeilen and len(zeilen) <= ZEILEN_BEWERTUNG:
        folie["tabelle"] = {"kopf": kopf, "zeilen": zeilen, "rechts": (1, 2, 3, 4), "breiten": breiten, "schrift": 14}
    elif zeilen:
        weitere = _tabellenfolien("Bewertung je Bauteil" + zusatz, kopf, zeilen, rechts=(1, 2, 3, 4), breiten=breiten)
    return [folie] + weitere


def _hinweisfolien(faelle):
    """Alle Hinweise (Rechnung, Modellprüfung, Exact) an einer Stelle wie Abschnitt 5 des PDF-Berichts, jeder einmal und
    gekürzt wie dort; ohne Hinweise keine Folie."""
    from src.postprocessing import bericht as B
    mehrere = len(faelle) > 1
    gesammelt = {}
    for f in faelle:
        for h in B.alle_hinweise(f["daten"]):
            schluessel = (komma(h.get("title") or ""), komma(h.get("text") or ""))
            e = gesammelt.setdefault(schluessel, {"level": h.get("level"), "lf": []})
            if f.get("nr") is not None and f["nr"] not in e["lf"]:
                e["lf"].append(f["nr"])
    rang = {"fehler": 0, "warnung": 1}
    lang = len(gesammelt) > 3
    zeilen = []
    for (titel, text), e in sorted(gesammelt.items(), key=lambda x: rang.get(x[1]["level"], 2)):
        ernst = e["level"] in rang
        kurz = B._kurz(text, (170 if ernst else 120) if lang else 230) if text else ""
        zeile = [{"fehler": "Fehler", "warnung": "Warnung"}.get(e["level"], "Hinweis"),
                 _zeichen(" – ".join(t for t in (titel, kurz) if t)) or "–"]
        if mehrere:
            zeile.append("alle" if len(e["lf"]) in (0, len(faelle)) else ", ".join(str(k) for k in e["lf"]))
        zeilen.append(zeile)
    if not zeilen:
        return []
    return _tabellenfolien("Hinweise", ["Stufe", "Hinweis"] + (["Lastfall"] if mehrere else []), zeilen,
                           breiten=(1.1, 8, 1.1) if mehrere else (1.1, 9), schrift=12, je=7)


def _konvergenzfolien(faelle):
    ks = faelle[0]["daten"].get("konvergenz")
    if not ks:
        return []
    from src.postprocessing import bericht as B
    from src.postprocessing.konvergenz import EINSTUFUNG_TEXT
    stufen = "; ".join(f"Stufe {i + 1}: Auflösung {s.get('aufloesung')}, {s.get('voxel')} Voxel, Kante {_wert(s.get('kante_mm'), 'L')}"
                       + ("" if s.get("konvergiert") else ", NICHT konvergiert") for i, s in enumerate(ks["stufen"]))
    unter = [stufen] + ([komma(f"Empfehlung: {ks['empfehlung'].get('text')}")] if ks.get("empfehlung") else [])
    zeilen = [[komma(g["name"]), "; ".join(B.fmt_zahl(v, 5) for v in g["werte"]),
               EINSTUFUNG_TEXT.get(g["einstufung"], g["einstufung"])] for g in ks["groessen"]]
    return _tabellenfolien("Konvergenzstudie", ["Größe", "Werte (grob → fein)", "Einstufung"], zeilen, breiten=(3, 4, 3),
                           unterschrift=unter, schrift=13)


def _zeichen(text):
    """Formelzeichen aus Programmtexten lesbar (keine Unterstriche)."""
    return str(text).replace("σ_vM", "σvM").replace("p_max", "p max")


def _zehnerpotenz(x):
    """Wie `bericht.potenz`, aber mit hochgestellten Ziffern statt HTML: 5,16·10⁻⁷."""
    from src.postprocessing import bericht as B
    hoch = str.maketrans("0123456789−-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁻")
    return re.sub(r"<sup>(.*?)</sup>", lambda m: m.group(1).translate(hoch), B.potenz(x, 3))


def _rechnungssatz(d, lf):
    from src.postprocessing import bericht as B
    rc = d["rechnung"]
    kopf = "Rechnung" + (f" (LF {lf})" if lf is not None else "")
    teile = ["konvergiert" if rc["konvergiert"] else "NICHT konvergiert", f"{rc['iterationen']} Iterationen",
             f"Residuum {_zehnerpotenz(rc['residuum'])}" if rc["residuum"] is not None else "Konvergenz je Inkrement durch CalculiX",
             f"{rc['schritte']} Lastschritt(e)",
             f"{B.fmt_zahl(rc['dauer_s'], 3)} s" if rc["dauer_s"] is not None else "Rechenzeit nicht erfasst"]
    return f"{kopf}: " + ", ".join(teile) + "."


def _verlaesslichfolie(faelle, ohne_hinweise):
    """Eine Folie „Verlässlichkeit“ wie Abschnitt 5 (ohne die Hinweisliste): Rechnung, Konvergenzstudie, Grenzen,
    Validierungsstand, Formeln und der volle Haftungsausschluss."""
    from src.postprocessing import bericht as B
    from src.version import PROGRAMM_VERSION
    d = faelle[0]["daten"]
    praez = d.get("modus") == "praezise"
    text = []
    for f in faelle:
        satz = _rechnungssatz(f["daten"], f.get("nr"))
        ohne = _ohne_lagersatz(f["daten"])
        text.append(satz + (f" {ohne}" if ohne else ""))
    if ohne_hinweise:
        text.append("Keine Hinweise.")
    text.append("Konvergenzstudie: siehe Folie „Konvergenzstudie“." if d.get("konvergenz")
                else "Konvergenzstudie: nicht durchgeführt – wie stark die Werte vom Netz abhängen, ist offen.")
    if not praez:
        grenzen = ["linear-elastisch, kleine Verformungen, keine Plastizität und kein Beulen",
                   "gekrümmte Ränder sind im Voxelnetz als Treppe angenähert",
                   "Spitzen an Punktlasten, Lagerrändern und scharfen Kanten sind nicht netzkonvergent"]
        if d["kontakte"]:
            grenzen.append("Kontakt und Reibung sind eine Näherung")
        text.append("Grenzen des Verfahrens: " + "; ".join(grenzen) + ".")
    if d.get("praezise"):
        text.append("Grenzen der Exact-Rechnung: " + B._grenzen_praezise_kurz(d["praezise"]))
    v = d["validierung"]
    if not v.get("verfuegbar"):
        text.append("Validierung: siehe Handbuch.")
    else:
        stand = (f"Validierungsstand: letzte vollständige Prüfung {v['datum']}, Programmversion {v['version']}, {v['faelle']} "
                 f"Fälle, {v['n_ok']} von {v['n_all']} Messgrößen innerhalb der Toleranz.")
        if str(v["version"]) != str(PROGRAMM_VERSION):
            stand += f" Dieser Bericht: Programmversion {PROGRAMM_VERSION}."
        text.append(stand)
    formel = ("Formeln: σvM = √(σxx² + σyy² + σzz² − σxx·σyy − σyy·σzz − σzz·σxx + 3(τxy² + τyz² + τxz²)); "
              "Hauptspannungen σ1 ≥ σ2 ≥ σ3 = Eigenwerte des Spannungstensors.")
    if d.get("konvergenz"):
        formel += (" Konvergenz: r = h grob / h fein; p = ln((f3 − f2)/(f2 − f1)) / ln r; f ext = f1 + (f1 − f2)/(r^p − 1); "
                   "GCI = Fs · |(f2 − f1)/f1| / (r^p − 1), Fs = 1,25 (drei Stufen) bzw. 3 (zwei Stufen).")
    text.append(formel)
    return [{"layout": "Text", "titel": "Verlässlichkeit", "text": text, "schrift_text": 13,
             "unterschrift": "Haftungsausschluss: " + " ".join(haftung.text()["absaetze"]), "schrift_unterschrift": 10}]


def _materialfolien(d):
    ms = d.get("materialstudie")
    if not ms:
        return []
    from src.fenster.materialstudie import MaterialstudieMixin as M
    mit_t = any(z.get("t_max") is not None for z in ms)
    spalten = [_zeichen(s) for s in (M.MS_SPALTEN if mit_t else M.MS_SPALTEN[:-1])]
    zeilen = [[lesbar(t) if i == 0 else komma(t) for i, t in enumerate(M.materialstudie_texte(z, mit_t))] for z in ms]
    return _tabellenfolien("Materialstudie", spalten, zeilen, rechts=range(2, len(spalten)),
                           breiten=[1.5, 2.2] + [1.2] * (len(spalten) - 2), schrift=12,
                           unterschrift="Gleiche Lasten und Lager, gleiches Netz, je Lastfall ein anderer Werkstoff.")


def folien_plan(faelle):
    """Folienliste in der Gliederung des PDF-Berichts: Titel, Modell, Materialstudie; je Lastfall (Abschnitt,) Lasten und
    Lager, Ergebnisse, Bewertung (Nachweis); danach Hinweise, Konvergenzstudie und Verlässlichkeit."""
    mehrere = len(faelle) > 1
    folien = [_titelfolie(faelle)] + _modellfolien(faelle[0]) + _materialfolien(faelle[0]["daten"])
    for f in faelle:
        zusatz = ""
        if mehrere:
            zusatz = f" – LF {f['nr']}"
            folien.append({"layout": "Abschnitt", "titel": f"Lastfall {f['nr']}", "untertitel": lesbar(f.get("titel") or "") or None})
        ergebnis = _ergebnisfolien(f, zusatz) + _bewertungsfolien(f, zusatz)
        marke = unvollstaendig(f["daten"])
        if marke:                                                # N195: auf jeder Ergebnisfolie des Lastfalls
            for folie in ergebnis:
                folie["marke"] = marke
        folien += _lastfolien(f, zusatz) + ergebnis
    hinweise = _hinweisfolien(faelle)
    return folien + hinweise + _konvergenzfolien(faelle) + _verlaesslichfolie(faelle, not hinweise)


def kontaktbild(fenster, pfad, groesse=BILDGROESSE, klein=(1000, 750)):
    """Bild des Kontaktdrucks: das Bauteil mit dem größten Druck farbig, mit Blick auf seine Kontaktfläche, die übrigen
    Bauteile durchsichtig. Dazu je Druckspitze (wie die kritischen Stellen des PDF-Berichts) ein Rahmen mit Nummer und eine Nahaufnahme, die nur
    das betroffene Bauteil zeigt (die Kontaktfläche ist sonst vom Gegenstück verdeckt).
    Rückgabe: (Pfad, größter Wert der Farbskala in der Anzeigeeinheit, [(Bild, Beschriftung)]) oder None."""
    import numpy as np
    import pyvista as pv
    from src.postprocessing import bericht as B
    from src.screenshot import ansicht_bild
    F = B._flaeche(fenster, KONTAKTDRUCK)
    if F is None:
        return None
    disp, _base, pd, part = F
    druck = np.asarray(pd[KONTAKTDRUCK], dtype=float) * UN.feld_faktor(KONTAKTDRUCK)
    if not np.isfinite(druck).any() or np.nanmax(druck) <= 1e-6:
        return None
    surf = getattr(fenster, "result_surface", None)
    if surf is not None and KONTAKTDRUCK in surf.point_data:
        netz = pv.PolyData(np.array(disp, dtype=float), np.array(surf.faces, copy=True))
    else:
        g = B._vox(fenster).copy()
        g.points = np.array(disp, dtype=float)
        netz = g.extract_surface()
        if "vtkOriginalPointIds" in netz.point_data:
            orig = np.asarray(netz.point_data["vtkOriginalPointIds"])
            druck, part = druck[orig], (part[orig] if part is not None else None)
    netz.point_data["_druck"] = np.nan_to_num(druck)
    voll = netz
    if part is not None:
        voll.point_data["_teil"] = np.asarray(part)
    rest = None
    if part is not None:
        part = np.asarray(part)
        netz.point_data["_teil"] = part
        wahl = part == part[int(np.nanargmax(druck))]
        eigen = netz.extract_points(wahl, adjacent_cells=False).extract_surface()
        if eigen.n_cells and (~wahl).any():
            rest = netz.extract_points(~wahl, adjacent_cells=False).extract_surface()
            netz = eigen
    normalen = netz.compute_normals(cell_normals=True, point_normals=False, auto_orient_normals=True)
    zellen = normalen.point_data_to_cell_data()
    flaeche = normalen.compute_cell_sizes(length=False, volume=False)["Area"]
    gewicht = flaeche * np.where(zellen.cell_data["_druck"] > 0.05 * netz.point_data["_druck"].max(), 1.0, 0.0)
    n = (normalen.cell_data["Normals"] * gewicht[:, None]).sum(axis=0)
    summe = float(gewicht.sum())
    schraeg = np.array([0.45, -0.55, 0.45])
    if summe > 0 and np.linalg.norm(n) / summe > 0.3:             # ebene bzw. einseitige Kontaktfläche: darauf blicken
        richtung = n / np.linalg.norm(n) + 0.5 * schraeg
    else:                                                          # umlaufender Kontakt (Bolzen, Ring): Schrägansicht
        richtung = np.array([1.0, -1.0, 0.8])
    richtung = richtung / np.linalg.norm(richtung)
    oben = (0, 1, 0) if abs(richtung[2]) > 0.9 else (0, 0, 1)
    pl = pv.Plotter(off_screen=True, window_size=list(groesse))
    try:
        pl.set_background("white")
        pl.add_axes(line_width=5, color="black")
        if rest is not None and rest.n_cells:
            pl.add_mesh(rest, color="lightgray", opacity=0.12, show_scalar_bar=False)
        pl.add_mesh(netz, scalars="_druck", cmap=B._cmap(KONTAKTDRUCK), clim=[0.0, float(netz.point_data["_druck"].max())],
                    scalar_bar_args=dict(title=" ", n_labels=0, vertical=False, position_x=0.2, position_y=0.03, width=0.6,
                                         height=0.07, label_font_size=22, title_font_size=8, color="black"))
        B._skala_zahlen(pl, 0.0, float(netz.point_data["_druck"].max()))
        pl.view_vector(tuple(richtung), viewup=oben)
        pl.camera.zoom(1.15)
        stellen = B._hotspots(fenster, feld=KONTAKTDRUCK)
        if stellen:
            B._rahmen_zeichnen(pl, stellen, float(stellen[0]["ausschnitt"]), klein[1] / klein[0])
        ansicht_bild(pl, pfad, scale=1)
        zur_uebersicht = np.asarray(pl.camera.position, dtype=float)
    finally:
        pl.close()
    nah = []
    hoch = float(voll.point_data["_druck"].max())
    for hs in stellen:
        ziel = f"{os.path.splitext(pfad)[0]}_{hs['nr']}.png"
        _kontakt_nahaufnahme(voll, hs, hoch, zur_uebersicht, ziel, klein)
        nah.append((ziel, f"Stelle {hs['nr']}: {_wert(hs['wert'], 'S')} (Einzelwert)"))
    return pfad, hoch, nah


def _kontakt_nahaufnahme(voll, hs, hoch, zur_uebersicht, pfad, klein):
    """Nahaufnahme einer Druckspitze: nur das Bauteil an dieser Stelle, Blick entlang seiner Flächennormale nach außen."""
    import numpy as np
    import pyvista as pv
    from src.postprocessing import bericht as B
    from src.screenshot import ansicht_bild
    p = np.asarray(hs["p"], dtype=float)
    netz = voll
    if "_teil" in voll.point_data:
        teil = np.asarray(voll.point_data["_teil"])
        nahe = np.argsort(np.linalg.norm(voll.points - p, axis=1))[:12]
        k = int(nahe[np.argmax(voll.point_data["_druck"][nahe])])        # an der Fuge liegen beide Bauteile: das mit Druck
        netz = voll.extract_points(teil == teil[k], adjacent_cells=False).extract_surface()
    breite = float(hs["ausschnitt"])
    n = netz.compute_normals(cell_normals=True, point_normals=False, auto_orient_normals=True)
    flaeche = netz.compute_cell_sizes(length=False, volume=False)["Area"]
    druck = netz.point_data_to_cell_data().cell_data["_druck"]
    mitte = netz.cell_centers().points
    gewicht = flaeche * druck * (np.linalg.norm(mitte - p, axis=1) < 0.25 * breite)
    richtung = (n.cell_data["Normals"] * gewicht[:, None]).sum(axis=0)
    zur_kamera = (zur_uebersicht - p) / (np.linalg.norm(zur_uebersicht - p) or 1.0)
    if np.linalg.norm(richtung) <= 1e-12:
        richtung = zur_kamera
    richtung = richtung / np.linalg.norm(richtung)
    richtung = richtung + 0.35 * np.array([0.45, -0.55, 0.45])          # leicht geneigt: Kanten und Relief erkennbar
    richtung = richtung / np.linalg.norm(richtung)
    dist = klein[1] / klein[0] * breite / (2.0 * np.tan(np.radians(15.0)))
    pl = pv.Plotter(off_screen=True, window_size=list(klein))
    try:
        pl.set_background("white")
        pl.add_axes(line_width=5, color="black")
        pl.add_mesh(netz, scalars="_druck", cmap=B._cmap(KONTAKTDRUCK), clim=[0.0, hoch],
                    scalar_bar_args=dict(title=" ", n_labels=0, vertical=False, position_x=0.2, position_y=0.03, width=0.6,
                                         height=0.07, color="black"))
        B._skala_zahlen(pl, 0.0, hoch, schrift=24)
        cam = pl.camera
        cam.view_angle = 30.0
        cam.focal_point = tuple(p)
        cam.position = tuple(p + richtung * dist)
        cam.up = (0.0, 0.0, 1.0) if abs(richtung[2]) < 0.95 else (0.0, 1.0, 0.0)
        pl.renderer.ResetCameraClippingRange()
        B._flaggen_setzen(pl, [(p, f"{hs['nr']}: Max {B._z(hs['wert'], 'S')} {UN.einheit('S')}", (0.85, 0.1, 0.1), (1, 1))], schrift=30)
        ansicht_bild(pl, pfad, scale=1)
        B._flaggen_weg(pl)
    finally:
        pl.close()


@contextlib.contextmanager
def _ohne_bildtitel():
    """Die Bilder des PDF-Berichts tragen links oben eine Überschrift; auf der Folie steht sie schon im Folientitel.
    Während des Zeichnens wird nur dieser Text (Name „titel“) weggelassen."""
    import pyvista as pv
    eigen = "add_text" in pv.Plotter.__dict__
    alt = pv.Plotter.add_text

    def neu(self, text, *a, **k):
        if k.get("name") == "titel":
            return None
        return alt(self, text, *a, **k)

    pv.Plotter.add_text = neu
    try:
        yield
    finally:
        if eigen:
            pv.Plotter.add_text = alt
        else:
            del pv.Plotter.add_text


def zuschneiden(pfad, rand=16):
    """Weißen Rand eines Bildes abschneiden, damit das Modell auf der Folie größer erscheint."""
    from PIL import Image, ImageChops
    with Image.open(pfad) as im:
        bild = im.convert("RGB")
    anders = ImageChops.difference(bild, Image.new("RGB", bild.size, (255, 255, 255))).convert("L")
    kasten = anders.point(lambda v: 255 if v > 8 else 0).getbbox()
    if kasten:
        bild.crop((max(kasten[0] - rand, 0), max(kasten[1] - rand, 0),
                   min(kasten[2] + rand, bild.width), min(kasten[3] + rand, bild.height))).save(pfad)


def _randbedingungsbild(daten, bilder, praefix, ziel):
    """Die Bilder „Randbedingungsart hervorgehoben“ nebeneinander (höchstens drei je Reihe) und ihre Namen in derselben
    Reihenfolge; (None, []) ohne solche Bilder."""
    from PIL import Image
    namen = sorted(k for k in bilder if k.startswith(praefix + "rb_"))
    if not namen:
        return None, []
    texte = []
    for k in namen:
        art = k[len(praefix) + 3:]
        rs = [r for r in daten["rb"] if r["art"] == art and r["aktiv"] and r["wirkt"]]
        if not rs:
            texte.append(art)
        elif rs[0]["typ"] == "support":
            texte.append("Lager (" + ", ".join(dict.fromkeys(str(r["display"] or r["subtype"]) for r in rs)) + ")")
        else:                                                # Werte stehen auf der Folie davor
            texte.append(_TYP.get(rs[0]["typ"], rs[0]["typ"]))
    teile = [Image.open(bilder[k]).convert("RGB") for k in namen]
    spalten = min(len(teile), 3)
    zeilen = (len(teile) + spalten - 1) // spalten
    b, h = max(i.width for i in teile), max(i.height for i in teile)
    bild = Image.new("RGB", (spalten * b + (spalten - 1) * 30, zeilen * h + (zeilen - 1) * 30), (255, 255, 255))
    for n, i in enumerate(teile):
        bild.paste(i, ((n % spalten) * (b + 30) + (b - i.width) // 2, (n // spalten) * (h + 30) + (h - i.height) // 2))
    bild.save(ziel)
    return ziel, texte


def sammle_faelle(fenster, ordner, fortschritt=None):
    """Je gerechnetem Lastfall {nr, titel, daten, bilder, praefix, faktor, kontaktbild}; das Fenster zeigt danach wieder
    den vorher gewählten Lastfall. Kein oder veraltetes Ergebnis → `bericht.BerichtFehler`."""
    from src.postprocessing import bericht as B
    alle = ({k: None for k in fenster.praezise_ergebnis.lastfaelle} if B._praez(fenster)
            else getattr(fenster, "load_case_results", None) or {})
    ks = sorted(alle) if len(alle) > 1 else [None]
    combo = fenster.load_case_combo
    vorher = combo.currentIndex()
    faelle = []
    try:
        for k in ks:
            if k is not None:
                combo.setCurrentIndex(combo.findData(k))
            daten = B.sammle(fenster)
            pre = f"lf{k}_" if k is not None else ""
            with _ohne_bildtitel():
                bi = B.bilder(fenster, ordner, fortschritt, groesse=BILDGROESSE, hot=daten["kritisch"], praefix=pre, basis=True)
            kontakt, feldmax, kontakt_nah = None, None, []
            if daten.get("kontaktkraefte"):
                try:
                    fenster._bericht_faktor = 1                  # N201: wahre Verformung, nicht überhöht
                    kontakt, feldmax, kontakt_nah = kontaktbild(fenster, os.path.join(ordner, f"{pre}kontakt.png")) or (None, None, [])
                except Exception as e:                           # noqa: BLE001 – Zusatzbild, der Bericht entsteht trotzdem
                    print(f"Kontaktbild für die PowerPoint nicht erstellt: {e}")
                finally:
                    if hasattr(fenster, "_bericht_faktor"):
                        del fenster._bericht_faktor
            sicher, stellen = {}, []
            if any(r.get("re") is not None for r in daten.get("nachweis") or []):   # Nahaufnahmen der kleinsten Sicherheit
                hots = {}
                with _ohne_bildtitel():
                    sicher = B.bilder(fenster, ordner, fortschritt, groesse=BILDGROESSE, groessen=[B.SAFETY_NAME],
                                      praefix=pre + "s_", hots_out=hots, basis=False)
                stellen = hots.get(B.SAFETY_NAME) or []
            exact = {}
            if daten.get("praezise"):                            # Bilder des Exact-Abschnitts (Kraft-Weg, Kennlinie …)
                unterordner = os.path.join(ordner, pre + "pz")
                try:
                    os.makedirs(unterordner, exist_ok=True)
                    with _ohne_bildtitel():
                        exact = B._praezise_bilder_fenster(fenster, unterordner)
                except Exception as e:                           # noqa: BLE001 – Zusatz, der Bericht entsteht trotzdem
                    print(f"Exact-Bilder für die PowerPoint nicht erstellt: {e}")
            for name, p in list(bi.items()) + list(sicher.items()) + list(exact.items()) + [("kontakt", kontakt)]:
                if p and not re.search(r"krit_\d+$", name):       # Nahaufnahmen behalten ihr gemeinsames Format
                    zuschneiden(p)
            fall = {"nr": k, "titel": fenster._load_case_title(k) if k is not None else "", "daten": daten,
                    "bilder": bi, "praefix": pre, "faktor": 1, "kontaktbild": kontakt,
                    "exact_bilder": exact, "kontakt_feldmax": feldmax,
                    "kontakt_nah": kontakt_nah, "sicher_bilder": sicher, "sicher_stellen": stellen}
            fall["rb_bild"], fall["rb_namen"] = _randbedingungsbild(daten, bi, pre, os.path.join(ordner, pre + "rb_alle.png"))
            if k is not None:                                    # Werte dieses Lastfalls aus der Lastfall-Tabelle
                fall["werte"] = {b.get("key"): fenster._wert_text(b, k) for b in fenster.bcs if b.get("type") in fenster.LOAD_TYPES}
                g = getattr(fenster, "gravity_load_cases", None) or {}
                fall["schwerkraft_wirkt"] = bool(float(g.get(str(int(k)), 1.0)))
            faelle.append(fall)
    finally:
        if vorher >= 0 and combo.currentIndex() != vorher:
            combo.setCurrentIndex(vorher)
            try:
                fenster._refresh_result_overlays()
            except Exception:                                    # noqa: BLE001 – nur Fähnchen
                pass
    return faelle


def erstelle(fenster, pfad, vorlage=None, fortschritt=None, bilder_ordner=None):
    """Gesamtablauf: Vorlage wählen (`vorlage` = eigene Datei oder None), Daten und Bilder sammeln, Folien schreiben.
    Rückgabe: dict pptx, folien, vorlage, meldung (Rückfall auf die mitgelieferte Vorlage), bilder, dauer_s."""
    t0 = time.time()
    _pptx()
    datei, meldung = waehle_vorlage(vorlage)
    with tempfile.TemporaryDirectory(prefix="bericht_pptx_") as tmp:
        faelle = sammle_faelle(fenster, bilder_ordner or tmp, fortschritt)
        plan = folien_plan(faelle)
        if fortschritt:
            fortschritt("Folien schreiben", 1, 1)
        n = schreibe(plan, pfad, datei, titel=f"Rechenbericht – {faelle[0]['daten']['projekt']}")
    return {"pptx": pfad, "folien": n, "vorlage": datei, "meldung": meldung,
            "bilder": sum(len(f["bilder"]) + bool(f["kontaktbild"]) for f in faelle), "dauer_s": time.time() - t0}
