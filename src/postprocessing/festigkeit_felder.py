"""Festigkeitsfelder: Auslastung und Sicherheit gegen Fließen bzw. Bruch (Q5).

Eine gemeinsame Rechnung für Hauptfenster (Voxelknoten und CAD-Ergebnisfläche) und Rechenbericht:
  Vergleichsspannung  σ = σ_vM (zäh) bzw. σ1 (spröde),  Kennwert R = Re bzw. Rm,
  Auslastung [%]      = 100 · max(σ, 0) / R,
  Sicherheit [-]      = R / σ, gekappt bei SAFETY_CAP,
  Ampel               = grün S ≥ 1,5, gelb 1 ≤ S < 1,5, rot S < 1.
Farbe: Rot bedeutet in beiden Feldern „kritisch“ (Auslastung hoch, Sicherheit niedrig); die Skalen sind fest verankert
(Auslastung 0 … 100 %, Sicherheit 1 … 3), damit Rot nicht schon bei unkritischer Beanspruchung erscheint.
Reine Rechenfunktionen ohne GUI – mit festen Sollwerten prüfbar."""
import numpy as np

SAFETY_NAME = "Sicherheit gegen Fließen (-)"      # F4: R/σ, gekappt bei SAFETY_CAP
UTIL_NAME = "Auslastung (%)"                      # F4: 100·σ/R
SAFETY_NAMES = [SAFETY_NAME, UTIL_NAME]
SAFETY_CAP = 10.0
AMPEL_GRUEN = 1.5                                 # Sicherheit ab der die Ampel grün ist
AMPEL_GELB = 1.0                                  # darunter rot (Auslastung > 100 %)
SICHERHEIT_ANZEIGE = (1.0, 3.0)                   # feste Farbskala der Sicherheit (S ≥ 3 einheitlich blau)
AUSLASTUNG_ANZEIGE = (0.0, 100.0)                 # feste Farbskala der Auslastung (> 100 % einheitlich magenta)
UEBERSCHRITTEN = "magenta"                        # Farbe für Werte außerhalb der Skala auf der kritischen Seite


def auslastung(sig, re):
    """Auslastung in % = 100 · max(σ, 0) / R (elementweise; R darf Feld oder Zahl sein, NaN bleibt NaN)."""
    return 100.0 * np.maximum(np.asarray(sig, dtype=np.float64), 0.0) / np.asarray(re, dtype=np.float64)


def sicherheit(sig, re):
    """Sicherheit = R / σ, gekappt bei SAFETY_CAP (σ ≤ 0 → Kappung)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.minimum(np.asarray(re, dtype=np.float64) / np.maximum(np.asarray(sig, dtype=np.float64), 1e-12), SAFETY_CAP)


def vergleichsspannung(vm, s1, part, kenn):
    """Vergleichsspannung je Punkt: Von-Mises, bei spröden Bauteilen S1. `kenn`: {Bauteilindex: (R oder None, spröde)}."""
    vm = np.asarray(vm, dtype=np.float64)
    sig = vm.copy()
    if s1 is None:
        return sig
    s1 = np.asarray(s1, dtype=np.float64)
    for pi, (_re, sprod) in kenn.items():
        if sprod:
            m = np.asarray(part) == pi
            sig[m] = s1[m]
    return sig


def felder(vm, s1, part, kenn):
    """(Sicherheit, Auslastung) je Punkt aus Von-Mises `vm`, größter Hauptspannung `s1` (oder None), Bauteil `part` je Punkt und
    Kennwerten `kenn` {Bauteilindex: (R oder None, spröde)}. Punkte von Bauteilen ohne R sind NaN. Rückgabe None, wenn kein
    Bauteil einen Kennwert hat. Wird auf Voxelknoten UND auf der CAD-Fläche aus der dort interpolierten Spannung gerechnet –
    nie die Sicherheit selbst interpolieren (R/σ ist nicht linear)."""
    part = np.asarray(part).astype(np.int64)
    sig = vergleichsspannung(vm, s1, part, kenn)
    re_pt = np.full(len(sig), np.nan)
    for pi, (re, _sprod) in kenn.items():
        if re is not None:
            re_pt[part == pi] = float(re)
    if not np.isfinite(re_pt).any():
        return None
    return sicherheit(sig, re_pt), auslastung(sig, re_pt)


def nachweis(vm, s1, part, kenn, namen, hypothese=None):
    """Nachweis je Bauteil (Liste von Einträgen wie `_safety_summary`): größte Vergleichsspannung, Auslastung, Sicherheit."""
    part = np.asarray(part).astype(np.int64)
    sig = vergleichsspannung(vm, s1, part, kenn)
    out = []
    for pi in sorted(kenn):
        re, sprod = kenn[pi]
        sel = part == pi
        if not sel.any():
            continue
        nm = namen[pi] if pi < len(namen) else f"Bauteil {pi + 1}"
        if re is None:
            out.append({"part": nm, "pi": pi, "re": None, "brittle": bool(sprod)})
            continue
        v = sig[sel]
        v = v[np.isfinite(v)]
        vmax = float(v.max()) if len(v) else 0.0
        out.append({"part": nm, "pi": pi, "re": float(re), "vm_max": vmax,
                    "util": float(auslastung(vmax, re)), "sf": float(sicherheit(vmax, re)),
                    "brittle": bool(sprod), "hyp": "σ1" if sprod else "σ_vM"})
    return out


def ampel(sf):
    """Ampelstufe zur Sicherheit: "gruen" (S ≥ 1,5), "gelb" (1 ≤ S < 1,5), "rot" (S < 1)."""
    return "gruen" if sf >= AMPEL_GRUEN else ("gelb" if sf >= AMPEL_GELB else "rot")


FARBSKALA = "standard"          # UX1: vom Nutzer gewählt (Einstellungen); „standard“ = bunt wie bisher


def farbkarte(name):
    """Farbkarte des Feldes. Verschiebung jet, Sicherheit „turbo“ umgekehrt (Rot = kritisch = niedrig), sonst turbo.
    Hat der Nutzer eine andere Skala gewählt (z. B. farbenblind-tauglich), gilt sie für alle Felder; bei der Sicherheit
    umgekehrt (kritisch = niedrig = hell wie bei hoher Spannung)."""
    if FARBSKALA != "standard":
        return FARBSKALA + ("_r" if name == SAFETY_NAME else "")
    if name == SAFETY_NAME:
        return "turbo_r"
    return "jet" if "Verschiebung" in str(name) else "turbo"


def farbbereich(name):
    """Feste Farbskala (min, max) für Festigkeitsfelder, sonst None (Skala von Minimum bis Maximum der Daten)."""
    if name == UTIL_NAME:
        return AUSLASTUNG_ANZEIGE
    if name == SAFETY_NAME:
        return SICHERHEIT_ANZEIGE
    return None


SPITZE_FAKTOR = 5.0          # AB1: Einzelspitze = Maximum mehr als das 5-fache des 99,5-%-Wertes
SPITZE_QUANTIL = 99.5


def robuster_bereich(werte, lo=None, hi=None):
    """AB1 (GW1-Wunsch): Standardskala (Minimum … Maximum) ohne Einzelspitze. Liegt das Maximum mehr als das 5-fache über dem
    99,5-%-Wert (Spindel Rapid: 77 879 MPa am Gewindeauslauf, sonst unter 400 MPa – das Bild war einfarbig), reicht die Skala nur
    bis zum 99,5-%-Wert. Rückgabe ((lo, hi_skala), spitze) – `spitze` ist das echte Maximum oder None, wenn nichts gekappt wird."""
    w = np.asarray(werte, dtype=np.float64).ravel()
    w = w[np.isfinite(w)]
    if not len(w):
        return (lo if lo is not None else 0.0, hi if hi is not None else 1.0), None
    lo = float(w.min()) if lo is None else float(lo)
    hi = float(w.max()) if hi is None else float(hi)
    # EX2 (N174): Felder, die meist 0 sind (Kontaktdruck: 0,8 % der Flächenknoten tragen), Quantil nur über die belasteten
    # Werte – sonst liegt der 99,5-%-Wert im Rauschen der Nullen (Zahnradpaar S1: Skala 0 … 42,6 MPa bei Max 1 870 MPa)
    genug = len(w) >= 200
    if genug and float(w.min()) >= 0.0 and np.mean(w > 0.0) < 0.5 and int(np.sum(w > 0.0)) >= 20:
        w = w[w > 0.0]
    if genug and hi > 0.0:
        q = float(np.percentile(w, SPITZE_QUANTIL))
        if q > 0.0 and hi > SPITZE_FAKTOR * q:
            return (lo, q), hi
    return (lo, hi), None


def grenz_beschriftung(unten, oben, lo=None, hi=None):
    """Deutsche Beschriftung der Felder unter/über der Skala (statt „Below“/„Above“); nur für gesetzte Grenzfarben.
    Mit lo/hi steht der Grenzwert dabei, z. B. „unter 1“."""
    kw = {}
    if unten:
        kw["below_label"] = "unter" if lo is None else f"unter {lo:.3g}"
    if oben:
        kw["above_label"] = "über" if hi is None else f"über {hi:.3g}"
    return kw


def manuelle_grenzfarben(name):
    """(unterhalb, oberhalb) bei manueller Skala. Festigkeitsfelder behalten ihre Regel (nur die kritische Seite magenta, die
    andere Seite läuft mit der Farbkarte weiter): bei der Sicherheit ist niedrig = Rot, also darf „über“ nicht wieder Rot
    werden (UI2, Nutzerfund 11.11.). Alle anderen Felder: blau unter, magenta über der Skala (N52: Dunkelrot war von den roten Skalenfarben kaum zu unterscheiden)."""
    if name in (UTIL_NAME, SAFETY_NAME):
        return farbgrenzen_farben(name)
    return "blue", UEBERSCHRITTEN


def farbgrenzen_farben(name):
    """(Farbe unterhalb, Farbe oberhalb) der festen Skala; nur die kritische Seite ist magenta."""
    if name == UTIL_NAME:
        return None, UEBERSCHRITTEN
    if name == SAFETY_NAME:
        return UEBERSCHRITTEN, None
    return None, None
