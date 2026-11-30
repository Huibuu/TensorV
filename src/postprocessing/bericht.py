"""Rechenbericht als PDF (Paket D2, Doku 49): Systembeschreibung, Randbedingungen, Ergebnisse, Nachweis, Verlässlichkeit,
Formelanhang. Ohne Bezug auf `main.py`; das Fenster wird nur in `sammle` und `bilder` angefasst.

    daten = sammle(fenster)                      # Zahlen und Texte in internen Einheiten (mm, N, MPa, Nmm)
    bild = bilder(fenster, ordner)               # Name -> PNG-Pfad (Ansicht danach unverändert)
    schreibe_pdf(html(daten, bild, einbetten=False, ...), bild, pfad)

`html` rechnet erst beim Schreiben in das gewählte Einheitensystem um (`units.py`) und nennt die Einheit in jedem
Tabellenkopf. Gleicher Text in PDF und HTML (Formeln: Unicode mit <sub>/<sup>).
"""
import base64
import html as _html
import math
import os
import re
import subprocess
import time

import numpy as np

from src import units as UN

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

VM = "Spannung Von-Mises (MPa)"
S1 = "Hauptspannung S1 (MPa)"
VERSCHIEBUNG = "Verschiebung (mm)"
from src.postprocessing import nahaufnahmen as NA   # noqa: E402  BF4: Sicherheit und Kontaktdruck
from src.postprocessing.festigkeit_felder import SAFETY_NAME, UTIL_NAME, ampel, farbkarte, farbbereich, farbgrenzen_farben, grenz_beschriftung   # noqa: E402,F401


class BerichtFehler(RuntimeError):
    """Der Bericht kann nicht erstellt werden (kein oder veraltetes Ergebnis); die Meldung steht im Klartext."""


# ----------------------------------------------------------------------------------------------- Kräftebilanz
KEINE_LAST_N = 0.05              # unter dieser Kraft zeigt die Anzeige „0,0 N“: keine mechanische Last (EA1)


def kraeftebilanz(res):
    """Kräftebilanz der Lagerreaktionen (F1): Summe der Lagerkräfte, aufgebrachte Last und Abweichung
    ‖F_auf + ΣF_R‖ / ‖F_auf‖ in %. Gemeinsame Rechnung für Auswertungsbaum und Bericht."""
    recs = (res or {}).get("support_reactions") or []
    f_sum = np.zeros(3)
    for r in recs:
        f_sum += np.asarray(r["force"], dtype=np.float64)
    applied = np.asarray((res or {}).get("applied_load", np.zeros(3)), dtype=np.float64)
    # R11 (OP1): Rapid gibt die Kraft der Wegvorgaben getrennt aus (weg_kraft) – sie gehört zu den aufgebrachten Kräften
    if (res or {}).get("weg_kraft") is not None:
        applied = applied + np.asarray(res["weg_kraft"], dtype=np.float64).reshape(3)
    na = float(np.linalg.norm(applied))
    dev = float(np.linalg.norm(applied + f_sum))
    nr = float(np.linalg.norm(f_sum))
    # EA1 (N75/N93): Last und Reaktion beide so klein, dass die Anzeige „0,0 N“ zeigt (reine Wärmerechnung, Kontakt am Ende
    # frei) → keine Prozentzahl aus 0/0, sondern „keine mechanische Last“ (eine Funktion für Fenster, Bericht, Exact und Rapid)
    keine_last = max(na, nr) < KEINE_LAST_N
    pct = 100.0 * dev / na if (na > 1e-9 and not keine_last) else float("nan")
    out = {"summe": f_sum, "aufgebracht": applied, "na": na, "nr": nr, "abweichung_pct": pct, "keine_last": keine_last}
    # EX2 (N172): Momentenbilanz um den Ursprung (Nmm) – aufgebrachtes Moment (Rapid: Σ x × f der Lastknoten, Exact:
    # Drehmomente + Schwerpunkt × Kraft) gegen Σ (M_Lager + c × F_Lager); Anzeige nur bei Drehmoment-Lasten (momentenbilanz_text)
    if (res or {}).get("applied_moment") is not None:
        ma = np.asarray(res["applied_moment"], dtype=np.float64).reshape(3)
        mr = np.zeros(3)
        for r in recs:
            F = np.asarray(r["force"], dtype=np.float64)
            c = np.asarray(r.get("center", r.get("bezug", np.zeros(3))), dtype=np.float64)
            mr += np.asarray(r.get("moment", np.zeros(3)), dtype=np.float64) + np.cross(c, F)
        nma, nmr = float(np.linalg.norm(ma)), float(np.linalg.norm(mr))
        out.update(ma=nma, mr=nmr, m_abweichung_pct=(100.0 * float(np.linalg.norm(ma + mr)) / nma
                                                     if nma > 1e-6 else float("nan")))
    return out


def hat_drehmoment(bcs):
    """EX2 (N172): gibt es eine aktive Drehmoment-Last? Dann zeigt die Kräftebilanz auch die Momente."""
    from src.bc_arten import Art
    from src.fenster.hilfen import _art_oder_none
    for b in bcs or []:
        try:
            if b.get("active", True) and _art_oder_none(b.get("type"), b.get("subtype"), b.get("art")) == Art.MOMENT:
                return True
        except Exception:                                    # noqa: BLE001
            continue
    return False


def momentenbilanz_text(bil, ue):
    """EX2 (N172): „Kräfte: 0,0 / 0,0 N · Momente: 10,0 / 10,0 Nm (Abweichung 0,4 %)“ – gleiche Zeile in Rapid, Exact und
    Bericht; None ohne Momentenbilanz. ue(Wert, Größe, Format) wie im Ergebnisbaum (Einheiten)."""
    if "ma" not in bil:
        return None
    pf = "–" if not np.isfinite(bil["abweichung_pct"]) else f"{bil['abweichung_pct']:.2f} %".replace(".", ",")
    pm = "–" if not np.isfinite(bil["m_abweichung_pct"]) else f"{bil['m_abweichung_pct']:.2f} %".replace(".", ",")
    def mom(x):                                      # Momente in Nm (wie die Eingabe „Drehmoment Vektor (Nm)“)
        if UN.einheit("Mn") == "Nmm":
            return f"{UN.anzeige(x, 'Mn') / 1000.0:.2f} Nm"
        return ue(x, "Mn", ".2f")
    return (f"Kräfte: aufgebracht {ue(bil['na'], 'F', '.1f')} / Reaktion {ue(bil['nr'], 'F', '.1f')}"
            + ("" if bil["keine_last"] else f" (Abweichung {pf})")
            + f" · Momente um den Koordinatenursprung: aufgebracht {mom(bil['ma'])} / Reaktion {mom(bil['mr'])} (Abweichung {pm})")      # UB3 (N192): Bezugspunkt genannt


# ----------------------------------------------------------------------------------------------- Sammeln
def _git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=_ROOT, capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:                                    # noqa: BLE001 – ausgeliefertes Programm ohne Git
        return ""


def programmversion():
    """UB2 (N148): Programmversion aus `src/version.py` (eine Quelle für Seite 1 und Abschnitt 5.5), bei vorhandenem Git mit
    dem Commit; nie „nicht ermittelbar“."""
    from src.version import PROGRAMM_VERSION
    commit = _git("rev-parse", "--short", "HEAD")
    return f"{PROGRAMM_VERSION} (Commit {commit})" if commit else str(PROGRAMM_VERSION)


_VOLLE_SUITE_MIN = 2000          # Messgrößen; kleinere Läufe (Einzelfälle, Gruppen) gelten nicht als Gesamtstand


def _validierungsstand():
    """Stand der letzten VOLLEN Validierungssuite aus validation/history.jsonl (BR1/R1): Datum, Programmversion,
    Fälle, Messgrößen – ohne Branch/Commit/„lokal geändert“. Fehlt eine volle Suite → verfuegbar False."""
    import json
    pfad = os.path.join(_ROOT, "validation", "history.jsonl")
    letzte = None
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                try:
                    r = json.loads(z)
                except ValueError:
                    continue
                if int(r.get("n_all") or 0) >= _VOLLE_SUITE_MIN:
                    letzte = r
    except OSError:
        return {"verfuegbar": False}
    if letzte is None:
        return {"verfuegbar": False}
    d = str(letzte.get("stamp", ""))[:10]
    datum = f"{d[8:10]}.{d[5:7]}.{d[0:4]}" if len(d) == 10 else d
    version = str(letzte.get("branch", "")).lstrip("v")
    return {"verfuegbar": True, "datum": datum, "version": version, "faelle": len(letzte.get("cases") or {}),
            "n_ok": int(letzte.get("n_ok") or 0), "n_all": int(letzte["n_all"])}


def _praez(fenster):
    """Modus Exact mit Tet10-Ergebnis: die Berichtsdaten kommen aus diesem Ergebnis, nicht aus den Voxelfeldern (UA3)."""
    f = getattr(fenster, "_praezise_anzeige_aktiv", None)
    return bool(f and f())


def _vox(fenster):
    if _praez(fenster):
        return None                                                # die (verborgenen) Voxeldaten gehören zum Rapid-Ergebnis
    return fenster.actors["voxel"][0].mapper.GetInput() if fenster.actors.get("voxel") else None


def _h_netz(fenster):
    """Kennlänge des Netzes für Ausschnitte und Abstände: Voxelkante, im Modus Exact die mittlere Elementkante."""
    if _praez(fenster):
        from src.postprocessing import praezise_auswertung as PA
        return PA.mittlere_kante(fenster.praezise_ergebnis.netz)
    return float(fenster.pitch or 0.0)


def _netz_praezise(fenster, R):
    """Netzangaben des Tet10-Netzes für den Abschnitt „Netz“ (Gegenstück zu Auflösung/Voxelkante/Voxelzahl)."""
    from src.postprocessing import praezise_auswertung as PA
    pe = fenster.praezise_ergebnis
    d = PA.bericht_daten(pe, fenster._praezise_lf)["netz"]
    return {"praezise": True, "elemente": d["elemente"], "knoten": d["knoten"], "fhg": d["fhg"], "art": d["art"],
            "guete": d.get("guete") or {}, "h": PA.mittlere_kante(pe.netz), "h_max": d.get("h_max"), "aufloesung": None, "voxel": 0,
            "randzellen": False, "rahmen": R.tolist(), "rahmen_aus": bool(np.allclose(R, np.eye(3), atol=1e-12)),
            "rahmen_winkel": _winkel(R)}


def _res_praezise(fenster):
    """Größen des angezeigten Exact-Lastfalls/-Schritts in der Form, die `sammle` aus `computed_results` liest."""
    from src.postprocessing import praezise_auswertung as PA
    pe = fenster.praezise_ergebnis
    pf = fenster._praezise_felder()
    lf = pe.lastfall(fenster._praezise_lf)
    kv = lf.konvergenz or {}
    res = {"support_reactions": pf.get("support_reactions") or [], "bolt_forces": pf.get("bolt_forces") or [],
           "converged": True, "iterations": int(kv.get("iterationen") or 0), "relative_residual": None,
           "schritte": list(lf.schritte), "nodal_stress_vm": pf.get("nodal_stress_vm"), "temperature": {},
           "waermebilanz": pf.get("waermebilanz"), "nur_waerme": bool(pf.get("nur_waerme"))}
    last, art = PA.aufgebrachte_last(pe, fenster._praezise_lf, fenster._praezise_schritt)
    if last is not None:
        res["applied_load"], res["applied_load_art"] = last, art
    mom = PA.aufgebrachtes_moment(pe, fenster._praezise_lf, fenster._praezise_schritt)
    if mom is not None:                                            # EX2 (N172): Momentenbilanz wie im Ergebnisbaum
        res["applied_moment"] = mom
    summ = []
    for i, z in enumerate(pf.get("contact_summary") or []):
        if z and z.get("normal_force") is not None and math.isfinite(z["normal_force"]):
            # EX4 (N179): Anzeigewert der Normalkraft und resultierende Kontaktkraft wie in der Ergebnisliste (vorher „–“)
            fn = z.get("normal_anzeige")
            summ.append({"index": i, "type": z.get("art"),
                         "normal_force": fn if fn is not None and math.isfinite(fn) else z["normal_force"],
                         "kraft_resultierende": z.get("kraft_resultierende"),
                         "friction_force": z.get("friction_force"), "max_pressure": z.get("max_pressure")})
    res["contact"] = {"summary": summ}
    return res


def _verformt(base, pd, f):
    """Lage = unverformt + f · Verschiebung (Verschiebungsvektor des Netzes, im Rahmen); None, wenn nicht berechenbar."""
    if f is None or "Verschiebung" not in pd:
        return None
    u = np.asarray(pd["Verschiebung"], dtype=np.float64)
    if u.ndim != 2 or u.shape[0] != len(base):
        return None
    return np.asarray(base, dtype=np.float64) + float(f) * u


def _flaeche(fenster, feld):
    """Ergebnisfläche, auf der `feld` vorliegt (angezeigte CAD-Ergebnisfläche, sonst Voxelknoten):
    (Punkte in der Berichtslage, unverformte Punkte im Rahmen, point_data, Bauteil je Punkt oder None); fehlt das Feld → None.
    Während der Bildererstellung (`fenster._bericht_faktor` gesetzt) liegen die Punkte in der mit diesem Faktor überhöht verformten Lage,
    sonst wie im Fenster."""
    vox = _vox(fenster)
    f = getattr(fenster, "_bericht_faktor", None)
    surf = getattr(fenster, "result_surface", None)
    if surf is not None and feld in surf.point_data:
        disp = np.asarray(surf.points)
        base = disp
        cache = getattr(fenster, "_cad_result_cache", None)
        if cache is not None and cache.get("surf") is surf:
            base = np.asarray(cache["base"])                    # unverformte Lage
        elif _praez(fenster) and (getattr(fenster, "_praezise_cache", None) or {}).get("surf") is surf:
            base = np.asarray(fenster._praezise_cache["base_surf"])
        pd = surf.point_data
        d2 = _verformt(base, pd, f)
        part = np.asarray(pd["_part"]) if "_part" in pd else None
        return (d2 if d2 is not None else disp), base, pd, part
    if vox is not None and feld in vox.point_data:
        pts = np.asarray(vox.points)
        part = None
        if len(fenster.cad_parts) > 1:
            from src.geometry.voxelizer import node_parts
            part = np.asarray(node_parts(vox))
        d2 = _verformt(pts, vox.point_data, f)
        return (d2 if d2 is not None else pts), pts, vox.point_data, part
    return None


def _extrem(fenster, name, kleinster=False):
    """Größter (kleinster) Wert von `name` auf der angezeigten Ergebnisfläche (sonst Voxelknoten): (Wert, Ort im Modellsystem
    unverformt, Bauteilindex oder None, Knoten im Rahmen). Wie `fem_api.Ergebnis.maximum`."""
    F = _flaeche(fenster, name)
    if F is None:
        return None
    _disp, base, pd, part = F
    v = np.asarray(pd[name], dtype=np.float64)
    R = np.asarray(fenster._grid_R(), dtype=float)
    if not len(v) or not np.isfinite(v).any():
        return None
    i = int(np.nanargmin(v) if kleinster else np.nanargmax(v))
    p_rahmen = np.asarray(base[i], dtype=np.float64)
    return float(v[i]), [float(c) for c in p_rahmen @ R], (int(part[i]) if part is not None else None), p_rahmen


def _kanten(surf):
    """Kanten (m, 2) des Dreiecksnetzes (jede Dreieckskante, Knotenindizes)."""
    tri = np.asarray(surf.faces).reshape(-1, 4)[:, 1:] if surf.is_all_triangles else np.asarray(surf.triangulate().faces).reshape(-1, 4)[:, 1:]
    return np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])


def _glaetten(w, kanten, durchgaenge=2):
    """Mittelung über die Nachbarknoten (Netzgraph): Einzelknoten-Spitzen, die in der Anzeige kaum sichtbar sind, verschwinden,
    echte Gebiete bleiben. Nicht endliche Werte zählen als 0 und bleiben danach -inf."""
    from scipy import sparse
    n = len(w)
    ok = np.isfinite(w)
    x = np.where(ok, w, 0.0)
    a = sparse.coo_matrix((np.ones(len(kanten)), (kanten[:, 0], kanten[:, 1])), shape=(n, n)).tocsr()
    a = ((a + a.T) > 0).astype(np.float64)
    grad = np.asarray(a.sum(axis=1)).ravel()
    for _ in range(durchgaenge):
        x = (x + a @ x) / (1.0 + grad)
    return np.where(ok, x, -np.inf)


def _gipfel(surf, w, mask_ab, kanten=None):
    """Gipfel des Feldes `w` auf dem Dreiecksnetz `surf` mit Prominenz (0-dimensionale Persistenz): absteigend nach Wert
    werden die Knoten eingefügt; trifft ein Knoten zwei Gebiete, stirbt das niedrigere Gipfelgebiet mit Prominenz
    = Gipfelwert − Wert dieses Sattelknotens. Rückgabe: [(Gipfelwert, Knoten, Prominenz)], Prominenz des höchsten = inf.
    Nur Knoten mit Wert ≥ mask_ab werden betrachtet."""
    from scipy import sparse
    n = len(w)
    if kanten is None:
        kanten = _kanten(surf)
    aktiv = w >= mask_ab
    order = np.argsort(-w)[: int(aktiv.sum())]
    rang = np.full(n, n, dtype=np.int64)
    rang[order] = np.arange(len(order))
    kanten = kanten[aktiv[kanten[:, 0]] & aktiv[kanten[:, 1]]]
    g = sparse.coo_matrix((np.ones(len(kanten), dtype=np.int8), (kanten[:, 0], kanten[:, 1])), shape=(n, n)).tocsr()
    indptr, indices = g.indptr, g.indices
    parent = np.arange(n)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    tote = []
    for i in order:
        wurzeln = {find(j) for j in indices[indptr[i]:indptr[i + 1]] if rang[j] < rang[i]}
        if not wurzeln:
            continue                                                       # neues Gipfelgebiet: Wurzel ist der Knoten selbst
        wurzeln = sorted(wurzeln, key=lambda r: -w[r])
        haupt = wurzeln[0]
        parent[i] = haupt
        for r in wurzeln[1:]:
            tote.append((float(w[r]), int(r), float(w[r] - w[i])))
            parent[r] = haupt
    lebend = [int(i) for i in order if parent[i] == i]
    return sorted(tote + [(float(w[r]), r, float("inf")) for r in lebend], reverse=True)


def _modus(feld, v):
    """Was an `feld` „schlimm“ ist: "max" (größter Wert, z. B. Von-Mises), "min" (kleinster Wert: Sicherheit), "abs" (größter
    Betrag: Größen mit nennenswerten negativen Werten wie Druckspannungen, Dehnungen, Verschiebungskomponenten)."""
    if feld == SAFETY_NAME:
        return "min"
    if feld == NA.KONTAKTDRUCK:                                  # BF4: höchster Druck, auch wenn an der Fuge Zug vorkommt
        return "max"
    ok = np.asarray(v)[np.isfinite(v)]
    if not len(ok):
        return "max"
    return "abs" if float(ok.min()) < -0.2 * max(float(ok.max()), 1e-30) else "max"


def _hotspots(fenster, n=4, anteil=0.4, prominenz=0.25, abstand=0.8, feld=None):
    """Die kritischen Stellen der Ergebnisfläche – ihre Zahl richtet sich nach dem Ergebnis (0 bis `n`): Gipfel des Feldes
    (Auslastung, ohne Festigkeitskennwert Von-Mises), die mindestens `anteil` des Maximums erreichen und sich durch ein Tal
    von höheren Gipfeln abheben (Prominenz ≥ `prominenz` · eigener Gipfelwert, mindestens 10 % des Maximums); je Stelle höchstens `abstand` · Ausschnittsbreite von den
    übrigen entfernt, damit sich die Rahmen nicht überdecken. Ein gleichmäßig hoch beanspruchtes Gebiet ergibt eine Stelle.
    Je Stelle: Nr., Wert, Auslastung, σ_vM, σ1, Ort (Modellsystem, unverformt), angezeigter Punkt `p`, Normale, Bauteil."""
    if feld is None:
        feld = VM if _flaeche(fenster, VM) is not None else UTIL_NAME      # Anwenderwunsch: nach Von-Mises, Auslastung als zweite Angabe
    F = _flaeche(fenster, feld)
    if F is None:
        return []
    disp, base, pd, part = F
    v = np.asarray(pd[feld], dtype=np.float64)
    modus = _modus(feld, v)
    if feld == SAFETY_NAME and UTIL_NAME in pd:
        # Sicherheit R/σ ist nichtlinear in σ: Gipfel von „10 − S“ hätten gestauchte Täler und Prominenzen, überlastete Stellen
        # (S < 1) würden verschluckt. Die Stellen der Sicherheit sind daher die Gipfel der Auslastung (linear in σ, dieselben
        # Orte wie bei Von-Mises); angezeigt wird weiter die Sicherheit.
        schlimm = np.asarray(pd[UTIL_NAME], dtype=np.float64)
    else:
        schlimm = {"max": v, "abs": np.abs(v), "min": (np.nanmax(v) - v) if np.isfinite(v).any() else v}[modus]
    w = np.where(np.isfinite(v) & np.isfinite(schlimm), schlimm, -np.inf)
    if not len(w) or not np.isfinite(w).any() or float(w.max()) <= 0.0:
        return []
    diag = float(np.linalg.norm(np.ptp(disp, axis=0)))
    ausschnitt = max(0.16 * diag, 14.0 * _h_netz(fenster))     # Breite des Ausschnitts der Nahaufnahme
    surf = getattr(fenster, "result_surface", None)
    h0 = _h_netz(fenster)
    if surf is not None and feld in surf.point_data and surf.n_cells:        # dieselbe Fläche wie in _flaeche
        kanten = _kanten(surf)
        wg = _glaetten(w, kanten)                                            # Gipfel des geglätteten Feldes (keine Einzelknoten-Spitzen)
        vmax = float(wg.max())
        gip = [(x, i) for x, i, pr in _gipfel(surf, wg, 0.1 * vmax, kanten) if pr >= max(prominenz * x, 0.1 * vmax)]
    else:                                                                # Voxelknoten ohne Netz: Gipfel = lokale Spitzen nach Abstand
        vmax = float(w.max())
        gip = [(float(w[i]), int(i)) for i in np.argsort(-w)[:20000] if w[i] >= 0.6 * vmax]
    sel = []
    for x, i in gip:
        if x < anteil * vmax:
            break
        if all(np.linalg.norm(disp[i] - disp[j]) >= abstand * ausschnitt for j in sel):
            sel.append(int(i))
            if len(sel) >= n:
                break
    for k, i in enumerate(sel):                                              # Rohwert: größter Wert in der unmittelbaren Umgebung des Gipfels
        nah = np.flatnonzero(np.linalg.norm(disp - disp[i], axis=1) < 2.0 * max(h0, 1e-9))
        if len(nah):
            sel[k] = int(nah[np.argmax(w[nah])])
    R = np.asarray(fenster._grid_R(), dtype=float)
    h = _h_netz(fenster)
    namen = fenster._part_names() if fenster.cad_parts else ["Modell"]
    tri = schwerp = None
    if surf is not None and feld in surf.point_data and surf.n_cells and sel:
        tri = np.asarray(surf.faces).reshape(-1, 4)[:, 1:] if surf.is_all_triangles else \
            np.asarray(surf.triangulate().faces).reshape(-1, 4)[:, 1:]
        schwerp = disp[tri].mean(axis=1)
    out = []
    for k, i in enumerate(sel):
        p = np.asarray(disp[i], dtype=np.float64)
        r = max(3.0 * h, 0.03 * diag)
        normale = None
        if tri is not None:                                     # Flächennormale nach außen: Dreiecke um die Stelle, Umlaufsinn des CAD-Netzes
            nahe = np.flatnonzero(np.linalg.norm(schwerp - p, axis=1) < r)
            if feld == NA.KONTAKTDRUCK and part is not None:    # am Kontakt liegen beide Flächen aufeinander: nur das Bauteil
                nahe = nahe[np.all(part[tri[nahe]] == part[i], axis=1)]
            if len(nahe):
                t = disp[tri[nahe]]
                nn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]).sum(axis=0)       # nach Fläche gewichtet
                if np.linalg.norm(nn) > 1e-12:
                    normale = [float(x) for x in nn / np.linalg.norm(nn)]
        if normale is None:                                     # Ersatz: Ebene durch die Umgebungspunkte (Seite unbestimmt)
            nb = disp[np.linalg.norm(disp - p, axis=1) < r]
            if len(nb) >= 12:
                c = nb - nb.mean(axis=0)
                normale = [float(x) for x in np.linalg.eigh(c.T @ c)[1][:, 0]]
        g = lambda name: float(pd[name][i]) if name in pd else None               # noqa: E731
        pi = int(part[i]) if part is not None else None
        out.append({"nr": k + 1, "ausschnitt": ausschnitt, "feld": feld, "modus": modus, "wert": float(v[i]), "util": g(UTIL_NAME), "vm": g(VM), "s1": g(S1),
                    "ort": [float(c) for c in np.asarray(base[i], dtype=np.float64) @ R], "p": [float(c) for c in p],
                    "normale": normale, "teil": pi, "bauteil": (namen[pi] if pi is not None and pi < len(namen) else (namen[0] if len(namen) == 1 else None))})
    return out


def _unsicherheit(fenster, res, p_rahmen):
    """Spannungsunsicherheit (MPa, %) am nächstgelegenen Voxelknoten (Exact: Netzknoten) des Maximums; None, wenn nicht vorhanden."""
    if _praez(fenster):
        F = _flaeche(fenster, "Spannungsunsicherheit (MPa)")
        if F is None:
            return None
        _d, base, pd, _p = F
        from scipy.spatial import cKDTree
        j = int(cKDTree(np.asarray(base)).query(p_rahmen)[1])
        rel = pd["Spannungsunsicherheit (%)"][j] if "Spannungsunsicherheit (%)" in pd else None
        return {"abs": float(pd["Spannungsunsicherheit (MPa)"][j]), "rel": None if rel is None else float(rel)}
    vox = _vox(fenster)
    err, rel = res.get("nodal_stress_err"), res.get("nodal_stress_err_rel")
    if vox is None or err is None or len(err) != vox.n_points:
        return None
    from scipy.spatial import cKDTree
    j = int(cKDTree(np.asarray(vox.points)).query(p_rahmen)[1])
    return {"abs": float(err[j]), "rel": float(rel[j]) if rel is not None and len(rel) == len(err) else None}


def _werkstoffname(m):
    """Name aus der Werkstoffbibliothek, wenn alle Kennwerte übereinstimmen; sonst „benutzerdefiniert“."""
    try:
        from src.materials import bibliothek
        for kat in bibliothek().values():
            for n, w in kat.items():
                if all(abs(float(w.get(k) or 0.0) - float(m.get(k) or 0.0)) <= 1e-9 * max(1.0, abs(float(w.get(k) or 0.0)))
                       for k in ("E", "nu", "rho", "Re", "Rm")) and bool(w.get("sprod")) == bool(m.get("sprod")):
                    return n
    except Exception:                                            # noqa: BLE001
        pass
    return "benutzerdefiniert"


def _lastfall_nr(fenster):
    """Nummer des angezeigten Lastfalls (None, wenn es nur einen gibt)."""
    if _praez(fenster):
        return int(fenster._praezise_lf) if len(fenster.praezise_ergebnis.lastfaelle) > 1 else None
    res = fenster.computed_results
    faelle = getattr(fenster, "load_case_results", None) or {}
    if len(faelle) < 2:
        return None
    for k, r in faelle.items():
        if r is res:
            return int(k)
    return None


def _wirksame_keys(fenster):
    """Schlüssel der Randbedingungen, die im angezeigten Lastfall wirken (None = alle, nur ein Lastfall)."""
    k = _lastfall_nr(fenster)
    if k is None:
        return None
    try:
        return {b.get("key") for b in fenster._bcs_for_load_case(k)}
    except Exception:                                            # noqa: BLE001
        return None


def _lastfall(fenster):
    if _praez(fenster):
        k = _lastfall_nr(fenster)
        return None if k is None else str(fenster._load_case_title(k))
    res = fenster.computed_results
    faelle = getattr(fenster, "load_case_results", None) or {}
    for k, r in faelle.items():
        if r is res:
            try:
                return str(fenster._load_case_title(k))
            except Exception:                                    # noqa: BLE001
                return f"Lastfall {k}"
    return None


T_NAME, Q_NAME = "Temperatur (°C)", "Wärmestromdichte (W/m²)"
WAERME_ART_TEXT = {"temp_flaeche": "Temperatur auf Fläche", "konvektion": "Konvektion", "waermestrom": "Heizleistung",
                   "waermestromdichte": "Wärmestromdichte", "strahlung": "Strahlung an die Umgebung",
                   "temp_bauteil": "Bauteil auf Temperatur gehalten"}                    # WB1 (N71)


def _nur_waerme(fenster):
    """TM4: Das angezeigte Ergebnis ist eine reine Temperaturrechnung (keine Lager und Lasten, keine Mechanik)."""
    try:
        if _praez(fenster):
            return bool(fenster._praezise_felder().get("nur_waerme"))
        return bool((getattr(fenster, "computed_results", None) or {}).get("nur_waerme"))
    except Exception:                                            # noqa: BLE001 – nur Darstellung
        return False


def _hat_temperatur(fenster):
    """TM4: Das angezeigte Ergebnis enthält die Temperatur aus einer Wärmerechnung (beide Modi)."""
    return _flaeche(fenster, T_NAME) is not None


def _waerme_daten(fenster, res, namen):
    """TM4: Berichtsdaten des Abschnitts „Temperatur“ (beide Modi) oder None, wenn das Ergebnis keine Temperatur enthält:
    Bezugstemperatur, kleinste/größte Temperatur und größte Wärmestromdichte mit Ort, Wärmebilanz (Zeilen, Summen, Fugen)."""
    if not _hat_temperatur(fenster):
        return None

    def ort(e):
        if e is None:
            return None
        wert, o, pi, _p = e
        return {"wert": wert, "ort": o, "bauteil": (namen[pi] if pi is not None and pi < len(namen)
                                                    else (namen[0] if len(namen) == 1 else None))}
    try:
        bezug = float(fenster._bezugstemperatur())
    except Exception:                                            # noqa: BLE001 – nur Anzeige
        bezug = None
    bil = res.get("waermebilanz") or None
    if bil and bil.get("grenzen"):                               # TM6: Ort der Werkstoffgrenze ins Modellsystem (Rapid: Rahmen · R)
        R = np.asarray(fenster._grid_R(), dtype=float)
        bil = dict(bil, grenzen=[dict(g, ort=[float(c) for c in (np.asarray(g["ort"], float) @ R if g.get("rahmen") else g["ort"])],
                                      rahmen=False) for g in bil["grenzen"]])
    try:                                                         # TM6: Wärmequellen im Bauteil (W)
        quellen = [(namen[int(p)] if 0 <= int(p) < len(namen) else f"Bauteil {int(p) + 1}", 1e-3 * float(v))
                   for p, v in sorted((getattr(fenster, "part_quelle", None) or {}).items()) if float(v) != 0.0]
    except Exception:                                            # noqa: BLE001 – nur Anzeige
        quellen = []
    return {"quellen": quellen, "bezug": bezug, "t_max": ort(_extrem(fenster, T_NAME)), "t_min": ort(_extrem(fenster, T_NAME, kleinster=True)),
            "q_max": ort(_extrem(fenster, Q_NAME)), "bilanz": bil,
            "nur_waerme": bool(res.get("nur_waerme")), "info": res.get("waerme_info") or {}}


def sammle(fenster, groessen=None):
    """Alle Berichtsdaten aus dem Fenster in internen Einheiten (mm, N, MPa, Nmm; Lastwerte der Momente in Nm wie im
    Projekt). Kein oder veraltetes Ergebnis → `BerichtFehler` mit Meldung (kein Bericht)."""
    praez = _praez(fenster)                                      # UA3: gleicher Bericht, Daten aus dem Tet10-Ergebnis
    # MS2: Vergleichstabelle der Materialstudie – zuerst (schaltet die Lastfälle kurz um und stellt den angezeigten zurück)
    ms_zeilen = None
    veraltet = getattr(fenster, "_praezise_stale", False) if praez else getattr(fenster, "_results_stale", False)
    try:
        if (not veraltet and hasattr(fenster, "materialstudie_zeilen") and fenster._lastfall_hat_eigene_werkstoffe()
                and fenster.load_case_combo.count() > 1):
            ms_zeilen = fenster.materialstudie_zeilen()
    except Exception as e:                                       # noqa: BLE001 – der übrige Bericht entsteht trotzdem
        print(f"Materialstudie für den Bericht nicht ermittelt: {e}")
    if praez:
        if getattr(fenster, "_praezise_stale", False):
            raise BerichtFehler("Das Ergebnis der Exact-Rechnung ist veraltet (Modell, Werkstoff, Randbedingung oder Kontakt "
                                "wurden nach der Rechnung geändert). Bitte neu rechnen – ein veraltetes Ergebnis wird nicht berichtet.")
        res = _res_praezise(fenster)
        fenster._praezise_daten_anzeige()                        # Ergebnisfläche mit allen Feldern (auch ohne vorherige Anzeige)
        fenster._praezise_festigkeit_baum()                      # Nachweis des angezeigten Schritts
        vox = None
    else:
        res = getattr(fenster, "computed_results", None)
        if not res:
            raise BerichtFehler("Es liegt kein Ergebnis vor – erst rechnen, dann den Bericht erstellen.")
        if getattr(fenster, "_results_stale", False):
            raise BerichtFehler("Das Ergebnis ist veraltet (Modell, Werkstoff, Randbedingung oder Kontakt wurden nach der "
                                "Rechnung geändert). Bitte neu rechnen – ein veraltetes Ergebnis wird nicht berichtet.")
        vox = _vox(fenster)
        if vox is None:
            raise BerichtFehler("Das Voxelnetz zum Ergebnis fehlt.")
        if VM not in vox.point_data or not hasattr(fenster, "_safety_summary"):
            fenster.update_results_visualization()               # Felder und Festigkeitsauswertung wie in der Anzeige

    from src.materials import festigkeit
    namen = fenster._part_names() if fenster.cad_parts else ["Modell"]
    bauteile = []
    for i in range(max(len(fenster.cad_parts), 1)):
        m = dict(fenster._ergebnis_werkstoff(i))                  # MS2: Werkstoff des berichteten Lastfalls
        kennwert, sprod, kname = festigkeit(m)
        bauteile.append({"name": namen[i] if i < len(namen) else f"Bauteil {i + 1}", "werkstoff": _werkstoffname(m),
                         "E": m.get("E"), "nu": m.get("nu"), "rho": m.get("rho"), "alpha": m.get("alpha"),
                         "festigkeit": kennwert, "kennwert": kname, "sprod": bool(sprod)})

    proj = fenster.project_file or fenster.cad_path or ""
    R = np.asarray(fenster._grid_R(), dtype=float)
    daten = {
        "projekt": os.path.splitext(os.path.basename(proj))[0] or "Projekt",
        "modelldatei": os.path.basename(fenster.cad_path or ""),
        "zeit": time.strftime("%d.%m.%Y %H:%M"),
        "version": programmversion(),
        "lastfall": _lastfall(fenster),
        "lastfall_nr": _lastfall_nr(fenster),
        "lastfaelle": len(getattr(fenster, "load_case_results", None) or {}) or 1,
        "bauteile": bauteile,
        "materialstudie": ms_zeilen,                              # MS2
        "netz": ({"aufloesung": int(fenster.res_spinbox.value()), "h": float(fenster.pitch or 0.0), "voxel": int(vox.n_cells),
                  "randzellen": bool(fenster.cut_cell_checkbox.isChecked()),
                  "rahmen": R.tolist(), "rahmen_aus": bool(np.allclose(R, np.eye(3), atol=1e-12)),
                  "rahmen_winkel": _winkel(R)} if not praez else _netz_praezise(fenster, R)),
        "kontakte": [{"a": int(c["part_a"]), "b": int(c["part_b"]), "typ": c.get("type"), "mu": c.get("mu")}
                     for c in fenster.contacts],
    }

    # --- Randbedingungen
    rb = []
    wirken = _wirksame_keys(fenster)
    for i, b in enumerate(fenster.bcs):
        if b.get("type") == "gravity":
            continue
        rb.append({"nr": len(rb) + 1, "key": b.get("key"), "typ": b.get("type"),
                   "art": getattr(b.get("art"), "value", b.get("art")), "subtype": b.get("subtype"), "value": b.get("value"),
                   "display": b.get("display"), "aktiv": bool(b.get("active", True)),
                   "flaechen": len(b.get("face_entries") or b.get("faces") or []), "part_idx": b.get("part_idx"),
                   "wirkt": wirken is None or b.get("key") in wirken,
                   "lastfall": ("alle" if b.get("type") == "support" else ("Tabelle" if b.get("load_cases") else str(b.get("load_case") or 1)))})
    daten["rb"] = rb
    if daten.get("lastfaelle", 1) > 1 or len(getattr(fenster, "load_case_results", None) or {}) > 1:
        nach = {r["key"]: r for r in rb}                          # BF4: Lasttabelle → Werte je Lastfall wie im Modellbaum
        for b in fenster.bcs:
            if b.get("load_cases") and b.get("key") in nach and hasattr(fenster, "_wert_text"):
                nach[b.get("key")]["text_lf"] = fenster._wert_text(b)
    try:
        g = [float(t.text().replace(",", ".")) for t in (fenster.grav_x, fenster.grav_y, fenster.grav_z)]
    except ValueError:
        g = None
    daten["schwerkraft"] = {"an": bool(fenster.gravity_checkbox.isChecked()), "g": g}
    daten["temperatur"] = {int(p): dict(t) for p, t in (res.get("temperature") or {}).items()}
    daten["waerme"] = _waerme_daten(fenster, res, namen)         # TM4: Abschnitt „Temperatur“ (Wärmerechnung, beide Modi)

    # --- Ergebnisse
    maxima = []
    namen_max = [(VERSCHIEBUNG, "u"), (VM, "vm")]
    if any(b["sprod"] for b in bauteile):
        namen_max.append((S1, "s1"))
    for name, kurz in namen_max:
        e = _extrem(fenster, name)
        if e is None:
            continue
        wert, ort, pi, p_rahmen = e
        maxima.append({"feld": name, "kurz": kurz, "wert": wert, "ort": ort,
                       "bauteil": (namen[pi] if pi is not None and pi < len(namen) else (namen[0] if len(namen) == 1 else None)),
                       "unsicherheit": _unsicherheit(fenster, res, p_rahmen) if kurz != "u" else None})
    daten["nur_waerme"] = _nur_waerme(fenster)
    if daten["nur_waerme"]:                                      # TM4: ohne Mechanik keine Maxima/Stellen/Nachweis (alles 0)
        maxima = []
    daten["maxima"] = maxima
    try:                                                         # BF4/N152: größter Knotenwert wie in der Ergebnisliste
        daten["vm_knoten"] = fenster._ergebnis_karte_daten()[0] if maxima else None
    except Exception:                                            # noqa: BLE001 – Zusatzangabe
        daten["vm_knoten"] = None
    daten["bild_zusatz"] = daten["lastfall"] if daten["lastfaelle"] > 1 and daten["lastfall"] else None      # BF4/N190
    daten["kritisch"] = [] if daten["nur_waerme"] else _hotspots(fenster)
    daten["kritisch_zusatz"] = {} if daten["nur_waerme"] or groessen else NA.stellen(fenster)       # BF4: Sicherheit, Kontaktdruck
    daten["groessen"] = None
    if groessen:                                                 # angepasster Bericht: Größen statt der Standardauswahl
        gl = []
        for feld in groessen:
            mx, mn = _extrem(fenster, feld), _extrem(fenster, feld, kleinster=True)
            if mx is None:
                continue
            gl.append({"feld": feld,
                       "max": {"wert": mx[0], "ort": mx[1], "bauteil": (namen[mx[2]] if mx[2] is not None and mx[2] < len(namen) else (namen[0] if len(namen) == 1 else None))},
                       "min": {"wert": mn[0], "ort": mn[1], "bauteil": (namen[mn[2]] if mn[2] is not None and mn[2] < len(namen) else (namen[0] if len(namen) == 1 else None))}})
        daten["groessen"] = gl
        daten["maxima"] = []
        daten["kritisch"] = []
    daten["lager"] = [{"subtype": r.get("subtype"), "key": r.get("key"),
                       "kraft": [float(c) for c in (r.get("force") if r.get("force") is not None else (0.0, 0.0, 0.0))],
                       "moment": [float(c) for c in (r.get("moment") if r.get("moment") is not None else (0.0, 0.0, 0.0))]}
                      for r in (res.get("support_reactions") or [])]                      # moment=None (z. B. Lager ohne Momente): 0
    bil = kraeftebilanz(res)
    daten["bilanz"] = {"aufgebracht": bil["na"], "reaktion": bil["nr"], "abweichung_pct": bil["abweichung_pct"],
                       "vorhanden": bool(daten["lager"]), "art": res.get("applied_load_art"),
                       "unbestimmt": bool(praez and "applied_load" not in res),
                       "keine_last": bool(bil["keine_last"] and not (praez and "applied_load" not in res))}
    if hat_drehmoment(getattr(fenster, "bcs", None)) and "applied_load" in res:      # EX2 (N172)
        from src.fenster.hilfen import ue
        daten["bilanz"]["momente_text"] = momentenbilanz_text(bil, ue)
    daten["schrauben"] = [float(f) for f in (res.get("bolt_forces") or [])]
    daten["kontaktkraefte"] = [{k: r.get(k) for k in ("index", "type", "slave", "master", "normal_force", "friction_force",
                                                        "max_pressure", "resultant_force", "kraft_resultierende")} for r in ((res.get("contact") or {}).get("summary") or [])]
    ri = getattr(fenster, "last_resources", None) or {}
    if praez:                                                    # CalculiX meldet Konvergenz je Inkrement; Rechenzeit der ccx-Läufe
        lfe = fenster.praezise_ergebnis.lastfall(fenster._praezise_lf)
        teil = any("Teilergebnis" in str(h) for h in fenster.praezise_ergebnis.hinweise)
        daten["rechnung"] = {"konvergiert": not teil, "iterationen": int(res["iterations"]), "residuum": None,
                             "dauer_s": (None if teil or not lfe.zeit_s else float(lfe.zeit_s)),     # RE1 (N120): Teilergebnis hat keine Rechenzeit
                             "schritte": max(1, len(lfe.schritte))}
        if teil:                                                 # RE1 (N120): Kontakt-/Lagerwerte nur aus vollständiger Rechnung, sonst 0-Werte
            daten["kontaktkraefte"] = []
            daten["lager"] = []
            daten["bilanz"]["vorhanden"] = False
            daten["bilanz"]["keine_last"] = False
            daten["bilanz"]["unbestimmt"] = True
            daten["teilergebnis"] = True                         # RW1: Bericht sagt es ausdrücklich
    else:
        daten["rechnung"] = {"konvergiert": bool(res.get("converged")), "iterationen": int(res.get("iterations") or 0),
                             "residuum": float(res.get("relative_residual") or 0.0), "dauer_s": ri.get("time"),
                             "schritte": len(res.get("schritte") or []) + 1 if res.get("schritte") else 1}
    daten["modus"] = "praezise" if praez else "schnell"

    # --- Nachweis, Hinweise, Prüfung
    daten["nachweis"] = [] if daten["nur_waerme"] else [dict(r) for r in getattr(fenster, "_safety_summary", [])]
    daten["hinweise"] = [{k: w.get(k) for k in ("kind", "level", "title", "text")} for w in (fenster.result_warnings or [])]
    try:
        from src.preflight import pruefe_modell
        daten["pruefung"] = [{k: p.get(k) for k in ("level", "title", "text")} for p in pruefe_modell(fenster)]
    except Exception as e:                                       # noqa: BLE001 – Prüfung darf den Bericht nicht verhindern
        daten["pruefung"] = None
        daten["pruefung_fehler"] = str(e)
    st = getattr(fenster, "_konvergenz_studie", None)
    daten["konvergenz"] = st.to_dict() if st is not None and hasattr(st, "to_dict") else None
    daten["validierung"] = _validierungsstand()
    pe = getattr(fenster, "praezise_ergebnis", None)             # PR8: Abschnitt „Exact-Rechnung“, wenn ein gültiges Ergebnis vorliegt
    daten["praezise"] = None
    if pe is not None and not getattr(fenster, "_praezise_stale", False):
        try:
            from src.postprocessing import praezise_auswertung as PA
            daten["praezise"] = PA.bericht_daten(pe, fenster._praezise_lf, vergleich=fenster.praezise_vergleich_berichtsdaten())
        except Exception as e:                                   # noqa: BLE001 – Zusatz darf den Bericht nicht verhindern
            daten["praezise_fehler"] = str(e)
    if praez and daten["praezise"]:                              # BF4/N186: eigener Werkstoffname statt „benutzerdefiniert“
        eigene = {w["bauteil"]: w["name"] for w in daten["praezise"]["werkstoffe"] if w.get("name")}
        for b in daten["bauteile"]:
            if b["werkstoff"] == "benutzerdefiniert" and eigene.get(b["name"]):
                b["werkstoff"] = eigene[b["name"]]
    return daten


def _winkel(R):
    try:
        from src.geometry import grid_frame as GF
        return float(GF.winkel_deg(R))
    except Exception:                                            # noqa: BLE001
        return None


# ----------------------------------------------------------------------------------------------- Bilder
def _spiegeln(pl):
    """Zeichenfenster `pl` mit dem Hauptfenster abgleichen: **nur CAD- und Randbedingungs-Objekte** werden – als eigene Kopien (Actor und
    Mapper mit denselben Daten, nicht gemeinsam genutzt) – übernommen; Sichtbarkeit, Lage und Eigenschaften kommen bei jedem Aufruf von den
    Originalen. Die Ergebnisse zeichnet der Bericht aus einem eigenen Netz (`_ergebnis_zeigen`): Die Ergebnis-Actors des Hauptfensters
    hängen an einer Pipeline (ActiveScalarsAlgorithm), die bei geänderter Ergebnisart oder Einheit leer wurde – im echten Programm
    fehlte dann das Modell in allen Ergebnisbildern (Nutzer) –, und ein Mapper in zwei Fenstern (OpenGL-Kontexten) verlor seine Geometrie."""
    import vtk
    fen = pl._fenster
    paare = pl._paare
    quellen = [a for k, acts in fen.actors.items() if isinstance(acts, (list, tuple)) and (k == "cad" or k.startswith("bc_"))
               for a in acts if a.GetMapper() is not None]
    ids = {id(a) for a in quellen}
    for key in [k for k in paare if k not in ids]:
        pl.renderer.RemoveViewProp(paare.pop(key)[1])
    for p in quellen:
        mp = p.GetMapper()
        if id(p) not in paare:
            k, m = vtk.vtkActor(), mp.NewInstance()
            k.SetMapper(m)
            pl.renderer.AddViewProp(k)
            paare[id(p)] = (p, k, m)
        _o, k, m = paare[id(p)]
        m.ShallowCopy(mp)
        if m.GetInput() is None and mp.GetInput() is not None:              # (vtkDataSetMapper kopiert die Daten nicht mit)
            m.SetInputData(mp.GetInput())
        k.ShallowCopy(p)
        k.SetMapper(m)


def _cmap(feld):
    """Farbkarte wie im Fenster."""
    return farbkarte(feld)


_SKALA_MARKEN = 5


def _skala_zahlen(pl, lo, hi, x=0.2, breite=0.6, y=0.103, schrift=34):
    """BF4/N158: Zahlen über der waagerechten Farbleiste selbst setzen – die Leiste kann nur „%g“ (Punkt, „1.06e+03“)."""
    from vtkmodules.vtkRenderingCore import vtkTextActor
    for i in range(_SKALA_MARKEN):
        t = i / (_SKALA_MARKEN - 1)
        a = vtkTextActor()
        a.SetInput(fmt_zahl(lo + t * (hi - lo), 3))
        p = a.GetTextProperty()
        p.SetFontSize(schrift)
        p.SetColor(0.0, 0.0, 0.0)
        p.SetFontFamilyToArial()
        p.SetJustificationToCentered()
        a.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        a.GetPositionCoordinate().SetValue(x + t * breite, y)
        pl.add_actor(a, name=f"skala_{i}", reset_camera=False, pickable=False)


def _ergebnis_weg(pl):
    for i in range(_SKALA_MARKEN):
        try:
            pl.remove_actor(f"skala_{i}")
        except Exception:                                          # noqa: BLE001
            pass
    for name in ("ergebnis", "ergebnis_rest"):
        try:
            pl.remove_actor(name)
        except Exception:                                          # noqa: BLE001
            pass
    try:
        pl.remove_scalar_bar(" ")
    except Exception:                                              # noqa: BLE001
        pass


def _ergebnis_zeigen(pl, fenster, feld, teil=None):
    """Ergebnisfläche mit `feld` farbig in das Zeichenfenster setzen: eigenes Netz in der Berichtslage (mit dem Verformungsfaktor
    `fenster._bericht_faktor` überhöht), Farbskala von Minimum bis Maximum des Feldes, Beschriftung in Anzeigeeinheiten. Rückgabe: False,
    wenn das Feld nicht vorliegt."""
    import pyvista as pv
    F = _flaeche(fenster, feld)
    if F is None:
        return False
    disp, _base, pd, part = F
    fk = UN.feld_faktor(feld)
    v = np.asarray(pd[feld], dtype=np.float64)
    surf = getattr(fenster, "result_surface", None)
    if surf is not None and feld in surf.point_data:
        mesh = pv.PolyData(np.array(disp, dtype=np.float64), np.array(surf.faces, copy=True))
        mesh.point_data[feld] = v * fk
    else:
        g = _vox(fenster).copy()
        g.points = np.array(disp, dtype=np.float64)
        mesh = g.extract_surface()
        mesh.point_data[feld] = np.asarray(mesh.point_data[feld], dtype=np.float64) * fk
    ok = v[np.isfinite(v)] * fk
    lo, hi = (float(ok.min()), float(ok.max())) if len(ok) else (0.0, 1.0)
    if hi <= lo:
        hi = lo + 1.0
    fest = farbbereich(feld)                                       # Festigkeitsfelder: feste Skala wie im Fenster (Rot = kritisch)
    grenzen = {}
    unten = oben = None
    if fest is not None:
        lo, hi = fest
        unten, oben = farbgrenzen_farben(feld)
        grenzen = {k: c for k, c in (("below_color", unten), ("above_color", oben)) if c}
    _ergebnis_weg(pl)
    if teil is not None and surf is not None and feld in surf.point_data:      # BF4: nur dieses Bauteil farbig
        mesh, rest = NA.trennen(mesh, part, teil)
        if rest is not None and rest.n_cells:
            pl.add_mesh(rest, color="lightgray", opacity=0.12, name="ergebnis_rest", show_scalar_bar=False, reset_camera=False)
    pl.add_mesh(mesh, scalars=feld, cmap=_cmap(feld), clim=[lo, hi], nan_color="lightgray", name="ergebnis", show_scalar_bar=True, **grenzen,
                scalar_bar_args=dict(title=" ", n_labels=0, vertical=False, position_x=0.2, position_y=0.03, width=0.6, height=0.07,
                                     label_font_size=22, title_font_size=8, color="black",
                                     **{k: v.replace(".", ",") for k, v in grenz_beschriftung(unten, oben, lo, hi).items()}),
                reset_camera=False)
    _skala_zahlen(pl, lo, hi)
    return True


def _netz_oberflaeche(fenster):
    """Oberflächennetz mit Elementkanten für das Netzbild (Exact: Tet10-Oberfläche unverformt; Rapid: Voxeloberfläche);
    None, wenn keines vorliegt."""
    if _praez(fenster):
        c = fenster._praezise_daten_anzeige()
        g = c["grid"].copy()
        g.points = np.array(c["base_grid"], dtype=np.float64)
        return g.extract_surface(nonlinear_subdivision=0)
    vox = _vox(fenster)
    if vox is None or vox.n_cells > 3_000_000:
        return None
    return vox.extract_surface()


def _feinster_ausschnitt(mesh, faktor=1.5):
    """Teilnetz um die feinste Stelle (UA3): Dreiecke der Oberfläche im Umkreis von etwa 12 kleinsten Kantenlängen um das kleinste
    Dreieck; None, wenn das Netz nahezu gleichmäßig ist (größte Dreiecksseite höchstens `faktor` · kleinste)."""
    from scipy.spatial import cKDTree
    m = mesh.compute_cell_sizes(length=False, area=True, volume=False)
    seite = np.sqrt(np.maximum(np.asarray(m.cell_data["Area"], dtype=np.float64), 1e-300))
    if not len(seite) or float(np.quantile(seite, 0.95)) <= faktor * float(np.quantile(seite, 0.02)):
        return None
    mitten = np.asarray(mesh.cell_centers().points)
    h0 = float(np.quantile(seite, 0.02))
    i0 = int(np.argmin(np.where(seite >= 0.5 * h0, seite, np.inf)))
    diag = float(np.linalg.norm(np.ptp(np.asarray(mesh.points), axis=0)))
    r = max(12.0 * h0, 0.06 * diag)
    idx = cKDTree(mitten).query_ball_point(mitten[i0], r)
    return mesh.extract_cells(idx).extract_surface() if len(idx) >= 12 else None


def _netz_zeigen(pl, fenster, fein=False):
    """Netz des Modells mit Kanten ins Zeichenfenster (Name „ergebnis“, wie die Ergebnisfläche); `fein`: nur der Ausschnitt um
    die feinste Stelle. Rückgabe False, wenn kein Netz (oder kein feinerer Bereich) vorliegt."""
    mesh = _netz_oberflaeche(fenster)
    if mesh is None:
        return False
    if fein:
        mesh = _feinster_ausschnitt(mesh)
        if mesh is None:
            return False
    farbe = "#cfd8dc"
    _ergebnis_weg(pl)
    pl.add_mesh(mesh, color=farbe, show_edges=True, edge_color="#37474f", line_width=1, name="ergebnis", reset_camera=False)
    return True


def _alle_actors(fenster):
    return [a for acts in fenster.actors.values() if isinstance(acts, (list, tuple)) for a in acts]


def _sicht_setzen(fenster, sichtbar, nur=None):
    """sichtbar: Schlüssel (oder Präfix mit '*' am Ende) → bool; nur die genannten Gruppen werden verändert.
    nur: Menge von Randbedingungsschlüsseln, die sichtbar sein dürfen (andere bleiben aus), None = alle."""
    inaktiv = {b.get("key") for b in fenster.bcs if not b.get("active", True)}
    for key, acts in fenster.actors.items():
        if not isinstance(acts, (list, tuple)):
            continue
        for muster, wert in sichtbar.items():
            if key == muster or (muster.endswith("*") and key.startswith(muster[:-1])):
                for a in acts:
                    a.SetVisibility(bool(wert) and key not in inaktiv and (nur is None or key in nur) if key.startswith("bc_") else bool(wert))


def _hervorheben(fenster, keys):
    """Randbedingungen mit diesen Schlüsseln gelb, alle anderen blass; `_clear_bc_highlight` stellt zurück."""
    fenster._clear_bc_highlight()
    gemerkt = []
    typ = {b.get("key"): b.get("type") for b in fenster.bcs}
    for key, acts in fenster.actors.items():
        if not key.startswith("bc_"):
            continue
        for ia, act in enumerate(acts):
            prop = act.GetProperty()
            gemerkt.append((act, prop.GetColor(), prop.GetEdgeColor(), prop.GetLineWidth(), prop.GetOpacity()))
            if key not in keys and ia > 0 and typ.get(key) in ("force", "displacement"):
                continue                                       # Lastpfeile (Richtung der Last) bleiben unverdünnt sichtbar
            if key in keys:
                prop.SetColor(*fenster.BC_HIGHLIGHT_COLOR)
                prop.SetEdgeColor(*fenster.BC_HIGHLIGHT_COLOR)
                prop.SetLineWidth(max(prop.GetLineWidth(), 6.0))
                prop.SetOpacity(1.0)
            else:
                prop.SetOpacity(min(prop.GetOpacity(), fenster.BC_DIM_OPACITY))
    fenster._bc_highlight = gemerkt


def _aktuelle_hervorhebung(fenster):
    """Schlüssel der Randbedingungen, die gerade gelb hervorgehoben sind (vor dem Bericht)."""
    out = []
    for key, acts in fenster.actors.items():
        if key.startswith("bc_") and acts and tuple(round(c, 3) for c in acts[0].GetProperty().GetColor()) == \
                tuple(round(c, 3) for c in fenster.BC_HIGHLIGHT_COLOR):
            out.append(key)
    return out


def _einpassen(pl, breite=0.93, hoehe=0.80, mitte_y=0.57, max_zoom=1.6, parallel=False):
    """Isometrische Kamera so einstellen, dass das sichtbare Modell das Bild füllt (auch lange, schlanke Modelle ohne Abschneiden):
    Zoom nach dem Umriss des Hüllquaders in Bildpunkten, Mitte etwas oberhalb der Bildmitte (unten die Farbskala)."""
    import vtk
    pl.view_isometric()
    pl.camera.parallel_projection = bool(parallel)             # UI2: Einstellung Perspektive/Parallelansicht des Fensters
    pl.reset_camera()
    cam = pl.camera
    cam.SetWindowCenter(0.0, 0.0)
    b = pl.bounds
    ecken = [(x, y, z) for x in (b[0], b[1]) for y in (b[2], b[3]) for z in (b[4], b[5])]
    breite_px, hoehe_px = float(pl.window_size[0]), float(pl.window_size[1])
    co = vtk.vtkCoordinate()
    co.SetCoordinateSystemToWorld()

    def umriss():
        pl.render()
        xy = []
        for e in ecken:
            co.SetValue(*e)
            xy.append(co.GetComputedDoubleDisplayValue(pl.renderer)[:2])
        xy = np.asarray(xy)
        return xy[:, 0].min(), xy[:, 0].max(), xy[:, 1].min(), xy[:, 1].max()

    x0, x1, y0, y1 = umriss()
    z = min(breite * breite_px / max(x1 - x0, 1.0), hoehe * hoehe_px / max(y1 - y0, 1.0), max_zoom)
    cam.zoom(z)
    x0, x1, y0, y1 = umriss()
    cam.SetWindowCenter(-(breite_px / 2 - (x0 + x1) / 2) / (breite_px / 2), -(mitte_y * hoehe_px - (y0 + y1) / 2) / (hoehe_px / 2))


def _lager_eintraege(fenster, feld):
    """LR1: Einträge für `_flaggen_setzen` – je gewähltem Lager ein Fenster (Name, Fx … Mz, Bezugspunkt) am Bezugspunkt in der
    Berichtslage (Lage vor der Verformung + Verschiebung des nächsten Punktes der Berichtsfläche). Ist im Ergebnis-Dropdown die Gruppe
    „Lagerreaktionen“ gewählt, gilt die dortige Wahl (ein Lager oder alle); sonst kommen alle Lager ins Bild (der Bericht hat ein
    Kapitel zu den Lagerreaktionen). Leer, wenn keine Lagerreaktion vorliegt."""
    if not hasattr(fenster, "_lager_ist_aktiv") or not hasattr(fenster, "_lager_recs_namen"):
        return []
    from src.fenster.lagerfenster import AUS, ALLE, lager_zeilen, bezug_text
    wahl = fenster._lager_auswahl()
    if wahl in (None, AUS):
        wahl = ALLE
    recs, namen = fenster._lager_recs_namen()
    F = _flaeche(fenster, feld)
    out = []
    for i, (r, (n, g)) in enumerate(zip(recs, namen)):
        k = fenster._lager_kennung(r, i)
        if not (wahl == ALLE or wahl == k) or k in fenster._lager_verborgen:
            continue
        c = r.get("bezug") if r.get("bezug") is not None else r.get("center")
        if c is None:
            continue
        c = np.asarray(c, dtype=float)
        p = c
        if F is not None and len(F[1]):
            j = int(np.argmin(np.sum((np.asarray(F[1], dtype=float) - c) ** 2, axis=1)))
            p = c + (np.asarray(F[0])[j] - np.asarray(F[1])[j])
        zeilen_ = [n] + [f"{g_} = {t}" for g_, t in lager_zeilen(r)] + [bezug_text(r, g)]
        text = chr(10).join(zeilen_)
        out.append((p, text, (0.08, 0.27, 0.63), (0, 0)))
    return out


def _flaggen_setzen(pl, eintraege, schrift=34):
    """Flaggen im Bildraum: je Eintrag (Weltpunkt, Text, Farbe, (sx, sy)) eine Marke am Punkt, ein Textfeld mit weißem Grund seitlich
    versetzt (sx, sy = ±1: rechts/links, oben/unten), eine Leitlinie vom Punkt zum Feld. Textfelder, die sich überdecken oder aus
    dem Bild ragen würden, werden verschoben. Die Objekte werden in `pl._flaggen_akteure` gemerkt (`_flaggen_weg`)."""
    import vtk
    pl.render()
    ren = pl.renderer
    breite_px, hoehe_px = float(pl.window_size[0]), float(pl.window_size[1])
    co = vtk.vtkCoordinate()
    co.SetCoordinateSystemToWorld()
    belegt = []
    if not hasattr(pl, "_flaggen_akteure"):
        pl._flaggen_akteure = []
    for i, (p, text, farbe, (sx, sy)) in enumerate(eintraege):
        co.SetValue(*[float(c) for c in p])
        x, y = co.GetComputedDoubleDisplayValue(ren)[:2]
        ta = vtk.vtkTextActor()
        ta.SetInput(text)
        tp = ta.GetTextProperty()
        tp.SetFontSize(int(schrift))
        tp.SetColor(0.0, 0.0, 0.0)
        tp.SetBackgroundColor(1.0, 1.0, 1.0)
        tp.SetBackgroundOpacity(0.92)
        tp.SetFrame(True)
        tp.SetFrameColor(*farbe)
        tp.SetFrameWidth(4)
        bb = [0.0] * 4
        ta.GetBoundingBox(ren, bb)
        w, h = bb[1] - bb[0] + 8.0, bb[3] - bb[2] + 8.0
        if sx == 0:                                                      # LR1: 0 = automatisch, zur Bildmitte hin (Fenster bleibt im Bild)
            sx = -1 if x > breite_px / 2 else 1
        if sy == 0:
            sy = -1 if y > hoehe_px / 2 else 1
        off = 0.04 * breite_px                                           # Abstand Punkt – Feld: die Leitlinie soll gut zu sehen sein
        x0 = x + off if sx > 0 else x - off - w
        y0 = y + off if sy > 0 else y - off - h
        x0 = min(max(x0, 6.0), breite_px - w - 6.0)
        y0 = min(max(y0, 6.0), hoehe_px - h - 6.0)
        for _ in range(12):                                             # Überdeckung mit bereits gesetzten Feldern vermeiden
            treffer = next((r for r in belegt if x0 < r[2] + 4 and x0 + w + 4 > r[0] and y0 < r[3] + 4 and y0 + h + 4 > r[1]), None)
            if treffer is None:
                break
            y0 = y0 + (h + 6.0) * (1 if sy > 0 else -1)
            y0 = min(max(y0, 6.0), hoehe_px - h - 6.0)
        belegt.append((x0, y0, x0 + w, y0 + h))
        ta.SetPosition(x0 + 4.0, y0 + 4.0)
        ren.AddViewProp(ta)
        ex = min(max(x, x0), x0 + w)                                     # Leitlinie zum nächsten Punkt des Feldes
        ey = min(max(y, y0), y0 + h)
        pts = vtk.vtkPoints()
        pts.InsertNextPoint(x, y, 0.0)
        pts.InsertNextPoint(ex, ey, 0.0)
        ids = vtk.vtkCellArray()
        ids.InsertNextCell(2)
        ids.InsertCellPoint(0)
        ids.InsertCellPoint(1)
        pd = vtk.vtkPolyData()
        pd.SetPoints(pts)
        pd.SetLines(ids)
        m = vtk.vtkPolyDataMapper2D()
        m.SetInputData(pd)
        halo = vtk.vtkActor2D()                                          # weißer Rand unter der Linie: auf jedem Untergrund sichtbar
        halo.SetMapper(m)
        halo.GetProperty().SetColor(1.0, 1.0, 1.0)
        halo.GetProperty().SetLineWidth(12.0)
        la = vtk.vtkActor2D()
        la.SetMapper(m)
        la.GetProperty().SetColor(*farbe)
        la.GetProperty().SetLineWidth(6.0)
        ren.AddViewProp(halo)
        ren.AddViewProp(la)
        pl._flaggen_akteure += [ta, halo, la]
        name = f"flagge_pkt_{id(ta)}"
        pl.add_points(np.asarray([[float(c) for c in p]]), color=farbe, point_size=16, render_points_as_spheres=True, name=name,
                      reset_camera=False, pickable=False)
        pl._flaggen_akteure.append(name)


def _flaggen(pl, fenster, feld):
    """Min/Max-Flaggen (größter und kleinster Wert von `feld` auf der angezeigten Fläche) in den Offscreen-Plotter setzen."""
    F = _flaeche(fenster, feld)
    if F is None:
        return
    disp, _base, pd, _part = F
    v = np.asarray(pd[feld], dtype=np.float64)
    if not len(v) or not np.isfinite(v).any():
        return
    art = UN.feld_art(feld)
    einheit = UN.feld_einheit(feld)
    einheit = "" if einheit in ("-", "") else " " + einheit
    gross = float(np.nanmax(np.abs(v)))

    def text(k, x):
        x = 0.0 if abs(x) < 1e-6 * gross else x                 # Rundungsrauschen (2e-10 mm) als 0
        return f"{k} {fmt_zahl(UN.anzeige(x, art) if art else x)}{einheit}"

    imax, imin = int(np.nanargmax(v)), int(np.nanargmin(v))
    _flaggen_setzen(pl, [(disp[imax], text("Max", v[imax]), (0.85, 0.1, 0.1), (1, 1)),
                         (disp[imin], text("Min", v[imin]), (0.1, 0.2, 0.85), (-1, -1))])


def _flaggen_weg(pl):
    """Alle mit `_flaggen_setzen` gesetzten Objekte und die Titelmarken entfernen."""
    for a in getattr(pl, "_flaggen_akteure", []):
        try:
            if isinstance(a, str):
                pl.remove_actor(a)
            else:
                pl.renderer.RemoveViewProp(a)
        except Exception:                                      # noqa: BLE001
            pass
    pl._flaggen_akteure = []


def _rahmen_zeichnen(pl, hot, breite_welt, aspekt):
    """Rahmen (Ausschnitt der Nahaufnahme) und Nummer je kritischer Stelle in die Übersicht zeichnen; Rückgabe: Rückbau-Funktion."""
    import vtk
    pl.render()
    ren, cam = pl.renderer, pl.camera
    hoehe = float(pl.window_size[1])
    pos = np.asarray(cam.position, dtype=np.float64)
    winkel = np.radians(cam.view_angle)
    akteure = []
    for hs in hot:
        p = np.asarray(hs["p"], dtype=np.float64)
        d = float(np.linalg.norm(p - pos))
        ppu = hoehe / (2.0 * d * np.tan(winkel / 2.0))          # Pixel je Längeneinheit in der Tiefe der Stelle
        if cam.parallel_projection:                              # Parallelansicht: überall gleicher Maßstab
            ppu = hoehe / (2.0 * float(cam.parallel_scale))
        co = vtk.vtkCoordinate()
        co.SetCoordinateSystemToWorld()
        co.SetValue(*p)
        x, y = co.GetComputedDoubleDisplayValue(ren)[:2]
        w2 = breite_welt * ppu / 2.0
        h2 = w2 * aspekt
        pts = vtk.vtkPoints()
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pts.InsertNextPoint(x + dx * w2, y + dy * h2, 0.0)
        ids = vtk.vtkCellArray()
        ids.InsertNextCell(5)
        for q in (0, 1, 2, 3, 0):
            ids.InsertCellPoint(q)
        pd = vtk.vtkPolyData()
        pd.SetPoints(pts)
        pd.SetLines(ids)
        m = vtk.vtkPolyDataMapper2D()
        m.SetInputData(pd)
        a = vtk.vtkActor2D()
        a.SetMapper(m)
        a.GetProperty().SetColor(0.0, 0.0, 0.0)
        a.GetProperty().SetLineWidth(5.0)
        ren.AddViewProp(a)
        akteure.append(a)
        pl.add_point_labels(np.asarray([p]), [str(hs["nr"])], name=f"rahmen_{hs['nr']}", point_size=12, point_color="black",
                            render_points_as_spheres=True, font_size=26, text_color="black", shape="rounded_rect",
                            shape_color="white", shape_opacity=0.9, always_visible=True)

    def zurueck():
        for a in akteure:
            ren.RemoveViewProp(a)
        for hs in hot:
            try:
                pl.remove_actor(f"rahmen_{hs['nr']}")
            except Exception:                                  # noqa: BLE001
                pass
    return zurueck


def _sicht_baum(fenster, feld, teil=None):
    """Dreiecke der angezeigten Ergebnisfläche (gezeigte, verformte Lage) für die Sichtprüfung der Nahaufnahmen: Ecke, zwei Kanten und
    Umkasten je Dreieck als Kopie; None ohne Fläche. (`vtkOBBTree.IntersectWithLine` stürzte am Messhalterung-Netz mit einer Zugriffsverletzung
    ab – Fehler im Suchbaum selbst, abhängig von seiner Aufteilung, nicht von der Fläche (sauber, endlich); Q4, Doku 33. Darum die
    Strahlprüfung in NumPy; sie stimmt mit `vtkModifiedBSPTree` in 1 500 von 1 500 Strecken überein.)"""
    surf = getattr(fenster, "result_surface", None)
    F = _flaeche(fenster, feld)
    if surf is None or not surf.n_cells or F is None or feld not in surf.point_data:
        return None
    tri = np.asarray(surf.faces).reshape(-1, 4)[:, 1:] if surf.is_all_triangles else np.asarray(surf.triangulate().faces).reshape(-1, 4)[:, 1:]
    if teil is not None and F[3] is not None:                     # BF4: nur das allein gezeigte Bauteil kann verdecken
        tri = tri[np.all(np.asarray(F[3])[tri] == teil, axis=1)]
    P = np.asarray(F[0], dtype=np.float64)                         # Berichtslage (überhöht verformt)
    v0, v1, v2 = P[tri[:, 0]], P[tri[:, 1]], P[tri[:, 2]]
    return {"v0": v0, "e1": v1 - v0, "e2": v2 - v0, "min": np.minimum(np.minimum(v0, v1), v2), "max": np.maximum(np.maximum(v0, v1), v2)}


def _strahl_frei(baum, a, b):
    """True, wenn die Strecke a→b kein Dreieck der Fläche schneidet (Möller-Trumbore, nur Dreiecke im Umkasten der Strecke)."""
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    sel = np.flatnonzero(np.all(baum["max"] >= lo, axis=1) & np.all(baum["min"] <= hi, axis=1))
    if not len(sel):
        return True
    d = b - a
    e1, e2, v0 = baum["e1"][sel], baum["e2"][sel], baum["v0"][sel]
    pv_ = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv_)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = a - v0
    u = np.einsum("ij,ij->i", tv, pv_) * inv
    qv = np.cross(tv, e1)
    v = (qv @ d) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    treffer = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1.0 - 1e-6)
    return not bool(treffer.any())


def _blickrichtung(baum, p, n, dist, h):
    """Richtung von der Stelle `p` zur Kamera der Nahaufnahme: zuerst die Flächennormale nach außen; ist die Sicht (Strecke von der
    Kamera bis kurz über die Fläche) durch anderes Material verdeckt, werden gegen die Normale geneigte Richtungen (35° und 60°,
    je 8 Seiten) probiert; die erste freie gilt, sonst bleibt die Normale. `baum` aus `_sicht_baum`. Rückgabe: (Richtung, frei)."""
    if baum is None:
        return n, True
    t1 = np.cross(n, [0.0, 0.0, 1.0])
    if np.linalg.norm(t1) < 1e-6:
        t1 = np.cross(n, [0.0, 1.0, 0.0])
    t1 = t1 / np.linalg.norm(t1)
    t2 = np.cross(n, t1)
    kand = [n] + [np.cos(np.radians(a)) * n + np.sin(np.radians(a)) * (np.cos(np.radians(f)) * t1 + np.sin(np.radians(f)) * t2)
                  for a in (35.0, 60.0) for f in range(0, 360, 45)]
    for d in kand:
        a_, b_ = p + d * dist, p + d * max(1.5 * h, 1e-3)
        if np.isfinite(a_).all() and np.isfinite(b_).all() and _strahl_frei(baum, a_, b_):
            return d, True
    return n, False


_AUSBLENDEN = {"voxel": False, "results": False, "minmax": False, "principal": False, "warnings": False, "path": False,
               "explode": False}


def _wert_text(feld, x, stellen=4):
    """Wert von `feld` in der Anzeigeeinheit mit Einheit, z. B. „2514 MPa“, „0,02 %“ (ohne Einheit bei „-“)."""
    art = UN.feld_art(feld)
    einheit = UN.feld_einheit(feld)
    einheit = "" if einheit in ("-", "") else " " + einheit
    return fmt_zahl(UN.anzeige(x, art) if art else x, stellen) + einheit


def _krit_aufnahmen(pl, fenster, feld, hot, praefix, groesse, klein, fertig):
    """Übersicht mit Rahmen (`<praefix>krit_uebersicht`) und je Stelle eine Nahaufnahme (`<praefix>krit_<n>`) von `feld`; `fertig(name,
    text)` speichert das Bild. Blick auf die Fläche an der Stelle von außen (mit Sichtprüfung), Min/Max-Flaggen."""
    _sicht_setzen(fenster, {**_AUSBLENDEN, "bc_*": False})
    breite = float(hot[0]["ausschnitt"])                           # Breite des Ausschnitts der Nahaufnahme
    pl.window_size = list(groesse)
    _spiegeln(pl)
    kontakt = feld == NA.KONTAKTDRUCK
    gezeigt = hot[0].get("teil") if kontakt else None
    if not _ergebnis_zeigen(pl, fenster, feld, teil=gezeigt):
        return
    _einpassen(pl, parallel=bool(getattr(fenster, "parallel_ansicht", False)))
    cam_pos = np.asarray(pl.camera.position, dtype=np.float64)
    pl.add_text(f"Kritische Stellen: {UN.feld_anzeigename(feld)}", position="upper_left", font_size=16, color="black", name="titel")
    weg = _rahmen_zeichnen(pl, hot, breite, klein[1] / klein[0])
    if not kontakt:                                                # Kontaktdruck: „Min 0“ sagt nichts
        _flaggen(pl, fenster, feld)                                # größter und kleinster Wert der ganzen Fläche
    fertig(f"{praefix}krit_uebersicht", "Übersicht kritische Stellen")
    weg()
    _flaggen_weg(pl)
    modus = hot[0].get("modus", "max")
    st = 3 if feld == UTIL_NAME else 4
    baum = _sicht_baum(fenster, feld, gezeigt)                     # Sichtprüfung auf den Dreiecken der Fläche in der gezeigten (verformten) Lage
    for hs in hot:
        if kontakt and hs.get("teil") != gezeigt:                  # Stelle an einem anderen Bauteil
            gezeigt = hs.get("teil")
            _ergebnis_zeigen(pl, fenster, feld, teil=gezeigt)
            baum = _sicht_baum(fenster, feld, gezeigt)
        p = np.asarray(hs["p"], dtype=np.float64)
        zur_kamera = (cam_pos - p) / (np.linalg.norm(cam_pos - p) or 1.0)
        n = np.asarray(hs["normale"] if hs["normale"] else zur_kamera, dtype=np.float64)
        n = n / (np.linalg.norm(n) or 1.0)
        dist = klein[1] / klein[0] * breite / (2.0 * np.tan(np.radians(15.0)))
        n = n + 0.3 * (zur_kamera if float(n @ zur_kamera) >= 0 else 0.0 * zur_kamera)   # leicht geneigt: Kanten und Relief erkennbar
        n = n / (np.linalg.norm(n) or 1.0)
        n, _frei = _blickrichtung(baum, p, n, dist, _h_netz(fenster))
        pl.window_size = list(klein)
        cam = pl.camera
        cam.SetWindowCenter(0.0, 0.0)
        cam.view_angle = 30.0
        cam.parallel_projection = bool(getattr(fenster, "parallel_ansicht", False))   # UI2: Einstellung des Fensters übernehmen
        if cam.parallel_projection:
            cam.parallel_scale = dist * float(np.tan(np.radians(15.0)))
        cam.focal_point = tuple(p)
        cam.position = tuple(p + n * dist)
        cam.up = (0.0, 0.0, 1.0) if abs(n[2]) < 0.95 else (0.0, 1.0, 0.0)
        pl.renderer.ResetCameraClippingRange()
        titel = pl.add_text(f"Stelle {hs['nr']}: {_wert_text(feld, hs['wert'], st)}", position="upper_left", font_size=24,
                            color="black", name="titel")
        try:                                                       # BF4: lesbar auch vor dunklem Bauteil
            titel.GetTextProperty().SetBackgroundColor(1.0, 1.0, 1.0)
            titel.GetTextProperty().SetBackgroundOpacity(0.85)
        except AttributeError:
            pass
        kopf = {"max": "Max", "min": "Min"}.get(modus, "Extrem")
        eintr = [(p, f"{hs['nr']}: {kopf} {_wert_text(feld, hs['wert'], st)}", (0.85, 0.1, 0.1), (1, 1))]
        F2 = _flaeche(fenster, feld)                                # Gegenwert im Bildausschnitt (kleinster bzw. größter Wert)
        if F2 is not None and modus != "abs" and not kontakt:
            d2, _b2, pd2, _p2 = F2
            vv = np.asarray(pd2[feld], dtype=np.float64)
            nah = np.flatnonzero((np.linalg.norm(d2 - p, axis=1) < 0.65 * breite) & np.isfinite(vv))
            if len(nah):
                k = int(nah[np.argmax(vv[nah])] if modus == "min" else nah[np.argmin(vv[nah])])
                eintr.append((d2[k], f"{'Max' if modus == 'min' else 'Min'} {_wert_text(feld, vv[k], st)}", (0.1, 0.2, 0.85), (-1, -1)))
        _flaggen_setzen(pl, eintr, schrift=30)
        fertig(f"{praefix}krit_{hs['nr']}", f"Stelle {hs['nr']}")
        _flaggen_weg(pl)


def _auto_faktor(fenster):
    """Überhöhung der Verformung für die Bilder: größte Verschiebung ≈ 5 % der Modelldiagonale (1 … 5000, ganzzahlig)."""
    e = _extrem(fenster, VERSCHIEBUNG)
    F = _flaeche(fenster, VERSCHIEBUNG)
    if e is None or F is None or e[0] <= 0:
        return 1
    diag = float(np.linalg.norm(np.ptp(F[1], axis=0)))
    return int(min(max(round(0.05 * diag / e[0]), 1), 5000))


def bilder(fenster, ordner, fortschritt=None, groesse=(2000, 1250), hot=None, klein=(1000, 750), groessen=None, nahaufnahmen=True,
           praefix="", hots_out=None, verformung=None, basis=True, zusatz=None):
    """Bilder des Berichts (PNG, weißer Hintergrund, Isometrie, Koordinatenkreuz). Standard (`groessen=None`): Gesamtansicht, je
    Randbedingungsart ein Bild (Lastpfeile sichtbar), Verschiebung, Von-Mises (spröde zusätzlich S1), Sicherheit mit Min/Max-Flaggen,
    dazu die Übersicht der kritischsten Stellen mit Rahmen (`krit_uebersicht`) und je Stelle eine Nahaufnahme (`krit_1` …).
    Angepasst (`groessen=[Feldnamen]`): je Größe `<praefix>g<i>_krit_uebersicht` und `…_krit_<n>` (bei `nahaufnahmen`) bzw. ein Bild
    `<praefix>g<i>` mit Min/Max-Flaggen; `hots_out[feld]` erhält die kritischen Stellen je Größe (`hots_out["_faktor"]` die
    Überhöhung). `verformung`: None oder "wahr" = wahre Verformung (Faktor 1, Standard), "fenster" = Skalierung des Fensters,
    "auto" = Überhöhung nach Modellgröße, Zahl = dieser Faktor. `basis`: Gesamtansicht und Randbedingungsbilder mit erzeugen. Rückgabe: {Name: Pfad}.

    Gezeichnet wird in einem eigenen Offscreen-Plotter: CAD und Randbedingungen als Kopien der Objekte des Hauptfensters, die Ergebnisse
    aus einem eigenen Netz mit eigener Farbskala und eigener Verformung (`_ergebnis_zeigen`). Das Hauptfenster wird dabei weder
    umgeschaltet (Ergebnisart, Skalierung) noch neu gezeichnet; nur die Sichtbarkeit seiner CAD-/Randbedingungsobjekte und die
    Hervorhebung werden vorübergehend geändert und danach exakt zurückgestellt."""
    import pyvista as pv
    from src.screenshot import ansicht_bild
    os.makedirs(ordner, exist_ok=True)
    if verformung in (None, "wahr"):                               # N201: Standard = wahre Verformung (Faktor 1, nicht überhöht)
        faktor = 1
    elif verformung == "fenster":
        faktor = int(fenster.scale_spinbox.value())
    elif verformung == "auto":
        faktor = _auto_faktor(fenster)
    else:
        faktor = int(verformung)
    fenster._bericht_faktor = faktor
    nur_w = _nur_waerme(fenster)                                   # TM4: reine Temperaturrechnung → nur Temperaturbilder
    extra = basis and groessen is None and not nur_w               # BF4: Nahaufnahmen auch für Sicherheit und Kontaktdruck
    if extra and zusatz is None:
        zusatz = NA.stellen(fenster)
    if hot is None and groessen is None and not nur_w:
        hot = _hotspots(fenster)
    props = list(fenster.plotter.renderer.GetViewProps())
    sicht = [(a, a.GetVisibility()) for a in _alle_actors(fenster)] + [(p, p.GetVisibility()) for p in props]
    cad = list(fenster.actors.get("cad", []))
    cad_deck = [a.GetProperty().GetOpacity() for a in cad]
    hervorgehoben = _aktuelle_hervorhebung(fenster)
    wirken = _wirksame_keys(fenster)                               # mehrere Lastfälle: nur Randbedingungen des berichteten Lastfalls

    aufgaben = [("gesamt", "Gesamtansicht", None)] if basis else []
    arten = {}
    for b in (fenster.bcs if basis else []):
        if b.get("type") in ("gravity", "temperature") or not (b.get("face_entries") or b.get("faces")):
            continue
        if wirken is not None and b.get("key") not in wirken:
            continue
        arten.setdefault(getattr(b.get("art"), "value", b.get("art")), []).append(b.get("key"))
    for a, keys in arten.items():
        aufgaben.append((f"rb_{a}", f"Randbedingungen: {a}", keys))
    felder = []
    if groessen is None:
        felder = [] if nur_w else [("u", VERSCHIEBUNG), ("vm", VM)]
        if not nur_w and any(r.get("brittle") for r in getattr(fenster, "_safety_summary", [])):
            felder.append(("s1", S1))
        if not nur_w:
            felder.append(("sicherheit", SAFETY_NAME))
        if _hat_temperatur(fenster):                               # TM4: Temperatur und Wärmestrom (Wärmerechnung)
            felder += [("temp", T_NAME), ("waerme", Q_NAME)]
    gesamt = len(aufgaben) + len(felder) + 2 + ((1 + len(hot)) if hot else 0) + 5 * len(groessen or [])
    out = {}

    pl = pv.Plotter(off_screen=True, window_size=list(groesse))
    pl.set_background("white")
    pl.add_axes(line_width=5, color="black")                       # Koordinatenkreuz (Modellrichtungen)
    pl._fenster, pl._paare = fenster, {}

    def fertig(name, text):
        out[name] = os.path.join(ordner, f"{name}.png")
        _spiegeln(pl)
        ansicht_bild(pl, out[name], scale=1)
        if fortschritt:
            fortschritt(text, len(out), max(gesamt, len(out)))

    def rendern(name, text, feld=None, netz=False, lager=None):
        pl.window_size = list(groesse)
        _spiegeln(pl)
        if netz:
            if not _netz_zeigen(pl, fenster, fein=(netz == "fein")):
                return
        elif feld:
            if not _ergebnis_zeigen(pl, fenster, feld):
                return
        else:
            _ergebnis_weg(pl)
        _einpassen(pl, parallel=bool(getattr(fenster, "parallel_ansicht", False)))
        pl.add_text(text, position="upper_left", font_size=22, color="black", name="titel")
        if feld and lager:
            _flaggen_setzen(pl, lager, schrift=24)                   # LR1: Lagerfenster statt Min/Max-Fähnchen
        elif feld:
            _flaggen(pl, fenster, feld)
        fertig(name, text)
        _flaggen_weg(pl)

    try:
        for a in cad:                                                  # nach dem Voxeln ist das CAD ausgehakt, im Ergebnis
            a.GetProperty().SetOpacity(0.5)                            # durchsichtig: für die Randbedingungsbilder
            a.SetVisibility(True)                                      # halbdurchsichtig zeigen
        for name, text, keys in aufgaben:
            _sicht_setzen(fenster, {**_AUSBLENDEN, "bc_*": True}, nur=wirken)
            if keys:
                _hervorheben(fenster, set(keys))
            else:
                fenster._clear_bc_highlight()
            rendern(praefix + name, text)
        fenster._clear_bc_highlight()
        zeigen = getattr(fenster, "_sicht_cad", None) is True      # seit v5.1.0: Geometrie im Ergebnis nur auf Wunsch des Nutzers
        for a, d in zip(cad, cad_deck):                            # Ergebnisbilder: CAD wie im Ergebnis
            a.GetProperty().SetOpacity(d)
            if d <= 0 or not zeigen:
                a.SetVisibility(False)
        _sicht_setzen(fenster, {**_AUSBLENDEN, "bc_*": False})
        if hots_out is not None and groessen is not None:
            hots_out["_faktor"] = faktor
        if basis:                                                  # UA3 (U16): Netzbild im Bericht, in beiden Modi
            rendern(praefix + "netz", "Netz", netz=True)
            rendern(praefix + "netz_fein", "Netz an der feinsten Stelle", netz="fein")     # nur bei ungleichmäßigem Netz
        for name, feld in ((f"erg_{k}", n) for k, n in felder):    # Ergebnisbilder ohne Pfeile (Anwenderwunsch)
            rendern(praefix + name, UN.feld_anzeigename(feld), feld)
        if basis and groessen is None and felder:                  # LR1: Lagerreaktionen als Fenster am Lager (Wahl im Ergebnis-Dropdown, sonst alle)
            fe_ = next((n for k, n in felder if k == "vm"), felder[0][1])
            le_ = _lager_eintraege(fenster, fe_)
            if le_:
                rendern(praefix + "lager", "Lagerreaktionen", fe_, lager=le_)

        # --- kritische Stellen der Standardauswahl: Übersicht mit Rahmen, Nahaufnahmen
        if hot:
            _krit_aufnahmen(pl, fenster, hot[0]["feld"], hot, praefix, groesse, klein, fertig)
        if extra:
            NA.erzeuge(pl, fenster, praefix, groesse, klein, fertig, zusatz)
            if hots_out is not None:
                hots_out.update(zusatz)

        # --- angepasster Bericht: je gewählter Größe
        for i, feld in enumerate(groessen or []):
            if _flaeche(fenster, feld) is None:
                continue
            st = _hotspots(fenster, feld=feld) if nahaufnahmen else []
            if hots_out is not None:
                hots_out[feld] = st
            if st:
                _krit_aufnahmen(pl, fenster, feld, st, f"{praefix}g{i}_", groesse, klein, fertig)
            else:
                rendern(f"{praefix}g{i}", UN.feld_anzeigename(feld), feld)
    finally:
        del fenster._bericht_faktor
        for p in list(pl.renderer.GetViewProps()):
            pl.renderer.RemoveViewProp(p)
        pl.close()
        fenster._clear_bc_highlight()
        for a, d in zip(cad, cad_deck):
            a.GetProperty().SetOpacity(d)
        for a, v in sicht:
            a.SetVisibility(v)
        if hervorgehoben:
            bc = next((b for b in fenster.bcs if b.get("key") in hervorgehoben), None)
            if bc is not None and len(hervorgehoben) == 1:
                fenster._highlight_bc(bc)
            else:
                _hervorheben(fenster, set(hervorgehoben))
        fenster.plotter.render()
    return out


# ----------------------------------------------------------------------------------------------- HTML
def _reib_null(f, n):
    """RE1 (N124): Reibkraft unterhalb 1e-6 · Normalkraft (mindestens 1e-6 N) ist Rundungsrauschen, z. B. bei μ = 0 – als 0 zeigen."""
    if f is None:
        return None
    try:
        return 0.0 if abs(float(f)) <= max(1e-6, 1e-6 * abs(float(n or 0.0))) else f
    except (TypeError, ValueError):
        return f


from src.zahlformat import zahl as fmt_zahl, prozent as fmt_prozent   # noqa: E402,F401  BF3: eine gemeinsame Zahlendarstellung


def _z(wert, art, stellen=4):
    """Interner Wert → Text in der Anzeigeeinheit (ohne Einheit)."""
    return "–" if wert is None else fmt_zahl(UN.anzeige(float(wert), art), stellen)


def potenz(x, stellen=3):
    """Zahl mit Dezimalkomma; sehr kleine bzw. große Werte als Zehnerpotenz „5,16·10⁻⁷“ statt „5,16e-07“."""
    t = f"{float(x):.{stellen}g}"
    if "e" not in t:
        return t.replace(".", ",")
    m, e = t.split("e")
    return m.replace(".", ",") + "·10<sup>" + str(int(e)).replace("-", "−") + "</sup>"


def kurz_zahl(x):
    """BF4/N150: winzige Werte (unter 0,01) nur mit 2 gültigen Stellen, damit die Zahl nicht mitten umbricht."""
    return fmt_zahl(x, 2 if 0.0 < abs(float(x)) < 0.01 else 4)


def _e(text):
    return _html.escape(str(text if text is not None else ""))


class _Tab:
    """Kleine Tabelle als HTML; Zellen sind fertiger HTML-Text."""

    def __init__(self, kopf, skala, rechts=(), breiten=None):
        self.kopf, self.skala, self.rechts, self.zeilen = kopf, skala, set(rechts), []
        self.breiten = breiten

    def add(self, *zellen):
        self.zeilen.append(zellen)
        return self

    def _w(self, i):
        return f' width="{self.breiten[i]}%"' if self.breiten else ""

    def html(self):
        pad = max(2, int(round(3 * self.skala)))
        o = [f'<table border="1" cellspacing="0" cellpadding="{pad}" width="100%" style="border-collapse:collapse;">']
        o.append('<tr bgcolor="#e6e6e6">' + "".join(f"<th align=\"{'right' if i in self.rechts else 'left'}\"{self._w(i)}>{k}</th>"
                                                    for i, k in enumerate(self.kopf)) + "</tr>")
        for z in self.zeilen:
            o.append("<tr>" + "".join(f"<td align=\"{'right' if i in self.rechts else 'left'}\">{c}</td>"
                                      for i, c in enumerate(z)) + "</tr>")
        o.append("</table>")
        return "\n".join(o)


_NACHWEIS_TEXT = ("<p>Je Bauteil wird die größte Vergleichsspannung gegen den Festigkeitskennwert des Werkstoffs gestellt: "
                  "zähe Werkstoffe σ<sub>vM,max</sub> gegen die Streckgrenze R<sub>e</sub>, spröde Werkstoffe die größte "
                  "Hauptspannung σ<sub>1,max</sub> gegen die Zugfestigkeit R<sub>m</sub>. Die Sicherheit ist bei 10 gekappt.</p>")


def html(daten, bilder, einbetten=True, bildbreite=900, skala=1.0, schrift_pt=10, als_liste=False):
    """Berichtstext (HTML) aus `sammle` und `bilder`. einbetten: PNG als data-URI (Datei bericht.html), sonst `src` = Name
    (für `schreibe_pdf`). bildbreite in Layouteinheiten, skala = Auflösung / 96 für Abstände."""
    sk = float(skala)
    u = {a: UN.einheit(a) for a in ("L", "F", "S", "M", "Mn", "D")}
    sy = UN.aktuell()

    def bild(name, unterschrift, breite=None):
        pfad = bilder.get(name)
        if not pfad or not os.path.isfile(pfad):
            return ""
        if einbetten:
            with open(pfad, "rb") as f:
                src = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
        else:
            src = name
        b = int(breite or bildbreite)
        if daten.get("bild_zusatz") and (name.startswith(("erg_", "krit_", "sf_", "kd_")) or name == "lager"):   # BF4/N190
            unterschrift = f'{unterschrift} – {daten["bild_zusatz"]}'
        return (f'<p align="center"><img src="{src}" width="{b}"><br><i>{_e(unterschrift)}</i></p>')

    def nahzeilen(vor, hot):                                      # Nahaufnahmen zwei nebeneinander, Umbruch nur zwischen Zeilen
        zellen = [bild(f"{vor}krit_{hs['nr']}", f"Stelle {hs['nr']}", breite=int(bildbreite * 0.46)) for hs in hot
                  if f"{vor}krit_{hs['nr']}" in bilder]
        for i in range(0, len(zellen), 2):
            paar = zellen[i:i + 2] + [""] * (2 - len(zellen[i:i + 2]))
            o.append('<p style="margin:0; font-size:4pt;">&nbsp;</p><table width="100%" cellspacing="0" cellpadding="0"><tr>'
                     + "".join(f'<td width="50%" align="center">{c}</td>' for c in paar) + "</tr></table>")

    def stellenliste(hot, text):
        return "<p>" + "; ".join(
            f"Stelle {hs['nr']}: <b>{text(hs)}</b> bei " + ", ".join(_z(0.0 if abs(c) < 1e-6 else c, "L") for c in hs["ort"])
            + f" {u['L']}" + (f" ({_e(hs['bauteil'])})" if hs.get("bauteil") and len(daten["bauteile"]) > 1 else "")
            for hs in hot) + ".</p>"

    zusatz_st = daten.get("kritisch_zusatz") or {}
    sf_st = zusatz_st.get("sf") if "sf_krit_uebersicht" in bilder else None
    kd_st = zusatz_st.get("kd") if "kd_krit_uebersicht" in bilder else None

    def h1(t):                                                    # BF4: kein erzwungener Seitenumbruch (keine fast leeren Seiten)
        return f'<h1 style="font-size:{schrift_pt + 6}pt;">{_e(t)}</h1>'

    praez = daten.get("modus") == "praezise"
    marke = None                                                  # BF4/N195: unvollständiges Ergebnis fett nennen
    if daten.get("teilergebnis"):
        marke = "TEILERGEBNIS – nicht bis zur vollen Last gerechnet."
    elif not daten["rechnung"]["konvergiert"]:
        marke = "NICHT KONVERGIERT – Werte nicht verwenden."
    rot = f'<p><font color="#c62828" size="+1"><b>{marke}</b></font></p>' if marke else ""

    def h2(t):
        return f'<h2 style="font-size:{schrift_pt + 2}pt;">{_e(t)}</h2>'

    o = [f'<html><head><meta charset="utf-8"><title>Rechenbericht {_e(daten["projekt"])}</title></head>'
         f'<body style="font-size:{schrift_pt}pt;">']

    # ------------------------------------------------------------------------------------------ Kopf
    o.append(f'<h1 style="font-size:{schrift_pt + 10}pt;">Rechenbericht – {_e(daten["projekt"])}</h1>')
    kopf = _Tab(["Angabe", "Wert"], sk)
    kopf.add("Datum", _e(daten["zeit"]))
    kopf.add("Programmversion", _e(daten["version"]))
    kopf.add("Modelldatei", _e(daten["modelldatei"]) or "–")
    kopf.add("Einheitensystem", _e(f'Länge {sy["laenge"]}, Kraft {sy["kraft"]}, Spannung {sy["spannung"]}, '
                                   f'Moment {sy["moment"]}'))
    kopf.add("Lastfall", _e(daten["lastfall"] or "Lastfall 1 (ein Lastfall)")
             + (f" – Lastfall {daten['lastfall_nr']} von {daten['lastfaelle']}; der Bericht gilt für diesen Lastfall"
                if daten.get("lastfall_nr") else ""))
    if daten.get("verformung"):                                  # N201: ohne Überhöhung steht „wahre Verformung“, sonst der Faktor
        kopf.add("Verformung in den Bildern", "wahre Verformung, nicht überhöht (Maßstab 1:1)" if daten["verformung"] <= 1
                 else f"{daten['verformung']}-fach überhöht dargestellt")
    kopf.add("Zustand des Ergebnisses", f'<font color="#c62828"><b>{marke}</b></font>' if marke else "gültig (zum Modell passend)")
    o.append(kopf.html())

    # ------------------------------------------------------------------------------------------ 1
    o.append(h1("1 Systembeschreibung"))
    o.append(bild("gesamt", "Gesamtansicht des Modells mit Randbedingungen", breite=int(bildbreite * 0.6)))
    o.append(h2("1.# Bauteile und Werkstoffe"))
    t = _Tab(["Nr.", "Bauteil", "Werkstoff", f"E [{u['S']}]", "ν [-]", f"Festigkeit [{u['S']}]", f"ρ [{u['D']}]"], sk,
             rechts=(0, 3, 4, 6), breiten=(5, 23, 23, 12, 8, 17, 12))
    for i, b in enumerate(daten["bauteile"]):
        fest = (f'{_z(b["festigkeit"], "S")} ({b["kennwert"]}{", spröde" if b["sprod"] else ""})' if b["festigkeit"]
                else "–" + (" (spröde)" if b["sprod"] else ""))
        t.add(i + 1, _e(b["name"]), _e(b["werkstoff"] or "–"), _z(b["E"], "S"), fmt_zahl(b["nu"], 3), fest,
              fmt_zahl(UN.anzeige(b["rho"], "D"), 4) if b["rho"] is not None else "–")
    o.append(t.html())
    o.append(h2("1.# Netz"))
    n = daten["netz"]
    t = _Tab(["Größe", "Wert"], sk, rechts=(1,))
    if n.get("praezise"):                                        # UA3: Tetraedernetz der Exact-Rechnung
        g_ = n.get("guete") or {}
        t.add("Elementart", _e(n["art"]))
        t.add("Elemente", f'{n["elemente"]:,}'.replace(",", " "))
        t.add("Knoten", f'{n["knoten"]:,}'.replace(",", " "))
        t.add("Freiheitsgrade", f'{n["fhg"]:,}'.replace(",", " "))
        if not ((daten.get("praezise") or {}).get("netz", {}).get("guete")):
            t.add(f"mittlere Elementkante h [{u['L']}]", _z(n["h"], "L"))
        if n.get("h_max"):
            t.add(f"größte Kantenlänge h<sub>max</sub> [{u['L']}]", _z(n["h_max"], "L"))
        if g_.get("minSJ_min") is not None:
            t.add("kleinste skalierte Jacobi-Determinante (1 = ideal)", fmt_zahl(g_["minSJ_min"], 3))
        if g_.get("seitenverh_max") is not None:
            t.add("größtes Seitenverhältnis", fmt_zahl(g_["seitenverh_max"], 3))
        pg = (daten.get("praezise") or {}).get("netz", {}).get("guete") or {}
        if pg:
            t.add(f"Kantenlänge klein / mittel / groß [{u['L']}]",
                  " / ".join(_z(pg.get(k), "L", 3) for k in ("kante_min", "kante_mittel", "kante_max")))
            t.add("ungültige / begradigte Elemente", f"{pg.get('ungueltig', 0)} / {pg.get('begradigt', 0)}")
    else:
        t.add("Auflösung (Voxel entlang der längsten Kante)", n["aufloesung"])
        t.add(f"Voxelkante h [{u['L']}]", _z(n["h"], "L"))
        t.add("Voxelzahl", n["voxel"])
        t.add("Randzellen (Cut-Cells)", "an" if n["randzellen"] else "aus")
    t.add("Gitterausrichtung", "Gitter wie CAD (R = I)" if n["rahmen_aus"] else
          "gedreht, " + (f"Winkel {fmt_zahl(n['rahmen_winkel'], 4)}°, " if n["rahmen_winkel"] is not None else "") +
          "R = " + "; ".join("(" + ", ".join(fmt_zahl(c, 4) for c in z) + ")" for z in n["rahmen"]))
    o.append(t.html())
    if "netz" in bilder:
        o.append(bild("netz", "Netz des Modells (Oberfläche mit Elementkanten)", breite=int(bildbreite * 0.42)))
    if daten["kontakte"]:
        o.append(h2("1.# Kontakte"))
        from src.physics.contact import TYPE_LABELS
        t = _Tab(["Nr.", "Bauteil A", "Bauteil B", "Art", "Reibwert μ [-]"], sk, rechts=(0, 4))
        nm = [b["name"] for b in daten["bauteile"]]
        for i, c in enumerate(daten["kontakte"]):
            t.add(i + 1, _e(nm[c["a"]] if c["a"] < len(nm) else c["a"]), _e(nm[c["b"]] if c["b"] < len(nm) else c["b"]),
                  _e(TYPE_LABELS.get(c["typ"], c["typ"])), fmt_zahl(c["mu"], 3) if c["typ"] == "frictional" else "–")
        o.append(t.html())
    if daten.get("materialstudie"):                              # MS2 (N156): Vergleich der Lastfälle mit eigenen Werkstoffen
        from src.fenster.materialstudie import MaterialstudieMixin as _MSM
        ms = daten["materialstudie"]
        mit_t = any(z.get("t_max") is not None for z in ms)
        o.append(h2("1.# Materialstudie"))
        satz_ms = "<p>Gleiche Lasten und Lager, gleiches Netz, je Lastfall ein anderer Werkstoff.</p>"
        t = _Tab(list(_MSM.MS_SPALTEN if mit_t else _MSM.MS_SPALTEN[:-1]), sk, rechts=(2, 3, 4, 5, 6))
        for z in ms:
            from src.ui.anzeige_komma import komma as _kk
            t.add(*[_e(_kk(x)) for x in _MSM.materialstudie_texte(z, mit_t)])
        o.append(satz_ms + t.html())

    # ------------------------------------------------------------------------------------------ 2
    o.append(h1("2 Randbedingungen und Lasten"))
    from src.bc_arten import Art
    from src.fenster.hilfen import bc_anzeige
    from src.ui.anzeige_komma import komma
    mehrere = daten.get("lastfaelle", 1) > 1
    t = _Tab(["Nr.", "Typ", "Art (Kennung)", "Bezeichnung / Wert", "Flächen", "aktiv"] + ((["Lastfall"] + ([] if daten.get("ohne_wirkt") else ["wirkt hier"])) if mehrere else []),
             sk, rechts=(0, 4))
    typ_text = {"support": "Lager", "force": "Last", "displacement": "Verschiebung", "temperature": "Temperaturänderung",
                "thermal": "Wärme"}
    for r in daten["rb"]:
        bez = r.get("text_lf") or bc_anzeige({"type": r["typ"], "subtype": r["subtype"], "value": r["value"],
                                              "art": Art(r["art"]) if r["art"] else None, "display": r["display"]})
        art_t = WAERME_ART_TEXT.get(r["art"], r["art"] or "–") if r["typ"] == "thermal" else (r["art"] or "–")
        t.add(r["nr"], typ_text.get(r["typ"], _e(r["typ"])), _e(art_t), _e(komma(bez)), r["flaechen"] if r["typ"] != "temperature" else "–",
              "ja" if r["aktiv"] else "nein", *(([_e(r["lastfall"])] + ([] if daten.get("ohne_wirkt") else ["ja" if r["wirkt"] else "nein"])) if mehrere else []))
    if daten["rb"]:
        o.append(t.html())
    else:
        o.append("<p>Keine Randbedingungen definiert.</p>")
    sw = daten["schwerkraft"]
    if sw["an"] and sw["g"]:
        o.append(f'<p>Schwerkraft: an, g = ({"; ".join(fmt_zahl(c, 4) for c in sw["g"])}) m/s².</p>')
    else:
        o.append("<p>Schwerkraft: aus.</p>")
    if daten["temperatur"]:
        nm = [b["name"] for b in daten["bauteile"]]
        t = _Tab(["Bauteil", "ΔT [K]", "α [1/K]"], sk, rechts=(1, 2))
        for p, tv in sorted(daten["temperatur"].items()):
            t.add(_e(nm[p] if p < len(nm) else f"Bauteil {p + 1}"), fmt_zahl(tv.get("dT"), 4), f'{tv.get("alpha", 0):.3g}'.replace(".", ","))
        o.append(h2("2.1 Temperaturänderung"))
        o.append(t.html())
    rb_zellen = [bild(name, f"Randbedingungsart „{name[3:]}“ (gelb); rote Pfeile = Lastrichtung",
                      breite=int(bildbreite * 0.46)) for name in sorted(k for k in bilder if k.startswith("rb_"))]
    for i in range(0, len(rb_zellen), 2):                        # BR1/R2: zwei Bilder nebeneinander, je Zeile eine eigene Tabelle
        paar = rb_zellen[i:i + 2] + [""] * (2 - len(rb_zellen[i:i + 2]))
        o.append('<table width="100%" cellspacing="0" cellpadding="0"><tr>'
                 + "".join(f'<td width="50%" align="center" valign="top">{c}</td>' for c in paar) + "</tr></table>")

    # ------------------------------------------------------------------------------------------ 3
    o.append(h1("3 Ergebnisse") + rot)                          # BF4/N195: Marke bleibt bei der Überschrift
    for name, text in (("erg_u", "Verschiebung"), ("erg_vm", "Vergleichsspannung nach von Mises"),
                       ("erg_s1", "Größte Hauptspannung S1"), ("erg_sicherheit", "Sicherheit gegen Fließen bzw. Bruch")):
        if name in bilder and not (name == "erg_sicherheit" and sf_st):      # steht dann mit Rahmen bei den kritischen Stellen
            o.append(bild(name, text + " (Flaggen: Größt- und Kleinstwert)", breite=int(bildbreite * 0.66)))
    if daten["maxima"]:
        o.append(h2("3.# Maxima"))
        t = _Tab(["Größe", "Maximum", "Einheit", f"Ort x, y, z [{u['L']}]", "Bauteil", "Unsicherheit am Ort"], sk, rechts=(1,))
        for m in daten["maxima"]:
            art = "L" if m["kurz"] == "u" else "S"
            ort = ", ".join(_z(0.0 if abs(c) < 1e-6 else c, "L") for c in m["ort"])      # Rundungsrauschen (3,7e-11 mm) als 0
            uns = "–"
            if m["unsicherheit"]:
                uns = f'± {_z(m["unsicherheit"]["abs"], "S")} {u["S"]}'
                if m["unsicherheit"]["rel"] is not None:
                    uns += f' ({fmt_zahl(m["unsicherheit"]["rel"], 3)} %)'
            t.add(_e(UN.feld_anzeigename(m["feld"]).rsplit(" (", 1)[0]), f'<b>{_z(m["wert"], art)}</b>', u[art], ort,
                  _e(m["bauteil"] or "–"), uns)
        o.append(t.html())
        satz = "Orte: unverformte Lage im Modellsystem."
        vm = next((m for m in daten["maxima"] if m["kurz"] == "vm"), None)
        kn = daten.get("vm_knoten")
        if vm and kn is not None and _z(kn, "S") != _z(vm["wert"], "S"):          # BF4/N152: zwei Maxima in einem Satz
            satz += (f' Von-Mises-Maximum an der Oberfläche (wie im Bild) {_z(vm["wert"], "S")} {u["S"]}, größter Knotenwert '
                     f'(Ergebnisliste im Programm) {_z(kn, "S")} {u["S"]}.')
        o.append(f"<p>{satz}</p>")
    vm_st = daten.get("kritisch") if "krit_uebersicht" in bilder else None
    if vm_st or sf_st:
        o.append(h2("3.# Kritische Stellen mit Nahaufnahmen"))
    if vm_st:
        hot = daten["kritisch"]
        auslastung = hot[0].get("util") is not None
        sprod = any(b["sprod"] for b in daten["bauteile"])
        o.append(bild("krit_uebersicht", "Übersicht: Rahmen und Nummern der kritischen Stellen", breite=int(bildbreite * 0.66)))
        kopf = ["Nr.", f"σ<sub>vM</sub> [{u['S']}]"] + ([f"σ<sub>1</sub> [{u['S']}]"] if sprod else []) + \
               (["Auslastung [%]"] if auslastung else []) + [f"Ort x, y, z [{u['L']}]", "Bauteil"]
        t = _Tab(kopf, sk, rechts=tuple(range(0, len(kopf) - 2)))
        for hs in hot:
            ort = ", ".join(_z(0.0 if abs(c) < 1e-6 else c, "L") for c in hs["ort"])
            t.add(hs["nr"], _z(hs["vm"], "S") if hs["vm"] is not None else "–",
                  *([_z(hs["s1"], "S") if hs["s1"] is not None else "–"] if sprod else []),
                  *([fmt_zahl(hs["util"], 3)] if auslastung else []), ort, _e(hs["bauteil"] or "–"))
        o.append(t.html())
        nahzeilen("", hot)
    if sf_st:                                                    # BF4 (Anwenderwunsch): Sicherheit mit Nahaufnahmen
        o.append(bild("sf_krit_uebersicht", "Sicherheit gegen Fließen bzw. Bruch: Rahmen und Nummern der kritischen Stellen",
                      breite=int(bildbreite * 0.66)))
        o.append(stellenliste(sf_st, lambda hs: "S = " + fmt_zahl(hs["wert"], 3)))
        nahzeilen("sf_", sf_st)
    if not daten.get("nur_waerme"):                              # TM4: reine Temperaturrechnung hat weder Lager noch Kräfte
        o.append(h2("3.# Lagerreaktionen und Kräftebilanz"))
        if daten["lager"]:
            nm_ = u["Mn"] == "Nmm"                                   # BF4/N183: Momente in Nm wie die Eingabe
            um_, fm_ = ("Nm", 1e-3) if nm_ else (u["Mn"], 1.0)
            t = _Tab(["Lager", f"F<sub>x</sub> [{u['F']}]", f"F<sub>y</sub> [{u['F']}]", f"F<sub>z</sub> [{u['F']}]",
                      f"M<sub>x</sub> [{um_}]", f"M<sub>y</sub> [{um_}]", f"M<sub>z</sub> [{um_}]"], sk,
                     rechts=(1, 2, 3, 4, 5, 6), breiten=(22, 13, 13, 13, 13, 13, 13))
            from src.fenster.lagerfenster import RAUSCH, RAUSCH_HINWEIS
            null = False                                             # BF4: dieselbe 0-Regel wie in den Lagerfenstern (UB3)
            for r in daten["lager"]:
                gf = max([abs(c) for c in r["kraft"]] + [1e-30])
                gm = max([abs(c) for c in r["moment"]] + [gf * 1.0])
                kr = [0.0 if abs(c) < RAUSCH * gf else c for c in r["kraft"]]
                mo = [0.0 if abs(c) < RAUSCH * gm else c for c in r["moment"]]
                null = null or any(c == 0.0 and d != 0.0 for c, d in zip(kr + mo, list(r["kraft"]) + list(r["moment"])))
                t.add(_e(r["subtype"] or "Lager"),
                      *[kurz_zahl(UN.anzeige(c, "F")) for c in kr],
                      *[kurz_zahl(fm_ * UN.anzeige(c, "Mn")) for c in mo])
            o.append(t.html())
            o.append("<p>Momente um den Flächenschwerpunkt des Lagers." + (f" {RAUSCH_HINWEIS}." if null else "") + "</p>")
            if bilder.get("lager"):                                  # LR1: Fenster am Lager, wie im Programm eingeschaltet
                o.append(bild("lager", "Lagerreaktionen am Bauteil (Fenster am Lager, Linie zum Bezugspunkt)", breite=int(bildbreite * 0.7)))
            b = daten["bilanz"]
            pct = _e(fmt_prozent(b["abweichung_pct"]))
            if b.get("momente_text"):                                # EX2 (N172): Drehmoment-Last – Kräfte und Momente
                o.append(f"<p>Kräftebilanz (Momente um den Ursprung): {_e(b['momente_text'])}</p>")
            elif b.get("keine_last"):                                # EA1 (N75/N93): 0 N gegen 0 N ist keine Abweichung
                o.append("<p>Kräftebilanz: keine mechanische Last (aufgebrachte Kraft und Lagerreaktionen sind 0 N), daher "
                         "keine Abweichung.</p>")
            elif b.get("unbestimmt"):                                # Exact: Last als Druck, Schwerkraft oder Temperatur
                o.append(f'<p>Kräftebilanz: Reaktion ‖ΣF<sub>Lager</sub>‖ = {_z(b["reaktion"], "F")} {u["F"]}; ohne Abweichung, '
                         'weil die Last als Druck, Schwerkraft oder Temperatur wirkt.</p>')
            else:
                auf = ("Kraft an der Verschiebungsvorgabe" if b.get("art") == "verschiebung" else "aufgebracht")
                o.append(f'<p>Kräftebilanz: {auf} ‖F<sub>auf</sub>‖ = {_z(b["aufgebracht"], "F")} {u["F"]}, Reaktion '
                         f'‖ΣF<sub>Lager</sub>‖ = {_z(b["reaktion"], "F")} {u["F"]}, Abweichung '
                         f'‖F<sub>auf</sub> + ΣF<sub>Lager</sub>‖ / ‖F<sub>auf</sub>‖ = <b>{pct}</b></p>')
        else:
            if daten.get("teilergebnis"):                            # RW1 (N120): Teilergebnis – Kräfte stammen nicht aus der vollen Last
                o.append("<p>Lager- und Kontaktkräfte werden für ein Teilergebnis nicht ausgewiesen (Kräftebilanz unbestimmt): "
                         "die Rechnung wurde vor der vollen Last beendet.</p>")
            else:
                o.append("<p>Keine Lagerreaktionen vorhanden (kein festes Lager).</p>")
        if daten["schrauben"]:
            o.append(h2("3.# Schraubenkräfte"))
            t = _Tab(["Schraube", f"Kraft [{u['F']}]"], sk, rechts=(1,))
            for i, f in enumerate(daten["schrauben"]):
                t.add(i + 1, _z(f, "F"))
            o.append(t.html())
        if daten["kontaktkraefte"]:
            o.append(h2("3.# Kontaktkräfte"))
            # EX3 (Entscheid): Normalkraft (Summe) und resultierende Kontaktkraft wie in der Kontaktzeile
            t = _Tab(["Kontakt", f"Normalkraft (Summe) [{u['F']}]", f"resultierende Kontaktkraft [{u['F']}]",
                      f"Reibkraft [{u['F']}]", f"max. Kontaktdruck [{u['S']}]"], sk, rechts=(1, 2, 3, 4),
                     breiten=(10, 24, 24, 18, 24))
            for r in daten["kontaktkraefte"]:
                fr = r.get("resultant_force")                   # BF4: Schlüssel kann vorhanden, aber leer sein
                if fr is None:
                    fr = r.get("kraft_resultierende")
                t.add((r["index"] or 0) + 1, _z(r["normal_force"], "F"), _z(fr, "F") if fr is not None else "–",
                      _z(_reib_null(r["friction_force"], r["normal_force"]), "F"), _z(r["max_pressure"], "S"))
            o.append(t.html())
            if kd_st:                                            # BF4: Kontaktdruck mit Nahaufnahmen (Bauteil einzeln)
                satz = "Kontaktdruck an den höchsten Stellen: betroffenes Bauteil einzeln, übrige durchsichtig."
                pm = [r.get("max_pressure") for r in daten["kontaktkraefte"]]
                if any(x is None for x in pm):
                    satz += " Höchstwert nicht bestimmt – die Zahlen der Bilder nicht als Kennwert verwenden."
                elif kd_st[0]["wert"] > 1.02 * max(pm):
                    satz += (" Die Bilder zeigen Einzelwerte der Oberfläche, die Tabelle den geglätteten Höchstwert wie die "
                             "Kontaktzeile im Programm.")
                o.append(f"<p>{satz}</p>" + bild("kd_krit_uebersicht", "Kontaktdruck: Rahmen und Nummern der höchsten Stellen",
                                                  breite=int(bildbreite * 0.66)))
                o.append(stellenliste(kd_st, lambda hs: f"{_z(hs['wert'], 'S')} {u['S']}"))
                nahzeilen("kd_", kd_st)
    rc = daten["rechnung"]                                        # BF4: eine Zeile statt Tabelle
    o.append("<p><b>Rechnung:</b> " + ("konvergiert" if rc["konvergiert"] else "<b>NICHT konvergiert</b>")
             + f", {rc['iterationen']} Iterationen"
             + (f", Residuum {potenz(rc['residuum'])}" if rc["residuum"] is not None
                else ", Konvergenz je Inkrement durch CalculiX")
             + f", {rc['schritte']} Lastschritt(e), "
             + (fmt_zahl(rc["dauer_s"], 3) + " s" if rc["dauer_s"] is not None else "Zeit nicht erfasst") + ".</p>")
    if daten.get("waerme"):
        o += _html_temperatur(dict(daten, bildbreite_w=int(bildbreite * 0.66)), bilder, bild, h2, sk, u)
    if daten.get("praezise"):                                     # BF4: Exact-Angaben kurz bei den Ergebnissen (ohne Doppeltes)
        o += praezise_bloecke(daten["praezise"], bilder, einbetten, bildbreite, sk, schrift_pt, praez,
                              [b["name"] for b in daten["bauteile"]])

    # ------------------------------------------------------------------------------------------ 4
    o.append(h1("4 Nachweis"))
    if daten.get("nur_waerme"):
        o.append("<p>Kein Festigkeitsnachweis: reine Temperaturrechnung (ohne Lager und Lasten). Für Spannungen aus der "
                 "Wärmedehnung Lager setzen und neu rechnen.</p>")
    else:
        if rot:
            o.append(rot)
        ab = len(o)                                              # ab hier ein Block (kein Seitenumbruch zwischen Text und Tabelle)
        o.append(_NACHWEIS_TEXT)
        t = _Tab(["Bauteil", "Hypothese", f"σ<sub>max</sub> [{u['S']}]", f"Kennwert [{u['S']}]", "Auslastung [%]", "Sicherheit [-]",
                  "Ampel"], sk, rechts=(2, 3, 4, 5), breiten=(20, 17, 11, 13, 16, 13, 10))
        saetze = []
        for r in daten["nachweis"]:
            if r.get("re") is None:
                kn = "Zugfestigkeit R<sub>m</sub>" if r.get("brittle") else "Streckgrenze R<sub>e</sub>"
                t.add(_e(r["part"]), "–", "–", "–", "–", "–", "kein Nachweis")
                saetze.append(f'<b>{_e(r["part"])}</b>: kein Nachweis – für den Werkstoff ist keine {kn} hinterlegt.')
                continue
            sp = r["sf"]
            sp_t = fmt_zahl(sp, 3)
            stufe = ampel(sp)                                          # gleiche Stufen wie die Ampel im Fenster
            farbe = {"gruen": "#2e7d32", "gelb": "#f9a825", "rot": "#c62828"}[stufe]
            text = {"gruen": "grün", "gelb": "gelb", "rot": "rot"}[stufe]
            t.add(_e(r["part"]), "σ<sub>1</sub> gegen R<sub>m</sub>" if r["brittle"] else "σ<sub>vM</sub> gegen R<sub>e</sub>",
                  _z(r["vm_max"], "S"), _z(r["re"], "S"), fmt_zahl(r["util"], 3), sp_t + (" (gekappt)" if sp >= 10 else ""),
                  f'<font color="{farbe}">●</font> {text}')
            sig = "σ<sub>1,max</sub>" if r["brittle"] else "σ<sub>vM,max</sub>"
            kw = "R<sub>m</sub>" if r["brittle"] else "R<sub>e</sub>"
            saetze.append(                                            # BF4: Rechnung mit Zahlen und Ergebnis in einer Zeile
                f'<b>{_e(r["part"])}</b>: Auslastung = 100 % · {sig} / {kw} = 100 % · {_z(r["vm_max"], "S")} / '
                f'{_z(r["re"], "S")} = <b>{fmt_zahl(r["util"], 3)} %</b>; Sicherheit '
                f'{"gegen Bruch" if r["brittle"] else "gegen Fließen"} S = {kw} / {sig} = <b>{sp_t}</b>'
                + (" (gekappt bei 10)" if sp >= 10 else ""))
        o.append(t.html() if daten["nachweis"] else "<p>Keine Bauteile ausgewertet.</p>")
        if any(r.get("brittle") and r.get("re") is not None for r in daten["nachweis"]):
            o.append("<p>Spröde Werkstoffe: nur die Zugseite (σ<sub>1</sub> gegen R<sub>m</sub>) nachgewiesen, keine Druckfestigkeit hinterlegt.</p>")
        qs = {r.get("quelle") or ("Netzknoten" if praez else "Voxelknoten") for r in daten["nachweis"] if r.get("re") is not None}
        if len(qs) == 1:                                           # G2: Quelle der größten Spannung nennen (gleich wie Ampel und Baum)
            o.append(f"<p>Quelle der größten Spannung: {_e(next(iter(qs)))} (wie Ampel im Fenster und Abschnitt 3).</p>")
        if saetze:
            o.append("<p>" + "<br>".join(saetze) + "</p>")
        else:
            o.append("<p>Für kein Bauteil ist ein Festigkeitskennwert hinterlegt – kein Nachweis möglich.</p>")
        o[ab:] = ["\n".join(o[ab:])]

    # ------------------------------------------------------------------------------------------ 5 (BF4: höchstens ½ Seite)
    klein = f"font-size:{max(7, schrift_pt - 2)}pt;"
    ab5 = len(o)                                                 # Abschnitt 5 bleibt zusammen (keine Seite nur mit Resten)
    o.append(h1("5 Verlässlichkeit"))
    alle = alle_hinweise(daten)                                   # BF4/N184: alle Hinweise an dieser einen Stelle
    stufen = {"fehler": "Fehler", "warnung": "Warnung", "hinweis": "Hinweis", "info": "Hinweis", None: "Hinweis"}
    if alle:
        def lesbar(t):                                            # Komma; Formelzeichen aus Warntexten tiefgestellt
            return _e(komma(t)).replace("σ_vM", "σ<sub>vM</sub>").replace("p_max", "p<sub>max</sub>")
        lang = len(alle) > 3                                      # viele Hinweise: je Eintrag kürzer (½ Seite)
        o.append(f'<p style="{klein if lang else ""}">' + "<br>".join(
            f'<b>{stufen.get(h.get("level"), _e(h.get("level")))}: {lesbar(h.get("title"))}</b>'
            + (f' – {lesbar(_kurz(h.get("text"), (170 if h.get("level") in ("fehler", "warnung") else 120) if lang else 230))}'
               if h.get("text") else "") for h in alle) + "</p>")
    else:
        o.append("<p>Keine Hinweise.</p>")
    ks = daten["konvergenz"]
    wer = " (Referenzlauf Rapid)" if praez else ""
    if not ks:
        o.append(f"<p><b>Konvergenzstudie:</b> Nicht durchgeführt – wie stark die Werte vom Netz abhängen, ist offen.</p>")
    else:
        o.append(f"<p><b>Konvergenzstudie{wer}:</b> " + "; ".join(
            f"Stufe {i + 1}: Auflösung {s.get('aufloesung')}, {s.get('voxel')} Voxel, Kante {_z(s.get('kante_mm'), 'L')} {u['L']}, "
            f"{fmt_zahl(s.get('dauer_s'), 3)} s{'' if s.get('konvergiert') else ', NICHT konvergiert'}"
            for i, s in enumerate(ks["stufen"])) + "</p>")
        from src.postprocessing.konvergenz import EINSTUFUNG_TEXT
        t = _Tab(["Größe", "Werte (grob → fein)", "Einstufung"], sk)
        for g in ks["groessen"]:
            t.add(_e(g["name"]), _e("; ".join(fmt_zahl(v, 5) for v in g["werte"])),
                  _e(EINSTUFUNG_TEXT.get(g["einstufung"], g["einstufung"])))
        o.append(t.html())
        if ks.get("empfehlung"):
            o.append(f'<p>Empfehlung: {_e(ks["empfehlung"].get("text"))}</p>')
    grenzen = []
    if not praez:
        grenzen += ["linear-elastisch, kleine Verformungen, keine Plastizität und kein Beulen",
                    "gekrümmte Ränder sind im Voxelnetz als Treppe angenähert",
                    "Spitzen an Punktlasten, Lagerrändern und scharfen Kanten sind nicht netzkonvergent"]
        if daten["kontakte"]:
            grenzen.append("Kontakt und Reibung sind eine Näherung")
        o.append(f'<p style="{klein}"><b>Grenzen des Verfahrens:</b> {_e("; ".join(grenzen))}.</p>')
    if daten.get("praezise"):
        o.append(f'<p style="{klein}"><b>Grenzen der Exact-Rechnung:</b> {_e(_grenzen_praezise_kurz(daten["praezise"]))}</p>')
    v = daten["validierung"]
    if not v.get("verfuegbar"):
        stand = "Die Validierung des Programms ist im Handbuch beschrieben (Validierung siehe Handbuch)."
    else:
        from src.version import PROGRAMM_VERSION
        gleich = str(v["version"]) == str(PROGRAMM_VERSION)
        stand = (f'Letzte vollständige Prüfung des Programms: {_e(v["datum"])}, Programmversion {_e(v["version"])}, '
                 f'{v["faelle"]} Fälle, {v["n_ok"]} von {v["n_all"]} Messgrößen innerhalb der Toleranz.'
                 + ("" if gleich else f' Dieser Bericht wurde mit Programmversion {_e(PROGRAMM_VERSION)} erstellt.'))
    o.append(f'<p style="{klein}"><b>Validierungsstand:</b> {stand}</p>')
    formel = ("σ<sub>vM</sub> = √(σ<sub>xx</sub>² + σ<sub>yy</sub>² + σ<sub>zz</sub>² − σ<sub>xx</sub>σ<sub>yy</sub> − "
              "σ<sub>yy</sub>σ<sub>zz</sub> − σ<sub>zz</sub>σ<sub>xx</sub> + 3(τ<sub>xy</sub>² + τ<sub>yz</sub>² + τ<sub>xz</sub>²)); "
              "Hauptspannungen σ<sub>1</sub> ≥ σ<sub>2</sub> ≥ σ<sub>3</sub> = Eigenwerte des Spannungstensors.")
    if ks:
        formel += (" Konvergenz: r = h<sub>grob</sub> / h<sub>fein</sub>; p = ln((f<sub>3</sub> − f<sub>2</sub>)/(f<sub>2</sub> − "
                   "f<sub>1</sub>)) / ln r; f<sub>ext</sub> = f<sub>1</sub> + (f<sub>1</sub> − f<sub>2</sub>)/(r<sup>p</sup> − 1); "
                   "GCI = F<sub>s</sub> · |(f<sub>2</sub> − f<sub>1</sub>)/f<sub>1</sub>| / (r<sup>p</sup> − 1), F<sub>s</sub> = "
                   "1,25 (drei Stufen) bzw. 3 (zwei Stufen).")
    o.append(f'<p style="{klein}"><b>Formeln:</b> {formel}</p>')
    from src import haftung                                       # LZ3: voller Text aus einer Quelle, klein gesetzt
    o.append(f'<p style="{klein}"><b>Haftungsausschluss:</b> ' + " ".join(_e(t) for t in haftung.text()["absaetze"]) + "</p>")
    o[ab5:] = ["\n".join(o[ab5:])]
    o.append("</body></html>")

    zaehler = {}                                                  # BF4/N150: Unterabschnitte lückenlos nummerieren
    for i, frag in enumerate(o):
        m = re.search(r"(<h2[^>]*>)([1-3])\.# ", frag)
        if m:
            zaehler[m.group(2)] = zaehler.get(m.group(2), 0) + 1
            o[i] = frag[:m.start()] + f"{m.group(1)}{m.group(2)}.{zaehler[m.group(2)]} " + frag[m.end():]
    return o if als_liste else "\n".join(o)


def _kurz(text, zeichen=150):
    """Hinweistext auf den ersten Satz bzw. Teilsatz kürzen (BF4, höchstens `zeichen`); der volle Wortlaut steht im Programm.
    Zahlen wie „21,6“ oder „z. B.“ zählen nicht als Satzende."""
    t = " ".join(str(text or "").split())
    t = re.split(r"(?<=[a-zäöüß\)\]%“][.!?]) (?=[A-ZÄÖÜ„])", t)[0]
    for trenner in ("; ", ": "):                                  # nur dort teilen, wo davor schon eine Aussage steht
        if len(t) > zeichen and trenner in t[40:zeichen]:
            t = t[:t.index(trenner, 40)] + "."
    if len(t) > zeichen:
        t = t[:zeichen].rsplit(" ", 1)[0] + " …"
    return t


def alle_hinweise(daten):
    """BF4/N184: Hinweise der Rechnung, der Modellprüfung und der Exact-Rechnung in einer Liste, ohne Doppelte, Fehler zuerst.
    Im Modus Exact entfallen Angaben zum Voxelnetz (N145)."""
    praez = daten.get("modus") == "praezise"
    alle = [dict(h) for h in daten["hinweise"]]
    alle += [{"level": p["level"], "title": p["title"], "text": p["text"]} for p in (daten["pruefung"] or [])
             if "Rechendauer" not in str(p.get("title"))]                    # Schätzung vor der Rechnung, danach ohne Aussage
    if daten["pruefung"] is None:
        alle.append({"level": "hinweis", "title": "Modellprüfung", "text": f'nicht möglich: {daten.get("pruefung_fehler")}'})
    if praez:
        alle = [h for h in alle if "Voxel" not in f'{h.get("title")} {h.get("text")}']
    for h in (daten.get("praezise") or {}).get("hinweise") or []:
        titel, _, text = str(h).partition(":")
        if not text or len(titel) > 80:
            titel, text = "Exact-Rechnung", str(h)
        alle.append({"level": "warnung" if any(w in str(h) for w in ("unzuverlässig", "Teilergebnis", "nicht konvergiert"))
                     else "hinweis", "title": titel.strip(), "text": text.strip()})
    out, gesehen = [], set()
    for h in alle:
        key = (str(h.get("title")).strip().lower(), " ".join(str(h.get("text")).split())[:60].lower())
        if key not in gesehen:
            gesehen.add(key)
            out.append(h)
    rang = {"fehler": 0, "warnung": 1}
    return sorted(out, key=lambda x: rang.get(x.get("level"), 2))


# ----------------------------------------------------------------------------------------------- angepasster Bericht
def _html_temperatur(daten, bilder, bild, h2, sk, u):
    """TM4: Abschnitt „3.7 Temperatur“ (Wärmerechnung, beide Modi): Wärme-Randbedingungen, Bilder Temperatur und
    Wärmestrom, kleinste/größte Werte, Wärmebilanz, Fugen. Rückgabe: Liste der HTML-Teile."""
    from src.postprocessing.waermebilanz import WARN_PROZENT, fugen_zeilen, grenz_zeilen
    w = daten["waerme"]
    o = [h2("3.# Temperatur")]
    bez = w.get("bezug")
    o.append("<p>Stationäre Wärmeleitung mit den Randbedingungen aus Abschnitt 2"
             + (f"; Bezugstemperatur {fmt_zahl(bez, 4)} °C" if bez is not None else "")
             + (". Die Wärmedehnung α·(T − T<sub>Bezug</sub>) steckt in Verformung, Dehnung und Spannung (einseitig gekoppelt)."
                if not w["nur_waerme"] else ". Nur Temperatur (keine Lager und Lasten, keine Mechanik).")
             + "</p>")
    if w.get("quellen"):                                        # TM6: Wärmequellen im Bauteil
        o.append("<p>Wärmequellen im Bauteil (gleichmäßig über das Volumen): "
                 + "; ".join(f"{_e(n)}: {fmt_zahl(v, 4)} W" for n, v in w["quellen"]) + ".</p>")
    for name, text in (("erg_temp", "Temperatur in °C"), ("erg_waerme", "Wärmestromdichte (Betrag) in W/m²")):
        if name in bilder:
            o.append(bild(name, text + " (Flaggen: größter und kleinster Wert)", breite=int(daten.get("bildbreite_w") or 600)))
    zeilen = []
    for text, e, einheit in (("Größte Temperatur", w.get("t_max"), "°C"), ("Kleinste Temperatur", w.get("t_min"), "°C"),
                             ("Größte Wärmestromdichte", w.get("q_max"), "W/m²")):
        if e:
            zeilen.append((text, e, einheit))
    if zeilen:
        t = _Tab(["Größe", "Wert", "Einheit", f"Ort x, y, z [{u['L']}]", "Bauteil"], sk, rechts=(1,))
        for text, e, einheit in zeilen:
            ort = ", ".join(_z(0.0 if abs(c) < 1e-6 else c, "L") for c in e["ort"])
            t.add(_e(text), f'<b>{fmt_zahl(e["wert"], 5)}</b>', einheit, ort, _e(e["bauteil"] or "–"))
        o.append(t.html())
    wb = w.get("bilanz")
    if wb and wb.get("zeilen"):
        o.append("<p><b>Wärmebilanz</b> (+ = zugeführt, − = abgeführt):</p>")
        t = _Tab(["Fläche / Randbedingung", "Wärmestrom [W]"], sk, rechts=(1,))
        for z in wb["zeilen"]:
            t.add(_e(z["anzeige"]), "nicht bestimmt" if z["watt"] is None else f'{z["watt"]:+.4g}'.replace(".", ","))
        t.add("<b>Summe zugeführt</b>", f'<b>{wb["zugefuehrt_w"]:.4g}</b>'.replace(".", ","))
        t.add("<b>Summe abgeführt</b>", f'<b>{wb["abgefuehrt_w"]:.4g}</b>'.replace(".", ","))
        t.add("Abweichung", f'{potenz(wb["abweichung_prozent"], 2)} %')
        o.append(t.html())
        if wb["abweichung_prozent"] >= WARN_PROZENT:
            o.append(f"<p><b>Achtung:</b> die Bilanz weicht um {wb['abweichung_prozent']:.2g} % ab (ab {WARN_PROZENT:g} % auffällig) – "
                     "meist ein zu grobes Netz an Flächen mit großem Temperaturgefälle; mit feinerem Netz nachrechnen.</p>")
        gz = grenz_zeilen(wb)
        if gz:                                                  # TM6: Temperatur über der Werkstoffgrenze
            o.append("<p><b>Achtung – Werkstoffgrenze überschritten:</b> die Kennwerte des Werkstoffs gelten dort nicht mehr.</p>")
            t = _Tab(["Bauteil / Grenze", "Temperatur und Ort"], sk)
            for text, wert in gz:
                t.add(_e(text), _e(wert))
            o.append(t.html())
        fz = fugen_zeilen(wb)
        if fz:
            o.append("<p><b>Wärmeübergang an Fugen</b> (Wärme zwischen Bauteilen, innerer Strom – nicht in der Summe):</p>")
            t = _Tab(["Fuge", "Wärmestrom und Temperaturen"], sk)
            for text, wert in fz:
                t.add(_e(text), _e(wert))
            o.append(t.html())
    return o


def _komma_text(t):
    from src.ui.anzeige_komma import komma
    return komma(t)


def _bild_tag(bilder, name, unterschrift, breite, einbetten):
    pfad = bilder.get(name)
    if not pfad or not os.path.isfile(pfad):
        return ""
    if einbetten:
        with open(pfad, "rb") as f:
            src = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    else:
        src = name
    return f'<p align="center"><img src="{src}" width="{int(breite)}"><br><i>{_e(unterschrift)}</i></p>'


def _bloecke_groessen(f, bilder, einbetten, bildbreite, skala, schrift_pt):
    """Blöcke des angepassten Berichts für einen Lastfall: je gewählter Größe Überschrift, Extremwerte, Übersicht mit Rahmen, Tabelle
    der kritischen Stellen und Nahaufnahmen (oder ein Bild mit Min/Max-Flaggen, wenn keine Stelle gefunden wurde)."""
    uL = UN.einheit("L")
    pre = f["praefix"]
    zu = f.get("zusatz", "")                                     # BF4/N190: Lastfall (mit Werkstoff) in jeder Bildunterschrift
    bl = []
    for i, g in enumerate(f["daten"]["groessen"] or []):
        feld = g["feld"]
        art = UN.feld_art(feld)
        einh = UN.feld_einheit(feld)
        einh_k = "" if einh in ("-", "") else einh
        name = UN.feld_anzeigename(feld)

        def ort(o):
            return ", ".join(_z(0.0 if abs(c) < 1e-6 else c, "L") for c in o)

        def wert(x):
            return fmt_zahl(UN.anzeige(x, art) if art else x, 4)
        bl.append(f'<h2 style="font-size:{schrift_pt + 2}pt;">3.# {_e(name)}</h2>')
        kopf = (f'<p>Größter Wert <b>{wert(g["max"]["wert"])}</b> {_e(einh_k)} bei ({ort(g["max"]["ort"])}) {uL}, '
                f'Bauteil {_e(g["max"]["bauteil"] or "–")}; kleinster Wert <b>{wert(g["min"]["wert"])}</b> {_e(einh_k)} bei '
                f'({ort(g["min"]["ort"])}) {uL}, Bauteil {_e(g["min"]["bauteil"] or "–")} (unverformte Lage).</p>')
        hot = (f.get("hots") or {}).get(feld) or []
        if hot and f"{pre}g{i}_krit_uebersicht" in bilder:
            kopf += _bild_tag(bilder, f"{pre}g{i}_krit_uebersicht", f"{name}: Übersicht mit Rahmen und Min/Max-Flaggen{zu}",
                              bildbreite * 0.72, einbetten)
            bl.append(kopf)
            t = _Tab(["Nr.", f"Wert [{_e(einh_k or '–')}]", f"Ort x, y, z [{uL}]", "Bauteil"], skala, rechts=(0, 1))
            for hs in hot:
                t.add(hs["nr"], wert(hs["wert"]), ort(hs["ort"]), _e(hs["bauteil"] or "–"))
            bl.append(t.html())
            zellen = [_bild_tag(bilder, f"{pre}g{i}_krit_{hs['nr']}", f"Stelle {hs['nr']}{zu}", bildbreite * (0.6 if len(hot) == 1 else 0.46), einbetten)
                      for hs in hot]
            if len(zellen) == 1:
                bl.append(zellen[0])
            for j in range(0, len(zellen) if len(zellen) > 1 else 0, 2):
                paar = zellen[j:j + 2] + [""] * (2 - len(zellen[j:j + 2]))
                bl.append('<p style="margin:0; font-size:4pt;">&nbsp;</p><table width="100%" cellspacing="0" cellpadding="0"><tr>'
                          + "".join(f'<td width="50%" align="center">{c}</td>' for c in paar) + "</tr></table>")
        else:
            bl.append(kopf + _bild_tag(bilder, f"{pre}g{i}", f"{name} (Flaggen: Größt- und Kleinstwert){zu}", bildbreite * 0.66, einbetten))
    return bl


def html_benutzer(faelle, bilder, einbetten=True, bildbreite=900, skala=1.0, schrift_pt=10, als_liste=False):
    """Angepasster Bericht: die Abschnitte 1, 2, 5 des Standardberichts (aus dem ersten Lastfall), dazu je Lastfall „3 Ergebnisse“
    mit den gewählten Größen (Übersicht, Tabelle und Nahaufnahmen der schlimmsten Stellen je Größe) und „4 Nachweis“. Bei mehreren
    Lastfällen tragen die Kapitel den Buchstaben des Lastfalls (3A, 4A, 3B …). `faelle`: [{nr, titel, daten, hots, praefix, faktor}]."""
    mehrere = len(faelle) > 1
    d0 = dict(faelle[0]["daten"])
    d0["verformung"] = faelle[0].get("faktor")
    if mehrere:
        d0["lastfall"] = "Lastfälle: " + "; ".join(f["titel"] for f in faelle)
        d0["lastfall_nr"] = None
        d0["ohne_wirkt"] = True
        d0["bild_zusatz"] = None
        for feld in ("hinweise", "pruefung"):                    # BF4/N184: Hinweise aller Lastfälle an der einen Stelle,
            nach = {}                                             # gleiche Überschrift nur einmal (mit den Lastfällen)
            for f in faelle:
                for x in f["daten"].get(feld) or []:
                    e = nach.setdefault((x.get("level"), x.get("title")), [dict(x), []])
                    nr_ = str(f["nr"])
                    if nr_ not in e[1]:
                        e[1].append(nr_)
            d0[feld] = [dict(x, title=f'{x.get("title")} (Lastfall {", ".join(nr_)})') for x, nr_ in nach.values()]
        d0["teilergebnis"] = any(f["daten"].get("teilergebnis") for f in faelle)
        d0["rechnung"] = dict(d0["rechnung"], konvergiert=all(f["daten"]["rechnung"]["konvergiert"] for f in faelle))
        pz = [f["daten"].get("praezise") for f in faelle if f["daten"].get("praezise")]
        if pz:
            d0["praezise"] = dict(d0.get("praezise") or pz[0], hinweise=[h for p_ in pz for h in p_.get("hinweise") or []])
    b0 = {}
    if bilder.get(faelle[0]["praefix"] + "gesamt"):             # BF4: auch unter dem Namen „gesamt“ (sonst leeres Bild im PDF)
        bilder.setdefault("gesamt", bilder[faelle[0]["praefix"] + "gesamt"])
        b0["gesamt"] = bilder["gesamt"]
    if not mehrere:
        b0.update({k: v for k, v in bilder.items() if k.startswith("rb_")})
    elif all(f.get("gleiche_lasten") for f in faelle):           # BF4: gleiche Lasten → Bilder einmal in Abschnitt 2
        pre0 = faelle[0]["praefix"]
        for k, v in list(bilder.items()):
            if k.startswith(pre0 + "rb_"):
                bilder.setdefault(k[len(pre0):], v)
                b0[k[len(pre0):]] = v
    kw = dict(einbetten=einbetten, bildbreite=bildbreite, skala=skala, schrift_pt=schrift_pt, als_liste=True)
    teile0 = html(d0, b0, **kw)

    def finde(teile, marke):
        return next(i for i, t in enumerate(teile) if t.lstrip().startswith("<h1") and marke in t)

    i3, i5 = finde(teile0, ">3 Ergebnisse<"), finde(teile0, ">5 Verlässlichkeit<")
    mitte = []
    for ix, f in enumerate(faelle):
        d = dict(f["daten"])
        d["verformung"] = f.get("faktor")
        d["ohne_wirkt"] = True
        if mehrere:
            d["bild_zusatz"] = f["titel"]
        t = html(d, {}, **kw)
        j3, j5 = finde(t, ">3 Ergebnisse<"), finde(t, ">5 Verlässlichkeit<")
        sek = t[j3:j5]
        eigene = _bloecke_groessen(dict(f, zusatz=f" – {f['titel']}" if mehrere else ""), bilder, einbetten, bildbreite, skala,
                                   schrift_pt)
        if mehrere and not f.get("gleiche_lasten"):               # Lasten und Lager dieses Lastfalls (gleiche stehen in 2)
            rb = [_bild_tag(bilder, k, f"Randbedingungen im {f['titel']}", bildbreite * 0.55, einbetten)
                  for k in sorted(bilder) if k.startswith(f["praefix"] + "rb_")]
            eigene = [x for x in rb if x] + eigene
        sek = [sek[0]] + eigene + sek[1:]
        buchstabe = "ABCDEFGHIJKLMNOP"[ix % 16] if mehrere else ""
        zaehler = 0
        neu_sek = []
        for frag in sek:
            kopfzeile = frag.lstrip().startswith(("<h1", "<h2"))
            if kopfzeile and mehrere:
                frag = re.sub(r">([34])(\.\d+|\.#)? ", lambda m: f">{m.group(1)}{buchstabe}{m.group(2) or ''} ", frag, count=1)
                if frag.lstrip().startswith("<h1"):
                    frag = frag.replace("</h1>", f" – {_e(f['titel'])}</h1>", 1)
            neu_sek.append(frag)
        # Unterkapitel von Kapitel 3 fortlaufend nummerieren (eigene Größen und Standardblöcke)
        out_sek = []
        for frag in neu_sek:
            def num(m):
                nonlocal zaehler
                zaehler += 1
                return f">3{buchstabe}.{zaehler} "
            if re.search(r"<h2[^>]*>3[A-P]?(\.\d+|\.#) ", frag):
                frag = re.sub(r">3[A-P]?(\.\d+|\.#) ", num, frag, count=1)
            out_sek.append(frag)
        if ix:                                                   # BF4: Erklärsatz des Nachweises nur beim ersten Lastfall
            out_sek = [x.replace(_NACHWEIS_TEXT + "\n", "") for x in out_sek]
        mitte.extend(out_sek)
    teile = teile0[:i3] + mitte + teile0[i5:]
    return teile if als_liste else "\n".join(teile)


def erstelle_benutzer(fenster, pfad_pdf, groessen=None, lastfaelle=None, nahaufnahmen=True, verformung="wahr", fortschritt=None,
                      html_daneben=True, bilder_ordner=None):
    """Angepasster Rechenbericht: gewählte Ergebnisgrößen (Namen wie in der Ergebnisart-Auswahl; Verschiebung ist immer dabei), gewählte
    Lastfälle (Nummern, None = alle), je Größe die Übersicht mit Rahmen und Nahaufnahmen der schlimmsten Stellen (`nahaufnahmen`),
    Verformung in den Bildern (`verformung`: "wahr" = nicht überhöht (Standard), "auto", "fenster" oder ein Faktor). Rückgabe wie `erstelle`."""
    import tempfile
    t0 = time.time()
    groessen = [VERSCHIEBUNG] + [g for g in (groessen or [VM]) if g != VERSCHIEBUNG]
    faelle_res = ({k: None for k in fenster.praezise_ergebnis.lastfaelle} if _praez(fenster)
                  else getattr(fenster, "load_case_results", None) or {})
    ks = sorted(faelle_res) if len(faelle_res) > 1 else [None]
    if lastfaelle and ks != [None]:
        ks = [k for k in ks if k in set(int(x) for x in lastfaelle)] or ks
    combo = fenster.load_case_combo
    idx_alt = combo.currentIndex()
    dpi = 150
    breite_px = (210 - 38) / 25.4 * 96
    faelle, bi_alle = [], {}
    with tempfile.TemporaryDirectory(prefix="bericht_") as tmp:
        try:
            for k in ks:
                if k is not None:
                    combo.setCurrentIndex(combo.findData(k))        # zeigt den Lastfall (wie die Auswahl im Fenster)
                d = sammle(fenster, groessen=groessen)             # wirft BerichtFehler bei fehlendem/veraltetem Ergebnis
                pre = f"lf{k}_" if len(ks) > 1 else ""
                hots = {}
                bi = bilder(fenster, bilder_ordner or tmp, fortschritt, groessen=groessen, nahaufnahmen=nahaufnahmen, praefix=pre,
                            hots_out=hots, verformung=verformung)
                bi_alle.update(bi)
                titel = fenster._load_case_title(k) if k is not None else ""
                if k is not None and d.get("materialstudie"):       # BF4/N190: Werkstoff steht in jeder Unterschrift
                    from src import materialstudie as _MS
                    wk = [_MS.name(fenster._lastfall_werkstoff(k, i)) for i in range(max(len(fenster.cad_parts), 1))]
                    titel = f"Lastfall {k} – " + (wk[0] if len(set(wk)) == 1 else "; ".join(wk))
                titel = _komma_text(titel)
                gleich = k is not None and all(len({fenster._wert_text(b, n) for n in ks}) == 1 for b in fenster.bcs
                                               if b.get("type") in fenster.LOAD_TYPES)
                faelle.append({"nr": k, "titel": titel, "daten": d, "gleiche_lasten": gleich,
                               "hots": {x: y for x, y in hots.items() if not x.startswith("_")}, "praefix": pre,
                               "faktor": hots.get("_faktor")})
        finally:
            if idx_alt >= 0 and combo.currentIndex() != idx_alt:
                combo.setCurrentIndex(idx_alt)
                try:                                                # das Umschalten des Lastfalls baut Min/Max-Fähnchen u. ä. nicht wieder auf
                    fenster._refresh_result_overlays()
                except Exception:                                  # noqa: BLE001
                    pass
        text = html_benutzer(faelle, bi_alle, einbetten=False, bildbreite=int(breite_px), skala=dpi / 96.0, als_liste=True)
        projekt = faelle[0]["daten"]["projekt"]
        seiten = schreibe_pdf(text, bi_alle, pfad_pdf, titel=f"Rechenbericht – {projekt}", dpi=dpi)
        out = {"pdf": pfad_pdf, "seiten": seiten, "html": None, "bilder": len(bi_alle), "lastfaelle": [f["nr"] for f in faelle]}
        if html_daneben:
            out["html"] = schreibe_html(html_benutzer(faelle, bi_alle, einbetten=True, bildbreite=900),
                                        os.path.splitext(pfad_pdf)[0] + ".html")
    out["dauer_s"] = time.time() - t0
    out["groesse_b"] = os.path.getsize(pfad_pdf)
    return out


# ----------------------------------------------------------------------------------------------- Ausgabe
def schreibe_html(text, pfad):
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(text)
    return pfad


def _schrift():
    """Schriftfamilie für das PDF. Ohne Bildschirm (Qt „offscreen“, Skripte und Tests) kennt Qt keine Systemschriften und
    setzt nur Kästchen – dann wird eine Schrift aus dem Windows-Schriftordner (sonst gängige Linux-Ordner) geladen."""
    from PySide6.QtGui import QFontDatabase
    fam = QFontDatabase.families()
    if fam:
        return "Arial" if "Arial" in fam else fam[0]
    kandidaten = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", n)
                  for n in ("arial.ttf", "segoeui.ttf", "calibri.ttf")]
    kandidaten += ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"]
    for k in kandidaten:
        if os.path.isfile(k):
            fid = QFontDatabase.addApplicationFont(k)
            if fid >= 0 and QFontDatabase.applicationFontFamilies(fid):
                return QFontDatabase.applicationFontFamilies(fid)[0]
    return "Arial"


_H1_UMBRUCH_REST = 1.0 / 3.0     # Hauptkapitel beginnen nur dann eine neue Seite, wenn weniger als ⅓ Seite frei ist


def _seiten_planen(fragmente, mass, hoehe, luecke, rest=0.97, unten=None, mindest=0.45):
    """Seitenumbrüche vor Blöcken, die nicht mehr auf die Seite passen: Überschriften bleiben beim folgenden Block, ein Bild bleibt
    bei seiner Unterschrift, eine Tabellenzeile mit Bildern wird nicht geteilt. Hauptabschnitte (h1 mit page-break-before) beginnen
    immer eine neue Seite. Blöcke höher als eine Seite fließen wie sonst. Rückgabe: Fragmente mit eingefügten Umbruchmarken.
    BF4: `unten(teile)` liefert die Unterkante im echt umbrochenen Dokument; damit wird statt geschätzt gemessen: umgebrochen
    wird nur, wenn der Block über die Seitengrenze ginge UND die Seite schon zu mehr als `mindest` gefüllt ist (so entsteht
    keine fast leere Seite)."""
    def ueberschrift(f):
        return f.lstrip().startswith(("<h1", "<h2"))

    einheiten, i = [], 0
    while i < len(fragmente):
        j = i
        while ueberschrift(fragmente[j]) and j + 1 < len(fragmente):
            j += 1
        einheiten.append(fragmente[i:j + 1])
        i = j + 1
    out, y = [], 0.0
    umbruch = '<p style="page-break-before:always; margin:0; font-size:1pt;">&nbsp;</p>'
    if unten is not None:
        y0 = 0.0
        for e in einheiten:
            h = sum(mass(f) + luecke for f in e)
            y1 = unten(out + e)
            seite = int(y0 // hoehe)
            if int(max(y1 - 1.0, 0.0) // hoehe) > seite and h < hoehe * rest and y0 - seite * hoehe > mindest * hoehe:
                e = [umbruch + e[0]] + e[1:]
                y1 = unten(out + e)
            out.extend(e)
            y0 = y1
        return out
    for e in einheiten:
        h = sum(mass(f) + luecke for f in e)
        neu_seite = "page-break-before:always" in e[0]
        if neu_seite and 0 < y < hoehe * (1.0 - _H1_UMBRUCH_REST):       # BR1/R2: genug Platz übrig → ohne Umbruch weiter
            e = [e[0].replace("page-break-before:always;", "", 1)] + e[1:]
            neu_seite = False
            if y + h > hoehe * rest and h < hoehe * rest:                 # …aber der Block passt nicht mehr → normale Regel
                e = [umbruch + e[0]] + e[1:]
                y = 0.0
        elif neu_seite:
            y = 0.0
        elif y > 0 and (y + h > hoehe * rest and (h < hoehe * rest or y > 0.6 * hoehe)):
            e = [umbruch + e[0]] + e[1:]
            y = 0.0
        y += h
        if y > hoehe:
            y = y % hoehe
        out.extend(e)
    return out


def schreibe_pdf(text, bilder, pfad, titel="Rechenbericht", dpi=150):
    """HTML (ohne eingebettete Bilder, `src` = Bildname) → A4-PDF mit Kopf und Seitenzahl. `text` ist ein String oder die Liste der
    Blöcke von `html(..., als_liste=True)` (dann werden die Seitenumbrüche geplant). Rückgabe: Seitenzahl."""
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, QUrl
    from PySide6.QtGui import QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
    w = QPdfWriter(pfad)
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    w.setResolution(int(dpi))
    w.setTitle(titel)
    mm = dpi / 25.4
    links, oben, rechts, unten = 20 * mm, 22 * mm, 18 * mm, 20 * mm
    inhalt = QRectF(links, oben, w.width() - links - rechts, w.height() - oben - unten)
    familie = _schrift()
    bildobjekte = {name: QImage(p) for name, p in bilder.items()}

    def neues_dokument():
        d = QTextDocument()
        d.documentLayout().setPaintDevice(w)
        d.setDefaultFont(QFont(familie, 10))
        d.setDocumentMargin(0)
        for name, im in bildobjekte.items():
            d.addResource(QTextDocument.ImageResource, QUrl(name), im)
        return d

    if isinstance(text, (list, tuple)):
        kopf, *koerper, ende = text

        def mass(frag):
            d = neues_dokument()
            d.setTextWidth(inhalt.width())
            d.setHtml(kopf + frag + ende)
            return float(d.size().height())

        def unterkante(teile):                                    # BF4: Unterkante des letzten Inhalts im umbrochenen Dokument
            d = neues_dokument()
            d.setPageSize(QSizeF(inhalt.width(), inhalt.height()))
            d.setHtml("\n".join([kopf] + list(teile) + [ende]))
            d.setPageSize(QSizeF(inhalt.width(), inhalt.height()))
            b = d.lastBlock()
            while b.previous().isValid() and not b.text().strip():
                b = b.previous()
            return float(d.documentLayout().blockBoundingRect(b).bottom())

        text = "\n".join([kopf] + _seiten_planen(koerper, mass, inhalt.height(), 3.0 * dpi / 96.0, unten=unterkante) + [ende])
    doc = neues_dokument()
    doc.setPageSize(QSizeF(inhalt.width(), inhalt.height()))
    doc.setHtml(text)
    doc.setPageSize(QSizeF(inhalt.width(), inhalt.height()))
    seiten = max(1, doc.pageCount())
    from src import haftung
    fuss_hinweis = haftung.kurz()
    p = QPainter(w)
    fuss = QFont(familie, 8)
    for i in range(seiten):
        if i:
            w.newPage()
        p.save()
        p.translate(inhalt.left(), inhalt.top() - i * inhalt.height())
        doc.drawContents(p, QRectF(0, i * inhalt.height(), inhalt.width(), inhalt.height()))
        p.restore()
        p.setFont(fuss)
        p.setPen(Qt.darkGray)
        kopf_r = QRectF(links, 10 * mm, inhalt.width(), 8 * mm)
        p.drawText(kopf_r, int(Qt.AlignLeft | Qt.AlignVCenter), titel)
        p.drawLine(int(links), int(oben - 3 * mm), int(links + inhalt.width()), int(oben - 3 * mm))
        fz = QRectF(links, w.height() - unten + 4 * mm, inhalt.width(), 8 * mm)
        seite = f"Seite {i + 1} von {seiten}"
        p.drawText(fz, int(Qt.AlignRight | Qt.AlignVCenter), seite)
        platz = fz.width() - p.fontMetrics().horizontalAdvance(seite) - 6 * mm       # LZ3: Haftungshinweis links daneben
        p.drawText(fz, int(Qt.AlignLeft | Qt.AlignVCenter), p.fontMetrics().elidedText(fuss_hinweis, Qt.ElideRight, int(platz)))
    p.end()
    return seiten


def erstelle(fenster, pfad_pdf, fortschritt=None, html_daneben=True, bilder_ordner=None):
    """Gesamtablauf: sammeln, Bilder rendern, HTML bauen, PDF (und daneben <Name>.html mit eingebetteten Bildern)
    schreiben. bilder_ordner: PNG dort behalten, sonst nur zwischenspeichern.
    Rückgabe: dict pdf, html, seiten, dauer_s, groesse_b, bilder (Anzahl)."""
    import tempfile
    t0 = time.time()
    daten = sammle(fenster)                                      # wirft BerichtFehler bei fehlendem/veraltetem Ergebnis
    if daten.get("materialstudie"):                              # BF4/N190: Bilder und Nachweis für jeden Werkstoff
        extra = [S1] if any(b["sprod"] for b in daten["bauteile"]) else []
        return erstelle_benutzer(fenster, pfad_pdf, groessen=[VM] + extra, nahaufnahmen=False, fortschritt=fortschritt,
                                 html_daneben=html_daneben, bilder_ordner=bilder_ordner)
    dpi = 150
    breite_px = (210 - 38) / 25.4 * 96                           # QTextDocument rechnet Bildbreiten in 96-dpi-Pixeln
    with tempfile.TemporaryDirectory(prefix="bericht_") as tmp:
        bi = bilder(fenster, bilder_ordner or tmp, fortschritt, hot=daten["kritisch"], zusatz=daten.get("kritisch_zusatz"))
        if daten.get("praezise"):                                # PR8: Bilder des Abschnitts „Exact-Rechnung“
            bi.update(_praezise_bilder_fenster(fenster, bilder_ordner or tmp))
        if "sf_krit_uebersicht" in bi:                           # BF4: das Sicherheitsbild mit Rahmen ersetzt das einfache
            bi.pop("erg_sicherheit", None)
        if not daten.get("kontaktkraefte"):                      # ohne Kontakttabelle keine Kontaktbilder
            for name in [k for k in bi if k.startswith("kd_")]:
                bi.pop(name)
        if fortschritt:
            fortschritt("Seiten setzen", len(bi), len(bi))
        text = html(daten, bi, einbetten=False, bildbreite=int(breite_px), skala=dpi / 96.0, als_liste=True)
        seiten = schreibe_pdf(text, bi, pfad_pdf, titel=f"Rechenbericht – {daten['projekt']}", dpi=dpi)
        out = {"pdf": pfad_pdf, "seiten": seiten, "html": None, "bilder": len(bi)}
        if html_daneben:
            out["html"] = schreibe_html(html(daten, bi, einbetten=True, bildbreite=900), os.path.splitext(pfad_pdf)[0] + ".html")
    out["dauer_s"] = time.time() - t0
    out["groesse_b"] = os.path.getsize(pfad_pdf)
    return out


# ----------------------------------------------------------------------------------------------- Exact-Rechnung (PR8)
_VERHALTEN = {"linear": "linear-elastisch", "elastisch_plastisch": "elastisch-plastisch", "hyperelastisch": "hyperelastisch"}


def praezise_bilder(erg, lastfall, schritt, R, ordner, feld="Spannung Von-Mises (MPa)", gegenueber=None, groesse=(1600, 1000)):
    """Bilder für den Berichtsabschnitt (PNG in `ordner`, Rückgabe {Name: Pfad}): `pz_ergebnis` (Größe `feld` auf der
    verformten Oberfläche des Tet10-Netzes), `pz_kraftweg` (Diagramm der Kraft über dem Weg bzw. der Last), `pz_kennlinie_<i>`
    (Kennlinie plastischer Werkstoffe) und – mit `gegenueber` – `pz_vergleich` (Differenz Exact − Rapid der Von-Mises-
    Spannung). Eigene Offscreen-Ansicht, das Hauptfenster bleibt unverändert."""
    import pyvista as pv
    from src.postprocessing import praezise_auswertung as PA
    out = {}
    R = np.eye(3) if R is None else np.asarray(R, float)

    def flaeche(skalar_name, werte):
        g = PA.gitter(erg, lastfall, schritt, mit_teil=False)
        u = np.asarray(g.point_data["Verschiebung"], float)
        g.point_data.clear()
        d = float(np.linalg.norm(erg.netz.knoten.max(axis=0) - erg.netz.knoten.min(axis=0)))
        umax = float(np.abs(u).max()) or 1.0
        f = 1.0                                                                   # N201: wahre Verformung, keine Überhöhung im Bericht
        g.points = (np.asarray(g.points) + f * u) @ R.T
        g.point_data[skalar_name] = werte
        return g.extract_surface(nonlinear_subdivision=1), f

    def bild(name, surf, skalar, kw, titel):
        pl = pv.Plotter(off_screen=True, window_size=list(groesse))
        pl.set_background("white")
        kw = dict(kw)
        werte = np.asarray(surf.point_data[skalar], float)
        lo, hi = (float(np.nanmin(werte)), float(np.nanmax(werte))) if np.isfinite(werte).any() else (0.0, 1.0)
        if "clim" not in kw and hi - lo < 1e-4 * max(abs(lo), abs(hi), 1e-30):          # gleichmäßiges Feld: Skala aufspannen
            kw["clim"] = (lo - 0.5 * max(abs(lo), abs(hi), 1e-30), hi + 0.5 * max(abs(lo), abs(hi), 1e-30))
        pl.add_mesh(surf, scalars=skalar, smooth_shading=True, nan_color="#b0b0b0", show_scalar_bar=True,
                    scalar_bar_args={"title": titel, "color": "black", "vertical": False, "width": 0.6, "position_x": 0.2,
                                     "position_y": 0.04, "n_labels": 0}, **kw)
        _skala_zahlen(pl, *kw.get("clim", (lo, hi)), y=0.125, schrift=24)
        pl.view_isometric()
        p = os.path.join(ordner, name + ".png")
        pl.screenshot(p)
        pl.close()
        out[name] = p
    pf = PA.felder_schritt(erg, lastfall, schritt)
    w = PA.feld_praezise(pf, feld)
    if w is not None:
        s, f = flaeche(feld, w * UN.feld_faktor(feld))
        bild("pz_ergebnis", s, feld, dict(cmap="turbo"), UN.feld_anzeigename(feld) + " – Exact")
        out["_faktor"] = f
    if gegenueber is not None and "Spannung Von-Mises (MPa)" in gegenueber.groessen():
        v = gegenueber.ergebnis("Spannung Von-Mises (MPa)")
        a = np.full(len(erg.netz.knoten), np.nan)
        a[gegenueber.knoten] = v["differenz"]
        lim = float(np.nanmax(np.abs(a))) * UN.feld_faktor("Spannung Von-Mises (MPa)") or 1.0
        s, _ = flaeche("Differenz", a * UN.feld_faktor("Spannung Von-Mises (MPa)"))
        bild("pz_vergleich", s, "Differenz", dict(cmap="coolwarm", clim=(-lim, lim)),
             f"Differenz σ_vM Exact − Rapid ({UN.feld_einheit('Spannung Von-Mises (MPa)')})")
    try:                                                        # Diagramme über Qt (pyqtgraph)
        from PySide6.QtWidgets import QApplication
        if QApplication.instance() is not None:
            from src.ui.diagramm import Diagramm, farbe, polster
            kan = PA.kanaele(erg, lastfall)
            wege = [n for n in kan if kan[n]["art"] == "weg" and "Betrag" not in n]
            kr = [n for n in kan if kan[n]["art"] in ("kraft", "lager", "kontakt", "schraube")]
            if kr:
                xn = wege[0] if wege else PA.ZEIT
                dia = Diagramm(PA.achsenbeschriftung(xn, kan[xn]["einheit"]), PA.achsenbeschriftung(kr[0], kan[kr[0]]["einheit"]),
                               legende=True, dateiname="kraft_weg")
                dia.resize(900, 520)
                x, y = PA.kurve(kan, xn, kr[0])
                fx, fy = PA._einheit_faktor(kan[xn]["einheit"])[0], PA._einheit_faktor(kan[kr[0]]["einheit"])[0]
                dia.linie(kr[0], farbe(0), breite=2.0, marker="o", groesse=5).setze(x * fx, y * fy)
                if len(x):
                    dia.bereich(x=polster(float(np.nanmin(x * fx)), float(np.nanmax(x * fx))),
                                y=polster(float(np.nanmin(y * fy)), float(np.nanmax(y * fy))))
                dia.show()
                QApplication.processEvents()
                p = os.path.join(ordner, "pz_kraftweg.png")
                dia.grab().save(p)
                dia.close()
                out["pz_kraftweg"] = p
            from src.praezise.auftrag import auftrag_fuer_lastfall      # MS2: Kennlinien der Werkstoffe dieses Lastfalls
            for i, b in enumerate(auftrag_fuer_lastfall(erg.auftrag, lastfall).bauteile):
                kl = b.werkstoff.kennlinie
                if b.werkstoff.verhalten == "elastisch_plastisch" and len(kl) >= 2:
                    dia = Diagramm(f"plastische Dehnung ε_pl (%)", f"wahre Spannung σ ({UN.einheit('S')})", dateiname="kennlinie")
                    dia.resize(700, 420)
                    k = np.asarray(kl, float)
                    dia.linie(b.werkstoff.name, farbe(0), breite=2.0, marker="o", groesse=6).setze(
                        100.0 * k[:, 1], k[:, 0] * UN.faktor("S"))
                    dia.show()
                    QApplication.processEvents()
                    p = os.path.join(ordner, f"pz_kennlinie_{i}.png")
                    dia.grab().save(p)
                    dia.close()
                    out[f"pz_kennlinie_{i}"] = p
    except Exception as e:                                      # noqa: BLE001 – Bilder sind Zusatz, der Bericht entsteht trotzdem
        print(f"Bericht Exact: Diagramm nicht erstellt ({e})")
    return out


def _grenzen_praezise_kurz(pd):
    """Grenzen der Exact-Rechnung in einer Zeile (BF4); Plastizität und Kontakt nur, wenn sie vorkommen."""
    t = ["gilt für dieses Tetraedernetz (keine automatische Netzkonvergenzstudie)",
         "Spitzen an scharfen Kanten bleiben netzabhängig"]
    if any(w["verhalten"] == "elastisch_plastisch" for w in pd["werkstoffe"]):
        t.append("Plastizität nach der Kennlinie, ohne Zeitabhängigkeit")
    if pd["kontakte"]:
        t.append("Kontaktkräfte aus der Penalty-Formulierung, Haften/Gleiten nach Coulomb")
    return "; ".join(t) + "."


def praezise_bloecke(pd, bilder, einbetten, bildbreite, sk, schrift_pt, praez, namen=()):
    """Unterabschnitt „Exact-Rechnung“ der Ergebnisse (HTML-Blöcke) aus `praezise_auswertung.bericht_daten`. BF4: nur, was nicht
    schon in 1 bis 3 steht – im Bericht der Exact-Rechnung (`praez`) entfallen Netz, Ergebnisbild, Lager- und Kontaktkräfte;
    im Bericht der Rapid-Rechnung mit Exact-Ergebnis stehen sie hier. Ohne Bilder erscheinen nur die Tabellen."""
    u = {a: UN.einheit(a) for a in ("L", "F", "S", "M", "Mn", "D")}
    lf = pd["lastfall"]["name"] or "Lastfall " + str(pd["lastfall"]["nummer"])
    o = [f'<h2 style="font-size:{schrift_pt + 2}pt;">3.# Exact-Rechnung (Tetraedernetz, CalculiX)</h2>']
    n, g = pd["netz"], pd["netz"].get("guete") or {}
    if not praez:
        o.append(f"<p>{_e(n['art'])} (Gmsh), Rechenkern CalculiX, {_e(lf)}: {n['elemente']:,} Elemente, {n['knoten']:,} Knoten, "
                 f"{n['fhg']:,} Freiheitsgrade".replace(",", " ")
                 + (f", Kantenlänge klein / mittel / groß " + " / ".join(_z(g.get(k), "L", 3) for k in
                    ("kante_min", "kante_mittel", "kante_max")) + f" {u['L']}" if g else "") + ".</p>")
    # --- Werkstoffgesetze (Kennwerte stehen in 1.1)
    besonders = [w for w in pd["werkstoffe"] if w["verhalten"] != "linear" or w.get("temperatur_daten")]
    if not besonders:
        o.append("<p><b>Werkstoffgesetze:</b> alle Bauteile linear-elastisch (Kennwerte in 1.1).</p>")
    else:
        teile = []
        for w in pd["werkstoffe"]:
            v = _VERHALTEN.get(w["verhalten"], w["verhalten"])
            if w["verhalten"] == "elastisch_plastisch":
                v += f", {w['verfestigung']}e Verfestigung"
            if w["verhalten"] == "hyperelastisch":
                v += f" ({w['hyper_modell']})"
                if w["hyper_parameter"]:
                    v += ": " + "; ".join(f"{k} = {fmt_zahl(x, 4)}" for k, x in w["hyper_parameter"].items())
            if w.get("temperatur_daten"):
                v += f", {w['temperatur_daten']} Datensätze je Temperatur"
            teile.append(f"{w['bauteil']}: {v}")
        o.append(f"<p><b>Werkstoffgesetze:</b> {_e('; '.join(teile))}.</p>")
    for i, w in enumerate(pd["werkstoffe"]):
        if w["verhalten"] == "elastisch_plastisch" and w["kennlinie"]:
            kl = list(w["kennlinie"])
            for a in range(0, len(kl), 8):                       # liegend, höchstens 8 Stützstellen je Tabelle
                teil = kl[a:a + 8]
                tt = _Tab([f"Kennlinie {_e(w['bauteil'])}"] + [str(a + j + 1) for j in range(len(teil))], sk,
                          rechts=tuple(range(1, len(teil) + 1)))
                tt.add(f"σ<sub>wahr</sub> [{u['S']}]", *[_z(s_, "S") for s_, _ in teil])
                tt.add("ε<sub>pl</sub> [%]", *[fmt_zahl(100.0 * e_, 4) for _, e_ in teil])
                o.append(tt.html())
            o.append(_bild_tag(bilder, f"pz_kennlinie_{i}", f"Kennlinie {w['bauteil']}", min(bildbreite, 420), einbetten))
    # --- Lastschritte und Konvergenz
    kv = pd["konvergenz"]
    o.append(f"<p><b>Lastschritte und Konvergenz:</b> {len(pd['lastschritte'])} Lastschritt(e), große Verformungen "
             f"{'ja' if pd['grosse_verformung'] else 'nein'}, {kv.get('inkremente', '–')} Inkremente, "
             f"{kv.get('iterationen', '–')} Newton-Iterationen, {kv.get('wiederholungen', '–')} Wiederholungen mit kleinerem "
             f"Inkrement; Rechenzeit CalculiX {fmt_zahl(pd['zeit_s'], 3) + ' s' if pd['zeit_s'] else 'nicht erfasst'}, "
             f"{fmt_zahl(pd['ram_mb'] / 1024.0, 3)} GB.<br>Schrittweite "
             "(Start / kleinste / größte, höchstens Inkremente): "
             + "; ".join(f"{_e(s_['name'] or s_['nummer'])}: {fmt_zahl(s_['start'], 3)} / {fmt_zahl(s_['minimum'], 3)} / "
                         f"{fmt_zahl(s_['maximum'], 3)}, {s_['inkremente_max']}" for s_ in pd["lastschritte"]) + ".</p>")
    plast = any(s_.get("peeq_max") is not None for s_ in pd["schritte"])
    kopf = ["Ergebnisse je Lastschritt", f"u<sub>max</sub> [{u['L']}]", f"σ<sub>vM,max</sub> [{u['S']}]"] +            (["ε<sub>pl,max</sub> [%]", "Auslastung ε<sub>pl</sub> [%]"] if plast else []) + [f"Reaktion [{u['F']}]"]
    t = _Tab(kopf, sk, rechts=tuple(range(1, len(kopf))))
    for s_ in pd["schritte"]:
        z = [s_["schritt"], _z(s_["u_max"], "L"), _z(s_["vm_max"], "S")]
        if plast:
            z += [fmt_zahl(s_.get("peeq_max"), 3), fmt_zahl(s_.get("auslastung_peeq_max"), 3)]
        z.append(_z(s_.get("reaktion"), "F"))
        t.add(*z)
    o.append(t.html())
    if not praez:
        o.append(_bild_tag(bilder, "pz_ergebnis", "Von-Mises-Spannung der Exact-Rechnung (verformte Oberfläche)",
                           bildbreite * 0.72, einbetten))
    o.append(_bild_tag(bilder, "pz_kraftweg", "Kraft-Weg-Verlauf (Inkremente der Rechnung)", min(bildbreite, 520), einbetten))
    if pd["lager"] and not praez:
        t = _Tab(["Lager (Exact)", f"F<sub>x</sub> [{u['F']}]", f"F<sub>y</sub> [{u['F']}]", f"F<sub>z</sub> [{u['F']}]"], sk,
                 rechts=(1, 2, 3))
        for r in pd["lager"]:
            t.add(_e(r["anzeige"]), *[_z(c, "F", 4) for c in r["force"]])
        o.append(t.html())
    # --- Kontakt, Schrauben
    echt = [c for c in pd["kontakte"] if c["art"] != "bonded" or c.get("normal_force") is not None]
    art_t = {"bonded": "verbunden", "no_separation": "ohne Abheben", "frictionless": "reibungsfrei", "frictional": "Reibung"}
    if echt or pd["schrauben"]:
        kopf_ks = "<p><b>Kontakt und Schrauben</b>"
        if not (echt and praez):
            o.append(kopf_ks + "</p>")
    if echt and praez:                                           # Kräfte und Druck stehen unter „Kontaktkräfte“
        o.append(kopf_ks + " – Knoten geschlossen / haftend / gleitend: " + "; ".join(
            f"Kontakt {c['index']} ({art_t.get(c['art'], c['art'])}"
            + (f", μ = {fmt_zahl(c['mu'], 3)}" if c["art"] == "frictional" else "")
            + f"): {c.get('knoten_geschlossen', '–')} / {c.get('knoten_haftend', '–')} / {c.get('knoten_gleitend', '–')}"
            for c in echt) + ".</p>")
    elif echt:
        t = _Tab(["Paar", "Art", "μ [-]", f"Normalkraft (Summe) [{u['F']}]", f"resultierende Kontaktkraft [{u['F']}]",
                  f"Reibkraft [{u['F']}]", f"p<sub>max</sub> [{u['S']}]", "Knoten zu / haftend / gleitend"], sk,
                 rechts=(0, 2, 3, 4, 5, 6, 7))
        for c in echt:
            fn_ = c.get("normal_anzeige")                             # EX3: wie die Kontaktzeile im Programm
            if fn_ is None:
                fn_ = c.get("normal_force")
            fr_ = c.get("kraft_resultierende")
            t.add(c["index"], art_t.get(c["art"], c["art"]), fmt_zahl(c["mu"], 3) if c["art"] == "frictional" else "–",
                  _z(fn_, "F"), _z(fr_, "F") if fr_ is not None else "–",
                  _z(_reib_null(c.get("friction_force"), c.get("normal_force")), "F"), _z(c.get("max_pressure"), "S"),
                  f"{c.get('knoten_geschlossen', '–')} / {c.get('knoten_haftend', '–')} / {c.get('knoten_gleitend', '–')}")
        o.append(t.html())
    if pd["schrauben"]:
        t = _Tab(["Schraube", f"Sollkraft [{u['F']}]"] + [f"Schritt {k + 1} [{u['F']}]" for k in range(len(pd["schritte"]))], sk,
                 rechts=tuple(range(1, 2 + len(pd["schritte"]))))
        for i, s_ in enumerate(pd["schrauben"]):
            t.add(i + 1, _z(s_["kraft"], "F"), *[_z(f, "F") for f in s_["verlauf"]])
        o.append(t.html())
    # --- Vergleich
    if not pd["vergleich"]:
        o.append("<p><b>Vergleich mit der Rapid-Rechnung:</b> kein aktuelles Rapid-Ergebnis zum selben Modell.</p>")
    for vg in pd["vergleich"]:
        art = UN.feld_art(vg["feld"])
        einh = UN.feld_einheit(vg["feld"])
        o.append(f"<p><b>Vergleich mit der Rapid-Rechnung – {_e(UN.feld_anzeigename(vg['feld']))}</b>: {vg['n']} Randknoten, "
                 f"Streuung der Differenz (RMS) {fmt_zahl(vg.get('rms_relativ'), 3)} %; Prozent vom größten Exact-Betrag.</p>")
        t = _Tab(["Stelle", f"Rapid [{einh}]", f"Exact [{einh}]", f"Differenz [{einh}]", "relativ [%]"], sk, rechts=(1, 2, 3, 4))
        for titel, s_, p_, d_, rel in vg["tabelle"]:
            t.add(_e(titel), fmt_zahl(UN.anzeige(s_, art) if art else s_, 4), fmt_zahl(UN.anzeige(p_, art) if art else p_, 4),
                  fmt_zahl(UN.anzeige(d_, art) if art else d_, 3), fmt_zahl(rel, 3))
        o.append(t.html())
    o.append(_bild_tag(bilder, "pz_vergleich", "Differenz der Von-Mises-Spannung (Exact − Rapid)", bildbreite * 0.6, einbetten))
    return o


def _praezise_bilder_fenster(fenster, ordner):
    """Bilder des Exact-Abschnitts für das angezeigte Ergebnis (ohne den Skalenfaktor)."""
    try:
        gg, _ = fenster.praezise_gegenueberstellung()
    except Exception:                                        # noqa: BLE001 – Zusatz
        gg = None
    bi = praezise_bilder(fenster.praezise_ergebnis, fenster._praezise_lf, fenster._praezise_schritt, fenster._grid_R(), ordner,
                         gegenueber=gg)
    bi.pop("_faktor", None)
    return bi


def erstelle_praezise(fenster, pfad_pdf, fortschritt=None, html_daneben=True, bilder_ordner=None):
    """Rechenbericht im Modus „Exact“ (UA3, Doku 49 § 9): derselbe Aufbau wie der Voxelbericht (`erstelle`: Systembeschreibung
    mit Netzbild, Randbedingungen, Ergebnisse, Nachweis, Verlässlichkeit), die Daten stammen aus dem Tet10-Ergebnis; dazu der
    Abschnitt 6 „Exact-Rechnung“. Rückgabe wie `erstelle`."""
    if getattr(fenster, "praezise_ergebnis", None) is None:
        raise BerichtFehler("Es liegt kein Ergebnis der Exact-Rechnung vor – erst im Modus „Exact“ rechnen.")
    if not _praez(fenster):
        raise BerichtFehler("Der Bericht über die Exact-Rechnung braucht den Modus „Exact“ (Schalter oben).")
    return erstelle(fenster, pfad_pdf, fortschritt, html_daneben=html_daneben, bilder_ordner=bilder_ordner)
