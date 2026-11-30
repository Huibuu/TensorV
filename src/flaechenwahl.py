"""Gespeicherte Flächenwahl (Flächen-Kennungen) gegen die aktuelle Geometrie auflösen – tolerant (PM1).

Die Kennung einer CAD-Fläche ist `Typ_Fläche_X_Y_Z` (siehe fenster/hilfen.face_hash). Nach Booleschen Operationen kippt
manchmal das Vorzeichen einer Null („-0.000“ statt „0.000“) oder die letzte Stelle rundet anders; ein Vergleich der
Zeichenketten findet die Fläche dann nicht, obwohl sie dieselbe ist. Hier wird deshalb wie beim Laden der Randbedingungen
(projekt_io, auftrag.flaeche_zu_hash) gleicher Typ und Fläche/Schwerpunkt innerhalb einer Toleranz verglichen, die zur
Modellgröße passt. Reine Python-/numpy-Funktionen ohne Qt, damit Rapid-Kern, Fenster und Tests dasselbe benutzen.
"""
import numpy as np


def toleranzen(diagonale):
    """Toleranzen (Fläche in mm², Koordinate in mm) relativ zur Modelldiagonale – wie fenster/hilfen.flaechen_toleranzen."""
    s = min(max(float(diagonale or 100.0) / 100.0, 0.1), 100.0)
    return max(1e-2 * s * s, 2e-3), max(1e-2 * s, 2e-3)


def zerlegen(h):
    """'Typ_Fläche_X_Y_Z' → (Typ, np.array([Fläche, X, Y, Z])) oder None."""
    try:
        teile = str(h).split("_")
        werte = [float(t) for t in teile[-4:]]
        return "_".join(teile[:-4]), np.array(werte)
    except (ValueError, TypeError):
        return None


def aufloesen(flaechen, hashes, diagonale):
    """Gespeicherte Kennungen `hashes` den Flächen zuordnen.

    flaechen: Liste (Fläche, Kennung) der aktuellen Geometrie (ein Bauteil). Rückgabe (gefunden, fehlend): gefunden = Liste
    der Flächen (ohne Doppelte, Reihenfolge der Kennungen), fehlend = Kennungen ohne Fläche in der Toleranz."""
    tol_a, tol_k = toleranzen(diagonale)
    genau = {}
    for f, h in flaechen:
        genau.setdefault(h, f)
    parsed = [(zerlegen(h), f) for f, h in flaechen]
    gefunden, fehlend, belegt = [], [], set()
    for h in hashes:
        f = genau.get(h)
        if f is None:
            ziel = zerlegen(h)
            if ziel is not None:
                best, bd = None, 1.0
                for p, g in parsed:
                    if p is None or p[0] != ziel[0]:
                        continue
                    d = max(abs(p[1][0] - ziel[1][0]) / tol_a, float(np.max(np.abs(p[1][1:] - ziel[1][1:]))) / tol_k)
                    if d <= bd:
                        best, bd = g, d
                f = best
        if f is None:
            fehlend.append(h)
        elif id(f) not in belegt:
            belegt.add(id(f))
            gefunden.append(f)
    return gefunden, fehlend
