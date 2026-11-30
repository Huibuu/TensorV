"""Zusammenfassung des pytest-Laufs für die Seite des GitHub-Laufs (Markdown auf stdout).

Aufruf: python .github/ci_zusammenfassung.py pytest-ergebnis.xml
Zeigt je Marker-Gruppe bestanden/fehlgeschlagen und nennt die übersprungenen GPU-Fälle ausdrücklich."""
import sys
import xml.etree.ElementTree as ET


def main(pfad):
    try:
        wurzel = ET.parse(pfad).getroot()
    except (OSError, ET.ParseError):
        print("## Tests\n\nKeine Ergebnisdatei – der Lauf ist vor oder in pytest abgebrochen.")
        return
    faelle = wurzel.iter("testcase")
    bestanden, fehler, uebersprungen, dauer = [], [], [], 0.0
    pruefungen, auslassungen = 0, []                # Prüfungen innerhalb der Skripte (user_properties) und SKIP-Zeilen (TS1/T5)
    for f in faelle:
        name = f.get("classname", "").split(".")[-1] or f.get("name")
        dauer += float(f.get("time", 0) or 0)
        for e in f.iter("property"):
            if e.get("name") == "pruefungen":
                pruefungen += int(e.get("value") or 0)
            elif e.get("name") == "auslassung":
                auslassungen.append((name, e.get("value", "")))
        if f.find("failure") is not None or f.find("error") is not None:
            fehler.append(name)
        elif f.find("skipped") is not None:
            uebersprungen.append((name, f.find("skipped").get("message", "")))
        else:
            bestanden.append((name, float(f.get("time", 0) or 0)))
    keine_gpu = [n for n, m in uebersprungen if "keine GPU" in m]
    print("## Tests auf GitHub\n")
    print(f"**{len(bestanden)} bestanden, {len(fehler)} fehlgeschlagen, {len(uebersprungen)} übersprungen** "
          f"(Rechenzeit der Fälle {dauer / 60:.1f} min)\n")
    print(f"Prüfungen in den Skripten: **{pruefungen}**; ausgelassene Abschnitte: **{len(auslassungen)}**.\n")
    if auslassungen:
        print("**Ausgelassen (zählt nicht als bestanden):**\n")
        for n, a in auslassungen:
            print(f"- {n}: {a}")
        print()
    if fehler:
        print("**Fehlgeschlagen:** " + ", ".join(fehler) + "\n")
    print(f"Übersprungen: keine GPU – {len(keine_gpu)} Fälle (laufen nur lokal in der Suite).\n")
    if len(keine_gpu) != len(uebersprungen):
        print("Anderweitig übersprungen: " + ", ".join(f"{n} ({m})" for n, m in uebersprungen if "keine GPU" not in m) + "\n")
    print("| Fall | Zeit |\n|---|---|")
    for n, t in sorted(bestanden, key=lambda x: -x[1]):
        print(f"| {n} | {t:.0f} s |")


if __name__ == "__main__":
    main(sys.argv[1])
