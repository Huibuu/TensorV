"""Wärmeabfuhr an Luft als Standard (Paket TW1, Entscheid, Befund N17).

Jede Wärmerechnung (Rapid und Exact) hat auf allen freien Außenflächen, die keine eigene Wärme-Randbedingung tragen und
in keinem Kontakt liegen, automatisch Konvektion an ruhender Luft. Ohne sie wäre der stationäre Endzustand „alles so
warm wie die wärmste Fläche“ (die zugeführte Wärme hätte keine Senke) – physikalisch richtig, aber für ein Bauteil in
Luft nicht das, was der Anwender erwartet.

Datenmodell (Projektdatei, `waerme`-Block, Schlüssel `luft`; fehlt er = Standard):

    {"aktiv": True, "h": 7.5, "t_umgebung": None, "ausnahmen": [[Bauteilindex, Flächen-Hash], …]}

* `aktiv`      False = ganz „wärmedicht“ (nur die ausdrücklich gesetzten Wärme-Randbedingungen wirken)
* `h`          Wärmeübergangszahl in W/(m²·K); Standard 7,5 (Mitte des Bereichs 5–10 für freie Konvektion an Luft,
               gleicher Wert wie der Richtwert „Luft frei (ruhend)“ der Konvektionseingabe; Begründung Doku 60 § 4.9)
* `t_umgebung` Umgebungstemperatur in °C; None = Bezugstemperatur des Projekts (Standard 23 °C)
* `ausnahmen`  einzelne Flächen, die wärmedicht bleiben sollen

Die Auswahl der freien Flächen ist in beiden Modi gleich: eine Fläche zählt als frei, wenn sie keine eigene
Wärme-Randbedingung trägt und nicht in `ausnahmen` steht; Teile einer Fläche, die in einem Kontakt liegen (Dreieck
näher als der Suchabstand an der Gegenseite eines Kontaktpaars, Verbund und „nur Wärme“ eingeschlossen), bekommen keine
Luft. Dieses Modul enthält nur Daten und Auswahl; die Rechnung nutzt die Ergebnisse wie gewöhnliche Konvektion."""
import numpy as np

H_STANDARD = 7.5                       # W/(m²·K), freie Konvektion an ruhender Luft (Mitte von 5–10)
H_MIN, H_MAX = 0.1, 1000.0             # erlaubter Bereich der Eingabe (W/(m²·K))
ANZEIGE = "Konvektion an Luft (Standard)"
SCHLUESSEL = "luft_standard"           # Schlüssel des Modellbaum-Eintrags
VIRTUELL_AB = 10_000_000               # Exact: Nummern der Sammelflächen „freie Luftfläche je Bauteil“ (Netz.flaechen_tri)


def standard():
    return {"aktiv": True, "h": H_STANDARD, "t_umgebung": None, "ausnahmen": []}


def bereinigt(d):
    """Gültiges Luft-Dict aus Projektdaten oder Eingaben (fehlende/ungültige Angaben = Standard)."""
    out = standard()
    if not isinstance(d, dict):
        return out
    out["aktiv"] = bool(d.get("aktiv", True))
    try:
        h = float(d.get("h", H_STANDARD))
        if H_MIN <= h <= H_MAX:
            out["h"] = h
    except (TypeError, ValueError):
        pass
    t = d.get("t_umgebung")
    try:
        out["t_umgebung"] = None if t in (None, "") else float(t)
    except (TypeError, ValueError):
        out["t_umgebung"] = None
    ausn = []
    for e in d.get("ausnahmen") or []:
        try:
            p, h_ = int(e[0]), str(e[1])
        except (TypeError, ValueError, IndexError):
            continue
        if [p, h_] not in ausn:
            ausn.append([p, h_])
    out["ausnahmen"] = ausn
    return out


def fuer_projekt(luft):
    """Für die Projektdatei: nur wenn vom Standard abweichend, sonst None."""
    luft = bereinigt(luft)
    return None if luft == standard() else luft


def h_intern(luft):
    """h in mW/(mm²·K) (= 10⁻³ W/(m²·K), wie die Konvektionseingabe im Programm)."""
    return float(bereinigt(luft)["h"]) * 1e-3


def umgebung(luft, bezug):
    t = bereinigt(luft)["t_umgebung"]
    return float(bezug) if t is None else float(t)


def kurztext(luft, bezug=23.0):
    """Text des Modellbaum-Eintrags."""
    luft = bereinigt(luft)
    if not luft["aktiv"]:
        return f"{ANZEIGE}: aus (wärmedicht)"
    n = len(luft["ausnahmen"])
    t = f"{umgebung(luft, bezug):g}".replace(".", ",")
    h = f"{luft['h']:g}".replace(".", ",")
    return f"{ANZEIGE}: h = {h} W/(m²·K), T∞ = {t} °C" + (f", {n} Fläche{'n' if n != 1 else ''} wärmedicht" if n else "")


def waermedicht(luft):
    """Dict für Falldefinitionen/Projekte: ganz wärmedicht (Luft aus)."""
    d = standard()
    d["aktiv"] = False
    return d


# ---------------------------------------------------------------------------------------------------- Auswahl
def _naehe(punkte, partner, d):
    """Boolesches Feld: Punkt liegt höchstens `d` von der Fläche `partner` (pv.PolyData) entfernt."""
    ok = np.zeros(len(punkte), dtype=bool)
    if not len(punkte) or partner is None or partner.n_cells == 0:
        return ok
    b = np.asarray(partner.bounds, float).reshape(3, 2)
    vor = np.all((punkte >= b[:, 0] - d) & (punkte <= b[:, 1] + d), axis=1)
    idx = np.nonzero(vor)[0]
    if not len(idx):
        return ok
    _, nah = partner.find_closest_cell(punkte[idx], return_closest_point=True)
    ok[idx] = np.linalg.norm(punkte[idx] - nah, axis=1) <= d
    return ok


def _dreiecke_polydata(P, tri):
    import pyvista as pv
    if not len(tri):
        return None
    m = pv.PolyData(np.asarray(P, float), np.hstack([np.full((len(tri), 1), 3), np.asarray(tri, np.int64)]).ravel())
    return m


def _suchabstand(c, teile_netze):
    if c.get("search"):
        return float(c["search"])
    try:
        from src.physics.contact import default_search_distance
        return float(default_search_distance(teile_netze))
    except Exception:                                    # noqa: BLE001 – nur Rückfall
        return 1.0


def belegte_flaechen(bcs):
    """{(Bauteil, Hash)} der Flächen mit eigener (aktiver) Wärme-Randbedingung – dort gibt es keine Standard-Luft."""
    s = set()
    for b in bcs or []:
        if b.get("type") != "thermal" or not b.get("active", True):
            continue
        fe = [e for e in (b.get("face_entries") or []) if isinstance(e, dict)]
        for e in fe:
            s.add((e.get("part_idx"), e.get("hash")))
        if not fe:
            for h in b.get("hashes") or []:
                s.add((b.get("part_idx"), h))
    return s


def bcs_rapid(cad_parts, bcs, contacts, luft, bezug, pitch):
    """Rapid: virtuelle Konvektions-Randbedingungen der Standard-Luft, je Bauteil eine (Typ "thermal", Art Konvektion) mit
    dem Flächennetz der freien Außenflächen. Leere Liste, wenn aus oder nichts frei. Netze werden je Bauteil
    zwischengespeichert (Schlüssel: Form, freie Flächen, Kontaktpartner, Abstand, Voxelkante)."""
    from src.bc_arten import Art
    from src.physics.contact import _flaechen_hash, _flaechen_netz
    from src.physics.field_mapping import subdivide_long_triangles
    luft = bereinigt(luft)
    if not luft["aktiv"] or not cad_parts:
        return []
    sperr = belegte_flaechen(bcs) | {(int(p), h) for p, h in luft["ausnahmen"]}
    teile_netze = [p.get("mesh") for p in cad_parts]
    out = []
    for p, teil in enumerate(cad_parts):
        shape, mesh = teil.get("shape"), teil.get("mesh")
        if shape is None and mesh is None:
            continue
        partner = []                                      # [(Gegen-Bauteil, Abstand)]
        for c in contacts or []:
            try:
                a, b = int(c["part_a"]), int(c["part_b"])
            except (KeyError, TypeError, ValueError):
                continue
            if p in (a, b):
                q = b if p == a else a
                if 0 <= q < len(cad_parts) and cad_parts[q].get("mesh") is not None:
                    partner.append((q, _suchabstand(c, [m for m in teile_netze if m is not None])))
        if shape is not None:
            faces = [f for f in shape.faces() if (p, _flaechen_hash(f)) not in sperr]
            hashes = tuple(sorted(_flaechen_hash(f) for f in faces))
        else:
            faces, hashes = [], ("ganz",)
        key = (id(shape if shape is not None else mesh), hashes, tuple(sorted((q, round(d, 6)) for q, d in partner)),
               float(pitch or 0.0))
        cache = teil.setdefault("_luft_netze", {})
        if key not in cache:
            if shape is not None:
                if not faces:
                    cache[key] = None
                    netz = None
                else:
                    netz = _flaechen_netz(faces)
            else:
                netz = mesh.extract_surface().triangulate() if hasattr(mesh, "extract_surface") else mesh
            if netz is not None and len(partner):
                kante = float(pitch) if pitch else float(np.linalg.norm(np.ptp(np.asarray(netz.bounds, float).reshape(3, 2), axis=1))) / 60.0
                netz = subdivide_long_triangles(netz.triangulate(), kante, max_triangles=300_000)
                tri = netz.faces.reshape(-1, 4)[:, 1:]
                c3 = np.asarray(netz.points, float)[tri].mean(axis=1)
                nah = np.zeros(len(c3), dtype=bool)
                for q, d in partner:
                    nah |= _naehe(c3, cad_parts[q]["mesh"].extract_surface().triangulate(), d)
                netz = _dreiecke_polydata(netz.points, tri[~nah]) if (~nah).any() else None
            cache[key] = netz
        netz = cache[key]
        if netz is None or netz.n_cells == 0:
            continue
        name = teil.get("name") or f"Bauteil_{p + 1}"
        out.append({"type": "thermal", "art": Art.KONVEKTION, "subtype": ANZEIGE, "value": h_intern(luft),
                    "t_umgebung": umgebung(luft, bezug), "key": f"{SCHLUESSEL}_{p}", "display": f"{ANZEIGE}, {name}",
                    "active": True, "part_idx": p, "face_mesh": netz, "faces": [], "hashes": [],
                    "face_entries": [{"part_idx": p}], "luft_standard": True})
    return out


def dreiecke_exact(auftrag, netz, belegt):
    """Exact: freie Außendreiecke je Bauteil: {Bauteilindex: Tri6-Feld (k, 6)} (Knotennummern des Netzes).
    `belegt`: Programmflächennummern mit eigener Wärme-Randbedingung. Ausgenommen sind auch die Flächen aus `ausnahmen`
    (`auftrag.waerme_luft["ausnahmen_flaechen"]`) und Dreiecke in der Nähe der Gegenseite eines Kontaktpaars."""
    luft = auftrag.waerme_luft or {}
    sperr = set(belegt) | {int(n) for n in luft.get("ausnahmen_flaechen") or []}
    teil = {f.nummer: f.bauteil for f in auftrag.flaechen}
    n_teile = len(auftrag.bauteile)
    # Oberfläche je Bauteil (alle Flächen, auch die gesperrten) für die Kontaktnähe
    ober = {}
    for nr, tri in netz.flaechen_tri.items():
        p = teil.get(nr)
        if p is not None and len(tri):
            ober.setdefault(p, []).append(np.asarray(tri)[:, :3])
    ober_pd = {}
    for p, ts in ober.items():
        ober_pd[p] = _dreiecke_polydata(netz.knoten, np.vstack(ts))
    kn = np.asarray(netz.knoten, float)
    lo, hi = kn.min(axis=0), kn.max(axis=0)
    diag = float(np.linalg.norm(hi - lo))
    partner = {p: [] for p in range(n_teile)}
    for k in list(auftrag.kontakte) + list(getattr(auftrag, "waerme_paare", None) or []):
        d = float(k.suchabstand) if getattr(k, "suchabstand", 0.0) else max(0.005 * diag, 0.05)
        a, b = int(k.bauteil_a), int(k.bauteil_b)
        if 0 <= a < n_teile and 0 <= b < n_teile:
            partner[a].append((b, d))
            partner[b].append((a, d))
    # Verbund (gemeinsames Netz): eine Fuge ist ein Dreieck mit zwei Tetraedern – nie eine Außenfläche (die Oberfläche des
    # Gegenbauteils enthält dort kein Dreieck, der Abstandstest allein erkennt sie nicht)
    nk = len(kn)
    ecken = np.sort(np.asarray(netz.tets)[:, [0, 1, 2, 3]][:, [[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]]].reshape(-1, 3), axis=1).astype(np.int64)
    schl = (ecken[:, 0] * nk + ecken[:, 1]) * nk + ecken[:, 2]
    u, anzahl = np.unique(schl, return_counts=True)
    doppelt = u[anzahl > 1]
    out = {}
    for p in range(n_teile):
        ts = [np.asarray(tri) for nr, tri in netz.flaechen_tri.items()
              if teil.get(nr) == p and nr not in sperr and len(tri)]
        if not ts:
            continue
        tri = np.vstack(ts)
        if len(doppelt):
            e = np.sort(tri[:, :3], axis=1).astype(np.int64)
            tri = tri[~np.isin((e[:, 0] * nk + e[:, 1]) * nk + e[:, 2], doppelt)]
            if not len(tri):
                continue
        if partner[p]:
            c3 = kn[tri[:, :3]].mean(axis=1)
            nah = np.zeros(len(tri), dtype=bool)
            for q, d in partner[p]:
                nah |= _naehe(c3, ober_pd.get(q), d)
            tri = tri[~nah]
        if len(tri):
            out[p] = tri
    return out
