"""Stellungen beim großen Gleiten (KS6, Doku 25 § 19, Doku 13): Der Löser rechnet jeden Lastschritt in Teilschritten
(`WarpSolver.solve`). Die Verschiebung jedes Teilschritts wird als „Stellung“ im Ergebnis des Lastschritts abgelegt
(`ergebnis["stellungen"]`: Liste von Wörterbüchern, Stellungen VOR dem Lastschritt selbst, in Rechenreihenfolge). Die
Anzeige (Schrittleiste, Wiedergabe, GIF) zeigt sie als echte Verformung; Spannungen gibt es nur an den Lastschritten.

Eintrag: schritt (1…N), teil (1…n−1), n_teil, anteil (teil/n_teil), u (float32, Knoten × 3, Rahmen des Lösers bzw. nach
`grid_frame.ergebnis_ins_modell` im Modellsystem), normalkraft, reibkraft [N], konvergiert, optional vm (Von-Mises je Knoten, float32, ungeglättet, Option „Von-Mises in den Stellungen“),
optional kontakt (ST1, N92: Kontaktdruck, Reibspannung, Status und Gegenpunkt der tragenden Kontaktpunkte, `kontakt_kompakt`).
n_teil ist die Zahl der Teilschritte des Lastschritts nach der Rechnung (ST1, N87: nach Halbierungen nachgetragen).

Dieses Modul kennt keine Oberfläche; die Reihenfolge der Wiedergabe (`wiedergabefolge`) ist hier getestet."""
import numpy as np

EXACT_STELLUNGEN_MAX = 60         # XS1 (N96): höchstens so viele Exact-Inkremente als Stellungen (gleichmäßig über die Zeit)
# Obergrenze des Speichers aller Stellungen eines Lastfalls (Doku 25 § 19.8); SI1: 1 GB, weil jede Stellung den Spannungstensor
# trägt (P18, 0,32 Mio. Knoten, 67 Stellungen: 345 MB → rund 860 MB)
STELLUNGEN_MAX_BYTES = 1.0e9
KONTAKT_NULL = 1e-6               # MPa: Druck/Reibspannung darunter = Rauschen (wie ergebnis.KONTAKT_NULL_MPA, KT3)
# Kontaktgrößen, die je Stellung gerechnet vorliegen (ST1, N92) → Schlüssel in `kontakt`; der Kontaktspalt nicht (bleibt
# zwischen den Lastschritten interpoliert)
KONTAKT_GROESSEN = {"Kontaktdruck (MPa)": "p", "Kontaktdruck roh (MPa)": "p", "Kontakt-Reibspannung (MPa)": "t",
                    "Kontaktstatus": "s"}


class StellungsSpeicher:
    """Sammelt die Stellungen während der Rechnung. Würden sie `max_bytes` übersteigen (große Netze, viele Teilschritte),
    wird gleichmäßig ausgedünnt (jede zweite fällt weg, danach wird nur noch jede zweite neue aufgenommen)."""

    def __init__(self, n_punkte, max_bytes=STELLUNGEN_MAX_BYTES, mit_vm=False):
        self.max_n = max(8, int(max_bytes // max((40 if mit_vm else 12) * int(n_punkte), 1)))
        self.max_bytes = float(max_bytes)
        self.liste = []
        self.schritt = 1                  # nimmt jede `schritt`-te Stellung auf
        self.gesehen = 0
        self._weg = set()                 # Kennungen der ausgedünnten Einträge

    def add(self, schritt, teil, n_teil, u, **info):
        self.gesehen += 1
        if (self.gesehen - 1) % self.schritt:
            return
        e = {"schritt": int(schritt), "teil": int(teil), "n_teil": int(n_teil), "anteil": float(teil) / float(n_teil),
             "u": np.array(u, dtype=np.float32).reshape(-1, 3)}
        e.update(info)
        for k_ in ("vm", "s", "e0"):                 # SI1: s = Spannungstensor je Knoten, e0 = Wärmedehnung je Knoten
            if e.get(k_) is None:
                e.pop(k_, None)
            else:
                e[k_] = np.asarray(e[k_], dtype=np.float32)
        if e.get("kontakt") is None:
            e.pop("kontakt", None)
        self.liste.append(e)
        # die Kontaktdaten (N92) zählen mit: Obergrenze über die Bytes, nicht nur über die Zahl
        while len(self.liste) > 8 and (len(self.liste) > self.max_n or self.nbytes > self.max_bytes):
            self._weg.update(id(x) for x in self.liste[1::2])
            del self.liste[1::2]
            self.schritt *= 2

    def n_teil_setzen(self, k, n):
        """ST1 (N87): Zahl der Teilschritte des Lastschritts k nach der Rechnung nachtragen. Während der Rechnung ändert sie
        sich bei jeder Halbierung bzw. Verdopplung des Teilschritts (P18: 59 → 115 → 68); die Stellungen tragen dann
        „Stellung j von n“ mit dem endgültigen n (j = laufende Nummer, der Lastschritt selbst ist Teilschritt n)."""
        for e in self.liste:
            if e["schritt"] == int(k):
                e["n_teil"] = int(n)

    def von_schritt(self, k):
        return [e for e in self.liste if e["schritt"] == int(k)]

    def behalten(self, eintraege):
        """Die Einträge ohne die, die dieser Speicher inzwischen ausgedünnt hat (Einträge aus dem Zwischenspeicher
        früherer Rechnungen bleiben)."""
        return [e for e in eintraege if id(e) not in self._weg]

    @property
    def nbytes(self):
        return int(sum(e["u"].nbytes + sum(e[k].nbytes for k in ("vm", "s", "e0") if k in e) + kontakt_bytes(e)
                       for e in self.liste))


def kontakt_bytes(e):
    """Speicher der Kontaktdaten einer Stellung (Bytes)."""
    return int(sum(v.nbytes for v in (e.get("kontakt") or {}).values() if hasattr(v, "nbytes")))


def kontakt_kompakt(press, shear, status, xm):
    """ST1 (N92): Kontaktgrößen einer Stellung je Integrationspunkt (`ContactModel.point_results`, Gegenpunkt nach der
    aktuellen Paarung `punkte_gegenseite`) knapp speichern – nur die tragenden Punkte (Druck oder Reibspannung über
    `KONTAKT_NULL` oder Status geschlossen/gleitet): i (int32, Index des Integrationspunkts), p Druck, t Reibspannung [MPa]
    (float32), s Status (int8: 1 haftet/geschlossen, 2 gleitet), xm Gegenpunkt (float32, ×3). Die übrigen Punkte sind
    offen (Druck 0, Status 0). Schnapphaken, Stellung 34: 23 963 Integrationspunkte, davon tragend einige Hundert."""
    p = np.asarray(press, dtype=np.float64)
    t = np.asarray(shear, dtype=np.float64)
    s = np.asarray(status)
    aktiv = (np.abs(p) > KONTAKT_NULL) | (np.abs(t) > KONTAKT_NULL) | (s > 0)
    i = np.nonzero(aktiv)[0]
    return {"i": i.astype(np.int32), "p": p[i].astype(np.float32), "t": t[i].astype(np.float32),
            "s": s[i].astype(np.int8), "xm": np.asarray(xm, dtype=np.float64)[i].astype(np.float32),
            "n": np.int32(len(p))}


def kontakt_dicht(k, schl):
    """Wert `schl` („p“, „t“, „s“) einer Stellung für alle Integrationspunkte (offene Punkte 0)."""
    n = int(k["n"])
    out = np.zeros(n, dtype=np.float64)
    out[np.asarray(k["i"], dtype=np.int64)] = np.asarray(k[schl], dtype=np.float64)
    return out


SPALT_ANTEIL = 0.05     # wie praezise.kontakt.SPALT_ANTEIL (Kraftanteil über einem Spalt, ab dem der Kontakt unzuverlässig ist)


def _kontakt_spalt(pf):
    """EX4 (N185/N187): größter wahrer Spalt [mm], über dem in diesem Exact-Zustand mehr als SPALT_ANTEIL der Kontaktkraft
    getragen wird (Spaltprüfung der Nebenseite und der umgekehrten Paare nach dem Rollentausch), sonst None. Schnapphaken:
    Stellung 7 von 25 direkt nach dem Rollentausch 11,8 N statt ≈ 3,4 N, 100 % über bis 0,36 mm Spalt."""
    g = None
    for z in pf.get("contact_summary") or []:
        for u in [z or {}] + list((z or {}).get("spalt_umgekehrt") or ()):
            if float(u.get("spalt_anteil") or 0.0) > SPALT_ANTEIL and u.get("spalt_max") is not None:
                g = max(g or 0.0, float(u["spalt_max"]))
    return g


def _kontakt_summen(pf):
    """Normal- und Reibkraft [N] über alle Kontaktpaare eines Exact-Zustands (contact_summary), sonst (None, None)."""
    fn = ft = None
    for z in pf.get("contact_summary") or []:
        if not z:
            continue
        a, b = z.get("normal_force"), z.get("friction_force")
        if a is not None and np.isfinite(a):
            fn = (fn or 0.0) + float(a)
        if b is not None and np.isfinite(b):
            ft = (ft or 0.0) + float(b)
    return fn, ft


def _EXACT_GRUNDNAMEN():
    """Anzeigenamen der Größen, die ein Exact-Zustand selbst trägt (frd_lesen.ANZEIGE) und die Verschiebungen."""
    from src.praezise.frd_lesen import ANZEIGE
    return set(ANZEIGE.values()) | {"Verschiebung (mm)", "Verschiebung X (mm)", "Verschiebung Y (mm)", "Verschiebung Z (mm)"}


def _exact_namen(pf):
    """Anzeigenamen der Größen, die das Inkrement pf gespeichert hat (schlanke Zwischenschritte: nicht alle)."""
    from src.praezise.frd_lesen import ANZEIGE
    namen = {ANZEIGE[k] for k in pf if k in ANZEIGE}
    if pf.get("displacements") is not None:
        namen |= {"Verschiebung (mm)", "Verschiebung X (mm)", "Verschiebung Y (mm)", "Verschiebung Z (mm)"}
    return frozenset(namen)


def exact_stellungen(inkremente, n_schritte, maximal=None):
    """XS1 (N96): Inkremente eines Exact-Lastfalls (Felder je Inkrement, `schritt` = Lastschritt k, `zeit` = Programmzeit
    k − 1 … k) als Stellungen in der Struktur eines Rapid-Ergebnisses: {"schritte": [{"stellungen": […]} je Lastschritt
    1 … N − 1], "stellungen": […] des letzten, "exact": True}. Inkremente am Schrittende (das zeigt der Lastschritt selbst)
    entfallen; mehr als `maximal` werden gleichmäßig über die Zeit ausgedünnt. None, wenn keine Stellung bleibt."""
    maximal = int(maximal or EXACT_STELLUNGEN_MAX)
    n = max(1, int(n_schritte))
    kand = []
    for i, pf in enumerate(inkremente):
        z = pf.get("zeit")
        k = int(pf.get("schritt") or 0)
        if z is None or not 1 <= k <= n:
            continue
        a = float(z) - (k - 1)
        if 1e-9 < a < 1.0 - 1e-9:
            kand.append((float(z), k, a, i))
    kand.sort()
    if len(kand) > maximal:                                          # gleichmäßig über die Zeit 0 … N
        t = np.array([x[0] for x in kand])
        wahl = sorted({int(np.argmin(np.abs(t - (j + 0.5) * n / maximal))) for j in range(maximal)})
        kand = [kand[j] for j in wahl]
    if not kand:
        return None
    je = {k: [] for k in range(1, n + 1)}
    for z, k, a, i in kand:
        je[k].append((a, i))
    listen = []
    for k in range(1, n + 1):
        m = len(je[k]) + 1                                           # Stellungen + Lastschrittende
        st = []
        for j, (a, i) in enumerate(je[k], 1):
            fn, ft = _kontakt_summen(inkremente[i])
            st.append({"teil": j, "n_teil": m, "anteil": a, "exact_inkr": i, "zeit": a + (k - 1),
                       "normalkraft": fn, "reibkraft": ft, "namen": _exact_namen(inkremente[i]),
                       "kontakt_spalt": _kontakt_spalt(inkremente[i])})
        listen.append(st)
    return {"schritte": [{"stellungen": s} for s in listen[:-1]], "stellungen": listen[-1], "exact": True}


def quelle(e, name):
    """Woher die Farbe einer Stellung für die Größe `name` stammt: „exact“ (Exact-Inkrement, alle Größen gerechnet, XS1),
    „u“ (Verschiebungsgröße aus der gerechneten Verschiebung), „vm“ (Von-Mises der Stellung, Option), „kontakt“
    (Kontaktdruck/-reibung/-status der Stellung, N92) oder None (nicht gerechnet: nur zwischen den Lastschritten
    interpolierbar)."""
    if e.get("exact_inkr") is not None:
        namen = e.get("namen")
        if namen is None or str(name) in namen or str(name) not in _EXACT_GRUNDNAMEN():
            return "exact"                       # vorhanden oder in der Anzeige aus vorhandenen Feldern abgeleitet
        return None
    if verschiebungsfeld(name, np.zeros((1, 3), dtype=np.float32)) is not None:
        return "u"
    if str(name) == "Spannung Von-Mises (MPa)" and e.get("vm") is not None:
        return "vm"
    if str(name) in TENSOR_GROESSEN and e.get("s") is not None:     # SI1: aus dem Spannungstensor der Stellung
        return "vm"
    if str(name) in KONTAKT_GROESSEN and e.get("kontakt") is not None:
        return "kontakt"
    return None


# SI1: Größen, die aus dem Spannungstensor einer Rapid-Stellung folgen (Anzeigename → Art, Index); Dehnungen über das Hookesche
# Gesetz je Knoten (Rapid rechnet linear elastisch), Gleitungen technisch (γ = 2ε) wie im Lastschritt
_SPANNUNG_KOMP = {"Spannung XX (MPa)": 0, "Spannung YY (MPa)": 1, "Spannung ZZ (MPa)": 2, "Spannung XY (MPa)": 3,
                  "Spannung YZ (MPa)": 4, "Spannung XZ (MPa)": 5}
_DEHNUNG_KOMP = {"Dehnung XX (%)": 0, "Dehnung YY (%)": 1, "Dehnung ZZ (%)": 2, "Dehnung XY (%)": 3, "Dehnung YZ (%)": 4,
                 "Dehnung XZ (%)": 5}
_SPANNUNG_HAUPT = {"Hauptspannung S1 (MPa)": 0, "Hauptspannung S2 (MPa)": 1, "Hauptspannung S3 (MPa)": 2}
_DEHNUNG_HAUPT = {"Hauptdehnung E1 (%)": 0, "Hauptdehnung E2 (%)": 1, "Hauptdehnung E3 (%)": 2}
TENSOR_GROESSEN = (set(_SPANNUNG_KOMP) | set(_DEHNUNG_KOMP) | set(_SPANNUNG_HAUPT) | set(_DEHNUNG_HAUPT)
                   | {"Spannung Worst Principal (MPa)", "Vergleichsspannung GDH (MPa)", "Dehnung Von-Mises (%)",
                      "Dehnung Worst Principal (%)"})


def _hauptwerte(t):
    """Hauptwerte (n, 3), absteigend, eines symmetrischen Tensors in Voigt-Form (xx, yy, zz, xy, yz, xz; Tensorschub)."""
    T = np.empty((len(t), 3, 3))
    T[:, 0, 0], T[:, 1, 1], T[:, 2, 2] = t[:, 0], t[:, 1], t[:, 2]
    T[:, 0, 1] = T[:, 1, 0] = t[:, 3]
    T[:, 1, 2] = T[:, 2, 1] = t[:, 4]
    T[:, 0, 2] = T[:, 2, 0] = t[:, 5]
    return np.linalg.eigvalsh(T)[:, ::-1]


def _worst(p):
    return np.where(np.abs(p[:, 0]) >= np.abs(p[:, 2]), p[:, 0], p[:, 2])


def stellung_feld(e, name, werkstoff=None, R=None):
    """SI1: gerechnetes Feld der Größe `name` (Anzeigename in mm, N, MPa, %) an allen Knoten einer Rapid-Stellung, sonst None
    (dann zwischen den Lastschritten interpoliert). `werkstoff`: {"E", "nu"} je Knoten (Ergebnis „stellungen_werkstoff“),
    nötig für Dehnungen und GDH; `R`: Drehung Rahmen → Modellsystem (Komponenten wie im Lastschritt im Modellsystem)."""
    name = str(name)
    if name == "Spannung Von-Mises (MPa)" and e.get("vm") is not None:
        return np.asarray(e["vm"], dtype=np.float64)
    if name not in TENSOR_GROESSEN or e.get("s") is None:
        return None
    s = np.asarray(e["s"], dtype=np.float64)
    if R is not None and not np.allclose(np.asarray(R, float), np.eye(3), atol=1e-14):
        from src.geometry.grid_frame import tensor_ins_modell
        s = tensor_ins_modell(s, np.asarray(R, float))
    if name in _SPANNUNG_KOMP:
        return s[:, _SPANNUNG_KOMP[name]]
    if name in _SPANNUNG_HAUPT or name == "Spannung Worst Principal (MPa)":
        p = _hauptwerte(s)
        return p[:, _SPANNUNG_HAUPT[name]] if name in _SPANNUNG_HAUPT else _worst(p)
    if werkstoff is None or werkstoff.get("E") is None or len(werkstoff["E"]) != len(s):
        return None
    nu = np.asarray(werkstoff["nu"], dtype=np.float64)
    if name == "Vergleichsspannung GDH (MPa)":                       # wie solver.compute_gdh
        p = _hauptwerte(s)
        g = p - nu[:, None] * (p.sum(axis=1, keepdims=True) - p)
        return np.where(np.abs(g[:, 0]) >= np.abs(g[:, 2]), g[:, 0], g[:, 2])
    E = np.asarray(werkstoff["E"], dtype=np.float64)
    spur = s[:, :3].sum(axis=1)
    eps = ((1.0 + nu)[:, None] * s) / E[:, None]                     # Tensor-Dehnung
    eps[:, :3] -= (nu * spur / E)[:, None]
    if e.get("e0") is not None:                                      # Wärmedehnung (Gesamtdehnung wie im Lastschritt)
        eps[:, :3] += np.asarray(e["e0"], dtype=np.float64)[:, None]
    if name in _DEHNUNG_KOMP:
        j = _DEHNUNG_KOMP[name]
        return 100.0 * (2.0 * eps[:, j] if j >= 3 else eps[:, j])
    if name == "Dehnung Von-Mises (%)":                              # wie solver.compute_von_mises(is_strain=True)
        g = 2.0 * eps[:, 3:]
        t1 = (eps[:, 0] - eps[:, 1]) ** 2 + (eps[:, 1] - eps[:, 2]) ** 2 + (eps[:, 2] - eps[:, 0]) ** 2
        return 100.0 / (1.0 + nu) * np.sqrt(0.5 * (t1 + 1.5 * (g ** 2).sum(axis=1)))
    p = _hauptwerte(eps)
    return 100.0 * (p[:, _DEHNUNG_HAUPT[name]] if name in _DEHNUNG_HAUPT else _worst(p))


def stellungen_von(ergebnis):
    """Stellungen vor dem Lastschritt, den `ergebnis` beschreibt (leer, wenn keine gerechnet wurden)."""
    return list((ergebnis or {}).get("stellungen") or [])


def gesamtzahl(voll):
    """Zahl aller Stellungen (Teilschritte) des Lastfalls `voll` (letzter Schritt mit Liste `schritte`)."""
    if not isinstance(voll, dict):
        return 0
    return sum(len(stellungen_von(s)) for s in (voll.get("schritte") or [])) + len(stellungen_von(voll))


def wiedergabefolge(voll, zwischenbilder=0, n=None, stellungen=True, nur_gerechnet=None):
    """Folge aller Bilder der Wiedergabe für den Lastfall `voll`: Liste von Wörterbüchern.

    * {"art": "voll", "k": k}                     – Lastschritt k (volles Ergebnis)
    * {"art": "stellung", "k": k, "j": j, "n": n, "e": Eintrag}  – Stellung (Teilschritt j von n) VOR Lastschritt k
    * {"art": "zwischen", "k": k, "t": t}          – interpoliertes Zwischenbild zwischen Lastschritt k und k + 1
                                                    (nur wo keine Stellungen gerechnet sind; `zwischenbilder` Bilder je Lücke)
    Stellungen vor Lastschritt 1 beginnen bei der Ausgangslage u = 0. `n` statt `voll`: n Lastschritte ohne Stellungen
    (Exact-Ergebnis); `stellungen=False` lässt die Stellungen weg (Fläche lässt keine Zuordnung zu).
    `nur_gerechnet` = Name einer Größe (ST1, N86, Schalter „Zwischenbilder“ aus): nur die Stellungen, für die diese Größe
    gerechnet vorliegt (`quelle`); sonst zeigt die Wiedergabe nur die Lastschritte."""
    if voll is None:
        schritte = [{} for _ in range(int(n or 0))]
    else:
        schritte = list(voll.get("schritte") or []) + [voll]
    n = len(schritte)
    folge = []
    for k in range(1, n + 1):
        st = stellungen_von(schritte[k - 1]) if stellungen else []
        if nur_gerechnet is not None:
            st = [e for e in st if quelle(e, nur_gerechnet) is not None]
        if st:
            for e in st:
                folge.append({"art": "stellung", "k": k, "j": e["teil"], "n": e["n_teil"], "e": e})
        elif k > 1 and zwischenbilder > 0:
            for j in range(1, int(zwischenbilder)):
                folge.append({"art": "zwischen", "k": k - 1, "t": j / float(zwischenbilder)})
        folge.append({"art": "voll", "k": k})
    return folge


def kontakt_vorbereiten(punkte, teil, kontakt_ls, alle_st, pitch):
    """ST1 (N92): Zuordnung der Kontaktgrößen der Stellungen zu den Punkten der Ergebnisfläche, einmal je Wiedergabe.
    `punkte` = unverformte Punkte der Fläche, `teil` = Bauteil je Punkt (None: eines), `kontakt_ls` = Kontaktdaten eines
    Lastschritts (Kontaktseite, Bauteile je Punkt – sie ändern sich zwischen den Stellungen nicht), `alle_st` = Stellungen.
    Gesucht wird später nur unter den Flächenpunkten im Quader um alle Kontakt- und Gegenpunkte (+ 1 Voxel) – das hält die
    Suche je Bild klein. None, wenn es keine Kontaktdaten gibt."""
    if not kontakt_ls or not len(kontakt_ls.get("slave_points", [])):
        return None
    P = np.asarray(punkte, dtype=np.float64)
    quellen = [np.asarray(kontakt_ls["slave_points"], dtype=np.float64)]
    quellen += [np.asarray(e["kontakt"]["xm"], dtype=np.float64) for e in alle_st
                if e.get("kontakt") is not None and len(e["kontakt"]["i"])]
    alle = np.vstack(quellen)
    rand = float(pitch or 1.0)
    lo, hi = alle.min(axis=0) - rand, alle.max(axis=0) + rand
    kand = np.nonzero(np.all((P >= lo) & (P <= hi), axis=1))[0]
    t = np.zeros(len(P), dtype=np.int64) if teil is None else np.rint(np.asarray(teil)).astype(np.int64)
    return {"kand": kand, "pts": P[kand], "teil": t[kand], "n": len(P), "ls": kontakt_ls, "pitch": float(pitch or 1.0)}


def kontakt_auf_punkte(vorb, e, name):
    """ST1 (N92): Kontaktdruck, -reibspannung oder -status (`name`) der Stellung e an den Punkten der Ergebnisfläche – wie beim
    Lastschritt (`field_mapping.contact_fields_on_points`: nächster Kontakt- bzw. Gegenpunkt innerhalb 0,6 Voxel), mit den
    Werten und Gegenpunkten DIESER Stellung. Gegenpunkte offener Punkte sind nicht gespeichert: dort zeigt die Gegenseite
    nichts (Status ohne Farbe), die Kontaktseite „offen“. Außerhalb der Kontaktzone Druck 0, Status NaN (wie im Lastschritt)."""
    from src.physics.field_mapping import contact_fields_on_points
    k, ls = e["kontakt"], vorb["ls"]
    n_p = int(k["n"])
    idx = np.asarray(k["i"], dtype=np.int64)
    p, t = kontakt_dicht(k, "p"), kontakt_dicht(k, "t")
    s = kontakt_dicht(k, "s").astype(np.int64)
    xm = np.full((n_p, 3), 1e9)                                       # offene Punkte: Gegenpunkt unbekannt → weit weg
    xm[idx] = np.asarray(k["xm"], dtype=np.float64)
    c = {"slave_points": ls["slave_points"], "master_points": xm, "slave_part": ls["slave_part"],
         "master_part": ls["master_part"], "pressure": p, "shear": t, "pressure_raw": p, "status": s,
         "gap": np.zeros(n_p), "has_normal": np.zeros(n_p, dtype=bool)}
    status = str(name) == "Kontaktstatus"
    out = np.full(vorb["n"], np.nan if status else 0.0)
    for tp in np.unique(vorb["teil"]):
        sel = vorb["teil"] == tp
        werte = contact_fields_on_points(vorb["pts"][sel], int(tp), c, vorb["pitch"])
        out[vorb["kand"][sel]] = werte[str(name)]
    return out


def gewichte(mapper, punkte, part=None):
    """Zelle und Ansatzfunktionen der `punkte` im Voxelnetz EINMAL bestimmen (Flächenzuordnung, `VoxelFieldMapper`):
    Rückgabe (Knoten (N, 8), Gewichte (N, 8)); Punkte außerhalb des Netzes bekommen Gewicht 0. Mit `auf_punkte` wird jede
    Stellung dann nur noch ausgewertet (Gather + Summe), ohne erneut zu suchen."""
    cell, loc, _ = mapper.locate(np.asarray(punkte, dtype=np.float64), part)
    found = cell >= 0
    x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
    w = np.empty((len(loc), 8))
    for c in range(8):
        w[:, c] = (x if c & 1 else 1 - x) * (y if c & 2 else 1 - y) * (z if c & 4 else 1 - z)
    w[~found] = 0.0
    return mapper.cells[np.where(found, cell, 0)], w.astype(np.float32)


def auf_punkte(gew, werte):
    """Knotenwerte (n,) oder (n, k) mit den Gewichten aus `gewichte` an die Punkte der Fläche bringen (float32)."""
    nodes, w = gew
    v = np.asarray(werte, dtype=np.float32)
    return np.einsum("nc,nc...->n...", w, v[nodes])


def verschiebungsfeld(name, u, R=None):
    """Knotenfeld [mm] zu einer Verschiebungsgröße aus der Verschiebung u (Knoten × 3, Rahmen des Lösers): „Verschiebung (mm)“
    (Betrag) oder „Verschiebung X/Y/Z (mm)“ (Komponenten im Modellsystem, R = Drehung Gitter → Modell). Andere Größen: None
    (für sie gibt es zwischen den Lastschritten keine gerechneten Werte)."""
    n = str(name)
    if n == "Verschiebung (mm)":
        return np.linalg.norm(np.asarray(u, dtype=np.float32), axis=1)
    for i, ax in enumerate("XYZ"):
        if n == f"Verschiebung {ax} (mm)":
            um = np.asarray(u, dtype=np.float32)
            if R is not None and not np.allclose(R, np.eye(3)):
                from src.geometry import grid_frame as GF
                um = GF.vek_ins_modell(um.astype(np.float64), R).astype(np.float32)
            return um[:, i]
    return None


def beginnt_bei_null(name):
    """Größen, die in der Ausgangslage (vor Lastschritt 1) null sind: Spannung, Dehnung, Verschiebung, Kontaktgrößen."""
    return str(name).startswith(("Spannung", "Dehnung", "Verschiebung", "Hauptspannung", "Kontakt", "Von-Mises"))


def bildtext(b, n):
    """Beschriftung eines Bildes der Wiedergabe (n = Zahl der Lastschritte)."""
    if b["art"] == "voll":
        return f"Lastschritt {b['k']} von {n}"
    if b["art"] == "stellung":
        e = b["e"]
        txt = f"Lastschritt {b['k']} von {n}, Stellung {b['j']} von {b['n']}"
        if e.get("normalkraft") is not None:
            txt += f" – Kontakt: Normalkraft {e['normalkraft']:.3g} N"
            if e.get("reibkraft"):
                txt += f", Reibkraft {e['reibkraft']:.3g} N"
            if e.get("kontakt_spalt") is not None:            # EX4 (N185): Kraft dieser Stellung über einem Spalt getragen
                txt += (f" – Kontakt in dieser Stellung unzuverlässig (Druck über bis {e['kontakt_spalt']:.2g} mm Spalt, "
                        "Kraft hier nicht verlässlich)")
        return txt
    return (f"Zwischenbild (interpoliert) – zwischen Lastschritt {b['k']} und {b['k'] + 1}, "
            f"{int(round(100 * b['t']))} %")
