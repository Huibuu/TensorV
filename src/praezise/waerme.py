"""Wärmerechnung im Modus Exact (TM2, Doku 60 § 2.1, Doku 51 § 13): stationäre Wärmeleitung als eigener ccx-Lauf vor der
Mechanik, gleiches Netz, gleiche Knotennummern.

Eingaben (Typ "thermal", TM1, bc_arten.WAERMEARTEN) stehen im Auftrag unter `auftrag.waerme` (Randbedingung wie die
Mechanik, Werte intern im System mm-N-s-mW: Temperatur °C, h mW/(mm²·K), Wärmestromdichte mW/mm², Heizleistung mW):

* Temperatur auf Fläche   → *BOUNDARY <Knoten der Fläche>, 11, 11, T
* Konvektion (h, T∞)      → *FILM je Elementseite: <Element>, F<s>, T∞, h
* Heizleistung P          → *DFLUX je Elementseite: <Element>, S<s>, P/A (gleichmäßig auf die Fläche)
* Wärmestromdichte q      → *DFLUX je Elementseite: <Element>, S<s>, q
* Werkstoff               → *CONDUCTIVITY λ (W/(m·K) = mW/(mm·K), Zahl bleibt gleich)

* Strahlung (ε, T∞)       → *RADIATE je Elementseite: <Element>, R<s>, T∞, ε; dazu *PHYSICAL CONSTANTS, ABSOLUTE ZERO=-273.15,
                            STEFAN BOLTZMANN=5.670e-11 (TM6; die Rechnung wird nichtlinear, ccx iteriert selbst)
* Wärmequelle im Bauteil  → *DFLUX <Elementgruppe des Bauteils>, BF, P/V (TM6; P in mW, V Volumen des Bauteils im Netz)

Nicht berührte Flächen sind wärmedicht. Lastschritte: das Feld gilt für den letzten Schritt, der Faktor je Schritt skaliert
T − T_Bezug (Temperatur, Umgebungstemperatur) bzw. den Wärmestrom (Doku 60 § 4.4). Die Strahlung macht das Feld nichtlinear
(kein Vielfaches mehr: `ist_linear`).

Wärme zwischen Bauteilen (TM3, Doku 60 § 4.3 und § 7):
* Verbund (gemeinsam vernetzt)                 → ideale Leitung über die gemeinsamen Knoten, keine Karte
* Kontakt mit „überträgt Wärme“, h_c endlich   → *CONTACT PAIR (Fläche zu Fläche, ADJUST = Suchabstand) + *GAP CONDUCTANCE h_c
* Kontakt mit „überträgt Wärme“, h_c leer      → *TIE, POSITION TOLERANCE = Suchabstand (ideal)
* Paar „nur Wärme“ (auftrag.waerme_paare)      → wie Kontakt, nur in der Wärmerechnung
Ohne ADJUST bzw. POSITION TOLERANCE fließt über einen Spalt keine Wärme (TA1, P6). ADJUST verschiebt Knoten nur in diesem
Lauf; die Mechanik behält das Originalnetz. Die Warnung „no conductivity“ von CalculiX ist ohne Wirkung.
Ergebnis je Paar (Fugenauswertung, `waermebilanz["fugen"]`): mittlere Temperatur beider Seiten auf den Flächen, die sich
gegenüberliegen, Sprung ΔT_Fuge und Wärmestrom über die Fuge (∫ q·n dA beider Seiten gemittelt).

Ergebnis (Schlüssel wie computed_results): nodal_temperature (°C), nodal_delta_t (K, gegen die Bezugstemperatur),
nodal_heat_flux und _x/_y/_z (W/m², *EL FILE HFL, von ccx auf die Knoten gemittelt wie die Spannungen),
nodal_temp_gradient (K/mm = |q|/λ) und `waermebilanz` (postprocessing/waermebilanz.py).
"""
import numpy as np

from src.bc_arten import Art, WAERMEARTEN, schritt_faktor
from src.praezise.auftrag import AuftragFehler
from src.praezise import ccx_lauf as CL
from src.praezise import frd_lesen as F
from src.postprocessing.waermebilanz import (TEMP_BAUTEIL, flaechen_anzeige, grenz_pruefung, grenz_text, halten_anzeige,
                                             keine_zufuhr_text, quellen_hinweise)

T_FHG = 11                                    # Freiheitsgrad Temperatur in CalculiX
BEZUG_STANDARD = 23.0                         # °C, wie fenster/waerme.BEZUG_STANDARD und inp_schreiben.T_STANDARD

# Schlüssel der Ergebnisfelder → Anzeigename (stehen in frd_lesen.ANZEIGE)
FELDER = {k: F.ANZEIGE[k] for k in F.WAERME_ANZEIGE}
ART_TEXT = {Art.TEMP_FLAECHE: "Temperatur", Art.KONVEKTION: "Konvektion", Art.WAERMESTROM: "Heizleistung",
            Art.WAERMESTROMDICHTE: "Wärmestromdichte", Art.STRAHLUNG: "Strahlung"}
FLUSS_ZU_W_M2 = 1000.0                        # mW/mm² → W/m²
MW_ZU_W = 1e-3


STEFAN_BOLTZMANN = 5.670e-11                  # mW/(mm²·K⁴), TM6
NULLPUNKT = -273.15                           # °C


def waerme_rb(auftrag):
    """Aktive Wärme-Randbedingungen des Auftrags."""
    return [r for r in (getattr(auftrag, "waerme", None) or []) if r.aktiv]


def quellen(auftrag):
    """TM6: Wärmequellen im Bauteil [(Bauteilindex, Leistung mW)] (ohne 0)."""
    return [(int(p), float(v)) for p, v in (getattr(auftrag, "waerme_quellen", None) or []) if float(v) != 0.0]


def halten(auftrag):
    """WB1 (N71): ganze Bauteile auf fester Temperatur [(Bauteilindex, °C)]."""
    return [(int(p), float(t)) for p, t in (getattr(auftrag, "waerme_halten", None) or [])]


def halten_im_lastfall(auftrag, schritt=None):
    """WB1: wie die Wärmequelle – im letzten Schritt der Wert, davor die Bezugstemperatur: [(Bauteilindex, °C)]."""
    n = len(auftrag.lastschritte)
    k = n if schritt is None else int(schritt)
    tb = bezugstemperatur(auftrag)
    return [(p, t if k == n else tb) for p, t in halten(auftrag)]


def hat_waerme(auftrag):
    return bool(waerme_rb(auftrag)) or bool(quellen(auftrag)) or bool(halten(auftrag))


def hat_strahlung(auftrag):
    """TM6: gibt es eine aktive Strahlungs-Randbedingung (dann ist das Temperaturfeld nichtlinear in den Faktoren)?"""
    return any(Art(r.art) == Art.STRAHLUNG for r in waerme_rb(auftrag))


def quellen_im_lastfall(auftrag, schritt=None):
    """TM6: Wärmequellen im Lastschritt `schritt` (Standard: letzter): [(Bauteilindex, Leistung mW)]. Die Quelle wirkt wie
    eine Wärme-Randbedingung ohne Faktorangabe: im letzten Schritt voll, davor 0; in allen Lastfällen gleich."""
    n = len(auftrag.lastschritte)
    k = n if schritt is None else int(schritt)
    return quellen(auftrag) if k == n else []


def hat_mechanik(auftrag):
    """Gibt es etwas für die Mechanik (Lager, Lasten, Schwerkraft, Temperaturänderung, Schrauben)?"""
    return bool(auftrag.aktive_randbedingungen()) or any(s.aktiv for s in auftrag.schrauben)


def luft_aktiv(auftrag):
    """TW1 (N17): Standard-Konvektion an Luft eingeschaltet? (Standard ja; Auftrag ohne Angabe = Standard.)"""
    l = getattr(auftrag, "waerme_luft", None)
    return True if l is None else bool(l.get("aktiv", True))


def luft_werte(auftrag):
    """(h in mW/(mm²·K), T∞ in °C) der Standard-Luft des Auftrags."""
    from src.waerme_luft import H_STANDARD
    l = getattr(auftrag, "waerme_luft", None) or {}
    t = l.get("t_umgebung")
    return float(l.get("h", H_STANDARD)) * 1e-3, bezugstemperatur(auftrag) if t is None else float(t)


def waerme_kontakte(auftrag):
    """TM3: Paare mit Wärmeübergang außer Verbund – Kontakte mit „überträgt Wärme“ und Paare „nur Wärme“ (Reihenfolge:
    erst Kontakte, dann Paare; der Index ist die Nummer der Fuge in der Eingabedatei)."""
    return ([k for k in auftrag.kontakte if k.art != "bonded" and getattr(k, "waerme", True)]
            + list(getattr(auftrag, "waerme_paare", None) or []))


def inseln(auftrag):
    """Gruppen von Bauteilen, zwischen denen Wärme fließt (Verbund = gemeinsames Netz, TM3: Kontakte mit Wärmeübergang und
    Paare „nur Wärme“). Liste von Mengen."""
    n = len(auftrag.bauteile)
    wurzel = list(range(n))

    def w(i):
        while wurzel[i] != i:
            wurzel[i] = wurzel[wurzel[i]]
            i = wurzel[i]
        return i
    for k in [k for k in auftrag.kontakte if k.art == "bonded"] + waerme_kontakte(auftrag):
        if 0 <= k.bauteil_a < n and 0 <= k.bauteil_b < n:
            wurzel[w(k.bauteil_a)] = w(k.bauteil_b)
    gruppen = {}
    for i in range(n):
        gruppen.setdefault(w(i), set()).add(i)
    return sorted(gruppen.values(), key=min)


def _teil_der_flaechen(auftrag, r):
    teil = {f.nummer: f.bauteil for f in auftrag.flaechen}
    return {teil[n] for n in r.flaechen if n in teil}


def befunde(auftrag, rbs=None):
    """Was der Wärmerechnung fehlt (Texte für den Anwender, leer = in Ordnung). `rbs`: wirksame Wärme-Randbedingungen
    [(Randbedingung, Art, …)] eines Lastfalls oder None (alle aktiven)."""
    out = []
    for b in auftrag.bauteile:
        lam = getattr(b.werkstoff, "lam", None)
        if not lam or lam <= 0:
            out.append(f"Bauteil „{b.name}“: Der Werkstoff „{b.werkstoff.name}“ hat keine Wärmeleitfähigkeit λ. "
                       "Abhilfe: im Werkstoff die Wärmeleitfähigkeit eintragen (z. B. Stahl 54 W/(m·K)) oder einen Werkstoff "
                       "aus der Bibliothek wählen.")
    liste = [r for r in waerme_rb(auftrag)] if rbs is None else [x[0] for x in rbs]
    haltende = [r for r in liste if Art(r.art) in (Art.TEMP_FLAECHE, Art.KONVEKTION, Art.STRAHLUNG)]
    gruppen = inseln(auftrag)
    gehalten = set()
    for r in haltende:
        gehalten |= _teil_der_flaechen(auftrag, r)
    gehalten |= {p for p, _t in halten(auftrag)}                  # WB1: ganzes Bauteil auf fester Temperatur
    offen = [g for g in gruppen if not g & gehalten]
    if luft_aktiv(auftrag):                           # TW1: Standard-Luft hält jede Bauteilgruppe an ihren freien Flächen
        offen = []
    if offen and len(gruppen) == 1:
        out.append("Mindestens eine Fläche braucht eine Temperatur oder Konvektion (oder Strahlung) – sonst ist die Temperatur nicht "
                   "bestimmt (die Wärme kann nirgends hin). Abhilfe: „Temperatur auf Fläche“, „Konvektion“ oder „Strahlung“ "
                   "auf eine Fläche legen.")
    elif offen:
        namen = ", ".join(f"„{auftrag.bauteile[i].name}“" for g in offen for i in sorted(g))
        out.append(f"Mindestens eine Fläche braucht eine Temperatur oder Konvektion (oder Strahlung) – bei {namen} fehlt das, und es "
                   "gibt keine Verbindung mit Wärmeübergang zu einem Bauteil, das eine hat. Abhilfe: dort „Temperatur auf "
                   "Fläche“, „Konvektion“ oder „Strahlung“ auf eine Fläche legen, die Bauteile im Verbund verbinden, beim "
                   "Kontakt „überträgt Wärme“ einschalten oder ein Paar „nur Wärme“ anlegen.")
    n_teile = len(auftrag.bauteile)
    for p, _v in quellen(auftrag):
        if not 0 <= p < n_teile:
            out.append(f"Wärmequelle: Bauteil {p + 1} gibt es nicht (nur {n_teile} Bauteile). Abhilfe: die Wärmequelle am "
                       "Bauteil entfernen oder neu setzen.")
        elif not (getattr(auftrag.bauteile[p].werkstoff, "lam", None) or 0) > 0:
            pass                                          # λ fehlt: schon oben gemeldet (alle Bauteile)
    for k in waerme_kontakte(auftrag):
        if k.h_c is not None and not k.h_c > 0:
            out.append(f"Wärmeübergang Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1}: h_c muss größer als 0 sein "
                       "(leer = ideal).")
    return out


def bezugstemperatur(auftrag):
    v = getattr(auftrag, "bezugstemperatur", None)
    return BEZUG_STANDARD if v is None else float(v)


def faktoren_im_lastfall(auftrag, lastfall, schritt):
    """TM4: Faktoren der wirksamen Wärme-Randbedingungen im Lastschritt `schritt` (gleiche Reihenfolge wie
    `werte_im_lastfall`)."""
    from src.ui.load_case_table import bc_in_case
    n = len(auftrag.lastschritte)
    fak = [schritt_faktor(bc, schritt, n) for bc in
           (bc_in_case(r.als_bc(), lastfall) for r in waerme_rb(auftrag)) if bc is not None]
    if quellen(auftrag) or halten(auftrag):              # TM6: Wärmequelle wirkt im letzten Schritt (Faktor 1), davor 0;
        fak.append(1.0 if int(schritt) == n else 0.0)    # WB1: Bauteil auf fester Temperatur ebenso
    return tuple(fak)


def feld_massstab(fak_k, fak_n, linear=True):
    """TM4: Das Temperaturfeld hängt linear von den Faktoren ab. Rückgabe g mit fak_k = g·fak_n (Feld des Schritts =
    g × Feld am Ende; 0 = kein Feld) oder None, wenn das nicht gilt (eigene Wärmerechnung nötig). TM6: Mit Strahlung ist
    das Feld nichtlinear (`linear=False`): nur gleiche Faktoren (g = 1) geben dasselbe Feld."""
    if not any(fak_k):
        return 0.0
    i = next((j for j, f in enumerate(fak_n) if f != 0.0), None)
    if i is None:
        return None
    g = fak_k[i] / fak_n[i]
    if not all(abs(a - g * b) <= 1e-12 * max(1.0, abs(a)) for a, b in zip(fak_k, fak_n)):
        return None
    return g if linear or abs(g - 1.0) <= 1e-12 else None


def werte_im_lastfall(auftrag, lastfall, schritt=None):
    """Wirksame Wärme-Randbedingungen im Lastfall (Lastfalltabelle, 0 = aus) mit dem Faktor des Lastschritts `schritt`
    (Standard: letzter): [(Randbedingung, Art, Wert intern, T∞ oder None)]. Temperatur und Umgebungstemperatur:
    T_Bezug + f·(T − T_Bezug); Wärmestrom: f·Wert; h bleibt."""
    from src.ui.load_case_table import bc_in_case
    tb = bezugstemperatur(auftrag)
    n = len(auftrag.lastschritte)
    k = n if schritt is None else int(schritt)
    out = []
    for r in waerme_rb(auftrag):
        bc = bc_in_case(r.als_bc(), lastfall)
        if bc is None:
            continue
        f = schritt_faktor(bc, k, n)
        a = Art(r.art)
        v = float(bc.get("value") or 0.0)
        t_u = None
        if a == Art.TEMP_FLAECHE:
            v = tb + f * (v - tb)
        elif a in (Art.KONVEKTION, Art.STRAHLUNG):
            t_u = float(bc.get("t_umgebung", r.optionen.get("t_umgebung", tb)))
            t_u = tb + f * (t_u - tb)
        else:
            v = f * v
            if v == 0.0:
                continue
        out.append((r, a, v, t_u))
    return out


def _z(v):
    from src.praezise.inp_schreiben import _z as z_
    return z_(v)


def _zeilen(ids):
    from src.praezise.inp_schreiben import _zeilen as zl
    return zl(ids)


class WaermeSchreiber:
    """Eingabedatei der Wärmerechnung für einen Lastfall; merkt sich die Flächen für Bilanz und Ergebnis."""

    def __init__(self, auftrag, netz):
        self.a, self.netz = auftrag, netz
        self.loeser = CL.loeser_fuer(auftrag.rechnung.loeser)   # CX1: PaStiX, wenn das Programm ihn hat, sonst SPOOLES
        n = len(netz.knoten)
        # Vorspannschnitt (Schraube, PR6): die getrennten Knoten der Schnittfläche leiten in der Wärmerechnung wieder –
        # die Elemente nehmen die ursprünglichen Knoten, die Kopien bekommen nach der Rechnung deren Temperatur
        self.ersatz = np.arange(n)
        for s in (netz.schnitte or {}).values():
            p = np.asarray(s["paare"], np.int64)
            self.ersatz[p[:, 1]] = p[:, 0]
        self.flaechen = []                                # je Randbedingung: dict für Bilanz und Anzeige
        self.virt_teil = {}                               # TW1: Sammelfläche der Standard-Luft (virtuelle Nummer) → Bauteil
        self.fugen = []                                   # TM3: je Paar mit Wärmeübergang: dict für die Fugenauswertung
        self.hinweise = []

    def _knoten(self, nummern):
        return np.unique(self.ersatz[self.netz.knoten_von(nummern)])

    def schreibe(self, pfad, lastfall=1, schritt=None):
        a, netz = self.a, self.netz
        rbs = werte_im_lastfall(a, lastfall, schritt)
        fehler = befunde(a, rbs)
        if fehler:
            raise AuftragFehler(f"Wärmerechnung, Lastfall {lastfall}: " + " ".join(fehler))
        tb = bezugstemperatur(a)
        tets = self.ersatz[netz.tets]
        z = [f"*HEADING\nWaermerechnung {a.name}, Lastfall {lastfall}".encode("ascii", "replace").decode()]
        z.append("*NODE, NSET=NALL")
        z.append("\n".join(f"{i + 1}, {x:.10g}, {y:.10g}, {w:.10g}" for i, (x, y, w) in enumerate(netz.knoten)))
        for t in range(len(a.bauteile)):
            sel = np.nonzero(netz.tet_teil == t)[0]
            if not len(sel):
                raise AuftragFehler(f"Bauteil „{a.bauteile[t].name}“ hat keine Elemente.")
            z.append(f"*ELEMENT, TYPE=C3D10, ELSET=T{t}")
            z.append("\n".join(", ".join(map(str, [e + 1, *(tets[e] + 1)])) for e in sel))
        for t, b in enumerate(a.bauteile):
            z.append(f"*MATERIAL, NAME=M{t}\n*CONDUCTIVITY\n{_z(float(b.werkstoff.lam))}")
            z.append(f"*SOLID SECTION, ELSET=T{t}, MATERIAL=M{t}")
        z += self._fugen_karten(tb)
        self.flaechen = []
        rand, film, dflux, prints, strahl = [], [], [], [], []
        # TM6: Wärmequelle im Bauteil – Leistung P (mW) gleichmäßig über das Volumen des Bauteils im Netz; `qlast` = Anteil der
        # Quelle je Knoten (∫ N q dV, Tet10: Ecke −V/20, Kantenmitte V/5), nötig für die Bilanz der Temperaturflächen
        qlast = np.zeros(len(netz.knoten))
        quellzeilen = []
        for p, mw in quellen_im_lastfall(a, schritt):
            if not 0 <= p < len(a.bauteile):
                continue
            vol = self._volumen(p)
            if vol <= 0.0:
                raise AuftragFehler(f"Wärmequelle: Bauteil „{a.bauteile[p].name}“ hat kein Volumen im Netz.")
            dflux.append(f"T{p}, BF, {_z(mw / vol)}")
            quellzeilen.append(dict(index=-1, schluessel=f"quelle_{p}", anzeige=f"Wärmequelle „{a.bauteile[p].name}“",
                                    art="quelle", flaechen=[], wert=mw, t_umgebung=None, inhalt=vol, q=mw / vol, teil=p))
            self._quellast(qlast, p, mw / vol)
        for i, (r, art, v, t_u) in enumerate(rbs):
            nummern = list(r.flaechen)
            el, sd = netz.elementseiten(nummern)
            A = float(netz.quadratur(nummern)[4].sum())
            # WB1 (N74): Bilanzzeile nennt das Bauteil der Flächen
            namen = [a.bauteile[t].name for t in sorted(_teil_der_flaechen(a, r)) if 0 <= t < len(a.bauteile)]
            eintrag = dict(index=i, schluessel=r.schluessel, anzeige=flaechen_anzeige(ART_TEXT[art], r.anzeige, namen),
                           art=art.value, flaechen=nummern, wert=v, t_umgebung=t_u, inhalt=A)
            if art == Art.TEMP_FLAECHE:
                name = f"NW{i}"
                eintrag["nset"] = name
                kn = self._knoten(nummern)
                eintrag["korr_mw"] = float(qlast[kn].sum())          # TM6: Quellanteil an den festgehaltenen Knoten
                z.append(f"*NSET, NSET={name}\n{_zeilen(kn + 1)}")
                rand.append(f"{name}, {T_FHG}, {T_FHG}, {_z(v)}")
                prints.append(f"*NODE PRINT, NSET={name}, TOTALS=ONLY\nRFL")
            elif art == Art.KONVEKTION:
                film += [f"{e + 1}, F{s}, {_z(t_u)}, {_z(v)}" for e, s in zip(el, sd)]
            elif art == Art.STRAHLUNG:                    # TM6: v = Emissionsgrad ε
                strahl += [f"{e + 1}, R{s}, {_z(t_u)}, {_z(v)}" for e, s in zip(el, sd)]
            else:
                q = v / A if art == Art.WAERMESTROM else v
                eintrag["q"] = q
                dflux += [f"{e + 1}, S{s}, {_z(q)}" for e, s in zip(el, sd)]
            self.flaechen.append(eintrag)
        # WB1 (N71): ganzes Bauteil auf fester Temperatur – alle Knoten seiner Elemente (ohne die schon von einer Temperaturfläche
        # gehaltenen), RFL = Wärme, die über das Bauteil zu- (+) oder abgeführt wird
        schon = set()
        for e in self.flaechen:
            if e.get("art") == Art.TEMP_FLAECHE.value:
                schon |= set(self._knoten(e["flaechen"]).tolist())
        for p, t_c in halten_im_lastfall(a, schritt):
            if not 0 <= p < len(a.bauteile):
                continue
            kn = np.unique(tets[np.asarray(netz.tet_teil) == p].ravel())
            kn = np.asarray([k for k in kn.tolist() if k not in schon], np.int64)
            if not len(kn):
                continue
            schon |= set(kn.tolist())
            name = f"NB{p}"
            z.append(f"*NSET, NSET={name}\n{_zeilen(kn + 1)}")
            rand.append(f"{name}, {T_FHG}, {T_FHG}, {_z(t_c)}")
            prints.append(f"*NODE PRINT, NSET={name}, TOTALS=ONLY\nRFL")
            self.flaechen.append(dict(index=len(self.flaechen), schluessel=f"halten_{p}",
                                      anzeige=halten_anzeige(a.bauteile[p].name, dict(halten(a)).get(p, t_c)),
                                      art=TEMP_BAUTEIL, flaechen=[], wert=t_c, t_umgebung=None, inhalt=0.0, nset=name,
                                      korr_mw=float(qlast[kn].sum()), teil=p, knoten=kn))
        film += self._luft_zeilen(rbs)
        for qz in quellzeilen:
            qz["index"] = len(self.flaechen)
            self.flaechen.append(qz)
        if strahl:
            z.append(f"*PHYSICAL CONSTANTS, ABSOLUTE ZERO={_z(NULLPUNKT)}, STEFAN BOLTZMANN={_z(STEFAN_BOLTZMANN)}")
        z.append("*INITIAL CONDITIONS, TYPE=TEMPERATURE\nNALL, " + _z(tb))
        z += ["*STEP", f"*HEAT TRANSFER, STEADY STATE, SOLVER={self.loeser}", "1., 1."]
        if rand:
            z.append("*BOUNDARY\n" + "\n".join(rand))
        if film:
            z.append("*FILM\n" + "\n".join(film))
        if strahl:
            z.append("*RADIATE\n" + "\n".join(strahl))
        if dflux:
            z.append("*DFLUX\n" + "\n".join(dflux))
        z += ["*NODE FILE\nNT", "*EL FILE\nHFL"] + prints + ["*END STEP"]
        with open(pfad, "w", encoding="ascii") as f:
            f.write("\n".join(z) + "\n")
        return pfad

    def aufraeumen(self):
        """Virtuelle Sammelflächen der Standard-Luft wieder aus dem Netz nehmen (das Netz wird auch gespeichert/weitergegeben)."""
        from src.waerme_luft import VIRTUELL_AB
        for nr in [k for k in self.netz.flaechen_tri if k >= VIRTUELL_AB]:
            del self.netz.flaechen_tri[nr]
        self.netz._fkey = None

    def _luft_zeilen(self, rbs):
        """TW1 (N17): Standard-Konvektion an Luft auf allen freien Außenflächen (ohne eigene Wärme-Randbedingung, außerhalb
        von Kontakten): je Bauteil eine Sammelfläche (virtuelle Nummer in `netz.flaechen_tri`), *FILM-Zeilen und ein Eintrag in
        `self.flaechen` (Bilanz, Anzeige)."""
        from src.waerme_luft import ANZEIGE, SCHLUESSEL, VIRTUELL_AB, dreiecke_exact
        self.aufraeumen()
        self.virt_teil = {}
        if not luft_aktiv(self.a):
            return []
        belegt = set()
        for r in waerme_rb(self.a):
            belegt |= set(int(n) for n in r.flaechen)
        h, t_u = luft_werte(self.a)
        film = []
        for p, tri in sorted(dreiecke_exact(self.a, self.netz, belegt).items()):
            virt = VIRTUELL_AB + p
            self.netz.flaechen_tri[virt] = tri
            self.netz._fkey = None
            el, sd = self.netz.elementseiten([virt])
            A = float(self.netz.quadratur([virt])[4].sum())
            self.virt_teil[virt] = p
            self.flaechen.append(dict(index=len(self.flaechen), schluessel=f"{SCHLUESSEL}_{p}",
                                      anzeige=f"{ANZEIGE}, {self.a.bauteile[p].name}", art="konvektion", flaechen=[virt],
                                      wert=h, t_umgebung=t_u, inhalt=A, luft=True))
            film += [f"{e + 1}, F{s}, {_z(t_u)}, {_z(h)}" for e, s in zip(el, sd)]
        return film

    def _halten_film_korrektur(self, T):
        """WB1 (N71): Die Reaktion RFL an festgehaltenen Knoten enthält die Wärmeabgabe über *FILM/*RADIATE an diesen Knoten
        nicht (gemessen: Block auf 50 °C im Verbund, Luft an allen Flächen – RFL 0,178 W, Abgabe beider Blöcke 0,363 W). Für ein
        ganz festgehaltenes Bauteil wird dieser Anteil hier aus dem Ergebnis nachgerechnet (∫ N_i·q dA der Konvektions- und
        Strahlungsflächen an den gehaltenen Knoten) und der Bilanzzeile zugeschlagen (`korr_mw` wird um ihn kleiner)."""
        from src.postprocessing.waermebilanz import strahlung_leitwert
        halt = [e for e in self.flaechen if e.get("art") == TEMP_BAUTEIL and e.get("knoten") is not None]
        if not halt:
            return
        T = np.nan_to_num(np.asarray(T, float))
        netz = self.netz
        for e in halt:
            e["korr_mw"] = float(e.get("korr_mw", 0.0)) - float(e.get("film_mw", 0.0))   # bei erneutem Lesen nicht doppelt
            e["film_mw"] = 0.0
        for f in self.flaechen:
            if f.get("art") not in (Art.KONVEKTION.value, Art.STRAHLUNG.value) or not f.get("flaechen"):
                continue
            tri, N, _X, _n, wJ = netz.quadratur(f["flaechen"])
            tri = self.ersatz[tri]
            Tg = np.einsum("kj,gj->kg", T[tri], N)
            t_u = float(f["t_umgebung"])
            if f["art"] == Art.KONVEKTION.value:
                g = float(f["wert"]) * (Tg - t_u)                         # mW/mm², Abgabe
            else:
                g = strahlung_leitwert(Tg, t_u, float(f["wert"])) * (Tg - t_u)
            knoten_last = np.einsum("kg,gj->kj", wJ * g, N)               # ∫ N_j g dA je Dreieck und Knoten
            for e in halt:
                im = np.isin(tri, e["knoten"])
                verlust = float(knoten_last[im].sum())
                e["film_mw"] += verlust
                e["korr_mw"] -= verlust

    def _quellast(self, qlast, p, q):
        """Knotenlast ∫ N·q dV (mW) einer Volumenquelle q (mW/mm³) im Bauteil p in `qlast` addieren (Tet10, gerade Kanten)."""
        netz = self.netz
        t = np.asarray(netz.tets)[np.asarray(netz.tet_teil) == p]
        x = np.asarray(netz.knoten, float)[t[:, :4]]
        v = np.abs(np.einsum("ij,ij->i", x[:, 1] - x[:, 0], np.cross(x[:, 2] - x[:, 0], x[:, 3] - x[:, 0]))) / 6.0
        w = np.array([-1 / 20.0] * 4 + [1 / 5.0] * 6)
        np.add.at(qlast, self.ersatz[t], (q * v)[:, None] * w[None, :])

    def _volumen(self, p):
        """Volumen des Bauteils p im Netz in mm³ (Eckknoten der Tet10, gerade Kanten)."""
        netz = self.netz
        t = np.asarray(netz.tets)[np.asarray(netz.tet_teil) == p][:, :4]
        x = np.asarray(netz.knoten, float)[t]
        return float(np.abs(np.einsum("ij,ij->i", x[:, 1] - x[:, 0], np.cross(x[:, 2] - x[:, 0], x[:, 3] - x[:, 0]))).sum() / 6.0)

    # ------------------------------------------------------------------ Wärme zwischen Bauteilen (TM3)
    def _fugen_karten(self, tb):
        """Karten der Paare mit Wärmeübergang (Kontakte mit „überträgt Wärme“, Paare „nur Wärme“); merkt sich je Paar die
        Flächen und die Dreiecke, die sich gegenüberliegen (Fugenauswertung in `lese`)."""
        import copy
        from src.praezise import kontakt as KT
        a, netz = self.a, self.netz
        wk = waerme_kontakte(a)
        self.fugen = []
        fest = {p for p, _t in halten(a)}               # WB1: gehaltene Bauteile führen jede Kopplung (*TIE)
        verbund = KT.verbund_tie_karten(netz, a, "VW", fest_teile=fest)   # KT2 (K3): Verbund auf gewählten Flächen leitet ideal
        if not wk:
            return verbund
        hilf = copy.copy(a)                              # gleiche Flächensuche wie die Mechanik (kontakt.paare)
        hilf.kontakte = wk
        try:
            paare = KT.paare(netz, hilf)
        except AuftragFehler as e:
            raise AuftragFehler(f"Wärmeübergang zwischen Bauteilen: {e}") from None
        namen = [b.name for b in a.bauteile]
        z = []
        for p in paare:
            k = wk[p.index]
            i = p.index
            name = f"„{namen[k.bauteil_a]}“ ↔ „{namen[k.bauteil_b]}“"
            el, sd = netz.elementseiten(p.flaechen_neben)
            if p.wahl_neben is not None:
                el, sd = el[p.wahl_neben], sd[p.wahl_neben]
            z.append(f"*SURFACE, NAME=WN{i}, TYPE=ELEMENT\n" + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el, sd)))
            el, sd = netz.elementseiten(p.flaechen_haupt)
            if p.wahl_haupt is not None:
                el, sd = el[p.wahl_haupt], sd[p.wahl_haupt]
            z.append(f"*SURFACE, NAME=WH{i}, TYPE=ELEMENT\n" + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el, sd)))
            such = float(p.such)
            if k.h_c is None:                            # ideal: Temperaturen gekoppelt (TA1 P3/P7)
                # WB1: ist die Nebenseite ein gehaltenes Bauteil, die Kopplung umdrehen (gehaltenes Bauteil führt, sonst fehlt
                # der Wärmestrom über die Fuge in seiner Reaktion RFL)
                nt = p.neben_teil
                ht = k.bauteil_b if nt == k.bauteil_a else k.bauteil_a
                paar_ = f"WH{i}, WN{i}" if (nt in fest and ht not in fest) else f"WN{i}, WH{i}"
                z.append(f"*TIE, NAME=WT{i}, POSITION TOLERANCE={_z(such)}\n{paar_}")
            else:                                        # endlich: Kontaktleitwert, konstant (zwei Zeilen Druck 0 und groß)
                h = float(k.h_c)
                z.append(f"*SURFACE INTERACTION, NAME=WI{i}\n*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR\n1.e6\n"
                         f"*GAP CONDUCTANCE\n{_z(h)}, 0., {_z(tb)}\n{_z(h)}, 1000., {_z(tb)}")
                z.append(f"*CONTACT PAIR, INTERACTION=WI{i}, TYPE=SURFACE TO SURFACE, ADJUST={_z(such)}\nWN{i}, WH{i}")
            # Fugenauswertung: Dreiecke beider Seiten, die sich im Suchabstand gegenüberliegen
            N, H = KT.dreiecke(netz, p.flaechen_neben), KT.dreiecke(netz, p.flaechen_haupt)
            ok_n = np.asarray(p.aktiv_neben, bool)
            ok_h, _ = KT._gegenueber(H[0], H[1], N[0][ok_n], N[1][ok_n], N[3][ok_n], such)
            if not ok_n.any() or not ok_h.any():
                self.hinweise.append(f"Wärmeübergang {name}: die Flächen liegen sich nirgends im Suchabstand {such:.3g} mm "
                                     "gegenüber – über diese Fuge fließt keine Wärme. Abhilfe: Suchabstand vergrößern "
                                     "(Spalt größer?) oder die Flächen prüfen.")
            self.fugen.append(dict(index=i, name=name, teil_a=k.bauteil_a, teil_b=k.bauteil_b, art=k.art,
                                   h_c=k.h_c, neben_ist_a=p.neben_teil == k.bauteil_a, such=such,
                                   fl_neben=list(p.flaechen_neben), fl_haupt=list(p.flaechen_haupt), ok_neben=ok_n,
                                   ok_haupt=ok_h))
        return verbund + z

    def _bilanz_je_gruppe(self, zeilen):
        """Wärmestrom (W, + = hinein) über die Außenflächen je Bauteilgruppe (Verbund = eine Gruppe) und Zahl der Fugen je
        Gruppe: ({Gruppe: W oder None}, {Gruppe: Fugen}, Bauteil → Gruppe). None: eine Randbedingung liegt auf mehreren
        Gruppen (nicht trennbar)."""
        a = self.a
        n = len(a.bauteile)
        wurzel = list(range(n))

        def w(i):
            while wurzel[i] != i:
                wurzel[i] = wurzel[wurzel[i]]
                i = wurzel[i]
            return i
        for k in a.kontakte:
            if k.art == "bonded" and 0 <= k.bauteil_a < n and 0 <= k.bauteil_b < n:
                wurzel[w(k.bauteil_a)] = w(k.bauteil_b)
        gruppe = [w(i) for i in range(n)]
        teil = {f.nummer: f.bauteil for f in a.flaechen}
        teil.update(getattr(self, "virt_teil", None) or {})          # TW1: Sammelflächen der Standard-Luft
        strom = {g: 0.0 for g in set(gruppe)}
        for z in zeilen:
            gs = {gruppe[teil[nr]] for nr in z["flaechen"] if nr in teil}
            if z.get("teil") is not None and 0 <= z["teil"] < n:          # TM6: Wärmequelle gehört zu ihrem Bauteil
                gs.add(gruppe[z["teil"]])
            if len(gs) != 1 or z["watt"] is None:
                for g in gs:
                    strom[g] = None
                continue
            g = gs.pop()
            if strom[g] is not None:
                strom[g] += float(z["watt"])
        zahl = {g: 0 for g in strom}
        for f in self.fugen:
            for t in (f["teil_a"], f["teil_b"]):
                zahl[gruppe[t]] += 1
        return strom, zahl, gruppe

    def _fugen_werte(self, T, q, zeilen=()):
        """Je Paar: mittlere Temperatur beider Seiten (°C), Sprung ΔT_Fuge (K) und Wärmestrom über die Fuge (W, von
        Bauteil A nach B) aus Knotentemperatur T und Wärmestromdichte q (mW/mm², Knoten).
        Wärmestrom: Hat eine Seite (Bauteil bzw. Verbundgruppe) nur diese eine Fuge, ist er genau die Summe der Ströme über
        ihre Außenflächen (Bilanz, `zeilen`) – das ist exakt. Sonst ∫ q·n dA beider Seiten gemittelt (an scharfen Ecken
        mit Temperaturfläche bis ~10 % ungenau, Doku 33 „TM3“)."""
        netz = self.netz
        strom_g, zahl_g, gruppe = self._bilanz_je_gruppe(list(zeilen))
        out = []
        for f in self.fugen:
            seiten = []
            for nummern, ok in ((f["fl_neben"], f["ok_neben"]), (f["fl_haupt"], f["ok_haupt"])):
                tri, N, _X, n, wJ = netz.quadratur(nummern)
                ok = np.asarray(ok, bool)
                if not ok.any():
                    seiten.append((float("nan"), 0.0, 0.0))
                    continue
                tri, n, wJ = tri[ok], n[ok], wJ[ok]
                Tg = np.einsum("kj,gj->kg", T[tri], N)
                qg = np.einsum("kjc,gj->kgc", q[tri], N)
                A = float(wJ.sum())
                seiten.append((float((wJ * Tg).sum()) / A, float((wJ * np.einsum("kgc,kgc->kg", qg, n)).sum()), A))
            (t_n, q_n, a_n), (t_h, q_h, a_h) = seiten
            # WG1: Gegenseite (Hauptfläche) an den Gaußpunkten der Nebenseite ablesen statt über ganze gegenüberliegende Dreiecke
            # zu mitteln – nur so gilt der Sprung über genau die Fläche der Nebenseite (Mittel ΔT = Q/(h_c·A))
            ok_n_ = np.asarray(f["ok_neben"], bool)
            ok_h_ = np.asarray(f["ok_haupt"], bool)
            if ok_n_.any() and ok_h_.any():
                tri_n, _N, X_n, _n, wJ_n = netz.quadratur(f["fl_neben"])
                tri_h = netz.tri6(f["fl_haupt"])[ok_h_]
                Pn, wn = X_n[ok_n_].reshape(-1, 3), wJ_n[ok_n_].ravel()
                Tg = temperatur_gegenueber(netz.knoten, T, tri_h, Pn)
                gut = np.isfinite(Tg)
                if gut.any():
                    t_h = float((wn[gut] * Tg[gut]).sum() / wn[gut].sum())
            strom = 0.5 * (q_n - q_h)                    # mW, von der Neben- zur Hauptseite (q·n > 0: aus dem Körper)
            t_a, t_b = (t_n, t_h) if f["neben_ist_a"] else (t_h, t_n)
            if not f["neben_ist_a"]:
                strom = -strom
            watt, methode = MW_ZU_W * strom, "Wärmestromdichte"
            ga, gb = gruppe[f["teil_a"]], gruppe[f["teil_b"]]
            if ga != gb and zahl_g[ga] == 1 and strom_g[ga] is not None:
                watt, methode = strom_g[ga], "Bilanz"     # alles, was in A hineingeht, geht über diese Fuge nach B
            elif ga != gb and zahl_g[gb] == 1 and strom_g[gb] is not None:
                watt, methode = -strom_g[gb], "Bilanz"
            out.append(dict(anzeige=f"Fuge {f['name']}", teil_a=int(f["teil_a"]), teil_b=int(f["teil_b"]), art=f["art"],
                            name_a=self.a.bauteile[int(f["teil_a"])].name, name_b=self.a.bauteile[int(f["teil_b"])].name,
                            h_c_w_m2k=None if f["h_c"] is None else 1000.0 * float(f["h_c"]),
                            t_a=t_a, t_b=t_b, sprung_k=t_a - t_b, watt=watt, watt_fluss=MW_ZU_W * strom, methode=methode,
                            inhalt_mm2=float(min(a_n, a_h) if a_n and a_h else max(a_n, a_h))))
        return out

    # ------------------------------------------------------------------ Ergebnis
    def lese(self, frd_pfad, dat_pfad):
        """Ergebnisfelder (Schlüssel FELDER) und Wärmebilanz aus .frd/.dat der Wärmerechnung."""
        from src.postprocessing.waermebilanz import bilanz
        netz, a = self.netz, self.a
        n0 = len(netz.knoten)
        frd = F.lese_frd(frd_pfad)
        T, q = None, None
        for b in frd.bloecke:                             # letzter Block je Größe (ein Schritt, ein Inkrement)
            if b["name"] == "NDTEMP":
                T = frd.feld(b)[:, 0]
            elif b["name"] == "FLUX":
                q = frd.feld(b)[:, :3]
        idx = frd.index()
        if T is None:
            raise AuftragFehler("Wärmerechnung: die Ergebnisdatei enthält keine Temperaturen.")
        # WR1: Knoten ohne Element fehlen in der .frd – die Kopien des Vorspannschnitts (Schraube) tragen die höchsten
        # Nummern und hängen im Wärmelauf an keinem Element (die Elemente nehmen die Originale); vorher brach das Lesen dann
        # mit „keine Temperaturen“ ab. Fehlende Knoten → −1 (unten NaN, Kopien danach mit dem Wert des Originals).
        nummern = np.arange(1, n0 + 1)
        zeilen = np.where(nummern < len(idx), idx[np.minimum(nummern, len(idx) - 1)], -1)
        if not np.any(zeilen >= 0):
            raise AuftragFehler("Wärmerechnung: die Ergebnisdatei enthält keine Temperaturen.")
        T = np.where(zeilen >= 0, T[np.maximum(zeilen, 0)], np.nan)
        T = T[self.ersatz]                                # Kopien des Vorspannschnitts: Temperatur des Originals
        if q is None:
            q = np.zeros((n0, 3))
        else:
            q = np.where((zeilen >= 0)[:, None], q[np.maximum(zeilen, 0)], np.nan)[self.ersatz]
        q = np.nan_to_num(q)
        lam = np.zeros(n0)
        for t, b in enumerate(a.bauteile):              # λ je Knoten (Fuge: das Bauteil mit dem kleineren λ – größeres Gefälle)
            k = np.unique(netz.tets[netz.tet_teil == t])
            neu = float(b.werkstoff.lam)
            lam[k] = np.where(lam[k] > 0, np.minimum(lam[k], neu), neu)
        qb = np.linalg.norm(q, axis=1)
        felder = {
            "nodal_temperature": T,
            "nodal_delta_t": T - bezugstemperatur(a),
            "nodal_heat_flux": FLUSS_ZU_W_M2 * qb,
            "nodal_heat_flux_x": FLUSS_ZU_W_M2 * q[:, 0],
            "nodal_heat_flux_y": FLUSS_ZU_W_M2 * q[:, 1],
            "nodal_heat_flux_z": FLUSS_ZU_W_M2 * q[:, 2],
            "nodal_temp_gradient": qb / np.maximum(lam, 1e-30),
        }
        summen = F.lese_dat_bloecke(dat_pfad)
        self._halten_film_korrektur(T)                    # WB1: Abgabe an Luft/Strahlung der gehaltenen Knoten
        felder["waermebilanz"] = bilanz(self.flaechen, netz, T, summen)
        gr = grenz_pruefung([(b.name, getattr(b.werkstoff, "t_max", None), b.werkstoff.name, np.unique(netz.tets[netz.tet_teil == t]))
                             for t, b in enumerate(a.bauteile)], T, netz.knoten)
        if gr:                                            # TM6: Temperatur über der Werkstoffgrenze (Ort in Modellkoordinaten)
            felder["waermebilanz"]["grenzen"] = gr
            self.hinweise += [grenz_text(g) for g in gr]
        qt = []                                           # WG1: Wärmequelle in schlecht leitendem Bauteil
        for p, mw in quellen(a):
            if 0 <= p < len(a.bauteile):
                k = np.unique(netz.tets[netz.tet_teil == p])
                if len(k):
                    qt.append((a.bauteile[p].name, getattr(a.bauteile[p].werkstoff, "lam", None), 1e-3 * mw,
                               float(np.nanmin(T[k])), float(np.nanmax(T[k]))))
        self.hinweise += [h for h in quellen_hinweise(qt) if h not in self.hinweise]
        kz = keine_zufuhr_text(felder["waermebilanz"])    # WG1: keine Wärme zu- oder abgeführt
        if kz and kz not in self.hinweise:
            self.hinweise.append(kz)
        if self.fugen:                                    # TM3: Fugen (innerer Wärmestrom, zählt nicht zur Summe)
            felder["waermebilanz"]["fugen"] = self._fugen_werte(T, q, felder["waermebilanz"]["zeilen"])
        if self.hinweise:
            felder["waermebilanz"]["hinweise"] = list(self.hinweise)
        self.aufraeumen()                                 # TW1: Sammelflächen der Standard-Luft nur für diese Rechnung
        return felder


def temperatur_gegenueber(knoten, T, tri, punkte, k=8):
    """WG1: Temperatur der Gegenseite an den Punkten `punkte` (m, 3): je Punkt das nächste der Dreiecke `tri` (Tri6, Knoten-
    indizes (n, 6)) unter den k Dreiecken mit nächstem Schwerpunkt, Lotfußpunkt in der Ebene der Ecken, natürliche Koordinaten
    (r, s) auf das Dreieck begrenzt, T über die Tri6-Formfunktionen. Vorher mittelte die Fugenauswertung die Gegenseite über
    ganze Dreiecke, auch über Teile neben der Fuge (Kühlkörper: 556 statt 500 mm², Sprung +4 … +8 %)."""
    from scipy.spatial import cKDTree
    from src.praezise.inp_schreiben import _tri6_form
    P = np.asarray(punkte, float).reshape(-1, 3)
    if not len(tri) or not len(P):
        return np.full(len(P), np.nan)
    X0, X1, X2 = (knoten[tri[:, i]] for i in range(3))
    kk = min(int(k), len(tri))
    _, kand = cKDTree((X0 + X1 + X2) / 3.0).query(P, k=kk)
    kand = np.asarray(kand).reshape(len(P), kk)
    best_d = np.full(len(P), np.inf)
    best_rs = np.zeros((len(P), 2))
    best_t = np.zeros(len(P), np.int64)
    for j in range(kk):
        c = kand[:, j]
        e1, e2, d = X1[c] - X0[c], X2[c] - X0[c], P - X0[c]
        a11, a12, a22 = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1)
        b1, b2 = (d * e1).sum(1), (d * e2).sum(1)
        det = np.where(np.abs(a11 * a22 - a12 * a12) > 1e-300, a11 * a22 - a12 * a12, 1e-300)
        r, s_ = (a22 * b1 - a12 * b2) / det, (a11 * b2 - a12 * b1) / det
        r, s_ = np.clip(r, 0.0, 1.0), np.clip(s_, 0.0, 1.0)
        ueber = r + s_ > 1.0
        r, s_ = np.where(ueber, r / (r + s_), r), np.where(ueber, s_ / (r + s_), s_)
        Q = X0[c] + r[:, None] * e1 + s_[:, None] * e2
        dist = np.linalg.norm(P - Q, axis=1)
        neu = dist < best_d
        best_d[neu], best_t[neu] = dist[neu], c[neu]
        best_rs[neu] = np.stack([r, s_], 1)[neu]
    out = np.empty(len(P))
    for i, (r, s_) in enumerate(best_rs):
        out[i] = float(_tri6_form(r, s_)[0] @ T[tri[best_t[i]]])
    return out


def leere_mechanik(n_knoten):
    """Programmgrößen ohne Mechanik (nur Wärmerechnung): Verschiebung 0, damit Anzeige und Werkzeuge gleich bleiben."""
    return {"displacements": np.zeros((n_knoten, 3)), "converged": True, "support_reactions": [],
            "nur_waerme": True}


def ist_waermeart(art):
    try:
        return Art(art) in WAERMEARTEN
    except ValueError:
        return False
