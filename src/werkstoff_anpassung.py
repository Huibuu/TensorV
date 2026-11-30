"""
Kurvenanpassung hyperelastischer Werkstoffmodelle an Versuchsdaten (WD1, v5.1.0, Doku 52 § 4) – ohne Qt.

Versuchsarten (inkompressibel, Hauptstreckungen λ1, λ2, λ3 mit λ1·λ2·λ3 = 1, λ = 1 + ε technisch):
  „einachsig“  λ, λ^(−1/2), λ^(−1/2)          (Zug; λ < 1 Druck)
  „zweiachsig“ λ, λ, λ^(−2)                   (gleichmäßig zweiachsiger Zug)
  „eben“       λ, 1, λ^(−1)                   (ebene Scherung, „pure shear“)
Versuchsdaten: technische Dehnung ε und Nennspannung P = Kraft / Ausgangsquerschnitt [MPa]; wahre Spannung σ = λ·P.

Modelle und Parameter (Namen wie im Exact-Modus, `praezise.inp_schreiben.werkstoff_karten`):
  neo_hooke      W = C10 (I1 − 3)
  mooney_rivlin  W = C10 (I1 − 3) + C01 (I2 − 3)
  yeoh           W = C10 (I1 − 3) + C20 (I1 − 3)² + C30 (I1 − 3)³
  ogden (N)      W = Σ 2·MUi/ALPHAi² (λ1^ALPHAi + λ2^ALPHAi + λ3^ALPHAi − 3)
dazu D1 (… D3 bei Yeoh) = 2/K für die Kompressibilität (K Kompressionsmodul; nicht aus den Versuchen angepasst).
Anfangsschubmodul μ0: 2·C10, 2·(C10 + C01), 2·C10, Σ MUi; Anfangs-E = 3·μ0.

Anpassung nach kleinsten Quadraten (relativ gewichtet: jede Spannung zählt mit ihrem Anteil, sonst überwiegen die großen
Dehnungen): die Invariantenmodelle sind linear in den Parametern (ein Ausgleichsproblem); Ogden ist linear in den MUi
bei festen ALPHAi – die ALPHAi werden mit `scipy.optimize.least_squares` über mehrere Startwerte gesucht, die MUi je
Schritt exakt gelöst (Variablenprojektion).

Stabilität (Drucker): die wahre Spannung muss in jeder Versuchsart mit der logarithmischen Dehnung wachsen,
dσ/d(ln λ) > 0, im Zug und im Druck über den geprüften Bereich (Standard λ = 0,2 … 5).
"""
import csv
import io
import itertools

import numpy as np

ARTEN = ("einachsig", "zweiachsig", "eben")
ARTEN_TEXT = {"einachsig": "einachsiger Zug", "zweiachsig": "zweiachsiger Zug", "eben": "ebene Scherung"}
MODELLE = ("neo_hooke", "mooney_rivlin", "yeoh", "ogden")
MODELLE_TEXT = {"neo_hooke": "Neo-Hooke", "mooney_rivlin": "Mooney-Rivlin (2 Parameter)", "yeoh": "Yeoh (3 Parameter)",
                "ogden": "Ogden (N Terme)"}
K_STANDARD = 2000.0          # MPa, Kompressionsmodul gefüllter Gummimischungen (Doku 52 § 3)
STAB_BEREICH = (0.2, 5.0)    # λ-Bereich der Drucker-Prüfung


def e_aus_shore_a(S):
    """E-Modul [MPa] aus der Shore-A-Härte S nach Gent (1958): E = 0,0981·(56 + 7,62336·S)/(0,137505·(254 − 2,54·S))."""
    S = float(S)
    if not (0.0 < S < 100.0):
        raise ValueError("Shore A: 0 < S < 100 erwartet.")
    return 0.0981 * (56.0 + 7.62336 * S) / (0.137505 * (254.0 - 2.54 * S))


def parameter_namen(modell, n=1):
    """Namen der Formparameter (ohne D)."""
    if modell == "neo_hooke":
        return ["C10"]
    if modell == "mooney_rivlin":
        return ["C10", "C01"]
    if modell == "yeoh":
        return ["C10", "C20", "C30"]
    if modell == "ogden":
        return [f"{k}{i}" for i in range(1, int(n) + 1) for k in ("MU", "ALPHA")]
    raise ValueError(f"Unbekanntes Modell „{modell}“.")


def d_namen(modell, n=1):
    return ["D1", "D2", "D3"] if modell == "yeoh" else [f"D{i}" for i in range(1, (int(n) if modell == "ogden" else 1) + 1)]


def ogden_n(p):
    """Zahl der Ogden-Terme in einem Parametersatz."""
    return sum(1 for k in p if k.startswith("MU"))


def anfangs_schubmodul(modell, p):
    """μ0 [MPa] (kleine Verformungen); E0 = 3·μ0."""
    if modell in ("neo_hooke", "yeoh"):
        return 2.0 * p["C10"]
    if modell == "mooney_rivlin":
        return 2.0 * (p["C10"] + p["C01"])
    if modell == "ogden":
        return sum(p[f"MU{i}"] for i in range(1, ogden_n(p) + 1))
    raise ValueError(f"Unbekanntes Modell „{modell}“.")


def kompressibilitaet(modell, K=K_STANDARD, n=1):
    """D-Parameter aus dem Kompressionsmodul K: D1 = 2/K, weitere D = 0."""
    namen = d_namen(modell, n)
    return {k: (2.0 / float(K) if i == 0 else 0.0) for i, k in enumerate(namen)}


def _lam(eps):
    lam = 1.0 + np.asarray(eps, dtype=float)
    if np.any(lam <= 0):
        raise ValueError("Dehnung ≤ −100 % ist nicht möglich.")
    return lam


def _streckungen(art, lam):
    if art == "einachsig":
        return lam, lam ** -0.5, lam ** -0.5
    if art == "zweiachsig":
        return lam, lam, lam ** -2.0
    if art == "eben":
        return lam, np.ones_like(lam), 1.0 / lam
    raise ValueError(f"Unbekannte Versuchsart „{art}“.")


def _invarianten_spalten(modell, art, lam):
    """Nennspannung P = Σ c_j · Spalte_j (Invariantenmodelle, linear in den Parametern).
    P = 2·g(λ)·(∂W/∂I1 + h(λ)·∂W/∂I2) mit g, h je Versuchsart."""
    l1, l2, l3 = _streckungen(art, lam)
    I1 = l1 ** 2 + l2 ** 2 + l3 ** 2
    if art == "einachsig":
        g, h = lam - lam ** -2, 1.0 / lam
    elif art == "zweiachsig":
        g, h = lam - lam ** -5, lam ** 2
    else:
        g, h = lam - lam ** -3, np.ones_like(lam)
    if modell == "neo_hooke":
        return np.column_stack([2 * g])
    if modell == "mooney_rivlin":
        return np.column_stack([2 * g, 2 * g * h])
    if modell == "yeoh":
        x = I1 - 3.0
        return np.column_stack([2 * g, 2 * g * 2 * x, 2 * g * 3 * x ** 2])
    raise ValueError(f"Modell „{modell}“ ist nicht linear in den Parametern.")


def _ogden_spalten(alphas, art, lam):
    """P = Σ MUi · Spalte_i bei festen ALPHAi: (2/α)(λ^(α−1) − λ3^α/λ … ) je Versuchsart."""
    sp = []
    for a in alphas:
        if art == "einachsig":
            sp.append(2.0 / a * (lam ** (a - 1) - lam ** (-a / 2 - 1)))
        elif art == "zweiachsig":
            sp.append(2.0 / a * (lam ** (a - 1) - lam ** (-2 * a - 1)))
        else:
            sp.append(2.0 / a * (lam ** (a - 1) - lam ** (-a - 1)))
    return np.column_stack(sp)


def nennspannung(modell, p, art, eps):
    """Analytische Nennspannung P [MPa] (inkompressibel) bei technischer Dehnung ε."""
    lam = _lam(eps)
    if modell == "ogden":
        n = ogden_n(p)
        return _ogden_spalten([p[f"ALPHA{i}"] for i in range(1, n + 1)], art, lam) @ \
            np.array([p[f"MU{i}"] for i in range(1, n + 1)])
    return _invarianten_spalten(modell, art, lam) @ np.array([p[k] for k in parameter_namen(modell)])


def wahre_spannung(modell, p, art, eps):
    """Wahre Spannung σ1 = λ·P (Richtung 1)."""
    return (1.0 + np.asarray(eps, float)) * nennspannung(modell, p, art, eps)


# Art der eingelesenen Werte – vom Benutzer gewählt (keine Erkennung: Kopfzeilen fehlen meist, und der Kurvenverlauf
# verrät die Art nicht sicher). Standard technisch: so gibt die Prüfmaschine aus (Kraft/Ausgangsquerschnitt).
KURVEN_ARTEN = ("technisch", "wahr")


def in_technisch(eps, sig, art):
    """Kurve in technische Werte (ε, σ bzw. Nennspannung P): wahre Werte über ε = e^(ε_w) − 1, σ = σ_w·e^(−ε_w)
    (Volumenkonstanz; bei Elastomeren exakt, P = σ/λ)."""
    eps, sig = np.asarray(eps, float), np.asarray(sig, float)
    if art == "wahr":
        return np.expm1(eps), sig * np.exp(-eps)
    return eps, sig


def kurve_lesen(pfad_oder_text, art="technisch"):
    """CSV lesen und in technische Werte bringen. `art` (vom Benutzer gewählt): technisch | wahr.
    Rückgabe {"eps", "sig" (technisch), "art", "eps_roh", "sig_roh"}."""
    if art not in KURVEN_ARTEN:
        raise ValueError(f"Unbekannte Kurvenart „{art}“ (technisch oder wahr).")
    eps, sig = csv_lesen(pfad_oder_text)
    e_t, s_t = in_technisch(eps, sig, art)
    return {"eps": e_t, "sig": s_t, "art": art, "eps_roh": eps, "sig_roh": sig}


def csv_lesen(pfad_oder_text):
    """Versuchsdaten aus CSV: zwei Spalten Dehnung, Spannung [MPa]; Trenner ; , Tab oder Leerzeichen,
    Dezimalkomma erlaubt, Kopfzeilen werden übersprungen. Steht in der Kopfzeile der Dehnung „%“, wird durch 100
    geteilt. Rückgabe (ε, σ) unverändert in der Art der Datei (technisch oder wahr, siehe `kurve_lesen`), nach ε
    sortiert, ohne doppelte Punkte."""
    if isinstance(pfad_oder_text, str) and "\n" not in pfad_oder_text:
        with open(pfad_oder_text, encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
    else:
        text = str(pfad_oder_text)
    probe = "\n".join(text.splitlines()[:10])
    trenner = ";" if ";" in probe else ("\t" if "\t" in probe else None)
    prozent = False
    werte = []
    for zeile in text.splitlines():
        z = zeile.strip()
        if not z or z.startswith("#"):
            continue
        if trenner:
            teile = next(csv.reader(io.StringIO(z), delimiter=trenner))
        elif z.count(",") == 1 and " " not in z:
            teile = z.split(",")
        else:
            teile = z.replace(",", " ").split()
        teile = [t.strip() for t in teile if t.strip()]
        if len(teile) < 2:
            continue
        try:
            e = float(teile[0].replace(",", ".")) if trenner else float(teile[0])
            s = float(teile[1].replace(",", ".")) if trenner else float(teile[1])
        except ValueError:
            if not werte and "%" in teile[0]:
                prozent = True
            continue
        werte.append((e, s))
    if len(werte) < 2:
        raise ValueError("CSV: mindestens zwei Zeilen mit Dehnung und Spannung nötig.")
    a = np.array(sorted(set(werte)), dtype=float)
    if prozent:
        a[:, 0] /= 100.0
    return a[:, 0], a[:, 1]


def _daten(versuche):
    """{Art: (ε, P)} → Liste (Art, λ, P) ohne Punkte bei ε = 0."""
    out = []
    for art, (eps, P) in versuche.items():
        if art not in ARTEN:
            raise ValueError(f"Unbekannte Versuchsart „{art}“.")
        eps, P = np.asarray(eps, float), np.asarray(P, float)
        m = np.abs(eps) > 1e-12
        if np.count_nonzero(m):
            out.append((art, 1.0 + eps[m], P[m]))
    if not out:
        raise ValueError("Keine Versuchsdaten.")
    return out


def _gewichte(P, relativ):
    if not relativ:
        return np.ones_like(P)
    skala = np.maximum(np.abs(P), 1e-3 * max(float(np.max(np.abs(P))), 1e-12))
    return 1.0 / skala


def _linear_loesen(spalten_je_art, daten, relativ):
    A = np.vstack([sp * _gewichte(P, relativ)[:, None] for sp, (_, _, P) in zip(spalten_je_art, daten)])
    b = np.concatenate([P * _gewichte(P, relativ) for _, _, P in daten])
    x, *_ = np.linalg.lstsq(A, b, rcond=None)
    return x, A @ x - b


def anpassen(modell, versuche, n=1, K=K_STANDARD, relativ=True, alpha_start=None):
    """Parameter des Modells an Versuchsdaten {Art: (ε technisch, P Nennspannung)} nach kleinsten Quadraten.
    Rückgabe: {"modell", "parameter" (inkl. D aus K), "guete" {Art: {"r2", "abw_mittel_proz", "abw_max_proz"}},
    "stabilitaet" (`drucker_pruefen`), "mu0", "E0"}."""
    daten = _daten(versuche)
    if modell in ("neo_hooke", "mooney_rivlin", "yeoh"):
        sp = [_invarianten_spalten(modell, art, lam) for art, lam, _ in daten]
        x, _ = _linear_loesen(sp, daten, relativ)
        p = dict(zip(parameter_namen(modell), map(float, x)))
    elif modell == "ogden":
        from scipy.optimize import least_squares
        n = int(n)

        def mus(alphas):
            if np.any(np.abs(alphas) < 1e-3):
                return None, np.full(sum(len(P) for *_, P in daten), 1e6)
            sp = [_ogden_spalten(alphas, art, lam) for art, lam, _ in daten]
            return _linear_loesen(sp, daten, relativ)
        kandidaten = [-6.0, -4.0, -2.0, -1.0, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0]
        starts = [list(alpha_start)] if alpha_start is not None else []
        starts += [list(c) for c in itertools.combinations(kandidaten, n)]
        bestes = None
        for st in starts:
            try:
                r = least_squares(lambda a: mus(a)[1], np.array(st, float), method="lm", xtol=1e-14, ftol=1e-14,
                                  gtol=1e-14, max_nfev=400 * n)
            except (ValueError, np.linalg.LinAlgError):
                continue
            kosten = float(np.sum(r.fun ** 2))
            if np.all(np.isfinite(r.x)) and (bestes is None or kosten < bestes[0]):
                bestes = (kosten, r.x)
        if bestes is None:
            raise ValueError("Ogden-Anpassung fand keine Lösung.")
        alphas = bestes[1]
        mu, _ = mus(alphas)
        p = {}
        for i, (m_, a_) in enumerate(sorted(zip(mu, alphas), key=lambda t: t[1]), start=1):
            p[f"MU{i}"], p[f"ALPHA{i}"] = float(m_), float(a_)
    else:
        raise ValueError(f"Unbekanntes Modell „{modell}“.")
    p.update(kompressibilitaet(modell, K, n))
    return {"modell": modell, "parameter": p, "guete": guete(modell, p, versuche),
            "stabilitaet": drucker_pruefen(modell, p), "mu0": anfangs_schubmodul(modell, p),
            "E0": 3.0 * anfangs_schubmodul(modell, p)}


def guete(modell, p, versuche):
    """Güte je Versuchsart: Bestimmtheitsmaß R² und mittlere/größte relative Abweichung der Nennspannung [%]."""
    out = {}
    for art, (eps, P) in versuche.items():
        eps, P = np.asarray(eps, float), np.asarray(P, float)
        m = np.abs(eps) > 1e-12
        if not np.any(m):
            continue
        Pm = nennspannung(modell, p, art, eps[m])
        res = Pm - P[m]
        ss = float(np.sum((P[m] - P[m].mean()) ** 2))
        rel = np.abs(res) / np.maximum(np.abs(P[m]), 1e-12)
        out[art] = {"r2": 1.0 - float(np.sum(res ** 2)) / ss if ss > 0 else float("nan"),
                    "abw_mittel_proz": 100.0 * float(np.mean(rel)), "abw_max_proz": 100.0 * float(np.max(rel))}
    return out


def drucker_pruefen(modell, p, bereich=STAB_BEREICH, n_punkte=400):
    """Drucker-Stabilität: dσ/d(ln λ) > 0 in allen drei Versuchsarten über λ ∈ `bereich` (Zug und Druck).
    Rückgabe {"stabil": bool, "instabil": {Art: [(λ_von, λ_bis), …]}, "bereich": bereich}."""
    lam = np.geomspace(bereich[0], bereich[1], n_punkte)
    lam = np.union1d(lam, [1.0])
    instabil = {}
    for art in ARTEN:
        s = wahre_spannung(modell, p, art, lam - 1.0)
        ds = np.diff(s) / np.diff(np.log(lam))
        schlecht = ~(ds > 0) | ~np.isfinite(ds)
        if np.any(schlecht):
            stellen = []
            i = 0
            while i < len(schlecht):
                if schlecht[i]:
                    j = i
                    while j + 1 < len(schlecht) and schlecht[j + 1]:
                        j += 1
                    stellen.append((float(lam[i]), float(lam[j + 1])))
                    i = j + 1
                else:
                    i += 1
            instabil[art] = stellen
    return {"stabil": not instabil, "instabil": instabil, "bereich": tuple(bereich)}


def stabilitaet_text(st):
    """Kurztext der Drucker-Prüfung für den Dialog."""
    if st["stabil"]:
        return (f"Stabil (Drucker) für λ = {st['bereich'][0]:g} … {st['bereich'][1]:g} in allen drei Versuchsarten.")
    teile = []
    for art, stellen in st["instabil"].items():
        teile.append(f"{ARTEN_TEXT[art]}: λ " + ", ".join(f"{a:.3g}–{b:.3g}" for a, b in stellen))
    return "Instabil (Drucker): " + "; ".join(teile)


def synthetisch(modell, p, art, eps_max=1.0, n=20, eps_min=None):
    """Synthetische Versuchsdaten (ε, P) aus dem Modell – für Prüfungen."""
    eps = np.linspace(eps_min if eps_min is not None else eps_max / n, eps_max, n)
    return eps, nennspannung(modell, p, art, eps)
