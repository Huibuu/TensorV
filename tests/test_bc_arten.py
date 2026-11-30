# testart: cpu
"""Kennungen der Randbedingungen (Paket A1, Doku 11 „Kennungen“).
Aufruf: venv/Scripts/python.exe tests/test_bc_arten.py

Prüft: jede Auswahl der Oberfläche (Last-/Lagerdialog, früherer Pinned-Text) → genau eine Kennung; Anzeigetexte und
Einheiten; alle Projektdateien des Repositorys → jede Randbedingung hat eine Kennung; Anlegen → Speichern → Laden
(Rundlauf, Altprojekt ohne „art“, unbekannter Text → Meldung statt stiller Standardwert, widersprüchliche Kennung).
Ab A2 fragt der Solver nur die Kennung ab; Abschnitt 8 rechnet (GPU): Scharnier = Fest, Gelenk bleibt Gelenk,
geänderte Anzeigetexte bei gleicher Kennung → Rechnung unverändert, Kennung passt nicht zum Typ → Fehler.
"""
import copy
import glob
import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

app = QApplication(sys.argv)
import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
from src import units as UN
from src.bc_arten import (ALTE_ARTEN_FERNPUNKT, migriere as bc_migriere, Art, BCArtFehler, LAGERARTEN, LASTARTEN, VERSCHIEBUNGSARTEN, WAERMEARTEN, TEXTE, anzeige_text, art_aus_text,
                          art_von_bc, typ_von_art, temperatur_bc, temperatur_laden, temperatur_speichern)
from src.geometry.importer import face_to_polydata

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


# ---------------------------------------------------------------------------------------------------------------------
# 1) Menüeinträge → genau eine Kennung (Reihenfolge wie FORCE_TYPES / SUPPORT_TYPES)
# LG2: „Remote-Kraft“ und „Starre Kopplung“ sind keine Menüeinträge mehr, dafür die Fernpunkt-Last;
# „Gelenk Punkt/Achse“ sind keine Lagerarten im Menü mehr (Fernpunkt / Gelenk mit Vorlagen). Alte Projekte: Abschnitt 5b
FORCE_ERWARTET = (Art.KRAFT_NORMAL, Art.KRAFT_VEKTOR, Art.DRUCK, Art.MOMENT, Art.VERSCHIEBUNG_NORMAL,
                  Art.VERSCHIEBUNG_VEKTOR, Art.SCHRAUBE, Art.LAGERLAST, Art.FERNPUNKT_LAST, Art.PUNKTLAST, Art.KANTENLAST)
# „Scharnier/Pinned“ seit A2 nicht mehr im Menü (wirkte wie Fest, Entscheid); Altprojekte: Abschnitt 5
SUPPORT_ERWARTET = (Art.FEST, Art.GLEITEND, Art.ZYLINDER, Art.ELASTISCH,
                    Art.FERNPUNKT)                                  # RP1 (N20)/LG2: Fernpunkt / Gelenk, sechs Richtungen wählbar
# VK1 (N13): der letzte Eintrag „Kraft Betrag + Richtung“ ist eine Eingabehilfe – gespeichert wird „Kraft Vektor“ (Index 1), er kommt
# nie als Text einer Randbedingung vor (test_vk1). Die 11 speicherbaren Arten stehen davor.
FORCE_SPEICHER = M.FORCE_TYPES[:len(FORCE_ERWARTET)]
check("Lastmenü: Anzahl wie erwartet (11 speicherbare Arten + Eingabehilfe Betrag + Richtung = 12 Einträge)",
      len(FORCE_SPEICHER) == len(FORCE_ERWARTET) and len(M.FORCE_TYPES) == len(FORCE_ERWARTET) + 1
      and M.FORCE_TYPES[len(FORCE_ERWARTET)] == "Kraft Betrag + Richtung (N)", f"{len(M.FORCE_TYPES)}")
check("Lagermenü: 5 Einträge (LG2), Menüs zusammen 17 statt 20", len(M.SUPPORT_TYPES) == len(SUPPORT_ERWARTET) == 5
      and len(M.FORCE_TYPES) + len(M.SUPPORT_TYPES) == 17, f"{len(M.SUPPORT_TYPES)} + {len(M.FORCE_TYPES)}")
fehler = []
for i, text in enumerate(FORCE_SPEICHER):
    typ = "displacement" if i in (4, 5) else "force"                  # wie on_apply_force
    try:
        a = art_aus_text(typ, text, load_point=[0, 0, 0] if i == M.FORCE_POINT_IDX else None,
                         load_edge=[[0, 0, 0]] if i == M.FORCE_EDGE_IDX else None)
        if a is not FORCE_ERWARTET[i] or typ_von_art(a) != typ:
            fehler.append(f"{text} → {a}")
    except BCArtFehler as e:
        fehler.append(str(e))
    # ohne Punkt-/Kantenangabe gilt der Text allein
    if art_aus_text(typ, text) is not FORCE_ERWARTET[i]:
        fehler.append(f"{text} (nur Text) → {art_aus_text(typ, text)}")
check("Lastdialog: jeder Eintrag → genau die erwartete Kennung (mit und ohne Punkt-/Kantenangabe)", not fehler, fehler)
fehler = []
for i, text in enumerate(M.SUPPORT_TYPES):
    a = art_aus_text("support", text)
    if a is not SUPPORT_ERWARTET[i] or typ_von_art(a) != "support":
        fehler.append(f"{text} → {a}")
check("Lagerdialog: jeder Eintrag → genau die erwartete Kennung", not fehler, fehler)
alt = art_aus_text("support", "Scharnier/Pinned (XYZ gesperrt, Rot frei)")
check("früherer Pinned-Text → Scharnier (wie Fest, kein Gelenk)", alt is Art.SCHARNIER, alt)
check("Schwerkraft", art_aus_text("gravity", None) is Art.SCHWERKRAFT and typ_von_art(Art.SCHWERKRAFT) == "gravity")
check("Temperatur (W1): Kennung, Typ und Hilfen", art_aus_text("temperature", None) is Art.TEMPERATUR
      and typ_von_art(Art.TEMPERATUR) == "temperature"
      and temperatur_laden(json.loads(json.dumps(temperatur_speichern(temperatur_bc(1, 50.0, lastfaelle={1: 0, 2: 1})))))
      == temperatur_bc(1, 50.0, lastfaelle={1: 0, 2: 1}))
check("Verschiebungsfeld des Submodells", art_aus_text("displacement", "Verschiebungsfeld (Grobrechnung)") is Art.VERSCHIEBUNGSFELD)
check("Kennung ist ein String (str-basiert, JSON-fähig)", isinstance(Art.FEST, str) and json.dumps(Art.FEST) == '"fest"'
      and Art("druck") is Art.DRUCK)
check("Mengen: Lager/Last/Verschiebung sind getrennt und vollständig",
      (LAGERARTEN | LASTARTEN | VERSCHIEBUNGSARTEN | WAERMEARTEN) == set(Art) - {Art.SCHWERKRAFT, Art.TEMPERATUR}   # global: W1
      and not (LAGERARTEN & LASTARTEN) and not (LAGERARTEN & VERSCHIEBUNGSARTEN) and not (LASTARTEN & VERSCHIEBUNGSARTEN)
      and not (WAERMEARTEN & (LAGERARTEN | LASTARTEN | VERSCHIEBUNGSARTEN)))                       # Wärme (TM1) ist eine eigene Menge
check("Tabelle TEXTE: Menütexte stimmen mit main.py überein",
      [TEXTE[a] for a in FORCE_ERWARTET] == FORCE_SPEICHER and [TEXTE[a] for a in SUPPORT_ERWARTET] == M.SUPPORT_TYPES)
check("jede Kennung hat Text und Typ", all(a in TEXTE and typ_von_art(a) for a in Art))

# ---------------------------------------------------------------------------------------------------------------------
# 2) Anzeigetext: wie die Menüs der Oberfläche in jedem Einheitensystem
systeme = [dict(UN.STANDARD), {"laenge": "m", "kraft": "kN", "spannung": "GPa", "moment": "Nmm"},
           {"laenge": "m", "kraft": "N", "spannung": "MPa", "moment": "Nm"}]
fehler = []
try:
    for s in systeme:
        UN.setze(s)
        for a in Art:
            if anzeige_text(a) != M.typ_anzeigename(TEXTE[a]):
                fehler.append(f"{s} {a}: {anzeige_text(a)!r} ≠ {M.typ_anzeigename(TEXTE[a])!r}")
    UN.setze(systeme[1])
    gemischt = anzeige_text(Art.DRUCK) == "Druck (GPa)" and anzeige_text(Art.MOMENT) == "Drehmoment Vektor (Nmm)"
    ohne = anzeige_text(Art.DRUCK, einheiten=False) == "Druck (MPa)"
finally:
    UN.zuruecksetzen()
check("anzeige_text = Menüanzeige in drei Einheitensystemen", not fehler, fehler)
check("anzeige_text: Einheit folgt units.py, ohne Einheiten Schlüsseltext", gemischt and ohne)

# ---------------------------------------------------------------------------------------------------------------------
# 3) unbekannter Text → Ausnahme mit Text (kein stiller Standardwert)
for typ, text in (("force", "Etwas ganz anderes"), ("support", "Irgendwas"), ("displacement", "Weg"), ("xyz", "Fest"),
                  ("support", ""), ("force", None)):
    try:
        art_aus_text(typ, text)
        check(f"unbekannt ({typ}, {text!r}) → Ausnahme", False, "keine Ausnahme")
    except BCArtFehler as e:
        check(f"unbekannt ({typ}, {text!r}) → Ausnahme mit Text", str(typ) in str(e) and str(text or "") in str(e), str(e))

# ---------------------------------------------------------------------------------------------------------------------
# 4) alle Projektdateien des Repositorys: jede Randbedingung → eine Kennung, Typ passt
projekte = sorted(p for p in glob.glob(os.path.join(ROOT, "**", "*.json"), recursive=True)
                  if not any(t in p for t in ("venv", "varianten", "referenz", "node_modules", "screenshots")))
n_proj = n_bc = 0
fehler = []
for p in projekte:
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        continue
    if not isinstance(d, dict) or "bcs" not in d:
        continue
    n_proj += 1
    for b in d["bcs"]:
        n_bc += 1
        try:
            a = art_aus_text(b["type"], b.get("subtype"), b.get("load_point"), b.get("load_edge"))
            if typ_von_art(a) != b["type"]:
                fehler.append(f"{os.path.basename(p)}: {b.get('subtype')} → {a}")
        except BCArtFehler as e:
            fehler.append(f"{os.path.basename(p)}: {e}")
check("alle Projektdateien: jede Randbedingung hat eine Kennung", n_proj >= 30 and n_bc >= 100 and not fehler,
      f"{n_proj} Projekte, {n_bc} Randbedingungen {fehler[:3]}")

# ---------------------------------------------------------------------------------------------------------------------
# 5) Oberfläche: Anlegen → Speichern → Laden
work = tempfile.mkdtemp(prefix="fem_bcart_")
messages = []
for name in ("warning", "critical", "information"):
    setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: messages.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
dialog = {}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (dialog["save"], ""))

from build123d import Box, Cylinder, Pos, export_step
platte = Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10)
step_path = os.path.join(work, "platte.step")
export_step(platte, step_path)

w = M.MainWindow()
w.on_import_cad(step_path)
faces = w.cad_parts[0]["shape"].faces()
f_ebene = min(faces, key=lambda f: f.center().X)
f_loch = [f for f in faces if "CYLINDER" in str(f.geom_type).upper()][0]


def eintrag(f):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}


EXTRA = {Art.ZYLINDER: {"cyl_lock": ["radial", "axial"]}, Art.ELASTISCH: {"bedding": 5.0},
         Art.GELENK_PUNKT: {"hinge_point": [1.0, 2.0, 3.0]}, Art.GELENK_ACHSE: {"hinge_axis": [0.0, 0.0, 1.0]},
         Art.FERNLAST: {"remote_point": [0.0, 0.0, 50.0], "remote_moment": [0.0, 0.0, 0.0]},
         Art.FERNPUNKT_LAST: {"remote_point": [0.0, 0.0, 50.0], "remote_moment": [0.0, 0.0, 0.0]},
         Art.STARRE_KOPPLUNG: {"remote_point": [0.0, 0.0, 50.0], "remote_moment": [0.0, 0.0, 0.0]},
         Art.PUNKTLAST: {"load_point": [-50.0, 0.0, 0.0]}, Art.KANTENLAST: {"load_edge": [[-50.0, 0.0, 0.0], [-50.0, 1.0, 0.0]]}}
WERT = {Art.KRAFT_NORMAL: 10.0, Art.DRUCK: 2.0, Art.SCHRAUBE: 500.0, Art.VERSCHIEBUNG_NORMAL: 0.1}
ANGELEGT = []                         # (erwartete Art, Text)
for text in M.SUPPORT_TYPES:
    a = art_aus_text("support", text)
    w._apply_bc_to_selection("support", text, "", text, override_faces=[eintrag(f_ebene)], extra=EXTRA.get(a))
    ANGELEGT.append((a, text))
for i, text in enumerate(FORCE_SPEICHER):
    typ = "displacement" if i in (4, 5) else "force"
    a = FORCE_ERWARTET[i]
    wert = WERT.get(a, [1.0, 2.0, 3.0])
    w._apply_bc_to_selection(typ, text, wert, M.bc_display_text(typ, text, wert), override_faces=[eintrag(f_loch)],
                             extra=EXTRA.get(a))
    ANGELEGT.append((a, text))
check("Anlegen: jede Randbedingung trägt eine Kennung, passend zum Menütext",
      len(w.bcs) == len(ANGELEGT) and all(b.get("art") is a for b, (a, _t) in zip(w.bcs, ANGELEGT)),
      [(b.get("art"), a) for b, (a, _t) in zip(w.bcs, ANGELEGT) if b.get("art") is not a])
check("Anlegen: Kennung ist ein Art-Wert und Typ passt", all(isinstance(b["art"], Art) and typ_von_art(b["art"]) == b["type"] for b in w.bcs))

# Speichern: „art“ zusätzlich zum Text, alte Felder bleiben
datei = os.path.join(work, "projekt", "p.json")
os.makedirs(os.path.dirname(datei))
daten = w._collect_project_data(step_path)
check("Speichern: „art“ je Randbedingung als Text, alter Text und alle bisherigen Felder bleiben",
      all(b["art"] == a.value and b["subtype"] == t and {"type", "subtype", "value", "hashes", "key", "display", "active"} <= set(b)
          for b, (a, t) in zip(daten["bcs"], ANGELEGT)), [b.get("art") for b in daten["bcs"]][:4])
check("Speichern: JSON-fähig", len(json.dumps(daten["bcs"])) > 100)


def lade(bcs_daten, name):
    """Projekt mit diesen Randbedingungen schreiben und in ein frisches Fenster laden."""
    d = copy.deepcopy(daten)
    d["bcs"] = bcs_daten
    d["pitch"] = None
    pfad = os.path.join(work, "projekt", name)
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    shutil.copy(step_path, os.path.join(work, "projekt", "platte.step"))
    d["cad_path"] = os.path.join(work, "projekt", "platte.step")
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    w2 = M.MainWindow()
    messages.clear()
    w2.load_project_file(pfad)
    return w2


w2 = lade(copy.deepcopy(daten["bcs"]), "rundlauf.json")
check("Rundlauf: alle Randbedingungen geladen, gleiche Kennungen in gleicher Reihenfolge",
      [b.get("art") for b in w2.bcs] == [a for a, _t in ANGELEGT] and len(w2.bcs) == len(ANGELEGT),
      f"{len(w2.bcs)} von {len(ANGELEGT)}")
check("Rundlauf: ohne Meldung", not messages, messages)

# Altprojekt: ohne „art“ → aus dem Text
alt_daten = [{k: v for k, v in b.items() if k != "art"} for b in copy.deepcopy(daten["bcs"])]
w3 = lade(alt_daten, "alt.json")
check("Altprojekt ohne „art“: Kennung wird aus dem Text abgeleitet",
      [b.get("art") for b in w3.bcs] == [a for a, _t in ANGELEGT] and not messages, messages)

# unbekannter Text → Meldung, Randbedingung nicht stillschweigend übernommen
unb = copy.deepcopy(daten["bcs"])
unb[0]["subtype"] = "Gibt es nicht (Test)"
unb[0].pop("art", None)
w4 = lade(unb, "unbekannt.json")
check("unbekannter Text: Meldung mit dem Text, Randbedingung wird nicht still übernommen",
      len(w4.bcs) == len(ANGELEGT) - 1 and any("Gibt es nicht (Test)" in str(m) for m in messages), messages)

# Kennung und Text widersprechen sich → Meldung; Text gilt (der Solver wertet in A1 den Text aus)
wid = copy.deepcopy(daten["bcs"])
wid[0]["art"] = "druck"
w5 = lade(wid, "widerspruch.json")
check("widersprüchliche Kennung: Meldung, Kennung aus dem Text", w5.bcs[0].get("art") is ANGELEGT[0][0]
      and any("widerspr" in str(m).lower() for m in messages), messages)

# unbekannter Kennungswert → Meldung, Kennung aus dem Text
unk = copy.deepcopy(daten["bcs"])
unk[0]["art"] = "gibt_es_nicht"
w6 = lade(unk, "unbekannte_art.json")
check("unbekannter Kennungswert: Meldung, Kennung aus dem Text", w6.bcs[0].get("art") is ANGELEGT[0][0]
      and any("gibt_es_nicht" in str(m) for m in messages), messages)

# Bearbeiten (neuer Text für dieselbe Randbedingung) setzt die Kennung neu
bc0 = w.bcs[0]
w._apply_bc_to_selection("support", TEXTE[Art.GLEITEND], "", TEXTE[Art.GLEITEND], override_faces=bc0["face_entries"],
                         existing_key=bc0["key"])
check("Bearbeiten: neue Auswahl → neue Kennung", w.bcs[0]["art"] is Art.GLEITEND and len(w.bcs) == len(ANGELEGT), w.bcs[0]["art"])

# 5b) LG2: Gelenk Punkt/Achse, Starre Kopplung und Remote-Kraft gibt es nicht mehr im Menü. Alte Projekte laden als Fernpunkt bzw.
# Fernpunkt-Last (eine Meldung, nicht blockierend); über die Python-Schnittstelle angelegt, kommt dasselbe heraus.
ALT_FALLE = [("support", Art.GELENK_PUNKT, Art.FERNPUNKT, {"hinge_point": [1.0, 2.0, 3.0]}, "Gelenk (Kugel)"),
             ("support", Art.GELENK_ACHSE, Art.FERNPUNKT, {"hinge_axis": [0.0, 0.0, 1.0]}, "Gelenk (Achse)"),
             ("force", Art.STARRE_KOPPLUNG, Art.FERNPUNKT_LAST, EXTRA[Art.STARRE_KOPPLUNG], None),
             ("force", Art.FERNLAST, Art.FERNPUNKT_LAST, EXTRA[Art.FERNLAST], None)]
alt_bcs = []
n0_ = len(w.bcs)
for typ_, a_alt, a_neu, extra_, kurz_ in ALT_FALLE:
    wert_ = "" if typ_ == "support" else [0.0, 0.0, -100.0]
    w._apply_bc_to_selection(typ_, TEXTE[a_alt], wert_, "x", override_faces=[eintrag(f_loch)], extra=dict(extra_))
    alt_bcs.append((w.bcs[-1], a_neu, kurz_))
check("alte Arten über die Schnittstelle angelegt → Fernpunkt bzw. Fernpunkt-Last (Kennung, Text, kurzer Baumtext)",
      all(b["art"] is a_neu and b["subtype"] == TEXTE[a_neu] and (k_ is None or b["display"] == k_) for b, a_neu, k_ in alt_bcs),
      [(b["art"].value, b["subtype"][:20], b["display"]) for b, _a, _k in alt_bcs])
check("Gelenk (Achse) mit Achse → Fernpunkt mit Achsensystem, nur Drehung 1 frei; Remote-Kraft → nachgiebig",
      alt_bcs[1][0]["rp_gesperrt"] == [True, True, True, False, True, True] and alt_bcs[1][0].get("rp_achsen") is not None
      and alt_bcs[0][0]["rp_gesperrt"] == [True, True, True, False, False, False]
      and alt_bcs[3][0].get("rp_kopplung") == "nachgiebig" and alt_bcs[2][0].get("rp_kopplung") is None)
check("Fernpunkt-Last: Baumtext kurz („Fernpunkt-Last 100 N“), Einzelheiten im Tooltip",
      alt_bcs[2][0]["display"] == "Fernpunkt-Last 100 N" and "Kraft" in M.bc_tooltip(alt_bcs[2][0])
      and "Punkt" in M.bc_tooltip(alt_bcs[2][0]) and "starr" in M.bc_tooltip(alt_bcs[2][0]), alt_bcs[2][0]["display"])
for _ in alt_bcs:
    w.bcs.pop()
# Laden: Projektdatei mit den alten Arten → Fernpunkt, eine Meldung im Programm, Speichern in der neuen Form
alt_projekt = []
for typ_, a_alt, a_neu, extra_, kurz_ in ALT_FALLE:
    b_ = {"type": typ_, "art": a_alt.value, "subtype": TEXTE[a_alt], "value": "" if typ_ == "support" else [0.0, 0.0, -100.0],
          "hashes": [M.face_hash(f_loch)], "key": f"bc_alt_{a_alt.value}", "display": TEXTE[a_alt], "torque_center": None,
          "active": True, **extra_}
    alt_projekt.append(b_)
w8 = lade(alt_projekt, "alt_arten.json")
d8 = w8._collect_project_data(step_path)
check("Altprojekt mit Gelenk/Starre Kopplung/Remote-Kraft: geladen als Fernpunkt bzw. Fernpunkt-Last, gespeichert in der neuen Form",
      [b["art"] for b in w8.bcs] == [a for _t, _o, a, _e, _k in ALT_FALLE]
      and [b["art"] for b in d8["bcs"]] == ["fernpunkt", "fernpunkt", "fernpunkt_last", "fernpunkt_last"],
      [b["art"] for b in d8["bcs"]])
# Scharnier/Pinned (A2: nicht mehr im Menü): beide früheren Texte laden als „Fest“, mit Hinweis; Anlegen ebenso
sch = copy.deepcopy(daten["bcs"][:1])
sch.append(dict(copy.deepcopy(daten["bcs"][0]), subtype="Scharnier/Pinned (XYZ gesperrt, Rot frei)", display="Scharnier"))
sch[1].pop("art", None)
sch.append(dict(copy.deepcopy(daten["bcs"][0]), subtype="Scharnier/Pinned (wirkt wie Fest – kein Gelenk)", art="scharnier"))
w7 = lade(sch, "scharnier.json")
check("Altprojekt Scharnier/Pinned: beide Texte als „Fest“ geladen (Text und Kennung), ein Hinweis mit Anzahl",
      len(w7.bcs) == 3 and all(b["art"] is Art.FEST and b["subtype"] == TEXTE[Art.FEST] for b in w7.bcs)
      and [m[0] for m in messages] == ["information"] and "2 Lager" in messages[0][2], messages)
d7 = w7._collect_project_data(step_path)
check("Altprojekt Scharnier/Pinned: gespeichert als „Fest“", all(b["art"] == "fest" and b["subtype"] == TEXTE[Art.FEST]
                                                                   for b in d7["bcs"]), [b["subtype"] for b in d7["bcs"]])
n_vor = len(w.bcs)
w._apply_bc_to_selection("support", "Scharnier/Pinned (wirkt wie Fest – kein Gelenk)", "", "x", override_faces=[eintrag(f_ebene)])
check("Anlegen mit Scharnier-Text (Python-Schnittstelle): als „Fest“", len(w.bcs) == n_vor + 1 and w.bcs[-1]["art"] is Art.FEST
      and w.bcs[-1]["subtype"] == TEXTE[Art.FEST] and w.bcs[-1]["display"] == TEXTE[Art.FEST], w.bcs[-1].get("subtype"))
w.bcs.pop()
check("Lagermenü ohne Scharnier/Pinned, Formular ordnet beide früheren Texte „Fest“ zu",
      not any("Pinned" in t for t in M.SUPPORT_TYPES)
      and all(M.SUPPORT_LEGACY_SUBTYPES.get(t) == M.SUPPORT_TYPES[0]
              for t in ("Scharnier/Pinned (XYZ gesperrt, Rot frei)", TEXTE[Art.SCHARNIER])))

# art_von_bc: vorhandene Kennung, sonst Text
check("art_von_bc: Kennung vorhanden / aus Text", art_von_bc({"art": "fest"}) is Art.FEST
      and art_von_bc({"type": "force", "subtype": TEXTE[Art.DRUCK]}) is Art.DRUCK
      and art_von_bc({"type": "force", "subtype": TEXTE[Art.KRAFT_VEKTOR], "load_point": [0, 0, 0]}) is Art.PUNKTLAST)

# echte Projektdateien über die Oberfläche laden (wie der Nutzer): jede Randbedingung trägt danach eine Kennung
for rel in ("beispiele/lochplatte/Lochplatte.json", "beispiele/komplex/Testfile_Komplex.json", "beispiele/kragtraeger_topologie/Topologie_Kragtraeger.json",
            "validation/cases/C1_Welle_Biegung_Torsion.json", "validation/cases/T08_Schraube_Vorspannung.json",
            "validation/cases/H9_Balken_Gelenk.json", "validation/cases/H7_Block_Bettung.json",
            "validation/cases/T05_Zugstab_VerschiebungNormal.json"):
    pfad = os.path.join(ROOT, *rel.split("/"))
    soll = json.load(open(pfad, encoding="utf-8"))["bcs"]
    wp = M.MainWindow()
    messages.clear()
    wp.load_project_file(pfad)
    def erwartet(s_):                     # LG2: Gelenk, Starre Kopplung, Remote-Kraft laden als Fernpunkt bzw. Fernpunkt-Last
        a_ = art_aus_text(s_["type"], s_["subtype"], s_.get("load_point"), s_.get("load_edge"))
        return Art(bc_migriere(dict(s_, art=a_.value))["art"]) if a_ in ALTE_ARTEN_FERNPUNKT else a_
    check(f"Projekt laden: {rel}",
          len(wp.bcs) == len(soll) and not messages and all(isinstance(b.get("art"), Art) for b in wp.bcs)
          and [b["art"] for b in wp.bcs] == [erwartet(s) for s in soll],
          f"{len(wp.bcs)} von {len(soll)}, {[b['art'].value for b in wp.bcs][:4]} {messages[:1]}")

shutil.rmtree(work, ignore_errors=True)

# ---------------------------------------------------------------------------------------------------------------------
# 8) Rechnung (A2): der Solver fragt nur die Kennung ab. Balken 200 × 10 × 10 wie test_gelenk.py, 200 Voxel, gerechnet
# wie im GUI (gui_like). a) Scharnier = Fest: der Menütext „Scharnier/Pinned (wirkt wie Fest – kein Gelenk)“ enthält
# „Gelenk“ und rechnete bis v4.2.29 als Gelenk Punkt (Fund A1, Mitte 0,482 statt 0,243 mm). b) Anzeigetext testweise
# geändert (irreführende Texte anderer Arten, Kennung bleibt) → Rechnung unverändert.
import numpy as np
sys.path.insert(0, os.path.join(ROOT, "tests"))
from build123d import Box, Align
import gui_like as G
from src.physics import solver as S
from src.physics.field_mapping import VoxelFieldMapper

E_, L_, B_ = 210000.0, 200.0, 10.0
parts = G.import_shapes([Box(L_, B_, B_, align=(Align.MIN, Align.MIN, Align.MIN))])
vox, pitch = G.voxelize(parts, 200)
mp = VoxelFieldMapper(vox)
links, rechts, oben = (G.faces(parts, G.plane_at(0, 0.0)), G.faces(parts, G.plane_at(0, L_)),
                       G.faces(parts, G.plane_at(2, B_)))


def rechne(bcs):
    r = G.solve(parts, vox, pitch, bcs, solver_module=S)
    u = np.asarray(r["displacements"], dtype=np.float64)
    w = float(mp.interpolate(np.array([[L_ / 2, B_ / 2, B_ / 2]]), {"v": u[:, 2]})["v"][0])
    return u, w, r


def rel_du(u, u0):
    return float(np.abs(u - u0).max() / max(np.abs(u0).max(), 1e-30))


TOL_GLEICH = 1e-6        # gleiche Rechnung: nur Streuung der GPU-Atomics (u zwischen Läufen ≤ 4e-6 bei großen Fällen, A1)
# beidseitig fest, Timoshenko (TS1/V2): Biegung 0,2381 mm + Schub q L²/(8 κ G A) mit κ = 5/6, ν = 0,3 (Schub +1,6 %)
w_soll = 1.0 * B_ * L_ ** 4 / (384 * E_ * B_ ** 4 / 12) + 1.0 * B_ * L_ ** 2 / (8 * (5 / 6) * E_ / (2 * 1.3) * B_ * B_)
druck = lambda: G.bc("force", "Druck (MPa)", 1.0, oben)
u_f, w_f, r_f = rechne([G.bc("support", "Fest (XYZ gesperrt)", "", links), G.bc("support", "Fest (XYZ gesperrt)", "", rechts),
                        druck()])
for text in (TEXTE[Art.SCHARNIER], "Scharnier/Pinned (XYZ gesperrt, Rot frei)"):
    u_s, w_s, r_s = rechne([G.bc("support", "Fest (XYZ gesperrt)", "", links), G.bc("support", text, "", rechts,
                                                                                   art=Art.SCHARNIER), druck()])
    check(f"Rechnung: Scharnier = Fest ({text!r})",
          rel_du(u_s, u_f) <= TOL_GLEICH and not r_s.get("rigid_couplings") and r_s["iterations"] == r_f["iterations"]
          and abs(w_s / -w_soll - 1) < 0.05,
          f"Mitte {w_s:.5f} mm (Fest {w_f:.5f}, Soll {-w_soll:.5f}, Gelenk wäre ≈ −0,482), du {rel_du(u_s, u_f):.1e}, "
          f"It {r_s['iterations']}/{r_f['iterations']}, Kopplungen {len(r_s.get('rigid_couplings') or [])}")
u_g, w_g, r_g = rechne([G.bc("support", "Fest (XYZ gesperrt)", "", links),
                        G.bc("support", TEXTE[Art.GELENK_PUNKT], "", rechts, hinge_point=[L_, B_ / 2, B_ / 2]), druck()])
check("Rechnung: Gelenk Punkt bleibt Gelenk (Kopplung, Mitte ≈ 2 × Fest)",
      len(r_g.get("rigid_couplings") or []) == 1 and 1.9 < w_g / w_f < 2.1, f"Mitte {w_g:.5f} mm, Verhältnis {w_g / w_f:.3f}")

# b) gleiche Kennungen, Anzeigetexte vertauscht/umbenannt: Fest links, Gleitend rechts, Druck oben, Kraft Normal unten
unten = G.faces(parts, G.plane_at(2, 0.0))
FALL = ((("support", Art.FEST, "", links), ("support", Art.GLEITEND, "", rechts), ("force", Art.DRUCK, 1.0, oben),
         ("force", Art.KRAFT_NORMAL, 500.0, unten)))
FALSCH = {Art.FEST: TEXTE[Art.GELENK_PUNKT], Art.GLEITEND: TEXTE[Art.FEST], Art.DRUCK: TEXTE[Art.KRAFT_NORMAL],
          Art.KRAFT_NORMAL: TEXTE[Art.DRUCK]}
u_a, _, r_a = rechne([G.bc(t, TEXTE[a], v, e, art=a) for t, a, v, e in FALL])
u_b, _, r_b = rechne([G.bc(t, FALSCH[a], v, e, art=a) for t, a, v, e in FALL])
u_c, _, r_c = rechne([G.bc(t, "umbenannt " + str(i), v, e, art=a) for i, (t, a, v, e) in enumerate(FALL)])
check("Rechnung: Anzeigetexte anderer Arten bei gleicher Kennung → Rechnung unverändert",
      rel_du(u_b, u_a) <= TOL_GLEICH and r_b["iterations"] == r_a["iterations"] and not r_b.get("rigid_couplings"),
      f"du {rel_du(u_b, u_a):.1e}, It {r_b['iterations']}/{r_a['iterations']}")
check("Rechnung: unbekannte Anzeigetexte bei gleicher Kennung → Rechnung unverändert",
      rel_du(u_c, u_a) <= TOL_GLEICH and r_c["iterations"] == r_a["iterations"],
      f"du {rel_du(u_c, u_a):.1e}, It {r_c['iterations']}/{r_a['iterations']}")
check("Rechnung: Gegenprobe – ohne Kennung zählt der Text (Fest als Gelenk-Text → Kopplung)",
      len(rechne([G.bc("support", TEXTE[Art.GELENK_PUNKT], "", links), G.bc("support", "Fest (XYZ gesperrt)", "", rechts),
                  druck()])[2].get("rigid_couplings") or []) == 1)
try:
    rechne([G.bc("support", "Fest (XYZ gesperrt)", "", links, art=Art.DRUCK), druck()])
    check("Rechnung: Kennung passt nicht zum Typ → Fehler", False, "kein Fehler")
except ValueError as e:
    check("Rechnung: Kennung passt nicht zum Typ → Fehler", "passt" in str(e), str(e))

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
