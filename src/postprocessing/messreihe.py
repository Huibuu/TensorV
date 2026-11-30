"""Messreihen (ME1, N110): Werte von Messpunkten und Messlinien über ALLE Stellungen (Teilschritte) und Lastschritte,
Tabellen für Excel (.xlsx, Bibliothek XlsxWriter, BSD-2) bzw. CSV, Auswahl der Stellungen für das Liniendiagramm.

Dieses Modul kennt weder Qt noch die Ergebnisfläche; die Werte je Stellung liefert `fenster/messreihe_ui.py`.

Eine Stellung heißt hier „Schlüssel“ `(k, art, j)`: Lastschritt k, art = „st“ (Teilschritt j, VOR dem Lastschritt) oder
„voll“ (der Lastschritt selbst, j = 0). Reihenfolge der Rechnung: erst die Stellungen eines Lastschritts, dann er selbst.
"""
import csv
import os
import re

import numpy as np

from src import bc_arten as BA

PUNKT_ART = {"displacement": "Weg", "force": "Kraft"}


# ----------------------------------------------------------------------------------------------------------- Lastgrößen
def _vektor_betrag(werte):
    """Betrag der gesperrten Komponenten (None = frei)."""
    v = [float(x) for x in werte if x is not None]
    return float(np.linalg.norm(v)) if v else 0.0


def _bc_wert(bc, k, n):
    """Wert der Last im Lastschritt k von n (mm bzw. N; Vektor: Betrag) – Faktor aus `bc_arten.schritt_faktor`."""
    if k <= 0:
        return 0.0
    f = BA.schritt_faktor(bc, int(k), int(n))
    w = bc.get("value")
    if isinstance(w, (list, tuple)):
        return _vektor_betrag([None if x is None else float(x) * f for x in w])
    try:
        return float(w) * float(f)
    except (TypeError, ValueError):
        return 0.0


def last_gruppen(bcs):
    """Wegvorgaben und Kräfte der Randbedingungen: Liste (Bezeichnung, Art „Weg“/„Kraft“, Einheit, bc). Nur wirksame
    (nicht ausgeschaltete) Lasten vom Typ Verschiebung/Kraft mit Zahlenwert."""
    out = []
    zaehler = {}
    for bc in bcs or []:
        art = PUNKT_ART.get(bc.get("type"))
        if art is None or bc.get("active") is False:
            continue
        w = bc.get("value")
        if isinstance(w, (list, tuple)):
            if not any(x is not None and float(x) != 0.0 for x in w):
                continue
        else:
            try:
                if float(w) == 0.0:
                    continue
            except (TypeError, ValueError):
                continue
        zaehler[art] = zaehler.get(art, 0) + 1
        name = str(bc.get("name") or f"{art} {zaehler[art]}")
        out.append((f"{art} {name}" if not name.startswith(art) else name, art, "mm" if art == "Weg" else "N", bc))
    return out


def last_wert(bc, k, n, anteil=1.0):
    """Wert der Last in einer Stellung: zwischen Lastschritt k − 1 und k linear nach `anteil` (1 = Lastschritt selbst)."""
    a = float(anteil)
    v1 = _bc_wert(bc, k, n)
    v0 = _bc_wert(bc, k - 1, n)
    return v0 + a * (v1 - v0)


# ----------------------------------------------------------------------------------------------------------- Schlüssel
def schluessel(b):
    """Schlüssel eines Bildes der Wiedergabe (`stellungen.wiedergabefolge`) oder None (Zwischenbild: nie gerechnet)."""
    if b["art"] == "voll":
        return (int(b["k"]), "voll", 0)
    if b["art"] == "stellung":
        return (int(b["k"]), "st", int(b["j"]))
    return None


def sortiert(schluessel_menge):
    return sorted(set(schluessel_menge), key=lambda s: (s[0], 0 if s[1] == "st" else 1, s[2]))


def stellungstext(s, info=None):
    """„Lastschritt 2, Stellung 5 von 59“ bzw. „Lastschritt 2“."""
    k, art, j = s
    if art == "voll":
        return f"Lastschritt {k}"
    n = (info or {}).get(s, {}).get("n")
    return f"Lastschritt {k}, Stellung {j}" + (f" von {n}" if n else "")


def kurztext(s, info=None):
    k, art, j = s
    if art == "voll":
        return f"LS {k}"
    n = (info or {}).get(s, {}).get("n")
    return f"LS {k} / St. {j}" + (f"/{n}" if n else "")


# ----------------------------------------------------------------------------------------------------------- Auswahl
def gleichmaessig_mit_extrema(schluessel_liste, werte, anzahl=5):
    """Auswahl für das Liniendiagramm: `anzahl` gleichmäßig über alle Stellungen verteilte (erste und letzte dabei) und
    zusätzlich die Stellung mit dem kleinsten und dem größten Messwert (`werte` = je Stellung ein Wert, z. B. Maximum der
    Linie; NaN zählt nicht). Rückgabe: Schlüssel in Reihenfolge der Rechnung."""
    s = list(schluessel_liste)
    n = len(s)
    if n == 0:
        return []
    gew = {int(round(i)) for i in np.linspace(0, n - 1, min(int(anzahl), n))}
    w = np.asarray(werte, dtype=np.float64)
    if len(w) == n and np.isfinite(w).any():
        gew.add(int(np.nanargmin(w)))
        gew.add(int(np.nanargmax(w)))
    return [s[i] for i in sorted(gew)]


# ----------------------------------------------------------------------------------------------------------- Tabellen
def _kopf(name, einheit):
    return f"{name} [{einheit}]" if einheit else str(name)


def punkt_tabelle(name, ort_text, stellungen, info, lasten, groessen, werte):
    """Tabelle eines Messpunkts.

    stellungen: sortierte Schlüssel. info: Schlüssel → {"n": …, "anteil": …}. lasten: Liste (Bezeichnung, Einheit,
    {Schlüssel: Wert}). groessen: Liste (Name, Einheit). werte: {Größenname: {Schlüssel: Wert}} (fehlt eine Stellung: leer =
    für diese Größe nicht gerechnet).
    Rückgabe {"name", "kopf": [Anmerkungszeilen], "spalten": [...], "zeilen": [[...]], "x": [...], "y": [...]}"""
    spalten = ["Lastschritt", "Stellung (Teilschritt)", "Anteil im Lastschritt"]
    spalten += [_kopf(b, e) for b, e, _ in lasten]
    spalten += [_kopf(g, e) for g, e in groessen]
    zeilen = []
    for s in stellungen:
        k, art, j = s
        i = info.get(s, {})
        z = [k, "Lastschritt" if art == "voll" else (f"{j} von {i['n']}" if i.get("n") else j),
             1.0 if art == "voll" else i.get("anteil")]
        z += [d.get(s) for _, _, d in lasten]
        z += [werte.get(g, {}).get(s) for g, _ in groessen]
        zeilen.append(z)
    return {"name": name, "kopf": [f"Messpunkt {name}: {ort_text}"], "spalten": spalten, "zeilen": zeilen}


def linien_tabelle(name, ort_text, weg, einheit_weg, spalten_daten):
    """Tabelle einer Messlinie: erste Spalte Weg, dann je (Größe, Stellung) eine Spalte.

    spalten_daten: Liste (Kopftext, Werte-Array in Länge von `weg`)."""
    spalten = [_kopf("Weg", einheit_weg)] + [k for k, _ in spalten_daten]
    n = len(weg)
    zeilen = []
    for i in range(n):
        zeilen.append([float(weg[i])] + [None if not np.isfinite(v[i]) else float(v[i]) for _, v in spalten_daten])
    return {"name": name, "kopf": [f"Messlinie {name}: {ort_text}"], "spalten": spalten, "zeilen": zeilen}


# ----------------------------------------------------------------------------------------------------------- Ausgabe
def blattname(name, vorhanden):
    """Gültiger Blattname (höchstens 31 Zeichen, ohne []:*?/\\), eindeutig."""
    n = re.sub(r"[\[\]:*?/\\]", "_", str(name)).strip() or "Blatt"
    n = n[:31]
    basis, i = n, 2
    while n.lower() in {v.lower() for v in vorhanden}:
        suf = f" ({i})"
        n = basis[:31 - len(suf)] + suf
        i += 1
    return n


def xlsx_verfuegbar():
    try:
        import xlsxwriter  # noqa: F401
        return True
    except ImportError:
        return False


def schreibe_xlsx(pfad, tabellen, diagramme=None):
    """Excel-Datei: ein Blatt je Tabelle (Kopfzeile fett, erste Zeile = Anmerkung, Spaltenköpfe mit Einheit). `diagramme`
    {Tabellenname: {"x": Spaltenindex, "y": [Spaltenindex…], "titel": …}} legt ein Excel-Streudiagramm neben die Tabelle."""
    import xlsxwriter
    wb = xlsxwriter.Workbook(pfad, {"nan_inf_to_errors": False})
    try:
        fett = wb.add_format({"bold": True, "text_wrap": True, "valign": "top", "bottom": 1})
        zahl = wb.add_format({"num_format": "General"})
        namen = []
        for t in tabellen:
            bn = blattname(t["name"], namen)
            namen.append(bn)
            ws = wb.add_worksheet(bn)
            r0 = len(t["kopf"])
            for i, zeile in enumerate(t["kopf"]):
                ws.write(i, 0, zeile)
            ws.set_row(r0, 32)
            for c, kopf in enumerate(t["spalten"]):
                ws.write(r0, c, kopf, fett)
                ws.set_column(c, c, max(12, min(34, len(str(kopf)) * 0.8)))
            for r, z in enumerate(t["zeilen"], start=r0 + 1):
                for c, v in enumerate(z):
                    if v is None or (isinstance(v, float) and not np.isfinite(v)):
                        continue
                    ws.write(r, c, v, zahl) if not isinstance(v, str) else ws.write(r, c, v)
            ws.freeze_panes(r0 + 1, 0)
            d = (diagramme or {}).get(t["name"])
            if d and len(t["zeilen"]) > 1:
                ch = wb.add_chart({"type": "scatter", "subtype": "straight_with_markers" if len(t["zeilen"]) <= 80 else "straight"})
                z1, z2 = r0 + 1, r0 + len(t["zeilen"])
                for c in d["y"]:
                    ch.add_series({"name": [bn, r0, c], "categories": [bn, z1, d["x"], z2, d["x"]],
                                   "values": [bn, z1, c, z2, c], "marker": {"type": "circle", "size": 4}})
                ch.set_title({"name": d.get("titel", "")})
                ch.set_x_axis({"name": str(t["spalten"][d["x"]])})
                ch.set_y_axis({"name": d.get("y_titel", "")})
                ch.set_size({"width": 720, "height": 420})
                ws.insert_chart(r0 + 1, len(t["spalten"]) + 1, ch)
    finally:
        wb.close()
    return pfad


def schreibe_csv(pfad, tabellen):
    """CSV für Excel (Semikolon, UTF-8 mit BOM, Dezimalkomma): eine Datei je Tabelle `<pfad ohne .csv>_<Name>.csv`.
    Rückgabe: Liste der Dateien."""
    basis = pfad[:-4] if pfad.lower().endswith(".csv") else pfad
    dateien, namen = [], []
    for t in tabellen:
        bn = blattname(t["name"], namen)
        namen.append(bn)
        f = f"{basis}_{re.sub(r'[^0-9A-Za-zÄÖÜäöüß._ -]', '_', bn)}.csv"
        with open(f, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            for z in t["kopf"]:
                w.writerow([z])
            w.writerow(t["spalten"])
            for z in t["zeilen"]:
                w.writerow(["" if v is None or (isinstance(v, float) and not np.isfinite(v))
                            else (f"{v:.8g}".replace(".", ",") if isinstance(v, (float, np.floating)) else v) for v in z])
        dateien.append(f)
    return dateien


def tabellen_schreiben(pfad, tabellen, diagramme=None):
    """Nach Endung: .xlsx → Excel, sonst CSV. Rückgabe: Liste der geschriebenen Dateien."""
    if pfad.lower().endswith(".xlsx"):
        return [schreibe_xlsx(pfad, tabellen, diagramme)]
    return schreibe_csv(pfad, tabellen)


def ordner_pruefen(pfad):
    return os.path.isdir(os.path.dirname(os.path.abspath(pfad)))


# ----------------------------------------------------------------------------------------------------------- Auswertung
# Gesamtdaten `D` (von `fenster/messreihe_ui.py` gesammelt, hier nur gelesen):
#   "info": {Schlüssel: {"n", "anteil"}}, "stellungen": [Schlüssel], "einheit_weg": „mm“,
#   "lasten": [(Bezeichnung, Einheit, {Schlüssel: Wert})], "groessen": [(Name, Einheit)],
#   "punkte": [{"name", "ort", "werte": {Größe: {Schlüssel: Wert}}}],
#   "linien": [{"name", "ort", "weg": Array, "werte": {Größe: {Schlüssel: Array}}}]
def groesse_name(g):
    return g[0] if isinstance(g, (tuple, list)) else g


def bauen_tabellen(D, nur=None):
    """Alle Tabellen für die Ausgabe: je Messpunkt eine (eine Zeile je Stellung), je Messlinie eine (je Größe und Stellung
    eine Spalte). `nur` = ein Schlüssel: nur diese Stellung. Rückgabe (Tabellen, Excel-Diagramme)."""
    stell = [nur] if nur is not None else list(D["stellungen"])
    tabellen, diagramme = [], {}
    for p in D["punkte"]:
        t = punkt_tabelle(p["name"], p["ort"], stell, D["info"], D["lasten"], D["groessen"], p["werte"])
        tabellen.append(t)
        n_fix = 3 + len(D["lasten"])
        if len(stell) > 1:
            x = 3 if D["lasten"] else 0
            diagramme[p["name"]] = {"x": x, "y": list(range(n_fix, len(t["spalten"]))), "titel": f"Messpunkt {p['name']}",
                                    "y_titel": ", ".join(groesse_name(g) for g in D["groessen"])[:60]}
    for ln in D["linien"]:
        daten = []
        for g in D["groessen"]:
            for s in stell:
                w = ln["werte"].get(groesse_name(g), {}).get(s)
                if w is not None:
                    daten.append((f"{_kopf(*g)} – {kurztext(s, D['info'])}", w))
        tabellen.append(linien_tabelle(ln["name"], ln["ort"], ln["weg"], D["einheit_weg"], daten))
    return tabellen, diagramme


def punkt_diagramm(D, punkt, groesse, x_name=None):
    """Daten für das Punktdiagramm: x = Last (`x_name` = Bezeichnung aus D["lasten"]; None: erste Last), y = Messgröße.
    Gibt es keine Last: x = laufende Nummer der Stellung. Rückgabe (x, y, x_titel, hinweis)."""
    p = next(q for q in D["punkte"] if q["name"] == punkt)
    w = p["werte"].get(groesse_name(groesse), {})
    stell = [s for s in D["stellungen"] if s in w and w[s] is not None and np.isfinite(w[s])]
    y = np.array([w[s] for s in stell], dtype=np.float64)
    last = next((l for l in D["lasten"] if x_name in (None, l[0])), None) if x_name != "Stellung" else None
    if last is None:
        return np.arange(1, len(stell) + 1, dtype=np.float64), y, "Stellung (laufende Nummer)", \
            "keine Weg- oder Kraftvorgabe in den Lastbedingungen: x = Stellung" if x_name != "Stellung" else ""
    x = np.array([last[2].get(s, np.nan) for s in stell], dtype=np.float64)
    return x, y, _kopf(last[0], last[1]), ""


def linien_diagramm(D, linie, groesse, schluessel_liste):
    """Kurven der Messlinie: Liste (Beschriftung, Weg, Werte) für die gewählten Stellungen."""
    ln = next(q for q in D["linien"] if q["name"] == linie)
    w = ln["werte"].get(groesse_name(groesse), {})
    return [(kurztext(s, D["info"]), ln["weg"], w[s]) for s in schluessel_liste if s in w]


def linien_extrema(D, linie, groesse):
    """Je Stellung das Maximum der Linie (für `gleichmaessig_mit_extrema`): (Schlüssel-Liste, Maxima)."""
    ln = next(q for q in D["linien"] if q["name"] == linie)
    w = ln["werte"].get(groesse_name(groesse), {})
    keys = [s for s in D["stellungen"] if s in w]
    return keys, [float(np.nanmax(w[s])) if np.isfinite(w[s]).any() else np.nan for s in keys]
