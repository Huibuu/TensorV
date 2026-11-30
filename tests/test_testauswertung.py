# testart: cpu
"""TS1: Der gemeinsame Leser der Testausgaben (tests/testauswertung.py) und der Testhelfer (tests/testhelfer.py) erkennen
Fehler, die früher still durchgingen: eingerückte FAIL-Zeilen, Exit-Code ≠ 0, Traceback auf stderr, Ausnahmen in Threads,
fehlende Schlussmarke, Rückgang der Prüfungszahl, Auslassungen (SKIP) sowie FEM_CCX_PFLICHT."""
import os
import subprocess
import sys
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import testauswertung as T  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


GUT = "PASS a | 1\nPASS b\nALLE TESTS OK\n"
u = T.auswerten(GUT, "", 0)
check("grün: 2 PASS, Schlussmarke, kein Fehler", u["n_pass"] == 2 and not u["rot"], u["kurz"])
u = T.auswerten("PASS a\n    FAIL b | x\nALLE PASS\n", "", 0)
check("eingerückte FAIL-Zeile zählt (vorher in der Suite unsichtbar)", u["n_fail"] == 1 and u["rot"], u["fehler"])
u = T.auswerten("  PASS a\n  PASS b\nALLE PASS\n", "", 0)
check("eingerückte PASS-Zeilen werden gezählt", u["n_pass"] == 2 and not u["rot"], u["kurz"])
u = T.auswerten(GUT, "", 3)
check("Exit-Code ≠ 0 ist rot, auch mit Schlussmarke", u["rot"] and any("Exit-Code" in f for f in u["fehler"]), u["fehler"])
u = T.auswerten(GUT, "Traceback (most recent call last):\n  File x\nValueError: y\n", 0)
check("Traceback auf stderr ist rot", u["rot"] and any("Traceback" in f for f in u["fehler"]), u["fehler"])
u = T.auswerten("PASS a\nPASS b\n", "", 0)
check("fehlende Schlussmarke ist rot", u["rot"] and not u["abgeschlossen"], u["fehler"])
u = T.auswerten("PASS a\nFEHLER\n", "", 1)
check("Marke FEHLER ist rot", u["rot"])
u = T.auswerten("PASS a\n22/22 PASS\n", "", 0)
check("Schlusszeile „22/22 PASS“ wird erkannt", u["abgeschlossen"] and not u["rot"], u["fehler"])
for zeile in ("EA1: ALLE BESTANDEN", "ALLE PRÜFUNGEN BESTANDEN"):          # RR1: test_ea1, test_wk1, test_pl1
    u = T.auswerten("PASS a\n" + zeile + "\n", "", 0)
    check(f"Schlusszeile „{zeile}“ wird erkannt (RR1)", u["abgeschlossen"] and not u["rot"], u["fehler"])
for zeile in ("EA1: FEHLER", "MINDESTENS EINE PRÜFUNG FEHLGESCHLAGEN"):
    u = T.auswerten("PASS a\nFAIL b\n" + zeile + "\n", "", 1)
    check(f"Schlusszeile „{zeile}“ gilt als abgeschlossen und ist rot (RR1)", u["abgeschlossen"] and u["rot"], u["fehler"])
# RR3: Schlusszeile von test_ex4 ohne Doppelpunkt – erkannt, aber ein fehlgeschlagener oder abgebrochener Lauf bleibt rot
u = T.auswerten("PASS a\nPASS b\n\nGESAMT 2/2 bestanden\n", "", 0)
check("Schlusszeile „GESAMT 2/2 bestanden“ wird erkannt (RR3)", u["abgeschlossen"] and not u["rot"], u["fehler"])
u = T.auswerten("PASS a\nFAIL b\n\nGESAMT 1/2 bestanden\n", "", 1)
check("„GESAMT 1/2 bestanden“ mit FAIL-Zeile ist rot (RR3)", u["abgeschlossen"] and u["rot"], u["fehler"])
u = T.auswerten("PASS a\n\nGESAMT 1/2 bestanden\n", "", 0)
check("„GESAMT 1/2 bestanden“ ohne FAIL-Zeile und mit Exit 0 ist trotzdem rot (RR3)", u["rot"], u["fehler"])
u = T.auswerten("PASS a\n\nGESAMT 0/0 bestanden\n", "", 0)
check("„GESAMT 0/0 bestanden“ ist rot (Teilläufe ohne Ergebnis, RR3)", u["rot"], u["fehler"])
u = T.auswerten("PASS a\n\nGESAMT 1/1 bestanden\n", "", 1)
check("„GESAMT 1/1 bestanden“ mit Exit-Code ≠ 0 bleibt rot (RR3)", u["rot"], u["fehler"])
u = T.auswerten("PASS a\nGESAMT 1/1 bestanden\nPASS b\n", "", 0)
check("Prüfung nach der Schlusszeile: Lauf nicht abgeschlossen (abgebrochen, RR3)", u["rot"] and not u["abgeschlossen"], u["fehler"])
u = T.auswerten("", "", 0)
check("keine Prüfung ist rot", u["rot"])
u = T.auswerten(GUT, "", 0, skript="test_x.py", mindestzahlen={"test_x": 5})
check("Rückgang der Prüfungszahl gegen den letzten vollen Lauf ist rot", u["rot"] and any("nur 2" in f for f in u["fehler"]), u["fehler"])
u = T.auswerten(GUT, "", 0, skript="test_x.py", mindestzahlen={"test_x": 2})
check("gleiche Prüfungszahl ist grün", not u["rot"], u["fehler"])
u = T.auswerten("PASS a\nSKIP Rechnung | ccx fehlt\nALLE PASS\n", "", 0, skript="test_x.py", mindestzahlen={"test_x": 9})
check("Auslassung wird gezählt und angezeigt, Mindestzahl dann nicht verlangt",
      u["skips"] == [("Rechnung", "ccx fehlt")] and not u["rot"], u["skips"])
u = T.auswerten("SKIP Alles | Daten fehlen\nALLE TESTS BESTANDEN (übersprungen)\n", "", 0)
check("Skript nur mit Auslassungen ist nicht rot (keine Prüfung, aber sichtbar)", not u["rot"] and len(u["skips"]) == 1, u["fehler"])

# --- Testhelfer: Ausnahmen werden zur FAIL-Zeile
def lauf(code, **env):
    with tempfile.TemporaryDirectory() as d:
        pf = os.path.join(d, "test_dummy.py")
        with open(pf, "w", encoding="utf-8") as f:
            f.write(code)
        p = subprocess.run([sys.executable, os.path.join(HIER, "testhelfer.py"), pf], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env={**{k: v for k, v in os.environ.items() if k != "FEM_CCX_PFLICHT"}, "PYTHONIOENCODING": "utf-8", **env}, timeout=120)
    return p


p = lauf("print('PASS a', flush=True)\nraise ValueError('kaputt')\n")
check("Ausnahme im Skript: FAIL-Zeile, Exit-Code 1, Traceback", "FAIL Unbehandelte Ausnahme" in p.stdout and p.returncode == 1
      and "Traceback" in p.stderr, repr(p.stdout[-120:]))
p = lauf("import threading\nt = threading.Thread(target=lambda: 1 / 0)\nt.start(); t.join()\nprint('PASS a')\nprint('ALLE PASS')\n")
check("Ausnahme in einem Thread: FAIL-Zeile obwohl das Skript weiterläuft", "FAIL Unbehandelte Ausnahme (Thread" in p.stdout, repr(p.stdout[-160:]))
p = lauf("print('PASS a')\nprint('ALLE PASS')\n")
u = T.auswerten(p.stdout, p.stderr, p.returncode)
check("sauberes Skript über den Helfer: grün, Exit-Code 0", not u["rot"] and p.returncode == 0, u["fehler"])
p = lauf("print('PASS a')\nimport sys\nsys.exit(2)\n")
check("sys.exit(2) bleibt Exit-Code 2", p.returncode == 2, p.returncode)
code = "import sys\nsys.path.insert(0, %r)\nimport testhelfer\nok = testhelfer.ausgelassen('Rechnung', 'ccx fehlt')\nprint('PASS a')\nprint('ALLE PASS' if ok else 'FEHLER')\n" % HIER
p = lauf(code)
check("ohne FEM_CCX_PFLICHT: SKIP-Zeile", "SKIP Rechnung | ccx fehlt" in p.stdout and "FAIL" not in p.stdout, repr(p.stdout))
p = lauf(code, FEM_CCX_PFLICHT="1")
check("mit FEM_CCX_PFLICHT=1: fehlender Rechenkern ist FAIL", "FAIL Rechnung" in p.stdout, repr(p.stdout))

# RG-16 (VR1): Infozeilen „FEHLER: …“ des Programms sind keine Fehlermarke; „[OK ]“ zählt als Prüfung
u = T.auswerten("PASS a\nFEHLER: PCG-Zusammenbruch in Iteration 3 (p^T K p = -1e12). Modell ausreichend gelagert?\nALLES BESTANDEN\n", "", 0)
check("Infozeile „FEHLER: PCG-Zusammenbruch …“ ist keine Fehlermarke", not u["rot"] and not u["fails"], u["fehler"])
u = T.auswerten("PASS a\nFEHLER: 2/5 Prüfungen fehlgeschlagen\n", "", 1)
check("Schlusszeile „FEHLER: 2/5 …“ bleibt Fehlermarke (rot)", u["rot"] and u["fails"], u["fehler"])
u = T.auswerten("[OK ] T01 a (x)\n[OK ] T02 b\n\n0 FAIL\n", "", 0)
check("„[OK ]“-Zeilen zählen als bestandene Prüfungen, Schlusszeile „0 FAIL“ wird erkannt",
      u["n_pass"] == 2 and u["abgeschlossen"] and not u["rot"], f"{u['kurz']} {u['fehler']}")
u = T.auswerten("[OK ] T01 a\n[FAIL] T02 b (x)\n\n1 FAIL: T02\n", "", 1)
check("„[FAIL]“ neben „[OK ]“ bleibt rot", u["n_fail"] == 1 and u["rot"], u["fehler"])
u = T.auswerten("OK ohne Klammern\n0 FAIL\n", "", 0)
check("„OK“ ohne Klammern ist keine Prüfung (keine Prüfung ausgegeben → rot)", u["rot"] and u["n_pass"] == 0, u["fehler"])

print("ALLE PASS" if ok else "FEHLER", flush=True)
sys.exit(0 if ok else 1)
