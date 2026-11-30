# testart: cpu
"""GW2 (Anwender): Prüfliste vor dem Rechnen – „Kontaktflächen zu dicht für die Voxelgröße“.

Die Prüfung kennt keine Bauteilart (Gewinde, Rippe …): sie sucht gegenüberliegende Kontaktflächen EINES Bauteils, die näher
als 2 Voxel beieinander liegen. Geprüft an einfachen Körpern mit bekannter Dicke (Sollwerte aus der Geometrie):
  dünne Platte 0,4 mm, Voxel 0,3 mm  → gemeldet, kleinster Abstand ≈ 0,4 mm (± 0,05), Ort auf der Mittelebene
  dicke Platte 3 mm,  Voxel 0,3 mm   → nicht gemeldet
  dünne Platte 0,4 mm, Voxel 0,1 mm  → nicht gemeldet (fein genug)
  zwei getrennte Flächen gleicher Richtung (Treppe) → nicht gemeldet (nicht gegenüber)
Aufruf: venv\\Scripts\\python.exe tests\\test_kontakt_dicht.py (Dauer ≈ 5 s)"""
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from build123d import Box, Pos  # noqa: E402

from src.fenster.pruefliste import kontaktflaechen_zu_dicht  # noqa: E402


ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def _ebenen_z(koerper):
    return [f for f in koerper.faces() if abs(abs(f.normal_at().Z) - 1.0) < 1e-9]


d, orte = kontaktflaechen_zu_dicht(_ebenen_z(Box(10, 10, 0.4)), 0.3)
check("dünne Platte 0,4 mm bei Voxel 0,3 mm gemeldet, Abstand 0,4 ± 0,05 mm, Ort auf der Mittelebene",
      d is not None and abs(d - 0.4) < 0.05 and orte and all(abs(o[2]) < 0.05 for o in orte), f"d = {d}, {len(orte)} Orte")
d, orte = kontaktflaechen_zu_dicht(_ebenen_z(Box(10, 10, 3.0)), 0.3)
check("dicke Platte 3 mm bei Voxel 0,3 mm nicht gemeldet", d is None and not orte, f"d = {d}")
d, orte = kontaktflaechen_zu_dicht(_ebenen_z(Box(10, 10, 0.4)), 0.1)
check("dünne Platte 0,4 mm bei Voxel 0,1 mm nicht gemeldet (fein genug)", d is None and not orte, f"d = {d}")
treppe = Box(10, 10, 2) + Pos(0, 5, 1.2) * Box(10, 10, 0.4)          # zwei Oberseiten 0,4 mm übereinander
oben = [f for f in treppe.faces() if f.normal_at().Z > 0.99]
d, orte = kontaktflaechen_zu_dicht(oben, 0.3)
check("zwei Flächen gleicher Richtung 0,4 mm übereinander nicht gemeldet (nicht gegenüber)",
      len(oben) == 2 and d is None and not orte, f"{len(oben)} Flächen, d = {d}")

print("ALLES PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
