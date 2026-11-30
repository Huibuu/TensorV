"""RP1 (Fernpunkt-Lagerung, Doku 59 N20): Exact-Fälle P31–P33 zu den Voxelfällen RP1–RP3 – dieselben Projekte und Sollwerte,
gerechnet im Modus Exact (Tet10 + CalculiX), wie tests/erzeuge_faelle_pr10.py.

Aufruf: venv\\Scripts\\python.exe tests\\erzeuge_faelle_rp1.py
Voraussetzung: validation/generate_cases.py hat die Voxelfälle RP1–RP3 erzeugt (Projekt .json, Messgrößen .probes.json, .stp).
"""
import json
import os

HIER = os.path.dirname(os.path.abspath(__file__))
FAELLE = os.path.join(os.path.dirname(HIER), "validation", "cases")

# (P-ID, Voxelfall, Kurztitel, Netzvorgaben)
PAARE = [
    ("P31_RP1_Kragbalken_Fernpunkt_eingespannt", "RP1_Kragbalken_Fernpunkt_eingespannt",
     "Kragbalken eingespannt über einen Fernpunkt außerhalb (RP1)", {}),
    ("P32_RP2_Balken_Fernpunkt_Gelenkachse", "RP2_Balken_Fernpunkt_Gelenkachse",
     "Balken mit Fernpunkt, nur Drehung um y frei (RP2)", {}),
    ("P33_RP3_Kragbalken_Fernpunkt_Absenkung", "RP3_Kragbalken_Fernpunkt_Absenkung",
     "Kragbalken mit vorgegebener Absenkung am Fernpunkt (RP3)", {}),
    ("P34_RP4_Kragbalken_Fernpunkt_nachgiebig", "RP4_Kragbalken_Fernpunkt_nachgiebig",
     "Kragbalken eingespannt über einen nachgiebigen Fernpunkt (RP4)", {}),
]


def main():
    for pid, voxel, titel, netz in PAARE:
        with open(os.path.join(FAELLE, f"{voxel}.json"), encoding="utf-8") as fh:
            projekt = json.load(fh)
        with open(os.path.join(FAELLE, f"{voxel}.probes.json"), encoding="utf-8") as fh:
            probes = json.load(fh)
        probes.update({"id": pid, "title": f"Exact-Modus: {titel}, Tet10 – Kreuzprüfung zum Voxelfall {voxel}",
                       "modus": "praezise", "vergleich": voxel, "netz": netz})
        with open(os.path.join(FAELLE, f"{pid}.json"), "w", encoding="utf-8") as fh:
            json.dump(projekt, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(FAELLE, f"{pid}.probes.json"), "w", encoding="utf-8") as fh:
            json.dump(probes, fh, ensure_ascii=False, indent=2)
        print("geschrieben:", pid)


if __name__ == "__main__":
    main()
