"""PR10: Kreuzprüfungs-Fälle P21–P30 – dieselben Projekte und Sollwerte wie die Voxelfälle, gerechnet im Exact-Modus.

Aufruf: venv\\Scripts\\python.exe tests\\erzeuge_faelle_pr10.py
Je Fall entstehen validation/cases/P<n>_<Name>.json (Kopie des Voxel-Projekts; cad_path zeigt weiter auf die .stp des
Voxelfalls) und .probes.json (Messgrößen, Sollwerte, Toleranzen UNVERÄNDERT vom Voxelfall; dazu "modus": "praezise",
"vergleich": <Voxelfall>, "netz": Vorgaben). Die Differenz Rapid <-> Exact je Messgröße ist die Kennzahl der
Voxelgenauigkeit (Doku 30 "Gruppe Exact").
"""
import json
import os

HIER = os.path.dirname(os.path.abspath(__file__))
FAELLE = os.path.join(os.path.dirname(HIER), "validation", "cases")

# (P-ID, Voxelfall, Kurztitel, Netzvorgaben)
PAARE = [
    ("P21_H2_Hohlkugel_schraeg_Innendruck", "H2_Hohlkugel_schraeg_Innendruck", "Hohlkugel schräg unter Innendruck (H2)", {}),
    ("P22_H4_Rohr_Aussen_Eingespannt_schraeg", "H4_Rohr_Aussen_Eingespannt_schraeg", "Rohr außen eingespannt, schräg (H4)", {}),
    ("P23_H5_Duennwandrohr_Innendruck", "H5_Duennwandrohr_Innendruck", "Dünnwandrohr unter Innendruck (H5)", {}),
    ("P24_H6_Kragbalken_schraeg", "H6_Kragbalken_schraeg", "Kragbalken schräg im Raum (H6)", {}),
    ("P25_H7_Block_Bettung", "H7_Block_Bettung", "Block auf elastischer Bettung (H7)", {}),
    ("P26_H8_Wuerfel_Gleitlager_schraeg", "H8_Wuerfel_Gleitlager_schraeg", "Würfel mit schrägen Gleitlagern (H8)", {}),
    ("P27_C1_Welle_Biegung_Torsion", "C1_Welle_Biegung_Torsion", "Welle unter Biegung und Torsion (C1)", {}),
    ("P28_C2_Rohr_Druck_Axialzug", "C2_Rohr_Druck_Axialzug", "Rohr unter Innendruck und Axialzug (C2)", {}),
    ("P29_LS8_Rutschgrenze_Axiallast_Haften", "LS8_Rutschgrenze_Axiallast_Haften",
     "Rutschgrenze mit Axiallast, Querlast unter μ·F_K (LS8)", {"h_max": 4.0, "kontakt_h": 2.5}),
    ("P30_LS8G_Rutschgrenze_Axiallast_Gleiten", "LS8G_Rutschgrenze_Axiallast_Gleiten",
     "Rutschgrenze mit Axiallast, Querlast über μ·F_K (LS8G)", {"h_max": 4.0, "kontakt_h": 2.5}),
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
