"""Ablauf einer Exact-Rechnung ohne Qt (PR2, Doku 51 § 2.2 und § 5).

Auftrag + Geometrie → Arbeitsordner (auftrag.json, modell.brep) → Vernetzer im eigenen Prozess (netz.npz, netz_info.json)
→ je Lastfall eine .inp und ein ccx-Lauf → Ergebnis je Lastfall und Schritt: Felder mit den Schlüsseln von
`computed_results` (frd_lesen.programm_felder) und die Lagerreaktionen je Lager (Kraft und Moment um den
Flächenschwerpunkt bzw. Gelenkpunkt, Reihenfolge der Lager wie im Projekt).

`rechne` blockiert den Aufrufer (Oberfläche: Hintergrundfaden, PR7); Fortschritt über `rueckmeldung(Fortschritt)`,
Abbruch über `abbruch()` → True (beendet den laufenden Prozess). Bei Fehler bleibt der Arbeitsordner stehen
(`RechnungFehler.ordner`).

Nichtlinear (PR4, Doku 51 § 7): je Lastfall Zwischenergebnisse je Schritt (`schritte`), auf Wunsch je Inkrement
(`inkremente`), Kraft-Weg-Verlauf (`verlauf`: Lagerkräfte, Weg und Kraft je Last/Verschiebung), Konvergenzangaben.
Konvergiert eine Rechnung nicht, nennt die Meldung Lastfall, Schritt und erreichten Lastanteil, den Ort (Knoten mit der
größten Restkraft: Bauteil, Fläche, Randbedingung), die vermutete Ursache und die Abhilfe; das bis dahin konvergierte
Ergebnis steht in `RechnungFehler.teil`. Hinweise: plastische Dehnung über dem Ende der Kennlinie bzw. über der
Bruchdehnung (Feld „Auslastung plastische Dehnung“), große Verformungen ohne die Option, Temperatur außerhalb der Daten.
"""
import json
import math
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field, replace

import numpy as np

from src import starrkoerper as SK
from src.bc_arten import Art, LAGERARTEN, schritt_faktor
from src.praezise import ccx_lauf as C
from src.praezise import frd_lesen as F
from src.praezise import hyperelastik as H
from src.praezise import kontakt as KT
from src.praezise import vorlauf as VL
from src.praezise import waerme as W
from src.praezise.auftrag import (AuftragFehler, KONTAKT_INKREMENT, KONTAKT_UEBERSETZUNG, NL_INKREMENT_VERLAUF,
                                  UEBERSETZT, auftrag_fuer_lastfall, ein_schritt_setzen, ein_schritt_stufen,
                                  ein_schritt_zurueck, hat_lastfall_werkstoffe)
from src.praezise.inp_schreiben import (FEDER_TANGENTIAL, InpSchreiber, Netz, NichtUebersetzt, VERLAUF_FOLGESTART,
                                       VOR_ANTEIL, ist_nichtlinear)

GROSS_VERFORMUNG = 0.05          # Hinweis „große Verformungen einschalten“ ab u_max/Diagonale bzw. Dehnung 5 %
KONTAKT_NAEHE = 2.0              # EX1/E6: Abbruchort höchstens 2 Elementkanten von einer Kontaktfläche
WEICHER = 3.0                    # Nachgiebigkeit (Verschiebungszuwachs je Lastanteil) mehr als 3-fach → Traglast/Instabilität
PLASTISCH_BLEIBEND = 2e-5        # KP1 (N109): Hinweis „bleibende Verformung, Eigenspannungen“ ab 0,002 % plastischer Dehnung
#                                  (über dem Unterschwingen der hochgerechneten Knotenwerte, P18: PEEQ min −1,85e−5)
VM_UEBER_KURVE = 0.005           # PL1 (N53): Hinweis, wenn Von-Mises an Knoten mehr als 0,5 % über dem Ende der Kennlinie liegt


class RechnungFehler(RuntimeError):
    """Rechnung gescheitert: `meldung` (Titel, Ort, Ursache, Abhilfe), `ordner` (Arbeitsordner, behalten), `teil`
    (LastfallErgebnis bis zum letzten konvergierten Schrittende bzw. Inkrement oder None)."""

    def __init__(self, meldung, ordner=None, teil=None):
        super().__init__(meldung)
        self.meldung, self.ordner, self.teil = meldung, ordner, teil


@dataclass
class LastfallErgebnis:
    nummer: int
    name: str
    felder: dict                          # Programmgrößen des letzten Schritts (+ support_reactions)
    schritte: list                        # Programmgrößen je Lastschritt
    zeit_s: float = 0.0                   # ccx
    ram_mb: float = 0.0
    hinweise: list = field(default_factory=list)
    inkremente: list = field(default_factory=list)        # Programmgrößen je Inkrement (ausgabe.inkremente = "alle")
    verlauf: list = field(default_factory=list)           # Kraft-Weg je Ausgabezeitpunkt (verlauf_aus_dat)
    konvergenz: dict = field(default_factory=dict)        # inkremente, wiederholungen, iterationen


@dataclass
class PraeziseErgebnis:
    auftrag: object
    netz: Netz
    netz_info: dict
    lastfaelle: dict                      # Nummer → LastfallErgebnis
    zeiten: dict
    ordner: str | None = None
    hinweise: list = field(default_factory=list)

    def lastfall(self, nummer=None):
        return self.lastfaelle[nummer if nummer is not None else min(self.lastfaelle)]

    def gitter(self, lastfall=None, schritt=None, mittelung="knoten", inkrement=None):
        """Tet10-Netz (pv.UnstructuredGrid, QUADRATIC_TETRA) mit den Feldern unter den Anzeigenamen.

        mittelung (UK1, U46; Doku 51 § 11.9): "knoten" – Knotenwerte wie von CalculiX (über die anliegenden Elemente
        gemittelt, im Element quadratisch interpoliert); "element" – je Element ein Wert als Zellfeld unter demselben
        Namen: Spannungen/Dehnungen als Volumenmittel des Elements, Kontaktgrößen als Mittel ∫w dA/A über seine tragenden
        Außenseiten (kontakt.flaechen_element). Verschiebung und Kontaktstatus bleiben Knotenfelder.
        inkrement (XS1, N96): Index in `inkremente` – Felder dieses Inkrements statt des Schritts (Stellungen)."""
        lf = self.lastfall(lastfall)
        if inkrement is not None and 0 <= int(inkrement) < len(lf.inkremente):
            felder = lf.inkremente[int(inkrement)]
        else:
            felder = lf.felder if schritt is None else lf.schritte[int(schritt) - 1]
        g = F.pyvista_netz(self.netz.knoten, self.netz.tets, self.netz.tet_teil)
        g = F.felder_anhaengen(g, felder)
        if mittelung == "element":
            for name, w in elementfelder(self.netz, felder, self.auftrag).items():
                g.cell_data[name] = w
                if name in g.point_data:
                    del g.point_data[name]
        return g

    def werte_an(self, punkte, schluessel, lastfall=None, schritt=None):
        """Werte eines Knotenfelds (Schlüssel wie computed_results oder Komponente "ux"/"uy"/"uz") an Punkten
        (quadratische Formfunktionen, frd_lesen.Tet10Sonde); außerhalb des Netzes NaN."""
        lf = self.lastfall(lastfall)
        felder = lf.felder if schritt is None else lf.schritte[int(schritt) - 1]
        if schluessel in ("ux", "uy", "uz"):
            v = np.asarray(felder["displacements"])[:, "xyz".index(schluessel[1])]
        else:
            v = np.asarray(felder[schluessel], float)
        if getattr(self, "_sonde", None) is None:
            self._sonde = F.Tet10Sonde(self.netz.knoten, self.netz.tets)
        return self._sonde.werte(punkte, v)


TET10_MITTEL = np.array([-0.05] * 4 + [0.2] * 6)      # ∫N_i dV / V der Tet10-Formfunktionen (Ecken, Kantenmitten)
KNOTEN_BLEIBEN = ("displacements", "nodal_contact_status")


def elementfelder(netz, felder, auftrag=None):
    """UK1 (U46): Programmgrößen eines Schritts je Element (Anzeigename → (Zahl der Tetraeder,)): Volumenmittel des
    quadratisch interpolierten Knotenfelds (Ecken −1/20, Kantenmitten 1/5 – bei Knotenwerten, die im Element linear
    verlaufen wie die Spannungen von CalculiX, ist das das Mittel der vier Ecken); Kontaktgrößen über die Seiten auf den
    Kontaktflächen (kontakt.flaechen_element)."""
    tets = np.asarray(netz.tets)
    flaechen = sorted({int(n) for k in (getattr(auftrag, "kontakte", None) or [])
                       for n in list(k.flaechen_a or []) + list(k.flaechen_b or [])})
    out = {}
    for schl, name in F.ANZEIGE.items():
        if schl not in felder or schl in KNOTEN_BLEIBEN:
            continue
        w = np.asarray(felder[schl], float)
        if w.ndim != 1 or len(w) != len(netz.knoten):
            continue
        if schl.startswith("nodal_contact_"):
            out[name] = KT.flaechen_element(netz, flaechen, w, len(tets)) if flaechen else np.zeros(len(tets))
        else:
            out[name] = w[tets] @ TET10_MITTEL
    return out


def _zeit_bisher(st):
    """E10 (OP2): seit Beginn der Rechnung verstrichene Zeit (s) – das Zeitlimit gilt für die ganze Rechnung (alle
    Lastfälle, Durchläufe und Neustarts), nicht je CalculiX-Prozess."""
    t = getattr(st, "_t_start", None)
    return 0.0 if t is None else max(0.0, time.perf_counter() - t)


def _warte(lauf, abbruch):
    while lauf.laeuft:
        if abbruch is not None and abbruch():
            lauf.abbrechen()
            break
        time.sleep(0.05)
    return lauf.warte()


def _melde(rueck, phase, text, schritt=0, **mehr):
    if rueck is not None:
        rueck(C.Fortschritt(phase=phase, schritt=schritt, text=text, **mehr))


def _protokoll_rueckmeldung(rueck):
    """UK1: mit der Umgebungsvariablen FEM_FORTSCHRITT_PROTOKOLL=<Datei> jede Fortschrittsmeldung zusätzlich als JSON-Zeile
    anhängen (Messdaten für Restzeit und Dauer je Schritt, Doku 51 § 7.7); sonst `rueck` unverändert."""
    pfad = os.environ.get("FEM_FORTSCHRITT_PROTOKOLL")
    if not pfad:
        return rueck
    sperre = threading.Lock()

    def melden(f):
        try:
            d = {k: v for k, v in f.__dict__.items() if k != "zwischen_lesen"}
            d["uhr"] = time.time()
            with sperre, open(pfad, "a", encoding="utf-8") as datei:
                datei.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")
        except (OSError, TypeError, ValueError):
            pass
        if rueck is not None:
            rueck(f)
    return melden


def _abschneiden(quelle, ziel, enden):
    """Kopie einer ccx-Ausgabe bis zum Ende des letzten vollständigen Blocks: `enden` = Bytefolgen, nach deren letztem
    Vorkommen die Zeile noch zur Kopie gehört (ccx schreibt .frd und .dat während der Rechnung fort)."""
    try:
        with open(quelle, "rb") as f:
            b = f.read()
    except OSError:
        b = b""
    i = max((b.rfind(e) for e in enden), default=-1)
    if i < 0:
        b = b""
    else:
        j = b.find(b"\n", i + 1)
        b = b[:j + 1] if j >= 0 else b
    with open(ziel, "wb") as f:
        f.write(b)


class _Ordner:
    """Ordner mit `datei(name)` wie C.Arbeitsordner (für _lese_lastfall), ohne Anlegen und Aufräumen."""

    def __init__(self, pfad):
        self.pfad = pfad

    def datei(self, name):
        return os.path.join(self.pfad, name)


class Zwischenstand:
    """Felder eines fertigen Programmschritts schon während der Rechnung (UK1, U37; Doku 51 § 7.7). Aufruf → Programmgrößen
    des Schritts (wie `LastfallErgebnis.schritte[k − 1]`, mit Lagerreaktionen und Kontaktangaben) oder None.

    Liest Kopien der bis dahin geschriebenen .frd/.dat (bis zum letzten vollständigen Block) in einem eigenen Unterordner
    und wertet sie wie am Ende aus (_lese_lastfall, nur die Zeit am Ende des Schritts). Rechnet ccx nicht langsamer (eigener
    Prozess, die Kopie liest nur die Datei). Gültig, solange der Arbeitsordner besteht (bis zum Ende der Rechnung)."""

    def __init__(self, ao, job, lf, s, netz, nu, auftrag, schritt, ccx_zeit, durchlauf=1, vorspann=None):
        self.ao, self.job, self.lf, self.s, self.netz, self.nu, self.auftrag = ao, job, lf, s, netz, nu, auftrag
        self.schritt, self.ccx_zeit, self.durchlauf = int(schritt), float(ccx_zeit), int(durchlauf)
        self.vorspann = vorspann                 # UK2: (Quell-Job, m) eines Neustarts – Schritte bis m aus der Quelle

    def __call__(self):
        import copy
        import shutil
        import tempfile
        try:
            ordner = _Ordner(tempfile.mkdtemp(prefix="zwischen_", dir=self.ao.pfad))   # je Aufruf ein eigener Unterordner
        except OSError:
            return None
        try:
            _abschneiden(self.ao.datei(self.job + ".frd"), ordner.datei(self.job + ".frd"), (b"\n -3",))
            _abschneiden(self.ao.datei(self.job + ".dat"), ordner.datei(self.job + ".dat"), (b"\n\n", b"\n\r\n"))
            if self.vorspann:                    # Neustart: Netz und Schritte bis m aus dem früheren Lastfall
                for endung in (".frd", ".dat"):
                    os.replace(ordner.datei(self.job + endung), ordner.datei("roh" + endung))
                neustart_zusammensetzen(self.ao.datei(self.vorspann[0]), ordner.datei("roh"), ordner.datei(self.job),
                                        self.vorspann[1])
            s = copy.copy(self.s)
            s.hinweise = []
            try:
                sch, _, _ = _lese_lastfall(ordner, self.job, self.lf, s, self.netz, self.nu, self.auftrag,
                                           zeiten_ok=[self.ccx_zeit])
            except (ValueError, IndexError, KeyError):
                open(ordner.datei(self.job + ".dat"), "wb").close()   # .dat noch unvollständig: Felder ohne .dat-Summen
                sch, _, _ = _lese_lastfall(ordner, self.job, self.lf, s, self.netz, self.nu, self.auftrag,
                                           zeiten_ok=[self.ccx_zeit])
            return next((pf for pf in sch if pf["schritt"] == self.schritt), None)
        except (OSError, ValueError, IndexError, KeyError, RechnungFehler):
            return None
        finally:
            shutil.rmtree(ordner.pfad, ignore_errors=True)


def _zwischenstand_rueckmeldung(rueck, ao, job, lf, s, netz, nu, auftrag, durchlauf=1, vorspann=None):
    """Rückmeldung von ccx weiterreichen; ist Programmschritt k fertig und geschrieben, tragen alle folgenden Meldungen
    der Phase "rechnen" `zwischenstand` = k und `zwischen_lesen` (Zwischenstand) – die Anzeige lädt, wenn k größer ist als
    der zuletzt gezeigte Schritt; ältere Anzeigen übergehen die Felder (keine eigene Phase: das Fortschrittsfenster würde
    sonst seine Phasendauern zerstückeln). „Geschrieben“ gilt ab der ersten Zeile eines späteren ccx-Schritts bzw. „Job
    finished“ (ccx schreibt die Felder des Schrittendes nach der Meldung „convergence“)."""
    if rueck is None:
        return None
    z = {"k": 0, "lesen": None, "wartend": []}

    def melden(f):
        if f.phase == "rechnen":
            fertig = max(f.schritt_dauer) if f.schritt_dauer else 0
            if fertig > z["k"] and all(k != fertig for k, _ in z["wartend"]):
                z["wartend"].append((fertig, f.ccx_schritt))
            ende = f.text.strip().lower().startswith("job finished")
            for k, j in [(k, j) for k, j in z["wartend"] if ende or f.ccx_schritt > j]:
                z["wartend"].remove((k, j))
                if k > z["k"]:
                    z["k"], z["lesen"] = k, Zwischenstand(ao, job, lf, s, netz, nu, auftrag, k, j, durchlauf, vorspann)
            if z["k"]:
                f = replace(f, zwischenstand=z["k"], zwischen_lesen=z["lesen"])
        rueck(f)
    return melden


def vorab_pruefen(auftrag):
    """Vor dem Vernetzen: alles übersetzbar? Sonst NichtUebersetzt mit Liste (Doku 51 § 4.3)."""
    offen = [f"„{name}“: {('folgt mit ' + p) if s != 'nicht_moeglich' else 'nicht möglich'} – {g}"
             for name, s, p, g in auftrag.uebersetzbarkeit() if s != UEBERSETZT]
    if offen:
        raise NichtUebersetzt("Im Exact-Modus noch nicht möglich: " + "; ".join(offen))
    if W.hat_waerme(auftrag):                            # TM2: λ fehlt, Temperatur unbestimmt → vor dem Vernetzen melden
        fehler = W.befunde(auftrag)
        if fehler:
            raise AuftragFehler("Wärmerechnung: " + " ".join(fehler))
    for k in auftrag.kontakte:
        if KONTAKT_UEBERSETZUNG.get(k.art, ("",))[0] != UEBERSETZT:
            raise NichtUebersetzt(f"Kontakt {k.bauteil_a + 1} ↔ {k.bauteil_b + 1} ({k.art}) folgt mit PR6.")


REAKTION_RBN = 1.0         # RP1: Vorzeichen RF am Hilfsknoten → Kopplungskraft auf das Bauteil (gemessen, Doku 33 RP1)


def lagerreaktionen(schreiber, z, knoten, fext):
    """Lagerreaktionen je Lager: dict(key, anzeige, art, force [N], moment [N·mm] um den Bezugspunkt).

    ccx gibt als RF die innere Knotenkraft aus; die Reaktion ist RF − äußere Last am Knoten (fext, InpSchreiber.
    aeussere_kraefte). Die Reaktion eines Knotens mehrerer Lager wird nach deren Richtungen aufgeteilt (kleinste Norm,
    InpSchreiber.reaktions_aufteilung). Gelenk: Bezugs-/Drehknoten der starren Kopplung aus der .dat, abzüglich der
    Lasten auf der gekoppelten Fläche."""
    n0 = len(knoten)
    kn, R, Li = schreiber.reaktions_aufteilung()
    beitrag = np.zeros((len(kn), R.shape[1] if R.ndim == 3 else 0, 3))
    if len(kn):
        r = z["rf"][kn] - fext[kn]
        c = np.einsum("kmi,ki->km", np.linalg.pinv(np.transpose(R, (0, 2, 1))), r)
        beitrag = c[..., None] * R
    out = []
    for j, L in enumerate(schreiber.lager):
        c = np.asarray(L["bezug"], float)
        if "federn" in L:                                # elastisch: Federkraft auf das Bauteil −k·u (EX1/R8: normal k,
            kf = L["knoten"]                             # in der Fläche FEDER_TANGENTIAL·k)
            u_ = z["u"][kf]
            nr = L.get("normalen")
            if nr is None:
                f = -L["federn"][:, None] * u_
            else:
                un = np.einsum("ij,ij->i", u_, nr)[:, None] * nr
                f = -L["federn"][:, None] * (un + FEDER_TANGENTIAL * (u_ - un))
            M = np.cross(knoten[kf] - c, f).sum(axis=0)
        elif "dat_rbn" in L:                             # RP1 Fernpunkt nachgiebig
            # Kopplungskraft je Richtung = Federkraft der Messfeder, abgelesen am festen Knoten G (keine Gleichung dort; RF
            # an Flächen- oder Gleichungsknoten enthält die Umverteilung der verketteten Gleichungen, gemessen Doku 33 RP1)
            lam = np.zeros(6)
            for name, k in L["dat_rbn"]:
                lam[k] = REAKTION_RBN * float(np.asarray(z["dat"].get(name, [np.nan] * 3), float)[0])
            f, M = lam[:3], lam[3:]
        elif "dat_kraft" in L:                           # Gelenk: Bezugs- und Drehknoten der starren Kopplung (.dat)
            g = schreiber.starre_gruppe(L["dat_kraft"])
            g = g[g < n0]
            f = np.asarray(z["dat"].get(L["dat_kraft"], [np.nan] * 3), float) - fext[g].sum(axis=0)
            M = (np.asarray(z["dat"].get(L["dat_moment"], [np.nan] * 3), float)
                 - np.cross(knoten[g] - c, fext[g]).sum(axis=0))
        else:
            sel = Li == j
            f = (beitrag * sel[..., None]).sum(axis=1)[sel.any(axis=1)]
            M = np.cross(knoten[kn[sel.any(axis=1)]] - c, f).sum(axis=0)
        out.append({"key": L["schluessel"], "anzeige": L["anzeige"], "art": L["art"],
                    "force": [float(v) for v in np.atleast_2d(f).sum(axis=0)], "moment": [float(v) for v in M],
                    "bezug": [float(v) for v in c]})
    return out


def _mal(wert, f):
    """Wert einer Randbedingung (Zahl oder Vektor mit None) × Faktor; nicht lesbar → None."""
    try:
        if isinstance(wert, (list, tuple)):
            return [None if c is None else f * float(c) for c in wert]
        return f * float(wert)
    except (TypeError, ValueError):
        return None


def verlauf_aus_dat(bloecke, schreiber, n_schritte):
    """Kraft-Weg je Ausgabezeitpunkt (Schrittende bzw. jedes Inkrement) aus den Blöcken der .dat:
    [{"zeit", "schritt", "schrittzeit", "lager": {Gruppe: [Fx, Fy, Fz]}, "messstellen": [{"schluessel", "anzeige", "art",
    "weg": [ux, uy, uz] am Messknoten, "kraft": Summe RF der Fläche (vorgegebene Verschiebung) oder None, "vorgabe":
    Wert der Randbedingung × Lastfaktor, "faktor"}]}]. CalculiX rampt jede Last im Schritt linear vom alten auf den neuen
    Wert; der Lastfaktor zur Zeit t im Schritt k ist f(k−1) + (f(k) − f(k−1))·(t − k + 1)."""
    lager = set(schreiber.lager_gruppen())
    zeiten = sorted({b["zeit"] for b in bloecke})
    out = []
    for t in zeiten:
        bs = [b for b in bloecke if b["zeit"] == t]
        k = min(max(int(math.ceil(t - 1e-9)), 1), n_schritte)
        tau = min(max(t - (k - 1), 0.0), 1.0)
        e = {"zeit": t, "schritt": k, "schrittzeit": tau, "messstellen": [],
             "lager": {b["gruppe"]: b["werte"][0].tolist() for b in bs
                       if b["total"] and b["groesse"] == "force" and b["gruppe"] in lager}}
        for g in schreiber.verlauf:
            u = next((b["werte"][0].tolist() for b in bs if not b["total"] and b["gruppe"] == g["nset"].upper()), None)
            kraft = None
            if g["kraft_nset"]:
                kraft = next((b["werte"][0].tolist() for b in bs if b["total"] and b["gruppe"] == g["kraft_nset"].upper()),
                             None)
            f_alt = schritt_faktor(g["bc"], k - 1, n_schritte) if k > 1 else 0.0
            fak = f_alt + (schritt_faktor(g["bc"], k, n_schritte) - f_alt) * tau
            e["messstellen"].append(dict(schluessel=g["schluessel"], anzeige=g["anzeige"], art=g["art"], weg=u, kraft=kraft,
                                         vorgabe=_mal(g["bc"].get("value"), fak), faktor=fak, ort=g.get("ort")))
        out.append(e)
    return out


def _knoten_teile(netz, i):
    return sorted({int(t) for t in netz.tet_teil[np.any(netz.tets == i, axis=1)]})


def _knoten_flaechen(netz, i):
    return sorted(int(nr) for nr, tri in netz.flaechen_tri.items() if len(tri) and np.any(tri == i))


def ort_text(netz, auftrag, knoten_id):
    """Ort eines Knotens (Id wie in der .inp, 1-basiert) für Meldungen: Koordinaten, Bauteil, Fläche, Randbedingungen."""
    i = int(knoten_id) - 1
    if not 0 <= i < len(netz.knoten):
        return (f"Hilfsknoten {knoten_id} (Bezugs- oder Drehpunkt einer starren Kopplung/eines Gelenks bzw. Hilfsknoten "
                "einer Gleichung)")
    x = netz.knoten[i]
    teile = [auftrag.bauteile[t].name for t in _knoten_teile(netz, i) if t < len(auftrag.bauteile)]
    fl = _knoten_flaechen(netz, i)
    rb = [r.anzeige or r.art for r in auftrag.aktive_randbedingungen() if set(r.flaechen) & set(fl)]
    t = f"Knoten {knoten_id} bei ({x[0]:.4g}; {x[1]:.4g}; {x[2]:.4g}) mm"
    if teile:
        t += ", Bauteil " + ", ".join(f"„{n}“" for n in teile)
    if fl:
        t += ", Fläche " + ", ".join(str(n + 1) for n in fl)
    elif teile:
        t += ", im Inneren"
    if rb:
        t += " (" + ", ".join(f"„{n}“" for n in rb) + ")"
    return t


def kontakt_ursache(schreiber, auftrag, netz, i, am_rand):
    """PR6: (Ursache, Abhilfe), wenn der Knoten i (0-basiert) auf einer Kontaktfläche liegt – sonst None."""
    paare = getattr(schreiber, "paare", None) or []
    if not paare or not 0 <= i < len(netz.knoten):
        return None
    fl = set(_knoten_flaechen(netz, i))
    for p in paare:
        if fl & (set(p.flaechen_neben) | set(p.flaechen_haupt)):
            na, nb = auftrag.bauteile[p.neben_teil].name, auftrag.bauteile[p.haupt_teil].name
            frei = [f for f in getattr(schreiber, "federn_vor", []) if p.neben_teil in f["teile"] or p.haupt_teil in f["teile"]]
            if p.art == "frictional" and p.mu > 0:
                art = f"Reibung μ = {p.mu:g}: Haften und Gleiten wechseln an der Grenze μ·p"
            elif p.art == "no_separation":
                art = "ohne Abheben"
            else:
                art = "reibungsfrei"
            ursache = (f"Der Kontakt „{na}“ ↔ „{nb}“ ({art}) findet keinen Gleichgewichtszustand: Kontaktstellen öffnen und "
                       "schließen von Iteration zu Iteration"
                       + (", und das Bauteil ist ohne den Kontakt nicht gehalten (Starrkörperbewegung)" if frei else "")
                       + (" – oder die Reibkraft reicht nicht, und ein Bauteil gleitet ohne Halt weg" if p.art == "frictional"
                          else "") + ".")
            abhilfe = ("Last in mehrere Lastschritte teilen (zuerst den Kontakt mit kleiner Last schließen); prüfen, ob jedes "
                       "Bauteil auch nach dem Gleiten gehalten ist (Lager, Anschlag); Netz an den Kontaktflächen feiner; "
                       "Anfangsspalt in der Geometrie schließen.")
            return ursache, abhilfe
    return None


STAB_REL = 1e-3          # KT2: Hilfsfedern tragen mehr als 0,1 % der Last → nicht ausreichend gehalten (wie Rapid)


def _gruppe_knoten(netz, teile):
    return np.unique(netz.tets[np.isin(netz.tet_teil, list(teile))])


def _namen(auftrag, teile):
    return ", ".join(f"„{auftrag.bauteile[t].name}“" for t in teile)


def reibung_ursache(schreiber, auftrag, netz, k=1):
    """KT2: Bauteil (Gruppe über Verbund) ohne volle eigene Lagerung, nur über Kontakt mit EINER ebenen
    Kontaktrichtung n gehalten: hält der Kontakt die äußere Last im Schritt k überhaupt? Gleichgewicht F + N·n + T = 0 →
    N = −F·n, Querkraft T = |F − (F·n)·n|. Reibung: T > μ·N (größtes μ der Paare) → die Reibkraft reicht nicht;
    reibungsfrei/ohne Abheben: T > 0,1 % von |F|; N ≤ 0: die Last zieht das Bauteil vom Kontakt weg.
    Rückgabe (Titel, Ursache, Abhilfe) oder None (alles gehalten bzw. nicht entscheidbar, z. B. gekrümmte Kontaktfläche)."""
    federn = getattr(schreiber, "federn_vor", None) or []
    paare = getattr(schreiber, "paare", None) or []
    if not federn or not paare:
        return None
    try:
        f = np.asarray(schreiber.aeussere_kraefte(max(int(k), 1)), float)
    except Exception:                                   # noqa: BLE001 – nur Meldungstext
        return None
    n0_ = int(getattr(schreiber, "n0", len(netz.knoten)))
    k_teil = np.full(len(netz.knoten), -1, np.int64)
    for t in range(len(auftrag.bauteile)):
        k_teil[np.unique(netz.tets[netz.tet_teil == t])] = t
    hilf_teil = {}                                       # Lasten an Hilfsknoten (Fernpunkt-Last starr): Bauteil
    for g, ref, _rot in getattr(schreiber, "_starr", []) or []:
        kn_g = [int(x) for x in schreiber._nsets.get(g, []) if x < n0_]
        if kn_g and k_teil[kn_g[0]] >= 0:
            hilf_teil[int(ref)] = int(k_teil[kn_g[0]])
    for h_ in np.nonzero(np.abs(f[n0_:]).sum(axis=1) > 0)[0]:
        if int(h_) + n0_ not in hilf_teil:
            return None                                  # Last an einem Hilfsknoten ohne bekanntes Bauteil: nicht entscheidbar
    for fv in federn:
        if int(fv.get("frei", 0)) < 6:                   # teilweise gelagert: Lager tragen mit – nicht entscheidbar
            continue
        teile = set(int(t) for t in fv["teile"])
        ns, mus = [], []
        eben = True
        for p in paare:
            if (p.neben_teil in teile) == (p.haupt_teil in teile):
                continue
            n = np.asarray(p.normale, float)
            if float(np.linalg.norm(n)) < 0.5:
                eben = False
                break
            n = n / np.linalg.norm(n)
            ns.append(n if p.neben_teil in teile else -n)      # Druckrichtung auf diese Gruppe
            mus.append(float(p.mu or 0.0) if p.art == "frictional" else 0.0)
        if not eben or not ns:
            continue
        kn = _gruppe_knoten(netz, teile)
        F = f[kn[kn < len(f)]].sum(axis=0)
        for h_, t_ in hilf_teil.items():
            if t_ in teile and h_ < len(f):
                F = F + f[h_]
        # RK2: Bewertung und Meldung gemeinsam mit Rapid (starrkoerper.kontakt_haelt_nicht, gleicher Wortlaut)
        geh = SK.kontakt_haelt_nicht(F, ns, max(mus), _namen(auftrag, sorted(teile)))
        if geh:
            return geh
    return None


def stabilisierung_hinweise(schreiber, je, auftrag, netz):
    """KT2: Kraft der sehr weichen Hilfsfedern (inp_schreiben.STAB_FEDER) je Gruppe über alle Ausgabezeitpunkte
    gegen die Last (Summe der Beträge der äußeren Knotenkräfte bzw. der Kontakt-Normalkräfte, wie Rapid). Mehr als
    STAB_REL → „Bauteil nicht ausreichend gehalten“ (mit Ursache aus reibung_ursache), sonst Hinweis „seitlich nur durch
    Kontakt gehalten“. Schreibt pf["stabilization"] (wie Rapid: force, reference, parts)."""
    gruppen = [fv for fv in (getattr(schreiber, "federn_vor", None) or []) if fv.get("k_stab")]
    if not gruppen or not je:
        return []
    schlimm = {}                                         # Gruppe → (Anteil, Kraft, Last, Schritt)
    for pf in je:
        u = np.asarray(pf.get("displacements"), float)
        if u.ndim != 2 or not len(u):
            continue
        ref = float(pf.pop("_last_summe", 0.0))
        fn =sum(abs(float(c["normal_force"])) for c in (pf.get("contact_summary") or [])
                 if c and np.isfinite(c.get("normal_force", math.nan)))
        ref = max(ref, fn)
        f_ges = 0.0
        for i, fv in enumerate(gruppen):
            fs = float(np.linalg.norm(fv["k_stab"] * u[np.asarray(fv["knoten"], np.int64)], axis=1).sum())
            f_ges += fs
            q = fs / max(ref, 1e-30)
            if i not in schlimm or q > schlimm[i][0]:
                schlimm[i] = (q, fs, ref, int(pf.get("schritt", 1) or 1))
        pf["stabilization"] = {"force": f_ges, "reference": ref,
                               "parts": sorted({int(t) for fv in gruppen for t in fv["teile"]})}
    out = []
    for i, fv in enumerate(gruppen):
        if i not in schlimm:
            continue
        q, fs, ref, k = schlimm[i]
        namen = _namen(auftrag, fv["teile"])
        if q > STAB_REL:
            rb = reibung_ursache(schreiber, auftrag, netz, k)
            out.append(f"Bauteil nicht ausreichend gehalten – {namen}: die sehr weichen Hilfsfedern tragen {fs:.3g} N = "
                       f"{100 * q:.2g} % der Last (Grenze {100 * STAB_REL:g} %) – der Kontakt hält das Bauteil nicht in allen "
                       "Richtungen. Verschiebungen und Spannungen sind unzuverlässig."
                       + (f" Ursache: {rb[1]} Abhilfe: {rb[2]}" if rb else
                          " Abhilfe: ein Lager ergänzen (z. B. Gleitlager oder Anschlag) oder Verbund-/Reibkontakt verwenden."))
        else:
            out.append(f"{namen}: seitlich nur durch Kontakt gehalten (ohne eigene Lagerung in {fv['frei']} "
                       f"Richtung{'en' if fv['frei'] > 1 else ''}) – sehr weiche Hilfsfedern halten diese Richtungen; sie "
                       f"tragen {fs:.2g} N ({100 * q:.2g} % der Last), das Ergebnis ist dadurch nicht verfälscht.")
    return out


SPALT_ABHILFE = ("kleinere Lastinkremente beim Gleiten (mehr Lastschritte bzw. kleinere größte Schrittweite); scharfe "
                 "Kanten im Kontakt runden (echte Teile haben Radien, Zahnräder eine Kopfkantenrundung); Netz an der "
                 "Kontaktkante feiner (Exact: „Aus dem Rapid-Ergebnis verfeinern“).")


def spalt_hinweise(paare, je, netz, auftrag):
    """PK1: Hinweise der Spaltprüfung (Kontaktdruck über einem wahren Spalt > 0,1·h, mehr als KT.SPALT_ANTEIL der
    Kontaktkraft) je Kontaktpaar über alle Ausgabezeitpunkte `je` (Programmgrößen mit contact_summary)."""
    out = []
    alle = auftrag.ausgabe.inkremente == "alle"
    for p in paare:
        zs = [(pf, (pf.get("contact_summary") or [None] * (p.index + 1))[p.index] or {}) for pf in je]
        mit = [(pf, z) for pf, z in zs if z.get("spalt_anteil", 0.0) > KT.SPALT_ANTEIL]
        k = auftrag.kontakte[p.index]
        name = f"Kontakt „{auftrag.bauteile[k.bauteil_a].name}“ ↔ „{auftrag.bauteile[k.bauteil_b].name}“"
        umk = [(pf, u) for pf, z in zs for u in z.get("spalt_umgekehrt", ()) if u.get("spalt_anteil", 0.0) > KT.SPALT_ANTEIL]
        # EX4 (Entscheid): trägt am Ende eine Fläche des umgekehrten Paars (Rollentausch – die Kante trägt), ist
        # der Kontaktdruck an dieser scharfen Kante elastisch unbegrenzt und hängt vom Netz/Ablauf ab (Schnapphaken mit
        # scharfer Rastnase: 102 / 117 / 248 MPa je Rechnung bei gleicher Kraft 3,15 N; gerundet r 0,2 nach Hertz ≈ 60 MPa)
        if je:
            ende = max(je, key=lambda pf: float(pf.get("zeit") or 0.0))
            z_e = ((ende.get("contact_summary") or [None] * (p.index + 1))[p.index] or {})
            pr_e = ende.get("nodal_contact_pressure")
            kanten = []
            if pr_e is not None:
                pr_e = np.nan_to_num(np.asarray(pr_e, float))
                for u_ in z_e.get("spalt_umgekehrt", ()):
                    kn_ = netz.knoten_von([int(u_["flaeche"])])
                    if len(kn_) and float(pr_e[kn_].max()) > 0.0 and int(u_["flaeche"]) + 1 not in kanten:
                        kanten.append(int(u_["flaeche"]) + 1)
            if kanten:
                teil_ = auftrag.bauteile[p.haupt_teil].name
                out.append(f"{name}: Kontakt an einer scharfen Kante (Fläche {', '.join(map(str, kanten))} von „{teil_}“) – "
                           f"der Kontaktdruck dort ist nicht aussagekräftig (größter Druck {float(pr_e.max()):.3g} MPa): an "
                           "einer scharfen Kante wird er rechnerisch beliebig groß und hängt vom Netz ab. Kräfte, Lagerreaktionen "
                           "und Spannungen abseits der Kante sind davon kaum betroffen.\nAbhilfe: die Kante im CAD runden "
                           "(z. B. 0,2 mm) – dann ergibt sich ein endlicher, verlässlicher Kontaktdruck.")
        if umk:                                        # Rollentausch (Kontakt nach wahrem Abstand): eigenes Paar prüfen
            pf_u, u = max(umk, key=lambda x: x[1]["spalt_anteil"])
            # EX4 (N185/N187): sagen, WO es falsch ist – Schnapphaken: nur die Zwischenstellungen direkt nach dem Rollentausch
            # (Zeit 0,536: 11,5 N statt ≈ 3,4 N, Druck an einer Kante ohne Berührung), das Ende trägt ohne Spalt (3,15 N)
            ende = max(je, key=lambda pf: float(pf.get("zeit") or 0.0)) if je else None
            ende_gut = ende is not None and all(pf is not ende for pf, _u in umk) and not \
                ((ende.get("contact_summary") or [None] * (p.index + 1))[p.index] or {}).get("spalt_anteil", 0.0) > KT.SPALT_ANTEIL
            fn_u = ((pf_u.get("contact_summary") or [None] * (p.index + 1))[p.index] or {}).get("normal_force")
            zeiten_u = sorted({round(float(pf.get("zeit") or 0.0), 3) for pf, _u in umk})
            out.append(f"{name}: Kontakt unzuverlässig – nach dem Rollentausch an Fläche {u['flaeche'] + 1} trägt diese "
                       f"Fläche an {len(umk)} Ausgabezeitpunkten Kontaktdruck über einem Spalt; am stärksten bei Zeit "
                       f"{pf_u['zeit']:.3g}: {100.0 * u['spalt_anteil']:.0f} % über bis zu {u['spalt_max']:.3g} mm, "
                       + (ort_text(netz, auftrag, u["spalt_knoten"] + 1) if u.get("spalt_knoten", -1) >= 0 else "")
                       + (f". Dort berühren sich die Teile nicht; die Kontaktkraft dieser Stellung"
                          + (f" ({float(fn_u):.3g} N)" if fn_u is not None and np.isfinite(fn_u) else "")
                          + " ist zu hoch (in der Wiedergabe als unzuverlässig gekennzeichnet, Zeit "
                          + ", ".join(f"{t_:.3g}" for t_ in zeiten_u) + "). Das Endergebnis ist davon nicht betroffen: am "
                          "Ende trägt der Kontakt ohne Spalt" if ende_gut else "")
                       + ".\nAbhilfe: " + SPALT_ABHILFE)
        if not mit:
            continue

        def wann(pf):
            return f"Schritt {pf['schritt']}" + (f", Zeit {pf['zeit']:.3g}" if alle else "")
        pf_w, z_w = max(mit, key=lambda x: (x[1]["spalt_anteil"], x[1]["spalt_kraft"]))
        kn = z_w.get("spalt_knoten", -1)
        ort = ort_text(netz, auftrag, kn + 1) if kn >= 0 else ""
        haupt = auftrag.bauteile[p.haupt_teil].name
        kante = ""                                       # scharfe Kante der Gegenseite, über die der Knoten geglitten ist
        sp = KT.spalt_vorbereiten(p, netz, auftrag)
        if kn >= 0 and sp is not None and "displacements" in pf_w:
            X = netz.knoten + np.asarray(pf_w["displacements"], float)
            g = KT.wahrer_abstand(X[kn][None], X, sp.haupt_tri, sp.haupt_aussen, rand=sp.rand)[0]
            ka = KT.scharfe_kante(sp, X, X[kn], g) if np.isfinite(g) else None
            if ka is not None:
                m = ka[0]
                kante = (f" Der Knoten ist über die scharfe Kante der Gegenseite „{haupt}“ bei ({m[0]:.4g}; {m[1]:.4g}; "
                         f"{m[2]:.4g}) mm (verformte Lage, Knick {ka[1]:.0f}°) hinausgeglitten.")
        out.append(f"{name}: Kontakt unzuverlässig – an {len(mit)} von {len(zs)} Ausgabezeitpunkten (ab {wann(mit[0][0])}) "
                   f"trägt die Nebenseite „{auftrag.bauteile[p.neben_teil].name}“ Kontaktdruck über einem Spalt; am "
                   f"stärksten in {wann(pf_w)}: {100.0 * z_w['spalt_anteil']:.0f} % der Kontaktkraft über bis zu "
                   f"{z_w['spalt_max']:.3g} mm Spalt (Grenze 0,1·h = {z_w['spalt_grenze']:.2g} mm), {ort}. Die Teile "
                   "berühren sich dort nicht, die Kraft ist trotzdem eingerechnet (typisch: eine Kante gleitet über das "
                   "Ende einer Fläche der Gegenseite hinaus, und der Abstand wird gegen deren Verlängerung gemessen, oder "
                   "eine scharfe Kante wie ein Zahnkopf drückt auf die Gegenfläche). Was falsch sein kann (EX2): die "
                   f"Kontaktkraft an dieser Stelle (etwa {100.0 * z_w['spalt_anteil']:.0f} % der Kontaktkraft) und die Spannungen "
                   "dort; Lagerkräfte und Kraft-Weg-Verlauf höchstens um diesen Anteil, aber auch in ihrer Richtung "
                   "(Zahnradpaar: Radialkraft betroffen, Moment und Umfangskraft richtig). Kräftebilanz und Lagerkräfte "
                   "mit einer Handrechnung vergleichen." + kante
                   + "\nAbhilfe: " + SPALT_ABHILFE)
    return out


def meldung_nichtkonvergenz(parser, auftrag, netz, lastfall, ccx_meldung="", schreiber=None):
    """Meldung für Anwender, wenn die Newton-Iteration nicht konvergiert (Doku 51 § 7.5): wo in der Last (Lastfall,
    Schritt, erreichter Anteil), Ort der größten Restkraft, vermutete Ursache, Abhilfe. PR6: Vorschritt (weiche Federn,
    Kontakt schließen) und Ursache am Kontakt."""
    n = len(auftrag.lastschritte)
    v = getattr(schreiber, "vorschritt", 0)
    k, tau = parser.erreicht()
    ts = list(getattr(schreiber, "teilschritte", None) or [])
    if ts and 1 <= k <= len(ts) and any(t[2] - t[1] < 1.0 - 1e-12 for t in ts):   # PK1: Teilschritt → Programmschritt
        k_p, t0, t1, vor = ts[k - 1]
        k, tau = (0, tau) if vor else (k_p, t0 + (t1 - t0) * tau)
    else:
        k -= v
    if tau >= 1.0 - 1e-9 and k < n:
        k, tau = k + 1, 0.0
    if k < 1:
        titel = (f"Keine Konvergenz in Lastfall {lastfall} beim Schließen des Kontakts (Vorschritt mit weichen Federn, vor "
                 f"Schritt 1): erreicht {100 * tau:.0f} % der Last")
    else:
        titel = f"Keine Konvergenz in Lastfall {lastfall}, Schritt {k} von {n}: erreicht {100 * tau:.0f} % der Schrittlast"
    titel += (f" ({len(parser.konvergiert)} Inkremente konvergiert, {parser.wiederholungen} Wiederholungen)"
              if parser.konvergiert else "")
    ort, am_rand = "unbekannt (CalculiX nennt keinen Knoten)", False
    if parser.rest_ort:
        nid, dof, rest = parser.rest_ort
        ort = ort_text(netz, auftrag, nid) + f", Richtung {'xyz'[dof - 1] if 1 <= dof <= 3 else dof}"
        i = nid - 1
        if 0 <= i < len(netz.knoten):
            fl = set(_knoten_flaechen(netz, i))
            am_rand = any(set(r.flaechen) & fl for r in auftrag.aktive_randbedingungen()
                          if r.typ == "displacement" or Art(r.art) in LAGERARTEN)
        else:
            am_rand = True
    weich = parser.nachgiebigkeit()
    w_txt = f" Die Nachgiebigkeit ist bis zuletzt auf das {weich:.0f}-fache gestiegen." if weich and weich > WEICHER else ""
    plast = [b.name for b in auftrag.bauteile if b.werkstoff.verhalten == "elastisch_plastisch"]
    gross = auftrag.rechnung.grosse_verformung
    weg = any(r.typ == "displacement" for r in auftrag.aktive_randbedingungen())
    # EX1/E6: plastisches Bauteil, Abbruch nahe einer Kontaktfläche → die Kante fließt unter dem Gegenstück (Schnapphaken-
    # Referenz: scharfe Nasenkante, Fließbeginn 12,8 MPa, Abbruch bei 12–28 % des Wegs)
    an_kontakt = False
    if plast and parser.rest_ort and getattr(schreiber, "paare", None):
        i_k = parser.rest_ort[0] - 1
        if 0 <= i_k < len(netz.knoten):
            for p in schreiber.paare:
                kn = np.unique(np.concatenate([netz.tri6(p.flaechen_neben).ravel(), netz.tri6(p.flaechen_haupt).ravel()]))
                if (auftrag.bauteile[p.neben_teil].werkstoff.verhalten == "elastisch_plastisch"
                        or auftrag.bauteile[p.haupt_teil].werkstoff.verhalten == "elastisch_plastisch") and len(kn) and \
                        float(np.min(np.linalg.norm(netz.knoten[kn] - netz.knoten[i_k], axis=1))) <= KONTAKT_NAEHE * max(
                            p.h_neben, p.h_haupt):
                    an_kontakt = True
                    break
    # Mit plastischem Werkstoff ist die Traglast die erste Vermutung – auch ohne vorheriges Weicherwerden (ideal-plastisch
    # und gleichmäßig beansprucht fließt alles zugleich, Versuch Überlast in test_praezise); am Lager nur bei Weicherwerden.
    # KT2: hält der Kontakt die Last überhaupt (Querkraft > μ·N, reibungsfrei mit Querkraft, Last zieht weg)?
    # Gleichgewicht der Last am nur über Kontakt gehaltenen Bauteil – sicher, nicht vermutet; wie Rapid „nicht ausreichend
    # gehalten“ (vorher nur „Keine Konvergenz … 0 % der Schrittlast“ mit allgemeiner Kontakt-Vermutung)
    gehalten = reibung_ursache(schreiber, auftrag, netz, max(k, 1)) if schreiber is not None else None
    if gehalten:
        zeilen = [gehalten[0], titel, "Ort: " + ort, "Ursache: " + gehalten[1], "Abhilfe: " + gehalten[2]]
        roh = [z for z in (ccx_meldung or "").splitlines() if z.startswith("Meldung von CalculiX")]
        return "\n".join(zeilen + roh)
    if an_kontakt:
        ursache = ("Der Werkstoff fließt an der Kontaktstelle (" + ", ".join(f"„{n}“" for n in plast) + "): eine Kante "
                   "drückt sich unter dem Gegenstück ein, die Elemente dort verzerren stark – CalculiX findet kein "
                   "Gleichgewicht mehr." + w_txt)
        abhilfe = ("Kante an der Kontaktstelle runden (Radius mindestens etwa zwei Elementkanten, echte Teile haben Radien); "
                   "Kennlinie mit Verfestigung bis zur erwarteten Dehnung angeben; zum Vergleich linear rechnen (zeigt, "
                   "wie weit die Spannung über der Streckgrenze liegt).")
    elif plast and (not am_rand or weich is None or weich > WEICHER):
        ursache = ("Traglast erreicht: der Werkstoff fließt großflächig (" + ", ".join(f"„{n}“" for n in plast)
                   + "; hinter dem Ende der Kennlinie ideal-plastisch)"
                   + (" – CalculiX findet auch mit kleinsten Schritten kein Gleichgewicht." if weg else
                      " – bei vorgegebener Kraft gibt es über der Traglast kein Gleichgewicht.") + w_txt)
        abhilfe = ("Last verringern oder als Verschiebung vorgeben (weggesteuert lässt sich auch der Bereich nach der "
                   "Traglast rechnen); Kennlinie mit Verfestigung bis zur erwarteten Dehnung angeben; Bauteil verstärken.")
    elif (k < 1 or k == 1 and not v) and KT.uebermass_ursache(schreiber, auftrag, tau):   # PK5: Übermaß, erster Schritt
        ursache, abhilfe = KT.uebermass_ursache(schreiber, auftrag, tau)
    elif parser.rest_ort and kontakt_ursache(schreiber, auftrag, netz, parser.rest_ort[0] - 1, am_rand):
        ursache, abhilfe = kontakt_ursache(schreiber, auftrag, netz, parser.rest_ort[0] - 1, am_rand)  # PR6: Kontakt
    elif getattr(schreiber, "paare", None) and (weich is None or weich <= 10.0 or not gross):
        # PR6: mit Kontakt (ohne Verbund) wird das Modell beim Öffnen/Gleiten weicher – das ist meist der Kontakt, nicht
        # Knicken (Überlappstoß 1,5·μF_V: Nachgiebigkeit 3-fach, Zahl der Kontaktelemente sprang je Iteration)
        p0 = schreiber.paare[0]
        ursache, abhilfe = kontakt_ursache(schreiber, auftrag, netz, int(netz.tri6(p0.flaechen_neben)[0, 0]), am_rand)
        ursache += w_txt
    elif weich is not None and weich > WEICHER:
        ursache = ("Das Modell wird stark weicher: Instabilität (Knicken, Beulen, Durchschlagen)."
                   + w_txt + ("" if gross else " Ohne große Verformungen wird sie nicht richtig abgebildet."))
        abhilfe = (("Option „große Verformungen“ einschalten; " if not gross else "")
                   + "Last unter der Knick- bzw. Beullast halten oder weggesteuert rechnen.")
    elif parser.rest_ort and H.ursache_nichtkonvergenz(auftrag, netz, parser.rest_ort[0] - 1, am_rand):
        ursache, abhilfe = H.ursache_nichtkonvergenz(auftrag, netz, parser.rest_ort[0] - 1, am_rand)   # PR5: Gummi
    elif am_rand:
        ursache = ("Lager oder vorgegebene Verschiebungen an diesem Ort halten das Bauteil nicht eindeutig oder "
                   "widersprechen sich (z. B. Kante zweier Lager, schräges Lager neben festem).")
        abhilfe = "Lagerung an dieser Stelle prüfen; Last in mehrere Lastschritte teilen."
    else:
        ursache = ("Zu große Laständerung im Inkrement oder örtliche Instabilität (stark verzerrte Elemente)."
                   + ("" if gross else " Bei großen Verschiebungen fehlt die Option „große Verformungen“."))
        abhilfe = ("Last in mehrere Lastschritte teilen; Netz an dieser Stelle feiner; "
                   + ("„große Verformungen“ einschalten; " if not gross else "") + "Lagerung prüfen.")
    zeilen = [titel, "Ort: " + ort, "Ursache: (vermutet) " + ursache, "Abhilfe: " + abhilfe]
    roh = [z for z in (ccx_meldung or "").splitlines() if z.startswith("Meldung von CalculiX")]
    return "\n".join(zeilen + roh)


def _ist_nichtkonvergenz(meldung):
    return meldung.startswith(("Keine Konvergenz", "Zu viele Inkremente"))


RUECKFALL_TEXT = ("Der schnelle Gleichungslöser (PaStiX) kam bei dieser Rechnung nicht zum Ziel; sie wurde automatisch mit "
                  "dem robusten Löser (SPOOLES, einkernig) wiederholt – das Ergebnis stammt aus diesem zweiten Lauf.")


def _rueckfall_spooles(e, ao, job, rueckfall):
    """CX1: endet eine PaStiX-Rechnung nicht regulär (Nichtkonvergenz, Fehler, Absturz – nicht Abbruch, Zeitlimit oder
    Speicher), dieselbe Eingabedatei einmal mit SOLVER=SPOOLES (dann ganz einkernig, ccx_umgebung) wiederholen
    (Fall load1 im Messbericht zum Rechenkern: PaStiX des Pakets konvergiert nicht, SPOOLES schon). Rückgabe: True =
    Eingabedatei umgestellt, noch einmal rechnen."""
    if e.ok or e.grund != "fehler" or rueckfall is not None:
        return False
    return C.inp_auf_spooles(ao.datei(job + ".inp"))


def plastik_pruefen(auftrag, netz, felder):
    """Plastische Vergleichsdehnung gegen das Ende der Kennlinie und gegen die Bruchdehnung (Hinweise). Mit
    Bruchdehnung A eines Werkstoffs: Feld `nodal_peeq_auslastung` (%) = PEEQ / ε_pl,B, ε_pl,B = ln(1 + A) − σ_end/E
    (wahre plastische Dehnung bei A, Richtwert: A enthält die Einschnürung). Rückgabe: Hinweise."""
    if "nodal_peeq" not in felder:
        return []
    peeq = np.asarray(felder["nodal_peeq"], float) / 100.0
    grenze = np.full(len(peeq), np.inf)
    out = []
    for t, b in enumerate(auftrag.bauteile):
        w = b.werkstoff
        if w.verhalten != "elastisch_plastisch":
            continue
        kn = np.unique(netz.tets[netz.tet_teil == t])
        if not len(kn):
            continue
        kurven = [k for *_, k in w.datensaetze() if k] or ([w.kennlinie] if w.kennlinie else [])
        j = int(np.nanargmax(peeq[kn])) if np.isfinite(peeq[kn]).any() else 0
        p_max = float(peeq[kn][j]) if np.isfinite(peeq[kn]).any() else 0.0
        if kurven and max(len(k) for k in kurven) > 1:
            ende = max(float(k[-1][1]) for k in kurven)
            if p_max > ende * (1.0 + 1e-6):
                x = netz.knoten[kn[j]]
                out.append(f"„{b.name}“: plastische Vergleichsdehnung bis {100 * p_max:.3g} % bei ({x[0]:.4g}; {x[1]:.4g}; "
                           f"{x[2]:.4g}) mm – über dem Ende der Kennlinie ({100 * ende:.3g} %); dahinter ideal-plastisch "
                           "angenommen, nicht durch Werkstoffdaten gedeckt.")
        if kurven and "nodal_stress_vm" in felder:
            # PL1 (N53): Die Knotenwerte der Spannung schreibt CalculiX aus den Integrationspunkten hochgerechnet und über
            # die Nachbarelemente gemittelt; an Spannungsspitzen (Einspannung, Kerbe) liegen sie dadurch über der
            # Kennlinie, obwohl die Rechnung sie im Werkstoff einhält (Kragbalken PA6 700 N: Knoten 89,9 MPa,
            # Integrationspunkte höchstens 83,60 MPa = Ende der Kennlinie)
            s_kurve = max(max(float(z[0]) for z in k) for k in kurven)
            vm = np.asarray(felder["nodal_stress_vm"], float)[kn]
            if np.isfinite(vm).any() and float(np.nanmax(vm)) > s_kurve * (1.0 + VM_UEBER_KURVE):
                jv = int(np.nanargmax(vm))
                x = netz.knoten[kn[jv]]
                out.append(f"„{b.name}“: Von-Mises an den Knoten bis {float(vm[jv]):.4g} MPa bei ({x[0]:.4g}; {x[1]:.4g}; "
                           f"{x[2]:.4g}) mm – über dem Ende der Kennlinie ({s_kurve:.4g} MPa). Im Werkstoff hält die "
                           "Rechnung die Kennlinie ein; die angezeigten Knotenwerte sind aus dem Elementinneren "
                           "hochgerechnet und gemittelt und überzeichnen Spannungsspitzen (Einspannung, Kerben). "
                           "Für die Bewertung zählt dort die plastische Dehnung.")
        if w.bruchdehnung:
            s_end = max(float(k[-1][0]) for k in kurven) if kurven else float(w.Rm or 0.0)
            grenze[kn] = np.minimum(grenze[kn], max(math.log1p(w.bruchdehnung) - s_end / w.E, 1e-6))
    if np.isfinite(grenze).any():
        a = np.where(np.isfinite(grenze), 100.0 * peeq / grenze, np.nan)
        felder["nodal_peeq_auslastung"] = a
        if np.nanmax(a) >= 100.0:
            i = int(np.nanargmax(a))
            x = netz.knoten[i]
            out.append(f"Bruchdehnung überschritten: Auslastung der plastischen Dehnung bis {np.nanmax(a):.0f} % bei "
                       f"({x[0]:.4g}; {x[1]:.4g}; {x[2]:.4g}) mm – das Bauteil versagt dort rechnerisch.")
    return out


def eigenspannung_pruefen(auftrag, netz, felder):
    """KP1 (N109): Hinweis je plastisch geflossenem Bauteil (plastische Vergleichsdehnung > `PLASTISCH_BLEIBEND`) am
    Ende des Lastfalls: bleibende Verformung, Spannungen nach dem Entlasten sind Eigenspannungen. Anlass P18 Schnapphaken:
    am Ende kein Kontakt, Lagerkraft 1e−8 N, trotzdem Von-Mises bis 0,29 MPa – genau an Wurzel und Nase, wo die
    plastische Dehnung bis 0,018 % bzw. 0,026 % reicht (größte Spannung beim Einschnappen 20,1 MPa > Fließbeginn
    12,8 MPa); mehr als 3 mm von jedem geflossenen Knoten entfernt ≤ 0,0004 MPa. Feld `nodal_peeq` in %. Rückgabe: Hinweise."""
    if "nodal_peeq" not in felder:
        return []
    peeq = np.nan_to_num(np.asarray(felder["nodal_peeq"], float) / 100.0)
    out = []
    for t, b in enumerate(auftrag.bauteile):
        if b.werkstoff.verhalten != "elastisch_plastisch" or getattr(b.werkstoff, "starr", False):
            continue
        kn = np.unique(netz.tets[netz.tet_teil == t])
        if not len(kn):
            continue
        j = int(np.argmax(peeq[kn]))
        p_max = float(peeq[kn][j])
        if p_max <= PLASTISCH_BLEIBEND:
            continue
        x = netz.knoten[kn[j]]
        n_pl = int(np.sum(peeq[kn] > PLASTISCH_BLEIBEND))
        out.append(f"„{b.name}“: bleibende Verformung – der Werkstoff ist geflossen (plastische Dehnung bis {100 * p_max:.3g} % "
                   f"bei ({x[0]:.4g}; {x[1]:.4g}; {x[2]:.4g}) mm, {n_pl} Knoten). Spannungen, die nach dem Entlasten bleiben "
                   "(z. B. am Ende ohne Kontakt oder Last), sind Eigenspannungen: echt, kein Rechenfehler.")
    return out


def verformung_pruefen(auftrag, netz, felder):
    """Hinweis, wenn ohne die Option „große Verformungen“ große Verschiebungen oder Dehnungen auftreten."""
    if auftrag.rechnung.grosse_verformung:
        return []
    diag = float(np.linalg.norm(np.ptp(netz.knoten, axis=0)))
    u = float(np.nanmax(np.linalg.norm(np.asarray(felder["displacements"], float), axis=1)))
    eps = 0.0
    if "nodal_strain_p1" in felder:
        eps = max(float(np.nanmax(np.abs(felder["nodal_strain_p1"]))), float(np.nanmax(np.abs(felder["nodal_strain_p3"])))) / 100
    if u > GROSS_VERFORMUNG * diag or eps > GROSS_VERFORMUNG:
        return [f"Große Verformungen: Verschiebung bis {u:.3g} mm ({100 * u / diag:.1f} % der Bauteildiagonale), Dehnung bis "
                f"{100 * eps:.2g} % – mit der Option „große Verformungen“ rechnen, sonst ist das Ergebnis ungenau."]
    return []


def temperaturen_pruefen(auftrag, schreiber, lastfall):
    """Hinweis, wenn die Temperatur eines Bauteils mit Werkstoffdaten je Temperatur außerhalb der Daten liegt."""
    out = []
    je_schritt = [(k, {t: (T, T) for t, T in je_teil.items()}) for k, je_teil in sorted(schreiber.temperaturen.items())]
    je_schritt += sorted(getattr(schreiber, "temperaturen_bereich", {}).items())      # TM4: berechnetes Feld (kleinste, größte T)
    for k, je_teil in je_schritt:
        for t, (t_min, t_max) in je_teil.items():
            b = auftrag.bauteile[t]
            ts = [d[0] for d in b.werkstoff.datensaetze()]
            for T in dict.fromkeys((t_min, t_max)):
                if ts and not ts[0] - 1e-9 <= T <= ts[-1] + 1e-9:
                    h = (f"„{b.name}“ ({b.werkstoff.name}): {T:g} °C in Lastfall {lastfall} liegt außerhalb der Werkstoffdaten "
                         f"({ts[0]:g}–{ts[-1]:g} °C) – Werte des nächsten Datensatzes verwendet.")
                    if h not in out:
                        out.append(h)
    return out


def schraubenkraefte(s, bloecke, schritt, anteil, zeit):
    """Schraubenkräfte (N, Zug positiv) je Schraube zum Ausgabezeitpunkt: im Anziehschritt die aufgebrachte Kraft
    (CalculiX rampt sie linear), sonst die Reaktion am gehaltenen Vorspannknoten (.dat, *NODE PRINT RF)."""
    out = []
    for b in s.schrauben:
        if b["kraft"] is not None and schritt == b["schritt"]:
            out.append(float(b["kraft"]) * float(anteil))
            continue
        rf = [x for x in bloecke if x["gruppe"] == f"N{b['name']}".upper() and x["groesse"] == "forces"
              and abs(x["zeit"] - zeit) <= 1e-6 * max(1.0, abs(zeit))]
        out.append(float(rf[-1]["werte"][0][0]) if rf else math.nan)
    return out


def _lese_lastfall(ao, job, lf, s, netz, nu, auftrag, zeiten_ok=None):
    """Ergebnis eines ccx-Laufs lesen: (Programmgrößen je Schritt, je Inkrement (nur bei inkremente = "alle"), Verlauf).
    zeiten_ok: nach einem Abbruch nur diese Gesamtzeiten (konvergierte Inkremente) – ccx schreibt beim Scheitern den
    divergierten Zustand noch in die .frd (nur DISP/FORC, Verschiebungen ~10¹⁶ mm; Doku 33 „PR4“ Versuch 3)."""
    n0 = len(netz.knoten)
    frd = F.lese_frd(ao.datei(job + ".frd"))
    idx = frd.index()
    zeilen = idx[np.arange(1, n0 + 1)] if len(idx) > n0 else np.full(n0, -1)
    if np.any(zeilen < 0):
        raise RechnungFehler(C.meldung_text("Ergebnis unvollständig", "Die Ergebnisdatei enthält nicht alle "
                                            "Netzknoten.", "Arbeitsordner (wird behalten) prüfen."), ao.pfad)
    bloecke = F.lese_dat_bloecke(ao.datei(job + ".dat"))
    kraefte = KT.lese_kontaktkraefte(ao.datei(job + ".dat"))
    ts = list(getattr(s, "teilschritte", None) or [])
    if any(t[3] for t in ts) or any(t[2] - t[1] < 1.0 - 1e-12 for t in ts):
        # ccx-Schritte → Programmschritte: Vorschritt mit weichen Federn (PR6) gehört nicht zum Ergebnis; Teilschritte
        # (PK1, Kontakt nach wahrem Abstand) laufen von τ0 bis τ1 des Programmschritts k
        def prog(T, j=None):
            j = max(1, int(np.ceil(T - 1e-9))) if j is None else int(j)
            k, t0, t1, vor = ts[min(j, len(ts)) - 1]
            return (None, None) if vor else (k, (k - 1) + t0 + (t1 - t0) * min(max(T - (j - 1), 0.0), 1.0))
        neu = []
        for b in frd.bloecke:
            k, t = prog(b["zeit"], b["schritt"])
            if k is not None:
                b["schritt"], b["zeit"] = k, t
                neu.append(b)
        # Inkremente je Programmschritt in zeitlicher Reihenfolge neu zählen (die Teilschritte zählen je für sich ab 1;
        # zustaende gruppiert nach Schritt und Inkrement)
        rang, zahl = {}, {}
        for b in sorted(neu, key=lambda b: (b["schritt"], b["zeit"])):
            schl = (b["schritt"], round(b["zeit"], 10))
            if schl not in rang:
                zahl[b["schritt"]] = zahl.get(b["schritt"], 0) + 1
                rang[schl] = zahl[b["schritt"]]
        for b in neu:
            b["inkrement"] = rang[(b["schritt"], round(b["zeit"], 10))]
        frd.bloecke = sorted(neu, key=lambda b: (b["schritt"], b["inkrement"]))
        federn = [b for b in bloecke if b["gruppe"].startswith("NFV") and prog(b["zeit"])[0] is None]
        for liste in (bloecke, kraefte):
            for b in liste:
                b["_k"], b["zeit"] = prog(b["zeit"])
        bloecke = [b for b in bloecke if b.pop("_k") is not None]
        kraefte = [c for c in kraefte if c.pop("_k") is not None]
        if zeiten_ok is not None:
            zeiten_ok = [prog(t)[1] for t in zeiten_ok if prog(t)[0] is not None]
        if federn:
            Fs = max(float(np.linalg.norm(b["werte"].sum(axis=0))) for b in federn)
            s.feder_vorschritt = Fs
    summen = [dict(groesse=b["groesse"], gruppe=b["gruppe"], zeit=b["zeit"], wert=[float(v) for v in b["werte"][0]])
              for b in bloecke if b["total"]]
    alle = auftrag.ausgabe.inkremente == "alle"

    def gilt(t):
        return zeiten_ok is None or any(abs(t - z) <= 1e-6 * max(1.0, abs(t)) for z in zeiten_ok)
    frd.bloecke = [b for b in frd.bloecke if gilt(b["zeit"])]
    bloecke = [b for b in bloecke if gilt(b["zeit"])]
    # XS1 (N96): Zwischenschritte – aus den geschriebenen Inkrementen höchstens STELLUNGEN_MAX gleichmäßig über die Zeit
    # wählen (dazu jedes Schrittende); Prüfungen und Hinweise sehen weiter nur die Schrittenden (wie ohne Zwischenschritte)
    st_aus = not alle and bool(getattr(auftrag.ausgabe, "stellungen", False))
    if st_aus:
        frd.bloecke = _stellungen_waehlen(frd.bloecke)
    zs = F.zustaende(frd, lf, summen, nur_schrittende=not (alle or st_aus),
                     grosse_verformung=auftrag.rechnung.grosse_verformung)
    paare = getattr(s, "paare", [])
    neben_tri = [netz.tri6(p.flaechen_neben) for p in paare]
    neben_kn = [np.unique(t) for t in neben_tri]
    neben_q = [netz.quadratur(p.flaechen_neben) for p in paare]
    neben_fq = [[(n, netz.quadratur([n])) for n in p.flaechen_neben if len(netz.flaechen_tri.get(n, ()))]
                for p in paare]                          # EX3: je Fläche (Kantendruck, kontakt.flaechen_mit_druck)
    spalt = [KT.spalt_vorbereiten(p, netz, auftrag) for p in paare]          # PK1: Spaltprüfung je Ausgabezeitpunkt
    neben_alle = [KT._gegenseite(netz, auftrag, p.neben_teil) for p in paare]  # XS1 (N99): alle Flächen des Nebenbauteils
    # umgekehrte Paare (Rollentausch an einer Kante, Kontakt nach wahrem Abstand): eigene Spaltprüfung ab dem Ereignis
    umgekehrt = []
    for k_e, tau, i_p, fl, art in getattr(s, "kontakt_ablauf", {}).get("ereignisse", ()):
        p = next((q for q in paare if q.index == i_p), None)
        if art == "UMKEHREN" and p is not None:
            pu = replace(p, neben_teil=p.haupt_teil, haupt_teil=p.neben_teil, flaechen_neben=[int(fl)],
                         h_neben=p.h_haupt, h_haupt=p.h_neben)
            umgekehrt.append((i_p, int(fl), (k_e - 1) + tau, KT.spalt_vorbereiten(pu, netz, auftrag)))
    # EX4 (N179): nach dem Rollentausch trägt die Fläche der Hauptseite (Nebenseite des umgekehrten Paars) den Druck; die
    # ursprüngliche Nebenseite ist dort drucklos. Größter Druck und Knotenstatus zählen ab dem Ereignis beide Seiten – vorher
    # Schnapphaken p_max 0 und 0 geschlossene Knoten bei Normalkraft 3,15 N, im Bild 119 MPa (Doku 33 „EX4“)
    umg_tri = {(i_p, fl): netz.tri6([fl]) for i_p, fl, _t, _sp in umgekehrt}

    def seiten(zeit):
        """Dreiecke der druckführenden Seiten je Paar zur Zeit `zeit` (Nebenseite + umgekehrte Flächen ab ihrem Ereignis)."""
        out = []
        for p, t in zip(paare, neben_tri):
            dazu = [umg_tri[(i_p, fl)] for i_p, fl, t_e, _sp in umgekehrt
                    if i_p == p.index and zeit is not None and zeit > t_e + 1e-9 and len(umg_tri[(i_p, fl)])]
            out.append(np.concatenate([t] + dazu) if dazu else t)
        return out
    je = []
    for z in zs:
        for k in ("u", "S", "E", "PEEQ", "temperatur", "EP"):
            w = getattr(z, k)
            if w is not None:
                setattr(z, k, w[zeilen])
        z.kontakt = {c: np.asarray(w)[zeilen] for c, w in z.kontakt.items()}
        rf_alle = z.rf if z.rf is not None else np.zeros((len(frd.knoten_ids), 3))
        z.rf = np.nan_to_num(rf_alle[zeilen])
        pf = F.programm_felder(z, nu=nu)
        anteil = min(max(z.zeit - (z.schritt - 1), 0.0), 1.0) if z.zeit else 1.0   # Gesamtzeit: Schritt k endet bei k
        f_aussen = s.aeussere_kraefte(z.schritt, anteil)
        pf["support_reactions"] = lagerreaktionen(s, {"u": z.u, "rf": z.rf, "dat": z.reaktionen}, netz.knoten, f_aussen)
        pf["_last_summe"] = float(np.linalg.norm(np.asarray(f_aussen, float), axis=1).sum())   # KT2: Bezug der Hilfsfedern
        pf["schritt"], pf["inkrement"], pf["zeit"] = z.schritt, z.inkrement, z.zeit
        if paare:                                        # PR6: Status, Schlupf, Kräfte je Kontaktpaar
            tri_z = seiten(z.zeit) if umgekehrt else neben_tri
            kn_z = [np.unique(t) for t in tri_z] if umgekehrt else neben_kn
            st = KT.status_feld(pf, paare, kn_z, n0)
            if st is not None:
                pf["nodal_contact_status"] = st
            if "CSLIP1" in z.kontakt and "CSLIP2" in z.kontakt:
                pf["nodal_contact_slip"] = np.hypot(z.kontakt["CSLIP1"], z.kontakt["CSLIP2"])
            zus = {p.index: KT.zusammenfassung(p, kraefte, z.zeit, pf, t, q, flaechen_q=fq)
                   for p, t, q, fq in zip(paare, tri_z, neben_q, neben_fq)}
            if "nodal_contact_pressure" in pf:
                X = netz.knoten + np.asarray(pf["displacements"], float)
                _spalt_und_status(pf, paare, spalt, neben_kn, X, n0, neben_alle)       # XS1 (N99/N100)
                for p, sp in zip(paare, spalt):
                    if sp is not None:
                        zus[p.index].update(KT.spalt_pruefen(sp, X, pf["nodal_contact_pressure"]))
                        if p.uebermass_weich and z.schritt == 1:          # PK5: Übermaß im ersten Schritt heraus?
                            zus[p.index].update(KT.uebermass_rest(sp, X))
                for i_p, fl, t_e, sp in umgekehrt:
                    if sp is not None and z.zeit > t_e + 1e-9 and i_p in zus:
                        zus[i_p].setdefault("spalt_umgekehrt", []).append(
                            dict(KT.spalt_pruefen(sp, X, pf["nodal_contact_pressure"]), flaeche=fl))
            pf["contact_summary"] = [zus.get(i) for i in range(len(auftrag.kontakte))]
        if getattr(s, "schrauben", None):
            pf["bolt_forces"] = schraubenkraefte(s, bloecke, z.schritt, anteil, z.zeit)
        je.append(pf)
    letzte = {}
    for pf in je:
        # XS1: mit Zwischenschritten stehen auch Inkremente eines abgebrochenen Schritts in der Datei – Lastschritt ist nur, was
        # sein Ende erreicht hat (Programmzeit k), sonst hätte ein Teilergebnis einen halben „Schritt 2“ (test_praezise Überlast)
        if st_aus and pf.get("zeit") is not None and abs(float(pf["zeit"]) - float(pf["schritt"])) > 1e-6:
            continue
        letzte[pf["schritt"]] = pf
    schritte = [letzte[k] for k in sorted(letzte)]
    je_pruef = schritte if st_aus else je                # XS1: Prüfungen wie ohne Zwischenschritte (nur Schrittenden)
    for h in (spalt_hinweise(paare, je_pruef, netz, auftrag) + KT.uebermass_hinweise(paare, je_pruef, auftrag, netz)
              + stabilisierung_hinweise(s, je_pruef, auftrag, netz)):    # KT2 (K1): Kraft der Hilfsfedern geprüft
        if h not in s.hinweise:
            s.hinweise.append(h)
    beta = KT.beta_hinweis(k.art for k in auftrag.kontakte)           # N206: Kontakt in Exact = Betastadium, Netz evtl. nachverfeinern
    if beta and beta not in s.hinweise:
        s.hinweise.append(beta)
    vorb = KT.gegenseite_vorbereiten(netz, auftrag) if paare else []
    for pf in je:
        pf.pop("_last_summe", None)
        if vorb:                                         # EX6 (N198): Kontaktgrößen auch auf dem Gegenstück (nach allen
            KT.auf_gegenseite(pf, netz, vorb)            # Prüfungen – Kräfte und Hinweise aus den Nebenknoten)
    if st_aus:                                           # XS1: Zwischenschritte schlank halten (Anzeige der Stellungen)
        enden = {id(x) for x in schritte}
        if zeiten_ok is not None and je:                 # Teilergebnis: der letzte konvergierte Stand bleibt vollständig
            enden.add(id(max(je, key=lambda x: float(x.get("zeit") or 0.0))))
        for pf in je:
            if id(pf) not in enden:
                _stellung_verschlanken(pf)
    return schritte, (je if alle or st_aus else []), verlauf_aus_dat(bloecke, s, len(auftrag.lastschritte))


def _spalt_und_status(pf, paare, spalt, neben_kn, X, n0, neben_alle):
    """XS1 (N99/N100): Kontaktspalt = wahrer Abstand der Nebenknoten zur Kontaktfläche der Gegenseite (statt COPEN, das an
    allen nicht berührenden Knoten 0 ist), Spalt und Kontaktstatus nur an Knoten, denen eine Kontaktfläche gegenübersteht
    (Lot innerhalb, Abstand ≤ Suchabstand) oder die Druck tragen – sonst NaN (keine Farbe). Vorher P18: Spalt 0 an allen
    6 580 Knoten, Status „offen“ an allen 1 304 Nebenknoten (auch an Hakenflächen ohne Gegenüber)."""
    pr = np.nan_to_num(np.asarray(pf["nodal_contact_pressure"], float))
    gap = np.full(n0, np.nan)
    st = pf.get("nodal_contact_status")
    st = None if st is None else np.asarray(st, float).copy()
    for p, sp, kn, aussen_ in zip(paare, spalt, neben_kn, neben_alle):
        if sp is None:
            continue
        # Spalt an allen Außenflächen des Nebenbauteils (auch Flächen, die erst unter Last gegenüberstehen: Rastfläche P18)
        ka, ga, pa = KT.spalt_flaechen(sp, X, aussen_[1], aussen_[2])
        zu_a = pr[ka] > 0.0
        pa = pa | zu_a
        gap[ka[pa]] = np.nan_to_num(ga[pa], nan=0.0)            # Druckknoten ohne Lot: Spalt 0 (berührt)
        if st is not None:                                     # Status nur auf den Kontaktflächen, dort mit Gegenüber
            mit = np.zeros(n0, bool)
            mit[ka[pa]] = True
            st[kn[~mit[kn]]] = np.nan
    pf["nodal_contact_gap"] = gap
    if st is not None:
        pf["nodal_contact_status"] = st


# XS1 (N96): Zwischenschritte (Stellungen) in Exact
STELLUNGEN_MAX = 60
# Felder, die eine Stellung behält (Anzeige: Verformung, Von-Mises, Kontakt, plastische Vergleichsdehnung); die übrigen
# Spannungs-/Dehnungskomponenten sind nur am Schrittende gespeichert (Speicher: P18 ~ 30 Felder je Knoten → 9)
STELLUNG_FELDER = ("displacements", "nodal_stress_vm", "nodal_contact_pressure", "nodal_contact_shear", "nodal_contact_gap",
                   "nodal_contact_status", "nodal_contact_slip", "nodal_peeq", "nodal_strain_vm",
                   "nodal_contact_uebertragen",          # EX6: Markierung der auf die Gegenseite übertragenen Knoten
                   # SI1 (Entscheid): alle Größen desselben Spannungs-/Dehnungszustands je Zwischenschritt echt
                   # (Schnittfläche und Messpunkte im Inneren); P18 6 580 Knoten: +19 MB für 60 Zwischenschritte. Beim
                   # Speichern fallen die ableitbaren wie am Schrittende weg (praezise_auswertung._ohne_abgeleitete).
                   "nodal_stress_xx", "nodal_stress_yy", "nodal_stress_zz", "nodal_stress_xy", "nodal_stress_yz", "nodal_stress_xz",
                   "nodal_stress_wp", "nodal_stress_p1", "nodal_stress_p2", "nodal_stress_p3", "nodal_stress_gdh",
                   "nodal_strain_xx", "nodal_strain_yy", "nodal_strain_zz", "nodal_strain_xy", "nodal_strain_yz", "nodal_strain_xz",
                   "nodal_strain_wp", "nodal_strain_p1", "nodal_strain_p2", "nodal_strain_p3",
                   "nodal_plastic_strain_xx", "nodal_plastic_strain_yy", "nodal_plastic_strain_zz", "nodal_plastic_strain_xy",
                   "nodal_plastic_strain_yz", "nodal_plastic_strain_xz", "nodal_temperature", "nodal_delta_t")


def _stellungen_waehlen(bloecke, maximal=None):
    """frd-Blöcke auf die Schrittenden und höchstens `maximal` Inkremente dazwischen beschränken (gleichmäßig über die
    Programmzeit; `zeit` = Gesamtzeit, Schritt k endet bei k)."""
    maximal = int(maximal or STELLUNGEN_MAX)
    zeit, ende = {}, {}
    for b in bloecke:
        schl = (b["schritt"], b["inkrement"])
        zeit[schl] = float(b["zeit"])
        if b["schritt"] not in ende or zeit[ende[b["schritt"]]] <= zeit[schl]:
            ende[b["schritt"]] = schl
    innen = sorted((t, schl) for schl, t in zeit.items() if schl not in ende.values())
    if len(innen) > maximal:
        t = np.array([x[0] for x in innen])
        t0, t1 = 0.0, max(zeit.values())
        wahl = {int(np.argmin(np.abs(t - (t0 + (j + 0.5) * (t1 - t0) / maximal)))) for j in range(maximal)}
        innen = [innen[j] for j in sorted(wahl)]
    behalten = set(ende.values()) | {schl for _, schl in innen}
    return [b for b in bloecke if (b["schritt"], b["inkrement"]) in behalten]


def _stellungen_auswahl(inkremente, schritte, maximal=None):
    """Zwischenschritte für die Anzeige aus den gelesenen Inkrementen: Schrittenden (dieselben Objekte wie `schritte`) und
    höchstens `maximal` Inkremente dazwischen, gleichmäßig über die Zeit, verschlankt. Auch für Läufe, die wegen des
    Rapid-Vorlaufs oder der Kontaktkorrektur schon alle Inkremente gelesen haben."""
    maximal = int(maximal or STELLUNGEN_MAX)
    enden = {id(x) for x in schritte}
    innen = sorted((float(pf["zeit"]), i) for i, pf in enumerate(inkremente)
                   if id(pf) not in enden and pf.get("zeit") is not None)
    if len(innen) > maximal:
        t = np.array([x[0] for x in innen])
        t1 = max([t.max()] + [float(x.get("zeit") or 0.0) for x in schritte])
        wahl = {int(np.argmin(np.abs(t - (j + 0.5) * t1 / maximal))) for j in range(maximal)}
        innen = [innen[j] for j in sorted(wahl)]
    if not innen:                                        # linear oder nur Schrittenden: keine Zwischenschritte
        return []
    for _, i in innen:
        _stellung_verschlanken(inkremente[i])
    out = [inkremente[i] for _, i in innen] + list(schritte)
    return sorted(out, key=lambda pf: (float(pf.get("zeit") or 0.0), int(pf.get("schritt") or 0)))


def _stellung_verschlanken(pf):
    """Nur die Anzeigefelder der Stellung behalten (float32), Kennzahlen (Zeit, Kontaktsummen, Lagerkräfte) bleiben."""
    for k in list(pf):
        v = pf[k]
        if isinstance(v, np.ndarray) and v.dtype.kind == "f" and len(v) and k not in STELLUNG_FELDER:
            del pf[k]
        elif isinstance(v, np.ndarray) and v.dtype == np.float64:
            pf[k] = v.astype(np.float32)
    pf["stellung"] = True


# ---------------------------------------------------------------------------------------------- Neustart (UK2)
# Weitere Lastfälle mit gleichem Anfang rechnen nicht von vorn (Doku 51 § 10.9): stimmen Modell und die ersten m ccx-Schritte
# zweier Läufe Zeichen für Zeichen überein (Überlappstoß P16: Anziehen der Schraube in beiden Lastfällen), schreibt der erste
# Lauf am Ende von Schritt m eine Sicherung (*RESTART, WRITE) und der zweite rechnet daraus nur die Schritte ab m + 1
# (*RESTART, READ). Die Ergebnisse bis Schritt m stammen aus dem ersten Lauf – gleiche Eingabe, gleicher Zustand.
_RE_SCHRITT = re.compile(r"(?m)^\*STEP\b")
_RE_NEUSTART = re.compile(r"(?mi)^\*RESTART\b[^\n]*\n")
NEUSTART_AUS = "*RESTART, WRITE, FREQUENCY=1000000\n"     # nach dem letzten gebrauchten Schritt keine Sicherung mehr


def inp_teile(text):
    """.inp-Text → (Modellteil ohne Kopfzeile, [ccx-Schrittblöcke]) für den Vergleich zweier Läufe; *RESTART-Karten
    zählen nicht mit."""
    text = _RE_NEUSTART.sub("", text)
    pos = [m.start() for m in _RE_SCHRITT.finditer(text)]
    if not pos:
        return text, []
    modell = text[:pos[0]]
    if modell.startswith("*HEADING"):                  # der Kopf nennt den Lastfall
        modell = modell.split("\n", 2)[2] if modell.count("\n") >= 2 else ""
    return modell, [text[a:b] for a, b in zip(pos, pos[1:] + [len(text)])]


def gemeinsame_schritte(a, b):
    """Zahl der gleichen ccx-Schritte am Anfang der Läufe a und b (inp_teile), höchstens alle Schritte von b bis auf den
    letzten; 0 bei verschiedenem Modell."""
    if a[0] != b[0] or not b[1]:
        return 0
    m = 0
    for x, y in zip(a[1], b[1]):
        if x != y:
            break
        m += 1
    return min(m, len(b[1]) - 1)


def _gleich_bis(a, b, m):
    return a is not None and b is not None and a[0] == b[0] and len(a[1]) >= m and a[1][:m] == b[1][:m]


def _neustart_plan(auftrag, netz, nummern, ao):
    """Vor dem ersten Lastfall: welcher Lastfall rechnet ab welchem ccx-Schritt aus welchem früheren weiter? Rückgabe
    {"plan": {lf: (Quelle, m)}, "schreiben": {Quelle: {m, …}}, "teile": {lf: inp_teile}, "laeufe": {}} oder None. Quelle
    ist der früheste Lastfall mit dem längsten gemeinsamen Anfang – er rechnet Schritt m selbst (ein noch früherer mit
    demselben Anfang wäre sonst die Quelle)."""
    teile = {}
    for lf in nummern:
        pfad = ao.datei(f"plan_lf{lf}.inp")
        InpSchreiber(auftrag, netz).schreibe(pfad, lf)
        with open(pfad, encoding="latin-1") as f:
            teile[lf] = inp_teile(f.read())
        os.remove(pfad)
    plan, schreiben = {}, {}
    for j, lf in enumerate(nummern):
        m_q = {q: gemeinsame_schritte(teile[q], teile[lf]) for q in nummern[:j]}
        m = max(m_q.values(), default=0)
        if m >= 1:
            q = next(q for q in nummern[:j] if m_q[q] >= m)
            plan[lf] = (q, m)
            schreiben.setdefault(q, set()).add(m)
    return {"plan": plan, "schreiben": schreiben, "teile": teile, "laeufe": {}} if plan else None


def _neustart_karten(bloecke, schritte):
    """Schrittblöcke mit *RESTART, WRITE am Ende der ccx-Schritte `schritte` (1-basiert) und dem Abschalten im Schritt
    nach dem letzten (CalculiX schreibt sonst jeden weiteren Schritt mit)."""
    out = list(bloecke)
    if not schritte:
        return out

    def vor_ende(b, karte):
        i = b.rfind("*END STEP")
        return b[:i] + karte + b[i:] if i >= 0 else b + karte
    for k in range(min(schritte), len(out) + 1):
        if k in schritte:
            out[k - 1] = vor_ende(out[k - 1], "*RESTART, WRITE, FREQUENCY=1\n")
        elif k == max(schritte) + 1:
            out[k - 1] = vor_ende(out[k - 1], NEUSTART_AUS)
            break
    return out


def _neustart_inp(ao, job, lf, s, neustart, lesen=True):
    """.inp dieses Laufs für den Neustart ergänzen: Sicherung am Ende der Schritte, ab denen ein späterer Lastfall
    weiterrechnet; ab Schritt m + 1 weiterrechnen, wenn der Lauf des früheren Lastfalls dieselbe Eingabe bis m hatte und
    die Sicherung geschrieben hat (sonst von vorn). Rückgabe (Quell-Job, m) oder None. Am Schreiber: `neustart_teile`,
    `neustart_geschrieben` (für spätere Lastfälle)."""
    s.neustart_teile, s.neustart_geschrieben = None, set()
    if neustart is None:
        return None
    pfad = ao.datei(job + ".inp")
    with open(pfad, encoding="latin-1") as f:
        text = f.read()
    teile = inp_teile(text)
    if not teile[1]:
        return None
    s.neustart_teile = teile
    schreiben = {m for m in neustart["schreiben"].get(lf, ()) if _gleich_bis(neustart["teile"].get(lf), teile, m)}
    ab = None
    if lesen and lf in neustart["plan"]:
        q, m = neustart["plan"][lf]
        lq = neustart["laeufe"].get(q)
        rout = ao.datei(f"lf{q}.rout")
        if lq and m in lq["geschrieben"] and _gleich_bis(lq["teile"], teile, m) and os.path.isfile(rout):
            ab = (f"lf{q}", m)
    bloecke = _neustart_karten(teile[1], {k for k in schreiben if ab is None or k > ab[1]})
    s.neustart_geschrieben = {k for k in schreiben if ab is None or k > ab[1]}
    if ab is None:
        if s.neustart_geschrieben:
            with open(pfad, "w", encoding="latin-1") as f:
                f.write(text[:_RE_SCHRITT.search(text).start()] + "".join(bloecke))
        return None
    os.replace(pfad, ao.datei(job + "_voll.inp"))     # vollständige Eingabe zum Nachvollziehen
    with open(pfad, "w", encoding="latin-1") as f:
        f.write(f"*RESTART, READ, STEP={ab[1]}\n" + "".join(bloecke[ab[1]:]))
    rin = ao.datei(job + ".rin")
    if os.path.exists(rin):
        os.remove(rin)
    try:
        os.link(ao.datei(ab[0] + ".rout"), rin)        # gleiche Platte: ohne Kopie
    except OSError:
        shutil.copyfile(ao.datei(ab[0] + ".rout"), rin)
    return ab


def _zeit_kopf(z):
    """Gesamtzeit aus einem Blockkopf der .dat („… and time  0.1000000E+01“), sonst None."""
    s = z.lower()
    if b" and time " not in s:
        return None
    try:
        return float(s.rsplit(b"time", 1)[1])
    except ValueError:
        return None


def neustart_zusammensetzen(quelle, neu, ziel, m):
    """Ergebnis eines Neustarts ab ccx-Schritt m mit dem des Quell-Laufs zusammensetzen (Dateistämme ohne Endung, je .frd
    und .dat): Kopf, Netz und Blöcke bis zur Gesamtzeit m aus der Quelle, danach die Blöcke des Neustarts – `_lese_lastfall`
    liest es wie das Ergebnis eines durchgehenden Laufs."""
    grenze = float(m) + 1e-9
    with open(quelle + ".frd", "rb") as f:
        zq = f.read().split(b"\n")
    ende, p = len(zq), None
    for i, z in enumerate(zq):
        if z.startswith(b"    1P"):                     # Parameterzeilen vor einem Ergebnisblock
            p = i if p is None else p
        elif z.startswith(b"  100C"):
            if float(z[12:24]) > grenze:
                ende = p if p is not None else i
                break
            p = None
        elif z.strip() == b"9999":
            ende = i
            break
    try:
        with open(neu + ".frd", "rb") as f:
            zn = f.read().split(b"\n")
    except OSError:
        zn = []
    a = next((i for i, z in enumerate(zn) if z.startswith(b"    1P")), len(zn))
    with open(ziel + ".frd", "wb") as f:
        f.write(b"\n".join(zq[:ende] + zn[a:]))
    with open(quelle + ".dat", "rb") as f:
        dq = f.read().split(b"\n")
    ende = len(dq)
    for i, z in enumerate(dq):
        t = _zeit_kopf(z)
        if t is not None and t > grenze:
            ende = i
            break
    try:
        with open(neu + ".dat", "rb") as f:
            dn = f.read()
    except OSError:
        dn = b""
    with open(ziel + ".dat", "wb") as f:
        f.write(b"\n".join(dq[:ende]) + b"\n" + dn)


KONTAKT_DURCHLAEUFE = 4     # PK1: Kontakt nach wahrem Abstand – höchstens 4 Rechnungen je Lastfall


def kontakt_korrektur(s, folge, netz, auftrag, ablauf):
    """PK1, Kontakt nach wahrem Abstand: nächstes Ereignis (Hauptfläche ab-/zuschalten) aus den Ausgabezeitpunkten `folge`
    eines Laufs mit `ablauf` (InpSchreiber.kontakt_ablauf). Rückgabe: (neuer Ablauf, Text für den Hinweis) oder None, wenn
    die Regel überall erfüllt ist bzw. nichts zu korrigieren ist (kein Kantenbefund, Ereignis schon vorhanden)."""
    alt = list(ablauf.get("ereignisse", ()))
    zeiten = [((k - 1) + tau, i, n, art) for k, tau, i, n, art in alt]
    e = KT.naechstes_ereignis([KT.spalt_vorbereiten(p, netz, auftrag) for p in s.paare], folge, netz.knoten, zeiten)
    if e is None:
        return None
    T = float(e["zeit"])
    m = int(round(T))
    if abs(T - m) < 1e-6:                               # an einem Schrittende: am Anfang des nächsten Schritts
        k, tau = (1, 0.0) if m == 0 else (m, 1.0)
    else:
        k = int(np.floor(T)) + 1
        tau = T - (k - 1)
    if any(i == e["paar"] and n == e["flaeche"] and art == e["art"] and abs(t - T) < 1e-6 for t, i, n, art in zeiten):
        return None
    # PV1: Gegenteil eines Ereignisses derselben Fläche zur selben Zeit (Abschnappen: wieder einschalten → Kraft über Spalt →
    # wieder tauschen) – ein weiterer Durchlauf rechnete nur den Zustand vor dem Ereignis nach (Doku 33 „PV1“ Nr. 14);
    # der Hinweis „Kontakt unzuverlässig“ bleibt
    gegen = ("REMOVE", "UMKEHREN") if e["art"] == "ADD" else ("ADD",)
    if any(i == e["paar"] and n == e["flaeche"] and art in gegen and abs(t - T) < 1e-6 for t, i, n, art in zeiten):
        return None
    kt = auftrag.kontakte[e["paar"]]
    name = f"„{auftrag.bauteile[kt.bauteil_a].name}“ ↔ „{auftrag.bauteile[kt.bauteil_b].name}“"
    if e["art"] in ("REMOVE", "UMKEHREN"):
        text = (f"{name}: bei Zeit {e['zeit_fehler']:.3g} trugen {100 * e['anteil']:.0f} % der Kontaktkraft über einem Spalt "
                f"in der Verlängerung der Fläche {e['flaeche'] + 1} jenseits einer scharfen Kante (Knick "
                f"{e.get('knick', 0.0):.0f}°) – ab Zeit {T:.3g} "
                + (f"ist Fläche {e['flaeche'] + 1} Nebenseite (Rollentausch, die Kante trägt)" if e["art"] == "UMKEHREN"
                   else f"ist Fläche {e['flaeche'] + 1} aus dem Kontakt (die Nachbarfläche übernimmt)"))
    else:
        text = (f"{name}: bei Zeit {e['zeit_fehler']:.3g} drangen {e['knoten']} Knoten bis {e['tiefe']:.3g} mm in die "
                f"abgeschaltete Fläche {e['flaeche'] + 1} ein – Fläche {e['flaeche'] + 1} ab Zeit {T:.3g} wieder im Kontakt")
    neu = {"je_flaeche": set(ablauf.get("je_flaeche", ())) | {e["paar"]},
           "ereignisse": alt + [(k, tau, e["paar"], e["flaeche"], e["art"])]}
    return neu, text


def _folge_faktor(s, auftrag):
    """Dauer eines weiteren Durchlaufs relativ zu diesem (Kontakt nach wahrem Abstand rechnet ab Durchlauf 2 mit den
    Verlaufsinkrementen 0,1/0,25 statt einem Inkrement je Schritt): Verhältnis der geschätzten Inkremente."""
    if auftrag.ausgabe.inkremente == "alle" or not s.steuerung:
        return 1.0
    jetzt = sum(C.inkremente_schaetzen(*x) for x in s.steuerung)
    def verlauf(t):                                           # UK3: Folgeschritte starten mit dem größten Inkrement
        return (VERLAUF_FOLGESTART, NL_INKREMENT_VERLAUF[2]) if t[0] >= 2 and t[1] == 0.0 else NL_INKREMENT_VERLAUF[::2]
    fein = sum(C.inkremente_schaetzen(*(verlauf(t) if x == KONTAKT_INKREMENT[::2] and not t[3] else x))
               for x, t in zip(s.steuerung, s.teilschritte))
    return fein / max(jetzt, 1)


def _lastfall_lauf(ao, lf, auftrag, netz, nu, exe, st, rueckmeldung, abbruch, namen, zeiten, ablauf, durchlauf=1,
                   profil=None, neustart=None, waerme_dt=None):
    """Ein Durchlauf eines Lastfalls: .inp schreiben (mit Kontaktablauf, PK1), ccx rechnen, Ergebnis lesen. Rückgabe
    (Schreiber, Ende des Laufs, Konvergenz, Schritte, Inkremente, Verlauf); Fehler → RechnungFehler (mit Teilergebnis).
    UK1: Fortschritt mit Durchlauf, Programmschritt, Restzeit (`profil` = Profil des Vordurchlaufs mit gleichen
    Inkrementen) und Zwischenständen; `konv` enthält zusätzlich Zeit, Dauer je Schritt und das Profil dieses Durchlaufs.
    UK2: `neustart` (_neustart_plan) – gleicher Anfang wie ein früherer Lastfall → nur die Schritte danach rechnen
    (`konv["neustart"]`); misslingt das Weiterrechnen ohne Konvergenzproblem, rechnet derselbe Lauf von vorn."""
    t0 = time.perf_counter()
    job = f"lf{lf}"
    s = InpSchreiber(auftrag, netz)
    s.kontakt_ablauf = ablauf
    if waerme_dt is not None:                            # TM4: berechnetes Temperaturfeld → Wärmedehnung der Mechanik
        s.waerme_dt, s.waerme_bezug = waerme_dt, W.bezugstemperatur(auftrag)
    n_d = KONTAKT_DURCHLAEUFE if any(k.art != "bonded" for k in auftrag.kontakte) else 1
    _melde(rueckmeldung, "schreiben", f"Lastfall {lf}: Eingabedatei schreiben"
           + (f" (Kontakt nach wahrem Abstand, Durchlauf {durchlauf})" if durchlauf > 1 else ""),
           durchlauf=durchlauf, durchlaeufe=n_d, schritte=len(auftrag.lastschritte))
    s.schreibe(ao.datei(job + ".inp"), lf)
    if not auftrag.rechnung.grosse_verformung:
        # KT2: ein Bauteil ohne eigene Lagerung, nur über ebenen Kontakt gehalten, dessen Last der Kontakt nicht
        # halten kann (Querkraft > μ·N, reibungsfrei quer, Last zieht weg), hat kein Gleichgewicht – vorher rechnete CalculiX
        # über 12 min und meldete „Keine Konvergenz … 0 % der Schrittlast“. Jetzt Abbruch vor der Rechnung mit Ursache.
        # (Große Verformungen: die Kontaktrichtung kann sich drehen – dann nur die Meldung nach der Rechnung.)
        for k_ in range(1, len(auftrag.lastschritte) + 1):
            geh = reibung_ursache(s, auftrag, netz, k_)
            if geh:
                schritt_ = f" (Lastfall {lf}" + (f", Schritt {k_}" if len(auftrag.lastschritte) > 1 else "") + ")"
                raise RechnungFehler("\n".join([geh[0] + schritt_, "Ursache: " + geh[1], "Abhilfe: " + geh[2],
                                                "Die Rechnung wurde nicht gestartet (kein Gleichgewicht möglich)."]),
                                     ao.pfad)
    if ablauf:                                           # Teilschritte für spätere Auswertung aus dem Arbeitsordner
        with open(ao.datei(f"kontakt_ablauf_{job}.json"), "w", encoding="utf-8") as f:
            json.dump({"je_flaeche": sorted(ablauf.get("je_flaeche", ())),
                       "ereignisse": [list(e) for e in ablauf.get("ereignisse", ())]}, f)
    ab = _neustart_inp(ao, job, lf, s, neustart)
    zeiten[f"inp_lf{lf}"] = zeiten.get(f"inp_lf{lf}", 0.0) + time.perf_counter() - t0
    n_d = KONTAKT_DURCHLAEUFE if s.paare else 1
    fehl_neustart = None
    rueckfall = None                                     # CX1: Meldung des PaStiX-Laufs vor dem Rückfall auf SPOOLES
    while True:
        parser = C.CcxZeilen(schritte=len(auftrag.lastschritte), teilschritte=s.teilschritte, steuerung=s.steuerung,
                             profil=profil, durchlauf=durchlauf, durchlaeufe=n_d, folge_faktor=_folge_faktor(s, auftrag))
        rueck = _zwischenstand_rueckmeldung(rueckmeldung, ao, job, lf, s, netz, nu, auftrag, durchlauf, vorspann=ab)
        lauf = C.ccx_starten(ao.pfad, job, threads=st.threads, zeitlimit=st.zeitlimit_s,  # Threads nach Löser (CX1)
                             zeit_vorher=_zeit_bisher(st),
                             ram_reserve_gb=st.ram_reserve_gb, rueckmeldung=rueck, exe=exe,
                             schritte=len(s.teilschritte) or len(auftrag.lastschritte) + s.vorschritt,
                             kontakt=bool(s.paare), parser=parser)
        e = _warte(lauf, abbruch)
        if _rueckfall_spooles(e, ao, job, rueckfall):
            rueckfall = (e.meldung or "")[:300]
            continue
        if ab is None or e.ok or e.grund != "fehler" or _ist_nichtkonvergenz(e.meldung):
            break
        # Weiterrechnen misslungen (z. B. Sicherung nicht lesbar), nicht die Rechnung selbst: derselbe Lauf von vorn
        fehl_neustart = (e.meldung or "")[:300]
        os.replace(ao.datei(job + "_voll.inp"), ao.datei(job + ".inp"))
        ab = _neustart_inp(ao, job, lf, s, neustart, lesen=False)
        if rueckfall is not None:                         # CX1: nach dem Rückfall bleibt es bei SPOOLES
            C.inp_auf_spooles(ao.datei(job + ".inp"))
    p = lauf.parser
    konv = dict(inkremente=len(p.konvergiert), wiederholungen=p.wiederholungen,
                iterationen=sum(1 for z in lauf.zeilen if z.strip().lower().startswith("iteration ")),
                zeit_s=round(e.zeit_s, 2), ccx_schritte=len(s.teilschritte), ausgabe=auftrag.ausgabe.inkremente,
                schritt_dauer=[[k, round(v, 2)] for k, v in sorted(p.schritt_dauer.items())])
    if ab is not None:                                   # UK2: Schritte bis m aus dem früheren Lastfall übernommen
        konv["neustart"] = dict(lastfall=int(ab[0][2:]), ccx_schritt=ab[1])
        roh = ao.datei(f"{job}_ab{ab[1]}")
        for endung in (".frd", ".dat"):
            if os.path.exists(ao.datei(job + endung)):
                os.replace(ao.datei(job + endung), roh + endung)
        neustart_zusammensetzen(ao.datei(ab[0]), roh, ao.datei(job), ab[1])
    if fehl_neustart:
        konv["neustart_fehler"] = fehl_neustart
    if rueckfall is not None:
        konv["rueckfall_spooles"] = rueckfall
        s.hinweise.append(RUECKFALL_TEXT)
    s.profil_lauf = ([x[0] for x in p.punkte], [x[1] for x in p.punkte], e.zeit_s) if p.punkte else None
    if not e.ok:
        meldung = e.meldung
        if e.grund == "fehler" and _ist_nichtkonvergenz(meldung):
            meldung = meldung_nichtkonvergenz(p, auftrag, netz, lf, e.meldung, schreiber=s)
        teil = None
        ok_t = [k["schritt"] - 1 + (k["schrittzeit"] or 0.0) for k in p.konvergiert]
        if ab is not None:                               # Schrittenden bis m aus dem früheren Lastfall
            ok_t = [float(k) for k in range(1, ab[1] + 1)] + ok_t
        try:                                             # bis dahin konvergiertes Ergebnis (Schrittenden bzw. Inkremente)
            sch, ink, vl = _lese_lastfall(ao, job, lf, s, netz, nu, auftrag, zeiten_ok=ok_t)
            texte_teil = []
            if not sch and ink:
                # XS1-Nachtrag (Anwender): Abbruch oder keine Konvergenz IM ersten Lastschritt – vorher gab es dann gar kein
                # Teilergebnis; jetzt ist der zuletzt konvergierte Zwischenschritt das (Teil-)Ende, die übrigen die Stellungen
                letzt = max(ink, key=lambda x: float(x.get("zeit") or 0.0))
                ink = [x for x in ink if x is not letzt]
                k_ = int(letzt.get("schritt") or 1)
                anteil_ = float(letzt.get("zeit") or 0.0) - (k_ - 1)
                sch = [letzt]
                texte_teil.append(f"Teilergebnis bis {100 * anteil_:.0f} % von Lastschritt {k_}: die Rechnung endete vorher; "
                                  f"angezeigt werden der letzte gerechnete Stand und {len(ink)} Zwischenschritte davor.")
            if sch:
                teil = LastfallErgebnis(nummer=lf, name=namen.get(lf, ""), felder=sch[-1], schritte=sch,
                                        zeit_s=e.zeit_s, ram_mb=e.ram_mb, hinweise=texte_teil + list(s.hinweise),
                                        inkremente=ink, verlauf=vl, konvergenz=konv)
        except (OSError, ValueError, IndexError, RechnungFehler):
            teil = None
        raise RechnungFehler(meldung, ao.pfad, teil)
    t0 = time.perf_counter()
    _melde(rueckmeldung, "lesen", f"Lastfall {lf}: Ergebnis lesen")
    schritte, inkremente, verlauf = _lese_lastfall(ao, job, lf, s, netz, nu, auftrag)
    if not schritte:
        raise RechnungFehler(C.meldung_text("Ergebnis leer", "Die Ergebnisdatei enthält keinen Schritt.",
                                            "Arbeitsordner (wird behalten) prüfen."), ao.pfad)
    zeiten[f"lesen_lf{lf}"] = zeiten.get(f"lesen_lf{lf}", 0.0) + time.perf_counter() - t0
    return s, e, konv, schritte, inkremente, verlauf


WAERME_FELDER = tuple(W.FELDER) + ("waermebilanz",)
def _waerme_dehnung_hinweise(w_felder, w_dt, s):
    """TM4: Hinweise zur Wärmedehnung aus dem berechneten Temperaturfeld (Spannungen enthalten sie seit TM4)."""
    out = []
    if not w_dt:
        out.append("Temperaturverteilung berechnet; in diesem Lastfall ist am Ende keine Wärmeänderung wirksam (alle Faktoren "
                   "der Wärme-Randbedingungen 0) – keine Wärmedehnung.")
    else:
        dT = np.asarray(w_felder["nodal_delta_t"], float)
        out.append("Wärmedehnung aus der berechneten Temperatur berücksichtigt (Spannungen und Verformung enthalten sie; "
                   f"Temperaturänderung gegenüber der Bezugstemperatur {np.nanmin(dT):.4g} bis {np.nanmax(dT):.4g} K).")
    if getattr(s, "dt_ignoriert", False):
        out.append("Zusätzlich war eine Temperaturänderung ΔT je Bauteil eingegeben – bei berechneter Temperatur gilt nur die "
                   "berechnete Verteilung, ΔT je Bauteil bleibt unberücksichtigt (Prüfliste).")
    return out


def _waerme_lauf(ao, lf, auftrag, netz, exe, st, rueckmeldung, abbruch, zeiten, vorher, schritt=None):
    """TM2: Wärmerechnung eines Lastfalls (eigener ccx-Lauf, gleiches Netz) → (Felder, Hinweise). `vorher`: {Text der
    Eingabedatei: Felder} – gleiche Wärmeeingabe wie ein früherer Lastfall → dessen Ergebnis, kein neuer Lauf.
    TM4: `schritt` = Lastschritt, dessen Faktoren gelten (Standard: letzter)."""
    from src.postprocessing.waermebilanz import warnung
    t0 = time.perf_counter()
    job = f"waerme_lf{lf}" + ("" if schritt is None else f"_s{schritt}")
    _melde(rueckmeldung, "waerme", f"Lastfall {lf}: Temperatur berechnen …" + ("" if schritt is None else f" (Schritt {schritt})"))
    ws = W.WaermeSchreiber(auftrag, netz)
    ws.schreibe(ao.datei(job + ".inp"), lf, schritt)
    with open(ao.datei(job + ".inp"), encoding="ascii") as f:
        text = f.read().split("\n", 2)[2]                # ohne Überschrift (enthält den Lastfall)
    if text in vorher:
        felder = vorher[text]
        zeiten[job] = time.perf_counter() - t0
        return felder, [h for h in [warnung(felder["waermebilanz"], lf)] if h] + felder["waermebilanz"].get("hinweise", [])
    zeiten[job.replace("waerme_", "waerme_inp_", 1)] = time.perf_counter() - t0
    t1 = time.perf_counter()
    rueckfall = None
    while True:
        lauf = C.ccx_starten(ao.pfad, job, threads=st.threads, zeitlimit=st.zeitlimit_s, zeit_vorher=_zeit_bisher(st),
                             ram_reserve_gb=st.ram_reserve_gb, rueckmeldung=None, exe=exe, schritte=1)
        e = _warte(lauf, abbruch)
        if not _rueckfall_spooles(e, ao, job, rueckfall):    # CX1: PaStiX gescheitert → einmal SPOOLES einkernig
            break
        rueckfall = (e.meldung or "")[:300]
    if not e.ok:
        raise RechnungFehler("Wärmerechnung (Lastfall " + str(lf) + ") gescheitert:\n" + (e.meldung or ""), ao.pfad)
    zeiten[job.replace("waerme_", "waerme_ccx_", 1)] = time.perf_counter() - t1
    t1 = time.perf_counter()
    felder = ws.lese(ao.datei(job + ".frd"), ao.datei(job + ".dat"))
    zeiten[job.replace("waerme_", "waerme_lesen_", 1)] = time.perf_counter() - t1
    felder["waerme_zeit_s"] = round(time.perf_counter() - t0, 3)
    zeiten[job] = time.perf_counter() - t0
    vorher[text] = felder
    _melde(rueckmeldung, "waerme", f"Lastfall {lf}: Temperatur berechnet ({felder['waerme_zeit_s']:.1f} s)")
    return felder, ([h for h in [warnung(felder["waermebilanz"], lf)] if h] + felder["waermebilanz"].get("hinweise", [])
                    + (["Wärmerechnung: " + RUECKFALL_TEXT] if rueckfall is not None else []))


def _waerme_dt(ao, lf, auftrag, netz, exe, st, rueckmeldung, abbruch, zeiten, vorher, w_felder):
    """TM4: Temperaturfeld ΔT = T − T_Bezug je Lastschritt für die Mechanik: {Schritt: ΔT je Knoten}; Schritte ohne Feld
    fehlen. Das Feld des letzten Schritts kommt aus der Wärmerechnung des Lastfalls; für frühere Schritte gilt – weil die
    Wärmeleitung linear ist – ein Vielfaches davon, wenn alle Faktoren der Wärme-Randbedingungen im gleichen Verhältnis
    stehen (Standard: vor dem letzten Schritt alle 0 → kein Feld), sonst eine eigene Wärmerechnung für den Schritt."""
    n = len(auftrag.lastschritte)
    dt_n = np.nan_to_num(np.asarray(w_felder["nodal_delta_t"], float))
    fak_n = W.faktoren_im_lastfall(auftrag, lf, n)
    out = {n: dt_n} if np.any(dt_n) else {}
    for k in range(1, n):
        fak_k = W.faktoren_im_lastfall(auftrag, lf, k)
        g = W.feld_massstab(fak_k, fak_n, linear=not W.hat_strahlung(auftrag))     # TM6: mit Strahlung nichtlinear
        if g is None:
            f_k, _h = _waerme_lauf(ao, lf, auftrag, netz, exe, st, rueckmeldung, abbruch, zeiten, vorher, schritt=k)
            out[k] = np.nan_to_num(np.asarray(f_k["nodal_delta_t"], float))
        elif g != 0.0:
            out[k] = g * dt_n
    return {k: v for k, v in out.items() if np.any(v)}


def rechne(auftrag, shapes, lastfaelle=None, rueckmeldung=None, abbruch=None, basis=None, behalten=None,
           groessenfeld=None, netz_fertig=None, vorlauf_rechnen=None):
    """Exact-Rechnung (alle oder die gewählten Lastfälle). Rückgabe: PraeziseErgebnis; Fehler: RechnungFehler,
    NichtUebersetzt/AuftragFehler (vor dem Vernetzen bzw. beim Schreiben).
    groessenfeld: netzsteuerung.Groessenfeld (PR3) – wird als `groesse.npz` in den Arbeitsordner geschrieben.
    netz_fertig: (Netz, netz_info) eines schon erzeugten Netzes (UA2, U08: Netz merken) – dann kein Vernetzer-Prozess;
    die Prüfsumme (gleiche Geometrie und Netzeinstellungen) liegt beim Aufrufer (netzsteuerung).
    UK3: mit `auftrag.rechnung.ein_schritt` laufen alle Lastschritte in einem ccx-Schritt (Doku 51 § 7.8), wenn die Lasten
    denselben Verlauf haben; sonst Hinweis und Rechnung mit den Lastschritten.
    PV1: `vorlauf_rechnen()` → Vorlauf-Daten (Rapid-Modus ohne Fenster, vorlauf.rechne_vorlauf); wird nach dem Vernetzen nur
    aufgerufen, wenn kein `auftrag.vorlauf` vorliegt und eine Wegvorgabe ein Kontaktbauteil entlang der Kontaktfläche bewegt
    (vorlauf.gleiten_moeglich)."""
    ein, hinweis, alt = None, None, None
    hinweis_gv = None
    gleitend_ = any(getattr(k, "art", "") in ("frictionless", "frictional") for k in auftrag.kontakte)
    if (getattr(auftrag.ausgabe, "zwischen_teile", None) and not auftrag.rechnung.grosse_verformung and gleitend_):
        # GW2 (Anwender „Exact-Ergebnisse genau“): Zwischenschritte mit gleitendem Kontakt → große Verformung. Ohne sie
        # paart CalculiX den Kontakt je Schritt in der verformten Lage, die Bauteile rechnen aber linear – Momentarm-Fehler
        # (Spindel Tr 16×4, nur 1,9° Drehung: 5 Schritte −6,1 %, 10 Schritte −6,6 %; mit großer Verformung +1,8 %, Doku 33 Teil 15)
        auftrag.rechnung.grosse_verformung = True
        hinweis_gv = ("„Große Verformungen“ wurde für diese Rechnung automatisch eingeschaltet: mit Zwischenschritten und gleitendem "
                   "Kontakt rechnet Exact sonst die Hebelarme der verschobenen Kontaktstellen falsch (bis etwa 7 %).")
    elif (getattr(auftrag.ausgabe, "inkremente", "schrittende") == "alle" and not auftrag.rechnung.grosse_verformung
          and gleitend_):
        # KR4 (Punkt 4): mit der Option „alle Inkremente“ (Inkremente 0,1 … 0,25) derselbe Hebelarm-Fehler (Spindel A −6,3 %,
        # B M/F +10,8 %, Doku 33 GW2 Teil 14). Große Verformung hier automatisch einzuschalten wurde gemessen und verworfen:
        # Spindel A 3 298 s statt 212 s und 1 781 N statt 11 781 N (Rechnung im Gewindekontakt festgefahren, Doku 33 „KR4“) –
        # deshalb nur ein Hinweis mit Abhilfe
        hinweis_gv = ("Mit der Ausgabe aller Inkremente (Kraft-Weg-Kurve) und gleitendem Kontakt rechnet Exact ohne „Große "
                      "Verformungen“ die Hebelarme verschobener Kontaktstellen nur näherungsweise: bei Drehung im Kontakt "
                      "(z. B. Gewinde) können Kräfte und Momente um einige Prozent abweichen (Spindel −6 %). Genauer: "
                      "„Zwischenschritte mitrechnen“ beim Start wählen (dann rechnet Exact mit großer Verformung); der Endwert "
                      "ohne Kraft-Weg-Kurve (Ausgabe „Schrittende“) ist davon nicht betroffen.")
    gleitweg = VL.gleitweg_tabelle(auftrag)             # PV1: Gleitweg über den Lastschritten des Projekts (vor „ein Schritt“)
    VL.gleitweg_setzen(auftrag.vorlauf, auftrag)
    if auftrag.rechnung.ein_schritt:
        stufen, grund = ein_schritt_stufen(auftrag)
        if stufen is None and len(auftrag.lastschritte) < 2:
            pass
        elif stufen is None:
            # XS1 (N96): verständlich und vollständig; bei nur einem Lastschritt gibt es nichts zusammenzufassen → kein Hinweis
            # (CalculiX wählt die Schrittweite dort ohnehin selbst, die Zwischenschritte zeigt der Regler)
            hinweis = (f"Die Einstellung „Alle Lastschritte in einem Schritt rechnen“ wurde nicht verwendet, weil {grund}. "
                       f"Gerechnet wurde mit den {len(auftrag.lastschritte)} Lastschritten wie eingestellt; das Ergebnis "
                       "ist dadurch nicht ungenauer.")
        else:
            ein = (stufen, auftrag.ausgabe.inkremente)
            alt = ein_schritt_setzen(auftrag)
            auftrag.ausgabe.zwischenstufen = list(stufen)      # EX1/E5: Stufen genau treffen (Teilschritte)
    try:
        erg = _rechne(auftrag, shapes, lastfaelle, rueckmeldung, abbruch, basis, behalten, groessenfeld, netz_fertig, ein,
                      vorlauf_rechnen=vorlauf_rechnen, gleitweg=gleitweg)
    finally:
        if alt is not None:
            ein_schritt_zurueck(auftrag, alt)
            auftrag.ausgabe.zwischenstufen = None
    for h_ in (hinweis_gv, hinweis):
        if h_:
            erg.hinweise.append(h_)
    return erg


def ein_schritt_ergebnisse(stufen, schritte, inkremente, vorschritt=False):
    """UK3: Ergebnisse der Lastschritte aus einer Rechnung in einem Schritt: Schritt k = das Inkrement, dessen Laststufe
    der Stufe am Ende des Schritts am nächsten liegt (ohne Interpolation), der letzte Schritt = Ende der Rechnung.
    Mit Vorschritt (Kontakt schließen) rampt der Schritt von 1 % auf 100 % der Last: Laststufe = 1 % + 99 % · Zeit.
    Rückgabe: (Ergebnisse, Hinweistexte bei Abweichung über 0,5 Prozentpunkten)."""
    inkr = [x for x in inkremente if x.get("zeit") is not None]
    v = VOR_ANTEIL if vorschritt else 0.0
    out, texte = [], []
    for k, g in enumerate(stufen, 1):
        if k == len(stufen) or not inkr:
            pf = dict(schritte[-1])
            ist = 1.0
        else:
            nah = min(inkr, key=lambda x: abs(v + (1.0 - v) * float(x["zeit"]) - g))
            pf, ist = dict(nah), v + (1.0 - v) * float(nah["zeit"])
        pf["schritt"], pf["laststufe"], pf["laststufe_soll"] = k, ist, float(g)
        out.append(pf)
        if abs(ist - g) > 0.005:
            texte.append(f"Schritt {k}: nächstliegendes Inkrement bei {100 * ist:.1f} % statt {100 * g:.1f} % der Endlast.")
    if texte:
        texte.insert(0, "Ein-Schritt-Rechnung: die Ergebnisse der Lastschritte stammen vom nächstliegenden Inkrement "
                        "(CalculiX trifft die Stufen nicht genau, wenn es die Inkremente selbst wählt).")
    return out, texte


def _rechne(auftrag, shapes, lastfaelle, rueckmeldung, abbruch, basis, behalten, groessenfeld, netz_fertig, ein_schritt=None,
            vorlauf_rechnen=None, gleitweg=None):
    """Rumpf von `rechne`; ein_schritt = (Stufen, ursprüngliche Ausgabe je Inkrement) bei der Option „ein Schritt“."""
    from src.praezise.geometrie import schreibe_brep
    t_ges = time.perf_counter()
    zeiten = {}
    rueckmeldung = _protokoll_rueckmeldung(rueckmeldung)
    vorab_pruefen(auftrag)
    fehler = auftrag.pruefen()
    if fehler:
        raise RechnungFehler("Auftrag fehlerhaft: " + " ".join(fehler))
    nummern = [lf.nummer for lf in auftrag.lastfaelle] if lastfaelle is None else [int(k) for k in lastfaelle]
    namen = {lf.nummer: lf.name for lf in auftrag.lastfaelle}
    exe = C.finde_ccx()
    st = auftrag.rechnung
    st._t_start = t_ges                                  # E10 (OP2): Zeitlimit für die ganze Rechnung
    behalten = st.arbeitsordner_behalten if behalten is None else behalten
    ao = C.Arbeitsordner(auftrag.name, basis=basis, behalten=behalten)
    with ao:
        t0 = time.perf_counter()
        schreibe_brep(shapes, ao.datei("modell.brep"))
        if groessenfeld is not None:
            groessenfeld.speichern(ao.datei("groesse.npz"))
            auftrag.netz.groessenfeld = {"datei": "groesse.npz"}
        auftrag.speichern(ao.datei("auftrag.json"))
        zeiten["vorbereiten"] = time.perf_counter() - t0
        t0 = time.perf_counter()
        if netz_fertig is not None:                      # UA2 (U08): vorhandenes Netz übernehmen, nicht neu vernetzen
            netz, info = netz_fertig[0], dict(netz_fertig[1] or {})
            info["wiederverwendet"] = True
            # XS1-Zusatz: das Netz auch in den Arbeitsordner legen – ohne netz.npz bot das Programm nach einem Abbruch oder
            # einer Nichtkonvergenz kein Teilergebnis an (_praezise_teilergebnis_anbieten), sobald das Netz wiederverwendet war
            try:
                netz.speichern(ao.datei("netz.npz"))
            except Exception as e_:                       # noqa: BLE001 – nur für das Teilergebnis nötig
                print(f"Netz nicht in den Arbeitsordner geschrieben: {e_}")
            _melde(rueckmeldung, "vernetzen", "Vorhandenes Netz wird verwendet (nicht neu vernetzt)")
        else:
            lauf = C.python_starten("src.praezise.vernetzer", [ao.pfad], ao.pfad, zeitlimit=st.zeitlimit_s,
                                    ram_reserve_gb=st.ram_reserve_gb, rueckmeldung=rueckmeldung)
            e = _warte(lauf, abbruch)
            if not e.ok:
                raise RechnungFehler(e.meldung, ao.pfad)
            netz = Netz.laden(ao.datei("netz.npz"))
            with open(ao.datei("netz_info.json"), encoding="utf-8") as f:
                info = json.load(f)
        for kd in info.get("kontakte") or []:            # Kontaktflächen aus dem Vernetzer (PR6, Abstand OCP)
            k = auftrag.kontakte[int(kd["index"])]
            k.flaechen_a, k.flaechen_b = list(kd["a"]), list(kd["b"])
        zeiten["vernetzen"] = time.perf_counter() - t0
        # EX6: fein vernetzte Kontaktrundungen (netzsteuerung.kontakt_rundungen) → kleine Inkremente beim Gleiten (inp_schreiben)
        netz.kontakt_rundungen = list((info.get("groessenfeld") or {}).get("kontakt_rundungen") or [])
        n0 = len(netz.knoten)
        nu = np.zeros(n0)
        for t, b in enumerate(auftrag.bauteile):
            nu[np.unique(netz.tets[netz.tet_teil == t])] = b.werkstoff.nu
        ergebnisse, hinweise = {}, list(info.get("kontakt_hinweise") or [])   # EX1/E3: Kontaktpaarung beim Vernetzen
        if auftrag.vorlauf is None and vorlauf_rechnen is not None:
            # PV1: Rapid-Modus-Vorlauf nur, wenn ein Kontaktbauteil entlang der Kontaktfläche geschoben wird (nicht beim
            # Zusammendrücken wie am O-Ring P20) – das zeigt erst das Netz (Druckrichtung der ebenen Seite)
            t0 = time.perf_counter()
            if VL.gleiten_moeglich(KT.paare(netz, auftrag), auftrag):
                _melde(rueckmeldung, "vorlauf", "Kontakt-Vorlauf: Rapid-Modus rechnet den Kontaktverlauf (großes Gleiten)")
                auftrag.vorlauf = vorlauf_rechnen()
                if auftrag.vorlauf:
                    auftrag.vorlauf["gleitweg"] = gleitweg
                    auftrag.vorlauf["zeit_s"] = time.perf_counter() - t0
            zeiten["vorlauf_pruefen"] = time.perf_counter() - t0
        t0 = time.perf_counter()                        # UK2: gleicher Anfang mehrerer Lastfälle → Neustart statt von vorn
        # MS2: mit Werkstoffen je Lastfall kein Neustart aus einem früheren Lastfall (andere Steifigkeit von Anfang an)
        neustart = (_neustart_plan(auftrag, netz, nummern, ao) if len(nummern) > 1 and ist_nichtlinear(auftrag)
                    and not hat_lastfall_werkstoffe(auftrag) else None)
        zeiten["neustart_plan"] = time.perf_counter() - t0
        waerme_vorher = {}
        mechanik = W.hat_mechanik(auftrag)
        auftrag_basis, nu_basis = auftrag, nu
        for lf in nummern:
            # MS2 (Materialstudie): Lastfall mit eigenen Werkstoffen → eigener Auftrag (Bauteil-Werkstoffe dieses Lastfalls)
            # und eigene Querdehnzahl je Knoten; die Eingabedatei lf<k>.inp trägt dessen *MATERIAL. Ohne: unverändert.
            auftrag = auftrag_fuer_lastfall(auftrag_basis, lf)
            nu = nu_basis
            if auftrag is not auftrag_basis:
                nu = np.zeros(n0)
                for t, b in enumerate(auftrag.bauteile):
                    nu[np.unique(netz.tets[netz.tet_teil == t])] = b.werkstoff.nu
            # TM2: Wärmerechnung vor der Mechanik (gleiches Netz); ohne Lager/Lasten nur die Wärme
            w_felder, w_hinweise = (_waerme_lauf(ao, lf, auftrag, netz, exe, st, rueckmeldung, abbruch, zeiten,
                                                 waerme_vorher) if W.hat_waerme(auftrag) else (None, []))
            if not mechanik and w_felder is not None:
                pf = dict(W.leere_mechanik(n0), **w_felder, schritt=1, inkrement=1, zeit=1.0)
                hinweise += [h for h in w_hinweise if h not in hinweise]
                ergebnisse[lf] = LastfallErgebnis(nummer=lf, name=namen.get(lf, ""), felder=pf, schritte=[pf],
                                                  zeit_s=float(w_felder.get("waerme_zeit_s", 0.0)), hinweise=w_hinweise)
                continue
            # PK1, Kontakt nach wahrem Abstand: meldet die Spaltprüfung Kraft ohne Berührung jenseits einer scharfen Kante,
            # wird der Lastfall mit Kontaktpaaren je Hauptfläche wiederholt und die Fläche, gegen deren Verlängerung
            # CalculiX misst, ab dem letzten richtigen Zeitpunkt abgeschaltet (bei Durchdringung wieder eingeschaltet)
            w_dt = (_waerme_dt(ao, lf, auftrag, netz, exe, st, rueckmeldung, abbruch, zeiten, waerme_vorher, w_felder)
                    if w_felder is not None else None)       # TM4: Wärmedehnung aus dem berechneten Feld
            ablauf, korrekturen, ausgabe, ccx_zeit = {}, [], auftrag.ausgabe.inkremente, 0.0
            profil, je_durchlauf = None, []                 # UK1: Restzeit aus dem Vordurchlauf, Zahlen je Durchlauf
            # PV1 (Doku 51 § 10.12): Kontakt-Ereignisse aus dem Voxel-Vorlauf schon im ersten Durchlauf setzen; die
            # Spaltprüfung (kontakt_korrektur) bleibt als Sicherung, Felder je Inkrement von Anfang an (genaue Zeitpunkte)
            vl, vl_paare, vl_proto = VL.fuer_lastfall(auftrag.vorlauf, lf), [], []
            if vl:
                t0 = time.perf_counter()
                vl_paare = KT.paare(netz, auftrag)
                ablauf, vl_proto = VL.ablauf_aus_vorlauf(vl, vl_paare, netz, auftrag,
                                                         stufen=ein_schritt[0] if ein_schritt is not None else None)
                zeiten["vorlauf_uebersetzen"] = time.perf_counter() - t0
            vl_ablauf = dict(ablauf)
            try:
                # EX6: gleitet eine fein vernetzte Kontaktrundung (Netz.kontakt_rundungen), prüft die Spaltprüfung auch ohne
                # Vorlauf je Inkrement von Anfang an – sonst rechnete der erste Durchlauf nur, um festzustellen, dass er die
                # Felder je Inkrement braucht (V9: 4 statt 3 Durchläufe zu je ≈ 4 600 s, Doku 33 „EX6“)
                if ablauf or any(r.get("gegen") for r in getattr(netz, "kontakt_rundungen", None) or []):
                    auftrag.ausgabe.inkremente = "alle"
                for durchlauf in range(1, KONTAKT_DURCHLAEUFE + 1):
                    s, e, konv, schritte, inkremente, verlauf = _lastfall_lauf(
                        ao, lf, auftrag, netz, nu, exe, st, rueckmeldung, abbruch, namen, zeiten, ablauf, durchlauf,
                        profil=profil, neustart=neustart, waerme_dt=w_dt)
                    ccx_zeit += e.zeit_s
                    je_durchlauf.append(dict(durchlauf=durchlauf, **konv))
                    profil = getattr(s, "profil_lauf", None)
                    # XS1: Zwischenschritte (ausgabe.stellungen) zählen hier nicht – Prüfung wie ohne sie
                    je_k = inkremente if auftrag.ausgabe.inkremente == "alle" else []
                    neu = kontakt_korrektur(s, je_k or schritte, netz, auftrag, s.kontakt_ablauf) if s.paare else None
                    if neu is None:
                        break
                    if auftrag.ausgabe.inkremente != "alle":     # Zeitpunkte genau bestimmen: Felder je Inkrement
                        auftrag.ausgabe.inkremente = "alle"
                        profil = None                           # andere Inkremente: Profil passt nicht
                        continue
                    if durchlauf == KONTAKT_DURCHLAEUFE:
                        korrekturen.append(f"nach {durchlauf} Durchläufen nicht behoben – {neu[1]}")
                        break
                    ablauf = neu[0]
                    korrekturen.append(neu[1])
            finally:
                auftrag.ausgabe.inkremente = ausgabe
            if neustart is not None:                    # Eingabe und Sicherungen des letzten Laufs für spätere Lastfälle
                neustart["laeufe"][lf] = dict(teile=s.neustart_teile, geschrieben=set(s.neustart_geschrieben))
            konv = dict({k: konv[k] for k in ("inkremente", "wiederholungen", "iterationen")}, durchlaeufe=je_durchlauf)
            if vl_proto or vl_ablauf:
                konv["vorlauf"] = dict(ereignisse=[list(x) for x in vl_ablauf.get("ereignisse", ())],
                                       protokoll=VL._json(vl_proto), quelle=(vl or {}).get("quelle", ""))
            ein_texte = []
            if ein_schritt is not None:                 # UK3: Ergebnisse der Laststufen aus den Inkrementen wählen
                schritte, ein_texte = ein_schritt_ergebnisse(ein_schritt[0], schritte, inkremente, bool(s.vorschritt))
                if ein_schritt[1] != "alle":
                    inkremente = []
            elif ausgabe != "alle":                      # XS1: sonst nur die gewählten Zwischenschritte (schlank)
                inkremente = (_stellungen_auswahl(inkremente, schritte)
                              if getattr(auftrag.ausgabe, "stellungen", False) else [])
            zeiten[f"ccx_lf{lf}"] = ccx_zeit
            t0 = time.perf_counter()
            lf_hinweise = (list(s.hinweise) + plastik_pruefen(auftrag, netz, schritte[-1])
                           + eigenspannung_pruefen(auftrag, netz, schritte[-1])                   # KP1 (N109)
                           + verformung_pruefen(auftrag, netz, schritte[-1]) + temperaturen_pruefen(auftrag, s, lf)
                           + H.pruefen(auftrag, netz, schritte[-1]))          # PR5: Gummi (Stabilität, Verzerrung)
            lf_hinweise += ein_texte
            if vl_ablauf:
                lf_hinweise.append(f"Kontakt nach wahrem Abstand (Lastfall {lf}): Ereignisse aus dem Rapid-Modus übernommen – "
                                   + VL.ablauf_text(vl_ablauf, auftrag) + ".")
            if korrekturen:
                lf_hinweise.append(f"Kontakt nach wahrem Abstand (Lastfall {lf}, {durchlauf} Durchläufe): "
                                   + "; ".join(korrekturen) + ".")
            if vl:                                          # PV1: Kontaktkraft Rapid ↔ Exact je Programmschritt
                vgl = VL.vergleich(vl, schritte, vl_paare or KT.paare(netz, auftrag))
                konv["vergleich_schnell"] = VL._json(vgl)
                lf_hinweise += VL.vergleich_hinweise(vgl, auftrag)
            for pf in schritte[:-1] + (inkremente if ausgabe == "alle" else []):
                plastik_pruefen(auftrag, netz, pf)       # Auslastungsfeld auch je Schritt/Inkrement
            if w_felder is not None:                     # TM2: Temperaturfeld zu jedem Schritt/Inkrement (gilt im letzten)
                for pf in schritte + inkremente:
                    pf.update({k: w_felder[k] for k in WAERME_FELDER if k in w_felder})
                lf_hinweise += w_hinweise + _waerme_dehnung_hinweise(w_felder, w_dt, s)
            zeiten[f"lesen_lf{lf}"] = zeiten.get(f"lesen_lf{lf}", 0.0) + time.perf_counter() - t0
            hinweise += [h for h in lf_hinweise if h not in hinweise]
            ergebnisse[lf] = LastfallErgebnis(nummer=lf, name=namen.get(lf, ""), felder=schritte[-1], schritte=schritte,
                                              zeit_s=ccx_zeit, ram_mb=e.ram_mb, hinweise=lf_hinweise,
                                              inkremente=inkremente, verlauf=verlauf, konvergenz=konv)
        auftrag = auftrag_basis                          # MS2: Ergebnis trägt den Auftrag mit den Grundwerkstoffen
        for n in os.listdir(ao.pfad):                    # Sicherungen (UK2) sind nach der Rechnung wertlos und groß
            if n.endswith((".rout", ".rin")):
                try:
                    os.remove(ao.datei(n))
                except OSError:
                    pass
    zeiten["gesamt"] = time.perf_counter() - t_ges
    if auftrag.vorlauf and auftrag.vorlauf.get("zeit_s") is not None:      # PV1: Rapid-Modus-Vorlauf (vor rechne)
        zeiten["vorlauf"] = float(auftrag.vorlauf["zeit_s"])
    return PraeziseErgebnis(auftrag=auftrag, netz=netz, netz_info=info, lastfaelle=ergebnisse, zeiten=zeiten,
                            ordner=ao.pfad if behalten else None, hinweise=hinweise)
