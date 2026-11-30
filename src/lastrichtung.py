"""Kraft mit Betrag und Richtung (Paket VK1, Anwenderwunsch).

Die Kraftart „Betrag + Richtung“ ist eine Eingabehilfe: aus dem Betrag und einer Richtung (Punkt A → Punkt B, gerade Kante
oder x/y/z-Anteile) werden die drei Komponenten berechnet. Gespeichert und gerechnet wird eine ganz normale „Kraft Vektor“
(`bc["value"]` = Komponenten im Modellsystem, `bc["art"]` = KRAFT_VEKTOR) – Rapid, Exact, Lastfälle, Lastschritte und
Rückgängig behandeln sie deshalb wie jede andere Vektorkraft (kein eigener Rechenweg, Ergebnis identisch).
Zusätzlich merkt sich `bc["kraft_richtung"]` (EXTRA_BC_KEYS) nur, WIE die Richtung entstanden ist (Anzeige im Eigenschaftsfeld).

Reine Zahlenfunktionen ohne Qt/Rechenkern; Einheiten intern mm und N.
"""
import numpy as np

MODUS_PUNKTE = "punkte"
MODUS_KANTE = "kante"
MODUS_KOMPONENTEN = "komponenten"
MODUS_TEXTE = {MODUS_PUNKTE: "Von Punkt A nach Punkt B", MODUS_KANTE: "Richtung einer geraden Kante",
               MODUS_KOMPONENTEN: "x-, y-, z-Anteile der Richtung"}
MODI = tuple(MODUS_TEXTE)
KLEIN = 1e-12


def _vec3(v, was):
    try:
        a = np.asarray([float(c) for c in v], dtype=float).reshape(3)
    except (TypeError, ValueError):
        raise ValueError(f"{was}: bitte drei gültige Zahlen angeben.")
    if not np.all(np.isfinite(a)):
        raise ValueError(f"{was}: bitte drei endliche Zahlen angeben.")
    return a


def einheitsvektor(v, was="Richtung"):
    """Richtung (Vektor beliebiger Länge) → Einheitsvektor; Länge 0 → ValueError mit Hinweis."""
    a = _vec3(v, was)
    n = float(np.linalg.norm(a))
    if n < KLEIN:
        raise ValueError(f"{was}: Der Vektor hat die Länge 0 – es ist keine Richtung erkennbar.")
    return a / n


def richtung_punkte(a, b):
    """Einheitsvektor von Punkt A nach Punkt B (Modellsystem)."""
    pa, pb = _vec3(a, "Punkt A"), _vec3(b, "Punkt B")
    if float(np.linalg.norm(pb - pa)) < KLEIN:
        raise ValueError("Punkt A und Punkt B sind derselbe Punkt – bitte zwei verschiedene Punkte wählen.")
    return einheitsvektor(pb - pa, "Richtung von A nach B")


def richtung_kante(start, ende, umkehren=False):
    """Einheitsvektor entlang einer geraden Kante (Anfang → Ende; `umkehren`: Ende → Anfang)."""
    r = einheitsvektor(_vec3(ende, "Kantenende") - _vec3(start, "Kantenanfang"), "Kante")
    return -r if umkehren else r


def komponenten(betrag, richtung):
    """Kraftkomponenten (Fx, Fy, Fz) = Betrag × Einheitsvektor der Richtung. Negativer Betrag = Gegenrichtung. Rundungsreste
    unter 1e-12 · |Betrag| werden 0 (z. B. Richtung exakt in x: (1000, 0, 0) statt (1000, 6e-14, 0))."""
    r = einheitsvektor(richtung)
    b = float(betrag)
    if not np.isfinite(b):
        raise ValueError("Der Betrag ist keine endliche Zahl.")
    k = b * r
    grenze = 1e-12 * max(abs(b), 1e-300)
    return [0.0 if abs(c) <= grenze else float(f"{c:.15g}") for c in k]


def beschreibung(meta):
    """Kurztext zur Herkunft der Richtung (Eigenschaftsfeld, Tooltip); leer bei fehlenden Angaben."""
    if not isinstance(meta, dict):
        return ""
    try:
        modus = meta.get("modus")
        b = float(meta.get("betrag"))
        r = [float(c) for c in meta.get("richtung")]
    except (TypeError, ValueError):
        return ""
    rt = "(" + "; ".join(f"{c:+.4f}".replace(".", ",") for c in r) + ")"
    if modus == MODUS_PUNKTE:
        a, p = meta.get("a"), meta.get("b")
        return f"{b:g} N von Punkt A {_p(a)} nach Punkt B {_p(p)}, Richtung {rt}"
    if modus == MODUS_KANTE:
        return f"{b:g} N entlang einer Kante, Richtung {rt}" + (" (umgekehrt)" if meta.get("umkehren") else "")
    return f"{b:g} N in Richtung {rt}"


def _p(p):
    try:
        return "(" + "; ".join(f"{float(c):.4g}".replace(".", ",") for c in p) + ")"
    except (TypeError, ValueError):
        return "(?)"


def meta_bauen(modus, betrag, richtung, a=None, b=None, umkehren=False):
    """Herkunftsangabe für `bc["kraft_richtung"]` (JSON-fähig, Modellsystem, mm/N)."""
    if modus not in MODI:
        raise ValueError(f"Unbekannte Richtungsart „{modus}“.")
    m = {"modus": modus, "betrag": float(betrag), "richtung": [float(c) for c in einheitsvektor(richtung)]}
    if modus == MODUS_PUNKTE:
        m["a"], m["b"] = [float(c) for c in a], [float(c) for c in b]
    if modus == MODUS_KANTE:
        m["umkehren"] = bool(umkehren)
    return m


def passt_zum_wert(meta, wert, rel=1e-9):
    """Stimmt die gemerkte Herkunft noch mit den Komponenten überein? (Nach Bearbeiten der Komponenten gilt sie nicht mehr.)"""
    try:
        soll = komponenten(meta["betrag"], meta["richtung"])
        ist = [0.0 if c is None else float(c) for c in wert]
    except (KeyError, TypeError, ValueError):
        return False
    skala = max(abs(float(meta["betrag"])), 1e-300)
    return len(ist) == 3 and all(abs(s - i) <= rel * skala for s, i in zip(soll, ist))
