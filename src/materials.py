"""
Werkstoffbibliothek: mitgelieferte Werkstoffe aus `src/data/werkstoffe.json` plus eigene Werkstoffe im
Benutzerordner (`werkstoffe_eigene.json`). Eigene Einträge überschreiben mitgelieferte gleichen Namens nicht, sondern
erscheinen in der Kategorie „Eigene“ (oder der gewählten Kategorie, wenn sie schon existiert).

Werkstoff-Dict: E [MPa], nu, rho [g/cm³], optional Re (Streckgrenze/Rp0,2 [MPa]), optional Rm (Zugfestigkeit [MPa]) und
`sprod` (spröde: keine Streckgrenze; Festigkeit = Rm, Hypothese = größte Hauptspannung statt Von-Mises), optional
`alpha` (linearer Wärmeausdehnungskoeffizient [1/K], Wärmedehnung W1, Doku 47; in der mitgelieferten Datei mit Quelle
`alpha_quelle`, die hier nicht übernommen wird), optional `lam` (Wärmeleitfähigkeit λ [W/(m·K)]) und `c` (spezifische
Wärmekapazität [J/(kg·K)]) für die Temperaturanalyse (Doku 60, Paket TM1; in der mitgelieferten Datei mit Quelle `lam_quelle`),
optional `t_max` (Werkstoffgrenze [°C]: bis hierher gelten die Kennwerte bzw. bei Kunststoffen die Dauergebrauchstemperatur;
Hinweis im Ergebnis, wenn die berechnete Temperatur sie überschreitet, Doku 60 § 4.7, Paket TM6; Quelle `t_max_quelle`).

Nichtlineares Verhalten (WD1, v5.1.0, Doku 52) – nur im Exact-Modus wirksam, der Rapid-Modus rechnet linear mit E:
`verhalten` linear | elastisch_plastisch | hyperelastisch (fehlt = linear, alte Projekte unverändert);
`kennlinie` [[wahre Spannung MPa, plastische Dehnung], …] mit ε_pl = 0 in der ersten Zeile, isotrope Verfestigung;
`hyper_modell` neo_hooke | mooney_rivlin | yeoh | ogden mit `hyper_parameter` (C10, C01, C20, C30, MU1, ALPHA1 …, D1 …);
`temperatur_daten` [{"T": °C, "zustand": "trocken"/"konditioniert", "E", "nu", "kennlinie" oder "sigma_y"/"eps_y",
"quelle"}, …] mit gewähltem `temperatur`/`zustand`; dazu `shore_a`, `quelle`, `hinweis`. Namen wie `praezise.auftrag.Werkstoff`.

Ort der eigenen Datei: Umgebungsvariable FEM_WERKSTOFF_DATEI, sonst %APPDATA%\\TensorV (bzw. ~/.tensorv).
"""
import json
import math
import os

import numpy as np

EIGENE_KATEGORIE = "Eigene"
_MITGELIEFERT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "werkstoffe.json")
_FELDER = ("E", "nu", "rho", "Re", "Rm", "sprod", "alpha", "lam", "c", "t_max")
VERHALTEN = ("linear", "elastisch_plastisch", "hyperelastisch")
VERHALTEN_TEXT = {"linear": "linear-elastisch", "elastisch_plastisch": "elastisch-plastisch (Kennlinie)",
                  "hyperelastisch": "hyperelastisch (Elastomer)"}
HYPER_MODELLE = ("neo_hooke", "mooney_rivlin", "yeoh", "ogden")
# Schlüssel des nichtlinearen Teils (werden unverändert weitergereicht; `nichtlinear_teil`)
NL_FELDER = ("verhalten", "kennlinie", "verfestigung", "hyper_modell", "hyper_parameter", "temperatur_daten",
             "temperatur", "zustand", "shore_a", "quelle", "hinweis")
EPS_PL_ENDE = 0.5            # Kennlinie aus dem Streckpunkt: ideal-plastisch (wahre Spannung konstant) bis ε_pl = 0,5
EPS_OFFSET = 2e-4            # Fließbeginn bei 0,02 % plastischer Dehnung (Proportionalitätsgrenze)


def eigene_datei():
    """Pfad der Datei mit den eigenen Werkstoffen (muss nicht existieren)."""
    p = os.environ.get("FEM_WERKSTOFF_DATEI")
    if p:
        return p
    from src import appdaten
    return os.path.join(appdaten.werkstoffordner(), "werkstoffe_eigene.json")


def _lesen(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f).get("kategorien", {})
    except (OSError, ValueError, AttributeError) as e:
        if os.path.exists(pfad):
            print(f"Werkstoffdatei {pfad} nicht lesbar: {e}")
        return {}


def _bereinigt(werte):
    """Nur bekannte Felder, Zahlen als float, `sprod` als bool; der nichtlineare Teil geprüft (`_nl_bereinigt`)."""
    out = {}
    for k in _FELDER:
        if k in werte and werte[k] not in (None, ""):
            out[k] = bool(werte[k]) if k == "sprod" else float(werte[k])
    out.update(_nl_bereinigt(werte, out.get("E")))
    return out


def _tabelle(k):
    a = np.asarray(k, dtype=float)
    if a.ndim != 2 or a.shape[1] != 2 or len(a) < 1:
        raise ValueError("Kennlinie: Tabelle [[Spannung, plastische Dehnung], …] erwartet.")
    return [[float(x), float(y)] for x, y in a]


def _datensatz_bereinigt(d, E_std=None):
    """Ein Eintrag von `temperatur_daten`; eine fehlende Kennlinie wird aus dem Streckpunkt erzeugt."""
    o = {}
    for k in ("T", "E", "nu", "Re", "sigma_y", "eps_y"):
        if d.get(k) not in (None, ""):
            o[k] = float(d[k])
    for k in ("zustand", "quelle"):
        if d.get(k):
            o[k] = str(d[k])
    o.setdefault("T", 23.0)
    if d.get("kennlinie"):
        o["kennlinie"] = _tabelle(d["kennlinie"])
    elif "sigma_y" in o and "eps_y" in o and (o.get("E") or E_std):
        o["kennlinie"] = kennlinie_aus_streckpunkt(o.get("E") or E_std, o["sigma_y"], o["eps_y"])
    return o


def _nl_bereinigt(werte, E_std=None):
    """Nichtlinearer Teil eines Werkstoff-Dicts (leer, wenn nichts davon angegeben ist)."""
    o = {}
    v = werte.get("verhalten")
    if v not in (None, "", "linear"):
        if v not in VERHALTEN:
            raise ValueError(f"Unbekanntes Werkstoffverhalten „{v}“.")
        o["verhalten"] = v
    if werte.get("temperatur_daten"):
        o["temperatur_daten"] = [_datensatz_bereinigt(d, E_std) for d in werte["temperatur_daten"]]
    if werte.get("kennlinie"):
        o["kennlinie"] = _tabelle(werte["kennlinie"])
    elif o.get("verhalten") == "elastisch_plastisch" and o.get("temperatur_daten"):
        ds = datensatz(o, werte.get("temperatur"), werte.get("zustand"))
        if ds.get("kennlinie"):
            o["kennlinie"] = ds["kennlinie"]
    if werte.get("verfestigung") in ("isotrop", "kinematisch"):
        o["verfestigung"] = werte["verfestigung"]
    if werte.get("hyper_modell"):
        if werte["hyper_modell"] not in HYPER_MODELLE:
            raise ValueError(f"Unbekanntes hyperelastisches Modell „{werte['hyper_modell']}“.")
        o["hyper_modell"] = str(werte["hyper_modell"])
    if werte.get("hyper_parameter"):
        o["hyper_parameter"] = {str(k): float(x) for k, x in dict(werte["hyper_parameter"]).items()}
    for k in ("temperatur", "shore_a"):
        if werte.get(k) not in (None, ""):
            o[k] = float(werte[k])
    for k in ("zustand", "quelle", "hinweis"):
        if werte.get(k):
            o[k] = str(werte[k])
    return o


def nichtlinear_teil(mat):
    """Nur die Schlüssel des nichtlinearen Teils (tiefe Kopie); leer bei linearem Werkstoff ohne Zusatzdaten."""
    return {k: json.loads(json.dumps(v)) for k, v in (mat or {}).items() if k in NL_FELDER}


def verhalten(mat):
    """Werkstoffverhalten; fehlt die Angabe (alte Projekte), gilt „linear“."""
    v = (mat or {}).get("verhalten") or "linear"
    return v if v in VERHALTEN else "linear"


# ------------------------------------------------------------------------------- Kennlinien (WD1, Doku 52 § 2)
def technisch_zu_wahr(eps, sig):
    """Technische Dehnung/Spannung → wahre (logarithmische) Dehnung und wahre Spannung (gültig bis zur Einschnürung,
    Volumenkonstanz): ε_w = ln(1 + ε), σ_w = σ·(1 + ε)."""
    eps = np.asarray(eps, dtype=float)
    sig = np.asarray(sig, dtype=float)
    return np.log1p(eps), sig * (1.0 + eps)


def wahr_zu_technisch(eps_w, sig_w):
    """Umkehrung von `technisch_zu_wahr`: ε = exp(ε_w) − 1, σ = σ_w / exp(ε_w)."""
    eps_w = np.asarray(eps_w, dtype=float)
    sig_w = np.asarray(sig_w, dtype=float)
    return np.expm1(eps_w), sig_w * np.exp(-eps_w)


def kennlinie_aus_technisch(eps, sig, E, ab=None):
    """Technische Kurve (Dehnung, Spannung [MPa], ab 0) → Kennlinie [[σ_w, ε_pl], …] mit ε_pl = ε_w − σ_w/E.
    Fließbeginn: technische Dehnung `ab` (z. B. Re/E) oder, ohne Angabe, wo ε_pl erstmals EPS_OFFSET erreicht; die
    plastischen Dehnungen zählen ab dort (erste Zeile ε_pl = 0). Punkte mit nicht steigender ε_pl entfallen."""
    ew, sw = technisch_zu_wahr(eps, sig)
    epl = ew - sw / float(E)
    if ab is not None:
        i0 = int(np.searchsorted(np.asarray(eps, float), float(ab) - 1e-15))
    else:
        treffer = np.nonzero(epl >= EPS_OFFSET)[0]
        if not len(treffer):
            return []
        i0 = int(treffer[0])
    i0 = min(i0, len(epl) - 1)
    zeilen = [[float(sw[i0]), 0.0]]
    letzt = epl[i0]
    for i in range(i0 + 1, len(epl)):
        if epl[i] > letzt + 1e-12 and sw[i] >= zeilen[-1][0]:
            zeilen.append([float(sw[i]), float(epl[i] - epl[i0])])
            letzt = epl[i]
    return zeilen


def kennlinie_bilinear(E, Re, Rm, A, n=8):
    """Kurzform aus Re, Rm und Bruchdehnung A (technisch, als Anteil, z. B. 0,26): technisch linear von (Re/E, Re)
    bis (A, Rm), in wahre Werte umgerechnet. A enthält die Einschnürung – die Verfestigung wird damit eher
    unterschätzt (die Gleichmaßdehnung Ag wäre genauer)."""
    E, Re, Rm, A = float(E), float(Re), float(Rm), float(A)
    if not (E > 0 and 0 < Re <= Rm and A > Re / E):
        raise ValueError("Bilinear: erwartet E > 0, 0 < Re ≤ Rm und A > Re/E.")
    eps = np.linspace(Re / E, A, n + 1)
    sig = Re + (Rm - Re) * (eps - Re / E) / (A - Re / E)
    return kennlinie_aus_technisch(eps, sig, E, ab=Re / E)


def streckkurve_technisch(E, sigma_y, eps_y, n=40):
    """Technische Kurve bis zum Streckpunkt (Formansatz Doku 52 § 2): σ(ε) = σ_Y·(1 − e^(−kε)) / (1 − e^(−kε_Y)),
    k aus der Anfangssteigung E = σ_Y·k / (1 − e^(−kε_Y)); stetig steigend, geht durch (ε_Y, σ_Y). Braucht
    σ_Y < E·ε_Y (Kurve unter der Hookeschen Geraden)."""
    E, sy, ey = float(E), float(sigma_y), float(eps_y)
    r = sy / (E * ey) if E > 0 and ey > 0 else 0.0
    if not (E > 0 and sy > 0 and ey > 0 and r < 1.0):
        raise ValueError("Streckpunkt: erwartet E > 0, σ_Y > 0, ε_Y > 0 und σ_Y < E·ε_Y.")
    z = 1.0 / r                                          # z/(1 − e^(−z)) = 1/r lösen (Newton, monoton in z)
    for _ in range(80):
        q = -math.expm1(-z)
        f = z / q - 1.0 / r
        df = (q - z * math.exp(-z)) / q ** 2
        z_neu = max(z - f / df, 1e-9)
        fertig = abs(z_neu - z) < 1e-14 * max(1.0, z)
        z = z_neu
        if fertig:
            break
    k = z / ey
    eps = np.concatenate([[0.0], ey * np.geomspace(1e-3, 1.0, n)])
    sig = sy * (-np.expm1(-k * eps)) / (-math.expm1(-z))
    return eps, sig


def kennlinie_aus_streckpunkt(E, sigma_y, eps_y, eps_pl_ende=EPS_PL_ENDE):
    """Kennlinie eines Thermoplasts aus E, Streckspannung σ_Y und Streckdehnung ε_Y (ISO 527): Formansatz bis zum
    Streckpunkt (`streckkurve_technisch`), danach ideal-plastisch (wahre Spannung konstant) bis ε_pl = `eps_pl_ende`.
    Entfestigung und Einschnürung nach dem Streckpunkt bildet die isotrope Kennlinie nicht ab (Doku 52 § 2)."""
    eps, sig = streckkurve_technisch(E, sigma_y, eps_y)
    k = kennlinie_aus_technisch(eps, sig, E)
    if not k:
        raise ValueError("Streckpunkt: keine plastische Dehnung bis ε_Y.")
    if eps_pl_ende > k[-1][1] + 1e-9:
        k.append([k[-1][0], float(eps_pl_ende)])
    return [[round(s, 4), round(e, 7)] for s, e in k]


def kennlinie_pruefen(kennlinie, E=None, technisch=None, toleranz=0.05):
    """Prüft eine Kennlinie; Rückgabe: Liste der Befunde (leer = in Ordnung).
    `kennlinie` [[σ_w, ε_pl], …]: erste Zeile ε_pl = 0, ε_pl streng steigend, σ_w > 0 und nicht fallend (monoton).
    `technisch` (ε, σ) optional, z. B. aus einer CSV: Anfangssteigung der ersten Punkte = E (±`toleranz`)."""
    befunde = []
    if kennlinie is not None and len(kennlinie):
        a = np.asarray(kennlinie, float)
        if a.ndim != 2 or a.shape[1] != 2:
            return ["Kennlinie: zwei Spalten (Spannung, plastische Dehnung) erwartet."]
        if a[0, 1] != 0.0:
            befunde.append("Kennlinie: erste Zeile muss plastische Dehnung 0 haben (Fließbeginn).")
        if np.any(np.diff(a[:, 1]) <= 0):
            befunde.append("Kennlinie: plastische Dehnung muss streng steigen.")
        if np.any(a[:, 0] <= 0):
            befunde.append("Kennlinie: Spannungen müssen positiv sein.")
        if np.any(np.diff(a[:, 0]) < 0):
            befunde.append("Kennlinie: Spannung fällt (Entfestigung) – nicht monoton, im Exact-Modus instabil.")
        if E and a[0, 0] >= float(E):
            befunde.append("Kennlinie: Fließspannung nicht kleiner als E – Einheiten prüfen.")
    elif technisch is None:
        befunde.append("Kennlinie fehlt.")
    if technisch is not None:
        e, s = (np.asarray(x, float) for x in technisch)
        if len(e) < 2 or np.any(np.diff(e) <= 0):
            befunde.append("Versuchskurve: Dehnung muss streng steigen.")
        elif E:
            m = (e > 0) & (e <= e[min(3, len(e) - 1)])          # Anfangssteigung der ersten Punkte (Ursprungsgerade)
            if np.any(m):
                steig = float(np.sum(e[m] * s[m]) / np.sum(e[m] ** 2))
                if abs(steig / float(E) - 1.0) > toleranz:
                    befunde.append(f"Versuchskurve: Anfangssteigung {steig:.4g} MPa weicht von E = {float(E):.4g} MPa "
                                   f"um {100 * (steig / float(E) - 1):+.1f} % ab (zulässig ±{100 * toleranz:g} %).")
    return befunde


def datensatz(mat, T=None, zustand=None):
    """Werte bei Temperatur T [°C] und Zustand (PA: trocken/konditioniert) aus `temperatur_daten`: linear zwischen den
    Nachbartemperaturen (E, ν, Kennlinie auf gemeinsamem ε_pl-Raster); außerhalb des Bereichs der nächste Datensatz
    (`ausserhalb` = True). Ohne T: 23 °C, falls vorhanden, sonst die tiefste Temperatur. Ohne Daten: die Werte des
    Werkstoffs selbst."""
    m = mat or {}
    daten = list(m.get("temperatur_daten") or [])
    if not daten:
        return {"T": T, "zustand": zustand, "E": m.get("E"), "nu": m.get("nu"), "kennlinie": m.get("kennlinie"),
                "quelle": m.get("quelle", ""), "ausserhalb": False}
    zustaende = list(dict.fromkeys(d["zustand"] for d in daten if d.get("zustand")))
    if zustaende:
        zustand = zustand if zustand in zustaende else zustaende[0]
        daten = [d for d in daten if d.get("zustand") == zustand]
    daten.sort(key=lambda d: float(d.get("T", 23.0)))
    Ts = [float(d.get("T", 23.0)) for d in daten]
    if T in (None, ""):
        T = 23.0 if 23.0 in Ts else Ts[0]
    T = float(T)
    ausserhalb = not (Ts[0] - 1e-9 <= T <= Ts[-1] + 1e-9)
    Tk = min(max(T, Ts[0]), Ts[-1])
    j = int(np.searchsorted(Ts, Tk - 1e-9))
    if abs(Ts[j] - Tk) < 1e-9:
        a = b = daten[j]
        w = 0.0
    else:
        a, b = daten[j - 1], daten[j]
        w = (Tk - Ts[j - 1]) / (Ts[j] - Ts[j - 1])

    def mix(k):
        va, vb = a.get(k, m.get(k)), b.get(k, m.get(k))
        return None if va is None or vb is None else (1 - w) * float(va) + w * float(vb)
    out = {"T": T, "zustand": zustand, "E": mix("E"), "nu": mix("nu"), "ausserhalb": ausserhalb,
           "quelle": (a if w < 0.5 else b).get("quelle", "")}
    ka, kb = a.get("kennlinie"), b.get("kennlinie")
    if ka and kb:
        if a is b:
            out["kennlinie"] = [list(z) for z in ka]
        else:
            ka, kb = np.asarray(ka, float), np.asarray(kb, float)
            # E10 (OP2): dieselbe Regel wie der Modus Exact (inp_schreiben.kennlinien_raster) – Vereinigung aller
            # Stützstellen, hinter dem Ende einer Kurve konstant (ideal-plastisch, wie CalculiX); vorher endete der
            # Mischverlauf an der kürzeren Kurve
            raster = np.union1d(ka[:, 1], kb[:, 1])
            s = (1 - w) * np.interp(raster, ka[:, 1], ka[:, 0]) + w * np.interp(raster, kb[:, 1], kb[:, 0])
            out["kennlinie"] = [[float(x), float(y)] for x, y in zip(s, raster)]
    return out


def datensatz_anwenden(mat, T=None, zustand=None):
    """Kopie des Werkstoffs mit E, ν und Kennlinie des Datensatzes bei T/Zustand (`datensatz`) und gemerkter Auswahl."""
    m = json.loads(json.dumps(mat or {}))
    if not m.get("temperatur_daten"):
        return m
    ds = datensatz(m, T, zustand)
    for k in ("E", "nu"):
        if ds.get(k) is not None:
            m[k] = float(ds[k])
    if ds.get("kennlinie"):
        m["kennlinie"] = ds["kennlinie"]
    m["temperatur"] = float(ds["T"])
    if ds.get("zustand"):
        m["zustand"] = ds["zustand"]
    return m


def temperaturen(mat):
    """(sortierte Temperaturen, Zustände) der Datensätze."""
    daten = (mat or {}).get("temperatur_daten") or []
    return (sorted({float(d.get("T", 23.0)) for d in daten}),
            list(dict.fromkeys(d["zustand"] for d in daten if d.get("zustand"))))


def bibliothek():
    """{Kategorie: {Name: Werte}} – mitgeliefert, dann eigene.

    Ein eigener Werkstoff steht immer unter „Eigene“ und zusätzlich in seiner gewählten Kategorie (Feld „kategorie“, WS2);
    alte Einträge ohne Kategorie bleiben nur unter „Eigene“, alte Einträge unter einer anderen Gruppe erscheinen in beiden."""
    db = {}
    for cat, d in _lesen(_MITGELIEFERT).items():
        db[cat] = {n: _bereinigt(v) for n, v in d.items()}
    fest = {n for d in db.values() for n in d}                  # mitgelieferte Namen (nicht überschreibbar)
    for cat, d in _lesen(eigene_datei()).items():
        for n, v in d.items():
            try:
                w = _bereinigt(v)
            except (TypeError, ValueError):
                continue
            if not all(k in w for k in ("E", "nu")) or n in fest:
                continue
            w = {"rho": 7.85, **w, "eigen": True}
            ziele = {EIGENE_KATEGORIE}
            gewaehlt = (v.get("kategorie") if isinstance(v, dict) else None) or (cat if cat != EIGENE_KATEGORIE else None)
            if gewaehlt and str(gewaehlt).strip():
                ziele.add(str(gewaehlt).strip())
            for z in ziele:
                db.setdefault(z, {})[n] = dict(w)
    return db


def kategorien():
    """Gruppen, die beim Speichern eines eigenen Werkstoffs zur Wahl stehen (mitgelieferte Gruppen, ohne „Eigene“)."""
    return [c for c in _lesen(_MITGELIEFERT) if c != EIGENE_KATEGORIE]


STANDARD_NAME = "Baustahl (S235JR)"
_STANDARD_KERN = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}


def standard_werkstoff():
    """Standardwerkstoff des Programms (Baustahl S235JR) mit allen Kennwerten der mitgelieferten Bibliothek – auch
    Wärmedehnzahl α, Wärmeleitfähigkeit λ, Wärmekapazität c und Werkstoffgrenze T_max (TW1, N15: vorher nur E, ν, ρ und Re,
    die Wärmerechnung fand für den Standard kein λ). Ohne lesbare Bibliothek: nur die vier Grundwerte."""
    out = dict(_STANDARD_KERN)
    try:
        for d in _lesen(_MITGELIEFERT).values():
            if STANDARD_NAME in d:
                w = _bereinigt(d[STANDARD_NAME])
                out.update({k: w[k] for k in ("alpha", "lam", "c", "t_max") if k in w})
                break
    except (OSError, ValueError, TypeError):
        pass
    return out


def ist_alter_standard(m):
    """Ist `m` der alte Standardwerkstoff (nur E, ν, ρ, Re des Baustahls, ohne Wärmewerte)? Altprojekte: dann ergänzt das
    Laden die Wärmewerte (`standard_werkstoff`), damit die Wärmerechnung λ findet."""
    return isinstance(m, dict) and {k: m.get(k) for k in m} == _STANDARD_KERN


def waerme_befund(w):
    """Prüfung der Wärmewerte (TM1): 0 < λ < 2000 W/(m·K), 0 < c < 1e5 J/(kg·K); fehlende Werte sind erlaubt (dann gibt es
    keine Wärmerechnung für das Bauteil). Rückgabe: Text oder None."""
    if "t_max" in (w or {}) and not (-273.15 < float(w["t_max"]) < 5000.0):
        return "Ungültiger Wert – Werkstoffgrenze T_max: erwartet eine Temperatur zwischen −273 und 5000 °C (z. B. 100 für PA, 400 für Baustahl)."
    for k, grenze, text in (("lam", 2000.0, "Wärmeleitfähigkeit λ: erwartet 0 < λ < 2000 W/(m·K) (z. B. 54 für Stahl, 0,2 für Kunststoff)"),
                            ("c", 1e5, "Spezifische Wärmekapazität c: erwartet 0 < c < 100000 J/(kg·K) (z. B. 440 für Stahl, 1400 für Kunststoff)")):
        if k in (w or {}) and not (0.0 < float(w[k]) < grenze):
            return "Ungültiger Wert – " + text + "."
    return None


def eigenen_speichern(name, werte, kategorie=None):
    """Eigenen Werkstoff in der Benutzerdatei anlegen oder ersetzen. Mitgelieferte Namen sind nicht überschreibbar.

    `kategorie` (WS2): zusätzliche Gruppe, in der der Werkstoff neben „Eigene“ erscheint; None / „Eigene“ = nur unter „Eigene“."""
    name = str(name).strip()
    if not name:
        raise ValueError("Der Werkstoff braucht einen Namen.")
    if any(name in d for d in _lesen(_MITGELIEFERT).values()):
        raise ValueError(f"„{name}“ ist ein mitgelieferter Werkstoff – bitte anderen Namen wählen.")
    kategorie = str(kategorie or "").strip()
    if kategorie in ("Manuell", "Starrer Körper"):
        raise ValueError(f"„{kategorie}“ ist keine Werkstoffgruppe – bitte eine andere Kategorie wählen.")
    w = _bereinigt(werte)
    if not (w.get("E", 0) > 0 and w.get("rho", 1) > 0 and 0.0 <= w.get("nu", -1) < 0.5):
        raise ValueError("Ungültige Werte: erwartet E > 0, 0 ≤ ν < 0,5, Dichte > 0.")
    if "alpha" in w and not (0.0 <= w["alpha"] < 1e-3):
        raise ValueError("Ungültiger Wärmeausdehnungskoeffizient: erwartet 0 ≤ α < 0,001 1/K (z. B. 1,2e-5 für Stahl).")
    wb = waerme_befund(w)
    if wb:
        raise ValueError(wb)
    if verhalten(w) == "elastisch_plastisch":
        befunde = kennlinie_pruefen(w.get("kennlinie"), w.get("E"))
        if befunde:
            raise ValueError(" ".join(befunde))
    if kategorie and kategorie != EIGENE_KATEGORIE:
        w["kategorie"] = kategorie
    pfad = eigene_datei()
    eig = _lesen(pfad)
    for d in eig.values():                               # gleicher Name nur einmal
        d.pop(name, None)
    eig.setdefault(EIGENE_KATEGORIE, {})[name] = w
    os.makedirs(os.path.dirname(pfad) or ".", exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump({"kategorien": {c: d for c, d in eig.items() if d}}, f, ensure_ascii=False, indent=1)


def eigenen_loeschen(name):
    """True, wenn der Eintrag in der Benutzerdatei stand."""
    pfad = eigene_datei()
    eig = _lesen(pfad)
    gefunden = any(d.pop(name, None) is not None for d in eig.values())
    if gefunden:
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump({"kategorien": {c: d for c, d in eig.items() if d}}, f, ensure_ascii=False, indent=1)
    return gefunden


def ist_sprod(mat):
    return bool((mat or {}).get("sprod"))


def festigkeit(mat):
    """Festigkeitskennwert des Werkstoffs für die Ampel: (Wert [MPa] oder None, spröde, Name des Kennwerts).
    Spröde: Rm (Zugfestigkeit); fehlt Rm (alte Projekte mit gesetztem `sprod` und Re), gilt Re als Festigkeit."""
    m = mat or {}
    if ist_sprod(m):
        w = m.get("Rm") or m.get("Re")
        return (float(w) if w not in (None, "", 0) else None), True, "Rm"
    w = m.get("Re")
    return (float(w) if w not in (None, "", 0) else None), False, "Re"
