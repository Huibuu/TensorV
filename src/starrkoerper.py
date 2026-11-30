"""SK1: Starrkörperprüfung – gemeinsam für Rapid (Voxelknoten) und Exact (Netzknoten).

Eine Starrkörperbewegung ist ein 6er-Vektor m = (t, θ·L): Verschiebung t (mm) und Drehung θ (rad) um den Bezugspunkt c,
mit der Länge L skaliert, damit alle sechs Anteile die Einheit mm haben. Verschiebung eines Punktes x: u = t + (θ × (x − c)).
Eine Sperrzeile (Richtung r an Punkt x) sperrt die Bewegungen m mit  r·t + θ·((x − c) × r) = 0, als Zeile
[r, (x − c) × r / L]. Die Bewegungen, die alle Sperrzeilen (Lager, Federn, Kopplungen) durchlassen, sind die freien Moden
des Bauteils bzw. der Bauteilgruppe. Hält nichts, ist das Bauteil frei beweglich; die Last treibt die freie Bewegung an,
wenn ihre Arbeit an ihr verschwindet nicht (Resultierende/Moment in Richtung der freien Mode)."""
import numpy as np

REL_RANG = 1e-9            # Eigenwert ≤ REL_RANG · größter Eigenwert → Bewegung nicht gesperrt (wie bisher in der Stabilisierung)
REL_ANTRIEB = 1e-6         # Arbeit der Last an der freien Mode > REL_ANTRIEB · Σ|f| · L → Last treibt die Bewegung an


def bezug(punkte):
    """Bezugspunkt c (Mittelwert) und Länge L (größte Ausdehnung) einer Punktmenge."""
    punkte = np.asarray(punkte, dtype=np.float64)
    return punkte.mean(axis=0), max(float(np.max(np.ptp(punkte, axis=0))), 1e-12)


def modus_matrix(punkte, c, L):
    """F (n, 3, 6): Starrkörperfeld u_n = F_n · m an den Punkten."""
    r = (np.asarray(punkte, dtype=np.float64) - c) / L
    F = np.zeros((len(r), 3, 6))
    F[:, [0, 1, 2], [0, 1, 2]] = 1.0
    F[:, 0, 4], F[:, 0, 5] = r[:, 2], -r[:, 1]
    F[:, 1, 3], F[:, 1, 5] = -r[:, 2], r[:, 0]
    F[:, 2, 3], F[:, 2, 4] = r[:, 1], -r[:, 0]
    return F


def zeilen6(punkte, richtungen, c, L):
    """Sperrzeilen (m, 6) für Richtungen r (m, 3) an den Punkten x (m, 3)."""
    R = np.asarray(richtungen, dtype=np.float64)
    X = np.asarray(punkte, dtype=np.float64)
    return np.hstack([R, np.cross(X - c, R) / L])


def freie_moden(gram6):
    """Freie Moden aus der Summe G = Σ zeileᵀ·zeile (6×6): (Basis (6, k) orthonormal, Zahl k)."""
    gram6 = np.asarray(gram6, dtype=np.float64)
    ew, V = np.linalg.eigh(gram6)
    if float(ew.max()) <= 0.0:
        return np.eye(6), 6
    frei = ew <= REL_RANG * float(ew.max())
    return V[:, frei], int(np.count_nonzero(frei))


def antrieb(basis, punkte, f, c, L):
    """Verallgemeinerte Kraft der Last f (n, 3) auf die freien Moden: (Betrag je Mode (k,), Bezug Σ|f|).
    Treibt die Last die Bewegung an, ist der größte Betrag > REL_ANTRIEB · Bezug (siehe `treibt_an`)."""
    f = np.asarray(f, dtype=np.float64).reshape(-1, 3)
    X = np.asarray(punkte, dtype=np.float64)
    w = np.zeros(6)
    w[:3] = f.sum(axis=0)
    w[3:] = np.cross(X - c, f).sum(axis=0) / L
    return np.abs(basis.T @ w), float(np.linalg.norm(f, axis=1).sum())


def treibt_an(basis, punkte, f, c, L):
    a, bez = antrieb(basis, punkte, f, c, L)
    return bool(len(a) and bez > 0.0 and float(np.linalg.norm(a)) > REL_ANTRIEB * bez)


def _achsname(d):
    """x/y/z, wenn die Richtung d (Einheitsvektor) auf einer Koordinatenachse liegt, sonst „(dx, dy, dz)“."""
    for i, n in enumerate("xyz"):
        if abs(abs(d[i]) - 1.0) < 1e-4:
            return n
    return "(" + ", ".join(f"{v:.3g}" for v in d) + ")"


def _punkt_text(x0, d):
    """Punkt der Drehachse in Worten (die Koordinate längs einer Koordinatenachse entfällt)."""
    for i, n in enumerate("xyz"):
        if abs(abs(d[i]) - 1.0) < 1e-4:
            rest = [j for j in range(3) if j != i]
            return ", ".join(f"{'xyz'[j]} = {x0[j]:.4g}" for j in rest) + " mm"
    return "durch (" + ", ".join(f"{v:.4g}" for v in x0) + ") mm"


def _dreh_text(d, x0, L, achsen=None):
    """„Drehung um die Achse von „Lager …“ (x = …, y = … mm)“ bzw. „… in Richtung z (…)“."""
    name = None
    for nm, dd, pp in achsen or []:
        dd = np.asarray(dd, dtype=np.float64)
        dd = dd / max(np.linalg.norm(dd), 1e-30)
        if abs(abs(dd @ d) - 1.0) < 1e-3:
            ab = np.asarray(pp, dtype=np.float64) - x0
            ab = ab - (ab @ d) * d
            if np.linalg.norm(ab) < 0.02 * L + 1e-6:
                name = nm
                break
    achse = f"Drehung um die Achse von „{name}“" if name else f"Drehung um die Achse in Richtung {_achsname(d)}"
    return f"{achse} ({_punkt_text(x0, d)})"


def beschreibe(basis, c, L, achsen=None):
    """Freie Moden in Worten (Liste von Texten). `achsen`: optional [(Name, Richtung (3,), Punkt (3,))] für Zylinder/
    Bohrungen – liegt eine freie Drehachse darauf, wird die Bohrung genannt."""
    basis = np.asarray(basis, dtype=np.float64)
    k = basis.shape[1]
    if k == 0:
        return []
    if k == 6:
        return ["alle sechs Bewegungen (Verschiebungen und Drehungen) – kein Lager hält es"]
    Q = basis @ basis.T
    out, E = [], []
    for i, n in enumerate("xyz"):                               # reine Verschiebungen
        if Q[i, i] > 1.0 - 1e-6:
            out.append(f"Verschiebung in {n}")
            E.append(np.eye(6)[i])
    for i, n in enumerate("xyz"):                               # Drehungen um Achsen durch den Bezugspunkt c
        if Q[3 + i, 3 + i] > 1.0 - 1e-6:
            out.append(_dreh_text(np.eye(3)[i], c, L, achsen))
            E.append(np.eye(6)[3 + i])
    if E:
        E = np.array(E).T
        Qr = Q - E @ E.T
    else:
        Qr = Q
    ew, V = np.linalg.eigh(Qr)
    Rest = V[:, ew > 0.5]
    if Rest.shape[1] == 1:
        m = Rest[:, 0]
        t, th = m[:3], m[3:]
        if np.linalg.norm(th) < 1e-9:
            d = t / max(np.linalg.norm(t), 1e-30)
            out.append(f"Verschiebung in Richtung {_achsname(d)}")
        else:
            om = th / L
            d = th / np.linalg.norm(th)
            x0 = c + np.cross(om, t) / float(om @ om)
            out.append(_dreh_text(d, x0, L, achsen))
            if abs(float(t @ d)) > 1e-3 * max(np.linalg.norm(t), 1e-30) and np.linalg.norm(t - (t @ d) * d) > 0:
                out[-1] += ", zugleich Schraubbewegung längs der Achse"
    elif Rest.shape[1] > 1:
        out.append(f"{Rest.shape[1]} weitere Bewegungen (Verschiebungen und Drehungen gemischt)")
    return out


def text_frei(beschreibungen):
    return "; ".join(beschreibungen)


def meldung_abbruch(name, beschreibungen):
    """Fehlermeldung in Worten (Abbruch vor der Rechnung): die Last treibt eine freie Bewegung an."""
    return (f"{name} ist nicht ausreichend gehalten und kann sich frei bewegen: {text_frei(beschreibungen)}. "
            "Die Last treibt diese Bewegung an – das Bauteil würde ohne Ende wandern, die Rechnung ist so nicht möglich. "
            "Abhilfe: die freie Richtung sperren (z. B. beim Zylinderlager „tangential“ mit sperren) oder ein weiteres "
            "Lager setzen (Prüfliste → „Lager zeigen“).")


def kontakt_haelt_nicht(F, normalen, mu, namen):
    """KT2 für Rapid und Exact: ein Bauteil (Gruppe über Verbund) ohne eigene Lagerung, nur über ebenen Kontakt
    gehalten. normalen: Druckrichtungen des Kontakts auf die Gruppe (je Kontaktpunkt bzw. -paar), mu: größter Reibwert
    (0 = reibungsfrei). Gleichgewicht F + N·n + T = 0 → N = −F·n, Querkraft T = |F − (F·n)·n|. Rückgabe (Titel, Ursache,
    Abhilfe), wenn der Kontakt die Last nicht halten kann (Last zieht weg; T > μ·N; reibungsfrei und T > 0,1 % von |F|),
    sonst None – auch, wenn es nicht entscheidbar ist (keine Last, gekrümmte bzw. mehrere Kontaktrichtungen)."""
    ns = np.asarray(normalen, dtype=float).reshape(-1, 3)
    if not len(ns):
        return None
    ln = np.linalg.norm(ns, axis=1)
    if np.any(ln < 0.5):
        return None
    ns = ns / ln[:, None]
    n0 = ns[0]
    if np.any(ns @ n0 < 0.99):                          # gekrümmt oder mehrere Richtungen: nicht entscheidbar
        return None
    F = np.asarray(F, dtype=float).reshape(3)
    Fb = float(np.linalg.norm(F))
    if Fb <= 0.0:
        return None
    N = -float(F @ n0)
    T = float(np.linalg.norm(F - float(F @ n0) * n0))
    mu = float(mu or 0.0)
    if N <= 1e-6 * Fb:
        return (f"Bauteil nicht ausreichend gehalten – {namen}: die Last zieht es vom Kontakt weg ({-N:.4g} N)",
                f"Die äußere Last zieht {namen} vom Kontakt weg ({-N:.4g} N senkrecht zur Kontaktfläche); der Kontakt "
                "kann nur drücken, eine eigene Lagerung fehlt.",
                "Lager setzen (z. B. Fest oder Gleitlager) oder Verbund statt Kontakt verwenden; Lastrichtung prüfen.")
    if mu > 0.0 and T > mu * N * (1.0 + 1e-3):
        return (f"Bauteil nicht ausreichend gehalten – {namen}: Reibkraft reicht nicht (Querkraft {T:.4g} N > "
                f"μ·N = {mu:g} · {N:.4g} N = {mu * N:.4g} N)",
                f"Die Querkraft {T:.4g} N ist größer als die Reibkraft μ·N = {mu * N:.4g} N, die der Kontakt höchstens "
                f"überträgt: {namen} rutscht weg, eine eigene Lagerung in dieser Richtung fehlt.",
                "Lager setzen (z. B. Gleitlager oder Anschlag quer), Reibwert prüfen oder Verbund verwenden; "
                "Querkraft verringern bzw. Anpresskraft erhöhen.")
    if mu == 0.0 and T > 1e-3 * Fb:
        return (f"Bauteil nicht ausreichend gehalten – {namen}: reibungsfreier Kontakt hält keine Querkraft "
                f"({T:.4g} N)",
                f"Der Kontakt ist reibungsfrei und überträgt nur Druck senkrecht zur Fläche; die Querkraft {T:.4g} N "
                f"schiebt {namen} seitlich weg, eine eigene Lagerung in dieser Richtung fehlt.",
                "Lager setzen (z. B. Gleitlager oder Anschlag quer) oder Kontakt mit Reibung bzw. Verbund verwenden.")
    return None


def hinweis_unbelastet(name, beschreibungen, stabilisiert=True):
    """Hinweistext, wenn das Bauteil frei beweglich ist, die Last diese Bewegung aber nicht antreibt."""
    return (f"{name} ist frei beweglich: {text_frei(beschreibungen)} – die Last treibt das nicht an"
            + ("; die Rechnung hält es mit sehr schwachen Federn nur in diesen Richtungen fest." if stabilisiert else "."))


def m_orthonormal(basis, F):
    """Basis (6, k) M-orthonormal machen (M = Σ Fᵀ F über die Knoten des Körpers), damit die Moden-Feder auf den Knoten
    die Einheit 'Federkonstante je Knoten' hat: g_jᵀ g_l = δ_jl mit g_j,n = F_n · basis_j."""
    M = np.einsum("nia,nib->ab", F, F)
    B = basis.T @ M @ basis
    Lc = np.linalg.cholesky(B + 1e-300 * np.eye(B.shape[0]))
    return basis @ np.linalg.inv(Lc).T


# ------------------------------------------------------------------ Vorprüfung ohne Netz (Prüfliste, Modellprüfung)
def _ausduennen(n, n_max):
    """Indizes 0 … n−1, höchstens n_max, gleichmäßig verteilt (erster und letzter immer dabei)."""
    if n <= n_max:
        return np.arange(n)
    return np.unique(np.linspace(0, n - 1, n_max).astype(np.int64))


def _flaechen_punkte(bc, n_max=400):
    """SF1: Stützpunkte der Lagerfläche aus bc['face_mesh'] – Dreiecksmittelpunkte (Gewicht = Dreiecksfläche, für den
    Lastangriffspunkt) UND alle Dreiecksecken (Gewicht 0). Nur die Mittelpunkte genügen nicht: eine ebene Rechteckfläche hat
    im Anzeigenetz 2 Dreiecke, ihre 2 Mittelpunkte liegen auf einer Geraden (der Diagonale) – die Drehung um diese Gerade
    schien frei (RG-01, 24 von 27 Meldungen in 119 Projekten falsch). Mit den Ecken sind es mindestens 3 Punkte, die nicht auf
    einer Geraden liegen. Eckpunkte, die (relativ zur Flächengröße) zusammenfallen, zählen einmal. Rückgabe (X, N, A) oder None."""
    m = bc.get("face_mesh")
    if m is None:
        return None
    m = m.compute_normals(cell_normals=True, point_normals=True, split_vertices=False)
    Xc = np.asarray(m.cell_centers().points, dtype=np.float64)
    Nc = np.asarray(m.cell_data["Normals"], dtype=np.float64)
    try:
        Ac = np.asarray(m.compute_cell_sizes(length=False, area=True, volume=False).cell_data["Area"], dtype=np.float64)
    except Exception:
        Ac = np.ones(len(Xc))
    ok = np.isfinite(Xc).all(axis=1) & np.isfinite(Nc).all(axis=1)
    Xc, Nc, Ac = Xc[ok], Nc[ok], Ac[ok]
    Xv = np.asarray(m.points, dtype=np.float64)
    Nv = np.asarray(m.point_data["Normals"], dtype=np.float64) if "Normals" in m.point_data else None
    if Nv is None or len(Nv) != len(Xv):
        Xv, Nv = Xv[:0], np.zeros((0, 3))
    okv = np.isfinite(Xv).all(axis=1) & np.isfinite(Nv).all(axis=1)
    Xv, Nv = Xv[okv], Nv[okv]
    if len(Xv):                                           # zusammenfallende Ecken (relativ zur Flächengröße) nur einmal
        tol = 1e-7 * max(float(np.max(np.ptp(Xv, axis=0))), 1e-12)
        _, idx = np.unique(np.round(Xv / tol).astype(np.int64), axis=0, return_index=True)
        idx = np.sort(idx)
        Xv, Nv = Xv[idx], Nv[idx]
    ic = _ausduennen(len(Xc), n_max)
    iv = _ausduennen(len(Xv), n_max)
    if len(Xv) > n_max:                                   # die Außenpunkte in x, y, z bleiben auf jeden Fall dabei
        ext = np.concatenate([np.argmin(Xv, axis=0), np.argmax(Xv, axis=0)])
        iv = np.unique(np.concatenate([iv, ext]))
    X = np.vstack([Xc[ic], Xv[iv]])
    N = np.vstack([Nc[ic], Nv[iv]])
    A = np.concatenate([Ac[ic], np.zeros(len(iv))])
    return X, N, A


def _zylinder(X, N):
    """Achse (Einheitsvektor) und Punkt eines Zylinders aus Flächenpunkten und Normalen (wie Rapid _cylinder_axis)."""
    ax = np.linalg.svd(N, full_matrices=False)[2][-1]
    Q = np.eye(3)[None] - np.outer(ax, ax)[None] - np.einsum("ki,kj->kij", N, N)
    x0 = np.linalg.lstsq(Q.sum(axis=0), np.einsum("kij,kj->i", Q, X), rcond=None)[0]
    return ax, x0


def _fernpunkt_zeilen(bc, X, N, A):
    """SF1: Sperren eines starren Fernpunkts/Gelenks (bc_arten.migriere: Gelenk Punkt/Achse → Fernpunkt) wie im Löser:
    Rückgabe (Bezugspunkt, Richtungen der gesperrten Verschiebungen (k,3), Richtungen der gesperrten Drehungen (l,3)) oder
    None (nachgiebig, Achse nicht erkennbar, ungültige Angabe → hier nicht bewertbar, der Löser prüft)."""
    from src.bc_arten import migriere, fernpunkt_sperre, fernpunkt_achsen, achsen_aus_richtung,         ACHSE_AUS_ZYLINDER, ZYLINDER_STREUUNG_MAX
    m = migriere(bc)
    if m.get("rp_kopplung") == "nachgiebig":
        return None
    try:
        g, _w = fernpunkt_sperre(m)
        pt = m.get("hinge_point")
        if m.get("rp_achse_aus") == ACHSE_AUS_ZYLINDER and m.get("rp_achsen") is None:
            ax, x0 = _zylinder(X, N)
            d = X - x0
            r = np.linalg.norm(d - np.outer(d @ ax, ax), axis=1)
            if float(np.std(r)) > ZYLINDER_STREUUNG_MAX * max(float(np.mean(r)), 1e-30):
                return None
            R = achsen_aus_richtung(ax, 0)
            xr = x0 if pt is None or not len(pt) else np.asarray([float(v) for v in pt], dtype=np.float64)
        else:
            R = fernpunkt_achsen(m)
            if pt is not None and len(pt):
                xr = np.asarray([float(v) for v in pt], dtype=np.float64)
            else:
                w = A if float(np.sum(A)) > 0 else np.ones(len(A))
                xr = np.average(X, axis=0, weights=w)
    except (ValueError, TypeError):
        return None
    return xr, R[[i for i in range(3) if g[i]]], R[[i for i in range(3) if g[3 + i]]]


def vorpruefung(lager, lasten=(), schwerkraft=None, art_von=None, schwerpunkt=None):
    """SK1 Schritt 4: Lager eines Bauteils (bc-Dicts mit face_mesh) ohne Netz bewerten – auch Drehungen.
    Rückgabe None (nicht bewertbar: nachgiebiger Fernpunkt, Fläche fehlt) oder dict(frei, texte, treibt, bc_key),
    treibt = True/False/None (None: Lastart hier nicht bewertbar). SF1: Gelenk/Fernpunkt-Lager wie im Löser (Rang aus
    bc_arten), Druck/Normalkraft als Last, Schwerkraft mit Drehanteil, wenn der Schwerpunkt (mm) des Bauteils bekannt ist."""
    from src.bc_arten import Art
    zeilen_X, zeilen_R, alle_X, achsen, fern = [], [], [], [], []
    for bc in lager:
        art = art_von(bc) if art_von else None
        fp = _flaechen_punkte(bc)
        if fp is None or not len(fp[0]):
            return None
        X, N, _A = fp
        alle_X.append(X)
        typ = bc.get("type")
        if typ == "displacement":
            v = bc.get("value")
            if isinstance(v, (list, tuple)):
                for d, c in enumerate(v[:3]):
                    if c is not None and c != "":
                        zeilen_X.append(X); zeilen_R.append(np.tile(np.eye(3)[d], (len(X), 1)))
            else:
                zeilen_X.append(X); zeilen_R.append(N)
        elif art in (Art.FEST, Art.SCHARNIER):
            for d in range(3):
                zeilen_X.append(X); zeilen_R.append(np.tile(np.eye(3)[d], (len(X), 1)))
        elif art in (Art.GLEITEND, Art.ELASTISCH):
            zeilen_X.append(X); zeilen_R.append(N)
        elif art == Art.ZYLINDER:
            ax, x0 = _zylinder(X, N)
            achsen.append((bc.get("display") or bc.get("subtype") or "Zylinderlager", ax, x0))
            d = X - x0
            er = d - np.outer(d @ ax, ax)
            er /= np.maximum(np.linalg.norm(er, axis=1, keepdims=True), 1e-30)
            richt = {"radial": er, "tangential": np.cross(ax[None, :], er), "axial": np.tile(ax, (len(er), 1))}
            lock = bc.get("cyl_lock")
            for k in (("radial", "axial") if lock is None else tuple(lock)):
                if k in richt:
                    zeilen_X.append(X); zeilen_R.append(richt[k])
        elif art in (Art.GELENK_PUNKT, Art.GELENK_ACHSE, Art.FERNPUNKT):
            z = _fernpunkt_zeilen(bc, X, N, _A)
            if z is None:
                return None                               # nachgiebig / Achse nicht erkennbar: eigene Prüfung im Löser
            fern.append(z)
        else:
            return None
    if not alle_X:
        return None
    P = np.vstack(alle_X)
    c, L = bezug(P)
    teile = []
    if zeilen_X:
        teile.append(zeilen6(np.vstack(zeilen_X), np.vstack(zeilen_R), c, L))
    for xr, rt, rr in fern:
        if len(rt):
            teile.append(zeilen6(np.tile(xr, (len(rt), 1)), rt, c, L))
        if len(rr):                                       # gesperrte Drehung: θ·a = 0, in den Einheiten (θ·L) der Moden
            teile.append(np.hstack([np.zeros((len(rr), 3)), rr]))
    if teile:
        Z = np.vstack(teile)
        B, k = freie_moden(Z.T @ Z)
    else:
        B, k = np.eye(6), 6
    if k == 0:
        return dict(frei=0, texte=[], treibt=False, bc_key=None)
    # Last: Kraft-/Momentvektoren an der Flächenmitte; andere Lastarten → nicht bewertbar (None)
    w, bez, bewertbar = np.zeros(6), 0.0, True
    for b in lasten:
        art = art_von(b) if art_von else None
        fp = _flaechen_punkte(b, 50)
        v = b.get("value")
        if art == Art.KRAFT_VEKTOR and fp is not None and isinstance(v, (list, tuple)):
            F = np.array([float(x or 0.0) for x in v[:3]])
            xm = np.average(fp[0], axis=0, weights=fp[2])
            w[:3] += F
            w[3:] += np.cross(xm - c, F) / L
            bez += float(np.linalg.norm(F))
        elif art in (Art.DRUCK, Art.KRAFT_NORMAL) and fp is not None and not isinstance(v, (list, tuple)):
            # wie der Löser: Druck p → je Dreieck −p·A·n; Normalkraft F → −F·A/ΣA·n (n von der Fläche nach außen)
            try:
                wert = float(v)
            except (TypeError, ValueError):
                bewertbar = False
                continue
            sel = fp[2] > 0
            Xd, Nd, Ad = fp[0][sel], fp[1][sel], fp[2][sel]
            F = -(wert if art == Art.DRUCK else wert / max(float(Ad.sum()), 1e-30)) * Ad[:, None] * Nd
            w[:3] += F.sum(axis=0)
            w[3:] += np.cross(Xd - c, F).sum(axis=0) / L
            bez += float(np.linalg.norm(F, axis=1).sum())
        elif art == Art.MOMENT and isinstance(v, (list, tuple)):
            M = np.array([float(x or 0.0) for x in v[:3]]) * 1000.0
            w[3:] += M / L
            bez += float(np.linalg.norm(M)) / L
        else:
            bewertbar = False
    if schwerkraft is not None and np.any(schwerkraft):
        w[:3] += np.asarray(schwerkraft, dtype=np.float64)
        bez += float(np.linalg.norm(schwerkraft))
        if schwerpunkt is not None:                       # Gewichtskraft greift im Schwerpunkt an (Drehanteil)
            w[3:] += np.cross(np.asarray(schwerpunkt, dtype=np.float64) - c, schwerkraft) / L
        else:
            bewertbar = False                             # Drehanteil ohne Schwerpunkt nicht bewertbar
    a = float(np.linalg.norm(B.T @ w))
    treibt = True if (bez > 0 and a > 1e-6 * bez) else (False if bewertbar else None)
    return dict(frei=k, texte=beschreibe(B, c, L, achsen), treibt=treibt,
                bc_key=next((b.get("key") for b in lager), None))
