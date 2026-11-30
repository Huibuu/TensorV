"""
Voxel-Vorlauf für den Kontakt nach wahrem Abstand (PV1, Doku 51 § 10.12).

Der Rapid-Modus kennt den Kontaktverlauf des großen Gleitens Teilschritt für Teilschritt (Doku 25 § 19.10:
`results["contact"]["teilschritte"]`, `["ereignisse"]`). Exact findet dieselben Stellen sonst erst im Nachhinein über die
Spaltprüfung (Doku 51 § 10.5a) und braucht dafür weitere Durchläufe. Hier wird aus dem Voxel-Lauf der Ablauf der Kontakt-
Ereignisse (`InpSchreiber.kontakt_ablauf`) **vor dem ersten Durchlauf** gesetzt:

* `vorlauf_noetig(auftrag)`  – Wegvorgabe über einen Kontakt mit Abheben/Gleiten bzw. Kontakt-Option „großes Gleiten“
* `aus_ergebnis(results, R)` – Teilschritte, Ereignisse und Vergleichswerte aus einem Rapid-Ergebnis (JSON-fähig, im
                               Modellsystem); `rechne_vorlauf(projekt)` rechnet den Rapid-Modus dafür ohne Fenster
* `ablauf_aus_vorlauf(...)`  – Übersetzung Voxel → Ablauf (UMKEHREN an Kanten, ADD beim Abschnappen)
* `vergleich_hinweise(...)`  – Kontaktkraft des Vorlaufs neben der Exact-Rechnung, Hinweis über 15 %

Die Spaltprüfung und `rechnung.KONTAKT_DURCHLAEUFE` bleiben als Sicherung: ein falscher Vorschlag führt zum heutigen
Ablauf (weitere Durchläufe), nie zu einem schlechteren.
"""
import math

import numpy as np

from src.praezise import kontakt as KT

RESERVE_MM = 0.0        # Rollentausch ohne Vorhalt am Zeitpunkt „Kante erreicht“ (Kontaktort 2 Voxel vor der Kante): zu früh verfälscht
                        # Werte unbemerkt (0,5 mm: Nutzerprojekt Schritt 3–5, Doku 33 „PV1“ Nr. 14), zu spät findet die Spaltprüfung
ADD_RESERVE_MM = 0.0    # Abschnappen: Fläche ab dem letzten Teilschritt vor dem Sprung wieder ein (früher misst die Nebenseite
                        # beim Gleiten über die hintere Kante gegen die Verlängerung der Fläche – der Fehler, den PK1 behebt)
NORMAL_GRAD = 20.0      # Programmfläche: Normale höchstens 20° von der Kontaktnormale
RUECKKEHR_GRAD = 10.0   # Pendeln: der Kontakt kehrt auf die Fläche zurück, wenn die Normale wieder höchstens 10° abweicht (beim
                        # Abrollen über eine 30°-Kante liegt sie dazwischen, ≈ 15° von beiden – Nutzerprojekt, Doku 33 „PV1“ Nr. 12)
KANTE_VOXEL = 2.0       # „Kante erreicht“: kraftgewichteter Kontaktort der Hauptseite höchstens 2 Voxel von der Kante
KANTE_VOXEL_RUNDUNG = 1.0   # … mit fein vernetzter Kontaktrundung (Netz.kontakt_rundungen, EX6): mit 2 Voxeln kam der Tausch zu
                        # früh – Schnapphaken Grob/Mittel Kraftspitze Fx 14,9 statt ≈ 3 N bei Zeit 0,54; mit 1 Voxel keine Spitze.
                        # Am groben Suite-Netz P18 machte 1 Voxel die Rechnung 3,7-mal so lang (2 130 statt 573 s), Doku 33 „EX6“ Nr. 31–32
FLAECHE_VOXEL = 5.0     # Kontaktort höchstens 5 Voxel (bzw. 2 Elemente) von der Programmfläche entfernt
ADD_VOXEL = 3.0         # Abschnappen: abgeschaltete Fläche, deren Kante höchstens 3 Voxel vom Kontaktort nach dem Sprung liegt
ABSCHNAPP_GRAD = 45.0   # Sprung gilt als Abschnappen, wenn die Kontaktnormale danach mehr als 45° von der davor abweicht
VERGLEICH_GRENZE = 0.15  # Hinweis, wenn Exact und Vorlauf mehr als 15 % voneinander abweichen
VERGLEICH_BODEN = 0.05  # … und der Wert über 5 % des größten Werts aller Schritte liegt (sonst Rauschen um null)


# ---------------------------------------------------------------------------------------------- Bedingung, Gleitweg
def _bauteile_der_rb(auftrag, r):
    teile = {auftrag.flaechen[n].bauteil for n in r.flaechen if 0 <= n < len(auftrag.flaechen)}
    if r.bauteil is not None:
        teile.add(int(r.bauteil))
    return teile


def _wegvorgaben(auftrag):
    """[(Bauteile, Vektor bzw. Betrag (mm), bc)] der aktiven Wegvorgaben (Verschiebung in mm)."""
    out = []
    for r in auftrag.randbedingungen:
        if not r.aktiv or r.typ != "displacement" or r.wert is None or r.wert == "":
            continue
        try:                                               # freie Richtung (None) bewegt nichts
            w = [0.0 if x is None else x for x in r.wert] if isinstance(r.wert, (list, tuple)) else r.wert
            v = np.asarray(w, dtype=float).ravel()
        except (TypeError, ValueError):
            continue
        if v.size not in (1, 3) or not np.all(np.isfinite(v)):
            continue
        out.append((_bauteile_der_rb(auftrag, r), v, r.als_bc()))
    return out


def vorlauf_noetig(auftrag):
    """Vorlauf nur bei Kontakt mit Abheben/Gleiten (reibungsfrei, Reibung), wenn eine Wegvorgabe ein Bauteil eines solchen
    Kontakts bewegt (das andere nicht gleich) oder der Kontakt die Option „großes Gleiten möglich“ trägt. Hertz (P14) und
    Überlappstoß (P16, Kraft) → nein."""
    weg = _wegvorgaben(auftrag)
    for k in auftrag.kontakte:
        if k.art not in ("frictionless", "frictional"):
            continue
        if getattr(k, "gleit_gross", False):
            return True
        a = [float(np.linalg.norm(v)) for t, v, _ in weg if k.bauteil_a in t and k.bauteil_b not in t]
        b = [float(np.linalg.norm(v)) for t, v, _ in weg if k.bauteil_b in t and k.bauteil_a not in t]
        if any(x > 0.0 for x in a + b):
            return True
    return False


GLEIT_ANTEIL = 0.5      # Vorlauf nur, wenn der Weg quer zur Druckrichtung mehr als die halbe Elementkante der Nebenseite ist


def gleiten_moeglich(paare, auftrag):
    """Nach dem Vernetzen: bewegt eine Wegvorgabe ein Bauteil eines Paars mit Abheben/Gleiten **entlang** der Kontaktfläche?
    Mit ebener Seite (Druckrichtung `Paar.normale`) zählt nur der Weg quer dazu (> GLEIT_ANTEIL·h_Neben); O-Ring P20 drückt
    senkrecht zusammen → nein. Sind beide Seiten gekrümmt (Schnapphaken), gilt jeder Weg (vorsichtig: ja)."""
    from src.bc_arten import schritt_faktor
    weg = _wegvorgaben(auftrag)
    n = len(auftrag.lastschritte)
    for p in paare:
        if p.art not in ("frictionless", "frictional"):
            continue
        teile = (p.neben_teil, p.haupt_teil)
        for t, v, bc in weg:
            if (teile[0] in t) == (teile[1] in t) or v.size != 3:
                continue                                    # beide oder keins bewegt; Betrag normal: senkrecht zur Fläche
            v = v * max(abs(float(schritt_faktor(bc, k, n))) for k in range(1, n + 1))
            nrm = np.asarray(p.normale, float)
            quer = v - (v @ nrm) * nrm if np.linalg.norm(nrm) > 0.5 else v
            if float(np.linalg.norm(quer)) > GLEIT_ANTEIL * float(p.h_neben):
                return True
    return False


def gleitweg_tabelle(auftrag):
    """Gleitweg über der Programmzeit: (Zeiten 0 … N, kumulierter Weg in mm) aus der größten Wegvorgabe an einem
    Kontaktbauteil (Vektor × Schrittfaktor, Weg = Summe |Δ|). Ohne Wegvorgabe None (dann gilt die Teilschrittweite des
    Vorlaufs, ≈ 1 Voxel). Muss mit den Lastschritten des Projekts gebildet werden (vor der Option „ein Schritt“)."""
    from src.bc_arten import schritt_faktor
    teile = {t for k in auftrag.kontakte if k.art in ("frictionless", "frictional") for t in (k.bauteil_a, k.bauteil_b)}
    n = len(auftrag.lastschritte)
    best = None
    for t, v, bc in _wegvorgaben(auftrag):
        if not t & teile:
            continue
        f = [0.0] + [float(schritt_faktor(bc, k, n)) for k in range(1, n + 1)]
        s = np.concatenate([[0.0], np.cumsum(np.abs(np.diff(f)) * float(np.linalg.norm(v)))])
        if best is None or s[-1] > best[-1]:
            best = s
    if best is None or best[-1] <= 0.0:
        return None
    return [float(x) for x in range(n + 1)], [float(x) for x in best]


# ---------------------------------------------------------------------------------------------- Ergebnis → Vorlauf
def _modell(v, R):
    if v is None:
        return None
    v = np.asarray(v, dtype=float)
    return [float(x) for x in (v if R is None else R.T @ v)]


def aus_ergebnis(results, R=None, lastfall=None, quelle=""):
    """Vorlauf-Daten (JSON-fähig) aus einem Rapid-Ergebnis: Teilschritte (Kurzbild je Kontakt), Ereignisse, Vergleichswerte
    je Lastschritt. Orte und Normalen vom Rahmen des Lösers (x' = R·x) ins Modellsystem. None ohne großes Gleiten."""
    if not results:
        return None
    R = None if R is None else np.asarray(R, dtype=float)
    if R is None and results.get("grid_R") is not None:
        R = np.asarray(results["grid_R"], dtype=float)
    if R is not None and np.allclose(R, np.eye(3)):
        R = None
    stufen = list(results.get("schritte") or []) + [results]
    teile, ereig, vergleich = [], [], []
    gross = False
    for k, r in enumerate(stufen, 1):
        c = r.get("contact") or {}
        gross = gross or bool(c.get("grosses_gleiten"))
        for t in c.get("teilschritte") or []:
            teile.append(dict(schritt=int(t["schritt"]), teil=int(t["teil"]), zeit=float(t["zeit"]),
                              h=float(t.get("h") or 0.0), sprung=float(t.get("sprung") or 0.0),
                              kontakte=[dict(b, ort=_modell(b.get("ort"), R), ort_gegen=_modell(b.get("ort_gegen"), R),
                                             normale=_modell(b.get("normale"), R)) for b in t.get("kontakte") or []]))
        for e in c.get("ereignisse") or []:
            ereig.append({k_: (_modell(v, R) if k_ in ("ort", "ort_gegen", "normale") else
                               (float(v) if isinstance(v, (np.floating, float)) else v)) for k_, v in e.items()})
        letzte = [t for t in (c.get("teilschritte") or [])]
        if letzte:
            for b in letzte[-1].get("kontakte") or []:
                vergleich.append(dict(schritt=k, seite=int(b["seite"]), gegen=int(b["gegen"]), kontakt=int(b["kontakt"]),
                                      normalkraft=float(b["normalkraft"]), reibkraft=float(b["reibkraft"]),
                                      flaeche=float(b["flaeche"])))
    if not gross or not teile:
        return None
    return _json(dict(quelle=quelle, lastfall=lastfall, schritte=len(stufen), teilschritte=teile, ereignisse=ereig,
                      vergleich=vergleich))


def _json(x):
    """JSON-fähig (Auftrag wird mit allow_nan=False geschrieben): NumPy → Python, NaN/∞ → None."""
    if isinstance(x, dict):
        return {str(k): _json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [_json(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(float(x)) else None
    return x


def fuer_lastfall(vorlauf, lf):
    """Vorlauf-Daten für Lastfall lf: Auftrag.vorlauf ist ein Vorlauf (Schlüssel „lastfall“ None = jeder Lastfall) oder
    {"je_lastfall": {"k": Vorlauf}} (Oberfläche: Ergebnis je Lastfall)."""
    if not vorlauf:
        return None
    if "je_lastfall" in vorlauf:
        return (vorlauf["je_lastfall"] or {}).get(str(lf))
    return vorlauf if vorlauf.get("lastfall") in (None, lf) else None


def gleitweg_setzen(vorlauf, auftrag):
    """Gleitweg-Tabelle (gleitweg_tabelle) in alle Vorlauf-Daten eintragen, die noch keine haben."""
    if not vorlauf:
        return
    for v in (vorlauf["je_lastfall"] or {}).values() if "je_lastfall" in vorlauf else [vorlauf]:
        if v is not None and "gleitweg" not in v:
            v["gleitweg"] = gleitweg_tabelle(auftrag)


def rechne_vorlauf(projektpfad, rueckmeldung=None, abbruch=None):
    """Rapid-Modus ohne Fenster (fem_api.Projekt, GPU) → Vorlauf-Daten oder None (kein großes Gleiten, Fehler)."""
    from src.fem_api import Projekt
    p = Projekt(projektpfad)
    try:
        if rueckmeldung is not None:
            rueckmeldung("Kontakt-Vorlauf: Rapid-Modus rechnet den Kontaktverlauf")
        e = p.loese(streng=False, abbruch=abbruch)
        return aus_ergebnis(e.daten, p._w._grid_R(), quelle="Vorlauf Rapid-Modus")
    finally:
        p.schliessen()


# ---------------------------------------------------------------------------------------------- Übersetzung
class _Haupt:
    """Hauptbauteil eines Exact-Paars in der Referenzlage: Dreiecke (Ecken), Außennormalen, Programmfläche je Dreieck,
    scharfe konvexe Kanten (wie die Spaltprüfung, Knick > 20°)."""

    def __init__(self, p, netz, auftrag):
        self.sp = KT.spalt_vorbereiten(p, netz, auftrag)
        X = netz.knoten
        ecken = self.sp.haupt_tri[:, :3]
        self.A, self.B, self.C = X[ecken[:, 0]], X[ecken[:, 1]], X[ecken[:, 2]]
        nv = np.cross(self.B - self.A, self.C - self.A) * self.sp.haupt_aussen[:, None]
        self.n = nv / np.maximum(np.linalg.norm(nv, axis=1), 1e-300)[:, None]
        self.fl = self.sp.haupt_fl
        self.kanten = KT._scharfe_kanten(self.sp, X)

    def flaeche(self, punkt, normale, tol):
        """Programmfläche nächst dem Punkt, deren Normale höchstens NORMAL_GRAD von `normale` (Außennormale des
        Hauptbauteils) abweicht und die höchstens tol mm entfernt ist; sonst -1."""
        if punkt is None or normale is None:
            return -1
        n = np.asarray(normale, float)
        n = n / max(np.linalg.norm(n), 1e-30)
        ok = self.n @ n >= math.cos(math.radians(NORMAL_GRAD))
        if not ok.any():
            return -1
        P = np.repeat(np.asarray(punkt, float)[None], int(ok.sum()), axis=0)
        d = np.linalg.norm(KT._naechster_punkt(P, self.A[ok], self.B[ok], self.C[ok]) - P, axis=1)
        j = int(np.argmin(d))
        return int(self.fl[ok][j]) if d[j] <= tol else -1

    def kanten_von(self, f):
        if not len(self.kanten["mitte"]):
            return np.zeros(0, np.int64)
        return np.nonzero((self.kanten["seiten"][0][2] == f) | (self.kanten["seiten"][1][2] == f))[0]

    def abstand_kante(self, punkt, j):
        """Abstand eines Punkts zur Dreieckskante j (Strecke)."""
        m, e, lk = self.kanten["mitte"][j], self.kanten["e"][j], self.kanten["lk"][j]
        v = np.asarray(punkt, float) - m
        s = float(np.clip(v @ e, -0.5 * lk, 0.5 * lk))
        return float(np.linalg.norm(v - s * e))

    def kante_naechst(self, punkt, f):
        """Nächste scharfe Kante der Fläche f (Index der Dreieckskanten auf derselben Linie: alle Kanten der Fläche f, die
        höchstens eine Kantenlänge von der nächsten entfernt in derselben Richtung liegen) → Liste von Kantenindizes."""
        js = self.kanten_von(f)
        if punkt is None or not len(js):
            return []
        d = np.array([self.abstand_kante(punkt, j) for j in js])
        j0 = js[int(np.argmin(d))]
        e0, m0 = self.kanten["e"][j0], self.kanten["mitte"][j0]
        # dieselbe Kante der Geometrie: parallel (≤ 10°) und auf der Linie durch j0 (Abstand ≤ 0,25·Kantenlänge)
        out = []
        for j in js:
            v = self.kanten["mitte"][j] - m0
            quer = float(np.linalg.norm(v - (v @ e0) * e0))
            if abs(float(self.kanten["e"][j] @ e0)) >= math.cos(math.radians(10.0)) and quer <= 0.25 * self.kanten["lk"][j0]:
                out.append(int(j))
        return out

    def abstand_kanten(self, punkt, js):
        return min((self.abstand_kante(punkt, j) for j in js), default=math.inf)


def _bild(t, p):
    """Kurzbild des Teilschritts t für das Exact-Paar p (Bauteile gleich, Reihenfolge egal); None ohne."""
    for b in t.get("kontakte") or []:
        if {int(b["seite"]), int(b["gegen"])} == {p.neben_teil, p.haupt_teil}:
            return b
    return None


def _haupt_ort(b, p):
    """(Kontaktort auf dem Hauptbauteil, Außennormale des Hauptbauteils) aus einem Kurzbild. Die Normale des Vorlaufs ist
    die der Gegenseite (`gegen`, Haken im Schnapphaken: (0,5; 0; 0,866) auf der Schräge)."""
    if b is None or b.get("normale") is None or not b.get("punkte"):
        return None, None
    n = np.asarray(b["normale"], float)
    if int(b["gegen"]) == p.haupt_teil:
        return b["ort_gegen"], n
    return b["ort"], -n


class _Zeit:
    """Programmzeit ↔ Gleitweg (Wegvorgabe) bzw. Teilschrittweite des Vorlaufs."""

    def __init__(self, tabelle, teile):
        self.T, self.s = (np.asarray(tabelle[0], float), np.asarray(tabelle[1], float)) if tabelle else (None, None)
        self.teile = teile

    def rate(self, T):
        """Gleitweg je Programmzeit im Lastschritt, in dem T liegt (mm je Einheit), > 0."""
        k = max(1, int(math.ceil(T - 1e-9)))
        if self.T is not None and k < len(self.T):
            r = self.s[k] - self.s[k - 1]
            if r > 1e-12:
                return float(r)
        z = sorted(t["zeit"] for t in self.teile if t["schritt"] == k)          # Teilschritt ≈ 1 Voxel Gleitweg
        h = next((t["h"] for t in self.teile if t["schritt"] == k and t.get("h")), 0.0)
        if len(z) >= 2 and h > 0:
            return float(h / max(np.median(np.diff(z)), 1e-9))
        return 1.0

    def zurueck(self, T, mm, nicht_vor):
        """Zeit `mm` Gleitweg vor T, nie vor den Anfang des Lastschritts von T (Lastschrittgrenzen haben Messwerte: ein zu
        früher Rollentausch verfälschte dort die Schräge, Doku 33 „PR6“ Nr. 13) und nie vor `nicht_vor`."""
        k = max(1, int(math.ceil(T - 1e-9)))
        return max(T - mm / self.rate(T), float(k - 1), nicht_vor)



def _k_tau(T):
    """Programmzeit → (Lastschritt k, Anteil τ): ganze Zeiten > 0 am Ende des Schritts (τ = 1), 0 am Anfang von Schritt 1."""
    m = int(round(T))
    if abs(T - m) < 1e-9:
        return (1, 0.0) if m == 0 else (m, 1.0)
    k = int(math.floor(T)) + 1
    return k, T - (k - 1)


def _stufe(T, stufen):
    """Option „ein Schritt“: Programmzeit der Lastschritte → Zeit des einen Schritts (= Laststufe, Doku 51 § 7.8)."""
    g = [0.0] + list(stufen)
    k = min(max(1, int(math.ceil(T - 1e-9))), len(stufen))
    tau = min(max(T - (k - 1), 0.0), 1.0)
    return g[k - 1] + tau * (g[k] - g[k - 1])


def ablauf_aus_vorlauf(vorlauf, paare, netz, auftrag, stufen=None):
    """Übersetzung Voxel-Ereignisse → Ablauf des Kontakts nach wahrem Abstand (InpSchreiber.kontakt_ablauf, erweitert um
    Ereignisse als feste Schrittgrenzen). Je Exact-Paar (Bauteile wie im Vorlauf):
      UMKEHREN  Flächenwechsel (Kontakt verlässt die Fläche endgültig – kehrt die Normale später zurück, zählt erst der
                letzte Wechsel) und Rollenwechsel mit der Kante des Hauptbauteils als Träger → die Fläche vor dem Ereignis
                (Normale und Ort VOR dem Ereignis). Zeitpunkt: erster Teilschritt, in dem der Kontaktort dieser Fläche ihre
                Kante (die dem Ort beim Ereignis nächste scharfe Kante) bis auf KANTE_VOXEL (mit Kontaktrundung KANTE_VOXEL_RUNDUNG) erreicht – der Flächenwechsel
                selbst erscheint im Voxel erst, wenn die Normale kippt –, abzüglich RESERVE_MM Gleitweg.
      ADD       Sprung mit kippender Normale (Abschnappen): abgeschaltete Flächen, deren Kante höchstens ADD_VOXEL vom
                Kontaktort nach dem Sprung liegt, ab dem letzten Teilschritt davor wieder ein.
    Der Durchlauf rechnet mit Ausgabe und Inkrementen je Inkrement wie bisher ab dem zweiten Durchlauf (feinere Inkremente
    um ein Ereignis brachten nichts, ein Inkrement je Schritt war zu grob, Doku 33 „PV1“ Nr. 7, 11–13).
    stufen: Option „ein Schritt“ – Laststufen; Zeiten werden auf den einen Schritt umgerechnet.
    Rückgabe: (Ablauf dict oder {} ohne Ereignis, Protokoll [dict je Ereignis])."""
    if not vorlauf or not paare:
        return {}, []
    teile = sorted(vorlauf.get("teilschritte") or [], key=lambda t: t["zeit"])
    ereig = sorted(vorlauf.get("ereignisse") or [], key=lambda e: e["zeit"])
    zeit = _Zeit(vorlauf.get("gleitweg"), teile)
    roh, protokoll = [], []
    kante_vox = KANTE_VOXEL_RUNDUNG if any(r.get("gegen") for r in getattr(netz, "kontakt_rundungen", None) or []) \
        else KANTE_VOXEL
    for p in paare:
        bilder = [(t, _bild(t, p)) for t in teile]
        bilder = [(t, b) for t, b in bilder if b is not None]
        if not bilder:
            continue
        hm = _Haupt(p, netz, auftrag)
        h_vox = float(np.median([t["h"] for t, _ in bilder if t.get("h")] or [0.1]))
        tol_fl = max(FLAECHE_VOXEL * h_vox, 2.0 * float(p.h_haupt))
        cos_n = math.cos(math.radians(NORMAL_GRAD))

        def index(z):
            return next((i for i, (t, _) in enumerate(bilder) if abs(t["zeit"] - z) < 1e-9), None)

        def vorher(i):
            return bilder[i - 1][1] if i is not None and i > 0 else None
        umk = {}                                            # Fläche → (t_v, Ereignis, Kante)
        zurueckgestellt = {}                                # OP2: Fläche → letzter übergangener Wechsel (Pendeln)

        def eintragen(e, i, ort0, n_f, f):
            ort_e, _ = _haupt_ort(bilder[i][1], p)
            kante = hm.kante_naechst(ort_e if ort_e is not None else ort0, f)
            t_v = e["zeit"]
            if kante:                                       # erster Teilschritt auf f mit dem Kontaktort an der Kante
                for t, b in bilder[:i]:
                    o, n = _haupt_ort(b, p)
                    if (o is not None and float(n @ n_f) >= cos_n * np.linalg.norm(n)
                            and hm.abstand_kanten(o, kante) <= kante_vox * float(t.get("h") or h_vox)):
                        t_v = t["zeit"]
                        break
            if f not in umk or t_v < umk[f][0]:
                umk[f] = (t_v, e, kante)
        for e in ereig:
            if e["art"] not in ("flaechenwechsel", "rollenwechsel"):
                continue
            i = index(e["zeit"])
            if i is None:
                continue
            if e["art"] == "rollenwechsel" and int(e.get("traeger", -1)) != p.haupt_teil:
                continue                                    # Kante der Nebenseite trägt: Kante auf Fläche stimmt schon
            ort0, n0 = _haupt_ort(vorher(i), p)
            f = hm.flaeche(ort0, n0, tol_fl)
            if f < 0:
                protokoll.append(dict(art=e["art"], zeit=e["zeit"], paar=p.index, ergebnis="keine Programmfläche"))
                continue
            n_f = n0 / max(np.linalg.norm(n0), 1e-30)
            if e["art"] == "flaechenwechsel":
                # kehrt der Kontakt später auf die Fläche zurück (Pendeln am Übergang), zählt der letzte Wechsel
                zurueck = False
                cos_r = math.cos(math.radians(RUECKKEHR_GRAD))
                for t, b in bilder[i + 1:]:
                    o, n = _haupt_ort(b, p)
                    if n is not None and float(n @ n_f) >= cos_r * np.linalg.norm(n) and hm.flaeche(o, n, tol_fl) == f:
                        zurueck = True
                        break
                if zurueck:
                    protokoll.append(dict(art=e["art"], zeit=e["zeit"], paar=p.index, flaeche=f,
                                          ergebnis="Kontakt kehrt zurück – späterer Wechsel zählt"))
                    zurueckgestellt[f] = (e, i, ort0, n_f)          # OP2: Ersatz, falls kein späterer Wechsel von f kommt
                    continue
            eintragen(e, i, ort0, n_f, f)
            # Die Fläche jenseits derselben Kante wird NICHT mitgetauscht: beim Schnapphaken (P18) verfälschte das die
            # Rastfläche (W/P +32,7 %, Doku 33 „PV1“ Nr. 9); sie folgt mit ihrem eigenen Ereignis bzw. der Spaltprüfung
        # OP2: pendelt der Kontakt am Übergang zweier Flächen (P18: Schräge 7 ↔ Rastfläche 8 bei 1,45 … 1,59) und kommt
        # danach kein Wechsel von f mehr, der sich einer Fläche zuordnen lässt, zählt der letzte zurückgestellte Wechsel –
        # sonst fehlte der Tausch ganz, und erst die Spaltprüfung setzte ihn in einem zweiten Durchlauf (P18 4 346 statt
        # ≈ 1 700 s, Doku 33 „OP2“)
        cos_r = math.cos(math.radians(RUECKKEHR_GRAD))
        for f, (e, i, ort0, n_f) in zurueckgestellt.items():
            if f in umk:
                continue
            auf_f = [j for j, (t, b) in enumerate(bilder) if j > i and (lambda o, n: n is not None and o is not None
                     and float(n @ n_f) >= cos_r * np.linalg.norm(n) and hm.flaeche(o, n, tol_fl) == f)(*_haupt_ort(b, p))]
            j_letzt = auf_f[-1] if auf_f else i
            if j_letzt >= len(bilder) - 1:
                continue                                    # Kontakt bleibt bis zum Ende auf f: kein Tausch
            protokoll.append(dict(art=e["art"], zeit=e["zeit"], paar=p.index, flaeche=f,
                                  ergebnis="letzter zurückgestellter Wechsel zählt (kein späterer Wechsel der Fläche)"))
            eintragen(e, min(j_letzt + 1, len(bilder) - 1), ort0, n_f, f)
        aus = sorted(((t_v, f, e, kante) for f, (t_v, e, kante) in umk.items()), key=lambda x: x[0])
        vorig = 0.0
        for t_v, f, e, kante in aus:
            if not getattr(p, "tausch_erlaubt", True):     # EX1/E6: Nebenseite fest (starr/steifer/Vorgabe) – kein Tausch
                protokoll.append(dict(art=e["art"], zeit=e["zeit"], paar=p.index, flaeche=f,
                                      ergebnis="kein Tausch (Nebenseite fest)"))
                continue
            t_s = zeit.zurueck(t_v, RESERVE_MM, vorig)
            roh.append(dict(T=t_s, T_v=t_v, paar=p.index, flaeche=f, art="UMKEHREN", quelle=e["art"],
                            zeit_voxel=e["zeit"]))
            protokoll.append(dict(art=e["art"], zeit=e["zeit"], paar=p.index, flaeche=f, ergebnis="UMKEHREN",
                                  t_kante=t_v, t_s=t_s))
            vorig = t_s
        # Abschnappen: Sprung mit kippender Normale → abgeschaltete Flächen nahe dem Kontaktort wieder einschalten
        for e in ereig:
            if e["art"] != "sprung":
                continue
            i = index(e["zeit"])
            if i is None or i == 0:
                continue
            o1, n1 = _haupt_ort(bilder[i][1], p)
            _, n0 = _haupt_ort(vorher(i), p)
            if o1 is None or n0 is None:
                continue
            c = float(n1 @ n0) / max(np.linalg.norm(n1) * np.linalg.norm(n0), 1e-30)
            if c > math.cos(math.radians(ABSCHNAPP_GRAD)):
                continue
            for x in [x for x in roh if x["paar"] == p.index and x["art"] == "UMKEHREN" and x["T"] < e["zeit"]]:
                d = hm.abstand_kanten(o1, hm.kanten_von(x["flaeche"]))
                if d > ADD_VOXEL * float(bilder[i][0].get("h") or h_vox):
                    protokoll.append(dict(art="sprung", zeit=e["zeit"], paar=p.index, flaeche=x["flaeche"],
                                          ergebnis=f"Kante {d:.3g} mm entfernt – bleibt aus"))
                    continue
                t_v = float(e.get("zeit_vorher", bilder[i - 1][0]["zeit"]))
                t_s = zeit.zurueck(t_v, ADD_RESERVE_MM, x["T"] + 1e-6)
                roh.append(dict(T=t_s, T_v=t_v, paar=p.index, flaeche=x["flaeche"], art="ADD", quelle="sprung",
                                zeit_voxel=e["zeit"]))
                protokoll.append(dict(art="sprung", zeit=e["zeit"], paar=p.index, flaeche=x["flaeche"], ergebnis="ADD",
                                      t_s=t_s))
    if not roh:
        return {}, protokoll
    ereignisse = []
    for x in sorted(roh, key=lambda x: x["T"]):
        k, tau = _k_tau(_stufe(x["T"], stufen) if stufen is not None else x["T"])
        ereignisse.append((k, round(tau, 9), x["paar"], x["flaeche"], x["art"]))
    return {"je_flaeche": {x["paar"] for x in roh}, "ereignisse": ereignisse, "vorlauf": True}, protokoll


def ablauf_text(ablauf, auftrag):
    """Kurztext der übernommenen Ereignisse für den Hinweis."""
    teile = []
    for k, tau, i, f, art in ablauf.get("ereignisse", ()):
        kt = auftrag.kontakte[i]
        name = f"„{auftrag.bauteile[kt.bauteil_a].name}“ ↔ „{auftrag.bauteile[kt.bauteil_b].name}“"
        teile.append(f"{name} Fläche {f + 1} ab Zeit {(k - 1) + tau:.3g} "
                     + ("Nebenseite (Rollentausch an der Kante)" if art == "UMKEHREN" else "wieder im Kontakt"))
    return "; ".join(teile)


# ---------------------------------------------------------------------------------------------- Vergleichswerte
def vergleich(vorlauf, schritte, paare):
    """Kontaktkraft des Vorlaufs je Programmschritt neben der Exact-Rechnung: Betrag der resultierenden Kontaktkraft des Paars
    (Exact: Summe der Kontaktkräfte von CalculiX je Paar einschließlich der umgekehrten Paare, `contact_summary["kraft"]`;
    Vorlauf: √(Normalkraft² + Reibkraft²) am Ende des Lastschritts). Normal- und Reibkraft getrennt sind nach einem Rollentausch
    nicht vergleichbar (Zerlegung an der Normale des Paars: P18 Reibkraft +37 %), das Druckintegral über beide Seiten ebenso nicht
    (Nutzerprojekt 3 592 statt ≈ 3 N), die Kontaktfläche von CalculiX misst etwas anderes als die tragende Fläche des Vorlaufs
    (P18 0,046 gegen 0,948 mm²; Doku 33 „PV1“ Nr. 9, 16). Rückgabe: Liste dict(schritt, paar, groesse, voxel, praezise,
    abweichung) – abweichung None, wenn ein Wert fehlt oder beide unter VERGLEICH_BODEN des größten Werts liegen."""
    if not vorlauf or not schritte:
        return []
    out = []
    v = vorlauf.get("vergleich") or []
    for p in paare:
        vs = {x["schritt"]: x for x in v if {x["seite"], x["gegen"]} == {p.neben_teil, p.haupt_teil}}
        if not vs:
            continue
        zeilen = []
        for pf in schritte:
            k = int(pf.get("schritt", 0))
            x = vs.get(k)
            if x is None:
                continue
            z = ((pf.get("contact_summary") or [])[p.index:p.index + 1] or [None])[0] or {}
            fv = math.hypot(*(float(x[g]) if x.get(g) is not None else math.nan for g in ("normalkraft", "reibkraft")))
            fp = float(np.linalg.norm(z["kraft"])) if z.get("kraft") is not None else math.nan
            zeilen.append(dict(schritt=k, paar=p.index, groesse="Kontaktkraft", voxel=fv, praezise=fp))
        m = max([abs(z[g]) for z in zeilen for g in ("voxel", "praezise") if math.isfinite(z[g])] + [0.0])
        for z in zeilen:
            gross = max([abs(z[g]) for g in ("voxel", "praezise") if math.isfinite(z[g])] + [0.0])
            z["abweichung"] = (None if not (math.isfinite(z["praezise"]) and math.isfinite(z["voxel"]))
                               or m <= 0 or gross <= VERGLEICH_BODEN * m else (z["praezise"] - z["voxel"]) / gross)
        out += zeilen
    return out


def vergleich_hinweise(zeilen, auftrag):
    """Hinweis „Rapid und Exact weichen ab“, wenn die Kontaktkraft mehr als VERGLEICH_GRENZE abweicht."""
    ab = [z for z in zeilen if z.get("abweichung") is not None and abs(z["abweichung"]) > VERGLEICH_GRENZE]
    if not ab:
        return []
    teile = [f"Schritt {z['schritt']} {z['groesse']} Exact {z['praezise']:.4g} / Rapid {z['voxel']:.4g} "
             f"({100 * z['abweichung']:+.0f} %)" for z in ab[:6]]
    return [f"Rapid und Exact weichen beim Kontakt ab (mehr als {100 * VERGLEICH_GRENZE:.0f} %): " + "; ".join(teile)
            + (f" und {len(ab) - 6} weitere" if len(ab) > 6 else "")
            + ". Der Rapid-Modus rechnet die Kontaktzone auf Voxeln (Stufen, weicher Kontakt) – bei großen Unterschieden "
              "Netz an der Kontaktfläche und Lastschritte prüfen."]
