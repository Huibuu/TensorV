"""
Konvergenzstudie (Paket C1 – dokumentation/45_konvergenzstudie.md).

Beantwortet „ist das Netz fein genug?“: dieselbe Aufgabe wird mit 2–3 Auflösungen gerechnet (über die Python-Schnittstelle,
also wie im GUI), ausgewertet werden das Spannungsmaximum (mit Ort), Werte an Messpunkten, die größte Verschiebung und die
Lagerreaktionen. Aus den Werten je Größe folgen

  * die beobachtete Ordnung p und die Richardson-Extrapolation auf Voxelgröße 0,
  * das Unsicherheitsband nach dem Gitterkonvergenzindex (GCI, Roache; Fs = 1,25 bei drei Stufen),
  * eine Einstufung: „konvergiert“, „monoton, aber langsam“, „nicht monoton“, „Singularität“ (der Wert wächst mit jeder
    Verfeinerung und das Maximum liegt laut Hinweisen aus `result_warnings` an einer scharfen Kante bzw. am Lagerrand),
    „nicht konvergiert“ (wächst oder fällt ohne Hinweis auf eine Singularität), „zwei Stufen“ (nur Richtung und Differenz),
  * eine Empfehlung („Auflösung auf N Voxel erhöhen“, „Submodell hier“ mit Kasten, „Singularität“, „ausreichend“) samt
    Voxelzahl, GPU-Speicher und Dauer aus der Modellprüfung (`Projekt.vorschau`).

Extrapoliert wird nur, wenn die Einstufung es trägt (monoton, Differenzen schrumpfen, Ordnung plausibel); sonst gibt es
nur die Werte und die Spannweite.

    from src.fem_api import Projekt
    from src.postprocessing import konvergenz as KV
    p = Projekt("halter.json")
    s = KV.studie(p, stufen=3, faktor=1.5, groessen=[KV.maximum(), KV.punkt([0, 0.5, 0.5], "Spannung XX (MPa)")])
    print(s.text())
"""
import math
import time

import numpy as np

VM = "Spannung Von-Mises (MPa)"

# Einstufungen (Schlüssel; Texte in EINSTUFUNG_TEXT)
KONVERGIERT = "konvergiert"
LANGSAM = "langsam"
NICHT_MONOTON = "nicht_monoton"
SINGULARITAET = "singularitaet"
NICHT_KONVERGIERT = "nicht_konvergiert"
ZWEI_STUFEN = "zwei_stufen"
NICHT_AUSWERTBAR = "nicht_auswertbar"
EINSTUFUNG_TEXT = {
    KONVERGIERT: "konvergiert",
    LANGSAM: "monoton, aber langsam",
    NICHT_MONOTON: "nicht monoton",
    SINGULARITAET: "Singularität, nicht konvergiert",
    NICHT_KONVERGIERT: "nicht konvergiert",
    ZWEI_STUFEN: "nur zwei Stufen",
    NICHT_AUSWERTBAR: "nicht auswertbar",
}
# Rangfolge für die Empfehlung (größer = schlechter)
_RANG = {KONVERGIERT: 0, ZWEI_STUFEN: 1, LANGSAM: 2, NICHT_MONOTON: 3, NICHT_KONVERGIERT: 4, SINGULARITAET: 5,
         NICHT_AUSWERTBAR: 6}

FS_DREI_STUFEN = 1.25        # Sicherheitsfaktor des GCI bei drei Gittern (Roache)
FS_ZWEI_STUFEN = 3.0         # … bei zwei Gittern (nur mit angenommener Ordnung)
GLEICH_TOL = 5e-3            # alle Stufen auf 0,5 % gleich (Rauschen der Randschicht, weit unter dem GCI-Ziel) → exakt (z. B. Zugstab), keine Ordnung bestimmbar
GCI_TOL = 0.05               # „konvergiert“: Unsicherheit der feinsten Stufe höchstens 5 % (Validierungstoleranz)
P_MIN, P_MAX = 0.5, 4.0      # plausible beobachtete Ordnung (Voxel-FE: Spannung ~1, Verschiebung bis ~2)
R_MIN = 1.05                 # kleinstes Verfeinerungsverhältnis der Voxelgröße, das sich noch auswerten lässt
GPU_ANTEIL_OK = 0.85         # wie die Modellprüfung: darüber warnt sie (src/preflight.py)
SINGULAER_ARTEN = ("maximum_singular", "innenkante", "kleiner_radius", "lagerkante", "punktlast")


class StudieAbgebrochen(RuntimeError):
    """Abbruch während der Studie; `.studie` enthält die bis dahin gerechneten Stufen."""


# ---------------------------------------------------------------------------------------------------------------------
# Größen
# ---------------------------------------------------------------------------------------------------------------------
def _z(n):
    """Ganze Zahl mit Tausenderpunkt (deutsch)."""
    return f"{n:,.0f}".replace(",", ".")


def maximum(feld=VM, name=None):
    """Größtes Feldmaximum (Ort wird mitgeführt), Standard Von-Mises-Spannung."""
    return {"art": "max", "feld": feld, "name": name or f"Maximum {feld}"}


def punkt(ort, feld=VM, name=None):
    """Feldwert an einem Punkt (Modellsystem, mm), z. B. Kerbspannung am Scheitel oder Verschiebung an einer Marke."""
    o = [float(c) for c in ort]
    return {"art": "punkt", "feld": feld, "ort": o, "name": name or f"{feld} bei ({o[0]:g}; {o[1]:g}; {o[2]:g})"}


def max_verschiebung(name="Größte Verschiebung (mm)"):
    return {"art": "umax", "name": name}


def reaktionen(name="Summe der Lagerkräfte (N)"):
    """Summe der Beträge der Lagerreaktionen (Kraftvektoren je Lager, Betrag der Vektorsumme je Lager aufaddiert)."""
    return {"art": "reaktion", "name": name}


def standard_groessen():
    return [maximum(), max_verschiebung(), reaktionen()]


# ---------------------------------------------------------------------------------------------------------------------
# Auswertung einer Wertereihe
# ---------------------------------------------------------------------------------------------------------------------
def _ordnung(e21, e32, r21, r32):
    """Beobachtete Ordnung p nach Celik et al. (Fixpunktiteration, auch für ungleiche Verhältnisse). e21 = f2 − f1,
    e32 = f3 − f2 (1 fein … 3 grob). Rückgabe nan, wenn die Iteration nicht konvergiert."""
    s = math.copysign(1.0, e32 / e21)
    p = abs(math.log(abs(e32 / e21))) / math.log(r21)
    for _ in range(200):
        a, b = r21 ** p - s, r32 ** p - s
        if a <= 0 or b <= 0:
            return float("nan")
        q = math.log(a / b)
        p_neu = abs(math.log(abs(e32 / e21)) + q) / math.log(r21)
        if abs(p_neu - p) < 1e-10:
            return p_neu
        p = 0.5 * (p + p_neu)                       # gedämpft: die reine Iteration pendelt bei großem q
    return float("nan")


def auswerten_reihe(h, f, singulaer_hinweis=False, singulaer_moeglich=False, p_annahme=None, gci_tol=GCI_TOL,
                    radius_grob=False):
    """Wertereihe f(h) auswerten. h, f: gleich lang, 2 oder 3 Einträge, beliebige Reihenfolge (nach h sortiert, h1 = feinste).
    singulaer_moeglich: Größe kann an einer Singularität wachsen (Spannungsmaximum); singulaer_hinweis: die Geometrie- und
    Ergebnisanalyse meldet das Maximum an einer scharfen Kante bzw. am Lagerrand. radius_grob: ein Kerbradius ist in einer
    Stufe mit unter 8 Voxeln aufgelöst (Hinweis `radius_grob`) – die Stufen liegen dann vor dem asymptotischen Bereich.
    Rückgabe dict: einstufung, p, extrapoliert (oder None), gci (relativ, oder None), band (lo, hi oder None), spanne
    (min, max), differenz (relativ zum feinsten Wert), r (Verhältnisse), text."""
    h = np.asarray(h, dtype=float)
    f = np.asarray(f, dtype=float)
    o = np.argsort(h)
    h, f = h[o], f[o]
    n = len(f)
    out = {"einstufung": NICHT_AUSWERTBAR, "p": None, "extrapoliert": None, "gci": None, "band": None,
           "spanne": None, "differenz": None, "r": []}
    if n < 2 or not np.all(np.isfinite(f)) or not np.all(np.isfinite(h)) or np.any(h <= 0):
        out["text"] = "Werte fehlen oder sind nicht endlich (Punkt außerhalb des Materials?)."
        return out
    out["spanne"] = (float(f.min()), float(f.max()))
    skala = float(np.max(np.abs(f)))
    r = [float(h[i + 1] / h[i]) for i in range(n - 1)]
    out["r"] = r
    if min(r) < R_MIN:
        out["text"] = f"Voxelgrößen zu ähnlich (Verhältnis {min(r):.3f} < {R_MIN}) – Stufen weiter auseinanderlegen."
        return out
    f1 = float(f[0])
    out["differenz"] = None if f1 == 0 else float(abs(f[1] - f[0]) / abs(f1))

    def gleich():
        return float(np.max(np.abs(np.diff(f)))) <= GLEICH_TOL * max(skala, 1e-300)

    if skala == 0.0 or gleich():                    # alle Stufen gleich: exakt (Zugstab, lineare Felder)
        out.update(einstufung=KONVERGIERT, extrapoliert=f1, gci=0.0, band=(float(f.min()), float(f.max())))
        out["text"] = f"Alle Stufen gleich (Spanne {100 * (f.max() - f.min()) / max(skala, 1e-300):.3f} %) – kein Netzeinfluss."
        return out

    if n == 2:
        e21 = float(f[1] - f[0])
        out["einstufung"] = ZWEI_STUFEN
        txt = (f"Zwei Stufen: {f[0]:.5g} (fein) gegen {f[1]:.5g} (grob), Änderung {-100 * e21 / f1:+.2f} % beim Verfeinern "
               "– ohne dritte Stufe keine Ordnung, keine Extrapolation.")
        if p_annahme:
            p = float(p_annahme)
            ext = f1 + (f1 - f[1]) / (r[0] ** p - 1.0)
            gci = FS_ZWEI_STUFEN * abs((f[1] - f1) / f1) / (r[0] ** p - 1.0) if f1 else None
            out.update(p=p, extrapoliert=float(ext), gci=None if gci is None else float(gci),
                       band=None if gci is None else (f1 * (1 - gci), f1 * (1 + gci)))
            txt += f" Mit angenommener Ordnung p = {p:g}: Extrapolation {ext:.5g}, GCI {100 * (gci or 0):.1f} %."
        out["text"] = txt
        return out

    e21, e32 = float(f[1] - f[0]), float(f[2] - f[1])        # grob − fein (1 = feinste Stufe)
    if e21 * e32 <= 0.0:                                     # Vorzeichenwechsel: Gitterlage dominiert
        out.update(einstufung=NICHT_MONOTON, band=(float(f.min()), float(f.max())))
        out["text"] = (f"Nicht monoton: {f[2]:.5g} → {f[1]:.5g} → {f[0]:.5g} (grob → fein). Die Gitterlage bestimmt den Wert "
                       "stärker als die Feinheit; keine Extrapolation, nur die Spanne.")
        return out
    q = abs(e21 / e32)                                       # Konvergenzquotient: < 1 = Änderungen werden kleiner
    waechst = f[0] > f[1] > f[2]                             # feiner → größer
    if q >= 1.0:
        if singulaer_moeglich and singulaer_hinweis and waechst:
            out.update(einstufung=SINGULARITAET, band=(float(f.min()), float("inf")))
            out["text"] = (f"Singularität: der Wert wächst mit jeder Verfeinerung ({f[2]:.5g} → {f[1]:.5g} → {f[0]:.5g}, "
                           f"Änderungen {100 * abs(e32) / f[1]:.1f} % und {100 * abs(e21) / f[0]:.1f} %) und das Maximum liegt "
                           "laut Hinweisen an einer scharfen Kante bzw. am Lagerrand. Kein Festigkeitswert, keine Extrapolation.")
        else:
            out.update(einstufung=NICHT_KONVERGIERT, band=(float(f.min()), float(f.max())))
            zusatz = (" Der Kerbradius ist in den Stufen grob aufgelöst (unter 8 Voxel): sie liegen vor dem asymptotischen Bereich, "
                      "eine Extrapolation wäre irreführend – Submodell um die Kerbe."
                      if radius_grob and waechst else
                      " Ohne Hinweis aus der Geometrie, aber das Verhalten spricht für eine Singularität."
                      if singulaer_moeglich and waechst else "")
            out["text"] = (f"Nicht konvergiert: die Änderungen werden nicht kleiner ({100 * abs(e32) / abs(f[1]):.1f} % → "
                           f"{100 * abs(e21) / abs(f1):.1f} %); keine Extrapolation." + zusatz)
        return out
    p = _ordnung(e21, e32, r[0], r[1])
    if not math.isfinite(p) or p < P_MIN:
        out.update(einstufung=LANGSAM, p=None if not math.isfinite(p) else float(p), band=(float(f.min()), float(f.max())))
        out["text"] = (f"Monoton, aber langsam: Ordnung p = {p:.2f} (< {P_MIN}) – eine Extrapolation wäre nicht belastbar; "
                       f"Spanne {f.min():.5g} … {f.max():.5g}." if math.isfinite(p) else
                       "Monoton, aber die Ordnung ist nicht bestimmbar – keine Extrapolation.")
        return out
    p_eff = min(p, P_MAX)
    ext = f1 + (f1 - float(f[1])) / (r[0] ** p_eff - 1.0)
    gci = FS_DREI_STUFEN * abs((f[1] - f1) / f1) / (r[0] ** p_eff - 1.0) if f1 else float("inf")
    out.update(p=float(p), extrapoliert=float(ext), gci=float(gci), band=(f1 * (1 - gci), f1 * (1 + gci)))
    gut = gci <= gci_tol
    out["einstufung"] = KONVERGIERT if gut else LANGSAM
    out["text"] = (f"{'Konvergiert' if gut else 'Monoton, aber langsam'}: p = {p:.2f}" + (" (auf 4 begrenzt)" if p > P_MAX else "")
                   + f", Extrapolation {ext:.5g} ({100 * (ext - f1) / f1:+.2f} % gegen die feinste Stufe), "
                   f"GCI {100 * gci:.2f} % → Band {out['band'][0]:.5g} … {out['band'][1]:.5g}"
                   + ("" if gut else f" (Ziel ≤ {100 * gci_tol:g} %)") + ".")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Ergebnisobjekte
# ---------------------------------------------------------------------------------------------------------------------
class Konvergenzstudie:
    """Ergebnis von `studie`: Stufen (grob → fein), Auswertung je Größe, Empfehlung. `to_dict()` ist JSON-tauglich
    (für den Auswertungsbaum bzw. das Projekt)."""

    def __init__(self):
        self.stufen = []              # je Stufe: aufloesung, voxel, kante_mm, dauer_s, konvergiert, hinweise (Arten)
        self.groessen = []            # je Größe: name, art, werte, orte, + Auswertung (auswerten_reihe)
        self.empfehlung = None
        self.abgebrochen = False
        self.dauer_s = 0.0
        self.uebersprungen = []       # Stufen, die nicht in den Speicher passten (aufloesung, voxel, grund)
        self.frueh_beendet = []       # Auflösungen, die nicht gerechnet wurden, weil sich nichts mehr änderte

    def schlechteste(self):
        """Schlechteste Einstufung der auswertbaren Größen (nicht vorhandene, z. B. Lagerkräfte ohne festes Lager, zählen nicht)."""
        e = [g["einstufung"] for g in self.groessen if g["einstufung"] != NICHT_AUSWERTBAR]
        return max(e, key=lambda k: _RANG[k], default=NICHT_AUSWERTBAR)

    def to_dict(self):
        def j(x):
            if isinstance(x, dict):
                return {k: j(v) for k, v in x.items()}
            if isinstance(x, (list, tuple)):
                return [j(v) for v in x]
            if isinstance(x, (np.floating, np.integer)):
                return x.item()
            if isinstance(x, float) and not math.isfinite(x):
                return None
            return x
        return j({"stufen": self.stufen, "groessen": self.groessen, "empfehlung": self.empfehlung,
                  "abgebrochen": self.abgebrochen, "dauer_s": self.dauer_s,
                  "uebersprungen": self.uebersprungen, "frueh_beendet": self.frueh_beendet})

    def text(self):
        z = [f"Konvergenzstudie: {len(self.stufen)} Stufen" + (" (abgebrochen)" if self.abgebrochen else "")]
        for i, s in enumerate(self.stufen):
            z.append(f"  Stufe {i + 1}: Auflösung {s['aufloesung']}, {_z(s['voxel'])} Voxel, Kante {s['kante_mm']:.4g} mm, "
                     f"{s['dauer_s']:.1f} s")
        if self.frueh_beendet:
            z.append("  Früh beendet: keine Änderung mehr (unter 0,5 %), Auflösung " + ", ".join(str(r) for r in self.frueh_beendet)
                     + " nicht gerechnet")
        for u in self.uebersprungen:
            z.append(f"  Stufe mit Auflösung {u['aufloesung']} übersprungen: {u['grund']}")
        for g in self.groessen:
            z.append(f"- {g['name']}: {', '.join(f'{v:.5g}' for v in g['werte'])} → {EINSTUFUNG_TEXT[g['einstufung']]}")
            z.append(f"    {g['text']}")
        if self.empfehlung:
            z.append("Empfehlung: " + self.empfehlung["text"])
        return "\n".join(z)


# ---------------------------------------------------------------------------------------------------------------------
# Studie
# ---------------------------------------------------------------------------------------------------------------------
def _speicher_freigeben(projekt):
    """Ergebnis und Netz der Vorstufe verwerfen und den Warp-Speicherpool an die GPU zurückgeben. Sonst rechnet die
    Modellprüfung die nächste Stufe gegen zu wenig „freien“ Speicher (Pool und Netz der Vorstufe) und lehnt sie ab.
    Gemessen (Q4, Doku 45 „Speicher je Stufe“): vor H3 800 hielt der Prozess 2,9 GB statt 1,2 GB – Ergebnisfläche, verformte CAD-Fläche,
    Verschiebungen und Voxelnetz der Stufe 566; die Stufe wurde übersprungen."""
    import gc
    w = projekt._w
    # wie das Neu-Voxelisieren (on_voxelize): Ergebnis samt Anzeige-Netzen (solid_result_mesh, warped_cad, …) verwerfen
    w._invalidate_results("Konvergenzstudie: nächste Stufe")
    for act in w.actors.pop("voxel", []):             # Voxelnetz der Vorstufe; loese() erzeugt das neue
        w.plotter.remove_actor(act)
    w.computed_results = None
    w.load_case_results = {}
    w._shared_mapper = None                           # Feld-Mapper des alten Netzes hält Arrays auf der GPU
    for k in ("_cad_result_cache", "result_surface", "_result_surface_prep"):
        if hasattr(w, k):
            setattr(w, k, None)
    gc.collect()
    try:
        import warp as wp
        wp.synchronize()
        wp.set_mempool_release_threshold("cuda:0", 0)
        wp.synchronize()
    except Exception:                                  # noqa: BLE001 – ohne CUDA/Pool-Zugriff bleibt nur die Prüfung
        pass


def _nichts_mehr(groessen):
    """Alle auswertbaren Größen ändern sich zwischen den beiden gerechneten Stufen höchstens um GLEICH_TOL."""
    n = 0
    for g in groessen:
        f = np.asarray(g["werte"], dtype=float)
        if not np.all(np.isfinite(f)):
            continue
        n += 1
        if abs(f[1] - f[0]) > GLEICH_TOL * max(float(np.max(np.abs(f))), 1e-300):
            return False
    return n > 0


def stufen_aufloesungen(aufloesung, stufen=3, faktor=1.5):
    """Auflösungen grob → fein; die feinste ist `aufloesung` (die Einstellung des Nutzers), die gröberen sind
    aufloesung / faktor^k. Zu kleine Auflösungen (< 8) werden verworfen."""
    if stufen not in (2, 3):
        raise ValueError("stufen muss 2 oder 3 sein")
    if faktor < 1.2:
        raise ValueError("faktor muss mindestens 1,2 sein (Roache: Verhältnis ≥ 1,3 empfohlen)")
    res = [max(int(round(aufloesung / faktor ** k)), 1) for k in range(stufen)][::-1]
    if res[0] < 8:
        raise ValueError(f"gröbste Stufe hätte nur {res[0]} Voxel entlang der längsten Kante – Auflösung oder faktor ändern")
    return res


def _stufe_passt(v):
    """(passt, Grund) einer Stufe: GPU-Speicher und Arbeitsspeicher gegen die Modellprüfung (src/preflight.py lehnt darüber ab)."""
    gb = lambda b: f"{b / 2**30:.1f}".replace(".", ",")                                    # noqa: E731
    if v["gpu_frei"] is not None and v["gpu_bedarf"] > v["gpu_frei"]:
        return False, f"GPU-Speicher: ~{gb(v['gpu_bedarf'])} GB nötig, frei {gb(v['gpu_frei'])} GB"
    if v.get("ram_frei") is not None and v["ram_bedarf"] > v["ram_frei"]:
        return False, f"Arbeitsspeicher: ~{gb(v['ram_bedarf'])} GB nötig, frei {gb(v['ram_frei'])} GB"
    return True, ""


def plan(projekt, stufen=3, faktor=1.5, aufloesung=None, aufloesungen=None):
    """Voranschlag vor dem Start (für den Dialog in C2): je Stufe Auflösung, Voxelzahl, GPU-Bedarf, Arbeitsspeicher, Dauer,
    `passt` und `grund` (die Modellprüfung lehnt eine Stufe ab, die nicht in GPU- oder Arbeitsspeicher passt); dazu `dauer_s`
    (Summe), `passt` (feinste Stufe passt), `knapp` (GPU über 85 %, dort warnt die Modellprüfung), `uebersprungen`
    (Stufen, die nicht passen) und `meldung`. aufloesungen: eigene Stufen grob → fein statt `stufen`/`faktor`."""
    if aufloesungen:
        res = sorted({int(r) for r in aufloesungen})
        if len(res) not in (2, 3):
            raise ValueError("2 oder 3 verschiedene Auflösungen angeben")
    else:
        res = stufen_aufloesungen(projekt.aufloesung if aufloesung is None else aufloesung, stufen, faktor)
    vor = [projekt.vorschau(r) for r in res]
    for v in vor:
        v["passt"], v["grund"] = _stufe_passt(v)
    fein = vor[-1]
    passt = fein["passt"]
    knapp = bool(passt and fein["gpu_frei"] is not None and fein["gpu_bedarf"] > GPU_ANTEIL_OK * fein["gpu_frei"])
    meldung = ""
    if knapp:
        meldung = "Die feinste Stufe passt knapp (über 85 % des freien GPU-Speichers); die Modellprüfung warnt dort."
    if not passt:
        meldung = f"Die feinste Stufe (Auflösung {fein['aufloesung']}) passt nicht: {fein['grund']}."
    uebersprungen = [{"aufloesung": v["aufloesung"], "voxel": v["voxel"], "grund": v["grund"]} for v in vor if not v["passt"]]
    return {"stufen": vor, "dauer_s": float(sum(v["dauer_s"] for v in vor)), "passt": bool(passt), "knapp": knapp,
            "uebersprungen": uebersprungen, "meldung": meldung}


def _wert(g, e, w):
    """Wert einer Größe aus dem Ergebnis e: (Wert, Ort oder None)."""
    art = g["art"]
    if art == "max":
        v, ort = e.maximum(g["feld"])
        return float(v), [float(c) for c in ort]
    if art == "punkt":
        return float(e.werte_an([g["ort"]], g["feld"])[0]), None
    if art == "umax":
        return float(e.zusammenfassung()["max_verschiebung_mm"] or float("nan")), None
    if art == "reaktion":
        recs = (e.daten.get("support_reactions") or [])
        if not recs:
            return float("nan"), None
        return float(sum(np.linalg.norm(np.asarray(r["force"], dtype=float)) for r in recs)), None
    raise ValueError(f"unbekannte Größe: {g}")


def _hinweis_arten(e):
    """Arten und Stufen der Hinweise zum Ergebnis (nur kind/level; Singularitäts-Entscheidung)."""
    try:
        return [(h["kind"], h["level"]) for h in e.hinweise()]
    except Exception:                                  # noqa: BLE001 – Hinweise sind Zusatz, die Studie läuft auch ohne
        return []


def studie(projekt, stufen=3, faktor=1.5, groessen=None, aufloesung=None, abbruch=None, melde=None, pruefen=True,
           p_annahme=None, gci_tol=GCI_TOL, aufloesungen=None, ueberspringen=False, frueh_ende=False):
    """Dieselbe Aufgabe mit 2–3 Auflösungen rechnen und auswerten (Doku 45).

    stufen: 2 oder 3; faktor: Verhältnis der Auflösungen benachbarter Stufen (≥ 1,3 empfohlen); aufloesung: feinste Stufe
    (Standard: die eingestellte); groessen: Liste aus maximum(), punkt(), max_verschiebung(), reaktionen() (Standard: Maximum
    σ_vM, größte Verschiebung, Lagerkräfte). abbruch: Funktion ohne Argument, True = abbrechen (Abbruch-Flag, K1; wirkt auch
    mitten in einer Rechnung); dann StudieAbgebrochen mit der Teilstudie. melde(text): Fortschrittsmeldungen.
    pruefen: vorher prüfen, ob die feinste Stufe in den GPU- und Arbeitsspeicher passt (sonst RuntimeError mit der Zahl).
    aufloesungen: eigene Stufen grob → fein statt stufen/faktor. ueberspringen: Stufen, die nicht in den Speicher passen,
    mit Hinweis auslassen (`Konvergenzstudie.uebersprungen`, `.text()`) statt die Studie abzulehnen; es müssen mindestens
    zwei Stufen übrig bleiben. frueh_ende: nach der zweiten Stufe aufhören, wenn sich alle auswertbaren Größen gegenüber der
    ersten um höchstens 0,5 % (GLEICH_TOL) unterscheiden – die feinere Stufe brächte nichts (`Konvergenzstudie.frueh_beendet`
    nennt die nicht gerechneten Auflösungen; das Fenster steht dann auf der letzten gerechneten Stufe).
    Das Fenster steht nach der Studie auf der feinsten Stufe (Auflösung und Ergebnis wie vor der Studie, falls `aufloesung`
    nicht angegeben wurde)."""
    from src.fem_api import Abgebrochen
    melde = melde or (lambda t: None)
    groessen = list(groessen) if groessen else standard_groessen()
    res0 = projekt.aufloesung if aufloesung is None else int(aufloesung)
    vor = plan(projekt, stufen, faktor, res0, aufloesungen)
    uebersprungen = vor["uebersprungen"]
    if ueberspringen and uebersprungen:
        vor["stufen"] = [v for v in vor["stufen"] if v["passt"]]
        if len(vor["stufen"]) < 2:
            raise RuntimeError("Konvergenzstudie nicht gestartet: weniger als zwei Stufen passen in den Speicher ("
                               + "; ".join(f"Auflösung {u['aufloesung']}: {u['grund']}" for u in uebersprungen) + ").")
        for u in uebersprungen:
            melde(f"Stufe mit Auflösung {u['aufloesung']} übersprungen: {u['grund']}")
    elif pruefen and not vor["passt"]:
        raise RuntimeError("Konvergenzstudie nicht gestartet: " + vor["meldung"])
    S = Konvergenzstudie()
    S.uebersprungen = list(uebersprungen) if ueberspringen else []
    S.groessen = [{**g, "werte": [], "orte": []} for g in groessen]
    t0 = time.time()
    hinw = []                                        # Hinweisarten je Stufe
    pitches = []
    letztes = None
    for i, r in enumerate(vor["stufen"]):
        melde(f"Stufe {i + 1} von {len(vor['stufen'])}: Auflösung {r['aufloesung']} (ca. {_z(r['voxel'])} Voxel)")
        t1 = time.time()
        e = letztes = None                           # Ergebnis der Vorstufe hält Felder und Voxelnetz (Werte stehen in S)
        _speicher_freigeben(projekt)                                          # Speicher der Vorstufe (neues Netz)
        ok, grund = _stufe_passt(projekt.vorschau(r["aufloesung"]))            # freier Speicher kann seit dem Start gesunken sein
        if not ok:
            if not ueberspringen:
                raise RuntimeError(f"Konvergenzstudie: Stufe mit Auflösung {r['aufloesung']} passt nicht mehr in den Speicher ({grund}).")
            melde(f"Stufe mit Auflösung {r['aufloesung']} übersprungen: {grund}")
            S.uebersprungen.append({"aufloesung": r["aufloesung"], "voxel": r["voxel"], "grund": grund})
            continue
        try:
            e = projekt.loese(aufloesung=r["aufloesung"], streng=False, abbruch=abbruch)
        except Abgebrochen:
            S.abgebrochen = True
            break
        z = e.zusammenfassung()
        S.stufen.append({"aufloesung": r["aufloesung"], "voxel": z["voxel"], "kante_mm": float(projekt._w.pitch),
                         "dauer_s": time.time() - t1, "konvergiert": z["konvergiert"], "iterationen": z["iterationen"]})
        pitches.append(float(projekt._w.pitch))
        ha = _hinweis_arten(e)
        hinw.append(ha)
        S.stufen[-1]["hinweise"] = sorted({k for k, _ in ha})
        for gs in S.groessen:
            v, ort = _wert(gs, e, projekt)
            gs["werte"].append(v)
            gs["orte"].append(ort)
        letztes = e
        if abbruch is not None and abbruch():
            S.abgebrochen = True
            break
        if frueh_ende and len(S.stufen) == 2 and i + 1 < len(vor["stufen"]) and _nichts_mehr(S.groessen):
            S.frueh_beendet = [v["aufloesung"] for v in vor["stufen"][i + 1:]]
            melde(f"Keine Änderung mehr zwischen den ersten beiden Stufen – Auflösung {S.frueh_beendet[-1]} wird nicht gerechnet")
            break
    S.dauer_s = time.time() - t0
    if not S.abgebrochen and len(S.stufen) < 2 and S.uebersprungen:
        raise RuntimeError("Konvergenzstudie: weniger als zwei Stufen passen in den Speicher ("
                           + "; ".join(f"Auflösung {u['aufloesung']}: {u['grund']}" for u in S.uebersprungen) + ").")
    if S.abgebrochen or len(S.stufen) < 2:
        S.abgebrochen = True
        err = StudieAbgebrochen("Konvergenzstudie abgebrochen")
        err.studie = S
        raise err
    nicht_konv = [i for i, s in enumerate(S.stufen) if not s["konvergiert"]]
    # Singularität: das feinste Ergebnis meldet das Maximum an einer scharfen Kante / am Lagerrand
    rg = any(k == "radius_grob" for ha in hinw for k, _ in ha)
    sing = any(k == "maximum_singular" or (k in SINGULAER_ARTEN and lv == "warnung") for k, lv in hinw[-1])
    for g in S.groessen:
        spannung = g["art"] == "max" and str(g.get("feld", "")).startswith("Spannung")
        a = auswerten_reihe(pitches, g["werte"], singulaer_hinweis=sing, singulaer_moeglich=spannung,
                            p_annahme=p_annahme, gci_tol=gci_tol, radius_grob=rg)
        g.update(a)
        g["h"] = list(pitches)
        if g["art"] == "max" and all(o is not None for o in g["orte"]):
            o = np.asarray(g["orte"], dtype=float)
            g["ort_wanderung_mm"] = float(np.max(np.linalg.norm(np.diff(o, axis=0), axis=1))) if len(o) > 1 else 0.0
        if nicht_konv:
            g["text"] += f" Achtung: Stufe {', '.join(str(i + 1) for i in nicht_konv)} hat der Löser nicht konvergiert."
    S.empfehlung = empfehlung(projekt, S, letztes, gci_tol)
    return S


# ---------------------------------------------------------------------------------------------------------------------
# Empfehlung
# ---------------------------------------------------------------------------------------------------------------------
def empfehlung(projekt, S, ergebnis=None, gci_tol=GCI_TOL):
    """Empfehlung zur Studie (Daten für die Oberfläche, C2). dict: art ("keine", "aufloesung", "submodell",
    "singularitaet"), text, und je nach Art aufloesung, voxel, gpu_bedarf, gpu_frei, dauer_s, passt bzw. kasten (Modellsystem,
    [xmin, xmax, ymin, ymax, zmin, zmax]) und submodell_aufloesung (Voxel entlang der längsten Kastenkante).
    Muss unmittelbar nach der feinsten Stufe laufen (der Submodell-Vorschlag liest deren Hinweise)."""
    schlecht = S.schlechteste()
    fein = S.stufen[-1]
    if schlecht == NICHT_AUSWERTBAR:
        return {"art": "keine", "text": "Keine Größe auswertbar (Werte fehlen) – Messpunkte prüfen."}
    if schlecht in (KONVERGIERT,):
        worst = max((g.get("gci") or 0.0) for g in S.groessen)
        return {"art": "keine", "text": f"Auflösung ausreichend: alle Größen konvergiert, Unsicherheit (GCI) höchstens "
                                         f"{100 * worst:.1f} %."}
    sing = [g for g in S.groessen if g["einstufung"] == SINGULARITAET]
    if sing and all(_RANG[g["einstufung"]] <= _RANG[SINGULARITAET] for g in S.groessen):
        g = sing[0]
        return {"art": "singularitaet",
                "text": ("Keine Verfeinerung hilft: " + g["name"] + " wächst an einer Singularität (scharfe Kante bzw. Lagerrand). "
                         "Kante ausrunden (realer Radius) oder die Spannung in einigen Voxeln Abstand auswerten; "
                         "die übrigen Größen sind davon unabhängig.")}
    # Aufgabe nicht erledigt: Wie fein müsste es sein?
    res1 = fein["aufloesung"]
    erforderlich = []
    for g in S.groessen:
        if g["einstufung"] in (LANGSAM, KONVERGIERT) and g.get("p") and g.get("gci") and g["gci"] > gci_tol:
            erforderlich.append(res1 * (g["gci"] / gci_tol) ** (1.0 / min(g["p"], P_MAX)))
        elif g["einstufung"] in (NICHT_MONOTON, ZWEI_STUFEN, LANGSAM, NICHT_KONVERGIERT):
            erforderlich.append(res1 * 1.5)
    res_neu = int(math.ceil(max(erforderlich + [res1 * 1.25])))
    res_neu = int(min(res_neu, projekt._w.res_spinbox.maximum()))
    vor = projekt.vorschau(res_neu)
    passt = vor["gpu_frei"] is None or vor["gpu_bedarf"] <= GPU_ANTEIL_OK * vor["gpu_frei"]
    radius_grob = False
    kasten = sub_res = None
    try:
        kasten, sub_res = projekt._w._submodel_proposal()
        radius_grob = any(w.get("kind") == "radius_grob" for w in (getattr(projekt._w, "result_warnings", None) or []))
    except Exception:                                  # noqa: BLE001 – ohne Vorschlag bleibt nur die Auflösung
        kasten = sub_res = None
    spannungen = [g for g in S.groessen if g["art"] == "max" and g["einstufung"] != KONVERGIERT]
    if kasten is not None and spannungen and (radius_grob or not passt):
        grund = ("der Kerbradius ist grob aufgelöst" if radius_grob else
                 f"die Auflösung {res_neu} ({_z(vor['voxel'])} Voxel) passt nicht in den GPU-Speicher")
        return {"art": "submodell", "kasten": [float(x) for x in kasten], "submodell_aufloesung": int(sub_res),
                "aufloesung": res_neu, "voxel": vor["voxel"], "gpu_bedarf": vor["gpu_bedarf"], "gpu_frei": vor["gpu_frei"],
                "dauer_s": vor["dauer_s"], "passt": bool(passt),
                "text": f"Submodell hier: {grund}; das Submodell rechnet nur einen Kasten fein "
                        f"({sub_res} Voxel entlang der längsten Kastenkante)."}
    return {"art": "aufloesung", "aufloesung": res_neu, "voxel": vor["voxel"], "gpu_bedarf": vor["gpu_bedarf"],
            "gpu_frei": vor["gpu_frei"], "dauer_s": vor["dauer_s"], "passt": bool(passt),
            "text": (f"Auflösung auf {res_neu} erhöhen (ca. {_z(vor['voxel'])} Voxel, Kante {vor['kante_mm']:.3g} mm, "
                     f"~{vor['gpu_bedarf'] / 2**30:.1f} GB GPU, ca. {vor['dauer_s']:.0f} s)")
                    + ("" if passt else " – passt nicht sicher in den GPU-Speicher")}
