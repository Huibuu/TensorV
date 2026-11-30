"""Gemeinsamer Leser für die Ausgabe der Testskripte (Paket TS1, Doku 30 / 57 § 3.2 T3–T5).

Beide Auswerter – die pytest-Hülle (`tests/conftest.py`) und die Validierungssuite (`validation/run_validation.py`) –
lesen die Ausgabe eines `tests/test_*.py` mit genau dieser Funktion und kommen deshalb zum selben Urteil:

* Prüfzeile: `PASS|FAIL Name | Info`, auch eingerückt oder in eckigen Klammern (`[FAIL] …`).
* Auslassung: `SKIP Name | Grund` – wird gezählt und angezeigt, ist aber **keine** bestandene Prüfung.
* Rot, wenn: eine FAIL-Zeile oder die Zeile `FEHLER` vorkommt, der Exit-Code ≠ 0 ist, auf stderr ein `Traceback` steht
  (Fehler in Qt-Slots, Threads), keine Schlussmarke erscheint oder die Zahl der Prüfungen unter der Mindestzahl liegt.
* Mindestzahl: `validation/testzahlen.json` (je Skript Zahl der Prüfungen im letzten vollständigen, grünen Lauf);
  ein Rückgang ist rot (ein Test, der still weniger prüft, bleibt nicht unbemerkt).
"""
import json
import os
import re

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
ZAHLEN_DATEI = os.path.join(WURZEL, "validation", "testzahlen.json")

# RG-16 (VR1): auch die Form „[OK ] Name“ (test_topopt_to4) ist eine bestandene Prüfung; „OK“ ohne Klammern nicht.
_PRUEF = re.compile(r"^\s*(?:\[(PASS|FAIL|OK)\s*\]|(PASS|FAIL))\s+(.*)$")
# RG-16 (VR1): als Fehlermarke zählt nur „FEHLER“ allein oder die Schlusszeile „FEHLER: 2/5 …“ (Zahl/Zahl) – Infozeilen des
# Programms wie „FEHLER: PCG-Zusammenbruch …“ (erwartete Kontrollrechnung) nicht.
_FEHLERMARKE_RE = re.compile(r"^FEHLER(?::\s*\d+\s*/\s*\d+\b.*)?$")
_SKIP = re.compile(r"^\s*SKIP\s+(.*)$")

# Abschlusszeilen, mit denen die Skripte melden, dass sie bis zum Ende gelaufen sind (gut oder schlecht).
SCHLUSSMARKEN = ("FEHLER", "ALLES BESTANDEN", "ALLE PASS", "ALLES PASS", "ERGEBNIS: ALLE BESTANDEN", "ERGEBNIS: FEHLER", "GESAMT: BESTANDEN",
                 "GESAMT: FEHLER", "GESAMT: PASS", "GESAMT: FAIL", "GESAMT: ALLE PASS", "Gesamt: OK", "Gesamt: FEHLER",
                 "ALLE TESTS BESTANDEN", "TESTS FEHLGESCHLAGEN", "ALLE TESTS OK",
                 "ALLE BESTANDEN", "ALLES GRÜN")        # TR3: test_st1 / test_ui1 enden so (galten als „Schlussmarke fehlt“, nur im pytest-Lauf)


# Weitere Schlusszeilen in der Form „22/22 PASS“, „ERGEBNIS: …“, „GESAMT: …“, „Gesamt: …“ (Zahl steht dahinter)
_SCHLUSS_RE = re.compile(r"^(?:\d+\s*/\s*\d+\s+PASS.*|ERGEBNIS:.*|GESAMT:.*|Gesamt:.*)$")

# TN1 (RG-06): Schlusszeilen mit Zahlen dahinter, wie sie die Skripte tatsächlich schreiben, zum Beispiel
# „ALLE BESTANDEN: 12/12 in 40 s“, „ALLE TESTS OK: …“, „ALLES OK“, „FEHLER: 2/5 …“, „63 PASS, 0 FAIL“,
# „5 PASS / 0 FAIL“, „7/7 bestanden“, „SL1: 50/50 ALLE PASS“. Gezählt werden nur Zeilen, die damit BEGINNEN; eine
# Prüfzeile (PASS/FAIL am Anfang) gehört nie dazu.
_SCHLUSS_ZAHL_RE = re.compile(
    r"^(?:(?:ALLE\s+(?:TESTS\s+)?(?:BESTANDEN|OK|PASS)|ALLES\s+(?:OK|BESTANDEN|PASS|GRÜN)|FEHLER)\b.*"
    r"|\d+\s+PASS\s*[,/]\s*\d+\s+FAIL\b.*"
    r"|\d+\s+FAIL(?:\s*:.*)?$"                                    # „0 FAIL“ / „2 FAIL: a; b“ (test_topopt_to4)
    r"|\d+\s*/\s*\d+\s+bestanden\b.*"
    r"|\w+:\s*\d+\s*/\s*\d+\s+(?:ALLE\s+PASS|FEHLER)\b.*"
    # RR1: test_ea1 („EA1: ALLE BESTANDEN“ / „EA1: FEHLER“), test_wk1 und test_pl1 („ALLE PRÜFUNGEN BESTANDEN“ /
    # „MINDESTENS EINE PRÜFUNG FEHLGESCHLAGEN“) – liefen bis zum Ende, galten aber als „Schlussmarke fehlt“
    r"|\w+:\s*(?:ALLE\s+BESTANDEN|FEHLER)\b.*"
    r"|ALLE\s+PRÜFUNGEN\s+BESTANDEN\b.*|MINDESTENS\s+EINE\s+PRÜFUNG\s+FEHLGESCHLAGEN\b.*)$")

# RR3: test_ex4 endet mit „GESAMT 19/19 bestanden“ (ohne Doppelpunkt). Die Zeile gilt als Schlussmarke; meldet sie weniger
# bestandene als geprüfte oder gar keine Prüfung, ist der Lauf rot – auch ohne FAIL-Zeile und mit Exit-Code 0.
_SCHLUSS_GESAMT_RE = re.compile(r"^GESAMT\s+(\d+)\s*/\s*(\d+)\s+bestanden\b.*$")


def lade_mindestzahlen():
    try:
        with open(ZAHLEN_DATEI, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def schluss_erkannt(zeilen):
    """True, wenn die letzte Ergebniszeile (Schlussmarke oder PASS/FAIL) eine Schlussmarke ist (Ausgaben danach – Meldungen
    von OpenCASCADE, Qt – stören nicht)."""
    if any(z.strip() == "ALLE TESTS OK" for z in zeilen):
        return True
    for z in reversed(zeilen):
        if (z.strip() in SCHLUSSMARKEN or _SCHLUSS_RE.match(z.strip()) or _SCHLUSS_ZAHL_RE.match(z.strip())
                or _SCHLUSS_GESAMT_RE.match(z.strip())):
            return True
        if _PRUEF.match(z):
            return False
    return False


def auswerten(stdout, stderr, returncode, skript=None, mindestzahlen=None):
    """Urteil über einen Skriptlauf. Rückgabe (dict):
    proben  [(ok, Name, Info)] in Reihenfolge, skips [(Name, Grund)], n_pass, n_fail, fails [Zeile], fehler [Text],
    abgeschlossen (Schlussmarke), rot (True bei jedem Fehler), kurz (Kurzbericht)."""
    zeilen = (stdout or "").splitlines()
    proben, skips, fails = [], [], []
    for z in zeilen:
        m = _PRUEF.match(z)
        if m:
            name, _, info = m.group(3).partition(" | ")
            ok = (m.group(1) or m.group(2)) in ("PASS", "OK")
            proben.append((ok, name.strip(), info.strip()))
            if not ok:
                fails.append(z)
            continue
        s = _SKIP.match(z)
        if s:
            name, _, grund = s.group(1).partition(" | ")
            skips.append((name.strip(), grund.strip()))
        elif _FEHLERMARKE_RE.match(z.strip()):
            fails.append(z)
    n_pass = sum(1 for p in proben if p[0])
    n_fail = len(proben) - n_pass
    abgeschlossen = schluss_erkannt(zeilen)
    fehler = []
    if n_fail:
        fehler.append(f"{n_fail} Prüfung(en) fehlgeschlagen")
    elif fails:
        fehler.append("Fehlermarke „FEHLER“ ausgegeben")
    if returncode != 0:
        fehler.append(f"Exit-Code {returncode}")
    if "Traceback (most recent call last)" in (stderr or ""):
        fehler.append("Traceback auf stderr (Ausnahme im Skript, in einem Qt-Slot oder Thread)")
    if not proben and not skips:
        fehler.append("keine Prüfung ausgegeben")
    elif proben and not abgeschlossen:
        fehler.append("Schlussmarke fehlt (Skript nicht bis zum Ende gelaufen)")
    for z in zeilen:                                                       # RR3
        g = _SCHLUSS_GESAMT_RE.match(z.strip())
        if g and (int(g.group(2)) == 0 or int(g.group(1)) != int(g.group(2))):
            fehler.append(f"Schlusszeile meldet nur {g.group(1)} von {g.group(2)} bestanden")
    if skript is not None and not skips:                      # mit Auslassungen fehlen Prüfungen mit Absicht (sichtbar als SKIP)
        zahlen = mindestzahlen if mindestzahlen is not None else lade_mindestzahlen()
        soll = zahlen.get(os.path.basename(skript).removesuffix(".py"))
        if soll and len(proben) < soll:
            fehler.append(f"nur {len(proben)} Prüfungen, im letzten vollständigen Lauf waren es {soll}")
    kurz = f"{n_pass} PASS, {n_fail} FAIL, {len(skips)} SKIP, Exit-Code {returncode}"
    return {"proben": proben, "skips": skips, "n_pass": n_pass, "n_fail": n_fail, "fails": fails, "fehler": fehler,
            "abgeschlossen": abgeschlossen, "rot": bool(fehler), "kurz": kurz}


# Windows meldet den Absturz beim Beenden (Zugriffsverletzung in Qt/Warp-DLLs nach der letzten Ausgabe) als 0xC0000005
ABBAU_ABSTURZ = (3221225477, -1073741819, 139, -11)


def ist_abbau_absturz(urteil, returncode, stderr=""):
    """True, wenn das Skript vollständig und ohne FAIL/Traceback gelaufen ist und nur der Prozess beim Beenden abstürzte
    (bekannte Eigenheit, Doku 57 § 6.2: kommt bei test_startpruefung u. a. gelegentlich vor, auch bei direktem Start).
    Die Läufer wiederholen dann **einmal**; stürzt auch der zweite Lauf ab, bleibt es rot."""
    return (returncode in ABBAU_ABSTURZ and urteil["proben"] and urteil["n_fail"] == 0 and urteil["abgeschlossen"]
            and "Traceback" not in (stderr or ""))
