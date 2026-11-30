"""Prüfliste vor dem Rechnen und Rechenmodus-Empfehlung (UX1, Plan A.7 Vorschlag 1 und 10; Doku 34 „Prüfliste“)."""
import numpy as np
from PySide6.QtWidgets import QApplication

from src.ui.pruefliste import Pruefpunkt, PruefListe

REITER_WERKSTOFFE_KONTAKTE, REITER_LASTEN_LAGER, REITER_NETZ = 1, 2, 3
VOXEL_SEHR_FEIN = 5_000_000          # darüber: Hinweis „Netz sehr fein“ (8 GB GPU; Messungen Doku 27: 10 Mio. Voxel ≈ 4–5 GB)
SUCHABSTAND_ANTEIL = 0.25            # Suchabstand größer als dieser Anteil des kleineren Bauteils (Diagonale) = zu groß
DICHT_VOXEL = 2.0                    # GW2: gegenüberliegende Kontaktflächen eines Bauteils näher als so viele Voxel = zu dicht
DICHT_PUNKTE_MAX = 150_000           # Stichproben je Bauteil (Rechenzeit der Prüfung < 1 s)


def kontaktflaechen_zu_dicht(flaechen, h, faktor=DICHT_VOXEL, n_max=DICHT_PUNKTE_MAX):
    """GW2 (Anwender): Stellen, an denen Kontaktflächen EINES Bauteils einander gegenüberliegen und näher als
    `faktor`·h beieinander sind – z. B. die beiden Flanken eines feinen Gewindezahns, eine dünne Rippe oder ein schmaler Schlitz
    mit Kontakt auf beiden Seiten. Rapid koppelt dort Punkte beider Flächen an dieselben Voxelknoten (eine Knotenlage zwischen den
    Flächen), die Kontaktkräfte der Seiten vermischen sich. Allgemein über die Geometrie, ohne zu wissen, was das Bauteil ist.

    flaechen: build123d-Flächen eines Bauteils; h: Voxelkante (mm). Gegenüber = Außennormalen entgegengesetzt (n_i·n_j < −0,5).
    Rückgabe: (kleinster Abstand in mm oder None, Liste von Orten [x, y, z] – je Häufung einer, höchstens 20)."""
    from scipy.spatial import cKDTree
    if not flaechen or not (h and h > 0):
        return None, []
    tris_p, tris_n, tris_a = [], [], []
    for f in flaechen:
        try:
            vs, ts = f.tessellate(0.25 * h, 0.2)
        except Exception:                                        # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
            continue
        if not ts:
            continue
        v = np.array([[p.X, p.Y, p.Z] for p in vs], dtype=float)
        t = np.asarray(ts, dtype=np.int64)
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        cr = np.cross(b - a, c - a)                              # Windung beachtet die Flächenorientierung → Außennormale
        ar = 0.5 * np.linalg.norm(cr, axis=1)
        ok = ar > 1e-12
        tris_p.append(np.stack([a[ok], b[ok], c[ok]], axis=1))
        tris_n.append(cr[ok] / (2.0 * ar[ok])[:, None])
        tris_a.append(ar[ok])
    if not tris_p:
        return None, []
    P, N, A = np.concatenate(tris_p), np.concatenate(tris_n), np.concatenate(tris_a)
    # Stichproben flächengleich verteilt, Abstand ≈ h/2 (höchstens n_max Punkte)
    s = 0.5 * h
    anz = np.ceil(A / (s * s)).astype(np.int64)
    if anz.sum() > n_max:
        anz = np.maximum(np.floor(anz * (n_max / anz.sum())), 1).astype(np.int64)
    rng = np.random.default_rng(0)
    idx = np.repeat(np.arange(len(A)), anz)
    r1, r2 = rng.random(len(idx)), rng.random(len(idx))
    sw = r1 + r2 > 1.0
    r1[sw], r2[sw] = 1.0 - r1[sw], 1.0 - r2[sw]
    pts = P[idx, 0] + r1[:, None] * (P[idx, 1] - P[idx, 0]) + r2[:, None] * (P[idx, 2] - P[idx, 0])
    nrm = N[idx]
    paare = cKDTree(pts).query_pairs(faktor * h, output_type="ndarray")
    if not len(paare):
        return None, []
    gegen = np.einsum("ij,ij->i", nrm[paare[:, 0]], nrm[paare[:, 1]]) < -0.5
    paare = paare[gegen]
    if not len(paare):
        return None, []
    d = np.linalg.norm(pts[paare[:, 0]] - pts[paare[:, 1]], axis=1)
    mitte = 0.5 * (pts[paare[:, 0]] + pts[paare[:, 1]])
    # Häufungen: Raster mit 10 Voxel Kante, je Zelle die Stelle mit dem kleinsten Abstand
    zelle = np.floor(mitte / (10.0 * h)).astype(np.int64)
    _, inv = np.unique(zelle, axis=0, return_inverse=True)
    inv = np.asarray(inv).ravel()
    orte = []
    for k in np.argsort(np.bincount(inv))[::-1][:20]:
        sel = np.where(inv == k)[0]
        orte.append(mitte[sel[np.argmin(d[sel])]].tolist())
    return float(d.min()), orte


class PruefMixin:
    def _pruefpunkte(self):
        """Liste von `Pruefpunkt` zum aktuellen Modell (leer = alles in Ordnung). Kein Rechnen, keine Fenster."""
        punkte = []
        if not self.cad_parts:
            return punkte
        aktiv = [bc for bc in self.bcs if bc.get("active", True)]
        lager = [bc for bc in aktiv if bc.get("type") in ("support", "displacement")]
        lasten = [bc for bc in aktiv if bc.get("type") not in ("support", "thermal")     # Wärme verformt nicht (TM1)
                  or (bc.get("type") == "support" and any(bc.get("rp_wert") or ()))]   # RP1: Fernpunkt mit Wert = Wegvorgabe
        schwer = bool(getattr(self, "gravity_checkbox", None) is not None and self.gravity_checkbox.isChecked())
        # TM2/TR1: nur Wärme (keine Lager, keine Lasten) = reine Temperaturrechnung ohne Mechanik (Exact und Rapid)
        nur_waerme = (not lager and not lasten and not schwer and any(bc.get("type") == "thermal" for bc in aktiv))
        if not lager and not nur_waerme:
            punkte.append(Pruefpunkt(
                "fehler", "Keine Lagerung: Das Modell ist frei beweglich (Starrkörperbewegung) – die Rechnung findet keine Lösung. "
                "Mindestens eine Fläche als Lager festhalten.", REITER_LASTEN_LAGER))
        # TB2 (N61): Wird Wärme zugeführt, verformt die berechnete Temperatur das Bauteil (Wärmedehnung) – das ist eine Last
        waerme_last = hasattr(self, "_waerme_zufuhr") and self._waerme_zufuhr(aktiv) is True
        if not lasten and not schwer and not nur_waerme and not waerme_last:
            punkte.append(Pruefpunkt("warnung", "Keine Last: Es wirkt nichts, was das Bauteil verformt (Kraft, Druck, Verschiebung "
                                     "oder Schwerkraft ergänzen).", REITER_LASTEN_LAGER))
        punkte += self._pruefpunkte_starrkoerper(aktiv, schwer)
        punkte += self._pruefpunkte_modellfehler(aktiv)
        punkte += self._pruefpunkte_offen()
        punkte += self._pruefpunkte_eingaben(aktiv)
        punkte += self._pruefpunkte_waerme(aktiv)
        punkte += self._pruefpunkte_waerme_rb(aktiv)
        punkte += self._pruefpunkte_kontakt()
        punkte += self._pruefpunkte_netz()
        return punkte

    def _pruefpunkte_eingaben(self, aktiv):
        """UA9 (U105, U133): Kraft und Verschiebung auf derselben Fläche, Kraft 0, Werkstoffwerte außerhalb des
        zulässigen Bereichs. Kein Rechnen, keine Fenster."""
        from src.bc_arten import schritt_frei
        punkte = []
        kraefte = [b for b in aktiv if b.get("type") == "force"]
        wege = [b for b in aktiv if b.get("type") == "displacement"]
        for w_ in wege:
            # OP2 (B3): Exact setzt „frei“ je Lastschritt um wie Rapid – die WT1-Warnung für Exact entfällt
            frei_spaeter = any(schritt_frei(w_, k) for k in range(1, 50) if (w_.get("schritte") or {}).get(str(k)) is not None)
            gemeinsam = [k_ for k_ in kraefte if set(k_.get("hashes") or []) & set(w_.get("hashes") or [])]
            if gemeinsam and not frei_spaeter:
                punkte.append(Pruefpunkt(
                    "warnung", f"Auf derselben Fläche liegen Kraft ({gemeinsam[0].get('display') or 'Kraft'}) und "
                    f"vorgegebene Verschiebung ({w_.get('display') or 'Verschiebung'}). Die Verschiebung gilt, die Kraft wirkt "
                    "nur als Reaktion und ändert das Ergebnis nicht. Eines entfernen – oder die Verschiebung in einem späteren "
                    "Lastschritt in dieser Richtung auf „frei“ setzen.", REITER_LASTEN_LAGER))
        for k_ in kraefte:
            werte = k_.get("value")
            werte = werte if isinstance(werte, (list, tuple)) else [werte]
            try:
                if all(c is None or float(c) == 0.0 for c in werte) and not any(float(c) for c in (k_.get("remote_moment") or [])):
                    punkte.append(Pruefpunkt("warnung", f"Die Last „{k_.get('display') or 'Kraft'}“ hat den Wert 0 und "
                                             "wirkt nicht. Wert eingeben oder die Last löschen.", REITER_LASTEN_LAGER))
            except (TypeError, ValueError):
                pass
        try:                                                     # GW2: große Drehung am Fernpunkt (Rapid linear, Exact je Schritt)
            from src import modellfehler as MF
            radien = {}
            for b in aktiv:
                fm = b.get("face_mesh")
                if b.get("type") == "support" and fm is not None and b.get("hinge_point") is not None:
                    w_ = np.asarray([float(x or 0.0) for x in (b.get("rp_wert") or [0.0] * 6)][3:6])
                    a_ = w_ / np.linalg.norm(w_) if np.any(w_) else np.array([0.0, 0.0, 1.0])
                    d_ = np.asarray(fm.points, dtype=np.float64) - np.asarray(b["hinge_point"], dtype=np.float64)
                    radien[b.get("key")] = float(np.max(np.linalg.norm(d_ - np.outer(d_ @ a_, a_), axis=1)))
            exact = getattr(self, "modus", "") == "praezise"
            gv = bool((getattr(self, "praezise_einst", None) or {}).get("grosse_verformung"))
            for d in MF.grosse_drehungen(aktiv, exact, gv, radien):
                punkte.append(Pruefpunkt(d["stufe"], d["text"], REITER_LASTEN_LAGER,
                                         ("Lager zeigen", lambda k=d["key"]: self._zeige_bc(k)) if d["key"] else None))
        except Exception:                                        # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
            pass
        for i in range(len(self.cad_parts)):
            try:
                m = self._part_material(i) or {}
                e, nu = float(m.get("E", 1.0)), float(m.get("nu", 0.3))
            except (TypeError, ValueError):
                continue
            if m.get("starr"):
                continue                                         # starrer Körper: E und ν spielen keine Rolle
            if e <= 0.0 or not (0.0 <= nu < 0.5):
                punkte.append(Pruefpunkt("fehler", f"Werkstoff von Bauteil {i + 1}: E-Modul {e:g} MPa und "
                                         f"Querkontraktionszahl {nu:g} sind unzulässig (E > 0, ν von 0 bis unter 0,5).",
                                         REITER_WERKSTOFFE_KONTAKTE))
        # MS2 (Materialstudie): Lastfälle mit eigenem Werkstoff – Dauer nennen (Steifigkeit je Werkstoff neu)
        try:
            from src import materialstudie as _MS
            eig = [k for k in self._load_case_numbers() if self._lastfall_hat_eigene_werkstoffe(k)]
            if eig:
                n_lf = len(self._load_case_numbers())
                saetze = {_MS.signatur(*self._werkstoffe_fuer_lastfall(k)) for k in self._load_case_numbers()}
                punkte.append(Pruefpunkt(
                    "hinweis", f"Materialstudie: {len(eig)} von {n_lf} Lastfällen haben einen eigenen Werkstoff "
                    f"({', '.join(self._load_case_title(k) for k in eig[:4])}{' …' if len(eig) > 4 else ''}). Jeder Lastfall wird "
                    f"mit seinen Werkstoffen gerechnet ({len(saetze)} Werkstoffsätze, gleiches Netz) – die Rechnung dauert etwa "
                    f"{n_lf}-mal so lange wie ein Lastfall" + (" (Exact: eine CalculiX-Rechnung je Lastfall)."
                                                               if getattr(self, "modus", "") == "praezise" else "."),
                    REITER_LASTEN_LAGER))
                for k in eig:
                    for i_, m in ((self.load_case_materials or {}).get(str(k)) or {}).items():
                        e, nu = float(m.get("E", 0.0) or 0.0), float(m.get("nu", 0.3))
                        if not m.get("starr") and (e <= 0.0 or not (0.0 <= nu < 0.5)):
                            punkte.append(Pruefpunkt("fehler", f"{self._load_case_title(k)}, Bauteil {int(i_) + 1}: Werkstoff "
                                                     f"unzulässig (E {e:g} MPa, ν {nu:g}).", REITER_LASTEN_LAGER))
        except Exception:                                        # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
            pass
        return punkte

    def _pruefpunkte_starrkoerper(self, aktiv, schwer):
        """SK1 (Schritt 4): Bauteil durch seine Lager nicht ganz gehalten – auch Drehungen (z. B. Zylinderlager
        „tangential frei“). Last treibt die freie Bewegung an → Warnung (die Rechnung bricht sonst ab), sonst Hinweis.
        Handgriff „Lager zeigen“ (Randbedingung im Baum auswählen)."""
        try:
            from src.preflight import starrkoerper_frei, _names, schwerpunkte_der_bauteile
            n = len(self.cad_parts)
            namen = _names(self, n)
            out = []
            for p, r in starrkoerper_frei([b for b in aktiv if b.get("type") != "thermal"],
                                          getattr(self, "contacts", None) or [], n, schwer,
                                          schwerpunkte_der_bauteile(self, n) if schwer else None):
                frei = "; ".join(r["texte"])
                key = r["bc_key"]
                aktion = ("Lager zeigen", lambda k=key: self._zeige_bc(k)) if key else None
                if r["treibt"]:
                    out.append(Pruefpunkt("warnung", f"{namen[p]} kann sich frei bewegen: {frei}. Die Last treibt diese "
                                          "Bewegung an – die Rechnung bricht mit einer Meldung ab. Die freie Richtung sperren (z. B. beim "
                                          "Zylinderlager „tangential“) oder ein weiteres Lager setzen.",
                                          REITER_LASTEN_LAGER, aktion))
                else:
                    out.append(Pruefpunkt("hinweis", f"{namen[p]} kann sich frei bewegen: {frei}. "
                                          + ("Die Last treibt das nicht an – gerechnet wird mit schwacher Stabilisierung."
                                             if r["treibt"] is False else
                                             "Treibt die Last diese Bewegung an, bricht die Rechnung mit Meldung ab; sonst wird mit "
                                             "schwacher Stabilisierung gerechnet."),
                                          REITER_LASTEN_LAGER, aktion))
            return out
        except Exception:                                        # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
            return []

    def _pruefpunkte_modellfehler(self, aktiv):
        """PM1: Fehler im Modell vor der Rechnung erkennen und in Worten erklären – in Rapid und Exact
        gleich, mit Handgriff: (a) Gelenk auf mehreren getrennten Bohrungen ohne Achse, (b) sich durchdringende Bauteile,
        (c) gewählte Kontaktflächen, die es nicht mehr gibt, (d) Summe der äußeren Lasten (Restmomente fallen auf).
        Kein Rechnen, keine Fenster; jede Prüfung einzeln gesichert (darf das Rechnen nie verhindern)."""
        from src import modellfehler as MF
        from src.bc_arten import ZYLINDER_STREUUNG_MAX
        out = []
        namen = [p.get("name") or f"Bauteil {k + 1}" for k, p in enumerate(self.cad_parts)]
        # (a) Gelenk/Fernpunkt um die Achse einer Fläche, die keinen Zylinder bildet
        for bc in aktiv:
            try:
                fm = bc.get("face_mesh")
                if bc.get("type") != "support" or fm is None or not MF.gelenk_ohne_achse(bc):
                    continue
                abw, n = MF.achse_fehlt(fm)
                if abw <= ZYLINDER_STREUUNG_MAX:
                    continue
                name = bc.get("display") or bc.get("subtype") or "Gelenk"
                if n > 1:
                    out.append(Pruefpunkt(
                        "fehler", f"Lager „{name}“: Das Gelenk liegt auf {n} getrennten Flächen (z. B. {n} Bohrungen), die keinen "
                        "gemeinsamen Zylinder bilden – das Programm weiß nicht, um welche Achse sich das Bauteil drehen darf. "
                        "Ist das Bauteil an diesen Stellen verschraubt, gehört hier „Fest“ hin.", REITER_LASTEN_LAGER,
                        ("Lager auf Fest stellen", lambda b=bc: self._lager_auf_fest(b))))
                else:
                    out.append(Pruefpunkt(
                        "fehler", f"Lager „{name}“: Die Drehachse soll aus der Fläche kommen, die Fläche ist aber kein Zylinder. "
                        "Achse angeben (Richtung eintippen oder aus einer Bohrung, Kante oder zwei Punkten übernehmen).",
                        REITER_LASTEN_LAGER, ("Lager zeigen", lambda k=bc.get("key"): self._zeige_bc(k))))
            except Exception:                                    # noqa: BLE001
                pass
        # (b) Bauteile durchdringen sich
        try:
            formen = [p["shape"].wrapped for p in self.cad_parts if p.get("shape") is not None]
            if len(formen) == len(self.cad_parts) > 1:
                cache = self.__dict__.setdefault("_ue_cache", {})
                schluessel = tuple(id(f) for f in formen)
                if cache.get("schluessel") != schluessel:
                    cache["schluessel"] = schluessel
                    cache["paare"] = MF.ueberschneidungen(formen, cache.setdefault("geteilt", {}))
                for u in cache["paare"]:
                    a, b = u["a"], u["b"]
                    va = float(self.cad_parts[a]["shape"].volume)
                    vb = float(self.cad_parts[b]["shape"].volume)
                    werkzeug, ziel = (a, b) if va >= vb else (b, a)          # das größere bleibt, das kleinere bekommt die Aussparung
                    x, y, z = u["ort"]
                    out.append(Pruefpunkt(
                        "warnung", f"„{namen[a]}“ und „{namen[b]}“ überschneiden sich (gemeinsames Volumen {u['volumen']:.1f} mm³ "
                        f"bei x = {x:.1f}, y = {y:.1f}, z = {z:.1f} mm). Das ist ein Fehler im Modell – z. B. ein Zapfen oder "
                        "eine Stange ohne Bohrung im anderen Bauteil. Exact kann so nicht rechnen, Rapid klebt die Stelle "
                        "fest zusammen (Spannungsspitzen). „Bauteil abziehen“ macht die Aussparung "
                        f"(vorgewählt: „{namen[werkzeug]}“ bleibt, „{namen[ziel]}“ bekommt die Aussparung – im Fenster umstellbar).",
                        lambda a=a, b=b, o=u["ort"]: self._zeige_ueberschneidung(a, b, o),
                        ("Bauteil abziehen …", lambda w=werkzeug, z_=ziel: self.on_edit_geometry(abziehen=(w, z_)))))
        except Exception:                                        # noqa: BLE001
            pass
        # (c) gewählte Kontaktflächen, die es nicht mehr gibt
        try:
            from src.flaechenwahl import aufloesen
            diag = self._modell_diagonale()
            for i, c in enumerate(self.contacts):
                if not c.get("active", True) or not (c.get("faces_a") or c.get("faces_b")):
                    continue
                fehlt = 0
                for teil, hs in ((c.get("part_a", 0), c.get("faces_a") or []), (c.get("part_b", 0), c.get("faces_b") or [])):
                    d = self._flaechen_von_hash(teil)
                    fehlt += len(aufloesen([(f, h) for h, f in d.items()], hs, diag)[1])
                if fehlt:
                    a, b = c.get("part_a", 0), c.get("part_b", 0)
                    out.append(Pruefpunkt(
                        "warnung", f"Kontakt {i + 1} ({namen[a] if a < len(namen) else a + 1} ↔ {namen[b] if b < len(namen) else b + 1}): "
                        f"{fehlt} der gewählten Kontaktflächen gibt es im Modell nicht mehr (Geometrie geändert?) – der Kontakt "
                        "wirkt nur auf dem Rest. Kontaktflächen neu wählen.", REITER_WERKSTOFFE_KONTAKTE))
        except Exception:                                        # noqa: BLE001
            pass
        # (d) Summe der äußeren Lasten
        try:
            r = MF.lastsumme(aktiv)
            # UI3: nur melden, wenn versetzte Lasten ein Drehmoment erzeugen (gesetzte Drehmomente sind gewollt, eine einzelne Kraft
            # hat nichts zu prüfen) – und dann in Klartext
            diag = float(self._modell_diagonale() or 0.0)
            if (r is not None and np.linalg.norm(r["versatz"]) > 0.05
                    and 1000.0 * np.linalg.norm(r["versatz"]) > 0.005 * r["kraft_betrag"] * diag):
                F, M, p = r["kraft"], r["moment"], r["bezug"]
                text = (f"Äußere Lasten zusammen: Kraft ({F[0]:.1f}, {F[1]:.1f}, {F[2]:.1f}) N und Moment ({M[0]:.2f}, {M[1]:.2f}, "
                        f"{M[2]:.2f}) Nm um ({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f}) mm. "
                        "Ihre Lasten wirken nicht auf einer gemeinsamen Linie (sie sind seitlich versetzt). Dadurch entsteht "
                        "zusätzlich zur Kraft ein Drehmoment, das die Lager aufnehmen müssen und das das Bauteil verdreht. "
                        "Ist das gewollt? Wenn nicht, prüfen Sie, wo die Kräfte angreifen (Fläche, Punkt).")
                if r["nicht_erfasst"]:
                    text += " (Nicht eingerechnet: " + ", ".join(r["nicht_erfasst"][:4]) + ".)"
                pp = Pruefpunkt("hinweis", text, REITER_LASTEN_LAGER)
                pp.kurz = f"Versetzte Lasten erzeugen ein Drehmoment von {float(np.linalg.norm(r['versatz'])):.1f} Nm"
                pp.anleitung = ("Reiter „Lasten & Lager“: die Lasten im Modellbaum doppelklicken und prüfen, wo sie angreifen. "
                                "Liegen zwei Kräfte nicht auf einer Linie, entsteht dieses Drehmoment.")
                out.append(pp)
        except Exception:                                        # noqa: BLE001
            pass
        return out

    def _pruefpunkte_offen(self):
        """TH1: im Eigenschaftsfeld einer Randbedingung geändert (Typ oder Wert), aber nicht mit „Anwenden“ übernommen –
        gerechnet würde der alte Stand (z. B. „Fest“ gewählt, „Gleitend“ gerechnet)."""
        offen = getattr(self, "_bc_offen", None)
        if not offen:
            return []
        try:
            offen["combo"].currentIndex()                        # Feld noch vorhanden? (gelöschtes Qt-Objekt → RuntimeError)
        except (RuntimeError, KeyError, AttributeError):
            self._bc_offen = None
            return []
        bc = next((b for b in self.bcs if b.get("key") == offen.get("key")), None)
        if bc is None:
            self._bc_offen = None
            return []
        name = bc.get("display") or bc.get("subtype") or "Randbedingung"
        return [Pruefpunkt("warnung", f"Die Änderung an „{name}“ im Eigenschaftsfeld ist noch nicht übernommen (Knopf "
                           "„Anwenden“ nicht gedrückt) – gerechnet würde noch der alte Stand.", REITER_LASTEN_LAGER,
                           ("Übernehmen", offen["apply"]))]

    def _pruefpunkte_waerme(self, aktiv):
        """TH1 (Doku 47 „Oberfläche“): Temperaturänderung an einem Bauteil, das nur gleitend gelagert ist und dabei
        nicht in allen Richtungen gehalten wird (Normalen der Lagerflächen in weniger als drei Richtungen). Dann dehnt es
        sich frei aus – keine Spannungen, Verschiebung auch an der Lagerfläche. Nutzerprüfung T09: Loslager des Beispiels
        übersehen, „fest“ erwartet. Mit Handgriff „Lager auf Fest stellen“."""
        from src.bc_arten import Art
        from src.preflight import _art, _bc_parts, _support_rank
        temps = []
        for b in aktiv:
            try:
                if b.get("type") == "temperature" and float(b.get("value") or 0.0) != 0.0:
                    temps.append(b)
            except (TypeError, ValueError):
                pass
        if not temps:
            return []
        n = len(self.cad_parts)
        warm = set()
        for b in temps:
            p = b.get("part_idx")
            warm |= set(range(n)) if p is None else {int(p)}
        lager = [b for b in aktiv if b.get("type") in ("support", "displacement")]

        def teile(b):
            return _bc_parts(b) or (set(range(n)) if n == 1 else set())
        hart = {p for b in lager if not (b.get("type") == "support" and _art(b) == Art.GLEITEND) for p in teile(b)}
        # Bauteile, die über eine Verbindung (nicht „reibungsfrei“) an einem fest gelagerten Bauteil hängen, zählen als gehalten
        stack = list(hart)
        while stack:
            p = stack.pop()
            for c in self.contacts:
                if (not c.get("active", True) or c.get("type") in ("frictionless", "thermal")      # TM3: nur Wärme hält nicht
                        or p not in (c.get("part_a"), c.get("part_b"))):
                    continue
                q = c.get("part_b") if c.get("part_a") == p else c.get("part_a")
                if q is not None and q not in hart:
                    hart.add(q)
                    stack.append(q)
        out = []
        for p in sorted(warm):
            if p in hart or p >= n:
                continue
            gleit = [b for b in lager if p in teile(b)]
            if not gleit or _support_rank(gleit) >= 3:        # ohne Lager: eigener Hinweis; drei Richtungen = Symmetriemodell
                continue
            name = self.cad_parts[p].get("name") or f"Bauteil {p + 1}"
            out.append(Pruefpunkt(
                "warnung", f"Temperaturänderung bei {name}, das nur gleitend gelagert ist („Gleitend/Symmetrie“: nur "
                "senkrecht zur Fläche gesperrt). Das Bauteil dehnt sich frei aus: Verschiebung auch an der Lagerfläche, "
                "praktisch keine Spannungen. Soll die Fläche festgehalten werden, den Lagertyp „Fest“ wählen.",
                lambda k=gleit[0].get("key"): self._zeige_bc(k),
                ("Lager auf Fest stellen", lambda bs=list(gleit): [self._lager_auf_fest(b) for b in bs])))
        return out

    def _zeige_ueberschneidung(self, a, b, ort):
        """Prüfliste (UI3): beide Bauteile farbig hervorheben und die Kamera auf die Stelle der Überschneidung richten."""
        import pyvista as pv
        self.set_reiter(REITER_WERKSTOFFE_KONTAKTE)
        self._highlight_parts([(a, "#ff7043"), (b, "#ffd54f")])
        ort = np.asarray(ort, dtype=float)
        r = 0.02 * float(self._modell_diagonale() or 100.0)
        kugel = self.plotter.add_mesh(pv.Sphere(radius=r, center=ort), color="#e53935", pickable=False, reset_camera=False)
        self._contact_highlight.append(kugel)                    # wird mit der Hervorhebung wieder entfernt
        cam = self.plotter.camera
        alt = np.asarray(cam.focal_point, dtype=float)
        cam.position = tuple(np.asarray(cam.position, dtype=float) + (ort - alt))
        cam.focal_point = tuple(ort)
        self.plotter.render()

    def _rapid_voxel_h(self):
        """Voxelkante der nächsten Rapid-Rechnung (mm): vorhandenes Netz, wenn es mit der eingestellten Feinheit erzeugt wurde,
        sonst wie beim Voxelisieren größte Ausdehnung / Auflösung (voxelizer.create_voxel_mesh)."""
        try:
            res = int(self.res_spinbox.value())
        except Exception:                                        # noqa: BLE001
            res = None
        if self.pitch and (res is None or getattr(self, "_voxel_res_used", None) == res):
            return float(self.pitch)
        if not res or not self.cad_parts:
            return float(self.pitch or 0.0)
        lo = np.min([np.asarray(p["mesh"].bounds)[0::2] for p in self.cad_parts], axis=0)
        hi = np.max([np.asarray(p["mesh"].bounds)[1::2] for p in self.cad_parts], axis=0)
        return float(np.max(hi - lo)) / float(res)

    def _zeige_dicht(self, teil, orte, h):
        """GW2: Bauteil hervorheben und die zu dichten Stellen der Kontaktflächen mit roten Kugeln markieren."""
        import pyvista as pv
        self.set_reiter(REITER_WERKSTOFFE_KONTAKTE)
        self._highlight_parts([(teil, "#ffd54f")])
        r = max(1.5 * float(h), 0.005 * float(self._modell_diagonale() or 100.0))
        for o in orte:
            kugel = self.plotter.add_mesh(pv.Sphere(radius=r, center=o), color="#e53935", pickable=False, reset_camera=False)
            self._contact_highlight.append(kugel)                # wird mit der Hervorhebung wieder entfernt
        if orte:
            ort = np.asarray(orte[0], dtype=float)
            cam = self.plotter.camera
            alt = np.asarray(cam.focal_point, dtype=float)
            cam.position = tuple(np.asarray(cam.position, dtype=float) + (ort - alt))
            cam.focal_point = tuple(ort)
        self.plotter.render()

    def _zeige_bc(self, key):
        """Randbedingung im Modellbaum auswählen (Eigenschaftsfeld öffnet sich)."""
        try:
            self._jump_to_bc_key(key)
        except Exception:                                        # noqa: BLE001 – Sprung ist nur eine Hilfe
            pass

    def _pruefpunkte_kontakt(self):
        out = []
        for i, c in enumerate(self.contacts):
            if not c.get("active", True):
                continue
            a, b = c.get("part_a", 0), c.get("part_b", 0)
            namen = [p.get("name") or f"Bauteil {k + 1}" for k, p in enumerate(self.cad_parts)]
            titel = f"Kontakt {i + 1} ({namen[a] if a < len(namen) else a + 1} ↔ {namen[b] if b < len(namen) else b + 1})"
            if c.get("flaechen_fehlen"):                         # KR1: nie still weglassen
                out.append(Pruefpunkt("fehler", f"Kontakt {i + 1} ({namen[a] if a < len(namen) else a + 1} ↔ "
                                      f"{namen[b] if b < len(namen) else b + 1}): Fläche nach Geometrieänderung nicht gefunden – "
                                      "bitte neu wählen.", REITER_WERKSTOFFE_KONTAKTE))
            _hand = bool(c.get("faces_a") and c.get("faces_b"))
            try:
                fa, fb, _hand_ = self._kontaktflaechen(c)
            except Exception:                                    # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
                fa = fb = None
            from src.physics.contact import default_search_distance, suchabstand_vorschlag
            std = default_search_distance([p["mesh"] for p in self.cad_parts]) if self.cad_parts else 0.0
            # KT3 (N89/N90): wirksamer Suchabstand wie in der Rechnung (fehlt der Wert: Standard; mindestens „Berührung bis“)
            eff = max(float(c.get("search") or 0.0) or std, float(c.get("close_gap") or 0.0))
            leer = fa is not None and (not fa or not fb)
            abst_hand = None
            if _hand and not leer and a < len(self.cad_parts) and b < len(self.cad_parts):
                try:                                             # KT3 (N89): gewählte Flächen weiter weg als der Suchabstand
                    abst_hand = self._kontaktflaechen_abstand(a, c.get("faces_a"), b, c.get("faces_b"))
                except Exception:                                # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
                    abst_hand = None
            if leer or (abst_hand is not None and abst_hand > eff):
                try:
                    abst = abst_hand if abst_hand is not None else self._kontaktflaechen_abstand(a, None, b, None)
                except Exception:                                # noqa: BLE001
                    abst = None
                was = "die gewählten Kontaktflächen" if abst_hand is not None else "die Bauteile"
                text = (f"{titel}: keine Kontaktfläche innerhalb des Suchabstands {eff:.3g} mm gefunden – {was} liegen "
                        + (f"zu Beginn {abst:.3g} mm auseinander" if abst is not None else "weiter auseinander")
                        + ", der Kontakt hätte keine Wirkung.")
                if abst is not None and np.isfinite(abst):
                    vor = suchabstand_vorschlag(abst, eff)
                    out.append(Pruefpunkt("warnung", text + f" Suchabstand {vor:.3g} mm findet sie.", REITER_WERKSTOFFE_KONTAKTE,
                                          (f"Auf {vor:.3g} mm setzen", lambda c=c, v=vor: c.__setitem__("search", v))))
                else:
                    out.append(Pruefpunkt("warnung", text, REITER_WERKSTOFFE_KONTAKTE))
            such = float(c.get("search") or 0.0)
            # KT3 (N84/N89): mit von Hand gewählten Kontaktflächen paart die Rechnung nur diese – ein großer Suchabstand kann
            # dann keine fremden Flächen paaren, keine Warnung (P18-Referenz: 4 mm, 9 + 7 Flächen, rechnet richtig). Ohne Wahl:
            # Warnung mit gemessenem Abstand und einem Wert, der sicher noch Kontaktflächen findet. Der frühere Knopf
            # „Automatisch“ setzte den Standard (0,114 mm) und machte den Kontakt am Schnapphaken (0,173 mm) wirkungslos.
            if such > 0 and not _hand and a < len(self.cad_parts) and b < len(self.cad_parts):
                klein = min(float(self.cad_parts[a]["mesh"].length), float(self.cad_parts[b]["mesh"].length))
                if klein > 0 and such > SUCHABSTAND_ANTEIL * klein:
                    from src.physics.contact import default_search_distance, suchabstand_vorschlag
                    abst = self._kontaktflaechen_abstand(a, None, b, None)
                    std = default_search_distance([p["mesh"] for p in self.cad_parts])
                    vor = suchabstand_vorschlag(abst, std) if abst is not None else None
                    kopf = (f"{titel}: Suchabstand {such:.3g} mm ist sehr groß (mehr als {100 * SUCHABSTAND_ANTEIL:.0f} % des "
                            "kleineren Bauteils) – es könnten Flächen gepaart werden, die nichts miteinander zu tun haben.")
                    if vor is not None and vor < such:
                        out.append(Pruefpunkt(
                            "warnung", kopf + f" Die Bauteile liegen zu Beginn {abst:.3g} mm auseinander; {vor:.3g} mm genügt. "
                            "Oder die Kontaktflächen von Hand wählen.", REITER_WERKSTOFFE_KONTAKTE,
                            (f"Auf {vor:.3g} mm setzen", lambda c=c, v=vor: c.__setitem__("search", v))))
                    else:
                        out.append(Pruefpunkt(
                            "warnung", kopf + " Bitte die Kontaktflächen von Hand wählen (Kontakt öffnen, Flächen wählen, "
                            "„Gewählte Flächen hinzufügen“) – dann werden nur diese gepaart.", REITER_WERKSTOFFE_KONTAKTE))
            # KT3: Exact nimmt nur Flächen, die ZU BEGINN im Suchabstand liegen (Doku 25 § 18) – bei großem Gleiten muss der
            # Suchabstand dort den Weg abdecken. Rapid braucht das nicht (Gegenpunkte je Teilschritt neu); der Vorschlag beim
            # Anlegen (3 × Startabstand, Schnapphaken 0,52 mm) reicht für Rapid. Hinweis nur, wenn der Suchabstand kleiner als
            # der halbe Weg ist (P18-Referenz: 4 mm bei 5 mm Weg erreicht Schräge, Oberseite und Rastfläche – keine Meldung).
            # GW2: gegenüberliegende Kontaktflächen eines Bauteils enger als 2 Voxel (Rapid) – mit Anzeige der Stellen
            if getattr(self, "modus", None) != "praezise" and fa and fb:
                h_vox = self._rapid_voxel_h()
                for teil, fl_ in ((a, fa), (b, fb)):
                    try:
                        d_min, orte = kontaktflaechen_zu_dicht([f for f, _h in fl_], h_vox)
                    except Exception:                            # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
                        d_min, orte = None, []
                    if d_min is None:
                        continue
                    name = namen[teil] if teil < len(namen) else f"Bauteil {teil + 1}"
                    out.append(Pruefpunkt(
                        "hinweis", f"{titel}: Kontaktflächen zu dicht für die Voxelgröße – an „{name}“ liegen sich Kontaktflächen "
                        f"an {len(orte)} Stelle{'n' if len(orte) != 1 else ''} nur {d_min:.2g} mm gegenüber, weniger als "
                        f"{DICHT_VOXEL:g} Voxel ({h_vox:.2g} mm je Voxel; z. B. feines Gewinde, dünne Rippe, schmaler Schlitz). "
                        "Rapid kann die beiden Seiten dort nicht sauber trennen, die Kontaktkräfte werden ungenau. Abhilfe: "
                        "Rapid-Netz feiner wählen oder mit Exact rechnen.",
                        lambda t=teil, o=orte, hv=h_vox: self._zeige_dicht(t, o, hv)))
            if getattr(self, "modus", None) == "praezise" and c.get("type") in ("frictional", "frictionless"):
                weg = self._kontakt_gleitweg(a, b)
                if weg > 0 and eff < 0.5 * weg and not leer:
                    try:
                        abst = self._kontaktflaechen_abstand(a, c.get("faces_a") if _hand else None,
                                                             b, c.get("faces_b") if _hand else None) or 0.0
                    except Exception:                            # noqa: BLE001
                        abst = 0.0
                    vor = suchabstand_vorschlag(weg + abst, eff, reserve=1.0)
                    out.append(Pruefpunkt(
                        "hinweis", f"{titel}: Exact nimmt nur Kontaktflächen, die zu Beginn im Suchabstand ({eff:.3g} mm) liegen – "
                        f"die Bauteile werden aber {weg:.3g} mm verschoben. Flächen, die erst beim Gleiten aufeinandertreffen "
                        f"(z. B. Rastfläche eines Schnapphakens), fehlen dann. Suchabstand {vor:.3g} mm deckt den Weg ab.",
                        REITER_WERKSTOFFE_KONTAKTE, (f"Auf {vor:.3g} mm setzen", lambda c=c, v=vor: c.__setitem__("search", v))))
        return out

    def _kontakt_gleitweg(self, a, b):
        """KT3: größte vorgegebene Verschiebung (mm, Betrag; alle Lastfälle) an Bauteil a oder b – 0 ohne Wegvorgabe."""
        from src.preflight import _bc_parts
        weg = 0.0
        for bc in self.bcs or []:
            if bc.get("type") != "displacement" or not bc.get("active", True):
                continue
            teile = _bc_parts(bc)
            if teile and not (teile & {int(a), int(b)}):
                continue
            werte = [bc.get("value")] + list((bc.get("load_cases") or {}).values())
            for v in werte:
                try:
                    z = [float(x) for x in (v if isinstance(v, (list, tuple)) else [v]) if isinstance(x, (int, float))]
                except (TypeError, ValueError):
                    z = []
                if z:
                    weg = max(weg, float(np.linalg.norm(z)))
        return weg

    def _pruefpunkte_netz(self):
        out = []
        try:
            if self.modus == "praezise":
                text, warnung = self._praezise_voranschlag(self.praezise_einst)
                if warnung:
                    out.append(Pruefpunkt("warnung", f"Netz zu fein für den freien Arbeitsspeicher: {text}", REITER_NETZ,
                                          ("Gröber (Grob)", lambda: self.praezise_einst.update(feinheit="Grob"))))
                if self._praezise_hat_kontakt():                         # N206: vor der Rechnung, nicht erst im Ergebnis
                    from src.praezise.kontakt import KONTAKT_BETA_TEXT
                    out.append(Pruefpunkt("hinweis", KONTAKT_BETA_TEXT, REITER_NETZ))
                return out
            vox = (self.actors.get("voxel") or [None])[0]
            n = int(vox.GetMapper().GetInput().GetNumberOfCells()) if vox is not None else 0
            if n > VOXEL_SEHR_FEIN:
                out.append(Pruefpunkt("hinweis", f"Netz sehr fein: {n / 1e6:.1f} Mio. Voxel – die Rechnung dauert länger und braucht "
                                      "viel Grafikspeicher.", REITER_NETZ))
        except Exception:                                        # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
            pass
        return out

    def pruefliste_vor_rechnen(self):
        """True: Rechnung darf starten. Bei Fehlern/Warnungen erscheint die Liste als nicht modales Bedienfenster (UI3):
        dann ist die Rückgabe False, und „Trotzdem rechnen“ ruft `on_solve` erneut mit gesetzter Freigabe. Im Offscreen-Test
        wird die Liste nur gemerkt (außer `pruefliste_fenster_im_test` ist gesetzt)."""
        if getattr(self, "_pruefliste_freigabe", False):
            self._pruefliste_freigabe = False
            return True
        punkte = self._pruefpunkte()
        self._letzte_pruefliste = punkte
        self._pruefliste_gezeigt = False
        if not any(p.stufe in ("fehler", "warnung") for p in punkte):
            return True
        if QApplication.platformName() == "offscreen" and not getattr(self, "pruefliste_fenster_im_test", False):
            return True
        fall = getattr(self, "_solve_only_case", None)

        def weiter():
            self._pruefliste_gezeigt = True                    # U128: danach keine zweite Rückfrage (Modellprüfung)
            self._pruefliste_freigabe = True
            self.on_solve(fall)

        self._bf_schliessen_alle()
        mf = getattr(self, "mess_fenster", None)
        if mf is not None and mf.isVisible():
            mf.schliessen()
        dlg = PruefListe(self, punkte, bei_rechnen=weiter, neu_pruefen=self._pruefpunkte)   # prüft im Hintergrund neu
        self._bf_register()["pruefliste"] = dlg
        self._pruefliste_fenster = dlg
        dlg.zeigen()
        return False

    def exact_empfehlung(self):
        """Hinweis nach der Rapid-Rechnung, wenn Exact sich lohnt (Kerbe/Kontakt/dünne Wand), mit geschätzter Dauer; sonst ""."""
        if self.modus == "praezise" or getattr(self, "computed_results", None) is None:
            return ""
        gruende = []
        if any("Voxel" in str(w.get("title", "")) or "Radius" in str(w.get("title", "")) or "Wand" in str(w.get("title", ""))
               for w in getattr(self, "result_warnings", []) or []):
            gruende.append("Kerbe oder dünne Wand mit wenigen Voxeln")
        if any(c.get("active", True) and c.get("type") not in ("bonded", "thermal") for c in self.contacts):
            gruende.append("Kontakt")
        if not gruende:
            return ""
        try:
            dauer = self._praezise_voranschlag(self.praezise_einst)[0]
        except Exception:                                        # noqa: BLE001
            dauer = ""
        return "Exact lohnt sich hier (" + ", ".join(gruende) + ")" + (f" – {dauer}" if dauer else "")
