"""Ablauf und Prozessmodell der Exact-Rechnung (PR1, Doku 51 § 2.3–2.5).

* Arbeitsordner je Rechnung unter %TEMP%\\TensorV_praezise (Auftrag als JSON, .brep, Netz, .inp, .frd, .dat, Protokolle);
  nach Erfolg gelöscht, bei Fehler oder auf Wunsch behalten (Fehlersuche); Ordner älter als 7 Tage räumt der nächste
  Lauf weg.
* Jeder Rechenschritt läuft in einem **eigenen Prozess** (Vernetzer: `python -m src.praezise.vernetzer`, PR2;
  Rechenkern: `ccx.exe`). Die Ausgabe wird in einem Lesefaden zeilenweise gelesen und als `Fortschritt` (Phase, Schritt,
  Inkrement, Newton-Iteration, Residuum) gemeldet; ein Wächterfaden prüft Zeitlimit und freien Arbeitsspeicher.
  Nichts davon blockiert den Aufrufer: `start()` kehrt sofort zurück, `warte()` holt das Ergebnis.
* Abbruch: `abbrechen()` beendet den Prozess (PR0: 0,04 s, kein Prozess bleibt übrig).
* Fehlertexte für Anwender (deutsch, Ursache und Abhilfe) aus der Ausgabe von ccx (`FEHLERBILDER`).

Kein Qt: die Oberfläche (PR7) hängt `rueckmeldung` an ein Signal.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ORDNER_BASIS = os.path.join(tempfile.gettempdir(), "TensorV_praezise")
PROTOKOLL_PRAEFIX = "@@ "            # Fortschrittszeilen eigener Python-Prozesse: "@@ {json}"


class RechenkernFehlt(RuntimeError):
    pass


@dataclass
class Fortschritt:
    phase: str                         # vernetzen | rechnen | lesen | zwischenstand | …
    schritt: int = 0                   # Lastschritt des Programms (UK1: auch bei Teilschritten/Vorschritt; 0 = Vorschritt)
    inkrement: int = 0                 # Inkrement im ccx-Schritt (zählt je ccx-Schritt ab 1)
    versuch: int = 0
    iteration: int = 0
    residuum: float | None = None      # größte Restkraft / mittlere Kraft (ccx „largest residual force“/„time avg. forc“)
    schrittzeit: float | None = None   # Anteil des ccx-Schritts (0…1) am Ende des Inkrements
    schrittweite: float | None = None  # U123: Schrittweite des laufenden Versuchs („increment size=“, Anteil des ccx-Schritts)
    zeit_s: float = 0.0
    text: str = ""
    schritte: int = 0                  # Zahl der Lastschritte des Programms (0 = unbekannt)
    anteil: float | None = None        # Fortschritt dieses Durchlaufs 0…1 (zuletzt konvergierter Stand, PR4)
    rest_s: float | None = None        # geschätzte Restzeit dieses Durchlaufs (s), UK1: aus Inkrementen bzw. Vordurchlauf
    # UK1 (Doku 51 § 7.7): Durchläufe, ccx-Schritte, Zähler, Restzeit mit weiteren Durchläufen, Dauer je Schritt, Zwischenstand
    durchlauf: int = 0                 # Kontakt nach wahrem Abstand: Durchlauf d (0 = ohne Angabe)
    durchlaeufe: int = 0               # … von höchstens D
    ccx_schritt: int = 0               # Schritt der Eingabedatei (Vorschritt und Teilschritte mitgezählt)
    ccx_schritte: int = 0
    inkremente_fertig: int = 0         # konvergierte Inkremente in diesem Durchlauf
    iterationen: int = 0               # Iterationen in diesem Durchlauf (auch die verworfener Versuche)
    wiederholungen: int = 0            # verworfene Versuche (Halbierungen) in diesem Durchlauf
    rest_max_s: float | None = None    # Restzeit, falls alle weiteren Durchläufe nötig werden (obere Schätzung)
    rest_art: str = ""                 # Grundlage der Restzeit: "vordurchlauf" | "inkremente" | "anteil"
    schritt_dauer: dict = field(default_factory=dict)   # Programmschritt → Dauer (s) der fertigen Schritte
    zwischenstand: int = 0             # Programmschritt, dessen Felder schon lesbar sind (Phase "zwischenstand")
    zwischen_lesen: object = field(default=None, repr=False)   # () → Programmgrößen dieses Schritts (rechnung)

    def zeile(self):
        t = f"{self.phase}: " + (f"Durchlauf {self.durchlauf} von höchstens {self.durchlaeufe}, "
                                 if self.durchlauf and self.durchlaeufe > 1 else "")
        if self.zwischenstand:                 # UA8 U106/E5: Zwischenstand eines fertigen Lastschritts ist vorläufig
            t += f"vorläufig – Zwischenstand Lastschritt {self.zwischenstand} lesbar, "
        t += f"Schritt {self.schritt}" + (f" von {self.schritte}" if self.schritte else "")
        t += f", Inkrement {self.inkrement}, Iteration {self.iteration}"
        if self.versuch > 1:                                     # U123: automatisch kleinere Schrittweite
            t += f", Versuch {self.versuch} (kleinere Schrittweite)"
        if self.schrittweite is not None:
            t += f", Schrittweite {schrittweite_text(self.schrittweite)}"
        if self.residuum is not None:
            t += f", Residuum {self.residuum:.2e}"
        if self.anteil is not None:
            t += f", {100 * self.anteil:.0f} %"
        if self.rest_s is not None:
            t += f", noch ca. {self.rest_s:.0f} s"
        if self.ccx_schritte and self.ccx_schritt:       # UA8 U106/E5: Teilschritt (ccx-Schritt) je Rückmeldung
            t += f", Teilschritt {self.ccx_schritt} von {self.ccx_schritte}"
        return t


@dataclass
class LaufErgebnis:
    ok: bool
    rc: int | None
    zeit_s: float
    ram_mb: float
    grund: str | None = None           # None | abbruch | zeitlimit | ram | fehler
    fehler: list = field(default_factory=list)       # Zeilen mit *ERROR
    meldung: str = ""                  # Text für den Anwender (Titel, Ursache, Abhilfe)
    fortschritt: Fortschritt | None = None
    protokoll: str = ""


# ---------------------------------------------------------------------------------------------- Rechenkern finden
def finde_ccx():
    """Pfad zum Rechenkern: Umgebungsvariable FEM_CCX, dann das offizielle Windows-Paket rechenkern/bin/ccx_static.exe
    (CX1: dhondt.de, unverändert, mit PaStiX), dasselbe im Benutzer-Datenordner (vom Anwender über „Rechenkern einrichten“
    geladen, LZ3: %LOCALAPPDATA%\\TensorV\\rechenkern\\bin), dann rechenkern/bin/ccx.exe, dann PATH. Der frühere
    conda-forge-Rückfall (rechenkern/cf, nur SPOOLES) ist entfernt (VR1): eine Solvervariante, das offizielle Paket."""
    from src import appdaten
    kandidaten = [os.environ.get("FEM_CCX"), os.path.join(ROOT, "rechenkern", "bin", "ccx_static.exe"),
                  os.path.join(appdaten._basis_lokal(), appdaten.NAME, "rechenkern", "bin", "ccx_static.exe"),
                  os.path.join(ROOT, "rechenkern", "bin", "ccx.exe"), shutil.which("ccx_static"),
                  shutil.which("ccx"), shutil.which("ccx.exe")]
    for k in kandidaten:
        if k and os.path.isfile(k):
            return k
    raise RechenkernFehlt(meldung_text(
        "Rechenkern CalculiX nicht gefunden",
        "Die Exact-Rechnung braucht das Programm ccx_static.exe (CalculiX 2.23, offizielles Paket für Windows).",
        "Menü Hilfe → „Rechenkern einrichten …“ lädt ihn automatisch vom Autor (Internet nötig, ca. 60 MB). "
        "Alternativ ccx_static.exe aus calculix_2.23_4win.zip in den Ordner „rechenkern\\bin“ neben das Programm legen "
        "oder den Pfad in der Umgebungsvariablen FEM_CCX angeben. Die Rapid-Rechnung bleibt ohne ccx nutzbar."))


def kann_pastix(exe=None):
    """CX1: hat das Programm den Gleichungslöser PaStiX? Das offizielle Windows-Paket `ccx_static.exe` ja (Doku 51 § 1.7),
    ein anderes `ccx.exe` (z. B. aus PATH) nein (nur SPOOLES). `exe=None`: das Programm, das finde_ccx wählt (ohne Rechenkern: nein)."""
    if exe is None:
        try:
            exe = finde_ccx()
        except RechenkernFehlt:
            return False
    return os.path.basename(str(exe)).lower().startswith("ccx_static")


def loeser_fuer(gewuenscht="AUTO", exe=None):
    """CX1: Gleichungslöser für die Eingabedatei. „AUTO“ (Standard): PaStiX, wenn das Programm ihn hat, sonst SPOOLES.
    Ein ausdrücklich gewählter Löser bleibt (PASTIX ohne PaStiX im Programm → SPOOLES)."""
    g = str(gewuenscht or "AUTO").upper()
    if g in ("AUTO", "PASTIX"):
        return "PASTIX" if kann_pastix(exe) else "SPOOLES"
    return g


_LOESER_ZEILE = re.compile(r"^\*(?:STATIC|HEAT TRANSFER|COUPLED TEMPERATURE-DISPLACEMENT)\b.*?\bSOLVER\s*=\s*([A-Z ]+?)\s*(?:,|$)",
                           re.IGNORECASE | re.MULTILINE)


_KNOTEN_BLOCK = re.compile(r"^\*NODE[ \t]*(?:,[^\n]*)?\n(.*?)(?=^\*|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL)


def inp_angaben(pfad):
    """CX1: (Gleichungslöser, mit Kontakt?, Zahl der Knoten) aus einer Eingabedatei – Löser der ersten Schrittzeile mit SOLVER
    (ohne Angabe: „STANDARD“, wie SPOOLES behandelt), Kontakt = *CONTACT PAIR vorhanden, Knoten = Zeilen der *NODE-Blöcke
    (ohne *NODE FILE/PRINT/OUTPUT); Datei fehlt → („STANDARD“, False, None)."""
    try:
        with open(pfad, encoding="ascii", errors="replace") as f:
            text = f.read()
    except OSError:
        return "STANDARD", False, None
    m = _LOESER_ZEILE.search(text)
    knoten = sum(sum(1 for z in b.group(1).splitlines() if z.strip() and not z.startswith("**"))
                 for b in _KNOTEN_BLOCK.finditer(text))
    return ((m.group(1).strip().upper() if m else "STANDARD"), bool(re.search(r"^\*CONTACT PAIR", text, re.I | re.M)), knoten)


def inp_loeser_kontakt(pfad):
    """CX1: (Gleichungslöser, mit Kontakt?) aus einer Eingabedatei (inp_angaben)."""
    return inp_angaben(pfad)[:2]


def inp_auf_spooles(pfad):
    """CX1-Rückfall: SOLVER=PASTIX in der Eingabedatei durch SOLVER=SPOOLES ersetzen. Rückgabe: True, wenn ersetzt."""
    try:
        with open(pfad, encoding="ascii", errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    neu = re.sub(r"(\bSOLVER\s*=\s*)PASTIX\b", r"\1SPOOLES", text, flags=re.IGNORECASE)
    if neu == text:
        return False
    with open(pfad, "w", encoding="ascii", errors="replace") as f:
        f.write(neu)
    return True


def threads_standard():
    try:
        import psutil
        return psutil.cpu_count(logical=False) or os.cpu_count() or 1
    except ImportError:
        return os.cpu_count() or 1


# ---------------------------------------------------------------------------------------------- Arbeitsordner
class Arbeitsordner:
    """Ordner einer Rechnung. Als Kontext: bei Ausnahme behalten, sonst nach `behalten` löschen."""

    def __init__(self, name="rechnung", basis=None, behalten=False, alte_tage=7):
        self.basis = basis or ORDNER_BASIS
        os.makedirs(self.basis, exist_ok=True)
        alte_aufraeumen(self.basis, alte_tage)
        sauber = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name))[:40] or "rechnung"
        self.pfad = tempfile.mkdtemp(prefix=f"{sauber}_{time.strftime('%Y%m%d_%H%M%S')}_", dir=self.basis)
        self.behalten = behalten

    def datei(self, name):
        return os.path.join(self.pfad, name)

    def aufraeumen(self):
        shutil.rmtree(self.pfad, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, typ, wert, tb):
        if typ is None and not self.behalten:
            self.aufraeumen()
        return False


def alte_aufraeumen(basis=None, tage=7):
    """Arbeitsordner, die älter als `tage` sind, löschen (behaltene Fehlerfälle früherer Läufe)."""
    basis = basis or ORDNER_BASIS
    grenze = time.time() - tage * 86400
    try:
        eintraege = os.listdir(basis)
    except OSError:
        return 0
    n = 0
    for e in eintraege:
        p = os.path.join(basis, e)
        try:
            if os.path.isdir(p) and os.path.getmtime(p) < grenze:
                shutil.rmtree(p, ignore_errors=True)
                n += 1
        except OSError:
            pass
    return n


# ---------------------------------------------------------------------------------------------- Ausgabe von ccx lesen
_RE_ZAHL = r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)"


def schrittweite_text(x):
    """Schrittweite für die Anzeige (deutsches Komma): „0,025“, bei sehr kleinen Werten „1,00e-05“ (U123)."""
    s = f"{x:.4g}" if abs(x) >= 1e-3 or x == 0 else f"{x:.2e}"
    return s.replace(".", ",")


def inkremente_schaetzen(start, groesst, rest=1.0, wachstum=1.5, gleich=2):
    """Zahl der Inkremente, mit denen ccx die Schrittzeit `rest` zurücklegt, wenn es schnell konvergiert (UK1): `gleich`
    Inkremente mit `start`, danach je Inkrement × `wachstum` (STEUERUNG_INKREMENTE: D_D = 1,5), höchstens `groesst`, das
    letzte bis zum Schrittende. Referenzlauf Schnapphaken (Start 0,1, größtes 0,25): 0,1 0,1 0,15 0,225 0,25 0,175 = 6."""
    start = max(float(start), 1e-6)
    groesst = max(float(groesst), start)
    n, t, d = 0, 0.0, start
    while t < rest - 1e-9 and n < 100000:
        t += min(d, rest - t)
        n += 1
        if n >= gleich:
            d = min(d * wachstum, groesst)
    return n


class CcxZeilen:
    """Zustand aus der Konsolenausgabe von ccx (Format wie Doku 51 § 2.4): liefert je wichtiger Zeile einen Fortschritt.

    Für die Meldung bei Nichtkonvergenz (PR4) merkt er sich je konvergiertem Inkrement (Schritt, Inkrement, Schrittzeit,
    Inkrementgröße, größter Verschiebungszuwachs) in `konvergiert`, die Zahl der Wiederholungen (`wiederholungen`) und
    den Ort der größten Restkraft der letzten Iteration (`rest_ort` = (Knoten-Id, Freiheitsgrad, Restkraft)).

    UK1 (Doku 51 § 7.7): `teilschritte` (InpSchreiber.teilschritte, je ccx-Schritt (Programmschritt k, τ0, τ1, Vorschritt))
    rechnet ccx-Schritte in Programmschritte um – gemeldet wird „Schritt k von N“ des Programms und der Lastanteil über alle
    N Schritte, auch mit Vorschritt und Teilschritten (vorher „Schritt 1 von 11“). `steuerung` (je ccx-Schritt (Start,
    größtes Inkrement)) und `profil` (Vordurchlauf: [(Programmzeit, s)] und Gesamtzeit) dienen der Restzeit; `folge_faktor`
    schätzt die Dauer eines weiteren Durchlaufs relativ zu diesem (feinere Inkremente). Je konvergiertem Inkrement merkt er
    sich (Programmzeit, Zeit, Iterationen) in `punkte` (Profil für den nächsten Durchlauf) und je fertigem Programmschritt
    die Dauer in `schritt_dauer`."""

    def __init__(self, phase="rechnen", schritte=0, teilschritte=None, steuerung=None, profil=None, durchlauf=0,
                 durchlaeufe=0, folge_faktor=1.0):
        self.ts = [tuple(t) for t in (teilschritte or [])]
        n_prog = max((int(t[0]) for t in self.ts), default=0) if self.ts else int(schritte or 0)
        self.st = Fortschritt(phase, schritte=n_prog, durchlauf=int(durchlauf or 0), durchlaeufe=int(durchlaeufe or 0),
                              ccx_schritte=len(self.ts) or int(schritte or 0))
        self.steuerung = [tuple(x) for x in (steuerung or [])]
        self.profil = profil                     # (Programmzeiten, Zeiten, Gesamtzeit) des Vordurchlaufs oder None
        self.folge_faktor = float(folge_faktor or 1.0)
        self._mittel = None
        self._groesse = None
        self._du = None
        self.konvergiert = []
        self.wiederholungen = 0
        self.rest_ort = None
        self.punkte = []
        self.schritt_dauer = {}
        self._t0 = time.perf_counter()           # ProzessLauf.start setzt die Startzeit des Prozesses
        self._t_it0 = None                       # Zeit der ersten Iteration (ohne Einlesen/Matrixstruktur)
        self.cvg_quelle = False                  # EF1 (N165): Residuum kommt aus <job>.cvg (volle Genauigkeit), nicht aus dem Bildschirmtext
        self._ende_vorher = 0.0                  # Ende des letzten fertigen Programmschritts (s)
        self._ccx_fertig = {}                    # ccx-Schritt → Zahl konvergierter Inkremente (abgeschlossene Schritte)
        self._it_inkrement = 0                   # Iterationen im laufenden Versuch

    def jetzt(self):
        return time.perf_counter() - self._t0

    def programmzeit(self, j, tau):
        """Programmzeit T (Schritt k endet bei T = k) am Anteil `tau` des ccx-Schritts j; Vorschritt → 0."""
        if self.ts and 1 <= j <= len(self.ts):
            k, t0, t1, vor = self.ts[j - 1]
            return 0.0 if vor else (k - 1) + t0 + (t1 - t0) * float(tau)
        return (j - 1) + float(tau)

    def _programmschritt(self, j):
        if self.ts and 1 <= j <= len(self.ts):
            k, _, _, vor = self.ts[j - 1]
            return 0 if vor else int(k)
        return j

    def zeile(self, z):
        s = z.strip().lower()
        st = self.st
        if s.startswith("step") and s[4:].strip().isdigit():
            st.ccx_schritt, st.inkrement, st.iteration, st.residuum = int(s[4:]), 0, 0, None
            st.schrittweite = None                             # neuer ccx-Schritt: Schrittweite des vorigen nicht zeigen (U123)
            st.schritt = self._programmschritt(st.ccx_schritt)
            return self._neu(z)
        m = re.match(r"increment (\d+) attempt (\d+)", s)
        if m:
            st.inkrement, st.versuch, st.iteration, st.residuum = int(m.group(1)), int(m.group(2)), 0, None
            if st.versuch == 1:                                # neues Inkrement: alte Schrittweite nicht weiterzeigen (U123)
                st.schrittweite = None
            self.wiederholungen += int(m.group(2)) > 1
            st.wiederholungen = self.wiederholungen
            self._du = None
            self._it_inkrement = 0
            return self._neu(z)
        m = re.match(r"iteration (\d+)", s)
        if m:
            st.iteration = int(m.group(1))
            st.iterationen += 1
            self._it_inkrement += 1
            if self._t_it0 is None:
                self._t_it0 = self.jetzt()
            return None                                    # gemeldet wird mit dem Residuum
        m = re.match(r"increment size=\s*" + _RE_ZAHL, s)
        if m:
            self._groesse = float(m.group(1))
            st.schrittweite = self._groesse                    # U123: aktuelle Schrittweite des Versuchs
            return None
        m = re.match(r"the increment size is decreased to\s*" + _RE_ZAHL, s)   # U123: nach Nichtkonvergenz kleiner
        if m:                                                  # (nicht „… exceeds the remainder …“: Rest des Schritts)
            st.schrittweite = float(m.group(1))
            return None
        m = re.match(r"actual step time=\s*" + _RE_ZAHL, s)
        if m:
            st.schrittzeit = float(m.group(1))
            return None
        m = re.match(r"time avg\. forc=\s*" + _RE_ZAHL, s)
        if m:
            self._mittel = float(m.group(1))
            return None
        m = re.match(r"largest residual force=\s*" + _RE_ZAHL + r"(?:\s+in node\s+(\d+)\s+and dof\s+(\d+))?", s)
        if m:
            r = abs(float(m.group(1)))
            if m.group(2):
                self.rest_ort = (int(m.group(2)), int(m.group(3)), r)
            if self.cvg_quelle:                            # EF1: ccx druckt nur sechs Nachkommastellen („0.000000“) –
                return None                                # das Residuum liefert die Konvergenzdatei (cvg_zeile)
            st.residuum = r / self._mittel if self._mittel else r
            return self._neu(z)
        m = re.match(r"largest increment of disp\.?=\s*" + _RE_ZAHL, s)
        if m:
            self._du = abs(float(m.group(1)))
            return None
        if s.startswith("convergence"):                    # Inkrement konvergiert (auch „convergence; the increment …“)
            j = st.ccx_schritt or 1
            self.konvergiert.append(dict(schritt=j, inkrement=st.inkrement, schrittzeit=st.schrittzeit,
                                         groesse=self._groesse, du=self._du))
            st.inkremente_fertig = len(self.konvergiert)
            if st.schrittzeit is not None:
                T = self.programmzeit(j, min(st.schrittzeit, 1.0))
                t = self.jetzt()
                self.punkte.append((T, t, st.iterationen))
                if st.schritte:
                    st.anteil = min(1.0, T / st.schritte)
                if st.schrittzeit >= 1.0 - 1e-9:
                    self._ccx_fertig[j] = sum(1 for k in self.konvergiert if k["schritt"] == j)
                    k_p = self._programmschritt(j)
                    if k_p >= 1 and abs(T - k_p) < 1e-9:      # Programmschritt fertig (letzter Teilschritt)
                        self.schritt_dauer[k_p] = t - self._ende_vorher
                        self._ende_vorher = t
                        st.schritt_dauer = dict(self.schritt_dauer)
                self._restzeit(t)
            return self._neu(z)
        if s.startswith("job finished"):
            if st.schritte:
                st.anteil = 1.0
            st.rest_s, st.rest_max_s = 0.0, 0.0
            return self._neu(z)
        return None

    # ------------------------------------------------------------------ Restzeit (UK1, Doku 51 § 7.7)
    def _restzeit(self, t):
        """Restzeit dieses Durchlaufs nach einem konvergierten Inkrement.

        1. Mit Profil des Vordurchlaufs (gleiche Inkremente, Kontakt nach wahrem Abstand ab Durchlauf 3): Restzeit des
           Vordurchlaufs ab derselben Programmzeit × Verhältnis der bisherigen Zeiten – die Gleitphasen mit vielen Iterationen
           sind darin schon enthalten.
        2. Sonst aus Inkrementen: Rest des laufenden ccx-Schritts mit der aktuellen Inkrementgröße, für jeden weiteren
           ccx-Schritt die Inkremente nach seiner Steuerung (inkremente_schaetzen, mit dem Verhältnis tatsächlich/geschätzt
           der fertigen Schritte), × Iterationen je Inkrement × Zeit je Iteration (beides bisher in diesem Durchlauf).
        3. Ohne Steuerung: bisherige Zeit je Lastanteil (wie PR4).
        `rest_max_s` addiert ab Durchlauf 2 die weiteren möglichen Durchläufe (je Dauer dieses Durchlaufs × folge_faktor)."""
        st = self.st
        T = self.punkte[-1][0]
        rest, art = None, ""
        if self.profil is not None:
            Tp, tp, t_end = self.profil
            if len(Tp) >= 2 and t_end > 0:
                t_vor = float(np.interp(T, Tp, tp))
                r = t / t_vor if t_vor > 0.05 * t_end else 1.0
                rest, art = max(t_end - t_vor, 0.0) * r, "vordurchlauf"
        if rest is None and self.steuerung and len(self.steuerung) == st.ccx_schritte and st.iterationen:
            j = st.ccx_schritt or 1
            tau = min(st.schrittzeit or 0.0, 1.0)
            g = self._groesse or self.steuerung[j - 1][0]
            n_rest = 0.0
            if tau < 1.0 - 1e-9:
                n_rest += inkremente_schaetzen(g, self.steuerung[j - 1][1], 1.0 - tau, gleich=0)
            fertig = [(k, n) for k, n in self._ccx_fertig.items()]
            soll = sum(inkremente_schaetzen(*self.steuerung[k - 1]) for k, _ in fertig)
            korr = min(max(sum(n for _, n in fertig) / soll, 0.5), 4.0) if soll else 1.0
            n_rest += korr * sum(inkremente_schaetzen(*self.steuerung[k - 1]) for k in range(j + 1, st.ccx_schritte + 1))
            it_je = st.iterationen / max(len(self.konvergiert), 1)
            t_it = (t - (self._t_it0 or 0.0)) / max(st.iterationen, 1)
            rest, art = n_rest * it_je * t_it, "inkremente"
        if rest is None and st.anteil:
            rest, art = (t * (1.0 - st.anteil) / st.anteil if st.anteil < 1.0 else 0.0), "anteil"
        if rest is None:
            return
        st.rest_s, st.rest_art = rest, art
        # weitere Durchläufe erst ab Durchlauf 2 (dann ist eine Kontaktkorrektur sicher nötig); in Durchlauf 1 wäre die obere
        # Schätzung meist irreführend – P16: 43 min für einen 5-min-Fall, der nie einen zweiten Durchlauf braucht (UK1)
        weitere = max(st.durchlaeufe - st.durchlauf, 0) if st.durchlauf >= 2 else 0
        st.rest_max_s = rest + weitere * (t + rest) * self.folge_faktor

    def erreicht(self):
        """(Schritt, Anteil der Schrittlast) des zuletzt konvergierten Inkrements; (1, 0.0) ohne konvergiertes Inkrement."""
        if not self.konvergiert:
            return 1, 0.0
        k = self.konvergiert[-1]
        return k["schritt"], float(k["schrittzeit"] or 0.0)

    def nachgiebigkeit(self):
        """Verhältnis des größten Verschiebungszuwachses je Lastanteil im letzten zum ersten konvergierten Inkrement
        (> 1: das Modell wird weicher – Fließen, Instabilität). None ohne genug Angaben."""
        k = [x for x in self.konvergiert if x["du"] and x["groesse"]]
        if len(k) < 2:
            return None
        return (k[-1]["du"] / k[-1]["groesse"]) / max(k[0]["du"] / k[0]["groesse"], 1e-300)

    def cvg_zeile(self, iteration, residuum_prozent):
        """EF1 (N165): Residuum einer Iteration aus <job>.cvg (Spalte RESID. FORCE in %, relativ zur mittleren Kraft – dieselbe
        Größe wie der Bildschirmtext, aber in voller Genauigkeit). Rückgabe Fortschritt oder None (kein Wert > 0)."""
        if not residuum_prozent or residuum_prozent <= 0 or not np.isfinite(residuum_prozent):
            return None
        self.st.iteration = int(iteration)
        self.st.residuum = float(residuum_prozent) / 100.0
        return self._neu(f"largest residual force (cvg) iteration {int(iteration)}")

    def _neu(self, z):
        self.st.text = z.strip()
        return Fortschritt(**{**self.st.__dict__, "schritt_dauer": dict(self.st.schritt_dauer)})


class ProtokollZeilen:
    """Fortschrittszeilen eigener Python-Prozesse (Vernetzer): "@@ {"phase": …, …}"."""

    def __init__(self, phase="vernetzen"):
        self.phase = phase

    def zeile(self, z):
        if not z.startswith(PROTOKOLL_PRAEFIX):
            return None
        try:
            d = json.loads(z[len(PROTOKOLL_PRAEFIX):])
        except ValueError:
            return None
        d.setdefault("phase", self.phase)
        bekannt = Fortschritt.__dataclass_fields__
        return Fortschritt(**{k: v for k, v in d.items() if k in bekannt})


def melde(**daten):
    """Im eigenen Python-Prozess (Vernetzer): eine Fortschrittszeile für den Aufrufer schreiben."""
    print(PROTOKOLL_PRAEFIX + json.dumps(daten, ensure_ascii=False), flush=True)


# ---------------------------------------------------------------------------------------------- Fehlertexte
def meldung_text(titel, ursache, abhilfe):
    return f"{titel}\nUrsache: {ursache}\nAbhilfe: {abhilfe}"


# (Muster in der Ausgabe von ccx, Titel, Ursache, Abhilfe) – erste passende Zeile gilt
FEHLERBILDER = [
    (r"nonpositive jacobian", "Netz ungültig",
     "Mindestens ein Element ist verdreht oder flach (negative bzw. null Jacobi-Determinante).",
     "Feiner oder mit einem anderen 3D-Verfahren vernetzen; sehr kleine Kanten/Flächen der Geometrie bereinigen."),
    (r"too many cutbacks|increment size .*smaller than|smaller than the minimum", "Keine Konvergenz",
     "Die Newton-Iteration konvergiert auch mit kleinsten Lastinkrementen nicht (Instabilität, zu große Last, "
     "Starrkörperbewegung bei Kontakt, Werkstoff außerhalb der Kennlinie).",
     "Last in mehr Lastschritte teilen, Lagerung prüfen (jedes Bauteil gehalten?), Werkstoffkennlinie bis zur "
     "erwarteten Dehnung angeben; bei Kontakt Spalt schließen."),
    (r"increments reached|maximum number of increments", "Zu viele Inkremente",
     "Die Rechnung brauchte mehr Inkremente als erlaubt (sehr kleine Schrittweite wegen schlechter Konvergenz).",
     "Last in mehrere Lastschritte teilen; Lagerung und Werkstoffkennlinie prüfen; ggf. große Verformungen einschalten."),
    (r"singular|zero pivot|pivot", "Gleichungssystem singulär",
     "Das Modell ist nicht ausreichend gelagert (Starrkörperbewegung) oder ein Bauteil hängt frei.",
     "Lager so wählen, dass keine Verschiebung oder Drehung frei bleibt; freie Bauteile über Kontakt/Verbund anbinden."),
    (r"not enough memory|allocation|alloc", "Arbeitsspeicher reicht nicht",
     "Das Gleichungssystem ist für den freien Arbeitsspeicher zu groß.",
     "Gröber vernetzen (Obergrenze der Freiheitsgrade senken) oder andere Programme schließen."),
    (r"\*error reading", "Eingabedatei fehlerhaft",
     "CalculiX kann die vom Programm geschriebene Eingabedatei nicht lesen (Programmfehler).",
     "Arbeitsordner (wird behalten) mit Auftrag und .inp an die Entwicklung geben."),
]


def fehler_meldung(zeilen, rc, grund=None, zeitlimit=None):
    """Text für den Anwender aus Ausgabe und Rückgabewert (leer = kein Fehler)."""
    if grund == "abbruch":
        return meldung_text("Rechnung abgebrochen", "Abbruch durch den Anwender.", "Bei Bedarf neu starten.")
    if grund == "zeitlimit":
        return meldung_text("Zeitlimit erreicht", f"Die Rechnung lief länger als {zeitlimit:g} s und wurde beendet.",
                            "Zeitlimit erhöhen oder gröber vernetzen.")
    if grund == "ram":
        return meldung_text("Arbeitsspeicher knapp", "Der freie Arbeitsspeicher fiel unter die Reserve; die Rechnung "
                            "wurde beendet, damit der Rechner bedienbar bleibt.",
                            "Gröber vernetzen oder andere Programme schließen.")
    text = "\n".join(zeilen).lower()
    fehlerzeilen = [z for z in zeilen if "*error" in z.lower()]
    if not fehlerzeilen and rc in (0, None) and "job finished" in text:
        return ""
    # EX1/E10: die letzte *ERROR-Zeile ist der Abbruchgrund (z. B. „too many cutbacks“ nach einem früheren „nonpositive
    # jacobian“ in einem verworfenen Inkrement) – zuerst sie deuten, erst dann die ganze Ausgabe
    letzte = fehlerzeilen[-1].strip() if fehlerzeilen else ""
    for quelle in ([letzte.lower()] if letzte else []) + [text]:
        for muster, titel, ursache, abhilfe in FEHLERBILDER:
            if re.search(muster, quelle):
                return meldung_text(titel, ursache, abhilfe) + (f"\nMeldung von CalculiX: {letzte}" if letzte else "")
    return meldung_text("Rechnung fehlgeschlagen", f"CalculiX endete mit Code {rc}"
                        + (f": {letzte}" if letzte else " ohne Fehlermeldung (Absturz)."),
                        "Arbeitsordner (wird behalten) prüfen; Netz und Randbedingungen kontrollieren.")


def python_meldung(zeilen, rc, grund=None, zeitlimit=None):
    """Wie fehler_meldung, für eigene Python-Prozesse (Vernetzer): Erfolg = Rückgabewert 0."""
    if grund:
        return fehler_meldung(zeilen, rc, grund, zeitlimit)
    if rc == 0:
        return ""
    eigen = [z[len("FEHLER "):] for z in zeilen if z.startswith("FEHLER ")]
    if eigen:                                           # Meldung des Hilfsprozesses (Vernetzer: NetzFehler)
        teile = eigen[-1].split(" | ")
        return meldung_text("Vernetzen nicht möglich", teile[0], " ".join(t.removeprefix("Abhilfe: ") for t in teile[1:])
                            or "Geometrie und Netzvorgaben prüfen.")
    rest = [z for z in zeilen if z.strip() and not z.startswith(PROTOKOLL_PRAEFIX)][-3:]
    return meldung_text("Vorbereitung fehlgeschlagen", f"Der Hilfsprozess endete mit Code {rc}: " + " / ".join(rest),
                        "Arbeitsordner (wird behalten) prüfen; Geometrie und Netzvorgaben kontrollieren.")


# ---------------------------------------------------------------------------------------------- eigener Prozess
class ProzessLauf:
    """Ein Prozess mit Lesefaden (Fortschritt), Wächterfaden (Zeitlimit, Speicher) und Abbruch."""

    def __init__(self, befehl, ordner, parser=None, env=None, zeitlimit=None, ram_reserve_gb=1.0, rueckmeldung=None,
                 protokoll=None, bewerten=None, zeit_vorher=0.0):
        self.befehl, self.ordner, self.env = list(befehl), ordner, env
        self.zeit_vorher = float(zeit_vorher or 0.0)         # E10 (OP2): Zeitlimit gilt für die ganze Rechnung
        self.bewerten = bewerten or fehler_meldung
        self.parser = parser or CcxZeilen()
        self.zeitlimit, self.ram_reserve_gb = zeitlimit, ram_reserve_gb
        self.rueckmeldung = rueckmeldung
        self.protokoll = protokoll
        self.zeilen, self.letzter = [], None
        self._cvg_pfad, self._cvg_zeilen = None, 0        # EF1 (N165): <job>.cvg mit dem Residuum je Iteration
        self._p, self._grund, self._t0, self._spitze = None, None, None, 0
        self._faeden, self._fertig = [], threading.Event()

    def start(self):
        self._t0 = time.perf_counter()
        if hasattr(self.parser, "_t0"):                     # UK1: Zeiten des Parsers (Restzeit, Dauer je Schritt) ab Prozessstart
            self.parser._t0 = self._t0
        self._p = subprocess.Popen(self.befehl, cwd=self.ordner, env=self.env, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for ziel in (self._lesen, self._waechter):
            t = threading.Thread(target=ziel, daemon=True)
            t.start()
            self._faeden.append(t)
        return self

    @property
    def laeuft(self):
        return self._p is not None and self._p.poll() is None

    def abbrechen(self, grund="abbruch"):
        if self.laeuft:
            self._grund = self._grund or grund
            self._p.kill()

    def cvg_nachlesen(self):
        """EF1 (N165): neue Zeilen der Konvergenzdatei lesen (ccx schreibt je Iteration eine: STEP INC ATT ITER CONT.EL RESID.FORCE
        …). Rückgabe Liste von Fortschritt (je Iteration mit Residuum > 0)."""
        if self._cvg_pfad is None or not hasattr(self.parser, "cvg_zeile"):
            return []
        try:
            with open(self._cvg_pfad, encoding="utf-8", errors="replace") as fh:
                zeilen = fh.read().splitlines()
        except OSError:
            return []
        out = []
        if any("SUMMARY OF JOB" in t for t in zeilen):                # Schlussübersicht hat andere Spalten
            zeilen = zeilen[:next(i for i, t in enumerate(zeilen) if "SUMMARY OF JOB" in t)]
        daten = [t.split() for t in zeilen if t.strip() and t.split()[0].isdigit()]
        for t in daten[self._cvg_zeilen:]:
            try:
                if len(t) < 6:
                    continue
                out.append(self.parser.cvg_zeile(int(t[3]), float(t[5])))
            except (ValueError, IndexError):
                continue
        self._cvg_zeilen = max(self._cvg_zeilen, len(daten))
        if daten:
            self.parser.cvg_quelle = True
        return [f for f in out if f is not None]

    def _lesen(self):
        for b in iter(self._p.stdout.readline, b""):
            z = b.decode("utf-8", "replace").rstrip()
            self.zeilen.append(z)
            f = self.parser.zeile(z)
            if self._cvg_pfad is not None and (z.strip().lower().startswith(("iteration", "convergence", "increment", "job finished"))):
                for g in self.cvg_nachlesen():                  # Residuum der vorigen Iteration(en) aus der Konvergenzdatei
                    g.zeit_s = time.perf_counter() - self._t0
                    self.letzter = g
                    if self.rueckmeldung is not None:
                        try:
                            self.rueckmeldung(g)
                        except Exception as e:              # noqa: BLE001
                            print(f"Rückmeldung fehlgeschlagen: {e}", file=sys.stderr)
            if f is not None:
                f.zeit_s = time.perf_counter() - self._t0
                if f.rest_s is not None or f.rest_art:
                    pass                                    # UK1: Restzeit schätzt der Parser (CcxZeilen._restzeit)
                elif f.anteil is not None and 0.0 < f.anteil < 1.0:
                    # Restzeit grob: bisherige Zeit je Lastanteil (das erste Inkrement enthält Einlesen und Matrixstruktur
                    # und hebt die Schätzung anfangs; vor der Traglast werden Inkremente kleiner – dort zu optimistisch)
                    f.rest_s = f.zeit_s * (1.0 - f.anteil) / f.anteil
                elif f.anteil == 1.0:
                    f.rest_s = 0.0
                self.letzter = f
                if self.rueckmeldung is not None:
                    try:
                        self.rueckmeldung(f)
                    except Exception as e:                  # Rückmeldung darf die Rechnung nicht stören
                        print(f"Rückmeldung fehlgeschlagen: {e}", file=sys.stderr)
        self._fertig.set()

    def _waechter(self):
        try:
            import psutil
            pp = psutil.Process(self._p.pid)
        except Exception:                                   # ohne psutil: nur Zeitlimit
            psutil, pp = None, None
        while self._p.poll() is None:
            if pp is not None:
                try:
                    self._spitze = max(self._spitze, pp.memory_info().rss)
                    if psutil.virtual_memory().available < self.ram_reserve_gb * 2 ** 30:
                        self.abbrechen("ram")
                except psutil.Error:
                    pass
            if self.zeitlimit is not None and time.perf_counter() - self._t0 + self.zeit_vorher > self.zeitlimit:
                self.abbrechen("zeitlimit")
            time.sleep(0.1)

    def warte(self, timeout=None):
        """Auf das Ende warten (blockiert nur den Aufrufer, nie den Prozess). Rückgabe: LaufErgebnis."""
        rc = self._p.wait(timeout)
        self._fertig.wait(5)
        for t in self._faeden:
            t.join(5)
        dt = time.perf_counter() - self._t0
        text = "\n".join(self.zeilen)
        if self.protokoll:
            with open(self.protokoll, "w", encoding="utf-8") as f:
                f.write(text)
        fehler = [z for z in self.zeilen if "*ERROR" in z.upper()]
        meldung = self.bewerten(self.zeilen, rc, self._grund, self.zeitlimit)
        grund = self._grund or ("fehler" if meldung else None)
        return LaufErgebnis(ok=not meldung, rc=rc, zeit_s=dt, ram_mb=self._spitze / 2 ** 20, grund=grund,
                            fehler=fehler[:10], meldung=meldung, fortschritt=self.letzter, protokoll=text)


CCX_THREAD_VARIABLEN = ("OMP_NUM_THREADS", "CCX_NPROC_STIFFNESS", "CCX_NPROC_RESULTS", "CCX_NPROC_EQUATION_SOLVER")
# CX1: PaStiX erst ab dieser Zahl Gleichungen (≈ 3 × Knoten) mehrkernig. Messung 14.11.2026 (Doku 33 „CX1“, 1/2/4/8 Threads):
# bis 11 205 Gleichungen kein Gewinn (2 Threads langsamer, Überlast-Zugstab 3 942 Gl. nicht konvergierend 4,0 / 72,6 / 10,9 /
# 18,1 s), ab 30 253 Gleichungen schneller (P29 7,9 → 6,2 s, Bettung 183 → 91–109 s, 45 262 Gl. 7,4 → 5,8 s; P18 ≈ 4×).
PASTIX_MEHRKERN_AB_GLEICHUNGEN = 20_000


def ccx_umgebung(threads=None, kontakt=False, loeser="SPOOLES", knoten=None):
    """Umgebung für ccx: Threads je Teil (Steifigkeit, Ergebnisse, Gleichungslöser). CX1 (14.11.2026, Doku 33 „CX1“,
    Messbericht zum Rechenkern):
    * Steifigkeitsaufbau und Ergebnisse IMMER EINKERNIG. Steifigkeit mehrkernig + SPOOLES mehrkernig rechnete sporadisch
      STILL FALSCH (W3 Bimetall ohne Kontakt, bis Faktor 1 800, auch im offiziellen Paket; PK2: 2 von 20 im MSYS2-Build).
    * SPOOLES (und jeder Löser außer PaStiX) GANZ EINKERNIG – mit und ohne Kontakt. Mit Kontakt stürzte SPOOLES mehrkernig ab
      (0xC0000005, Doku 33 „PR6“, „PK2“; EX1 05.11.: auch nur der Löser).
    * PaStiX (offizielles ccx_static.exe): nur der Gleichungslöser mehrkernig, auch mit Kontakt (Anwender, CX1):
      W3 240 von 240 richtig, rund 60 mehrkernige Kontaktläufe ohne Absturz; P18 kurz 5,1×, voll ≈ 4,3× schneller.
    * Kleine Modelle (`knoten` · 3 < PASTIX_MEHRKERN_AB_GLEICHUNGEN) auch mit PaStiX einkernig: mehrere Threads bringen dort
      nichts und machten den Löser bei Nichtkonvergenz bis 18× langsamer (Messung oben). `knoten=None`: unbekannt → mehrkernig.
    `kontakt` bleibt als Angabe erhalten (Protokoll, Rückfall), ändert bei PaStiX die Threads nicht."""
    env = dict(os.environ)
    for k in CCX_THREAD_VARIABLEN:
        env[k] = "1"
    klein = knoten is not None and 3 * int(knoten) < PASTIX_MEHRKERN_AB_GLEICHUNGEN
    if str(loeser or "").upper() == "PASTIX" and not klein:
        n = str(max(1, int(threads or threads_standard())))
        env["CCX_NPROC_EQUATION_SOLVER"] = env["OMP_NUM_THREADS"] = n
    return env


def ccx_starten(ordner, job, threads=None, zeitlimit=None, ram_reserve_gb=1.0, rueckmeldung=None, exe=None, schritte=0,
                kontakt=False, parser=None, zeit_vorher=0.0):
    """ccx für <ordner>/<job>.inp im eigenen Prozess starten (kehrt sofort zurück). Rückgabe: ProzessLauf (`parser` =
    CcxZeilen mit Konvergenzverlauf; `schritte` = Zahl der Lastschritte für den Fortschrittsanteil; `kontakt`: Rechnung
    mit Kontakt, ccx_umgebung; `parser`: eigener CcxZeilen mit Teilschritten, Steuerung, Durchlauf – UK1).
    CX1: Threads nach Löser und Knotenzahl in der Eingabedatei (nur PaStiX mehrkernig, kleine Modelle einkernig,
    ccx_umgebung); Kontakt auch aus *CONTACT PAIR."""
    exe = exe or finde_ccx()
    inp = os.path.join(ordner, job + ".inp")
    if not os.path.isfile(inp):
        raise FileNotFoundError(inp)
    loeser, mit_kontakt, knoten = inp_angaben(inp)
    lauf = ProzessLauf([exe, "-i", job], ordner, parser=parser or CcxZeilen(schritte=schritte),
                       env=ccx_umgebung(threads, kontakt or mit_kontakt, loeser, knoten),
                       zeitlimit=zeitlimit, zeit_vorher=zeit_vorher,
                       ram_reserve_gb=ram_reserve_gb, rueckmeldung=rueckmeldung,
                       protokoll=os.path.join(ordner, job + ".log"))
    cvg = os.path.join(ordner, job + ".cvg")                  # EF1 (N165): Residuum je Iteration in voller Genauigkeit
    try:
        if os.path.exists(cvg):
            os.remove(cvg)                                    # Reste eines früheren Durchlaufs nicht mitlesen
    except OSError:
        pass
    lauf._cvg_pfad = cvg
    return lauf.start()


def python_starten(modul, argumente, ordner, phase="vernetzen", zeitlimit=None, ram_reserve_gb=1.0, rueckmeldung=None):
    """Eigener Python-Prozess (z. B. Vernetzer `src.praezise.vernetzer`, PR2) mit Fortschrittszeilen "@@ {json}"."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
    return ProzessLauf([sys.executable, "-u", "-m", modul, *map(str, argumente)], ordner, parser=ProtokollZeilen(phase),
                       env=env, zeitlimit=zeitlimit, ram_reserve_gb=ram_reserve_gb, rueckmeldung=rueckmeldung,
                       protokoll=os.path.join(ordner, modul.rsplit(".", 1)[-1] + ".log"), bewerten=python_meldung).start()
