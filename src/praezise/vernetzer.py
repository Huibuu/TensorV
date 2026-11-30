"""Vernetzer der Exact-Rechnung (PR2, Doku 51 § 5): B-Rep → Gmsh → Tet10-Netz mit Flächengruppen.

Läuft immer als eigener Prozess (Lizenz Doku 50 § 2.1; ein Absturz von Gmsh reißt das Programm nicht mit):

    python -u -m src.praezise.vernetzer <Arbeitsordner>

liest `auftrag.json` und `modell.brep` (ccx_lauf.Arbeitsordner, geometrie.schreibe_brep), schreibt `netz.npz`
(inp_schreiben.Netz) und `netz_info.json` (Flächenzuordnung, Netzgüte, Zeiten). Fortschritt als Zeilen "@@ {json}"
(ccx_lauf.melde); ein Fehler mit Text für den Anwender als Zeile "FEHLER <Text>" und Rückgabewert 2.

Ablauf:
1. B-Rep laden (Gmsh `occ.importShapes`, Bauteile bleiben getrennte Volumen). Volumen → Bauteil über Schwerpunkt und
   Volumen der Körper (OCP, Bauteile in der Reihenfolge der .brep).
2. Flächenzuordnung Gmsh ↔ Programm: je Gmsh-Fläche Schwerpunkt und Inhalt gegen die Programmflächen desselben Bauteils
   (Auftrag, wie model_faces). Eindeutig heißt: beste Abweichung ≤ TOL_ZUORDNUNG, zweitbeste > MEHRDEUTIG, jede
   Programmfläche genau einmal. Sonst Abbruch mit Meldung (welche Flächen, welche Abweichung).
3. Verbund (Kontaktart „bonded“): die beiden Bauteile werden mit `occ.fragment` gemeinsam vernetzt (durchgehendes Netz an
   der Fuge, kein *TIE; Doku 51 § 1.5/1.7). Getrennte Netze für alle anderen Kontaktarten (PR6). Flächen, die das
   Fragmentieren teilt, werden über einen Punkt im Inneren der Gmsh-Fläche zugeordnet (liegt auf der Programmfläche,
   OCP-Abstand), eine Fuge gehört zu beiden Bauteilen.
4. Tet10 mit gekrümmten Mittelknoten: Delaunay + Netgen-Optimierung (Standard, Doku 51 § 1.7) oder HXT, Optimierung
   hoher Ordnung, Größe gleichmäßig h_max mit Krümmungsanpassung (Elemente je Vollkreis), h_min als Untergrenze.
   Mit Größenfeld (PR3, `Netzvorgaben.groessenfeld`, netzsteuerung.Groessenfeld): Gmsh-Feld „Structured“ aus dem
   kartesischen Gitter als Hintergrundfeld, Grenzen h_min/h_max aus dem Feld (Doku 51 § 6).
5. Prüfung jedes Tet10 an Ecken und Integrationspunkten (wie ccx). Gekrümmte Elemente mit nicht positiver Determinante
   werden begradigt (Mittelknoten auf die Kantenmitte); bleibt ein Element ungültig, wird mit Delaunay neu vernetzt
   (HXT) bzw. abgebrochen.
"""
import argparse
import json
import math
import os
import sys
import time

import numpy as np

from src.praezise.auftrag import Auftrag
from src.praezise.ccx_lauf import melde
from src.praezise.inp_schreiben import Netz, ORD_GMSH_CCX, SEITEN_ECKEN

TOL_ZUORDNUNG = 1e-6        # Abweichung Schwerpunkt/Diagonale + Inhalt relativ: gleiche Fläche (PR0: ≤ 6·10⁻¹³)
MEHRDEUTIG = 1e-4           # zweitbeste Abweichung darunter → Zuordnung mehrdeutig (PR0: kleinster Abstand 0,0023)
NACHSKALIEREN_MAX = 4       # Größenfeld höchstens so oft nachvergröbern, wenn das Netz die Obergrenze überschreitet (EX3: war 2)
NACHSKALIEREN_EXPONENT = 0.5  # EX3: Faktor = (FHG/Ziel)^0,5 (FHG ∝ h⁻² gemessen, Doku 33 „EX3“)
NACHSKALIEREN_GESAMT = 1.6    # EX3: insgesamt höchstens so viel nachvergröbern – eine knappe Überschreitung fängt das ab (Spindel
                              # früher × 1,52), eine viel zu kleine Obergrenze bleibt ein klarer Fehler (test_ui PR7: 1 500 FHG)
KANTEN_GMSH = [(0, 1), (1, 2), (2, 0), (0, 3), (2, 3), (1, 3)]        # Mittelknoten 4…9 eines Gmsh-Tet10
KANTEN_CCX = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]         # Mittelknoten 4…9 eines C3D10
VERFAHREN_3D = {"delaunay": 1, "hxt": 10}


class NetzFehler(RuntimeError):
    """Vernetzen nicht möglich (Text für den Anwender: Ursache und Abhilfe)."""


# ---------------------------------------------------------------------------------------------- Geometrie (OCP)
def teile_lesen(brep_pfad):
    """Bauteile der .brep (Reihenfolge wie geometrie.schreibe_brep): je Bauteil die Form und ihre Körper
    [(Schwerpunkt, Volumen)]."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepTools import BRepTools
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Iterator, TopoDS_Shape
    s = TopoDS_Shape()
    BRepTools.Read_s(s, brep_pfad, BRep_Builder())
    teile = []
    it = TopoDS_Iterator(s)
    while it.More():
        form = it.Value()
        koerper = []
        ex = TopExp_Explorer(form, TopAbs_SOLID)
        while ex.More():
            p = GProp_GProps()
            BRepGProp.VolumeProperties_s(ex.Current(), p)
            c = p.CentreOfMass()
            koerper.append((np.array([c.X(), c.Y(), c.Z()]), float(p.Mass())))
            ex.Next()
        teile.append({"form": form, "koerper": koerper})
        it.Next()
    return teile


def _ocp_flaechen(teile):
    """Programmflächen als OCP-Flächen je Bauteil (Nummer wie model_faces), mit Hüllquader."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from src.geometry.geometry_edit import ordered_faces
    out, nr = [], 0
    for ti, t in enumerate(teile):
        for f in ordered_faces(t["form"]):
            b = Bnd_Box()
            BRepBndLib.Add_s(f, b)
            lo, hi = b.CornerMin(), b.CornerMax()          # Bnd_Box.Get() liefert in dieser OCP-Fassung kein Tupel
            out.append({"nummer": nr, "bauteil": ti, "occ": f,
                        "box": np.array([lo.X(), lo.Y(), lo.Z(), hi.X(), hi.Y(), hi.Z()])})
            nr += 1
    return out


# ---------------------------------------------------------------------------------------------- Gmsh
def gmsh_start(threads):
    import gmsh
    if gmsh.isInitialized():
        gmsh.finalize()
    gmsh.initialize(readConfigFiles=False)
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setNumber("General.Verbosity", 2)
    gmsh.option.setNumber("General.NumThreads", int(threads))
    gmsh.model.add("praezise")
    return gmsh


def gmsh_flaechen():
    import gmsh
    out = []
    for _, t in gmsh.model.getEntities(2):
        up, _ = gmsh.model.getAdjacencies(2, t)
        out.append(dict(tag=int(t), inhalt=float(gmsh.model.occ.getMass(2, t)),
                        schwerpunkt=np.array(gmsh.model.occ.getCenterOfMass(2, t)), volumen=[int(v) for v in up]))
    return out


def volumen_zuordnen(teile, diag):
    """Gmsh-Volumen → Bauteil (Schwerpunkt und Volumen der Körper)."""
    import gmsh
    ref = [(ti, c, v) for ti, t in enumerate(teile) for c, v in t["koerper"]]
    if not ref:
        raise NetzFehler("Die Geometrie enthält keinen Volumenkörper.\nAbhilfe: Bauteile als Volumen (nicht als Fläche) "
                         "exportieren.")
    out = {}
    for _, v in gmsh.model.getEntities(3):
        c = np.array(gmsh.model.occ.getCenterOfMass(3, v))
        m = float(gmsh.model.occ.getMass(3, v))
        d = [np.linalg.norm(c - rc) / diag + abs(m - rv) / max(rv, 1e-30) for _, rc, rv in ref]
        k = int(np.argmin(d))
        if d[k] > TOL_ZUORDNUNG:
            raise NetzFehler(f"Volumen {v} von Gmsh passt zu keinem Bauteil (Abweichung {d[k]:.1e}).\n"
                             "Abhilfe: Geometrie prüfen (Körper geschlossen, keine Selbstdurchdringung).")
        out[int(v)] = ref[k][0]
    fehlt = sorted(set(range(len(teile))) - set(out.values()))
    if fehlt:
        raise NetzFehler(f"Bauteil(e) {', '.join(str(t + 1) for t in fehlt)} ohne Volumen in Gmsh.\n"
                         "Abhilfe: Geometrie prüfen (Körper geschlossen).")
    return out


def _abweichung(f, g, diag):
    return float(np.linalg.norm(np.asarray(f.schwerpunkt) - g["schwerpunkt"]) / diag
                 + abs(f.inhalt - g["inhalt"]) / max(f.inhalt, 1e-30))


def _abstand_punkte_flaeche(pkt, occ_flaeche):
    """Größter Abstand der Punkte zur OCP-Fläche (mm)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Pnt
    d = 0.0
    for p in pkt:
        e = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex(), occ_flaeche)
        d = max(d, e.Value() if e.IsDone() else math.inf)
    return d


def _gleichstand_aufloesen(tag, kandidaten, occ, diag):
    """GW2: Schwerpunkt und Inhalt passen zu mehreren Programmflächen (z. B. die beiden Flanken eines Gewindes: gleicher
    Inhalt, Schwerpunkt beide auf der Achse). Entscheidet über Punkte im Inneren der Gmsh-Fläche, die auf genau einer
    Kandidatenfläche liegen müssen; sonst None (bleibt mehrdeutig)."""
    if occ is None:
        return None
    try:
        pkt = _punkt_in_flaeche(tag)
    except NetzFehler:
        return None
    tol = 1e-6 * diag
    abst = [(_abstand_punkte_flaeche(pkt, occ[n]["occ"]), n) for _, n in kandidaten]
    treffer = [n for a, n in abst if a <= tol]
    fern = [a for a, n in abst if a > tol]
    if len(treffer) == 1 and all(a > 100.0 * tol for a in fern):
        return treffer[0], min(fern) / diag if fern else 1.0
    return None


def flaechen_zuordnen(flaechen, gf, vol_teil, diag, streng=True, teile=None):
    """Gmsh-Fläche → Programmflächen (je berührendem Bauteil eine) über Schwerpunkt und Inhalt.

    streng: jede Gmsh-Fläche und jede Programmfläche genau einmal (vor dem Fragmentieren) – sonst NetzFehler.
    Nicht streng: Flächen ohne Gegenstück kommen in `rest` (vom Fragmentieren geteilt, Zuordnung nach dem Vernetzen).
    teile (teile_lesen, GW2): passen Schwerpunkt und Inhalt zu mehreren Flächen eines Bauteils (zweitbeste Abweichung
    ≤ MEHRDEUTIG), entscheidet die Lage eines Punkts der Gmsh-Fläche (liegt auf genau einer Kandidatenfläche).
    Rückgabe: (zuordnung {tag: [nummer, …]}, rest [tag], kennzahlen)."""
    je_teil = {}
    for f in flaechen:
        je_teil.setdefault(f.bauteil, []).append(f)
    zu, rest, abw, zweit, mehrdeutig = {}, [], [], [], []
    occ, n_punktprobe = None, 0
    for g in gf:
        teile_g = sorted({vol_teil[v] for v in g["volumen"] if v in vol_teil})
        nummern = []
        for t in teile_g:
            d = sorted((_abweichung(f, g, diag), f.nummer) for f in je_teil.get(t, []))
            if not d or d[0][0] > TOL_ZUORDNUNG:
                continue
            z = d[1][0] if len(d) > 1 else 1.0
            if z <= MEHRDEUTIG:
                if occ is None and teile is not None:
                    occ = {f["nummer"]: f for f in _ocp_flaechen(teile)}
                kand = [(a, n) for a, n in d if a <= MEHRDEUTIG]
                los = _gleichstand_aufloesen(g["tag"], kand, occ, diag)
                if los is None:
                    mehrdeutig.append((g["tag"], t, d[0], d[1]))
                    continue
                n_punktprobe += 1                         # Kennzahl min_abstand_zweitbeste bleibt Schwerpunktmaß
                nummern.append(los[0])
                abw.append(next(a for a, n in d if n == los[0]))
                continue
            nummern.append(d[0][1])
            abw.append(d[0][0])
            zweit.append(z)
        if nummern:
            zu[g["tag"]] = nummern
        else:
            rest.append(g["tag"])
    if mehrdeutig:
        z = "; ".join(f"Gmsh-Fläche {t} (Bauteil {b + 1}) passt zu Fläche {d1[1] + 1} und {d2[1] + 1} "
                      f"(Abweichung {d1[0]:.1e} / {d2[0]:.1e})" for t, b, d1, d2 in mehrdeutig[:5])
        raise NetzFehler(f"Flächenzuordnung mehrdeutig: {z}.\nAbhilfe: Geometrie prüfen (doppelte oder gleich große "
                         "Flächen an derselben Stelle); Randbedingungen lassen sich so nicht sicher übertragen.")
    if streng:
        fehlt = sorted(set(f.nummer for f in flaechen) - {n for v in zu.values() for n in v})
        doppelt = sorted({n for n in (x for v in zu.values() for x in v)
                          if sum(n in v for v in zu.values()) > 1})
        if rest or fehlt or doppelt:
            raise NetzFehler(
                "Flächenzuordnung Gmsh ↔ Programm unvollständig: "
                + (f"Gmsh-Flächen ohne Gegenstück {rest[:8]}; " if rest else "")
                + (f"Programmflächen ohne Netz {[n + 1 for n in fehlt[:8]]}; " if fehlt else "")
                + (f"Programmflächen doppelt {[n + 1 for n in doppelt[:8]]}; " if doppelt else "")
                + "\nAbhilfe: Geometrie prüfen (sehr kleine oder entartete Flächen bereinigen).")
    kenn = dict(n_programm=len(flaechen), n_gmsh=len(gf), n_rest=len(rest),
                max_abweichung=float(max(abw)) if abw else 0.0,
                min_abstand_zweitbeste=float(min(zweit)) if zweit else 1.0,
                n_punktprobe=n_punktprobe,
                reihenfolge_gleich=bool(all(zu.get(g["tag"], [None])[0] == i for i, g in enumerate(gf))))
    return zu, rest, kenn


TOL_FRAGMENT_MASSE = 1e-6   # relative Abweichung der Volumensumme nach dem Fragmentieren (PM1, G2)


def _fragment_pruefen(masse, vor):
    """Ergebnis von occ.fragment prüfen: Grund (Text) bei ungültigem Ergebnis, sonst "". Ungültig = Volumen mit Masse ≤ 0,
    Volumensumme größer als vorher, oder ein Volumen mit Fläche vom Inhalt 0 (Pseudovolumen aus zwei deckungsgleichen
    geschlossenen Zylinderflächen, G2)."""
    import gmsh
    if any(m <= 1e-9 * vor for m in masse.values()):
        return "Volumen mit Masse ≤ 0"
    if sum(masse.values()) > vor * (1.0 + TOL_FRAGMENT_MASSE):
        return f"Volumensumme {sum(masse.values()):.3f} größer als vorher {vor:.3f} mm³"
    klein = 1e-12 * vor ** (2.0 / 3.0)
    for w in masse:
        for _, f in gmsh.model.getBoundary([(3, w)], combined=False, oriented=False):
            if float(gmsh.model.occ.getMass(2, int(f))) < klein:
                return "Volumen mit einer Fläche vom Inhalt 0"
    return ""


def _verbundene_nachbarn(va, vb):
    """XK1: alle Volumen, die über gemeinsame Gmsh-Flächen (frühere Verbund-Paare) mit va/vb zusammenhängen – auch über
    mehrere Stufen –, ohne va und vb selbst."""
    import gmsh
    start = {int(v) for _, v in va + vb}
    gesehen, offen = set(start), list(start)
    while offen:
        v = offen.pop()
        for _, f in gmsh.model.getBoundary([(3, v)], combined=False, oriented=False):
            up, _ = gmsh.model.getAdjacencies(2, abs(int(f)))
            for w in up:
                if int(w) not in gesehen:
                    gesehen.add(int(w))
                    offen.append(int(w))
    return [(3, v) for v in sorted(gesehen - start)]


def _fragment_ocp_ersatz(va, vb, paar, gruende):
    """Rückfall, wenn occ.fragment in Gmsh in beiden Reihenfolgen scheitert (G2): die aktuellen Volumen der beiden Bauteile
    gehen als .brep nach OpenCASCADE, geschlossene Flächen (Zylinder mit Naht) werden vorher in Hälften geteilt (zwei
    deckungsgleiche geschlossene Zylinderflächen bringen das Zusammenfügen in OpenCASCADE durcheinander), dann
    BRepAlgoAPI_BuilderAlgo; das Ergebnis wird in Gmsh geladen. Rückgabe wie _fragment_versuch (daten), die Ergebnis-Volumen
    bleiben im Modell; sonst NetzFehler.
    XK1: Volumen, die über frühere Verbund-Paare schon an va/vb hängen (`_verbundene_nachbarn`), gehen mit in das
    Zusammenfügen – sonst bliebe deren Fuge an den alten Flächen und wäre im Netz getrennt (Prüfbaugruppe: ablaufseite ↔
    Grundplatte). Ihre neuen Volumen stehen in daten["nachbarn"] (neu → alt), die alten werden vom Aufrufer entfernt."""
    import gmsh
    import tempfile
    from OCP.BRep import BRep_Builder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_BuilderAlgo
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepTools import BRepTools
    from OCP.collections import List_TopoDS_Shape
    from OCP.GProp import GProp_GProps
    from OCP.ShapeFix import ShapeFix_Shape
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Compound, TopoDS_Shape
    occ = gmsh.model.occ
    fehler = NetzFehler(f"Verbund {paar}: Gmsh kann die beiden Bauteile nicht gemeinsam vernetzen – das Zusammenfügen "
                        f"liefert in beiden Reihenfolgen ein ungültiges Ergebnis ({gruende[0]}; {gruende[1]}).\n"
                        "Abhilfe: Fläche der Fuge im CAD prüfen (Bauteile exakt aufeinander, keine Haarspalten oder "
                        "Überlappungen) oder den Kontakt auf „ohne Abheben“ stellen.")
    vor = sum(float(occ.getMass(3, v)) for _, v in va + vb)
    occ.synchronize()
    vn = _verbundene_nachbarn(va, vb)
    ordner = tempfile.mkdtemp(prefix="pm1_")
    modell = os.path.join(ordner, "modell.brep")
    try:
        gmsh.write(modell)                                # aktueller OCC-Stand (auch nach früheren Verbund-Paaren)
        gesamt = TopoDS_Shape()
        BRepTools.Read_s(gesamt, modell, BRep_Builder())
        feste = []
        ex = TopExp_Explorer(gesamt, TopAbs_SOLID)
        while ex.More():
            p = GProp_GProps()
            BRepGProp.VolumeProperties_s(ex.Current(), p)
            c = p.CentreOfMass()
            feste.append((ex.Current(), np.array([c.X(), c.Y(), c.Z()]), float(p.Mass())))
            ex.Next()
        bb = np.array(gmsh.model.getBoundingBox(-1, -1))
        diag = float(np.linalg.norm(bb[3:] - bb[:3]))
        gewaehlt = []
        alt_nb = {}                                       # Nachbar-Volumen: Masse, Schwerpunkt (XK1)
        for _, v in va + vb + vn:                         # Gmsh-Volumen → Körper in der Datei (Schwerpunkt und Masse)
            m, c = float(occ.getMass(3, v)), np.array(occ.getCenterOfMass(3, v))
            if (3, v) in vn:
                alt_nb[v] = (m, c)
            d = [np.linalg.norm(c - fc) / diag + abs(m - fm) / max(m, 1e-30) for _, fc, fm in feste]
            i = int(np.argmin(d))
            if d[i] > TOL_ZUORDNUNG or i in gewaehlt:
                raise fehler
            gewaehlt.append(i)
        liste = List_TopoDS_Shape()
        for i in gewaehlt:
            t = ShapeUpgrade_ShapeDivideClosed(feste[i][0])
            t.SetNbSplitPoints(1)
            t.Perform()
            liste.Append(t.Result())
        b = BRepAlgoAPI_BuilderAlgo()
        b.SetArguments(liste)
        b.SetRunParallel(False)
        b.Build()
        c_, bau = TopoDS_Compound(), BRep_Builder()
        bau.MakeCompound(c_)
        ex = TopExp_Explorer(b.Shape(), TopAbs_SOLID)
        while ex.More():
            bau.Add(c_, ex.Current())
            ex.Next()
        ergebnis = os.path.join(ordner, "ergebnis.brep")
        heil = ShapeFix_Shape(c_)                          # ohne Heilen findet Gmsh an den geteilten Hälften keine geschlossene 1D-Schleife
        heil.Perform()
        BRepTools.Write_s(heil.Shape(), ergebnis)
        neu = [int(v) for d, v in occ.importShapes(ergebnis, highestDimOnly=False) if d == 3]
    finally:
        for f in os.listdir(ordner):
            os.unlink(os.path.join(ordner, f))
        os.rmdir(ordner)
    occ.synchronize()
    masse = {v: float(occ.getMass(3, v)) for v in neu}
    nachbarn = {}                                         # neues Volumen → altes Nachbar-Volumen (gleiche Masse, Schwerpunkt)
    frei = dict(alt_nb)
    for w in neu:
        c = np.array(occ.getCenterOfMass(3, w))
        for a, (m, ca) in frei.items():
            if abs(masse[w] - m) <= TOL_FRAGMENT_MASSE * m and np.linalg.norm(c - ca) <= TOL_ZUORDNUNG * diag:
                nachbarn[w] = a
                del frei[a]
                break
    for w in nachbarn:
        del masse[w]
    if frei or _fragment_pruefen(masse, vor):
        occ.remove([(3, v) for v in neu], recursive=True)
        occ.synchronize()
        raise fehler
    rest = set(masse)
    return {"vor": vor, "masse": masse, "von_a": rest, "von_b": rest, "nachbarn": nachbarn}


def _fragment_versuch(va, vb, tauschen):
    """Fragmentiert Kopien von va, vb (Reihenfolge a, b bzw. b, a) und prüft das Ergebnis: alle Teilvolumen positiv und
    Summe der verschiedenen Teilvolumen = Summe vorher − gemeinsames Volumen (Überschneidung). Die Originale bleiben
    unverändert. Rückgabe (ok, Grund, daten); bei ok bleiben die Ergebnis-Volumen im Modell (daten: vor, masse {Volumen: mm³},
    von_a, von_b = Teilvolumen, die Gmsh dem Bauteil zuschreibt), sonst sind Kopien und Ergebnis wieder entfernt."""
    import gmsh
    occ = gmsh.model.occ
    vor = sum(float(occ.getMass(3, v)) for _, v in va + vb)
    ca, cb = occ.copy(list(va)), occ.copy(list(vb))
    occ.synchronize()
    tags_a = {int(v) for _, v in ca}
    ein = list(cb) + list(ca) if tauschen else list(ca) + list(cb)
    ergebnis = []
    try:
        ergebnis, karte = occ.fragment(ein[:len(cb)] if tauschen else ein[:len(ca)],
                                       ein[len(cb):] if tauschen else ein[len(ca):])
        occ.synchronize()
        von_a, von_b = set(), set()
        for (_, v), aus in zip(ein, karte):
            ziel = von_a if int(v) in tags_a else von_b
            ziel.update(int(w) for d, w in aus if d == 3)
        masse = {int(w): float(occ.getMass(3, w)) for d, w in ergebnis if d == 3}
        grund = _fragment_pruefen(masse, vor)
        if not grund:
            return True, "", {"vor": vor, "masse": masse, "von_a": von_a, "von_b": von_b}
    except Exception as e:                                # Fehler im Probelauf = Reihenfolge ungeeignet
        grund = f"Fehler im Probelauf: {e}"
    try:
        occ.remove(list(ergebnis) if ergebnis else list(ca) + list(cb), recursive=True)
        occ.synchronize()
    except Exception:
        pass
    return False, grund, None


def _fragment_zuordnen(va, vb, daten, paar):
    """Teilvolumen → Bauteil ('a'/'b') nach dem gültigen Fragmentieren. Ohne Überschneidung bleibt jedes Volumen ein
    Körper (nur die Flächen werden aufgeteilt): Masse und Schwerpunkt des Teilvolumens stimmen mit einem Original überein,
    das gibt das Bauteil. (Die Zuordnung von Gmsh selbst ist hier nicht verlässlich: OpenCASCADE nennt bei deckungsgleichen
    Zylinderflächen Stücke für beide Bauteile.) Passt ein Teilvolumen zu keinem Original, ist es ein Stück aus einer
    Überschneidung oder geteilt: Liegt ein Punkt darin in beiden Bauteilen und ist es nennenswert groß, Abbruch mit
    Volumen und Ort; sonst zählt das Bauteil, in dem es liegt."""
    import gmsh
    occ = gmsh.model.occ
    masse = daten["masse"]
    alt = []
    for wer, liste in (("a", va), ("b", vb)):
        for _, v in liste:
            bb = np.array(occ.getBoundingBox(3, v))
            alt.append((wer, v, float(occ.getMass(3, v)), np.array(occ.getCenterOfMass(3, v)),
                        float(np.linalg.norm(bb[3:] - bb[:3]))))
    frei = list(range(len(alt)))
    eigen = {}
    offen = []
    for w, m in sorted(masse.items(), key=lambda x: -x[1]):
        c = np.array(occ.getCenterOfMass(3, w))
        treffer = [i for i in frei if abs(m - alt[i][2]) <= TOL_FRAGMENT_MASSE * alt[i][2]
                   and np.linalg.norm(c - alt[i][3]) <= 1e-6 * alt[i][4]]
        if treffer:
            frei.remove(treffer[0])
            eigen[w] = alt[treffer[0]][0]
        else:
            offen.append(w)
    for w in offen:
        c = [float(x) for x in occ.getCenterOfMass(3, w)]
        in_a = any(gmsh.model.isInside(3, v, c) for _, v in va)
        in_b = any(gmsh.model.isInside(3, v, c) for _, v in vb)
        if in_a and in_b and masse[w] > TOL_FRAGMENT_MASSE * daten["vor"]:
            raise NetzFehler(f"Verbund {paar}: die Bauteile überschneiden sich (gemeinsames Volumen {masse[w]:.1f} mm³ "
                             f"bei x = {c[0]:.1f}, y = {c[1]:.1f}, z = {c[2]:.1f} mm).\n"
                             "Abhilfe: im Geometriefenster „Bauteil abziehen“ (das eine Bauteil vom anderen abziehen, "
                             "z. B. Bohrung für einen Zapfen) oder die Geometrie so ändern, dass sich die Bauteile nur "
                             "berühren.")
        eigen[w] = "b" if (in_b and not in_a) else "a"
    return eigen


def verbund_fragmentieren(kontakte, vol_teil, namen):
    """Verbund-Kontakte: Volumen der beiden Bauteile gemeinsam vernetzen (occ.fragment). Rückgabe: neues vol_teil.
    PM1 (G2): OpenCASCADE liefert bei bündig anliegenden Bauteilen mit gleichen gekrümmten Flächen (Zapfen in passender
    Bohrung) in einer Reihenfolge der Bauteile ein ungültiges Ergebnis (Volumen mit negativer Masse), in der anderen ein
    gültiges: beide werden an Kopien probiert und das Ergebnis geprüft (Massenerhaltung); nur echte Überschneidung wird
    gemeldet."""
    import gmsh
    verbunden = []
    for k in kontakte:
        if k.art != "bonded" or (k.kontaktflaechen_a and k.kontaktflaechen_b):
            continue                                     # KT2 (K3): Verbund auf gewählten Flächen → getrennt, *TIE
        va = [(3, v) for v, t in vol_teil.items() if t == k.bauteil_a]
        vb = [(3, v) for v, t in vol_teil.items() if t == k.bauteil_b]
        if not va or not vb:
            continue
        paar = f"„{namen[k.bauteil_a]}“ ↔ „{namen[k.bauteil_b]}“"
        gruende = []
        for tauschen in (False, True):
            ok, grund, daten = _fragment_versuch(va, vb, tauschen)
            if ok:
                break
            gruende.append(grund)
        else:
            daten = _fragment_ocp_ersatz(va, vb, paar, gruende)
        eigen = _fragment_zuordnen(va, vb, daten, paar)
        if ok:
            # XK1 (RG-02): die Probe lief an Kopien. Kopien teilen keine Flächen mit Bauteilen, die schon über einen früheren
            # Verbund am selben Bauteil hängen (Schraube ↔ Mutter, danach Schraube ↔ Platte): das Ergebnis der Kopien zu
            # übernehmen trennte diese Fuge wieder (doppelte Knoten, P29 0 statt 132 gemeinsame Knoten, ccx konvergierte
            # nicht). Deshalb jetzt wie vor PM1 die Originale in der geprüften Reihenfolge fragmentieren – occ.fragment
            # behält dabei gemeinsame Flächen mit anderen Volumen – und die Bauteilzuordnung der Probe übernehmen.
            eigen = _fragment_original(va, vb, tauschen, daten, eigen, paar)
        else:
            alt_nb = [(3, a) for a in daten.get("nachbarn", {}).values()]
            gmsh.model.occ.remove(va + vb + alt_nb, recursive=True)   # Originale ersetzt das Ergebnis aus OpenCASCADE
            gmsh.model.occ.synchronize()
        weg = set(va + vb)
        if not ok:
            weg |= {(3, a) for a in daten.get("nachbarn", {}).values()}
        neu = {v: t for v, t in vol_teil.items() if (3, v) not in weg}
        if not ok:
            for w, a in daten.get("nachbarn", {}).items():           # XK1: Nachbar-Volumen behalten ihr Bauteil
                neu[int(w)] = vol_teil[a]
        for w, wer in eigen.items():
            neu[int(w)] = k.bauteil_a if wer == "a" else k.bauteil_b
        vol_teil = neu
        verbunden.append(k)
        # XK1: nach jedem Paar alle bisher verbundenen Paare prüfen (ein späteres Fragmentieren darf keine Fuge trennen)
        for kk in verbunden:
            if not _gemeinsame_flaechen(vol_teil, kk.bauteil_a, kk.bauteil_b):
                if kk is k:
                    raise NetzFehler(f"Verbund „{namen[k.bauteil_a]}“ ↔ „{namen[k.bauteil_b]}“: die Bauteile berühren "
                                     "sich nicht (Spalt) – im Exact-Modus werden verbundene Flächen gemeinsam vernetzt "
                                     "und müssen aufeinanderliegen.\nAbhilfe: Spalt in der Geometrie schließen.")
                raise NetzFehler(f"Verbund „{namen[kk.bauteil_a]}“ ↔ „{namen[kk.bauteil_b]}“: die gemeinsame Fuge ging "
                                 f"beim Verbinden von {paar} verloren – das Netz wäre dort nicht verbunden.\n"
                                 "Abhilfe: einen der beiden Verbund-Kontakte auf gewählte Kontaktflächen stellen "
                                 "(dann werden sie über Flächenkopplung verbunden) oder die Fuge im CAD prüfen.")
    return vol_teil


def _gemeinsame_flaechen(vol_teil, ta, tb):
    """Anzahl Gmsh-Flächen, die an ein Volumen von Bauteil ta und eines von tb grenzen (durchgehend vernetzte Fuge)."""
    import gmsh
    n = 0
    for _, f in gmsh.model.getEntities(2):
        up, _ = gmsh.model.getAdjacencies(2, f)
        if {vol_teil.get(int(v)) for v in up} == {ta, tb}:
            n += 1
    return n


def _fragment_original(va, vb, tauschen, probe, eigen_probe, paar):
    """XK1: Originale va, vb in der an Kopien geprüften Reihenfolge fragmentieren; die Ergebnis-Volumen der Probe werden
    entfernt. Jedes neue Teilvolumen bekommt das Bauteil des Probe-Volumens mit gleicher Masse und gleichem Schwerpunkt.
    Rückgabe {Volumen: 'a'|'b'}. Weicht das Ergebnis von der Probe ab (anderes Volumen, ungültige Masse): NetzFehler."""
    import gmsh
    occ = gmsh.model.occ
    bb = np.array(gmsh.model.getBoundingBox(-1, -1))
    diag = float(np.linalg.norm(bb[3:] - bb[:3]))
    vergleich = [(w, m, np.array(occ.getCenterOfMass(3, w)), eigen_probe[w]) for w, m in probe["masse"].items()]
    occ.remove([(3, w) for w in probe["masse"]], recursive=True)
    occ.synchronize()
    obj, werkzeug = (vb, va) if tauschen else (va, vb)
    ergebnis, _ = occ.fragment(list(obj), list(werkzeug))
    occ.synchronize()
    masse = {int(w): float(occ.getMass(3, w)) for d, w in ergebnis if d == 3}
    grund = _fragment_pruefen(masse, probe["vor"])
    frei = list(range(len(vergleich)))
    eigen = {}
    for w, m in masse.items():
        c = np.array(occ.getCenterOfMass(3, w))
        treffer = [i for i in frei if abs(m - vergleich[i][1]) <= TOL_FRAGMENT_MASSE * max(vergleich[i][1], 1e-30)
                   and np.linalg.norm(c - vergleich[i][2]) <= TOL_ZUORDNUNG * diag]
        if not treffer:
            grund = grund or f"Teilvolumen {m:.3f} mm³ ohne Gegenstück in der Probe"
            break
        frei.remove(treffer[0])
        eigen[w] = vergleich[treffer[0]][3]
    if not grund and frei:
        grund = f"{len(frei)} Teilvolumen der Probe fehlen"
    if grund:
        raise NetzFehler(f"Verbund {paar}: Gmsh liefert beim gemeinsamen Vernetzen ein anderes Ergebnis als in der "
                         f"Probe ({grund}).\nAbhilfe: Fläche der Fuge im CAD prüfen oder den Kontakt auf gewählte "
                         "Kontaktflächen bzw. „ohne Abheben“ stellen.")
    return eigen


def kontakt_kandidaten(auftrag, teile, diag, hinweise=None):
    """Kontaktpaare ohne Verbund (PR6): Programmflächen beider Bauteile, die näher als der Suchabstand an einer Fläche der
    Gegenseite liegen (OCP-Abstand, vorab Hüllquader). Die Auswahl der zugewandten Flächen und der Nebenseite folgt nach
    dem Vernetzen (kontakt.paare). Rückgabe [{"index", "a": [Nummern], "b": [Nummern], "such", "herkunft", "hinweis"}];
    Meldungen (EX1/E3, kein Abbruch) zusätzlich in die Liste `hinweise`."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from src.praezise.kontakt import such_abstand
    from src.praezise.vorlauf import gleitweg_tabelle
    occ = _ocp_flaechen(teile)
    out = []

    def abstaende(fa, fb, r):
        """{(Fläche a, Fläche b): Abstand} aller Paare näher als r (Hüllquader vorab)."""
        d_ = {}
        for f in fa:
            for g in fb:
                if np.any(f["box"][:3] > g["box"][3:] + r) or np.any(g["box"][:3] > f["box"][3:] + r):
                    continue
                d = BRepExtrema_DistShapeShape(f["occ"], g["occ"])
                if d.IsDone() and d.Value() <= r:
                    d_[(f["nummer"], g["nummer"])] = float(d.Value())
        return d_

    weg = gleitweg_tabelle(auftrag) if auftrag.kontakte else None
    weg = float(weg[1][-1]) if weg else 0.0
    for i, k in enumerate(auftrag.kontakte):
        if k.art == "bonded":
            continue
        such = such_abstand(k, diag)
        fa = [f for f in occ if f["bauteil"] == k.bauteil_a]
        fb = [g for g in occ if g["bauteil"] == k.bauteil_b]
        name = f"Kontakt „{auftrag.bauteile[k.bauteil_a].name}“ ↔ „{auftrag.bauteile[k.bauteil_b].name}“"
        d_ = abstaende(fa, fb, such)
        herkunft, hinweis = "suchabstand", ""
        # EX1/E3: Vernetzen bricht nie wegen der Kontaktpaarung ab. Ohne Flächen im Suchabstand (Teile berühren sich erst
        # nach großem Gleiten, Suchabstand zu klein) der Reihe nach: Kontaktorte des Rapid-Ergebnisses (großes Gleiten),
        # Suchabstand + Weg der Wegvorgabe, nächstliegende Flächen (≤ 10 % der Diagonale); sonst ohne Kontaktfeinheit
        # vernetzen und melden – die Kontaktsuche nach dem Vernetzen (kontakt.paare) bleibt davon unberührt.
        if not d_:
            d_ = _kandidaten_aus_vorlauf(auftrag, k, fa, fb, diag)
            herkunft = "rapid" if d_ else herkunft
        if not d_ and weg > 0.0:
            d_ = abstaende(fa, fb, such + weg)
            herkunft = "weg" if d_ else herkunft
        if not d_:
            alle = abstaende(fa, fb, 0.1 * diag)
            if alle:
                dmin = min(alle.values())
                d_ = {p: d for p, d in alle.items() if d <= dmin + such}
                herkunft = "naechste"
        if not d_ or herkunft != "suchabstand":
            def mm(x):
                return f"{x:.3g}".replace(".", ",")
            hinweis = (f"{name}: keine Flächen näher als der Suchabstand {mm(such)} mm – "
                       + {"rapid": "Kontaktflächen aus dem Rapid-Ergebnis (Kontaktorte beim Gleiten) übernommen.",
                          "weg": f"Kontaktflächen im Suchabstand + Weg der Wegvorgabe ({mm(such + weg)} mm) gewählt.",
                          "naechste": f"die nächstliegenden Flächen ({mm(min(d_.values(), default=0.0))} mm Abstand) als Kontaktflächen "
                                      "gewählt.",
                          "suchabstand": "ohne Kontaktfeinheit vernetzt (die Teile liegen weit auseinander). Abhilfe: "
                                         "Rapid-Rechnung vorab oder Kontaktflächen von Hand wählen."}[herkunft])
            print(f"HINWEIS {hinweis}", flush=True)
            if hinweise is not None:
                hinweise.append(hinweis)
        if not d_:
            continue
        sa = sorted({a for a, _ in d_})
        sb = sorted({b for _, b in d_})
        out.append(dict(index=i, a=sa, b=sb, such=such, teil_a=k.bauteil_a, teil_b=k.bauteil_b, herkunft=herkunft,
                        hinweis=hinweis))
    return out


VORLAUF_FLAECHE = 2.0       # EX1/E3: Kontaktort höchstens 2 Voxel (mindestens 0,5 % der Diagonale) von der Programmfläche


def _kandidaten_aus_vorlauf(auftrag, k, fa, fb, diag):
    """EX1/E3: Kontaktflächen aus dem Rapid-Ergebnis (auftrag.vorlauf: Kontaktorte je Teilschritt des großen Gleitens) –
    je Seite die Programmflächen, die einem tragenden Kontaktort ihres Bauteils nahe liegen. {(a, b): 0.0} oder {}."""
    v = getattr(auftrag, "vorlauf", None) or {}
    if "je_lastfall" in v:
        v = {"teilschritte": [t for x in v["je_lastfall"].values() for t in (x or {}).get("teilschritte") or []]}
    orte = {k.bauteil_a: [], k.bauteil_b: []}
    h = 0.0
    for t in v.get("teilschritte") or []:
        h = max(h, float(t.get("h") or 0.0))
        for b in t.get("kontakte") or []:
            if b.get("ort") is None or not (b.get("normalkraft") or 0.0) > 0.0:
                continue
            s, g = int(b.get("seite", -1)), int(b.get("gegen", -1))
            if {s, g} != {k.bauteil_a, k.bauteil_b}:
                continue
            orte[s].append(b["ort"])
            if b.get("ort_gegen") is not None:
                orte[g].append(b["ort_gegen"])
    if not orte[k.bauteil_a] or not orte[k.bauteil_b]:
        return {}
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Pnt
    tol = max(VORLAUF_FLAECHE * h, 0.005 * diag)

    def nah(flaechen, punkte):
        P = np.unique(np.round(np.asarray(punkte, float), 3), axis=0)
        out = set()
        for f in flaechen:
            lo, hi = f["box"][:3] - tol, f["box"][3:] + tol
            for p in P[np.all((P >= lo) & (P <= hi), axis=1)]:
                d = BRepExtrema_DistShapeShape(f["occ"], BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex())
                if d.IsDone() and d.Value() <= tol:
                    out.add(f["nummer"])
                    break
        return out

    sa, sb = nah(fa, orte[k.bauteil_a]), nah(fb, orte[k.bauteil_b])
    return {(a, b): 0.0 for a in sa for b in sb} if sa and sb else {}


def schraube_schnitte(auftrag, teile, vol_teil, diag):
    """Vorspannschnitt je aktiver Schraube (PR6): Kreisscheibe quer zur Schaftachse in der Mitte der gewählten
    Zylinderfläche (Schaft), mit den Volumen des Schraubenbauteils fragmentiert; Reste außerhalb des Schafts werden
    entfernt. Rückgabe (vol_teil, [{"schluessel", "bauteil", "tags", "normale", "punkt", "radius"}])."""
    import gmsh
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    occ = {f["nummer"]: f for f in _ocp_flaechen(teile)}
    out = []
    for s in auftrag.schrauben:
        if not s.aktiv:
            continue
        zyl = None
        for nr in s.flaechen:
            if nr not in occ:
                continue
            ad = BRepAdaptor_Surface(occ[nr]["occ"])
            if ad.GetType() == GeomAbs_Cylinder:
                c = ad.Cylinder()
                p0 = np.array(c.Axis().Location().Coord())
                d = np.array(c.Axis().Direction().Coord())
                v0, v1 = ad.FirstVParameter(), ad.LastVParameter()
                zyl = (p0 + d * 0.5 * (v0 + v1), d / np.linalg.norm(d), float(c.Radius()), nr)
                break
        name = s.anzeige or "Schraubenvorspannung"
        if zyl is None:
            raise NetzFehler(f"„{name}“: unter den gewählten Flächen ist keine Zylinderfläche (Schaft der Schraube).\n"
                             "Abhilfe: die Mantelfläche des Schafts wählen.")
        punkt, normale, radius, nr = zyl
        teil = occ[nr]["bauteil"] if s.bauteil is None else int(s.bauteil)
        vols = [(3, v) for v, t in vol_teil.items() if t == teil]
        scheibe = gmsh.model.occ.addDisk(*map(float, punkt), 1.5 * radius, 1.5 * radius, zAxis=[float(x) for x in normale])
        _, karte = gmsh.model.occ.fragment(vols, [(2, scheibe)])
        gmsh.model.occ.synchronize()
        neu = {v: t for v, t in vol_teil.items() if (3, v) not in vols}
        for (_, v), aus in zip(vols, karte):
            for dd, v2 in aus:
                if dd == 3:
                    neu[int(v2)] = teil
        vol_teil = neu
        for _, t in gmsh.model.getEntities(2):                 # Scheibe außerhalb des Schafts
            if not len(gmsh.model.getAdjacencies(2, t)[0]):
                gmsh.model.occ.remove([(2, t)], recursive=True)
        gmsh.model.occ.synchronize()
        tags = []
        for _, t in gmsh.model.getEntities(2):
            up = [int(v) for v in gmsh.model.getAdjacencies(2, t)[0]]
            c_ = np.array(gmsh.model.occ.getCenterOfMass(2, t))
            if len(up) == 2 and all(vol_teil.get(v) == teil for v in up) and abs((c_ - punkt) @ normale) <= 1e-6 * diag:
                tags.append(int(t))
        if not tags:
            raise NetzFehler(f"„{name}“: der Vorspannschnitt in der Schaftmitte trennt die Schraube nicht.\nAbhilfe: Geometrie "
                             "der Schraube prüfen (Schaft als Teil desselben Körpers).")
        out.append(dict(schluessel=s.schluessel or name, bauteil=teil, tags=tags, normale=normale.tolist(),
                        punkt=punkt.tolist(), radius=radius))
    return vol_teil, out


def _punkt_in_flaeche(tag):
    """Ein Punkt im Inneren einer Gmsh-Fläche (Knoten des Flächennetzes ohne Rand, sonst Mitte der Parametrisierung)."""
    import gmsh
    _, xyz, _ = gmsh.model.mesh.getNodes(2, tag, includeBoundary=False)
    if len(xyz):
        return np.asarray(xyz, float).reshape(-1, 3)[:3]
    lo, hi = gmsh.model.getParametrizationBounds(2, tag)
    # vor dem Vernetzen (PR6, Kontaktzonen): Raster in der Parametrisierung – Ringflächen haben in der Mitte kein Material
    for a, b in [(0.5, 0.5), (0.3, 0.3), (0.7, 0.7)] + [(x, y) for x in np.linspace(0.05, 0.95, 10)
                                                       for y in np.linspace(0.05, 0.95, 10)]:
        uv = [lo[0] + a * (hi[0] - lo[0]), lo[1] + b * (hi[1] - lo[1])]
        if gmsh.model.isInside(2, tag, uv, parametric=True):
            return np.asarray(gmsh.model.getValue(2, tag, uv), float).reshape(1, 3)
    raise NetzFehler(f"Gmsh-Fläche {tag}: kein Punkt im Inneren gefunden (Zuordnung nach dem Verbund).")


def rest_zuordnen(rest, gf, vol_teil, teile, diag):
    """Vom Fragmentieren geteilte Flächen: Programmfläche, auf der Punkte im Inneren der Gmsh-Fläche liegen (je Bauteil)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Pnt
    occ = _ocp_flaechen(teile)
    tol = 1e-6 * diag
    nach_tag = {g["tag"]: g for g in gf}
    zu = {}
    for tag in rest:
        pkt = _punkt_in_flaeche(tag)
        nummern = []
        for t in sorted({vol_teil[v] for v in nach_tag[tag]["volumen"] if v in vol_teil}):
            treffer = []
            for f in occ:
                if f["bauteil"] != t:
                    continue
                b = f["box"]
                if np.any(pkt.min(0) < b[:3] - tol) or np.any(pkt.max(0) > b[3:] + tol):
                    continue
                d = 0.0
                for p in pkt:
                    e = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex(), f["occ"])
                    d = max(d, e.Value() if e.IsDone() else math.inf)
                if d <= tol:
                    treffer.append(f["nummer"])
            if len(treffer) > 1:
                raise NetzFehler(f"Flächenzuordnung mehrdeutig: geteilte Gmsh-Fläche {tag} liegt auf den Programmflächen "
                                 f"{[n + 1 for n in treffer]}.\nAbhilfe: Geometrie prüfen (überlappende Flächen).")
            nummern += treffer
        if not nummern:
            raise NetzFehler(f"Geteilte Gmsh-Fläche {tag} liegt auf keiner Programmfläche.\nAbhilfe: Geometrie prüfen.")
        zu[tag] = nummern
    return zu


# ---------------------------------------------------------------------------------------------- Netz
def tet10_ungueltig(X, tets, kanten=KANTEN_CCX):
    """Je Tet10 die kleinste Jacobi-Determinante an Ecken und den 4 Integrationspunkten, bezogen auf den Median aller
    Elemente (wie die Prüfung in ccx e_c3d). Rückgabe: bool-Feld „ungültig“ (≤ 10⁻⁶)."""
    a, b = 0.1381966011250105, 0.5854101966249685
    pkt = [(a, a, a), (b, a, a), (a, b, a), (a, a, b), (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    P = X[tets]
    dL = np.array([[-1, 1, 0, 0], [-1, 0, 1, 0], [-1, 0, 0, 1]], float)
    detmin = np.full(len(tets), np.inf)
    for r, s, t in pkt:
        L = np.array([1 - r - s - t, r, s, t])
        dN = np.zeros((3, 10))
        for i in range(4):
            dN[:, i] = (4 * L[i] - 1) * dL[:, i]
        for m, (i, j) in enumerate(kanten):
            dN[:, 4 + m] = 4 * (L[i] * dL[:, j] + L[j] * dL[:, i])
        detmin = np.minimum(detmin, np.linalg.det(np.einsum("an,mnc->mac", dN, P)))
    ref = np.median(np.abs(detmin)) if len(detmin) else 1.0
    return detmin <= 1e-6 * ref


def netz_auslesen(vol_teil, zuordnung, schnitte=()):
    """Tet10 (C3D10-Reihenfolge), Bauteil je Element, Tri6 je Programmfläche und je Vorspannschnitt; Begradigung
    ungültiger gekrümmter Elemente. Rückgabe: (Netz, Kennzahlen)."""
    import gmsh
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    xyz = np.asarray(xyz, float).reshape(-1, 3)
    idx = np.full(int(tags.max()) + 1, -1, dtype=np.int64)
    idx[tags.astype(np.int64)] = np.arange(len(tags))
    tets, teil, sj, ga = [], [], [], []
    for _, v in gmsh.model.getEntities(3):
        et, nt = gmsh.model.mesh.getElementsByType(11, v)
        if not len(et):
            continue
        tets.append(idx[nt.astype(np.int64)].reshape(-1, 10))
        teil.append(np.full(len(et), vol_teil[int(v)], dtype=np.int64))
        sj.append(np.asarray(gmsh.model.mesh.getElementQualities(et, "minSJ")))
        ga.append(np.asarray(gmsh.model.mesh.getElementQualities(et, "gamma")))
    if not tets:
        raise NetzFehler("Gmsh hat keine Tetraeder erzeugt.\nAbhilfe: Netzgröße prüfen; Geometrie bereinigen.")
    tets, teil, sj, ga = np.vstack(tets), np.concatenate(teil), np.concatenate(sj), np.concatenate(ga)
    # Optimierung hoher Ordnung gescheitert (nicht positive skalierte Jacobi-Determinante): Mittelknoten auf die
    # Kantenmitte (ein gerades Tet10 ist bei gültigen Ecken immer gültig)
    krumm = np.nonzero(sj <= 0.0)[0]
    for e in krumm:
        for m, (a, b) in zip(range(4, 10), KANTEN_GMSH):
            xyz[tets[e, m]] = 0.5 * (xyz[tets[e, a]] + xyz[tets[e, b]])
    tets = tets[:, ORD_GMSH_CCX]
    benutzt = np.unique(tets)
    neu = np.full(len(xyz), -1, dtype=np.int64)
    neu[benutzt] = np.arange(len(benutzt))
    knoten = xyz[benutzt]
    tets = neu[tets]
    ungueltig = tet10_ungueltig(knoten, tets)
    fl = {}
    for tag, nummern in zuordnung.items():
        _, nt = gmsh.model.mesh.getElementsByType(9, tag)
        if not len(nt):
            continue
        tri = neu[idx[nt.astype(np.int64)].reshape(-1, 6)]
        for n in nummern:
            fl.setdefault(int(n), []).append(tri)
    netz = Netz(knoten=knoten, tets=tets, tet_teil=teil, flaechen_tri={k: np.vstack(v) for k, v in fl.items()})
    for s in schnitte:                                   # Vorspannschnitt auftrennen (PR6)
        tris = [neu[idx[nt.astype(np.int64)].reshape(-1, 6)] for nt in
                (gmsh.model.mesh.getElementsByType(9, t)[1] for t in s["tags"]) if len(nt)]
        if tris:
            netz.schnitt_trennen(s["schluessel"], np.vstack(tris), s["punkt"], s["normale"], s["bauteil"])
    return netz, dict(begradigt=int(len(krumm)), ungueltig=int(ungueltig.sum()), sj=sj, gamma=ga)


def netzguete(netz, roh):
    """Kennzahlen der Netzgüte (Doku 51 § 5): Größe, skalierte Jacobi-Determinante, Gamma, Seitenverhältnis, Kanten."""
    p = netz.knoten[netz.tets[:, :4]]
    kanten = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)]
    lk = np.array([np.linalg.norm(p[:, a] - p[:, b], axis=1) for a, b in kanten])
    vol = np.abs(np.einsum("ij,ij->i", p[:, 1] - p[:, 0], np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 0]))) / 6
    flaeche = sum(0.5 * np.linalg.norm(np.cross(p[:, b] - p[:, a], p[:, c] - p[:, a]), axis=1) for a, b, c in SEITEN_ECKEN)
    sv = lk.max(axis=0) / (2 * math.sqrt(6) * 3 * vol / np.maximum(flaeche, 1e-300))
    sj, ga = roh["sj"], roh["gamma"]
    return dict(tets=int(len(netz.tets)), knoten=int(len(netz.knoten)), fhg=int(netz.n_fhg),
                volumen=float(vol.sum()), kante_min=float(lk.min()), kante_mittel=float(lk.mean()),
                kante_max=float(lk.max()), minSJ_min=float(sj.min()), minSJ_p01=float(np.percentile(sj, 0.1)),
                minSJ_unter_0_1=int((sj < 0.1).sum()), gamma_min=float(ga.min()), gamma_mittel=float(ga.mean()),
                seitenverh_max=float(sv.max()), seitenverh_p99=float(np.percentile(sv, 99)),
                seitenverh_mittel=float(sv.mean()), begradigt=roh["begradigt"], ungueltig=roh["ungueltig"])


def _optionen(vorgaben, h_max, h_min, verfahren):
    import gmsh
    gmsh.option.setNumber("Mesh.MeshSizeMax", h_max)
    gmsh.option.setNumber("Mesh.MeshSizeMin", h_min)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", int(vorgaben.kruemmung or 0))
    gmsh.option.setNumber("Mesh.Algorithm", 6)
    gmsh.option.setNumber("Mesh.Algorithm3D", VERFAHREN_3D[verfahren])
    gmsh.option.setNumber("Mesh.ElementOrder", int(vorgaben.ordnung))
    gmsh.option.setNumber("Mesh.SecondOrderLinear", 0)
    gmsh.option.setNumber("Mesh.HighOrderOptimize", int(vorgaben.optimierung_hoch))
    gmsh.option.setNumber("Mesh.Optimize", 1)
    gmsh.option.setNumber("Mesh.OptimizeNetgen", 1 if verfahren == "delaunay" else 0)
    # Kanten und Flächen nacheinander vernetzen: mehrkernig ist das Netz bei gleicher Eingabe nicht gleich (T03: 19 761
    # bzw. 20 133 FHG, Doku 33 „PR2“); mehrkernig bleibt nur HXT (3D)
    gmsh.option.setNumber("Mesh.MaxNumThreads1D", 1)
    gmsh.option.setNumber("Mesh.MaxNumThreads2D", 1)


def _erzeuge_3d(einzeln, vorgaben):
    """Tet10-Netz erzeugen. Gmsh vernetzt alle Delaunay-Volumen in einem gemeinsamen Durchgang; liegen zwei Bauteile mit
    Kontakt (ohne Verbund) flächig aufeinander, schneiden sich ihre getrennten Flächennetze darin („PLC Error: A segment
    and a facet intersect“, PR6: Überlappstoß). `einzeln`: Flächen gemeinsam, dann jedes Volumen für sich (nur das
    sichtbare), danach Ordnung 2 und Optimierung hoher Ordnung wie im gemeinsamen Durchgang."""
    import gmsh
    if not einzeln:
        gmsh.model.mesh.generate(3)
        return
    ordnung = int(vorgaben.ordnung)
    gmsh.option.setNumber("Mesh.ElementOrder", 1)
    gmsh.model.mesh.generate(2)
    vols = gmsh.model.getEntities(3)
    gmsh.option.setNumber("Mesh.MeshOnlyVisible", 1)
    try:
        for v in vols:
            gmsh.model.setVisibility(vols, 0)
            gmsh.model.setVisibility([v], 1)
            gmsh.model.mesh.generate(3)
    finally:
        gmsh.model.setVisibility(vols, 1)
        gmsh.option.setNumber("Mesh.MeshOnlyVisible", 0)
        gmsh.option.setNumber("Mesh.ElementOrder", ordnung)
    gmsh.model.mesh.setOrder(ordnung)
    if int(vorgaben.optimierung_hoch) in (2, 3):
        gmsh.model.mesh.optimize("HighOrderElastic")
    if int(vorgaben.optimierung_hoch) in (1, 2):
        gmsh.model.mesh.optimize("HighOrder")


def vernetze(auftrag, brep_pfad, rueck=melde):
    """Auftrag + B-Rep → (Netz, Info). Gmsh wird hier geladen (nur in diesem Prozess)."""
    zeiten = {}
    t0 = time.perf_counter()
    v = auftrag.netz
    feld = groessenfeld_laden(v.groessenfeld, os.path.dirname(os.path.abspath(brep_pfad))) if v.groessenfeld else None
    if int(v.ordnung) != 2:
        raise NetzFehler("Nur quadratische Tetraeder (Tet10, Ordnung 2) sind vorgesehen.")
    if v.verfahren_3d not in VERFAHREN_3D:
        raise NetzFehler(f"Unbekanntes 3D-Verfahren „{v.verfahren_3d}“ (delaunay oder hxt).")
    from src.praezise.ccx_lauf import threads_standard
    threads = int(v.threads or threads_standard())
    rueck(phase="vernetzen", schritt=1, text="Geometrie laden")
    teile = teile_lesen(brep_pfad)
    if len(teile) != len(auftrag.bauteile):
        raise NetzFehler(f"Die Geometrie hat {len(teile)} Bauteile, der Auftrag {len(auftrag.bauteile)}.")
    gmsh = gmsh_start(threads)
    gmsh.model.occ.importShapes(brep_pfad, highestDimOnly=False)
    gmsh.model.occ.synchronize()
    bb = np.array(gmsh.model.getBoundingBox(-1, -1))
    diag = float(np.linalg.norm(bb[3:] - bb[:3]))
    vol_teil = volumen_zuordnen(teile, diag)
    zeiten["laden"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    rueck(phase="vernetzen", schritt=2, text="Flächen zuordnen")
    zu, _, kenn = flaechen_zuordnen(auftrag.flaechen, gmsh_flaechen(), vol_teil, diag, streng=True, teile=teile)
    verbund = [k for k in auftrag.kontakte if k.art == "bonded"]
    rest = []
    if verbund:
        rueck(phase="vernetzen", schritt=3, text=f"Verbund: {len(verbund)} Paar(e) gemeinsam vernetzen")
        vol_teil = verbund_fragmentieren(verbund, vol_teil, [b.name for b in auftrag.bauteile])
    schnitte = []
    if any(s.aktiv for s in auftrag.schrauben):           # PR6: Vorspannschnitt im Schaft
        rueck(phase="vernetzen", schritt=3, text="Schrauben: Vorspannschnitt im Schaft")
        vol_teil, schnitte = schraube_schnitte(auftrag, teile, vol_teil, diag)
    if verbund or schnitte:
        gf = gmsh_flaechen()
        zu, rest, _ = flaechen_zuordnen(auftrag.flaechen, gf, vol_teil, diag, streng=False, teile=teile)
        sc_tags = {t for s in schnitte for t in s["tags"]}
        rest = [t for t in rest if t not in sc_tags]
    kontakt_hinweise = []
    kandidaten = (kontakt_kandidaten(auftrag, teile, diag, kontakt_hinweise)
                  if any(k.art != "bonded" for k in auftrag.kontakte) else [])
    zeiten["zuordnung"] = time.perf_counter() - t0
    h_max = float(v.h_max or diag / 20.0)
    h_min = float(v.h_min or h_max / 20.0)
    feld_datei = None
    if feld is not None:                                 # Größenfeld (PR3): Grenzen aus dem Feld
        h_max = feld.h_max
        h_min = min(feld.h_min, float(feld.info.get("h_min", feld.h_min)))
        feld_datei = feld.schreibe_gmsh(os.path.join(os.path.dirname(os.path.abspath(brep_pfad)), "groesse.bin"))
    # Kontaktzonen (PR6): mit ausdrücklicher Vorgabe kontakt_h bzw. ohne Größenfeld beide Seiten h_k (wie bisher, P14/P16/
    # P18). Mit Größenfeld ohne Vorgabe (Fenster, UA2/U35): Größen je Paar und Seite aus dem Feld (netzsteuerung.
    # kontakt_groessen: örtliche Größe/kontakt_teiler auf der Nebenseite, Hauptseite gröber) – CalculiX braucht die
    # feinere Nebenseite, die gröbere Hauptseite spart Kontaktelemente
    kontakt_def = None
    auto = ((feld.info.get("kontakt") or {}).get("paare") or {}) if feld is not None else {}
    if kandidaten and (v.kontakt_h or feld is None or auto):
        h_k = float(v.kontakt_h or h_max / 3.0)
        haupt = 1.0
        if feld is not None and not v.kontakt_h:
            for kd in kandidaten:
                p = auto.get(str(kd["index"]))
                if p:
                    kd.update(neben_netz=p["neben"], h_neben=p["h_neben"], h_haupt=p["h_haupt"], fl_a=p.get("fl_a"),
                              fl_b=p.get("fl_b"), h_geometrie=p.get("h_geometrie"), spiel=p.get("spiel"))
            h_k = min((kd["h_neben"] for kd in kandidaten if "h_neben" in kd), default=h_k)
            haupt = max((kd["h_haupt"] / kd["h_neben"] for kd in kandidaten if "h_neben" in kd), default=1.0)
        h_min = min(h_min, h_k)
        zu_vor = dict(zu)
        if rest:
            zu_vor.update(rest_zuordnen(rest, gmsh_flaechen(), vol_teil, teile, diag))
        kontakt_def = (kandidaten, vol_teil, zu_vor, h_k, haupt)
    nachskaliert, runden = None, 0
    while True:
        verfahren = v.verfahren_3d
        for versuch in (1, 2):
            t0 = time.perf_counter()
            rueck(phase="vernetzen", schritt=4, text=f"Tet10 vernetzen (h {h_min:.3g}…{h_max:.3g} mm, {verfahren}"
                                                     f"{', Größenfeld' if feld is not None else ''})")
            gmsh.model.mesh.clear()
            _optionen(v, h_max, h_min, verfahren)
            if feld is not None or kontakt_def is not None:
                _feld_setzen(feld_datei, h_max, kontakt_def)
            try:
                _erzeuge_3d(einzeln=bool(kandidaten), vorgaben=v)
            except Exception as e:                                  # noqa: BLE001 – Gmsh meldet Fehler als Exception
                raise NetzFehler(f"Gmsh konnte nicht vernetzen: {e}\nAbhilfe: Netzgröße ändern oder Geometrie bereinigen "
                                 "(sehr kleine Kanten/Flächen, Selbstdurchdringung).") from None
            zeiten["vernetzen"] = time.perf_counter() - t0
            t0 = time.perf_counter()
            rueck(phase="vernetzen", schritt=5, text="Netz prüfen")
            zu_alle = dict(zu)
            if rest:
                zu_alle.update(rest_zuordnen(rest, gmsh_flaechen(), vol_teil, teile, diag))
            netz, roh = netz_auslesen(vol_teil, zu_alle, schnitte)
            zeiten["auslesen"] = time.perf_counter() - t0
            if not roh["ungueltig"]:
                break
            if verfahren == "hxt" and versuch == 1:
                verfahren = "delaunay"
                continue
            raise NetzFehler(f"Netz ungültig: {roh['ungueltig']} Tetraeder flach oder verdreht.\nAbhilfe: feiner oder gröber "
                             "vernetzen, sehr kleine Kanten/Flächen der Geometrie bereinigen.")
        if feld is None or runden >= NACHSKALIEREN_MAX or netz.n_fhg <= int(v.fhg_max):
            break
        # Voranschlag des Felds zu tief (Doku 51 § 6, ±20…26 %): Feld gleichmäßig vergröbern und neu vernetzen statt
        # abzubrechen (Ziel 95 %, 90 %, … der Obergrenze; UA2: einmal genügte bei Messhalterung „Mittel“ nicht, 515 052 FHG).
        # EX3: Faktor mit Exponent 1/2 statt 1/3 – die FHG fallen gemessen nur mit h⁻² (Spindel_kurz mit Referenz: × 1,36 →
        # 717 831 / 378 252 = 1,90 statt 2,52; × 1,12 → 1,26), mit 1/3 blieb das Netz nach zwei Runden knapp darüber (KR4b)
        runden += 1
        f_ = (netz.n_fhg / ((1.0 - 0.05 * runden) * int(v.fhg_max))) ** NACHSKALIEREN_EXPONENT
        if f_ * (nachskaliert or 1.0) > NACHSKALIEREN_GESAMT:
            break                                        # Obergrenze viel zu klein → Meldung unten statt Klotz-Netz
        nachskaliert = f_ * (nachskaliert or 1.0)
        rueck(phase="vernetzen", schritt=4, text=f"Netz zu groß ({netz.n_fhg:,} FHG): Größenfeld × {f_:.2f}, "
                                                 "neu vernetzen".replace(",", " "))
        feld.h = (feld.h * f_).astype(np.float32)
        for kd in kandidaten:                            # Kontaktgrößen aus dem Feld (UA2) mit vergröbern
            if "h_neben" in kd:
                kd["h_neben"], kd["h_haupt"] = kd["h_neben"] * f_, kd["h_haupt"] * f_
        h_max, h_min = feld.h_max, h_min * f_
        feld_datei = feld.schreibe_gmsh(feld_datei)
    fehlt = sorted(f.nummer for f in auftrag.flaechen if f.nummer not in netz.flaechen_tri)
    if fehlt:
        raise NetzFehler(f"Programmflächen ohne Netz: {[n + 1 for n in fehlt[:8]]}.\nAbhilfe: Geometrie prüfen.")
    if netz.n_fhg > int(v.fhg_max):
        raise NetzFehler(f"Das Netz hat {netz.n_fhg:,} Freiheitsgrade, die Obergrenze ist {int(v.fhg_max):,}.\n"
                         "Abhilfe: Elementgröße h_max erhöhen oder die Obergrenze anheben (Rechenzeit, Speicher)."
                         .replace(",", " "))
    kontakt_hinweise += kontakt_zu_grob(kandidaten, [b.name for b in auftrag.bauteile])
    if feld is not None:
        h_ = vergroebert_hinweis(feld.info.get("vergroebert"), nachskaliert, int(v.fhg_max), netz.n_fhg)
        if h_:
            kontakt_hinweise.append(h_)
    guete = netzguete(netz, roh)
    gmsh.finalize()
    info = dict(h_max=h_max, h_min=h_min, kruemmung=int(v.kruemmung or 0), verfahren=verfahren, threads=threads,
                diagonale=diag, zuordnung={str(n): [t for t, ns in zu_alle.items() if n in ns]
                                           for n in sorted(netz.flaechen_tri)},
                zuordnung_kennzahlen=kenn, verbund=[[k.bauteil_a, k.bauteil_b] for k in verbund],
                geteilte_flaechen=len(rest), guete=guete, zeiten=zeiten, kontakte=kandidaten,
                kontakt_hinweise=kontakt_hinweise,
                kontakt_h=kontakt_def[3] if kontakt_def else None,
                kontakt_haupt_faktor=kontakt_def[4] if kontakt_def else None,
                schnitte=[{k_: s[k_] for k_ in ("schluessel", "bauteil", "normale", "punkt", "radius")} for s in schnitte])
    if feld is not None:
        info["groessenfeld"] = dict(gitter=feld.schritt, knoten=[int(k) for k in feld.n],
                                    fhg_schaetzung=feld.info.get("fhg_schaetzung"), anteile=feld.info.get("anteile"),
                                    nachskaliert=nachskaliert,
                                    kontakt_rundungen=feld.info.get("kontakt_rundungen") or [])   # EX6: Inkremente
    return netz, info


# ---------------------------------------------------------------------------------------------- Größenfeld (PR3)
def groessenfeld_laden(vorgabe, ordner):
    """Größenfeld aus `Netzvorgaben.groessenfeld` ({"datei": Pfad, relativ zum Arbeitsordner oder absolut})."""
    from src.praezise.netzsteuerung import Groessenfeld
    pfad = vorgabe.get("datei") if isinstance(vorgabe, dict) else None
    if not pfad:
        raise NetzFehler("Größenfeld ohne Datei angegeben.\nAbhilfe: ohne Größenfeld vernetzen.")
    pfad = pfad if os.path.isabs(pfad) else os.path.join(ordner, pfad)
    if not os.path.isfile(pfad):
        raise NetzFehler(f"Größenfeld „{pfad}“ fehlt.\nAbhilfe: Netzsteuerung neu berechnen oder ohne Größenfeld vernetzen.")
    return Groessenfeld.laden(pfad)


KONTAKT_ZUWACHS = 0.3       # Kontaktzone: Elementgröße wächst um 0,3 mm je mm Abstand (≈ 30 % je Elementlage)


ZU_GROB = 1.25          # EX2: Kontaktnetz mehr als 25 % gröber als die Grenze aus Spiel/Krümmung/Breite → Hinweis


def kontakt_zu_grob(kandidaten, namen):
    """EX2 (Punkt 0c): Hinweis je Kontaktpaar, dessen Netzgröße (Nebenseite) gröber ist als die Grenze aus der Geometrie
    (netzsteuerung.kontakt_groessen: h_geometrie) – z. B. Größe von Hand oder Obergrenze der Freiheitsgrade erreicht. Exact
    Grob rechnete solche Fälle ohne Meldung um +2,5 … +114 % falsch (Doku 33 „EX2“)."""
    out = []
    for kd in kandidaten or []:
        hg, hn = kd.get("h_geometrie"), kd.get("h_neben")
        if not hg or not hn or hn <= ZU_GROB * hg:
            continue
        ta, tb = kd.get("teil_a"), kd.get("teil_b")
        name = (f"Kontakt „{namen[ta]}“ ↔ „{namen[tb]}“" if isinstance(ta, int) and isinstance(tb, int)
                and max(ta, tb) < len(namen) else "Kontakt")
        spiel = kd.get("spiel")
        out.append(f"{name}: Netz an der Kontaktfläche zu grob für "
                   + (f"das Spiel {spiel:.3g} mm" if spiel else "die Form der Fläche")
                   + f" (Elemente {hn:.2g} mm, nötig etwa {hg:.2g} mm) – Kräfte und Momente am Kontakt können deutlich "
                   "falsch sein (gemessen bis +114 %). Abhilfe: Kontakt-Netzgröße in den erweiterten Einstellungen auf "
                   "„automatisch“ stellen, Obergrenze der Freiheitsgrade erhöhen oder Feinheit „Mittel“ wählen.")
    return out


def vergroebert_hinweis(stufen, nachskaliert, fhg_max, n_fhg):
    """EX3: Hinweis am Ergebnis, wenn das Netz wegen der Obergrenze der Freiheitsgrade gröber ist als die Netzsteuerung
    verlangt (gestuft in netzsteuerung.groessenfeld, danach gleichmäßig hier) – sonst None."""
    stufen = dict(stufen or {})
    if not stufen and not nachskaliert:
        return None
    kontakt = "alles mit Kontakt" in stufen or bool(nachskaliert)
    zahl = f"{int(fhg_max):,}".replace(",", " ")
    netz_zahl = f"{int(n_fhg):,}".replace(",", " ")
    return (f"Netz vergröbert, damit die Obergrenze von {zahl} Freiheitsgraden eingehalten wird (Netz {netz_zahl} FHG): "
            + ("zuerst wo die Spannung klein ist, dann auch an den Kontaktflächen" if kontakt
               else "nur wo die Spannung klein ist bzw. außerhalb der Kontaktflächen")
            + ". Für ein genaueres Ergebnis die Obergrenze in den Exact-Einstellungen erhöhen (Rechenzeit, Speicher).")


def _feld_setzen(datei, h_max, kontakt=None):
    """Hintergrundfeld der Netzgröße: Größenfeld als Gmsh-Feld „Structured“ (trilinear auf dem Gitter, außerhalb
    h_max; PR3) und/oder Kontaktzonen (PR6), zusammen als Minimum. Größenfeld: Größen aus Eckpunkten und Rand werden
    nicht ins Innere fortgesetzt (sonst bestimmt eine feine Kante das ganze Volumen); die Krümmungsanpassung übernimmt
    das Feld. Kontaktzone je Seite eines Paars: Abstand zu den Kontaktflächen der Gegenseite, bis 2·h Abstand h,
    danach Zuwachs KONTAKT_ZUWACHS bis h_max, nur in den Volumen dieser Seite (Feld „Restrict“); h = h_k auf der
    Nebenseite bzw. mit Größenfeld ohne Vorgabe (UA2) Abstand zu den eigenen Kontaktflächen der Seite (kd["fl_a"/"fl_b"],
    ganz verfeinert) mit h = kd["h_neben"] bzw. kd["h_haupt"]."""
    import gmsh
    f = gmsh.model.mesh.field
    for fid in list(f.list()):
        f.remove(fid)
    ids = []
    if datei is not None:
        fid = f.add("Structured", 1)
        f.setString(fid, "FileName", datei)
        f.setNumber(fid, "TextFormat", 0)
        f.setNumber(fid, "SetOutsideValue", 1)
        f.setNumber(fid, "OutsideValue", float(h_max))
        ids.append(fid)
        gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        # Krümmung steckt im Feld (belastete Rundungen fein, unbelastete nur die Form, netzsteuerung) – die eigene
        # Anpassung von Gmsh verfeinerte jede Rundung (Messhalterung: 559 000 statt 318 000 FHG laut Voranschlag)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    if kontakt is not None:
        kandidaten, vol_teil, zu, h_k0, _ = kontakt
        tags_von = {}
        for tag, nummern in zu.items():
            for n in nummern:
                tags_von.setdefault(int(n), []).append(int(tag))
        nid = 10
        for kd in kandidaten:
            for seite, gegen in (("a", "b"), ("b", "a")):
                if "h_neben" in kd:                             # Größenfeld ohne Vorgabe (UA2): je Paar und Seite
                    h_k = kd["h_neben"] if kd["neben_netz"] == seite else kd["h_haupt"]
                else:
                    h_k = h_k0
                breite = 2.0 * float(h_k)
                if kd.get(f"fl_{seite}") and kd["neben_netz"] == seite:     # UA2: Nebenseite – eigene Kontaktflächen ganz
                    ziel = sorted({t for n in kd[f"fl_{seite}"] for t in tags_von.get(int(n), [])})
                elif kd.get(f"fl_{gegen}"):                     # UA2: Hauptseite – im Suchabstand um die Nebenseite
                    ziel = sorted({t for n in kd[f"fl_{gegen}"] for t in tags_von.get(int(n), [])})
                    breite = max(breite, float(kd.get("such") or 0.0))
                else:
                    ziel = sorted({t for n in kd[gegen] for t in tags_von.get(int(n), [])})
                if not ziel:
                    continue
                teil_seite = kd.get(f"teil_{seite}")
                vols = [v for v, t in vol_teil.items() if t == teil_seite]
                if not vols:
                    continue
                d, th, r = nid, nid + 1, nid + 2
                nid += 3
                f.add("Distance", d)
                f.setNumbers(d, "SurfacesList", ziel)
                f.setNumber(d, "Sampling", 40)
                f.add("Threshold", th)
                f.setNumber(th, "InField", d)
                f.setNumber(th, "SizeMin", float(h_k))
                f.setNumber(th, "SizeMax", float(h_max))
                f.setNumber(th, "DistMin", breite)
                f.setNumber(th, "DistMax", breite + (float(h_max) - float(h_k)) / KONTAKT_ZUWACHS)
                f.add("Restrict", r)
                f.setNumber(r, "InField", th)
                f.setNumbers(r, "VolumesList", vols)
                flaechen = sorted({int(t) for v in vols for _, t in gmsh.model.getBoundary([(3, v)], oriented=False)})
                f.setNumbers(r, "SurfacesList", flaechen)
                kurven = sorted({int(t) for s in flaechen for _, t in gmsh.model.getBoundary([(2, s)], oriented=False)})
                f.setNumbers(r, "CurvesList", kurven)
                ids.append(r)
    if not ids:
        return
    if len(ids) == 1:
        f.setAsBackgroundMesh(ids[0])
    else:
        m = f.add("Min", 9)
        f.setNumbers(m, "FieldsList", ids)
        f.setAsBackgroundMesh(m)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Vernetzer der Exact-Rechnung (eigener Prozess)")
    ap.add_argument("ordner")
    ap.add_argument("--auftrag", default="auftrag.json")
    ap.add_argument("--brep", default="modell.brep")
    ap.add_argument("--netz", default="netz.npz")
    ap.add_argument("--info", default="netz_info.json")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    try:
        auftrag = Auftrag.laden(os.path.join(a.ordner, a.auftrag))
        netz, info = vernetze(auftrag, os.path.join(a.ordner, a.brep))
    except NetzFehler as e:
        print("FEHLER " + str(e).replace("\n", " | "), flush=True)
        return 2
    t1 = time.perf_counter()
    netz.speichern(os.path.join(a.ordner, a.netz))
    info["zeiten"]["speichern"] = time.perf_counter() - t1
    info["zeiten"]["gesamt"] = time.perf_counter() - t0
    with open(os.path.join(a.ordner, a.info), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    g = info["guete"]
    melde(phase="vernetzen", schritt=6, text=f"fertig: {g['tets']} Tet10, {g['fhg']} FHG, min. skal. Jacobi "
                                              f"{g['minSJ_min']:.2f}, {info['zeiten']['gesamt']:.1f} s")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                            # noqa: BLE001
        pass
    sys.exit(main())
