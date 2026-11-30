"""Ergebnis der Exact-Rechnung lesen (PR1, Doku 51 § 3).

* `lese_frd`: eigener Leser für das ASCII-.frd von ccx – Knoten (2C), Elemente (3C), je Ergebnisblock (100C) Name,
  Schritt, Inkrement, Gesamtzeit, Komponenten und Werte; feste Spaltenbreiten vektoriell über numpy-Bytefelder
  (PR0: 343 000 FHG in 0,54 s). Schritt und Inkrement stehen in der Zeile „1PSTEP <laufende Nr> <Inkrement> <Schritt>“.
* `lese_dat_summen`: Summen der Reaktionskräfte je Knotengruppe (*NODE PRINT, TOTALS=ONLY) aus der .dat-Datei.
* `zustaende`: Felder je Lastfall, Schritt und Inkrement (`Zustand`: u, σ, ε, ε_pl, Kontakt, Reaktionskräfte).
* `programm_felder`: Zustand → Schlüssel wie `computed_results` des Rapid-Modus (nodal_stress_vm, …), damit Anzeige,
  Sonde, Pfad, Schnitt und Bericht dieselben Größen finden (Lücken: Doku 51 § 3.3).
* `pyvista_netz`: Tet10 als QUADRATIC_TETRA mit den Punktfeldern unter den Anzeigenamen der Ergebnisliste.

Dehnungen: ccx schreibt in TOSTRAIN die **Tensor**-Schubkomponenten ε_xy (geprüft in test_praezise an einem linearen
Fall: ε_xy = (1 + ν)/E·σ_xy); das Programm zeigt technische Gleitungen γ = 2 ε_xy in %.
"""
from dataclasses import dataclass, field

import numpy as np

# Reihenfolge der Tensorkomponenten: Programm und ccx gleich (xx, yy, zz, xy, yz, xz bzw. zx)
_SPANNUNG = ("nodal_stress_xx", "nodal_stress_yy", "nodal_stress_zz", "nodal_stress_xy", "nodal_stress_yz",
             "nodal_stress_xz")
_DEHNUNG = ("nodal_strain_xx", "nodal_strain_yy", "nodal_strain_zz", "nodal_strain_xy", "nodal_strain_yz",
            "nodal_strain_xz")
_PLASTISCH = ("nodal_plastic_strain_xx", "nodal_plastic_strain_yy", "nodal_plastic_strain_zz", "nodal_plastic_strain_xy",
              "nodal_plastic_strain_yz", "nodal_plastic_strain_xz")
# Spalten der SDV von *PLASTIC (ccx: SDV1 = PEEQ, SDV2–7 = ε_pl 11, 22, 33, 12, 13, 23 als Tensor; SDV8–13 Rückspannung)
# in der Reihenfolge des Programms xx, yy, zz, xy, yz, xz – geprüft in test_praezise Abschnitt 14 (homogener Zustand mit
# Schub: ε_pl/s je Komponente gleich, also Tensor-Schub; Doku 33 „PR4“ Versuch 2)
SDV_EP = [1, 2, 3, 4, 6, 5]


def almansi_zu_log(v):
    """Plastische Dehnung der SDV bei großen Verformungen (ccx: Euler-Almansi-artig, e ≈ ½(1 − λ⁻²)) → logarithmisch
    ε = −½·ln(1 − 2e) in den Hauptrichtungen (Voigt mit Tensor-Schub, (n, 6)). Zugstab 5 %: SDV 0,0448 → 0,0469 gegen
    PEEQ 0,0472 (−0,6 %, roh −5,1 %)."""
    v = np.asarray(v, float)
    ok = np.all(np.isfinite(v), axis=1)
    out = np.full_like(v, np.nan)
    if ok.any():
        w, Q = np.linalg.eigh(_tensor(v[ok]))
        L = -0.5 * np.log(np.maximum(1.0 - 2.0 * w, 1e-12))
        T = np.einsum("nij,nj,nkj->nik", Q, L, Q)
        out[ok] = np.column_stack([T[:, 0, 0], T[:, 1, 1], T[:, 2, 2], T[:, 0, 1], T[:, 1, 2], T[:, 0, 2]])
    return out

# Schlüssel (computed_results) → Anzeigename der Ergebnisliste (src/fenster/ergebnis.py, EXTRA_NODAL_FIELDS)
ANZEIGE = {
    "nodal_stress_vm": "Spannung Von-Mises (MPa)", "nodal_stress_wp": "Spannung Worst Principal (MPa)",
    "nodal_stress_xx": "Spannung XX (MPa)", "nodal_stress_yy": "Spannung YY (MPa)", "nodal_stress_zz": "Spannung ZZ (MPa)",
    "nodal_stress_xy": "Spannung XY (MPa)", "nodal_stress_yz": "Spannung YZ (MPa)", "nodal_stress_xz": "Spannung XZ (MPa)",
    "nodal_stress_p1": "Hauptspannung S1 (MPa)", "nodal_stress_p2": "Hauptspannung S2 (MPa)",
    "nodal_stress_p3": "Hauptspannung S3 (MPa)", "nodal_stress_gdh": "Vergleichsspannung GDH (MPa)",
    "nodal_strain_vm": "Dehnung Von-Mises (%)", "nodal_strain_wp": "Dehnung Worst Principal (%)",
    "nodal_strain_xx": "Dehnung XX (%)", "nodal_strain_yy": "Dehnung YY (%)", "nodal_strain_zz": "Dehnung ZZ (%)",
    "nodal_strain_xy": "Dehnung XY (%)", "nodal_strain_yz": "Dehnung YZ (%)", "nodal_strain_xz": "Dehnung XZ (%)",
    "nodal_strain_p1": "Hauptdehnung E1 (%)", "nodal_strain_p2": "Hauptdehnung E2 (%)",
    "nodal_strain_p3": "Hauptdehnung E3 (%)",
    # neu in der Exact-Rechnung (Anzeige ab PR8)
    "nodal_peeq": "Dehnung plastisch äquivalent (%)",
    "nodal_peeq_auslastung": "Auslastung plastische Dehnung (%)",
    "nodal_plastic_strain_xx": "Dehnung plastisch XX (%)", "nodal_plastic_strain_yy": "Dehnung plastisch YY (%)",
    "nodal_plastic_strain_zz": "Dehnung plastisch ZZ (%)", "nodal_plastic_strain_xy": "Dehnung plastisch XY (%)",
    "nodal_plastic_strain_yz": "Dehnung plastisch YZ (%)", "nodal_plastic_strain_xz": "Dehnung plastisch XZ (%)",
    "nodal_contact_pressure": "Kontaktdruck (MPa)", "nodal_contact_shear": "Kontakt-Reibspannung (MPa)",
    "nodal_contact_gap": "Kontaktspalt (mm)",
    "nodal_contact_status": "Kontaktstatus (0 offen, 1 haftet, 2 gleitet, 3 geschlossen)",
    "nodal_contact_slip": "Kontakt-Schlupf (mm)",
    # Wärmerechnung (TM2, praezise/waerme.py): Temperatur, ΔT gegen die Bezugstemperatur, Wärmestromdichte, Gefälle
    "nodal_temperature": "Temperatur (°C)",
    "nodal_delta_t": "Temperaturänderung ΔT (K)",
    "nodal_heat_flux": "Wärmestromdichte (W/m²)",
    "nodal_heat_flux_x": "Wärmestromdichte X (W/m²)",
    "nodal_heat_flux_y": "Wärmestromdichte Y (W/m²)",
    "nodal_heat_flux_z": "Wärmestromdichte Z (W/m²)",
    "nodal_temp_gradient": "Temperaturgefälle (K/mm)",
}
WAERME_ANZEIGE = ("nodal_temperature", "nodal_delta_t", "nodal_heat_flux", "nodal_heat_flux_x", "nodal_heat_flux_y",
                  "nodal_heat_flux_z", "nodal_temp_gradient")


@dataclass
class FrdDaten:
    knoten_ids: np.ndarray                     # (n,)
    knoten: np.ndarray                         # (n, 3)
    element_ids: np.ndarray                    # (m,)
    element_typ: np.ndarray                    # (m,) frd-Typ (6 = Tet10)
    elemente: list                             # je Element Knoten-Ids (frd/ccx-Reihenfolge)
    bloecke: list = field(default_factory=list)   # dict(name, laufnr, schritt, inkrement, zeit, komp, ids, werte)

    def index(self):
        """Knoten-Id → Zeile in `knoten` (für Ergebnisblöcke)."""
        if getattr(self, "_idx", None) is None:
            m = int(self.knoten_ids.max()) + 1 if len(self.knoten_ids) else 1
            self._idx = np.full(m, -1, dtype=np.int64)
            self._idx[self.knoten_ids] = np.arange(len(self.knoten_ids))
        return self._idx

    def feld(self, block):
        """Werte eines Blocks auf alle Knoten (fehlende Knoten = NaN)."""
        a = np.full((len(self.knoten_ids), block["werte"].shape[1]), np.nan)
        idx = self.index()
        ok = block["ids"] < len(idx)
        a[idx[block["ids"][ok]]] = block["werte"][ok]
        return a

    def tets(self):
        """Tet10-Elemente als Indizes in `knoten` (C3D10/VTK-Reihenfolge), (m, 10)."""
        sel = [e for e, t in zip(self.elemente, self.element_typ) if t == 6]
        return self.index()[np.asarray(sel, dtype=np.int64)] if sel else np.zeros((0, 10), dtype=np.int64)

    def schritte(self):
        """[(Schritt, Inkrement)] in der Reihenfolge der Datei."""
        out = []
        for b in self.bloecke:
            k = (b["schritt"], b["inkrement"])
            if k not in out:
                out.append(k)
        return out


def _block(zeilen, n):
    """Feste Spaltenbreiten (I10 Knoten ab Spalte 3, E12.5 Werte ab Spalte 13) vektoriell lesen. Mehr als 6 Werte je
    Knoten (z. B. SDV, 13 Werte) stehen in Folgezeilen „ -2“ (je 6 Werte, gleiche Spalten)."""
    m = max(1, -(-n // 6))                               # Zeilen je Knoten
    if m > 1:
        zeilen = zeilen[:len(zeilen) - len(zeilen) % m]
        ids, _ = _block(zeilen[::m], 6)
        teile = [_block([z[:3] + " " * 10 + z[13:] for z in zeilen[j::m]], min(6, n - 6 * j))[1] for j in range(m)]
        return ids, np.hstack(teile)
    L = 13 + 12 * n
    a = np.array([z[:L].ljust(L) for z in zeilen], dtype=f"S{L}").view(np.uint8).reshape(len(zeilen), L)
    ids = np.char.strip(a[:, 3:13].copy().view("S10").ravel())
    ids = np.where(ids == b"", b"0", ids).astype(np.int64)
    w = a[:, 13:L].copy().view("S12").reshape(len(zeilen), n)
    try:
        werte = w.astype(float)
    except ValueError:                                   # NaN aus ccx („-NAN(IND)“)
        werte = np.array([[float(x) if b"NAN" not in x.upper() else np.nan for x in r] for r in w])
    return ids, werte


def lese_frd(pfad):
    """ASCII-.frd von ccx → FrdDaten."""
    with open(pfad, "r", encoding="latin-1") as f:
        zz = f.read().splitlines()
    knoten_ids, knoten = np.zeros(0, np.int64), np.zeros((0, 3))
    el_ids, el_typ, elemente, bloecke = [], [], [], []
    laufnr, inkrement, schritt = 0, 0, 0
    i = 0
    while i < len(zz):
        z = zz[i]
        if z.startswith("    2C"):
            j = i + 1
            while not zz[j].startswith(" -3"):
                j += 1
            knoten_ids, knoten = _block(zz[i + 1:j], 3) if j > i + 1 else (knoten_ids, knoten)
            i = j
        elif z.startswith("    3C"):
            j = i + 1
            while not zz[j].startswith(" -3"):
                if zz[j].startswith(" -1"):
                    t = zz[j].split()
                    el_ids.append(int(t[1]))
                    el_typ.append(int(t[2]))
                    elemente.append([])
                elif zz[j].startswith(" -2"):
                    elemente[-1] += [int(x) for x in zz[j].split()[1:]]
                j += 1
            i = j
        elif z.startswith("    1PSTEP"):
            t = z.split()
            laufnr, inkrement, schritt = int(t[1]), int(t[2]), int(t[3])
        elif z.startswith("  100C"):
            zeit = float(z[12:24])
            kopf = zz[i + 1]
            name = kopf[5:13].strip()
            j = i + 2
            komp = []
            while zz[j].startswith(" -5"):
                komp.append(zz[j][5:13].strip())
                j += 1
            k = j
            while not zz[k].startswith(" -3"):
                k += 1
            daten = zz[j:k]
            n = (len(daten[0].rstrip()) - 13) // 12 if daten else 0
            if len(daten) > 1 and daten[1].startswith(" -2"):      # Folgezeilen: Zahl der Werte aus den Komponenten
                n = len([c for c in komp if c != "ALL"])
            ids, werte = _block(daten, n) if daten else (np.zeros(0, np.int64), np.zeros((0, 0)))
            bloecke.append(dict(name=name, laufnr=laufnr, schritt=schritt, inkrement=inkrement, zeit=zeit,
                                komp=[c for c in komp if c != "ALL"][:n], ids=ids, werte=werte))
            i = k
        i += 1
    return FrdDaten(knoten_ids=knoten_ids, knoten=knoten, element_ids=np.asarray(el_ids, np.int64),
                    element_typ=np.asarray(el_typ, np.int64), elemente=elemente, bloecke=bloecke)


def lese_dat_bloecke(pfad):
    """Blöcke der .dat (*NODE PRINT) je Ausgabezeitpunkt: [{"groesse": "force"/"displacements"/…, "gruppe": NAME,
    "zeit": Gesamtzeit, "total": bool, "knoten": (k,) Knoten-Ids oder None, "werte": (k, 3)}]. Summen
    (TOTALS=ONLY) haben eine Zeile ohne Knotennummer."""
    out = []
    try:
        with open(pfad, encoding="latin-1") as f:
            zz = f.read().splitlines()
    except OSError:
        return out
    for i, z in enumerate(zz):
        s = z.strip().lower()
        if " for set " not in s or " and time " not in s:
            continue
        w_ = s.split()
        total = w_[0] == "total"
        gruppe = z.strip().split()[w_.index("set") + 1].upper()
        zeit = float(s.rsplit("time", 1)[1])
        j = i + 1
        while j < len(zz) and not zz[j].strip():
            j += 1
        zeilen = []
        while j < len(zz) and zz[j].strip():
            try:
                zeilen.append([float(x) for x in zz[j].split()])
            except ValueError:
                break
            j += 1
        if not zeilen:
            continue
        a = np.array(zeilen, float)
        knoten = None if total else a[:, 0].astype(np.int64)
        out.append(dict(groesse=w_[1] if total else w_[0], gruppe=gruppe, zeit=zeit, total=total, knoten=knoten,
                        werte=a[:, :3] if total else a[:, 1:4]))
    return out


def lese_dat_summen(pfad):
    """Summen aus *NODE PRINT …, TOTALS=ONLY: [{"groesse": "force", "gruppe": NAME, "zeit": t, "wert": [x, y, z]}]."""
    return [dict(groesse=b["groesse"], gruppe=b["gruppe"], zeit=b["zeit"], wert=[float(v) for v in b["werte"][0]])
            for b in lese_dat_bloecke(pfad) if b["total"]]


# ---------------------------------------------------------------------------------------------- Zustände
@dataclass
class Zustand:
    """Ergebnis eines Lastfalls in einem Schritt/Inkrement auf allen Knoten des Netzes."""
    lastfall: int
    schritt: int
    inkrement: int
    zeit: float
    u: np.ndarray                                  # (n, 3) mm
    S: np.ndarray | None = None                    # (n, 6) MPa
    E: np.ndarray | None = None                    # (n, 6) Tensor (ε_xy, nicht γ)
    PEEQ: np.ndarray | None = None                 # (n,)
    kontakt: dict = field(default_factory=dict)    # Komponenten von CONTACT (PR6)
    reaktionen: dict = field(default_factory=dict)  # Knotengruppe → [Fx, Fy, Fz] N
    temperatur: np.ndarray | None = None
    rf: np.ndarray | None = None                   # (n, 3) N Reaktionskraft je Knoten (*NODE FILE RF, Block FORC)
    EP: np.ndarray | None = None                   # (n, 6) plastische Dehnung, Tensor (SDV2–7; große Verformungen: log)


def zustaende(frd, lastfall=1, dat=None, nur_schrittende=True, grosse_verformung=False):
    """Zustände aus FrdDaten (und den Summen der .dat): je Schritt das letzte Inkrement oder alle Inkremente.
    grosse_verformung: plastische Dehnung der SDV (endliche Dehnung) in logarithmische umrechnen (almansi_zu_log); ohne
    große Verformungen sind die SDV schon die plastische Dehnung (homogener Zustand: ε_pl ∥ s und PEEQ exakt)."""
    namen = {"DISP": "u", "STRESS": "S", "TOSTRAIN": "E", "PE": "PEEQ", "NDTEMP": "temperatur", "FORC": "rf"}
    gruppen = {}
    for b in frd.bloecke:
        gruppen.setdefault((b["schritt"], b["inkrement"]), []).append(b)
    schluessel = frd.schritte()
    if nur_schrittende:
        letzte = {}
        for s, k in schluessel:
            letzte[s] = (s, k)
        schluessel = list(letzte.values())
    summen = list(dat or [])
    out = []
    for s, k in schluessel:
        felder, zeit, kontakt = {}, 0.0, {}
        for b in gruppen[(s, k)]:
            zeit = b["zeit"]
            a = frd.feld(b)
            if b["name"] in namen:
                felder[namen[b["name"]]] = a[:, 0] if b["name"] in ("PE", "NDTEMP") else a[:, :6 if a.shape[1] >= 6 else 3]
            elif b["name"] == "SDV" and a.shape[1] >= 7:     # *PLASTIC: SDV1 = PEEQ, SDV2–7 = plastische Dehnung
                felder["EP"] = almansi_zu_log(a[:, SDV_EP]) if grosse_verformung else a[:, SDV_EP]
                felder.setdefault("PEEQ", a[:, 0])
            elif b["name"] == "CONTACT":
                kontakt = {c: a[:, j] for j, c in enumerate(b["komp"])}
        if "u" not in felder:
            continue
        reak = {}
        for d in summen:
            if d["groesse"] == "force" and abs(d["zeit"] - zeit) <= 1e-9 * max(1.0, abs(zeit)):
                reak[d["gruppe"]] = d["wert"]
        out.append(Zustand(lastfall=lastfall, schritt=s, inkrement=k, zeit=zeit, u=felder["u"], S=felder.get("S"),
                           E=felder.get("E"), PEEQ=felder.get("PEEQ"), kontakt=kontakt, reaktionen=reak,
                           temperatur=felder.get("temperatur"), rf=felder.get("rf"), EP=felder.get("EP")))
    return out


# ---------------------------------------------------------------------------------------------- Programmgrößen
def _tensor(v):
    """(n, 6) Voigt (xx, yy, zz, xy, yz, xz) → (n, 3, 3)."""
    t = np.zeros((len(v), 3, 3))
    t[:, 0, 0], t[:, 1, 1], t[:, 2, 2] = v[:, 0], v[:, 1], v[:, 2]
    t[:, 0, 1] = t[:, 1, 0] = v[:, 3]
    t[:, 1, 2] = t[:, 2, 1] = v[:, 4]
    t[:, 0, 2] = t[:, 2, 0] = v[:, 5]
    return t


def hauptwerte(v):
    """Hauptwerte absteigend (n, 3) eines Tensorfelds (Voigt mit Tensor-Schubkomponenten)."""
    ok = np.all(np.isfinite(v), axis=1)
    p = np.full((len(v), 3), np.nan)
    if ok.any():
        p[ok] = np.linalg.eigvalsh(_tensor(v[ok]))[:, ::-1]
    return p


def _worst(p):
    return np.where(np.abs(p[:, 0]) >= np.abs(p[:, 2]), p[:, 0], p[:, 2])


def von_mises(v):
    return np.sqrt(0.5 * ((v[:, 0] - v[:, 1]) ** 2 + (v[:, 1] - v[:, 2]) ** 2 + (v[:, 2] - v[:, 0]) ** 2)
                   + 3.0 * (v[:, 3] ** 2 + v[:, 4] ** 2 + v[:, 5] ** 2))


def programm_felder(z, nu=0.3):
    """Zustand → dict mit den Schlüsseln von `computed_results` des Rapid-Modus (Knotenwerte, Einheiten wie dort:
    MPa, Dehnungen in %, technische Gleitung). `nu`: Querkontraktion (Zahl oder je Knoten) für Dehnung Von-Mises und GDH."""
    out = {"displacements": np.asarray(z.u, float), "converged": True}
    nu = np.asarray(nu, float)
    if z.S is not None:
        S = np.asarray(z.S, float)
        p = hauptwerte(S)
        out.update({k: S[:, j] for j, k in enumerate(_SPANNUNG)})
        out.update(nodal_stress_vm=von_mises(S), nodal_stress_wp=_worst(p), nodal_stress_p1=p[:, 0],
                   nodal_stress_p2=p[:, 1], nodal_stress_p3=p[:, 2])
        nn = nu[:, None] if nu.ndim == 1 else nu
        g = p - nn * (p.sum(axis=1, keepdims=True) - p)          # wie solver.compute_gdh
        out["nodal_stress_gdh"] = np.where(np.abs(g[:, 0]) >= np.abs(g[:, 2]), g[:, 0], g[:, 2])
    if z.E is not None:
        E = np.asarray(z.E, float)
        p = hauptwerte(E)
        tech = E.copy()
        tech[:, 3:] *= 2.0                                       # Tensor → technische Gleitung
        out.update({k: 100.0 * tech[:, j] for j, k in enumerate(_DEHNUNG)})
        vm = np.sqrt(0.5 * ((E[:, 0] - E[:, 1]) ** 2 + (E[:, 1] - E[:, 2]) ** 2 + (E[:, 2] - E[:, 0]) ** 2
                            + 1.5 * (tech[:, 3] ** 2 + tech[:, 4] ** 2 + tech[:, 5] ** 2)))
        out.update(nodal_strain_vm=100.0 * vm / (1.0 + nu), nodal_strain_wp=100.0 * _worst(p),
                   nodal_strain_p1=100.0 * p[:, 0], nodal_strain_p2=100.0 * p[:, 1], nodal_strain_p3=100.0 * p[:, 2])
    if z.PEEQ is not None:
        out["nodal_peeq"] = 100.0 * np.asarray(z.PEEQ, float)
    if z.EP is not None:                                        # Tensor → technische Gleitung wie bei den Dehnungen
        ep = np.asarray(z.EP, float).copy()
        ep[:, 3:] *= 2.0
        out.update({k: 100.0 * ep[:, j] for j, k in enumerate(_PLASTISCH)})
    if z.kontakt:                                               # CONTACT: COPEN, CSLIP1, CSLIP2, CPRESS, CSHEAR1, CSHEAR2
        k = z.kontakt
        if "CPRESS" in k:
            out["nodal_contact_pressure"] = k["CPRESS"]
        if "CSHEAR1" in k and "CSHEAR2" in k:
            out["nodal_contact_shear"] = np.hypot(k["CSHEAR1"], k["CSHEAR2"])
        if "COPEN" in k:
            out["nodal_contact_gap"] = k["COPEN"]
    out["support_reactions"] = [{"key": g, "force": list(f)} for g, f in z.reaktionen.items()]
    return out


def _tet10_form(L):
    """Formfunktionen des C3D10 (VTK-Reihenfolge) und Ableitungen nach (r, s, t) aus den Volumenkoordinaten L (k, 4)."""
    kanten = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))
    N = np.empty((len(L), 10))
    N[:, :4] = L * (2 * L - 1)
    dL = np.array([[-1, 1, 0, 0], [-1, 0, 1, 0], [-1, 0, 0, 1]], float)        # dL_i/d(r, s, t)
    dN = np.empty((len(L), 3, 10))
    dN[:, :, :4] = (4 * L - 1)[:, None, :] * dL[None]
    for m, (i, j) in enumerate(kanten):
        N[:, 4 + m] = 4 * L[:, i] * L[:, j]
        dN[:, :, 4 + m] = 4 * (L[:, i, None] * dL[None, :, j] + L[:, j, None] * dL[None, :, i])
    return N, dN


class Tet10Sonde:
    """Werte von Knotenfeldern an beliebigen Punkten eines Tet10-Netzes (quadratische Formfunktionen).

    Je Punkt: Kandidaten über die Elementmittelpunkte (KD-Baum), je Kandidat die Elementkoordinaten über Newton auf
    x(ξ) = Σ N_i(ξ)·X_i (gekrümmte Elemente), gewählt wird das Element, in dem der Punkt am tiefsten liegt (größte kleinste
    Volumenkoordinate). Punkte knapp außerhalb des Netzes (Punkt auf dem exakten gekrümmten Rand, Netz Abweichung
    ~10⁻⁵·h) werden bis `toleranz` (Anteil der Elementkoordinaten) angenommen und mit den Formfunktionen fortgesetzt.
    Ersetzt pv.sample, das an gekrümmten Rändern von Tet10 falsche Elemente wählte (H3: 16,9 statt 30,7 MPa; Doku 33)."""

    def __init__(self, knoten, tets, toleranz=0.02, kandidaten=24):
        from scipy.spatial import cKDTree
        self.X = np.asarray(knoten, float)
        self.T = np.asarray(tets, np.int64)
        self.tol, self.k = float(toleranz), int(min(kandidaten, len(self.T)))
        self.baum = cKDTree(self.X[self.T[:, :4]].mean(axis=1))

    def lage(self, punkte):
        """(Element je Punkt, N (k, 10)); Element −1 = außerhalb."""
        P = np.asarray(punkte, float).reshape(-1, 3)
        _, kand = self.baum.query(P, k=self.k)
        kand = np.atleast_2d(kand).reshape(len(P), -1)
        el = np.full(len(P), -1, np.int64)
        Nb = np.zeros((len(P), 10))
        for i, p in enumerate(P):
            E = kand[i]
            Xe = self.X[self.T[E]]                                     # (c, 10, 3)
            # Startwert aus dem geraden Tetraeder
            A = np.stack([Xe[:, 1] - Xe[:, 0], Xe[:, 2] - Xe[:, 0], Xe[:, 3] - Xe[:, 0]], axis=2)
            xi = np.linalg.solve(A, (p - Xe[:, 0])[:, :, None])[:, :, 0]
            for _ in range(8):
                L = np.column_stack([1 - xi.sum(1), xi])
                N, dN = _tet10_form(L)
                x = np.einsum("cn,cnj->cj", N, Xe)
                J = np.einsum("cin,cnj->cji", dN, Xe)                  # dx_j/dξ_i → (c, 3, 3)
                try:
                    xi = xi + np.linalg.solve(J, (p - x)[:, :, None])[:, :, 0]
                except np.linalg.LinAlgError:
                    break
            L = np.column_stack([1 - xi.sum(1), xi])
            tief = L.min(axis=1)
            j = int(np.argmax(tief))
            if tief[j] >= -self.tol:
                el[i] = E[j]
                Nb[i] = _tet10_form(L[j:j + 1])[0][0]
        return el, Nb

    def werte(self, punkte, feld):
        """Feld (n,) oder (n, k) an den Punkten; außerhalb NaN."""
        el, N = self.lage(punkte)
        f = np.asarray(feld, float)
        v = np.einsum("pn,pn...->p...", N, f[self.T[np.maximum(el, 0)]])
        v[el < 0] = np.nan
        return v


def pyvista_netz(knoten, tets, tet_teil=None):
    """Tet10-Netz (C3D10/VTK-Reihenfolge) als pv.UnstructuredGrid QUADRATIC_TETRA (unverformt)."""
    import pyvista as pv
    m = len(tets)
    cells = np.hstack([np.full((m, 1), 10, dtype=np.int64), np.asarray(tets, np.int64)]).ravel()
    g = pv.UnstructuredGrid(cells, np.full(m, pv.CellType.QUADRATIC_TETRA, dtype=np.uint8), np.asarray(knoten, float))
    if tet_teil is not None:
        g.cell_data["teil"] = np.asarray(tet_teil)
    return g


def felder_anhaengen(gitter, felder):
    """Programmgrößen (programm_felder) als Punktfelder unter den Anzeigenamen; Verschiebung wie im Hauptfenster."""
    u = np.asarray(felder["displacements"], float).reshape(-1, 3)
    gitter.point_data["Verschiebung"] = u
    gitter.point_data["Verschiebung (mm)"] = np.linalg.norm(u, axis=1)
    for k, ax in enumerate("XYZ"):
        gitter.point_data[f"Verschiebung {ax} (mm)"] = u[:, k]
    for k, name in ANZEIGE.items():
        if k in felder:
            gitter.point_data[name] = np.asarray(felder[k], float)
    return gitter
