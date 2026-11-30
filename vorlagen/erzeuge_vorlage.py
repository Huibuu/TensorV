"""Erzeugt die mitgelieferte PowerPoint-Vorlage `vorlagen/TensorV_Bericht.pptx` (PP1) – reproduzierbar aus diesem Skript.

Aufbau: Folienformat 16:9, Schrift Calibri, Farben als Designfarben (Akzent wie das Programm), ein Folienmaster mit
acht Layouts und benannten Platzhaltern. `src/bericht_pptx.py` findet Layouts und Platzhalter allein über diese Namen
(`LAYOUTS` dort). Grundgerüst ist die Standardvorlage von python-pptx (MIT-Lizenz).

Aufruf: venv\\Scripts\\python.exe vorlagen\\erzeuge_vorlage.py [Zieldatei]"""
import datetime
import os
import sys

from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import nsdecls, qn
from pptx.oxml import parse_xml
from pptx.util import Mm

HIER = os.path.dirname(os.path.abspath(__file__))
ZIEL = os.path.join(HIER, "TensorV_Bericht.pptx")

BREITE, HOEHE = 12192000, 6858000          # 16:9 (338,7 mm x 190,5 mm)

# Designfarben: dk1/lt1 Text/Grund, accent1 = Programmakzent (Rapid), accent2 = Akzent des Modus Exact
FARBEN = {"dk1": "000000", "lt1": "FFFFFF", "dk2": "1F2A37", "lt2": "F3F4F6", "accent1": "0078D4", "accent2": "7C3AED",
          "accent3": "2E7D32", "accent4": "F9A825", "accent5": "C62828", "accent6": "5C6B7A", "hlink": "0563C1",
          "folHlink": "954F72"}
SCHRIFT = "Calibri"

# Layouts: (Name, Art, [(Platzhaltername, Typ, idx, x, y, Breite, Höhe [mm], Schriftgröße [pt], Optionen)])
_TITEL = ("Titel", "title", 0, 12, 6, 268, 18, 28, {"anker": "ctr", "fett": True})
LAYOUTS = [
    ("Titel", "title", [
        ("Titel", "ctrTitle", 0, 22, 45, 296, 42, 40, {"anker": "b", "fett": True}),
        ("Untertitel", "subTitle", 1, 22, 92, 296, 16, 22, {"farbe": "accent1"}),
        ("Angaben", "body", 2, 22, 118, 296, 45, 16, {})]),
    ("Abschnitt", "secHead", [
        ("Titel", "title", 0, 22, 62, 296, 38, 36, {"anker": "b", "fett": True}),
        ("Untertitel", "body", 1, 22, 106, 296, 30, 18, {"farbe": "accent1"})]),
    ("Bild groß", "cust", [
        _TITEL,
        ("Bild", "pic", 10, 12, 27, 315, 144, 14, {}),
        ("Unterschrift", "body", 11, 12, 173, 295, 13, 14, {})]),
    ("Bild und Text", "cust", [
        _TITEL,
        ("Bild", "pic", 10, 9, 28, 212, 150, 14, {}),
        ("Text", "body", 12, 226, 32, 104, 142, 16, {"punkte": True})]),
    ("Tabelle", "cust", [
        _TITEL,
        ("Tabelle", "tbl", 13, 12, 30, 315, 108, 14, {}),
        ("Unterschrift", "body", 11, 12, 146, 295, 36, 12, {})]),
    ("Bewertung", "cust", [
        _TITEL,
        ("Ampel", "body", 14, 12, 31, 92, 38, 24, {"anker": "ctr", "fett": True, "mitte": True}),
        ("Text", "body", 12, 112, 31, 215, 38, 18, {"anker": "ctr"}),
        ("Tabelle", "tbl", 13, 12, 80, 315, 96, 14, {})]),
    ("Bild mit Nahaufnahmen", "cust", [
        _TITEL,
        ("Bild", "pic", 10, 8, 27, 214, 144, 14, {}),
        ("Nahaufnahmen", "body", 15, 226, 27, 108, 148, 12, {"mitte": True}),
        ("Unterschrift", "body", 11, 12, 173, 295, 13, 14, {})]),
    ("Text", "cust", [
        _TITEL,
        ("Text", "body", 12, 12, 28, 315, 98, 13, {"punkte": True}),
        ("Unterschrift", "body", 11, 12, 128, 297, 56, 10, {})]),
]


def _emu(mm):
    return int(Mm(mm))


def _platzhalter(nr, name, typ, idx, x, y, b, h, pt, opt):
    ph = '<p:ph' + (f' type="{typ}"' if typ else '') + (f' idx="{idx}"' if idx else '') + '/>'
    anker = opt.get("anker", "t")
    punkte = opt.get("punkte")
    absatz = ('marL="228600" indent="-228600"' if punkte else 'marL="0" indent="0"') + (' algn="ctr"' if opt.get("mitte") else ' algn="l"')
    zeichen = '<a:buChar char="•"/>' if punkte else '<a:buNone/>'
    farbe = f'<a:solidFill><a:schemeClr val="{opt["farbe"]}"/></a:solidFill>' if opt.get("farbe") else ""
    fett = ' b="1"' if opt.get("fett") else ' b="0"'
    abstand = '<a:spcBef><a:spcPts val="600"/></a:spcBef>' if punkte else '<a:spcBef><a:spcPts val="0"/></a:spcBef>'
    return parse_xml(
        f'<p:sp {nsdecls("p", "a", "r")}>'
        f'<p:nvSpPr><p:cNvPr id="{nr}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{_emu(x)}" y="{_emu(y)}"/><a:ext cx="{_emu(b)}" cy="{_emu(h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="square" anchor="{anker}"><a:normAutofit/></a:bodyPr>'
        f'<a:lstStyle><a:lvl1pPr {absatz}>{abstand}{zeichen}<a:defRPr sz="{pt * 100}"{fett}>{farbe}</a:defRPr></a:lvl1pPr></a:lstStyle>'
        f'<a:p><a:r><a:rPr lang="de-DE" dirty="0"/><a:t>{name}</a:t></a:r></a:p></p:txBody></p:sp>')


def _balken():
    """Schmaler Akzentstreifen am linken Rand (liegt auf dem Master, gilt für alle Folien)."""
    return parse_xml(
        f'<p:sp {nsdecls("p", "a", "r")}><p:nvSpPr><p:cNvPr id="4" name="Akzentstreifen"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{_emu(4)}" cy="{HOEHE}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="accent1"/></a:solidFill>'
        f'<a:ln><a:noFill/></a:ln></p:spPr></p:sp>')


def _seitenzahl():
    return parse_xml(
        f'<p:sp {nsdecls("p", "a", "r")}><p:nvSpPr><p:cNvPr id="5" name="Seitenzahl"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{_emu(312)}" y="{_emu(180)}"/><a:ext cx="{_emu(22)}" cy="{_emu(8)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="none" lIns="0" rIns="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="r"/>'
        f'<a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="de-DE" sz="1000">'
        f'<a:solidFill><a:schemeClr val="accent6"/></a:solidFill></a:rPr><a:t>‹Nr.›</a:t></a:fld></a:p></p:txBody></p:sp>')


def _leere_formen(baum):
    for kind in list(baum):
        if kind.tag in (qn("p:sp"), qn("p:pic"), qn("p:graphicFrame"), qn("p:grpSp"), qn("p:cxnSp")):
            baum.remove(kind)


def _design(prs):
    """Farb- und Schriftschema des Designs setzen."""
    teil = prs.slide_master.part.part_related_by(RT.THEME)
    wurzel = etree.fromstring(teil.blob)
    wurzel.set("name", "TensorV")
    schema = wurzel.find(f'{qn("a:themeElements")}/{qn("a:clrScheme")}')
    schema.set("name", "TensorV")
    for name, wert in FARBEN.items():
        knoten = schema.find(qn("a:" + name))
        for kind in list(knoten):
            knoten.remove(kind)
        etree.SubElement(knoten, qn("a:srgbClr"), val=wert)
    schriften = wurzel.find(f'{qn("a:themeElements")}/{qn("a:fontScheme")}')
    schriften.set("name", "TensorV")
    for art in ("a:majorFont", "a:minorFont"):
        schriften.find(f'{qn(art)}/{qn("a:latin")}').set("typeface", SCHRIFT)
    teil._blob = etree.tostring(wurzel, xml_declaration=True, encoding="UTF-8", standalone=True)


def _master(prs):
    master = prs.slide_master
    baum = master._element.find(f'{qn("p:cSld")}/{qn("p:spTree")}')
    _leere_formen(baum)
    baum.append(_platzhalter(2, "Titel", "title", 0, 12, 6, 268, 18, 28, {"anker": "ctr", "fett": True}))
    baum.append(_platzhalter(3, "Text", "body", 1, 12, 30, 315, 145, 18, {"punkte": True}))
    baum.append(_balken())
    baum.append(_seitenzahl())
    titelstil = master._element.find(f'{qn("p:txStyles")}/{qn("p:titleStyle")}/{qn("a:lvl1pPr")}')
    titelstil.set("algn", "l")
    zeichen = titelstil.find(qn("a:defRPr"))
    zeichen.set("sz", "2800")
    for kind in zeichen.findall(qn("a:solidFill")):
        zeichen.remove(kind)
    fuellung = etree.Element(qn("a:solidFill"))
    etree.SubElement(fuellung, qn("a:schemeClr"), val="tx2")
    zeichen.insert(0, fuellung)


def baue(ziel=ZIEL):
    prs = Presentation()
    prs.slide_width, prs.slide_height = BREITE, HOEHE
    _design(prs)
    _master(prs)
    layouts = list(prs.slide_layouts)
    for ueberzaehlig in layouts[len(LAYOUTS):]:
        prs.slide_layouts.remove(ueberzaehlig)
    for layout, (name, art, platzhalter) in zip(layouts, LAYOUTS):
        el = layout._element
        el.set("type", art)
        if art == "cust":
            el.set("preserve", "1")
        csld = el.find(qn("p:cSld"))
        csld.set("name", name)
        baum = csld.find(qn("p:spTree"))
        _leere_formen(baum)
        for nr, p in enumerate(platzhalter, start=2):
            baum.append(_platzhalter(nr, *p))
    k = prs.core_properties
    k.title, k.author, k.last_modified_by, k.subject = "TensorV Berichtsvorlage", "TensorV", "TensorV", "Vorlage für den Bericht als PowerPoint"
    k.keywords, k.comments, k.category = "", "", ""
    k.revision = 1
    k.created = k.modified = datetime.datetime(2026, 11, 25, 0, 0, 0)
    prs.save(ziel)
    return ziel


if __name__ == "__main__":
    print("Vorlage geschrieben:", baue(sys.argv[1] if len(sys.argv) > 1 else ZIEL))
