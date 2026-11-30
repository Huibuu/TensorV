"""
Auswertung des Ergebnisses der Exact-Rechnung ohne Oberfläche (PR8, Doku 51 § 11).

* Kraft-Weg: `kanaele` liefert alle Größen über der Lastschritt-Zeit (Wege und Kräfte der Messstellen, Lagerreaktionen,
  Kontakt-, Reib- und Schraubenkräfte), `kurve` paart zwei davon, `kurven_csv` schreibt sie als Tabelle.
* Vergleich Rapid ↔ Exact: `vergleich` setzt zwei Felder an denselben Punkten gegenüber (Differenz, Spitzen).
* Speichern/Laden des Ergebnisses (`speichern`, `laden`): komprimiert neben der Projektdatei.
* VTU-Export des Tet10-Netzes mit allen Feldern (`export_vtu`).

Reine Funktionen ohne Qt; sie lesen nur `PraeziseErgebnis` (src/praezise/rechnung.py) und Zahlenfelder.
"""
import csv
import json
import math
import os

import numpy as np

from src import units as UN

FORMAT = 1                      # Format der gespeicherten Exact-Ergebnisse (Doku 51 § 11.5)
ZEIT = "Lastschritt-Zeit (Schritt k endet bei k)"
_ACHSEN = "XYZ"


# ------------------------------------------------------------------------------------------------ Kanäle (Kraft-Weg)
def lager_namen(auftrag):
    """{Knotengruppe in der .dat → Anzeigename des Lagers} (Gruppen heißen F<Flächen>, Doku 51 § 5.4)."""
    out = {}
    for r in auftrag.randbedingungen:
        if r.typ == "support" and r.flaechen:
            out.setdefault("F" + "_".join(map(str, sorted(r.flaechen))), r.anzeige or r.schluessel)
    return out


def _haupt(werte):
    """Index (0…2) der Komponente mit der größten Spannweite einer Folge von Vektoren (n, 3); alles NaN → 0."""
    a = np.asarray(werte, float).reshape(-1, 3)
    if not np.isfinite(a).any():
        return 0
    spann = np.nanmax(np.abs(np.nan_to_num(a)), axis=0)
    return int(np.argmax(spann))


def _vek(zeilen):
    """Liste von Vektoren (None/Liste mit None) → (n, 3) mit NaN für Fehlendes."""
    out = np.full((len(zeilen), 3), np.nan)
    for i, v in enumerate(zeilen):
        if v is None:
            continue
        for j, c in enumerate(list(v)[:3]):
            if c is not None:
                out[i, j] = float(c)
    return out


def _kanal(name, t, v, einheit, art):
    t = np.asarray(t, float)
    v = np.asarray(v, float)
    return dict(name=name, t=t, v=v, einheit=einheit, art=art)


def kanaele(erg, nummer=None):
    """Alle Größen, die über der Lastschritt-Zeit aufgetragen werden können: {Name: Kanal}. Kanal: `t` (Zeit, Schritt k
    endet bei k), `v` (Werte), `einheit` ("mm", "N", "-"), `art` ("zeit", "weg", "kraft", "lager", "kontakt", "schraube").
    Messstellen und Lager je Ausgabezeitpunkt (Inkrement, `Lastfall.verlauf`), Kontakt- und Schraubenkräfte an den
    Schrittenden (bzw. an jedem Inkrement, wenn alle Inkremente ausgegeben sind). Der Ursprung (0, 0) ist ergänzt."""
    lf = erg.lastfall(nummer)
    out = {}
    vl = list(lf.verlauf or [])
    namen = lager_namen(erg.auftrag)
    if vl:
        t = [0.0] + [e["zeit"] for e in vl]
        out[ZEIT] = _kanal(ZEIT, t, t, "-", "zeit")
        for j, m0 in enumerate(vl[0]["messstellen"]):
            ms = [e["messstellen"][j] for e in vl]
            u = _vek([m["weg"] for m in ms])
            k = _haupt(u)
            titel = m0["anzeige"] or m0["schluessel"]
            out[f"Weg {_ACHSEN[k]} bei {titel} (mm)"] = _kanal(f"Weg {_ACHSEN[k]} bei {titel} (mm)", t,
                                                           np.r_[0.0, u[:, k]], "mm", "weg")
            out[f"Weg Betrag bei {titel} (mm)"] = _kanal(f"Weg Betrag bei {titel} (mm)", t,
                                                     np.r_[0.0, np.linalg.norm(np.nan_to_num(u), axis=1)], "mm", "weg")
            kr = [m["kraft"] if m["kraft"] is not None else m["vorgabe"] for m in ms]
            if any(isinstance(v, (list, tuple)) for v in kr):
                f = _vek([v if isinstance(v, (list, tuple)) else None for v in kr])
                kf = _haupt(f)
                nm = f"Kraft {_ACHSEN[kf]} bei {titel} (N)"
                out[nm] = _kanal(nm, t, np.r_[0.0, f[:, kf]], "N", "kraft")
            elif any(v is not None for v in kr):
                nm = f"Kraft bei {titel} (N)"
                out[nm] = _kanal(nm, t, np.r_[0.0, [math.nan if v is None else float(v) for v in kr]], "N", "kraft")
            else:
                fak = [m["faktor"] for m in ms]
                out[f"Lastfaktor bei {titel} (-)"] = _kanal(f"Lastfaktor bei {titel} (-)", t, np.r_[0.0, fak], "-", "kraft")
        for g in sorted({g for e in vl for g in e["lager"]}):
            r = _vek([e["lager"].get(g) for e in vl])
            k = _haupt(r)
            nm = f"Reaktion {namen.get(g, g)} {_ACHSEN[k]} (N)"
            out[nm] = _kanal(nm, t, np.r_[0.0, r[:, k]], "N", "lager")
    else:                                                           # ohne Verlauf: Schrittenden
        t = [0.0] + [float(s.get("zeit", i + 1)) for i, s in enumerate(lf.schritte)]
        out[ZEIT] = _kanal(ZEIT, t, t, "-", "zeit")
    folge = lf.inkremente if lf.inkremente else lf.schritte
    tk = [0.0] + [float(s.get("zeit", i + 1)) for i, s in enumerate(folge)]
    n_k = max((len(s.get("contact_summary") or []) for s in folge), default=0)
    for i in range(n_k):
        for schl, bez in (("normal_force", "Kontaktkraft"), ("friction_force", "Reibkraft")):
            v = [(s["contact_summary"][i] or {}).get(schl, math.nan) if i < len(s.get("contact_summary") or []) else math.nan
                 for s in folge]
            if np.isfinite(v).any():
                nm = f"{bez} Paar {i + 1} (N)"
                out[nm] = _kanal(nm, tk, np.r_[0.0, v], "N", "kontakt")
    n_b = max((len(s.get("bolt_forces") or []) for s in folge), default=0)
    for i in range(n_b):
        v = [(s.get("bolt_forces") or [math.nan] * n_b)[i] for s in folge]
        if np.isfinite(v).any():
            nm = f"Schraubenkraft {i + 1} (N)"
            out[nm] = _kanal(nm, tk, np.r_[0.0, v], "N", "schraube")
    return out


def kurve(kan, x_name, y_name):
    """(x, y) zweier Kanäle auf gemeinsamen Zeitpunkten: der Kanal mit weniger Punkten gibt die Zeiten vor, der andere
    wird linear dazwischen gelesen. NaN-Punkte entfallen. Einheiten: Rückgabe in den Einheiten der Kanäle."""
    a, b = kan[x_name], kan[y_name]
    t = a["t"] if len(a["t"]) <= len(b["t"]) else b["t"]

    def auf(k):
        if len(k["t"]) == len(t) and np.allclose(k["t"], t):
            return k["v"]
        ok = np.isfinite(k["v"])
        return np.interp(t, k["t"][ok], k["v"][ok]) if ok.any() else np.full(len(t), np.nan)
    x, y = auf(a), auf(b)
    ok = np.isfinite(x) & np.isfinite(y)
    return x[ok], y[ok]


def _einheit_faktor(einheit):
    if einheit == "mm":
        return UN.faktor("L"), UN.einheit("L")
    if einheit == "N":
        return UN.faktor("F"), UN.einheit("F")
    return 1.0, einheit


def achsenbeschriftung(name, einheit):
    """Achsentitel im gewählten Einheitensystem: 'Kraft Last X (N)' → 'Kraft Last X (kN)'."""
    f, e = _einheit_faktor(einheit)
    kopf = name.rsplit(" (", 1)[0] if name.endswith(")") else name
    return f"{kopf} ({e})" if einheit != "-" else kopf


def kurven_csv(kan, paare, pfad):
    """Kurven als CSV (Trennzeichen „;“, UTF-8 mit BOM, Einheiten des gewählten Systems). `paare`: [(x_name, y_name)];
    je Paar zwei Spalten, kürzere Kurven werden leer aufgefüllt. Rückgabe: Zeilenzahl."""
    spalten, kopf = [], []
    for xn, yn in paare:
        x, y = kurve(kan, xn, yn)
        fx, fy = _einheit_faktor(kan[xn]["einheit"])[0], _einheit_faktor(kan[yn]["einheit"])[0]
        spalten += [x * fx, y * fy]
        kopf += [achsenbeschriftung(xn, kan[xn]["einheit"]), achsenbeschriftung(yn, kan[yn]["einheit"])]
    n = max((len(s) for s in spalten), default=0)
    pfad = os.fspath(pfad)
    if not pfad.lower().endswith(".csv"):
        pfad += ".csv"
    with open(pfad, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(kopf)
        for i in range(n):
            w.writerow([f"{s[i]:.8g}" if i < len(s) else "" for s in spalten])
    return n


# ------------------------------------------------------------------------------------------------ Feldzugriff
def schluessel_zu_name():
    from src.praezise.frd_lesen import ANZEIGE
    return {v: k for k, v in ANZEIGE.items()}


def feld_praezise(felder, name):
    """Knotenwerte (n,) der Größe `name` (Anzeigename der Ergebnisliste) aus den Programmgrößen eines Schritts; None, wenn
    es sie nicht gibt."""
    u = felder.get("displacements")
    if name == "Verschiebung (mm)" and u is not None:
        return np.linalg.norm(np.asarray(u, float).reshape(-1, 3), axis=1)
    for k, ax in enumerate(_ACHSEN):
        if name == f"Verschiebung {ax} (mm)" and u is not None:
            return np.asarray(u, float).reshape(-1, 3)[:, k]
    schl = schluessel_zu_name().get(name)
    if schl is not None and schl in felder:
        return np.asarray(felder[schl], float)
    return None


# ------------------------------------------------------------------------------------------------ abgeleitete Größen (UA3)
def knoten_teil(netz):
    """Bauteilnummer (Index wie `cad_parts`) je Knoten des Tet10-Netzes; ein Knoten, den zwei Bauteile teilen, gehört dem
    zuletzt genannten."""
    teil = np.zeros(len(netz.knoten), dtype=np.int64)
    tt = np.asarray(netz.tet_teil)
    for t in np.unique(tt):
        teil[np.unique(np.asarray(netz.tets)[tt == t])] = int(t)
    return teil


def knoten_nur_starr(netz, starre_teile):
    """KP1 (N113): Maske der Knoten, die nur in Tetraedern starrer Bauteile (`starre_teile`, Indizes) liegen – ein Knoten,
    den ein verformbares Bauteil mitbenutzt (Verbund), gehört nicht dazu."""
    tets = np.asarray(netz.tets)
    tt = np.asarray(netz.tet_teil)
    starr = np.isin(tt, list(starre_teile))
    m = np.zeros(len(netz.knoten), dtype=bool)
    m[np.unique(tets[starr])] = True
    m[np.unique(tets[~starr])] = False
    return m


def mittlere_kante(netz):
    """Mittlere Länge der Eckkanten aller Tetraeder (mm): Maß der Elementgröße (Verdrehung: Mindestabstand zur Achse)."""
    x = np.asarray(netz.knoten, float)[np.asarray(netz.tets)[:, :4]]
    d = [np.linalg.norm(x[:, i] - x[:, j], axis=1) for i in range(4) for j in range(i + 1, 4)]
    return float(np.mean(d)) if len(d) else 0.0


def spannungsunsicherheit(netz, vm):
    """Fehlerschätzer der Spannung an den Knoten des Tet10-Netzes (UA3, Doku 51 § 11.10): quadratisches Mittel (Gewicht =
    Elementvolumen) der Abweichungen der Elementmittelwerte von der Knotenspannung der anliegenden Elemente – das Gegenstück
    zum Voxel-Schätzer „geglättet gegen roh“. Rückgabe (absolut in MPa, relativ in % bezogen auf die örtliche Spannung, nach
    unten begrenzt auf 5 % der größten wie im Rapid-Modus)."""
    vm = np.asarray(vm, float)
    tets = np.asarray(netz.tets)
    x = np.asarray(netz.knoten, float)
    mittel = vm[tets] @ np.array([-0.05] * 4 + [0.2] * 6)              # Volumenmittel des Elements (wie elementfelder)
    a, b, c, d = (x[tets[:, i]] for i in range(4))
    vol = np.abs(np.einsum("ij,ij->i", np.cross(b - a, c - a), d - a)) / 6.0
    summe, gewicht = np.zeros(len(x)), np.zeros(len(x))
    for i in range(4):                                                # Eckknoten genügen: Kantenmitten tragen nur Mittelwerte
        np.add.at(summe, tets[:, i], vol * (mittel - vm[tets[:, i]]) ** 2)
        np.add.at(gewicht, tets[:, i], vol)
    ab = np.sqrt(np.where(gewicht > 0, summe / np.maximum(gewicht, 1e-300), 0.0))
    for m, (i, j) in zip(range(4, 10), [(0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)]):    # Kantenmitte: Mittel der Ecken
        ab[tets[:, m]] = 0.5 * (ab[tets[:, i]] + ab[tets[:, j]])
    ref = np.maximum(vm, 0.05 * float(np.nanmax(vm)) if len(vm) and np.isfinite(vm).any() else 1.0)
    return ab, 100.0 * ab / np.maximum(ref, 1e-12)


def festigkeit(netz, felder, kenn):
    """Sicherheit gegen Fließen/Bruch und Auslastung an den Knoten (Q5-Rechnung `festigkeit_felder.felder`, Bauteil je Knoten
    aus dem Netz, spröde Bauteile mit S1). `kenn`: {Bauteilindex: (R oder None, spröde)}. Rückgabe {Name: (n,)} oder {}, wenn
    kein Bauteil einen Kennwert hat."""
    from src.postprocessing import festigkeit_felder as FF
    vm = felder.get("nodal_stress_vm")
    if vm is None:
        return {}
    s1 = felder.get("nodal_stress_p1")
    f = FF.felder(vm, None if s1 is None else np.asarray(s1, float), knoten_teil(netz), kenn)
    return {} if f is None else {FF.SAFETY_NAME: f[0], FF.UTIL_NAME: f[1]}


def aufgebrachte_last(erg, lastfall=None, schritt=None):
    """Aufgebrachte Last des gewählten Lastfalls am Ende des gewählten Schritts für die Kräftebilanz (UA3, U55):
    (Vektor (3,) in N, Art) mit Art "kraft" (Summe der vorgegebenen Kraftvektoren × Lastfaktor) oder "verschiebung" (Summe der
    Reaktionen der Flächen mit vorgegebener Verschiebung – bei vorgegebenem Weg ist die aufgebrachte Last diese Kraft);
    (None, None), wenn sich die Last nicht aus den Messstellen angeben lässt (Druck, Schwerkraft, Temperatur, kein Verlauf).
    Mischung aus Kraft und Verschiebung: beide Anteile werden summiert, Art "kraft"."""
    lf = erg.lastfall(lastfall)
    vl = list(lf.verlauf or [])
    if schritt is not None:
        vl = [e for e in vl if e.get("schritt") == int(schritt)] or vl
    if not vl:
        return None, None
    kraft, weg, nichtbestimmt = np.zeros(3), np.zeros(3), False
    hat_kraft = hat_weg = False
    for m in vl[-1].get("messstellen") or []:
        v = m.get("vorgabe")
        if m.get("art") == MOMENT_ART:                               # EX2 (N172): Drehmoment ist keine Kraft
            continue
        if m.get("kraft") is not None and isinstance(m["kraft"], (list, tuple, np.ndarray)):
            weg += np.nan_to_num(np.asarray(m["kraft"], float).reshape(3))
            hat_weg = True
        elif isinstance(v, (list, tuple, np.ndarray)) and len(v) == 3 and all(c is not None for c in v):
            kraft += np.asarray(v, float)
            hat_kraft = True
        elif v is not None:
            nichtbestimmt = True                                      # Druck u. Ä.: Kraft hängt von der Fläche ab
    if nichtbestimmt or not (hat_kraft or hat_weg):
        if not nichtbestimmt and any(m.get("art") == MOMENT_ART for m in vl[-1].get("messstellen") or []):
            return np.zeros(3), "kraft"                              # nur Drehmomente: aufgebrachte Kraft 0 N
        return None, None
    return (kraft + weg, "kraft" if hat_kraft else "verschiebung")


MOMENT_ART = "moment"            # bc_arten.Art.MOMENT („Drehmoment Vektor (Nm)“)


def aufgebrachtes_moment(erg, lastfall=None, schritt=None):
    """EX2 (N172): aufgebrachtes Moment um den Ursprung (Nmm, (3,)) für die Momentenbilanz – Drehmomente (Nm × 1000) plus
    Ort × Kraft der Kraftvektoren (Angriffspunkt Flächenschwerpunkt, gleichmäßig verteilte Kraft) und der Kräfte an
    Verschiebungsvorgaben; None, wenn ein Anteil fehlt (Druck, älteres Ergebnis ohne Ort, kein Verlauf)."""
    lf = erg.lastfall(lastfall)
    vl = list(lf.verlauf or [])
    if schritt is not None:
        vl = [e for e in vl if e.get("schritt") == int(schritt)] or vl
    if not vl:
        return None
    M = np.zeros(3)
    for m in vl[-1].get("messstellen") or []:
        v = m.get("vorgabe")
        if m.get("art") == MOMENT_ART:
            if not (isinstance(v, (list, tuple, np.ndarray)) and len(v) == 3):
                return None
            M += 1000.0 * np.nan_to_num(np.asarray([0.0 if c is None else c for c in v], float))
            continue
        F = None
        if m.get("kraft") is not None and isinstance(m["kraft"], (list, tuple, np.ndarray)):
            F = np.nan_to_num(np.asarray(m["kraft"], float).reshape(3))
        elif isinstance(v, (list, tuple, np.ndarray)) and len(v) == 3 and all(c is not None for c in v):
            F = np.asarray(v, float)
        elif v is not None:
            return None
        if F is not None and np.linalg.norm(F) > 0:
            if m.get("ort") is None:
                return None
            M += np.cross(np.asarray(m["ort"], float), F)
    return M


def felder_schritt(erg, lastfall=None, schritt=None):
    """Programmgrößen des gewählten Schritts (1…N; None = letzter) eines Lastfalls."""
    lf = erg.lastfall(lastfall)
    if schritt is None or not lf.schritte:
        return lf.felder
    return lf.schritte[max(1, min(int(schritt), len(lf.schritte))) - 1]


def werte_praezise(erg, punkte, name, lastfall=None, schritt=None):
    """Größe `name` des Exact-Ergebnisses an Punkten (Modellsystem, mm); außerhalb des Netzes NaN."""
    f = feld_praezise(felder_schritt(erg, lastfall, schritt), name)
    if f is None:
        raise KeyError(f"„{name}“ liegt im Exact-Ergebnis nicht vor.")
    if getattr(erg, "_sonde", None) is None:
        from src.praezise.frd_lesen import Tet10Sonde
        erg._sonde = Tet10Sonde(erg.netz.knoten, erg.netz.tets)
    return erg._sonde.werte(np.asarray(punkte, float), f)


# ------------------------------------------------------------------------------------------------ Vergleich
VERGLEICH_GROESSEN = ["Spannung Von-Mises (MPa)", "Verschiebung (mm)", "Hauptspannung S1 (MPa)", "Hauptspannung S3 (MPa)",
                      "Spannung Worst Principal (MPa)", "Dehnung Von-Mises (%)", "Spannung XX (MPa)", "Spannung YY (MPa)",
                      "Spannung ZZ (MPa)", "Spannung XY (MPa)", "Spannung YZ (MPa)", "Spannung XZ (MPa)",
                      # TM4: Wärmerechnung in beiden Modi (nur, wenn beide Ergebnisse die Größe enthalten)
                      "Temperatur (°C)", "Temperaturänderung ΔT (K)", "Wärmestromdichte (W/m²)", "Temperaturgefälle (K/mm)"]


def randknoten(netz):
    """Knoten der Oberfläche des Tet10-Netzes (Ecken und Kantenmitten aller Programmflächen)."""
    if netz.flaechen_tri:
        return np.unique(np.concatenate([np.asarray(t).ravel() for t in netz.flaechen_tri.values()]))
    return np.arange(len(netz.knoten))


class Gegenueberstellung:
    """Rapid- und Exact-Ergebnis an denselben Punkten: den Randknoten des Tet10-Netzes (Modellsystem, unverformt).

    `flaeche_punkte`/`flaeche_felder`: die Ergebnisfläche der Rapid-Rechnung auf der CAD-Oberfläche (Punkte im
    Modellsystem, Felder unter den Anzeigenamen). Der Rapid-Wert an einem Randknoten ist der mit 1/Abstand gewichtete
    Mittelwert der drei nächsten Flächenpunkte (die Fläche ist an Spannungsgradienten bis auf eine halbe Voxelkante
    verfeinert, Doku 44); `abstand_max` meldet den größten Abstand. Die Exact-Werte sind die Knotenwerte selbst."""

    def __init__(self, erg, lastfall, schritt, flaeche_punkte, flaeche_felder):
        from scipy.spatial import cKDTree
        self.erg, self.lastfall, self.schritt = erg, lastfall, schritt
        self.knoten = randknoten(erg.netz)
        self.punkte = np.asarray(erg.netz.knoten, float)[self.knoten]
        baum = cKDTree(np.asarray(flaeche_punkte, float))
        d, i = baum.query(self.punkte, k=3)
        self.abstand_max = float(d[:, 0].max()) if len(d) else 0.0
        w = 1.0 / np.maximum(d, 1e-9)
        self._w = w / w.sum(axis=1, keepdims=True)
        self._i = i
        self._felder = {k: np.asarray(v, float) for k, v in flaeche_felder.items()}
        self._pf = felder_schritt(erg, lastfall, schritt)

    def groessen(self):
        """Gemeinsame Größen (in der Reihenfolge von VERGLEICH_GROESSEN)."""
        return [g for g in VERGLEICH_GROESSEN if g in self._felder and feld_praezise(self._pf, g) is not None]

    def werte(self, name):
        """(schnell, praezise) an den Randknoten (n,)."""
        s = np.einsum("nk,nk->n", self._w, self._felder[name][self._i])
        p = feld_praezise(self._pf, name)[self.knoten]
        return s, p

    def ergebnis(self, name, n_spitzen=5):
        s, p = self.werte(name)
        v = vergleich(self.punkte, s, p, n_spitzen=n_spitzen)
        v["feld"], v["punkte"], v["schnell"], v["praezise"] = name, self.punkte, s, p
        return v


def vergleich(punkte, schnell, praezise, n_spitzen=5, abstand=None):
    """Zwei Felder an denselben Punkten gegenüberstellen. `schnell`, `praezise`: (n,) Werte.

    Rückgabe: dict mit `differenz` (Exact − Rapid, (n,)), `n` (gültige Punkte), `max_schnell`/`max_praezise` (Wert,
    Punkt), `min_*`, `rms` und `spitzen`: bis zu `n_spitzen` Stellen mit der größten Abweichung (Punkt, Rapid, Exact,
    Differenz, relativ zum Exact-Wert in %), mindestens `abstand` (mm, Standard 3 % der Ausdehnung) voneinander entfernt."""
    P = np.asarray(punkte, float).reshape(-1, 3)
    s, p = np.asarray(schnell, float), np.asarray(praezise, float)
    ok = np.isfinite(s) & np.isfinite(p)
    d = np.where(ok, p - s, np.nan)
    out = dict(differenz=d, n=int(ok.sum()), spitzen=[])
    if not ok.any():
        return out
    ext = float(np.linalg.norm(P[ok].max(axis=0) - P[ok].min(axis=0)))
    abstand = 0.03 * ext if abstand is None else float(abstand)
    for nm, a in (("schnell", s), ("praezise", p)):
        w = np.where(ok, a, np.nan)
        i, j = int(np.nanargmax(w)), int(np.nanargmin(w))
        out[f"max_{nm}"] = (float(w[i]), P[i].tolist())
        out[f"min_{nm}"] = (float(w[j]), P[j].tolist())
    out["rms"] = float(np.sqrt(np.nanmean(d ** 2)))
    ref = max(abs(out["max_praezise"][0]), abs(out["min_praezise"][0]), 1e-30)
    out["ref"] = ref                                              # größter Betrag des Exact-Felds: Bezug aller %-Angaben
    out["rms_relativ"] = 100.0 * out["rms"] / ref
    reihe = np.argsort(-np.nan_to_num(np.abs(d), nan=-1.0))
    gewaehlt = []
    for i in reihe:
        if not ok[i]:
            break
        if all(np.linalg.norm(P[i] - P[j]) >= abstand for j in gewaehlt):
            gewaehlt.append(int(i))
        if len(gewaehlt) >= n_spitzen:
            break
    for i in gewaehlt:
        out["spitzen"].append(dict(punkt=P[i].tolist(), schnell=float(s[i]), praezise=float(p[i]), differenz=float(d[i]),
                                   relativ=100.0 * float(d[i]) / ref))
    return out


def vergleich_tabelle(v, einheit=""):
    """Zeilen für Anzeige und Bericht: [(Titel, Rapid, Exact, Differenz, relativ %)] – Maximum, Minimum, Spitzen."""
    z = []
    for art in ("max", "min"):
        if f"{art}_schnell" in v:
            s, p = v[f"{art}_schnell"][0], v[f"{art}_praezise"][0]
            z.append(("Größter Wert" if art == "max" else "Kleinster Wert", s, p, p - s,
                      100.0 * (p - s) / v.get("ref", max(abs(p), 1e-30))))
    for i, sp in enumerate(v.get("spitzen", [])):
        z.append((f"Abweichung {i + 1} bei ({sp['punkt'][0]:.1f} | {sp['punkt'][1]:.1f} | {sp['punkt'][2]:.1f}) mm",
                  sp["schnell"], sp["praezise"], sp["differenz"], sp["relativ"]))
    return z


# ------------------------------------------------------------------------------------------------ Bericht
def _maximum(felder, name):
    f = feld_praezise(felder, name)
    return float(np.nanmax(f)) if f is not None and np.isfinite(f).any() else None


def bericht_daten(erg, nummer=None, vergleich=None, schritt=None):
    """Zahlen und Texte des Berichtsabschnitts „Exact-Rechnung“ (interne Einheiten mm, N, MPa; Doku 49 § 8, Doku 51
    § 11.4): Netz, Werkstoffgesetze mit Kennlinien, Lastschritte, Konvergenz, Kontaktstatus, Schrauben, Ergebnis je Schritt,
    Lagerreaktionen, Hinweise und – wenn gegeben – der Vergleich mit der Rapid-Rechnung (`vergleich`: Liste von
    {"feld", "tabelle": vergleich_tabelle(...), "rms_relativ", "n"}). `schritt`: Schritt (1…N) für Kontakt, Schrauben und Lager
    (None = letzter); die Tabelle „je Schritt“ enthält immer alle Schritte."""
    lf = erg.lastfall(nummer)
    from src.praezise.auftrag import auftrag_fuer_lastfall
    a = auftrag_fuer_lastfall(erg.auftrag, lf.nummer)            # MS2: Werkstoffe des berichteten Lastfalls
    gu = (erg.netz_info or {}).get("guete") or {}
    netz = dict(elemente=int(len(erg.netz.tets)), knoten=int(len(erg.netz.knoten)), fhg=int(erg.netz.n_fhg), art="Tet10 (C3D10)",
                guete=gu, zeit_feld_s=((erg.netz_info or {}).get("groessenfeld") or {}).get("zeit_feld_s"),
                h_max=a.netz.h_max, fhg_max=a.netz.fhg_max, ordnung=a.netz.ordnung,
                verfahren=a.netz.verfahren_3d)
    werkstoffe = []
    for i, b in enumerate(a.bauteile):
        w = b.werkstoff
        werkstoffe.append(dict(bauteil=b.name or f"Bauteil {i + 1}", name=w.name, E=w.E, nu=w.nu, rho=w.rho, alpha=w.alpha,
                               Re=w.Re, Rm=w.Rm, verhalten=w.verhalten, kennlinie=[list(map(float, p)) for p in w.kennlinie],
                               verfestigung=w.verfestigung, hyper_modell=w.hyper_modell,
                               hyper_parameter=dict(w.hyper_parameter or {}), temperatur=w.temperatur, zustand=w.zustand,
                               temperatur_daten=len(w.temperatur_daten or [])))
    schritte = []
    for k, pf in enumerate(lf.schritte):
        reak = [dict(key=r.get("key"), anzeige=r.get("anzeige"), force=r["force"]) for r in (pf.get("support_reactions") or [])
                if "force" in r and "moment" in r]
        schritte.append(dict(schritt=k + 1, zeit=pf.get("zeit"), u_max=_maximum(pf, "Verschiebung (mm)"),
                             vm_max=_maximum(pf, "Spannung Von-Mises (MPa)"),
                             peeq_max=_maximum(pf, "Dehnung plastisch äquivalent (%)"),
                             auslastung_peeq_max=_maximum(pf, "Auslastung plastische Dehnung (%)"),
                             reaktion=float(np.linalg.norm(np.sum([r["force"] for r in reak], axis=0))) if reak else None))
    kontakte = []
    last = felder_schritt(erg, nummer, schritt)                          # Kontakt und Lager: gewählter Schritt, sonst letzter
    for i, k in enumerate(a.kontakte):
        z = (last.get("contact_summary") or [])
        z = z[i] if i < len(z) and z[i] else {}
        kontakte.append(dict(index=i + 1, a=k.bauteil_a, b=k.bauteil_b, art=k.art, mu=k.mu, **{
            s: z.get(s) for s in ("normal_force", "friction_force", "max_pressure", "knoten_geschlossen", "knoten_haftend",
                                  "knoten_gleitend", "reib_verhaeltnis", "flaeche_kontakt", "normal_anzeige",
                                  "kraft_resultierende")}))      # EX3: Normalkraft (Summe) · resultierende Kontaktkraft
    schrauben = [dict(schluessel=s.schluessel, kraft=s.kraft, anziehschritt=s.anziehschritt,
                      verlauf=[(pf.get("bolt_forces") or [None] * len(a.schrauben))[j] for pf in lf.schritte])
                 for j, s in enumerate(a.schrauben)]
    lager = [dict(anzeige=r.get("anzeige") or r.get("key"), force=r["force"], moment=r["moment"])
             for r in (last.get("support_reactions") or []) if "moment" in r]
    return dict(
        projekt=a.name, lastfall=dict(nummer=lf.nummer, name=lf.name), netz=netz, werkstoffe=werkstoffe,
        lastschritte=[dict(nummer=s.nummer, name=s.name, start=s.inkrement_start, minimum=s.inkrement_min,
                           maximum=s.inkrement_max, inkremente_max=s.inkremente_max) for s in a.lastschritte],
        grosse_verformung=bool(a.rechnung.grosse_verformung), schritte=schritte, konvergenz=dict(lf.konvergenz or {}),
        zeit_s=lf.zeit_s, ram_mb=lf.ram_mb, zeiten=dict(erg.zeiten or {}), kontakte=kontakte, schrauben=schrauben,
        lager=lager, hinweise=[str(h) for h in dict.fromkeys(list(erg.hinweise) + list(lf.hinweise))],
        vergleich=vergleich or [], lastfaelle=len(erg.lastfaelle))


# ------------------------------------------------------------------------------------------------ VTU
def gitter(erg, lastfall=None, schritt=None, mit_teil=True):
    """Tet10-Netz mit allen Feldern des gewählten Schritts im Modellsystem (Anzeigenamen)."""
    from src.praezise import frd_lesen as F
    g = F.pyvista_netz(erg.netz.knoten, erg.netz.tets, erg.netz.tet_teil)
    g = F.felder_anhaengen(g, felder_schritt(erg, lastfall, schritt))
    if mit_teil:
        g.cell_data["Bauteil-ID"] = np.asarray(erg.netz.tet_teil, np.int64) + 1
    return g


def export_vtu(erg, pfad, lastfall=None, schritt=None):
    """Tet10-Netz (QUADRATIC_TETRA) mit allen Knotenfeldern als VTU (ParaView). Rückgabe: Liste der Feldnamen."""
    g = gitter(erg, lastfall, schritt)
    pfad = os.fspath(pfad)
    if not pfad.lower().endswith(".vtu"):
        pfad += ".vtu"
    from src import haftung
    g.field_data["Hinweis"] = [haftung.kurz_ascii()]                  # LZ3: Haftungshinweis in der Datei (kein Knotenfeld)
    g.save(pfad)
    return [n for n in g.point_data.keys()]


# ------------------------------------------------------------------------------------------------ Schnittkräfte
def schnittkraefte(erg, normale, ursprung, lastfall=None, schritt=None, ref_punkt=None, verformt=None):
    """Kraft und Moment über eine Schnittebene aus dem Spannungsintegral des Tet10-Ergebnisses (Modellsystem, mm, N, MPa).

    Ebene: Normale und Punkt wie in `section_forces.section_forces` (die Normale zeigt zum sichtbaren Teil). Die Schnittfläche
    ist der Schnitt der Ebene mit dem Tet10-Netz (VTK zerlegt die quadratischen Elemente); je Dreieck gehen die Spannungstensoren
    an den drei Kantenmitten mit dem Gewicht Fläche/3 ein (dasselbe Verfahren wie im Rapid-Modus). Vorzeichen und Zerlegung
    wie dort: F wirkt vom weggeschnittenen auf den sichtbaren Teil, N = F·(−n) (> 0 Zug), Q, M_t, M_b um den Schwerpunkt.
    Rückgabe: dict wie `section_forces` (`method` = "spannungsintegral") oder None, wenn die Ebene das Netz nicht schneidet.
    CalculiX gibt keine inneren Knotenkräfte aus, ein Gleichgewichtsnachweis wie im Rapid-Modus entfällt.
    Bei großen Verformungen (NLGEOM, `verformt` = None: aus dem Auftrag) sind die Spannungen wahre (Cauchy-)Spannungen: die
    Ebene schneidet dann das **verformte** Netz (Fläche der aktuellen Lage); sonst das unverformte (P5: 36 718 N auf der
    unverformten, 34 994 N auf der verformten Fläche, Lagerkraft 34 994 N)."""
    n = np.asarray(normale, float)
    n = n / np.linalg.norm(n)
    o = np.asarray(ursprung, float)
    g = gitter(erg, lastfall, schritt, mit_teil=False)
    if erg.auftrag.rechnung.grosse_verformung if verformt is None else verformt:
        g.points = np.asarray(g.points, float) + np.asarray(g.point_data["Verschiebung"], float)
    cut = g.slice(normal=n, origin=o)
    if cut.n_points == 0 or cut.n_cells == 0:
        return None
    cut = cut.triangulate()
    P = np.asarray(cut.points, float)
    T = np.asarray(cut.faces).reshape(-1, 4)[:, 1:]
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(B - A, C - A), axis=1)
    keep = area > 0
    T, area = T[keep], area[keep]
    namen = ("Spannung XX (MPa)", "Spannung YY (MPa)", "Spannung ZZ (MPa)", "Spannung XY (MPa)", "Spannung YZ (MPa)",
             "Spannung XZ (MPa)")
    comp = [np.nan_to_num(np.asarray(cut.point_data[nm], float)) for nm in namen]
    ecken = [(0, 1), (1, 2), (2, 0)]
    q = np.concatenate([(P[T[:, a]] + P[T[:, b]]) / 2 for a, b in ecken])
    s6 = [np.concatenate([(c[T[:, a]] + c[T[:, b]]) / 2 for a, b in ecken]) for c in comp]
    w = np.tile(area / 3.0, 3)
    t = np.stack([s6[0] * n[0] + s6[3] * n[1] + s6[5] * n[2], s6[3] * n[0] + s6[1] * n[1] + s6[4] * n[2],
                  s6[5] * n[0] + s6[4] * n[1] + s6[2] * n[2]], axis=1)
    A_tot = float(area.sum())
    cg = (w[:, None] * q).sum(axis=0) / A_tot
    ref = cg if ref_punkt is None else np.asarray(ref_punkt, float)
    F = -(w[:, None] * t).sum(axis=0)
    M = -(w[:, None] * np.cross(q - ref, t)).sum(axis=0)
    N = float(-F @ n)
    Qv = F + N * n
    Mt = float(-M @ n)
    Mb = M + Mt * n
    return {"area": A_tot, "centroid": cg, "ref_point": ref, "normal": n, "F": F, "M": M, "N": N, "Q_vec": Qv,
            "method": "spannungsintegral", "F_stress": F, "M_stress": M, "bolts": False,
            "Q": float(np.linalg.norm(Qv)), "M_t": Mt, "M_b_vec": Mb, "M_b": float(np.linalg.norm(Mb)), "n_nan": 0}


# ------------------------------------------------------------------------------------------------ Speichern/Laden
def _json_ok(x):
    """Wörterbuch/Liste für JSON: Arrays → Listen, NaN/Inf → None, numpy-Zahlen → Python."""
    if isinstance(x, dict):
        return {str(k): _json_ok(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_ok(v) for v in x]
    if isinstance(x, np.ndarray):
        return _json_ok(x.tolist())
    if isinstance(x, (np.floating, float)):
        return None if not math.isfinite(float(x)) else float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


def _lf_dict(lf):
    return dict(nummer=lf.nummer, name=lf.name, zeit_s=lf.zeit_s, ram_mb=lf.ram_mb, hinweise=list(lf.hinweise),
                verlauf=_json_ok(lf.verlauf), konvergenz=_json_ok(lf.konvergenz))


def _teile(pf, n):
    """Programmgrößen eines Schritts → (Zahlenfelder (n,)/(n,3) als float32, Rest für JSON)."""
    arr, rest = {}, {}
    for k, v in pf.items():
        a = v if isinstance(v, np.ndarray) else None
        if a is not None and a.ndim >= 1 and len(a) == n and a.dtype.kind in "fiub":
            arr[k] = a.astype(np.float32) if a.dtype.kind == "f" else a
        else:
            rest[k] = _json_ok(v)
    return arr, rest


# OP2 (Speicher): Größen, die sich aus Spannungs- bzw. Dehnungstensor (und ν je Knoten) ableiten lassen – nicht speichern,
# beim Laden mit frd_lesen.programm_felder neu bilden. P18 (17 597 Knoten, 36 Ausgabezeitpunkte): ≈ 40 MB → Doku 51 § 11.6
_ABGELEITET_S = ("nodal_stress_vm", "nodal_stress_wp", "nodal_stress_p1", "nodal_stress_p2", "nodal_stress_p3",
                 "nodal_stress_gdh")
_ABGELEITET_E = ("nodal_strain_vm", "nodal_strain_wp", "nodal_strain_p1", "nodal_strain_p2", "nodal_strain_p3")


def _ohne_abgeleitete(arr):
    """Ableitbare Felder aus `arr` entfernen (nur wenn der ganze Tensor da ist). Rückgabe: Liste der entfernten Namen."""
    from src.praezise.frd_lesen import _DEHNUNG, _SPANNUNG
    weg = []
    for tensor, abg in ((_SPANNUNG, _ABGELEITET_S), (_DEHNUNG, _ABGELEITET_E)):
        if all(k in arr for k in tensor):
            for k in abg:
                if k in arr:
                    del arr[k]
                    weg.append(k)
    return weg


def _abgeleitete_bilden(pf, weg, nu):
    """Beim Laden: die beim Speichern weggelassenen Felder `weg` aus den gespeicherten Tensoren neu bilden."""
    if not weg:
        return
    from types import SimpleNamespace
    from src.praezise import frd_lesen as F
    S = np.stack([pf[k] for k in F._SPANNUNG], axis=1) if all(k in pf for k in F._SPANNUNG) else None
    E = None
    if all(k in pf for k in F._DEHNUNG):
        E = np.stack([pf[k] for k in F._DEHNUNG], axis=1) / 100.0
        E[:, 3:] *= 0.5                                            # technische Gleitung → Tensor
    z = SimpleNamespace(u=pf.get("displacements"), S=S, E=E, PEEQ=None, EP=None, kontakt={}, reaktionen={})
    neu = F.programm_felder(z, nu=nu)
    for k in weg:
        if k in neu:
            pf[k] = neu[k]


def _gleicher_stand(a, b):
    """Zwei Programmgrößen-Sätze desselben Zeitpunkts (Inkrement am Schrittende = Schrittergebnis)."""
    if a is b:
        return True
    if a.get("zeit") is None or a.get("zeit") != b.get("zeit") or a.get("schritt") != b.get("schritt"):
        return False
    ua, ub = a.get("displacements"), b.get("displacements")
    return ua is not None and ub is not None and np.array_equal(np.asarray(ua), np.asarray(ub))


def _nu_knoten(auftrag, netz):
    nu = np.zeros(len(netz.knoten))
    for t, b in enumerate(auftrag.bauteile):
        nu[np.unique(netz.tets[netz.tet_teil == t])] = b.werkstoff.nu
    return nu


def speichern(erg, ordner, pruefsumme=None):
    """Exact-Ergebnis komprimiert in `ordner` ablegen: `ergebnis.json` (Auftrag, Zeiten, Hinweise, Verlauf, Konvergenz,
    Nicht-Zahlenfelder), `netz.npz`, `felder_lf<k>_s<j>.npz` je Lastfall und Schritt (Zahlenfelder als float32,
    Genauigkeit 6·10⁻⁸ relativ), bei `inkremente = alle` auch `…_i<j>`. Rückgabe: Gesamtgröße in Byte."""
    os.makedirs(ordner, exist_ok=True)
    for f in os.listdir(ordner):                                   # alte Dateien dieses Ergebnisses ersetzen
        if f == "ergebnis.json" or f == "netz.npz" or (f.startswith("felder_") and f.endswith(".npz")):
            os.remove(os.path.join(ordner, f))
    n = len(erg.netz.knoten)
    erg.netz.speichern(os.path.join(ordner, "netz.npz"))
    meta = dict(format=FORMAT, pruefsumme=pruefsumme, auftrag=erg.auftrag.als_dict(), zeiten=_json_ok(erg.zeiten),
                hinweise=list(erg.hinweise), netz_info=_json_ok(erg.netz_info), lastfaelle=[], dateien={})
    for nr, lf in sorted(erg.lastfaelle.items()):
        d = _lf_dict(lf)
        d["schritte"], d["inkremente"] = [], []
        gespeichert = []                                           # OP2: (pf, Eintrag) – Inkrement = Schrittende nur einmal
        for art, liste in (("s", lf.schritte), ("i", lf.inkremente)):
            for j, pf in enumerate(liste):
                gleich = next((e for q, e in gespeichert if _gleicher_stand(q, pf)), None) if art == "i" else None
                if gleich is not None:
                    d["inkremente"].append(dict(gleich))
                    continue
                arr, rest = _teile(pf, n)
                weg = _ohne_abgeleitete(arr)                       # OP2: aus den Tensoren ableitbar → beim Laden neu
                dat = f"felder_lf{nr}_{art}{j}.npz"
                np.savez_compressed(os.path.join(ordner, dat), **arr)
                eintrag = dict(datei=dat, rest=rest, abgeleitet=weg)
                d["schritte" if art == "s" else "inkremente"].append(eintrag)
                gespeichert.append((pf, eintrag))
        meta["lastfaelle"].append(d)
    with open(os.path.join(ordner, "ergebnis.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, allow_nan=False)
    return sum(os.path.getsize(os.path.join(ordner, f)) for f in os.listdir(ordner))


def _wiederherstellen(eintrag, ordner):
    pf = {}
    with np.load(os.path.join(ordner, eintrag["datei"])) as d:
        for k in d.files:
            a = d[k]
            pf[k] = a.astype(np.float64) if a.dtype.kind == "f" else a
    for k, v in (eintrag.get("rest") or {}).items():
        pf[k] = v
    if "converged" not in pf:
        pf["converged"] = True
    return pf


def laden(ordner):
    """Gespeichertes Exact-Ergebnis lesen: (PraeziseErgebnis, Prüfsumme der Projektdaten beim Speichern). Wirft bei
    fehlenden Dateien oder fremdem Format `ValueError` mit Text."""
    from src.praezise.auftrag import Auftrag
    from src.praezise.inp_schreiben import Netz
    from src.praezise.rechnung import LastfallErgebnis, PraeziseErgebnis
    pfad = os.path.join(ordner, "ergebnis.json")
    if not os.path.isfile(pfad):
        raise ValueError("Keine gespeicherte Exact-Rechnung im Projekt.")
    with open(pfad, encoding="utf-8") as f:
        meta = json.load(f)
    if int(meta.get("format", 0)) > FORMAT:
        raise ValueError(f"Die Exact-Rechnung wurde mit einer neueren Programmversion gespeichert (Format "
                         f"{meta.get('format')}, bekannt bis {FORMAT}).")
    netz = Netz.laden(os.path.join(ordner, "netz.npz"))
    auftrag = Auftrag.aus_dict(meta["auftrag"])
    nu_grund = _nu_knoten(auftrag, netz)
    lfs = {}
    from src.praezise.auftrag import auftrag_fuer_lastfall
    for d in meta["lastfaelle"]:
        geladen = {}                                               # OP2: gleiche Datei (Inkrement = Schrittende) einmal lesen
        a_lf = auftrag_fuer_lastfall(auftrag, int(d["nummer"]))   # MS2: Querdehnzahl der Werkstoffe dieses Lastfalls
        nu = nu_grund if a_lf is auftrag else _nu_knoten(a_lf, netz)

        def holen(e):
            if e["datei"] not in geladen:
                pf = _wiederherstellen(e, ordner)
                _abgeleitete_bilden(pf, e.get("abgeleitet"), nu)
                geladen[e["datei"]] = pf
            return geladen[e["datei"]]
        sch = [holen(e) for e in d["schritte"]]
        ink = [holen(e) for e in d["inkremente"]]
        lfs[int(d["nummer"])] = LastfallErgebnis(
            nummer=int(d["nummer"]), name=d["name"], felder=sch[-1], schritte=sch, zeit_s=d["zeit_s"] or 0.0,
            ram_mb=d["ram_mb"] or 0.0, hinweise=list(d["hinweise"]), inkremente=ink, verlauf=d["verlauf"],
            konvergenz=d["konvergenz"])
    try:                                                           # EX6 (N198): ältere Ergebnisse – Kontaktgrößen auch auf
        from src.praezise import kontakt as KT                     # dem Gegenstück (einmal, markierte Knoten)
        vorb = None
        for lf in lfs.values():
            for pf in {id(x): x for x in list(lf.schritte) + list(lf.inkremente)}.values():
                if pf.get("nodal_contact_pressure") is not None and KT.UEBERTRAGEN_FELD not in pf:
                    vorb = KT.gegenseite_vorbereiten(netz, auftrag) if vorb is None else vorb
                    KT.auf_gegenseite(pf, netz, vorb)
    except Exception as e:                                          # noqa: BLE001 – Anzeige-Zusatz, Ergebnis bleibt nutzbar
        print(f"Kontaktgrößen nicht auf die Gegenseite übertragen: {e}")
    erg = PraeziseErgebnis(auftrag=auftrag, netz=netz, netz_info=meta.get("netz_info") or {},
                           lastfaelle=lfs, zeiten=meta.get("zeiten") or {}, ordner=None, hinweise=list(meta["hinweise"]))
    return erg, meta.get("pruefsumme")
