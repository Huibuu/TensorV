"""Wärmebilanz einer Wärmerechnung (TM2, Doku 60 § 4.6): Wärmestrom je Fläche in W, Summe zugeführt/abgeführt, Abweichung.

Vorzeichen: positiv = in das Bauteil hinein (zugeführt), negativ = abgeführt.
* Temperaturfläche: Reaktions-Wärmestrom der festgehaltenen Knoten (CalculiX *NODE PRINT RFL, TOTALS=ONLY) – das ist die
  Wärme, die über die Fläche hinein- bzw. hinausgeht.
* Konvektion: −∫ h·(T − T∞) dA über die Fläche (Tri6, 6-Punkt-Gauß, quadratische Temperatur wie im Element).
* Heizleistung / Wärmestromdichte: q·A (aufgebracht).

Stationär gilt Σ = 0. Die Abweichung |Σ| / max(zugeführt, abgeführt) zeigt, wie gut das Netz die Wärme erhält; ab
WARN_PROZENT eine Warnung. Rapid (TR1) nutzt dieselbe Darstellung (`zeilen`, `warnung`).
TM3: `fugen` (optional) – Wärme zwischen Bauteilen je Paar (mittlere Temperatur beider Seiten, Sprung, Wärmestrom A → B);
innerer Strom, zählt nicht zur Summe; Anzeige nach der Abweichung (`fugen_zeilen`).
"""
import numpy as np

from src.zahlformat import formatiere

WARN_PROZENT = 1.0
MW_ZU_W = 1e-3


def konvektion_strom(netz, nummern, T, h, t_u):
    """Wärmestrom (mW, positiv = hinein) einer Konvektionsfläche: −∫h(T − T∞)dA mit der Knotentemperatur T."""
    tri, N, _X, _n, wJ = netz.quadratur(nummern)
    Tg = np.einsum("kj,gj->kg", np.asarray(T, float)[tri], N)
    return -float(h) * float((wJ * (Tg - float(t_u))).sum())


STEFAN_BOLTZMANN = 5.670e-11                  # mW/(mm²·K⁴)
NULLPUNKT = -273.15                           # °C


def strahlung_strom(netz, nummern, T, eps, t_u):
    """TM6: Wärmestrom (mW, positiv = hinein) einer Strahlungsfläche an die Umgebung: −ε·σ·∫(T_K⁴ − T∞_K⁴)dA mit der
    Knotentemperatur T (°C, quadratisch wie im Element)."""
    tri, N, _X, _n, wJ = netz.quadratur(nummern)
    Tg = np.einsum("kj,gj->kg", np.asarray(T, float)[tri], N)
    return -float(eps) * STEFAN_BOLTZMANN * float((wJ * ((Tg - NULLPUNKT) ** 4 - (float(t_u) - NULLPUNKT) ** 4)).sum())


def strahlung_leitwert(T, t_u, eps):
    """TM6: linearisierter Strahlungs-Leitwert h_r = ε·σ·(T² + T∞²)·(T + T∞) in mW/(mm²·K) aus Temperaturen in °C
    (Kelvin intern), so dass q = h_r·(T − T∞) = ε·σ·(T⁴ − T∞⁴) gilt."""
    tk, uk = np.asarray(T, float) - NULLPUNKT, float(t_u) - NULLPUNKT
    return float(eps) * STEFAN_BOLTZMANN * (tk ** 2 + uk ** 2) * (tk + uk)


def grenz_pruefung(teile, T, koordinaten):
    """TM6: Werkstoffgrenze. teile: [(Bauteilname, T_max oder None, Werkstoffname, Knotenindizes des Bauteils)]; T: Temperatur
    je Knoten (°C); koordinaten: (n, 3). WR1: je Bauteil optional ein 5. Eintrag (Werte, Orte (m, 3)) zusätzlicher Prüfpunkte
    (Rapid: Punkte der CAD-Flächen). Rückgabe je Bauteil mit Überschreitung: dict(bauteil, werkstoff, t_max_zul, t_max,
    ort (x, y, z), knoten (−1 = Flächenpunkt), anteil_prozent = Anteil der Prüfpunkte über der Grenze)."""
    T = np.asarray(T, float)
    X = np.asarray(koordinaten, float)
    out = []
    for eintrag in teile:
        name, grenze, wname, knoten = eintrag[:4]
        # WR1: optional 5. Eintrag (Werte, Orte) zusätzlicher Prüfpunkte – Rapid: Punkte der CAD-Flächen
        zw, zx = (np.asarray(eintrag[4][0], float), np.asarray(eintrag[4][1], float).reshape(-1, 3)) if len(eintrag) > 4 \
            else (np.zeros(0), np.zeros((0, 3)))
        if grenze is None:
            continue
        k = np.asarray(knoten, np.int64)
        if not len(k) and not len(zw):
            continue
        t = np.concatenate([T[k], zw])
        orte = np.concatenate([X[k], zx]) if len(zw) else X[k]
        if not np.isfinite(t).any():
            continue
        i = int(np.nanargmax(t))
        if t[i] > float(grenze) + 1e-9:
            out.append(dict(bauteil=name, werkstoff=wname, t_max_zul=float(grenze), t_max=float(t[i]),
                            ort=[float(c) for c in orte[i]], knoten=int(k[i]) if i < len(k) else -1,
                            anteil_prozent=100.0 * float(np.mean(t[np.isfinite(t)] > float(grenze) + 1e-9))))
    return out


def grenz_text(g, ort=None, mit_ort=True):
    """Hinweistext zu einer Überschreitung der Werkstoffgrenze (Ort in Anzeigekoordinaten `ort` oder der gespeicherte;
    mit_ort=False: ohne Koordinaten, wenn der Rechenkern sie nicht im Modellsystem kennt – Rapid, Rahmen des Gitters)."""
    o = ort if ort is not None else g["ort"]
    de = lambda x: f"{x:.1f}".replace(".", ",")      # noqa: E731
    wo = f" bei x = {o[0]:.1f}, y = {o[1]:.1f}, z = {o[2]:.1f} mm" if mit_ort else f" (Ort: am Bauteil „{g['bauteil']}“, heißeste Stelle im Temperaturbild – Fähnchen „Max“; Zahlen unter „Wärmebilanz“ im Ergebnisbaum)"
    wk = f" ({g['werkstoff']})" if g.get("werkstoff") else ""
    return (f"Werkstoffgrenze überschritten: „{g['bauteil']}“{wk} erreicht {de(g['t_max'])} °C{wo} "
            f"– zulässig sind {de(g['t_max_zul'])} °C "
            f"({de(g['anteil_prozent'])} % der Prüfpunkte im Bauteil liegen darüber). Dort gelten die Kennwerte des Werkstoffs nicht mehr "
            "(Festigkeit und E-Modul sinken, Kunststoffe erweichen). Abhilfe: mehr Kühlung (Konvektion, Kühlkörper), weniger "
            "Wärmeleistung oder einen wärmefesteren Werkstoff wählen.")


LAM_SCHLECHT = 1.0          # WG1: W/(m·K) = mW/(mm·K) – darunter gilt ein Werkstoff als schlecht wärmeleitend (Kunststoff)
SPANNE_AUFFAELLIG = 10.0    # WG1: K – Temperaturunterschied im Bauteil mit Quelle, ab dem der Hinweis erscheint


def quellen_hinweise(teile):
    """WG1 (Anwender: Kühlkörper „Farbe nur am Rand der Platine, Kühlkörper einfarbig“): Wärmequelle in einem schlecht
    leitenden Bauteil. teile: [(Bauteilname, λ in W/(m·K), Leistung W, T_min, T_max im Bauteil °C)]. Rückgabe: Hinweistexte.
    Das Ergebnis ist richtig – fast der ganze Temperaturunterschied liegt im schlecht leitenden Bauteil, Metallteile daneben
    sind nahezu gleich warm; der Hinweis erklärt das Bild und nennt, wann das Modell nicht zur Wirklichkeit passt."""
    out = []
    de = lambda x, f=".1f": format(x, f).replace(".", ",")      # noqa: E731
    for name, lam, watt, t_min, t_max in teile:
        if lam is None or watt is None or not (np.isfinite(t_min) and np.isfinite(t_max)):
            continue
        if float(lam) >= LAM_SCHLECHT or abs(float(watt)) <= 0.0 or (t_max - t_min) < SPANNE_AUFFAELLIG:
            continue
        out.append(f"Wärmequelle in schlecht leitendem Bauteil: „{name}“ (λ = {de(float(lam), 'g')} W/(m·K)) erzeugt "
                   f"{de(float(watt), 'g')} W, die Temperatur steigt darin von {de(t_min)} auf {de(t_max)} °C "
                   f"({de(t_max - t_min)} K). Das ist richtig gerechnet: fast der ganze Temperaturunterschied liegt in diesem "
                   "Bauteil, Metallteile daneben sind nahezu gleich warm (in der Farbskala einfarbig). Entsteht die Wärme in "
                   "Wirklichkeit nur in einem kleinen Baustein oder leitet das Bauteil besser (z. B. Platine mit Kupferlagen), "
                   "den Baustein als eigenes Bauteil mit der Wärmequelle anlegen bzw. λ anpassen.")
    return out


def grenz_zeilen(b, ort_wandeln=None):
    """Zeilen für Ergebnisbaum und Bericht zur Werkstoffgrenze: [(Text, Wert-Text)]. `ort_wandeln`: Funktion (x, y, z) im
    Rahmen → Modellsystem (Rapid), None = Koordinaten sind schon im Modellsystem."""
    out = []
    for g in b.get("grenzen", []) or []:
        o = ort_wandeln(g["ort"]) if (ort_wandeln is not None and g.get("rahmen")) else g["ort"]
        wk = f"{g['werkstoff']}, " if g.get("werkstoff") else ""
        out.append((f"⚠ Werkstoffgrenze „{g['bauteil']}“ ({wk}zulässig {g['t_max_zul']:.1f} °C)".replace(".", ","),
                    f"bis {g['t_max']:.1f} °C bei x = {o[0]:.1f}, y = {o[1]:.1f}, z = {o[2]:.1f} mm; "
                    f"{g['anteil_prozent']:.1f} % der Knoten darüber".replace(".", ",")))
    return out


def _rfl(summen, nset):
    """Summe RFL (mW) der Knotengruppe aus den .dat-Blöcken (letzter Zeitpunkt)."""
    w = [b for b in summen if b["total"] and b["gruppe"] == nset.upper()]
    return float(w[-1]["werte"][0][0]) if w else float("nan")


def bilanz(flaechen, netz, T, summen):
    """flaechen: WaermeSchreiber.flaechen; T: Knotentemperaturen; summen: frd_lesen.lese_dat_bloecke der Wärmerechnung.
    Rückgabe dict: zeilen [{anzeige, art, flaechen, watt}], zugefuehrt_w, abgefuehrt_w, summe_w, abweichung_prozent."""
    zeilen = []
    for f in flaechen:
        if f["art"] in ("temp_flaeche", TEMP_BAUTEIL):              # WB1: ganzes Bauteil auf Temperatur wie eine Fläche
            q = _rfl(summen, f["nset"]) - float(f.get("korr_mw", 0.0))   # TM6: Wärmequelle an den festgehaltenen Knoten
        elif f["art"] == "konvektion":
            q = konvektion_strom(netz, f["flaechen"], T, f["wert"], f["t_umgebung"])
        elif f["art"] == "strahlung":
            q = strahlung_strom(netz, f["flaechen"], T, f["wert"], f["t_umgebung"])
        else:
            q = float(f["q"]) * float(f["inhalt"])
        z = dict(anzeige=f["anzeige"], art=f["art"], schluessel=f.get("schluessel", ""),
                 flaechen=[int(n) for n in f["flaechen"]], watt=MW_ZU_W * q if np.isfinite(q) else None,
                 inhalt_mm2=float(f["inhalt"]))
        if f.get("teil") is not None:                  # TM6: Wärmequelle im Bauteil (inhalt = Volumen in mm³)
            z["teil"] = int(f["teil"])
        zeilen.append(z)
    return summe(zeilen)


TEMP_BAUTEIL = "temp_bauteil"   # WB1 (N71): Art der Bilanzzeile „Bauteil auf Temperatur gehalten“ (Rapid und Exact)


def halten_anzeige(name, t_c):
    """WB1 (N71): Bilanzzeile des ganzen Bauteils auf fester Temperatur – „Bauteil „A“ auf 50 °C gehalten“."""
    return f"Bauteil „{name}“ auf {format(float(t_c), 'g').replace('.', ',')} °C gehalten"


def flaechen_anzeige(art_text, display, namen):
    """WB1 (N74): Bilanzzeile einer Wärme-Randbedingung auf Flächen mit dem Bauteil, an dem sie liegt – „Konvektion an
    „Kühlkörper“ (h = 10 W/(m²·K), T∞ = 23 °C)“. namen: Bauteilnamen der Flächen (leer = wie bisher nur der Wert)."""
    namen = [n for n in dict.fromkeys(namen or []) if n]
    if not namen:
        return display or art_text
    teile = ", ".join(f"„{n}“" for n in namen)
    return f"{art_text} an {teile}" + (f" ({display})" if display and display != art_text else "")


def summe(zeilen):
    """Bilanz aus den Zeilen [{…, watt}] (W, + = zugeführt; None = nicht bestimmt) – Exact (bilanz) und Rapid
    (physics/waerme.py, TR1) gleich."""
    w = np.array([z["watt"] for z in zeilen if z["watt"] is not None])
    zu, ab = float(w[w > 0].sum()) if len(w) else 0.0, float(-w[w < 0].sum()) if len(w) else 0.0
    summe = zu - ab
    gross = max(zu, ab)
    # WG1: ohne nennenswerte Wärmezufuhr (Quelle 0, alle Temperaturen = Umgebung) bleibt nur Rechenrauschen (~1e-10 W); die
    # Abweichung davon wäre bis 100 % und meldete „Netz feiner“ – vorher so beim Nutzer (Kühlkörper, Quelle 0 W, 13.11.)
    keine = gross < LEISTUNG_RAUSCHEN_W
    abw = 100.0 * abs(summe) / gross if not keine else 0.0
    out = dict(zeilen=zeilen, zugefuehrt_w=zu, abgefuehrt_w=ab, summe_w=summe, abweichung_prozent=abw)
    if keine:
        out["keine_zufuhr"] = True
    return out


LEISTUNG_RAUSCHEN_W = 1e-6     # WG1: darunter (1 µW) gilt die Bilanz als „keine Wärme zugeführt“


def keine_zufuhr_text(b):
    """WG1: Hinweis, wenn keine Wärme zu- oder abgeführt wird (sonst None)."""
    if not b or not b.get("keine_zufuhr"):
        return None
    return ("Keine Wärmezufuhr: weder Wärmequelle noch eine Fläche über oder unter der Umgebungstemperatur – die Temperatur ist "
            "überall gleich der Bezugstemperatur. Abhilfe: Wärmequelle im Bauteil (W), Heizleistung oder Temperatur auf einer "
            "Fläche angeben.")


def warnung(b, lastfall=None):
    """Hinweistext ab WARN_PROZENT Abweichung, sonst None."""
    if not b or b.get("abweichung_prozent", 0.0) < WARN_PROZENT:
        return None
    lf = f" (Lastfall {lastfall})" if lastfall is not None else ""
    return (f"Wärmebilanz{lf}: zugeführt {b['zugefuehrt_w']:.4g} W, abgeführt {b['abgefuehrt_w']:.4g} W – Abweichung "
            f"{b['abweichung_prozent']:.2g} % (ab {WARN_PROZENT:g} % auffällig). Ursache meist ein zu grobes Netz an den "
            "Flächen mit großem Temperaturgefälle. Abhilfe: Netz feiner einstellen und nachrechnen.")


def text_zeilen(b):
    """Zeilen für Ergebnisbaum und Bericht: [(Text, Wert-Text)]."""
    out = []
    for z in b.get("zeilen", []):
        out.append((z["anzeige"], "nicht bestimmt" if z["watt"] is None else f"{z['watt']:+.4g} W".replace(".", ",")))
    out.append(("Summe zugeführt", f"{b['zugefuehrt_w']:.4g} W".replace(".", ",")))
    out.append(("Summe abgeführt", f"{b['abgefuehrt_w']:.4g} W".replace(".", ",")))
    out.append(("Abweichung", f"{b['abweichung_prozent']:.2g} %".replace(".", ",")))
    if b.get("keine_zufuhr"):                                      # WG1
        out.append(("Hinweis", keine_zufuhr_text(b)))
    out += fugen_zeilen(b)
    return out


def _zahl(v, fmt):
    return "–" if v is None or not np.isfinite(v) else formatiere(v, fmt)      # BF4/N158: nie „2e+04“


def fugen_zeilen(b):
    """TM3: je Fuge (Wärme zwischen Bauteilen, innerer Strom – nicht in der Summe): [(Text, Wert-Text)] mit mittlerer
    Temperatur beider Seiten, Sprung ΔT_Fuge und Wärmestrom von A nach B."""
    out = []
    for f in b.get("fugen", []) or []:
        hc = "ideal" if f.get("h_c_w_m2k") is None else f"h_c {_zahl(f['h_c_w_m2k'], '.4g')} W/(m²·K)"
        # WB1 (N77): Richtung und Temperaturen mit den Bauteilnamen (ältere Ergebnisse ohne Namen: A/B wie bisher)
        na, nb = f.get("name_a"), f.get("name_b")
        if na and nb:
            richtung, ta, tb = f"{na} → {nb}", f"T {na}", f"T {nb}"
        else:
            richtung, ta, tb = "A → B", "T_A", "T_B"
        out.append((f"{f['anzeige']} ({hc})",
                    f"{_zahl(f['watt'], '+.4g')} W ({richtung}), {ta} {_zahl(f['t_a'], '.4g')} °C, {tb} {_zahl(f['t_b'], '.4g')} °C, "
                    f"Sprung {_zahl(f['sprung_k'], '.3g')} K"))
    return out
