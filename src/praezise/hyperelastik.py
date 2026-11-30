"""Hinweise für Gummibauteile (hyperelastisch) nach einer Exact-Rechnung (PR5, Doku 51 § 8) – ohne Qt.

Zwei Prüfungen je hyperelastischem Bauteil, aus dem Verschiebungsfeld des Schrittendes:
1. **Stabilitätsbereich der Parameter überschritten:** Hauptstreckungen λ je Element (Deformationsgradient F im
   Schwerpunkt des Tet10) gegen den Bereich um λ = 1, in dem die Parameter in allen drei Versuchsarten Drucker-stabil
   sind (werkstoff_anpassung.drucker_pruefen, WD1). Außerhalb kann das Modell Spannungen mit falschem Verlauf liefern
   (Erweichen, Verzweigung) – das Ergebnis ist dort nicht durch die Werkstoffdaten gedeckt.
2. **Elemente stark verzerrt:** Verhältnis größte/kleinste Hauptstreckung je Element über GRENZE_VERZERRUNG oder
   J = det F ≤ GRENZE_J. Stark verzerrte Tet10 rechnen zu steif bzw. bringen die Newton-Iteration zum Abbruch.
"""
import numpy as np

# Ableitungen der Tet10-Formfunktionen im Schwerpunkt (L1 … L4 = ¼) nach (ξ, η, ζ) = (L2, L3, L4), L1 = 1 − ξ − η − ζ.
# Reihenfolge CalculiX/VTK: Ecken 1–4, Kanten 12, 23, 31, 14, 24, 34. Ecken: dN/dL = 4L − 1 = 0; Kante ij: 4·L_j bzw. 4·L_i.
_KANTEN = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]
_DL = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)     # dL_i/d(ξ, η, ζ)
_DN = np.zeros((10, 3))
for _k, (_i, _j) in enumerate(_KANTEN):
    _DN[4 + _k] = 4 * 0.25 * (_DL[_i] + _DL[_j])
STAB_BEREICH = (0.05, 20.0)      # λ-Bereich, in dem der stabile Bereich gesucht wird
GRENZE_VERZERRUNG = 8.0          # λ_max/λ_min eines Elements (Doku 33 „PR5“: gemessen am Gummipuffer)
GRENZE_J = 0.0                   # Volumenverhältnis det F ≤ 0: Element durchgeschlagen


def hauptstreckungen(knoten, tets, u):
    """Hauptstreckungen (n × 3, aufsteigend) und J = det F je Element im Schwerpunkt des Tet10."""
    X = knoten[tets]                                      # (n, 10, 3)
    x = X + u[tets]
    J0 = np.einsum("nai,aj->nij", X, _DN)                 # dX/dξ
    J1 = np.einsum("nai,aj->nij", x, _DN)                 # dx/dξ
    F = J1 @ np.linalg.inv(J0)
    lam = np.sqrt(np.clip(np.linalg.eigvalsh(np.einsum("nki,nkj->nij", F, F)), 0.0, None))
    return lam, np.linalg.det(F)


def stabiler_bereich(modell, p):
    """Größter λ-Bereich um 1, in dem die Parameter in allen Versuchsarten Drucker-stabil sind: (λ_unten, λ_oben);
    Grenzen von STAB_BEREICH bedeuten „bis dahin stabil“."""
    from src.werkstoff_anpassung import drucker_pruefen
    st = drucker_pruefen(modell, {k: float(v) for k, v in p.items()}, bereich=STAB_BEREICH, n_punkte=800)
    lo, hi = STAB_BEREICH
    for stellen in st["instabil"].values():
        for a, b in stellen:
            if b <= 1.0:
                lo = max(lo, b)
            elif a >= 1.0:
                hi = min(hi, a)
            else:                                         # instabil schon bei kleinen Verformungen
                return 1.0, 1.0
    return lo, hi


def energie(modell, p, lam):
    """Formänderungsenergie W(λ1, λ2, λ3) wie CalculiX: isochor (λ̄ = J^(−1/3)·λ) + Σ (J − 1)^(2i)/Di; D = 0 → kein Term.
    λ darf komplex sein (Differenzenschritt in hauptspannungen). Sollwerte der Fälle P10–P12 und der Prüfungen."""
    l1, l2, l3 = lam
    J = l1 * l2 * l3
    f = J ** (-1.0 / 3.0)
    b = (f * l1, f * l2, f * l3)
    I1 = b[0] ** 2 + b[1] ** 2 + b[2] ** 2
    I2 = (b[0] * b[1]) ** 2 + (b[1] * b[2]) ** 2 + (b[2] * b[0]) ** 2
    if modell == "neo_hooke":
        w = p["C10"] * (I1 - 3)
    elif modell == "mooney_rivlin":
        w = p["C10"] * (I1 - 3) + p["C01"] * (I2 - 3)
    elif modell == "yeoh":
        w = p["C10"] * (I1 - 3) + p["C20"] * (I1 - 3) ** 2 + p["C30"] * (I1 - 3) ** 3
    elif modell == "ogden":
        n = sum(1 for k in p if k.startswith("MU"))
        w = sum(2 * p[f"MU{i}"] / p[f"ALPHA{i}"] ** 2 * (sum(x ** p[f"ALPHA{i}"] for x in b) - 3) for i in range(1, n + 1))
    else:
        raise ValueError(f"Unbekanntes Modell „{modell}“.")
    for i in range(1, 7):
        d = p.get(f"D{i}", 0.0)
        if d:
            w = w + (J - 1) ** (2 * i) / d
    return w


def hauptspannungen(modell, p, lam):
    """Cauchy-Hauptspannungen σi = λi/J·∂W/∂λi (komplexer Differenzenschritt, genau bis auf Rundung)."""
    lam = np.asarray(lam, float)
    J = float(lam.prod())
    h = 1e-30
    out = np.empty(3)
    for i in range(3):
        z = lam.astype(complex)
        z[i] += 1j * h
        out[i] = lam[i] / J * energie(modell, p, z).imag / h
    return out


def spannung_homogen(modell, p, F):
    """Cauchy-Spannung (3 × 3) eines homogenen Zustands mit Deformationsgradient F: σ = Σ σi·ni·niᵀ in den Eigenrichtungen
    von B = F·Fᵀ (isotroper Werkstoff)."""
    F = np.asarray(F, float)
    ew, ev = np.linalg.eigh(F @ F.T)
    s = hauptspannungen(modell, p, np.sqrt(ew))
    return (ev * s) @ ev.T


def ursache_nichtkonvergenz(auftrag, netz, knoten, am_rand):
    """Vermutete Ursache und Abhilfe, wenn die Rechnung an einem Knoten (0-basiert) eines Gummibauteils nicht konvergiert;
    None, wenn der Knoten in keinem Gummibauteil liegt. Am Rand eines Lagers bzw. einer vorgegebenen Verschiebung faltet
    sich die freie Gummioberfläche bei starker Stauchung ein (Kerbe an der Klebekante, Doku 33 „PR5“: Puffer S = 0,5 bei
    ≈ 16,5 %) – ohne Kontakt gibt es dahinter keinen Gleichgewichtszustand."""
    namen = [b.name for t, b in enumerate(auftrag.bauteile) if b.werkstoff.verhalten == "hyperelastisch"
             and 0 <= knoten < len(netz.knoten) and np.any(netz.tets[netz.tet_teil == t] == knoten)]
    if not namen:
        return None
    teile = ", ".join(f"„{n}“" for n in namen)
    if not am_rand:                  # nahe am Rand: Abstand zu Knoten fester/verschobener Flächen < 3 Kantenlängen
        # (Symmetrie- und Gleitlager zählen nicht: dort faltet sich nichts ein)
        from src.bc_arten import Art, LAGER_FEST
        rand = [f for r in auftrag.aktive_randbedingungen() if r.typ == "displacement" or Art(r.art) in LAGER_FEST
                for f in r.flaechen]
        kn = netz.knoten_von(rand) if rand else []
        if len(kn):
            el = np.nonzero(np.any(netz.tets == knoten, axis=1))[0]
            X = netz.knoten[netz.tets[el, :4]]
            h = float(np.linalg.norm(X - X.mean(axis=1, keepdims=True), axis=2).mean()) * 1.63   # ≈ Kantenlänge
            am_rand = float(np.linalg.norm(netz.knoten[kn] - netz.knoten[knoten], axis=1).min()) < 3.0 * h
    if am_rand:
        return (f"Gummi ({teile}): am Rand einer festen bzw. verklebten Fläche faltet sich die freie Oberfläche bei starker "
                "Stauchung ein (Kerbe an der Klebekante); ohne Kontakt geht die Rechnung dort nicht weiter.",
                "Stauchung bzw. Last verringern (das Teilergebnis bis hierher ist gültig); Klebekante verrunden oder "
                "fasen; mit Kontakt zur Platte rechnen.")
    return (f"Gummi ({teile}): örtliche Instabilität oder stark verzerrte Elemente (große Stauchung, Knick der Oberfläche).",
            "Last in mehrere Lastschritte teilen; Netz an dieser Stelle feiner; Werkstoffparameter auf Stabilität prüfen "
            "(Werkstoffverhalten → Stabilität).")


def _ort(x):
    return f"({x[0]:.4g}; {x[1]:.4g}; {x[2]:.4g}) mm"


def pruefen(auftrag, netz, felder):
    """Hinweise (Texte) für alle hyperelastischen Bauteile eines Schrittergebnisses (Feld `displacements`)."""
    if "displacements" not in felder:
        return []
    u = np.asarray(felder["displacements"], float)
    out = []
    for t, b in enumerate(auftrag.bauteile):
        w = b.werkstoff
        if w.verhalten != "hyperelastisch":
            continue
        sel = np.nonzero(netz.tet_teil == t)[0]
        if not len(sel):
            continue
        lam, J = hauptstreckungen(netz.knoten, netz.tets[sel], u)
        mitte = netz.knoten[netz.tets[sel]].mean(axis=1)
        p = {k: v for k, v in (w.hyper_parameter or {}).items() if not str(k).startswith("D")}
        try:
            lo, hi = stabiler_bereich(w.hyper_modell, p)
        except (KeyError, ValueError, TypeError):
            lo, hi = STAB_BEREICH
        aus = (lam[:, 0] < lo) | (lam[:, 2] > hi)
        if np.any(aus):
            i = int(np.argmax(np.maximum(lo / np.maximum(lam[:, 0], 1e-12), lam[:, 2] / hi) * aus))
            out.append(f"„{b.name}“: Streckung λ = {lam[i, 0]:.3g} … {lam[i, 2]:.3g} bei {_ort(mitte[i])} – außerhalb des "
                       f"stabilen Bereichs der Werkstoffparameter (Drucker, λ = {lo:.3g} … {hi:.3g}; {int(aus.sum())} "
                       "Elemente). Dort ist das Ergebnis nicht durch die Werkstoffdaten gedeckt; Parameter mit Versuchen "
                       "bis zu dieser Dehnung anpassen oder ein stabiles Modell wählen (Werkstoffverhalten → Stabilität).")
        verz = lam[:, 2] / np.maximum(lam[:, 0], 1e-12)
        schlecht = (verz > GRENZE_VERZERRUNG) | (J <= GRENZE_J)
        if np.any(schlecht):
            i = int(np.argmax(np.where(J <= GRENZE_J, np.inf, verz)))
            out.append(f"„{b.name}“: {int(schlecht.sum())} Elemente stark verzerrt (Streckungsverhältnis bis "
                       f"{min(verz[i], 1e9):.3g}, Volumenverhältnis {J[i]:.3g}) bei {_ort(mitte[i])} – dort ist das Netz zu "
                       "grob für die Verformung (zu steif, Spannungen ungenau). Netz an dieser Stelle feiner oder Kanten "
                       "verrunden.")
    return out
