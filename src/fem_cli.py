"""
Kommandozeile für Variantenrechnungen ohne Fenster (Roadmap F20, Doku 37).

    python -m src.fem_cli projekt.json --voxel 2e6 [--wert "Kraft=0,0,-1000"] [--variante NAME]

Druckt die Zusammenfassung der Rechnung als JSON (Exit-Code 1 bei Fehlschlag oder Nicht-Konvergenz).
"""
import argparse
import json
import sys


def _zahlen(text):
    teile = [float(t) for t in text.replace(";", ",").split(",") if t.strip()]
    return teile[0] if len(teile) == 1 else teile


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fem_cli", description="Projekt ohne Fenster rechnen")
    ap.add_argument("projekt", help="Projektdatei (JSON)")
    ap.add_argument("--voxel", type=float, help="gewünschte Voxelzahl, z. B. 2e6")
    ap.add_argument("--aufloesung", type=int, help="Voxel entlang der längsten Kante (statt --voxel)")
    ap.add_argument("--wert", action="append", default=[], metavar="NAME=W[,W,W]",
                    help="Randbedingung ändern (Text oder Index = Betrag/Vektor), mehrfach möglich")
    ap.add_argument("--variante", help="Ergebnis unter diesem Namen als Variante speichern")
    ap.add_argument("--grosses-netz", action="store_true", help="GPU-Speicherwarnung mit Ja beantworten")
    a = ap.parse_args(argv)

    from src.fem_api import Projekt
    p = Projekt(a.projekt, erlaube_grosses_netz=a.grosses_netz)
    try:
        for eintrag in a.wert:
            if "=" not in eintrag:
                ap.error(f"--wert „{eintrag}“: erwartet NAME=Wert")
            name, wert = eintrag.rsplit("=", 1)
            name = name.strip()
            p.setze_wert(int(name) if name.isdigit() else name, _zahlen(wert))
        voxel = None if a.aufloesung else (int(a.voxel) if a.voxel else None)
        e = p.loese(aufloesung=a.aufloesung, voxel=voxel)
        out = e.zusammenfassung()
        if a.variante:
            out["variante"] = e.speichere_variante(a.variante)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except (RuntimeError, KeyError, ValueError, IndexError) as ex:
        print(json.dumps({"fehler": str(ex)}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        p.schliessen()


if __name__ == "__main__":
    sys.exit(main())
