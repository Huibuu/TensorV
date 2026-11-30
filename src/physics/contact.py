"""
Kontakt zwischen Bauteilen einer Baugruppe (linear-statisch, kleine Verschiebungen, kleines Gleiten).

Ablauf
  1. Erkennung (GUI): Bauteilpaare, deren Oberflächen sich bis auf den Suchabstand nähern → Kontaktdefinition
     {part_a, part_b, type, mu, search}. Standardtyp "Verbund" (wie bisher verklebt).
  2. Geometrie (Solver, GPU): Integrationspunkte auf der ECHTEN CAD-Fläche der Kontaktseite ("Slave", Bauteil mit
     der kleineren Kontaktfläche), Abstand/Normale zur Gegenseite ("Master") über wp.Mesh-Abfragen
     (generalisierte Windungszahl → Vorzeichen, negativ = Durchdringung). Keine Voxeltreppe im Kontakt.
  3. Kopplung je Knoten (ab v3.7.0): die Integrationspunkte werden mit bilinearen Gewichten auf die Knoten eines
     Gitters in der Kontaktebene (Voxelabstand, an den Voxelknoten ausgerichtet) zusammengefasst – ein Kopplungspunkt
     je Knoten der Kontaktfläche (Fläche, Lage, Normale, Spalt gewichtet gemittelt, Mortar-artig). Vorher je
     Integrationspunkt (Abstand 0,5 Voxel ≈ 4 Zeilen je Voxelfläche bei ~1 Knoten): überbestimmt → Schachbrett im
     Druck, ±6 % Streuung, Grenzzyklus bei schmalen Zonen (dokumentation/25_kontakt.md § 12).
     Je Kopplungspunkt Kontaktzeilen c (16 Knoten: Voxel der Slave- und der Masterseite, Gewichte = trilineare
     Ansatzfunktionen × Richtung). Linearisierte Relativverschiebung s = cᵀu, Spalt g = g0 + s.
       Verbund            : 3 Gleichheitszeilen (x, y, z), s = 0
       Ohne Abheben       : 1 Gleichheitszeile (Normale), s = 0, tangential frei
       Reibungsfrei       : 1 Ungleichungszeile (g ≥ 0, Druck ≥ 0, Komplementarität)
       Reibung (Coulomb)  : Normalzeile wie reibungsfrei + 2 Tangentialzeilen (Haften |F_t| ≤ μ F_n, sonst Gleiten)
  4. Lösung: Augmented Lagrange (Uzawa) um den linearen Multigrid-PCG herum:
       aktive Zeilen r: Feder k_r (im Operator UND im Multigrid), Kraft F_r = λ_r − k_r g_r
       nach jeder linearen Lösung: λ ← max(0, λ − k g) (Normal), λ ← λ − k g (Gleichheit), Haften/Gleiten-Projektion
       bis Kontaktstatus stabil, Eindringung und Kraftänderung klein.
     Kein Zeitschritt nötig – nur Iterationen (je Iteration eine lineare Lösung mit Warmstart).

Alle großen Schritte laufen auf der GPU (Abstandsabfragen, Zeilen-Operator, Kräfte, Multigrid).
"""
import numpy as np
import pyvista as pv
import warp as wp

# Kontaktarten (gespeicherte Schlüssel) und Anzeigenamen
BONDED = "bonded"
NO_SEPARATION = "no_separation"
FRICTIONLESS = "frictionless"
FRICTIONAL = "frictional"
# TM3 (Doku 60 § 4.3): Flächenpaar „nur Wärme“ – keine mechanische Wirkung, wirkt nur in der Wärmerechnung. Die Mechanik
# (Rapid-Löser, Exact-Auftrag) bekommt solche Paare nie (mechanische_kontakte).
NUR_WAERME = "thermal"
TYPE_LABELS = {BONDED: "Verbund", NO_SEPARATION: "Ohne Abheben (reibungsfrei)",
               FRICTIONLESS: "Reibungsfrei (Abheben möglich)", FRICTIONAL: "Reibung (Coulomb)",
               NUR_WAERME: "Nur Wärme (keine mechanische Wirkung)"}
LABEL_TO_TYPE = {v: k for k, v in TYPE_LABELS.items()}


def mechanische_kontakte(contacts):
    """TM3: Kontakte mit mechanischer Wirkung (ohne Paare „nur Wärme“)."""
    return [c for c in contacts or [] if c.get("type", BONDED) != NUR_WAERME]


def waerme_paare(contacts):
    """TM3: Paare „nur Wärme“ (wirken nur in der Wärmerechnung)."""
    return [c for c in contacts or [] if c.get("type", BONDED) == NUR_WAERME]

# Zeilenarten
ROW_NORMAL = 0      # Ungleichung g ≥ 0
ROW_EQUAL = 1       # Gleichheit s = 0 (Verbund, ohne Abheben)
ROW_TANGENT = 2     # Reibung

RING_CURVED_NORMAL = 0.95     # |Mittel der Einheitsnormalen| darunter (Bogen > ~30°): Breite um die Achse statt in der Ebene
PENALTY_ALPHA = 100.0         # Normalrichtung (Augmented Lagrange): k = α · E · A / h – steif genug, dass sich eine
                              # zu groß geschätzte Kontaktzone in wenigen Iterationen öffnet (α = 10: > 60 Iterationen)
PENALTY_ALPHA_T = 10.0        # tangential (Reibung, Penalty): steifer verschlechtert die Haften/Gleiten-Iteration
PENALTY_ALPHA_FRIC_N = 3.0    # Normalrichtung bei Reibung (100: schaukelt mit dem Kippmoment der Reibkraft; 30 schaukelte ab v3.3.0 mit dem
                              # weicheren Element; 10 schaukelte ab v3.7.0 mit der Kopplung je Knoten – Haften 2er-Zyklus, 150 It.)
# Verbund / Ohne Abheben: reine Penalty-Kopplung (übliche Standardwahl bei Verbund), eine lineare Lösung.
# Augmented Lagrange konvergiert dort kaum: die Punkte sind gegenüber den Voxelknoten stark überbestimmt (z.B. 20 000
# Punkte auf ~1 000 Knoten) – die Kräfte in den redundanten Richtungen driften. Versatzfehler σ·h/(α·E) ≈ 1e-6 mm
# (α = 30: Verbund-Zugtest 0,05 % Abweichung; steifer verschlechtert nur die Kondition).
PENALTY_ALPHA_EQ = 30.0
FACING_COS = -0.3             # Normale der Kontaktseite muss der Gegenseite zugewandt sein (n_s · n_m < -0.3)
DEFAULT_CLOSE_GAP = 0.02      # mm: Spalte darunter gelten als Berührung (Tessellierung 0.01 mm)
# Übermaß (RK1): bis v5.2.0 galten alle |g| < close_gap als Berührung – ein Presssitz 0,015 mm gab keinen Fugendruck.
# Ein fester Rauschwert reicht nicht: an nominell berührenden Flächen streuen die Anfangsspalte der Kontaktpunkte bis etwa
# ±close_gap (LS3 Überlappstoß: 1 260 von 18 231 Punkten zwischen −0,004 und −0,02 mm, Median 0). Ein echtes Übermaß ist
# dagegen systematisch: der Median der Punkte im Berührbereich (|g| < close_gap) liegt bei −Übermaß. Liegt er unter
# −UEBERMASS_MEDIAN, bleiben die Überdeckungen dieses Kontakts erhalten (nur Spalte 0 ≤ g < close_gap → 0), sonst wie bisher.
UEBERMASS_MEDIAN = 0.004      # mm (2 × Sehnenfehler 0,002 mm von fine_part_mesh)


def _spalt_schliessen(g, close_gap, name=""):
    """Anfangsspalte g (mm, < 0 Überdeckung) eines Kontakts: kleine Spalte 0 ≤ g < close_gap → 0 (Berührung); Überdeckungen
    unter close_gap → 0, außer der Kontakt hat ein systematisches Übermaß (Median im Berührbereich < −UEBERMASS_MEDIAN)."""
    g = np.asarray(g, dtype=np.float64)
    nah = np.abs(g) < close_gap
    med = float(np.median(g[nah])) if np.any(nah) else 0.0
    if med < -UEBERMASS_MEDIAN:
        print(f"Kontakt{(' ' + name) if name else ''}: Übermaß erkannt (mittlere Überdeckung {-med:.4f} mm) – wird als "
              "Presssitz gerechnet, Überdeckungen unter dem Schließspalt bleiben erhalten")
        return np.where((g >= 0.0) & (g < close_gap), 0.0, g)
    return np.where(nah, 0.0, g)
SLIP_PROX = 1e-6              # Restfeder gleitender Punkte in Gleitrichtung (Anteil von k), nur gegen exakte Singularität.
                              # Semi-glattes Newton-Verfahren (GL1, Doku 25 § 17): die Ableitung der Coulomb-Projektion in
                              # Gleitrichtung ist 0 – jede Restfeder bremst die Gleitlage um Σk'/(Σk' + Steifigkeit, die den
                              # Rest trägt). Bis v4.2.10 0,05 (K5 übertrug ~8000 statt 2000 N), bis v5.0.0 1e-3: beim
                              # Überlappstoß zusammen ~58× steifer als die Schraube, Gleichgewicht kroch ~2 %/Iteration
                              # (1,5·μF_V nach 150 Iterationen nicht konvergiert; 1e-6: 10 Iterationen, gleich wie 0)
GLEIT_RESERVE = 1e-3          # Status „gleitet“: Haftreserve μF_n − |F_t| ≤ GLEIT_RESERVE · größte Reibgrenze eines Punkts
                              # derselben Kontaktdefinition (point_results, GL1)
# Wahl der Kontaktseite (ab v4.2.8): Flächen in der Kontaktzone, die sich um weniger als SLAVE_AREA_TIE unterscheiden,
# gelten als gleich groß – dann wird die stärker gekrümmte Seite Kontaktseite (Normalen streuen um mindestens
# SLAVE_SPREAD_DEG mehr), z.B. der Zylinder im Hertz-Fall K4 (Block als Kontaktseite: σzz +1,1 statt −0,4 %, Doku 33 G2)
# KB1 (Doku 59 N19): Verbund, dessen Flächen nicht genau aufeinanderliegen. Findet der Standard-Suchabstand (0,5 % der
# Baugruppen-Diagonale, Testbaugruppe 0,24 mm) keine einzige Kontaktfläche, wird für den Verbund bis VERBUND_SUCH_VOXEL
# Voxel weit gesucht (Spalt oder Überdeckung bis 3 Voxel wird überbrückt, Meldung). Ohne das blieb ein Verbund mit 0 Punkten
# still im Modell, das Bauteil hing nur an den Stabilisierungsfedern (Testbaugruppe ½ Voxel Spalt: 3000 mm Verschiebung).
VERBUND_SUCH_VOXEL = 3.0
# Durchdringung beim Verbund (Stange ohne Bohrung durch einen Block): Punkte der Kontaktseite, die mehr als
# VERBUND_TIEF_VOXEL Voxel tief IM anderen Bauteil liegen, werden an derselben Stelle mit dessen Werkstoff verbunden
# (Gegenpunkt = Punkt, Spalt 0) – der Verbund klebt die eingesteckten Flächen fest wie in einer passenden Bohrung.
VERBUND_TIEF_VOXEL = 0.1
# RX1 (Doku 33 „## RX1“): Verbund, dessen Flächen nur zum Teil aufeinanderliegen und daneben an einer Kante/Linie
# aneinanderstoßen (Prüfbaugruppe: Riemenseite auf einer Zunge der Grundplatte, daneben nur Linienberührung). Die Paarsuche koppelt
# dann innerhalb des Suchabstands auch einen Streifen über Luft mit (Prüfbaugruppe 2,05 mm, Prüfmodell 89 mm² mit Spalt bis
# 0,97 mm neben 400 mm² Auflage) – das wirkt wie eine angeklebte Leiste, die Baugruppe wird zu steif (Prüfbaugruppe Stangen −21 %,
# Prüfmodell −28…−54 % gegen Exact; Exact ist richtig). Gemeldet wird, wenn neben aufliegender Fläche (Spalt ≤
# VERBUND_LUFT_TOL_VOXEL Voxel) mindestens VERBUND_LUFT_ANTEIL der gekoppelten Fläche und 2 Voxelflächen über Luft
# gekoppelt sind (voll aufgesetzte Wand: 0 mm² über Luft, keine Meldung).
VERBUND_LUFT_TOL_VOXEL = 0.1
VERBUND_LUFT_ANTEIL = 0.05
SLAVE_AREA_TIE = 0.05
SLAVE_SPREAD_DEG = 1.0
# Großes Gleiten (KS3, v5.2.0, Doku 25 § 19): verschiebt eine Wegvorgabe ein Bauteil mit Kontakt (reibungsfrei/Reibung) um mehr
# als GROSS_SCHWELLE Voxel, wird jeder Lastschritt in Teilschritte mit höchstens GROSS_TEILWEG Voxel Weg zerlegt und vor jedem
# Teilschritt der Gegenpunkt jedes Kopplungspunkts auf der VERFORMTEN Gegenfläche neu gesucht (sonst bleibt jeder Punkt an
# seinem Anfangspartner gekoppelt: Schnapphaken im Rapid-Modus schaukelte bis NaN bzw. glitt auf der verlängerten Schräge
# weiter, Doku 33 „KS2“).
GROSS_SCHWELLE = 0.5
GROSS_TEILWEG = 1.0
GROSS_TEILSCHRITTE_MAX = 400
GROSS_SPRUNG = 3.0          # Sprung im Teilschritt: Relativbewegung der Partner > 3 Voxel → Gegenpunkte sofort neu (P18: 7 Voxel)
# Kontakt-Option „großes Gleiten möglich“ (KS6, Kontakt-Schlüssel "gleit_gross"): bei reinen Kraftvorgaben kennt der Löser den Weg
# nicht vorher. Dann wird jeder Lastschritt mit geänderter Last in GROSS_KRAFT_TEILE gleiche Lastanteile geteilt (Gegenpunkte je
# Teilschritt neu, Sprünge fängt GROSS_SPRUNG ab) und der Zuschnitt der Kandidatenpunkte um GROSS_KRAFT_RESERVE Voxel erweitert
# (Messung und Begründung: Doku 25 § 19.9, Doku 33 „KS6“).
GROSS_KRAFT_TEILE = 10
GROSS_KRAFT_RESERVE = 30.0
# GW2 (Rechenzeit, Anwender: Rapid schnell, nicht ultimativ genau): Teilschritte je Lastschritt mit der Startfrage
# „Zwischenschritte“ (mindestens; ein längerer Gleitweg ergibt mehr). Spindel A reibungsfrei: 10 → 5 halbiert die Zeit
# (813 → 381 s) bei −0,8 % statt −1,3 % (Doku 33 GW2 Teil 15)
ZWISCHEN_TEILE = 5
ZWISCHEN_TEILE_FEIN = 10   # Startfrage: „feiner“ (flüssiger abzuspielen, etwa doppelte Rechenzeit)
# Kante auf Fläche (KS3): Knick ab KANTE_WINKEL Grad zwischen Nachbardreiecken = scharfe Kante (wie die 30-Grad-Kante im
# Exact-Modus, PK1), ebenso Rundungen mit Radius < KANTE_RADIUS Voxel; dort kommt die Kontaktrichtung von der
# Gegenseite (_paare), glatte Normalen mitteln nur Nachbardreiecke unter KANTE_WINKEL
KANTE_WINKEL = 30.0
# RK2 (KR3-Rest): ein Knick von genau KANTE_WINKEL (Schnapphaken: Schräge → Oberseite 30°) galt nur durch Rundungsrauschen
# der Facettennormalen als scharf (cos 0,8660254000 < cos 30° = 0,8660254038); Abstand nur gegen dieses Rauschen
KANTE_RAUSCHEN = 1e-7
KANTE_RADIUS = 3.0
RICHTUNG_COS = 0.7071       # Gegenpunkt höchstens 45° neben der Normale der Kontaktseite
KANTE_COS = 0.2588          # KR3 (Runde 2): Kantenpunkte der Kontaktseite höchstens 75° neben der eigenen Normale
EINDRING_MAX = 0.5          # KR3: Teilschritt zurücksetzen, wenn die echte Eindringung (neu gesucht) die des Lösers um
#                             mehr als 0,5 Voxel übersteigt (Prüfung der Überdeckung, Idee des Nutzers, Doku 25 § 19.12)
EINDRING_PAAR = 5.0         # KR3: bis zu dieser Tiefe (Voxel) bekommen eingedrungene Punkte noch einen Gegenpunkt
LAGEN_LUECKE = 2.0          # GW2: Höhenlücke (Voxel) in einer Gittersäule, ab der Kontaktpunkte getrennte Kopplungspunkte bilden
SPALT_TREU = 0.02            # GW2: Spaltänderung (Voxel) beim Neusuchen, unter der der Spalt der Linearisierung weiter gilt
WEICH_VERSCHIEBUNG = 5.0    # GW2: neu gepaarte, fast berührende Zeilen – weiches Gesetz um 5·δ verschoben (Druck bei Spalt 0 ≈ 0,7 %)
REIB_DAEMPFUNG = 0.5        # GW2: Dämpfung der Reibgrenze, wenn die Normalkraft einer Zeile pendelt (≈ 1/(1 + μ′/tan φ))
# Weicher Kontakt bei großem Gleiten (Idee des Nutzers, KS3): Normaldruck stetig über eine Übergangsbreite δ = WEICH_BREITE·h
# statt hart offen/geschlossen – F(g) = k·δ·ln(1 + e^(−g/δ)) (für g ≪ −δ die Penalty-Feder −k·g). Der Spalt unter der Kraft F
# je Zeile ist ≈ δ·ln(k·δ/F): mit δ = 0,1 Voxel trug der Ausläufer bei Stahl 1 111 N bei 0,38 mm Spalt und drückte den
# Schnapphaken ≈ 1 Voxel zu früh (+10 %); ein Übergang ohne Ausläufer (quadratisch über ±δ) verlor am Schnapphaken den
# Kontakt (Doku 33 „KS3“ Nr. 18/19) – daher schmal: 0,02 Voxel. Kein Umschalten, also kein Flackern schmaler
# Kontaktzonen; ohne Gedächtnis (eindeutige Lösung, anders als die verworfene Hysterese, Doku 33 § 5).
WEICH_BREITE = 0.05
SPIEL_TEILER = 20.0         # GW2: enges Anfangsspiel → δ_Zeile = Spiel/SPIEL_TEILER (siehe ContactModel, delta_r)
# Weiche Reibung bei großem Gleiten (KS3): Reibkraft T = −μ·F_n·S/√(|S|² + ε²) mit ε = GLEIT_BREITE·h (S: Schlupf zum
# Anker), höchstens die Penalty-Feder – stetig statt Haften/Gleiten-Umschaltung (die harte Coulomb-Projektion flackerte
# am Schnapphaken; reibungsfrei konvergierte er, Doku 33 „KS3“). Haften: Schlupf ≈ ε, Gleiten: |T| → μ·F_n.
GLEIT_BREITE = 0.01          # Rundungen mit Radius < 3 Voxel gelten ebenfalls als Kante
DENSE_RANK_MAX = 256_000_000  # Abtastung: Gruppennummer über ein dichtes Feld (1 Byte je Rasterzelle·Richtung) bis zu dieser Größe


def default_search_distance(part_meshes):
    """Standard-Suchabstand: 0,5 % der Baugruppen-Diagonale (mind. 0,05 mm)."""
    b = np.array([m.bounds for m in part_meshes], dtype=np.float64)
    lo, hi = b[:, [0, 2, 4]].min(axis=0), b[:, [1, 3, 5]].max(axis=0)
    return float(max(0.005 * np.linalg.norm(hi - lo), 0.05))


# KT3 (N84/N89, Doku 33 „## KT3“): Vorschlag beim Anlegen = Startabstand der Kontaktflächen mal SUCH_RESERVE, mindestens der
# Standard. P18-Schnapphaken: Startabstand 0,173 mm, Standard 0,114 mm fand nichts (Kontakt wirkungslos); 0,26/0,3 mm
# rechneten bis zum Einschnappen dieselben Kontaktkräfte wie 4 mm (3,503 / 2,854 N; Stellung 34: 2,87 N), beim Einschnappen
# aber eine größere Kraftspitze (20,7 statt 12,9 N, Sprung ≈ 7 Voxel = 0,6 mm); ab 0,5 mm war der ganze Verlauf gleich wie mit
# 4 mm (0,5 / 1,0 / 4 mm: Fn max 12,92 N, alle 67 Stellungen gleich). Daher dreifacher Startabstand (→ 0,52 mm). Den Gleitweg
# braucht der Suchabstand nicht (großes Gleiten nimmt den Weg in den Zuschnitt und sucht die Gegenpunkte je Teilschritt neu).
SUCH_RESERVE = 3.0


def suchabstand_vorschlag(abstand, standard, reserve=SUCH_RESERVE):
    """Suchabstand für einen neuen Kontakt aus dem gemessenen Startabstand der Kontaktflächen (mm): max(Standard,
    reserve · Abstand), der Abstandswert auf zwei geltende Stellen aufgerundet (0,173 mm → 0,52 mm)."""
    standard = float(standard)
    v = float(reserve) * max(float(abstand or 0.0), 0.0)
    if not np.isfinite(v) or v <= standard:
        return round(standard, 4)
    e = 10.0 ** (np.floor(np.log10(v)) - 1)
    return float(round(np.ceil(v / e - 1e-9) * e, 6))


# ----------------------------------------------------------------------------------------------
# GPU-Abfragen
# ----------------------------------------------------------------------------------------------
@wp.kernel
def _closest_kernel(mesh: wp.uint64, pts: wp.array(dtype=wp.vec3), max_dist: float,
                    closest: wp.array(dtype=wp.vec3), fnormal: wp.array(dtype=wp.vec3),
                    sign: wp.array(dtype=float), found: wp.array(dtype=wp.int32)):
    tid = wp.tid()
    q = wp.mesh_query_point_sign_winding_number(mesh, pts[tid], max_dist)
    if q.result:
        closest[tid] = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
        fnormal[tid] = wp.mesh_eval_face_normal(mesh, q.face)
        sign[tid] = q.sign
        found[tid] = 1


@wp.kernel
def rows_dot_kernel(nodes: wp.array(dtype=wp.int32, ndim=2), w: wp.array(dtype=wp.float64, ndim=2),
                    u: wp.array(dtype=wp.float64), s: wp.array(dtype=wp.float64)):
    """s_r = c_rᵀ u (linearisierte Relativverschiebung je Kontaktzeile)."""
    r = wp.tid()
    acc = wp.float64(0.0)
    for n in range(16):
        node = nodes[r, n]
        for d in range(3):
            acc += w[r, n * 3 + d] * u[node * 3 + d]
    s[r] = acc


@wp.kernel
def node_springs_kernel(spring: wp.array(dtype=wp.float64), x: wp.array(dtype=wp.float64),
                        q: wp.array(dtype=wp.float64)):
    """Schwache Stabilisierungsfedern (Bauteile ohne eigene Lagerung): q += s_i x_i."""
    i = wp.tid()
    s = spring[i]
    if s != wp.float64(0.0):
        for d in range(3):
            q[i * 3 + d] = q[i * 3 + d] + s * x[i * 3 + d]


def _warp_mesh(surf):
    surf = surf.triangulate()
    faces = surf.faces.reshape(-1, 4)[:, 1:]
    return wp.Mesh(points=wp.array(np.asarray(surf.points, dtype=np.float32), dtype=wp.vec3),
                   indices=wp.array(faces.ravel().astype(np.int32), dtype=int))


def _oriented_surface(mesh):
    """Geschlossene Oberfläche als Dreiecke mit AUSSEN-Normalen (Orientierung über das Vorzeichen des Volumens)."""
    surf = mesh.extract_surface(algorithm="dataset_surface").triangulate() if not isinstance(mesh, pv.PolyData) \
        else mesh.triangulate()
    P = np.asarray(surf.points, dtype=np.float64)
    T = surf.faces.reshape(-1, 4)[:, 1:]
    vol = np.einsum('ij,ij->i', P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])).sum() / 6.0
    if vol < 0:
        T = T[:, ::-1].copy()
        surf = pv.PolyData(P, np.hstack([np.full((len(T), 1), 3), T]).ravel())
    return surf


def _netz_von(m):
    """PolyData eines Bauteilnetzes oder eines Platzhalters (fein_netz.BauteilNetzBeiBedarf, vernetzt erst jetzt)."""
    return m.netz() if hasattr(m, "netz") and callable(getattr(m, "netz")) else m


class _Oberflaechen:
    """VB1: orientierte Bauteiloberflächen (_oriented_surface) erst beim ersten Zugriff je Bauteil. Mit gewählten
    Kontaktflächen und ohne großes Gleiten braucht ContactModel sie nicht – dann wird das feine Netz des ganzen Bauteils
    (Platzhalter aus fein_netz) gar nicht erzeugt. Gleiche Werte wie die frühere Liste."""

    def __init__(self, part_meshes):
        self._m = list(part_meshes)
        self._c = {}

    def __len__(self):
        return len(self._m)

    def __getitem__(self, k):
        if k not in self._c:
            self._c[k] = _oriented_surface(_netz_von(self._m[k]))
        return self._c[k]


def _cached_warp_mesh(cache, surfs, k):
    """Warp-Netz des Bauteils k – je Bauteil nur einmal gebaut (N11: vorher je Bauteilpaar neu)."""
    if k not in cache:
        cache[k] = _warp_mesh(surfs[k])
    return cache[k]


def query_closest(mesh, points, max_dist):
    """GPU: nächster Punkt, Dreiecksnormale und Innen/Außen-Vorzeichen (+1 außen, −1 innen) je Punkt.
    mesh: wp.Mesh aus _warp_mesh bzw. _cached_warp_mesh."""
    n = len(points)
    closest = wp.zeros(n, dtype=wp.vec3)
    fnormal = wp.zeros(n, dtype=wp.vec3)
    sign = wp.zeros(n, dtype=float)
    found = wp.zeros(n, dtype=wp.int32)
    wp.launch(_closest_kernel, dim=n, inputs=[mesh.id, wp.array(np.asarray(points, dtype=np.float32), dtype=wp.vec3),
                                              float(max_dist), closest, fnormal, sign, found])
    return (closest.numpy().astype(np.float64), fnormal.numpy().astype(np.float64), sign.numpy(),
            found.numpy().astype(bool))


@wp.kernel
def _naechster_kernel(mesh: wp.uint64, pts: wp.array(dtype=wp.vec3), max_dist: float, geschlossen: int,
                      closest: wp.array(dtype=wp.vec3), fnormal: wp.array(dtype=wp.vec3), sign: wp.array(dtype=float),
                      face: wp.array(dtype=wp.int32), found: wp.array(dtype=wp.int32)):
    """Wie _closest_kernel, zusätzlich das getroffene Dreieck; offene Netze (gewählte Flächen): Vorzeichen über die
    Dreiecksnormale statt über die Windungszahl."""
    tid = wp.tid()
    p = pts[tid]
    if geschlossen == 1:
        q = wp.mesh_query_point_sign_winding_number(mesh, p, max_dist)
        if q.result:
            closest[tid] = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
            fnormal[tid] = wp.mesh_eval_face_normal(mesh, q.face)
            sign[tid] = q.sign
            face[tid] = q.face
            found[tid] = 1
    else:
        q2 = wp.mesh_query_point_no_sign(mesh, p, max_dist)
        if q2.result:
            cp = wp.mesh_eval_position(mesh, q2.face, q2.u, q2.v)
            fn = wp.mesh_eval_face_normal(mesh, q2.face)
            closest[tid] = cp
            fnormal[tid] = fn
            sign[tid] = wp.where(wp.dot(p - cp, fn) < 0.0, -1.0, 1.0)
            face[tid] = q2.face
            found[tid] = 1


@wp.kernel
def _strahl_kernel(mesh: wp.uint64, pts: wp.array(dtype=wp.vec3), dirs: wp.array(dtype=wp.vec3), max_t: float,
                   aktiv: wp.array(dtype=wp.int32), treffer: wp.array(dtype=wp.vec3), face: wp.array(dtype=wp.int32),
                   t_out: wp.array(dtype=float), found: wp.array(dtype=wp.int32)):
    """KR3: Gegenpunkt entlang der Normale der Kontaktseite (Strahl ab dem Punkt, Länge max_t) – für Punkte, deren
    nächster Punkt seitlich liegt (Richtung > 45° neben der Normale)."""
    tid = wp.tid()
    if aktiv[tid] == 0:
        return
    p = pts[tid]
    q = wp.mesh_query_ray(mesh, p, dirs[tid], max_t)
    if q.result:
        treffer[tid] = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
        face[tid] = q.face
        t_out[tid] = q.t
        found[tid] = 1


def _flaechen_hash(face):
    """Wie fenster.hilfen.face_hash (Typ, Fläche, Schwerpunkt) – hier ohne Abhängigkeit von der Oberfläche."""
    c = face.center()
    return f"{str(face.geom_type).split('.')[-1]}_{face.area:.3f}_{c.X:.3f}_{c.Y:.3f}_{c.Z:.3f}"


def _modell_diagonale(cad_parts):
    """Diagonale des Hüllquaders aller Bauteile (mm) – Bezug der Toleranz der Flächensuche; 100 mm, wenn unbekannt."""
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for p in cad_parts or []:
        m = p.get("mesh") if isinstance(p, dict) else None
        if m is not None and getattr(m, "n_points", 0):
            b = np.asarray(m.bounds, dtype=float)
            lo, hi = np.minimum(lo, b[0::2]), np.maximum(hi, b[1::2])
    d = float(np.linalg.norm(hi - lo))
    return d if np.isfinite(d) and d > 0 else 100.0


def _flaechen_netz(faces):
    """Fein vernetzte CAD-Flächen (Toleranzen wie importer.fine_part_mesh) als ein Netz mit Außennormalen. Vernetzt
    werden Kopien – die Triangulation der angezeigten Form bleibt unberührt (Q1, Doku 33)."""
    from build123d import Shape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    try:
        from src.geometry.importer import _flaeche_ocp
    except ImportError:
        from geometry.importer import _flaeche_ocp
    teile = []
    for f in faces:
        kopie = Shape.cast(BRepBuilderAPI_Copy(f.wrapped, True, False).Shape())
        m = _flaeche_ocp(kopie, tolerance=0.002, angular_tolerance=0.02)
        if m is not None and m.n_cells:
            teile.append(m)
    if not teile:
        return None
    netz = teile[0] if len(teile) == 1 else pv.merge(teile)
    return netz.clean().triangulate()


def kontakte_mit_flaechen(contacts, cad_parts):
    """
    Kontakte für die Rechnung (KS3): ist ein Kontakt auf von Hand gewählte Kontaktflächen beschränkt (faces_a/faces_b,
    Hashes wie bei den Randbedingungen, UA6), bekommt die Kopie die fein vernetzten Flächen als "_netz_a"/"_netz_b" – der
    Solver sucht Kontaktpunkte und Gegenpunkte dann nur dort. KT2: in ALLEN Kontaktarten (auch Verbund und
    „ohne Abheben“, wie Exact); vorher nur reibungsfrei/Reibung/nur Wärme, Verbund verband dann auch ungewählte Flächen.
    Ohne Wahl unverändert (automatische Suche auf den ganzen Bauteiloberflächen, Verbund mit KB1-Zweitsuche).
    Netze je Bauteil, Form und Flächenwahl zwischengespeichert.
    VB1: Die noch fehlenden Flächennetze aller Kontakte werden in einem Zug vernetzt – bei größeren Modellen gleichzeitig in
    Hilfsprozessen (src/geometry/fein_netz.py, gleiche Aufrufe und gleiches Netz wie _flaechen_netz).
    """
    # 1. fehlende Flächennetze sammeln und gemeinsam vernetzen
    fehlend = {}                                           # (Bauteil, Schlüssel) → gefundene Flächen
    for c in contacts or []:
        fa, fb = c.get("faces_a") or [], c.get("faces_b") or []
        if not (fa and fb):
            continue
        for teil, hs in ((int(c["part_a"]), fa), (int(c["part_b"]), fb)):
            p = cad_parts[teil] if 0 <= teil < len(cad_parts) else {}
            shape = p.get("shape")
            if shape is None:
                continue
            key = (id(shape), tuple(sorted(hs)))
            if key in p.setdefault("_kf_netze", {}) or (teil, key) in fehlend:
                continue
            # PM1 (P4): tolerant auflösen (Vorzeichen „-0.000“ ↔ „0.000“ nach Booleschen Operationen)
            from src.flaechenwahl import aufloesen
            gef, fehlt = aufloesen([(f, _flaechen_hash(f)) for f in shape.faces()], hs, _modell_diagonale(cad_parts))
            if fehlt:
                print(f"Kontakt Bauteil {teil + 1}: {len(fehlt)} gewählte Fläche(n) gibt es nicht mehr – neu wählen")
            fehlend[(teil, key)] = gef
    if fehlend:
        try:
            from src.geometry import fein_netz as _FN
        except ImportError:
            from geometry import fein_netz as _FN
        liste = list(fehlend.items())
        netze_neu, _ = _FN.vernetzen([gef for _, gef in liste], [],
                                     parallel=_FN.lohnt_pool(cad_parts, sorted({t for (t, _), _ in liste})))
        for ((teil, key), _), n in zip(liste, netze_neu):
            cad_parts[teil]["_kf_netze"][key] = n
    # 2. Kontakte mit den Netzen
    out = []
    for c in contacts or []:
        c2 = dict(c)
        try:                                               # KB1: Bauteilnamen für die Meldungen des Lösers
            c2["_namen"] = [str(cad_parts[int(c[k])].get("name") or f"Bauteil {int(c[k]) + 1}") for k in ("part_a", "part_b")]
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            pass
        fa, fb = c.get("faces_a") or [], c.get("faces_b") or []
        if fa and fb:                                      # KT2 (K3): alle Arten (TR2: „nur Wärme“ schon vorher)
            netze = []
            for teil, hs in ((int(c["part_a"]), fa), (int(c["part_b"]), fb)):
                p = cad_parts[teil] if 0 <= teil < len(cad_parts) else {}
                shape = p.get("shape")
                if shape is None:
                    netze.append(None)
                    continue
                netze.append(p.setdefault("_kf_netze", {})[(id(shape), tuple(sorted(hs)))])
            if all(n is not None for n in netze):
                c2["_netz_a"], c2["_netz_b"] = netze
            else:
                print(f"Kontakt Bauteil {int(c['part_a']) + 1}/{int(c['part_b']) + 1}: gewählte Kontaktflächen nicht "
                      "gefunden – automatische Suche auf den ganzen Oberflächen")
        out.append(c2)
    return out


EREIGNIS_WINKEL = 15.0     # KS7: Flächenwechsel, wenn die mittlere Kontaktnormale mehr als 15° von der beim letzten Ereignis abweicht
EREIGNIS_SPALT = 10.0      # KS7: Punkt trägt, wenn sein Spalt ≤ 10·δ (weicher Kontakt; Kraft dort ≈ 5·10⁻⁵·k·δ, ½ Voxel)
EREIGNIS_STEHT = 0.25      # KS7: Kontaktort einer Seite „steht“, wenn er im Teilschritt höchstens ¼ des Wegs der anderen Seite wandert


def kontakt_ereignisse(verlauf, winkel=EREIGNIS_WINKEL):
    """
    Ereignisse des großen Gleitens aus dem Teilschrittverlauf (KS7, Doku 25 § 19.10; Grundlage für einen Voxel-Vorlauf der
    Exact-Rechnung, Doku 51 § 10.11). verlauf: Liste je Teilschritt {schritt, teil, zeit (Programmzeit k − 1 + Lastanteil),
    sprung (größter Sprung in mm, 0 = keiner), kontakte: [ContactModel.teilschritt_bild()]}. Je Kontakt:
      beginn         erste tragende Punkte (vorher keine)
      flaechenwechsel  mittlere Kontaktnormale weicht mehr als `winkel` Grad von der beim letzten Ereignis ab (Kante überfahren:
                     Schräge → Rastfläche)
      sprung         Relativbewegung der Partner in einer Lösung > GROSS_SPRUNG Voxel (Abschnappen)
      rollenwechsel  der kraftgewichtete Kontaktort einer Seite steht (wandert höchstens EREIGNIS_STEHT des Wegs der anderen, die
                     mindestens ½ Voxel wandert), vorher stand der der anderen Seite: jetzt trägt eine Kante bzw. Rundung von `traeger`
                     (Bauteil) auf der Fläche der Gegenseite (P18: Unterseite des Gegenstücks über die hintere Nasenkante des Hakens)
      ende           keine tragenden Punkte mehr
    Rückgabe: Liste von dict(art, kontakt, schritt, teil, zeit, zeit_vorher (letzter Teilschritt davor = letzter Zustand ohne
    das Ereignis), ort, ort_gegen, normale, flaeche, normalkraft, reibkraft, seite, gegen[, sprung_mm, winkel, traeger]).
    """
    cosw = np.cos(np.radians(winkel))
    zustand = {}                                   # je Kontakt: tragend?, Normale beim letzten Ereignis, Ort davor, Träger
    out = []
    t_vor = 0.0
    for e in verlauf:
        for b in e.get("kontakte") or []:
            kid = b["kontakt"]
            z = zustand.setdefault(kid, {"tragend": False, "n": None, "ort": None, "traeger": None})
            basis = dict(kontakt=kid, schritt=e["schritt"], teil=e["teil"], zeit=float(e["zeit"]), zeit_vorher=t_vor,
                         ort=b["ort"], ort_gegen=b["ort_gegen"], normale=b["normale"], flaeche=b["flaeche"],
                         normalkraft=b["normalkraft"], reibkraft=b["reibkraft"], seite=b["seite"], gegen=b["gegen"])
            tragend = b["punkte"] > 0 and b["normale"] is not None
            if tragend and not z["tragend"]:
                out.append(dict(basis, art="beginn"))
                z["n"] = np.asarray(b["normale"], dtype=float)
            elif tragend and z["n"] is not None:
                c = float(np.dot(z["n"], np.asarray(b["normale"], dtype=float)))
                if c < cosw:
                    out.append(dict(basis, art="flaechenwechsel", winkel=float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))))
                    z["n"] = np.asarray(b["normale"], dtype=float)
            elif not tragend and z["tragend"]:
                out.append(dict(basis, art="ende"))
                z["n"] = None
            if tragend and z["ort"] is not None and e.get("h"):
                # welche Seite trägt mit einer Kante/Rundung? Deren Kontaktort steht, der der anderen wandert
                d_s = float(np.linalg.norm(np.subtract(b["ort"], z["ort"][0])))
                d_g = float(np.linalg.norm(np.subtract(b["ort_gegen"], z["ort"][1])))
                tr = None
                if d_g >= 0.5 * e["h"] and d_s <= EREIGNIS_STEHT * d_g:
                    tr = b["seite"]
                elif d_s >= 0.5 * e["h"] and d_g <= EREIGNIS_STEHT * d_s:
                    tr = b["gegen"]
                if tr is not None:
                    if z["traeger"] is not None and tr != z["traeger"]:
                        out.append(dict(basis, art="rollenwechsel", traeger=int(tr)))
                    z["traeger"] = tr
            elif not tragend:
                z["traeger"] = None
            z["ort"] = (b["ort"], b["ort_gegen"]) if tragend else None
            z["tragend"] = tragend
        if e.get("sprung", 0.0) > 0.0:
            out.append(dict(art="sprung", kontakt=None, schritt=e["schritt"], teil=e["teil"], zeit=float(e["zeit"]),
                            zeit_vorher=t_vor, sprung_mm=float(e["sprung"])))
        t_vor = float(e["zeit"])
    return out


def kontakte_signatur(contacts):
    """Kontaktdefinitionen für die Prüfsumme des Zwischenspeichers: Flächennetze (_netz_*) über Größe und Fläche
    statt über repr (Speicheradresse)."""
    def frei(v):
        return (int(v.n_points), int(v.n_cells), round(float(v.area), 9)) if isinstance(v, pv.DataSet) else v
    return repr([{k: frei(v) for k, v in sorted(c.items())} for c in contacts or []])


def _konvexe_kanten(P, T, h, winkel=None):
    """Kanten eines Dreiecksnetzes (Außennormalen), an denen „Kante auf Fläche“ entsteht:
      scharf: Knick zwischen Nachbardreiecken über `winkel` (Standard KANTE_WINKEL), nach außen gewölbt;
      rund:   nach außen gewölbte Rundung mit Radius < KANTE_RADIUS·h (Krümmung Knickwinkel / Schwerpunktabstand der
              Nachbardreiecke) – für das Voxelnetz ebenfalls eine Kante (P18: Rundung r = 0,2 mm bei h = 0,109 mm).
    Rückgabe: (T, 3) bool scharfe Kante gegenüber Ecke i, (T,) bool Dreieck einer engen Rundung, Strecken (K, 2, 3) aller
    solchen Kanten, Strecken nur der scharfen Kanten."""
    winkel = KANTE_WINKEL if winkel is None else winkel
    nT = len(T)
    if nT == 0:
        return np.zeros((0, 3), dtype=bool), np.zeros(0, dtype=bool), np.zeros((0, 2, 3)), np.zeros((0, 2, 3))
    n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    e = np.stack([np.sort(np.stack([T[:, (i + 1) % 3], T[:, (i + 2) % 3]], axis=1), axis=1) for i in range(3)], axis=1)
    key = (e[..., 0] * np.int64(len(P)) + e[..., 1]).ravel()
    order = np.argsort(key, kind="stable")
    sk = key[order]
    gleich = sk[1:] == sk[:-1]
    i1, i2 = order[:-1][gleich], order[1:][gleich]              # Einträge (Dreieck·3 + Ecke) derselben Kante
    t1, t2 = i1 // 3, i2 // 3
    cosw = np.einsum('ij,ij->i', n[t1], n[t2])
    p_k = P[e.reshape(-1, 2)[i1, 0]]
    konvex = np.einsum('ij,ij->i', P[T[t2, i2 % 3]] - p_k, n[t1]) < 0.0
    scharf = konvex & (cosw < np.cos(np.radians(winkel)) - KANTE_RAUSCHEN)
    S_ = (P[T].sum(axis=1)) / 3.0
    kr = np.arccos(np.clip(cosw, -1.0, 1.0)) / np.maximum(np.linalg.norm(S_[t1] - S_[t2], axis=1), 1e-300)
    rund_k = konvex & ~scharf & (kr > 1.0 / (KANTE_RADIUS * h))
    out = np.zeros(nT * 3, dtype=bool)
    out[i1[scharf]] = True
    out[i2[scharf]] = True
    rund = np.zeros(nT, dtype=bool)
    rund[t1[rund_k]] = True
    rund[t2[rund_k]] = True
    return out.reshape(nT, 3), rund, P[e.reshape(-1, 2)[i1[scharf | rund_k]]], P[e.reshape(-1, 2)[i1[scharf]]]


def _abstand_segmente(x, seg, block=1024):
    """Kleinster Abstand der Punkte x (N, 3) zu den Strecken seg (K, 2, 3); ohne Strecken unendlich."""
    x = np.asarray(x, dtype=np.float64)
    if len(seg) == 0 or len(x) == 0:
        return np.full(len(x), np.inf)
    a, d = seg[:, 0], seg[:, 1] - seg[:, 0]
    dd = np.maximum(np.einsum('ij,ij->i', d, d), 1e-300)
    out = np.empty(len(x))
    for i in range(0, len(x), block):
        v = x[i:i + block, None, :] - a[None]
        t = np.clip(np.einsum('nkj,kj->nk', v, d) / dd, 0.0, 1.0)
        out[i:i + block] = np.sqrt(np.min(np.einsum('nkj,nkj->nk', v - t[..., None] * d[None], v - t[..., None] * d[None]),
                                          axis=1))
    return out


def _eckennormalen(P, T, winkel=None):
    """Glatte Normale je Dreiecksecke (T, 3, 3): Mittel (gleich gewichtet) der Normalen aller Dreiecke an dieser Ecke, die
    höchstens `winkel` (KANTE_WINKEL) von der Normale des Dreiecks abweichen – Rundungen werden stetig, ebene Flächen
    bleiben eben, scharfe Kanten bleiben scharf. Baryzentrisch interpoliert ergibt das die Normale am Gegenpunkt
    („glatte Normale“ statt der Normale des getroffenen Dreiecks, KS3)."""
    winkel = KANTE_WINKEL if winkel is None else winkel
    nT = len(T)
    cr = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    A = np.linalg.norm(cr, axis=1)
    n = cr / np.maximum(A, 1e-300)[:, None]
    V = T.ravel()
    tri = np.repeat(np.arange(nT), 3)
    o = np.argsort(V, kind="stable")
    Vs, ts = V[o], tri[o]
    acc = n[ts].copy()                                         # eigenes Dreieck (gleich gewichtet: große ebene Dreiecke
                                                               # neben einer Rundung überwögen sonst, P18)
    cosg = np.cos(np.radians(winkel))
    d = 1
    while d < len(Vs):
        gl = Vs[d:] == Vs[:-d]
        if not gl.any():
            break
        i, j = np.nonzero(gl)[0], np.nonzero(gl)[0] + d
        ok = np.einsum('ij,ij->i', n[ts[i]], n[ts[j]]) >= cosg
        np.add.at(acc, i[ok], n[ts[j[ok]]])
        np.add.at(acc, j[ok], n[ts[i[ok]]])
        d += 1
    acc /= np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-300)
    out = np.empty((nT * 3, 3))
    out[o] = acc
    return out.reshape(nT, 3, 3)


def _gegenflaeche(surf, geschlossen, radius, such, h, gewaehlt=None):
    """Gegenfläche für _paare: Punkte in Referenzlage, Dreiecke, eigenes wp.Mesh (wird bei großem Gleiten verformt),
    Vorzeichen über die Windungszahl (geschlossen) bzw. die Dreiecksnormale (gewählte Flächen), Suchradien.
    gewaehlt (GW2): Netz der gewählten Flächen – `surf` ist dann die GESCHLOSSENE Bauteiloberfläche (Vorzeichen sicher über
    die Windungszahl), Gegenpunkte nur auf ihren Dreiecken, die zu den gewählten Flächen gehören (Maske „gewaehlt“)."""
    s = surf.triangulate()
    maske = None
    if gewaehlt is not None:
        T_ = s.faces.reshape(-1, 4)[:, 1:].astype(np.int64)
        P_ = np.asarray(s.points, dtype=np.float64)
        cg_ = P_[T_].mean(axis=1)
        g_ = gewaehlt.triangulate()
        cp_, _f, _s, ok_ = query_closest(_warp_mesh(g_), cg_, 0.5 * h + 1e-9)
        maske = ok_ & (np.linalg.norm(cg_ - cp_, axis=1) <= 0.05 * h)
    return {"P0": np.asarray(s.points, dtype=np.float64), "T": s.faces.reshape(-1, 4)[:, 1:].astype(np.int64),
            "wm": _warp_mesh(s), "geschlossen": 1 if geschlossen else 0, "radius": float(radius), "such": float(such),
            "h": float(h),
            "nk": _eckennormalen(np.asarray(s.points, dtype=np.float64), s.faces.reshape(-1, 4)[:, 1:].astype(np.int64)),
            **({"gewaehlt": maske} if maske is not None else {})}


def _paare(gm, xc, ns_c, u_master=None, kantig=None, sicher=None, scharf=None, diag=None):
    """
    Großes Gleiten (KS3): Gegenpunkt je Kopplungspunkt auf der Gegenfläche gm (Netz in Referenzlage P0, Dreiecke T,
    wp.Mesh wm) in der verformten Lage. xc: Kopplungspunkte (verformt), ns_c: Außennormale der Kontaktseite,
    u_master: Verschiebung der Netzpunkte (None = unverformt).
    Rückgabe: X_m (Gegenpunkt in REFERENZlage, für Element und Ansatzfunktionen), Normale (verformt, zeigt zur
    Kontaktseite), Spalt (< 0 Durchdringung), gefunden (im weiten Radius), gepaart (Spalt ≤ Suchabstand, zugewandt).
    """
    P = gm["P0"] if u_master is None else gm["P0"] + np.nan_to_num(np.asarray(u_master, dtype=np.float64))
    gm["wm"].points.assign(wp.array(P.astype(np.float32), dtype=wp.vec3))
    gm["wm"].refit()
    n = len(xc)
    closest = wp.zeros(n, dtype=wp.vec3)
    fnormal = wp.zeros(n, dtype=wp.vec3)
    sign = wp.zeros(n, dtype=float)
    face = wp.zeros(n, dtype=wp.int32)
    found = wp.zeros(n, dtype=wp.int32)
    wp.launch(_naechster_kernel, dim=n, inputs=[gm["wm"].id, wp.array(np.asarray(xc, dtype=np.float32), dtype=wp.vec3),
                                                float(gm["radius"]), int(gm["geschlossen"]), closest, fnormal, sign,
                                                face, found])
    cp = closest.numpy().astype(np.float64)
    fn = fnormal.numpy().astype(np.float64)
    sg, f, ok = sign.numpy(), face.numpy().astype(np.int64), found.numpy().astype(bool)
    if "gewaehlt" in gm:                                  # GW2: nur Dreiecke der gewählten Flächen sind Gegenpunkte
        ok &= gm["gewaehlt"][np.where(ok, f, 0)]
    xc = np.asarray(xc, dtype=np.float64)
    ns_c = np.asarray(ns_c, dtype=np.float64)
    h_ = gm.get("h", 0.0)
    such_ = gm["such"] + 10.0 * WEICH_BREITE * h_
    # Gegenpunkt muss ungefähr in Richtung der eigenen Normale liegen (sonst wertet die Linearisierung seitliches
    # Vorbeischieben als Annäherung: Stirnfläche des Hakens unter der Rundung des Gegenstücks, P18)
    dvec = xc - cp
    dist = np.linalg.norm(dvec, axis=1)
    schraeg = (dist > 0.1 * h_) & (np.abs(np.einsum('ij,ij->i', dvec, ns_c)) < RICHTUNG_COS * dist)
    # KR3 (N7): Punkte auf ebener Kontaktseite, deren nächster Gegenpunkt seitlich liegt (Rundung/Kante der Gegenseite
    # schräg vor dem Punkt), nicht aussortieren, sondern den Gegenpunkt ENTLANG der eigenen Normale suchen (Strahl;
    # eingedrungen: rückwärts). Sonst bleiben sie den ganzen Teilschritt ohne Kontakt, und die Kante fährt bis zu
    # 4 Voxel tief hinein (Schnapphaken modifiziert, Doku 33 „KR3“).
    # Vorzeichen verlässlich (für die Überdeckungsprüfung, KR3): geschlossene Gegenfläche (Windungszahl) oder Lot im Inneren
    # eines Dreiecks; bei offenen Flächen (gewählte Flächen) ist es neben dem Flächenrand oft falsch („innen“ weit weg)
    if sicher is not None:
        fn_e = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-30)
        sicher.append(ok & ((gm["geschlossen"] == 1) | (dist <= 1e-9)
                            | (np.abs(np.einsum('ij,ij->i', dvec, fn_e)) >= 0.98 * dist)))
    flach = np.ones(n, dtype=bool) if kantig is None else ~np.asarray(kantig, dtype=bool)
    # KR3 (Runde 2, N2): Punkte auf einer Kante/engen Rundung der Kontaktseite rechnen mit der Normale der Gegenseite (unten);
    # für sie ist die Richtung zum nächsten Punkt die Kontaktrichtung – die 45°-Regel gegen die eigene Flächennormale gilt nur
    # für Punkte auf ebener Fläche. Sonst verlor die Hinterkante der Hakenoberseite unter der Blockrundung den Kontakt, der
    # Haken sprang in den Block und rastete je nach Lauf falsch ein (17 … 149 N, Doku 33 „KR3 Runde 2“). Ganz ohne Grenze
    # paarten sich Kantenpunkte aber auch seitlich (quer zur eigenen Fläche) – der Block schob den Haken längs (P18 grob
    # 2 663 N); daher eine weitere Grenze KANTE_COS (75°) statt 45°, und nur an SCHARFEN Kanten (enge Rundungen wie die
    # Hakenspitze von P18 behalten 45°: sonst fing der grobe P18 schon beim ersten Kontakt ein, test_op1 STARR)
    weit = ~flach if scharf is None else (~flach & np.asarray(scharf, dtype=bool))
    schraeg = np.where(weit, (dist > 0.1 * h_) & (np.abs(np.einsum('ij,ij->i', dvec, ns_c)) < KANTE_COS * dist), schraeg)
    kand = ok & schraeg & flach
    if np.any(kand) and such_ > 0.0:
        innen = sg < 0
        dirs = np.where(innen[:, None], -ns_c, ns_c)
        tr, fc2, tt, fd2 = (wp.zeros(n, dtype=wp.vec3), wp.zeros(n, dtype=wp.int32), wp.zeros(n, dtype=float),
                            wp.zeros(n, dtype=wp.int32))
        wp.launch(_strahl_kernel, dim=n, inputs=[gm["wm"].id, wp.array(xc.astype(np.float32), dtype=wp.vec3),
                                                 wp.array(dirs.astype(np.float32), dtype=wp.vec3), float(such_),
                                                 wp.array(kand.astype(np.int32), dtype=wp.int32), tr, fc2, tt, fd2])
        hit = kand & fd2.numpy().astype(bool)
        if "gewaehlt" in gm:                              # GW2: Strahl trifft nur gewählte Flächen
            hit &= gm["gewaehlt"][np.where(hit, fc2.numpy().astype(np.int64), 0)]
        if np.any(hit):
            cp[hit] = tr.numpy().astype(np.float64)[hit]
            f[hit] = fc2.numpy().astype(np.int64)[hit]
            T_ = gm["T"][f[hit]]
            e1, e2 = P[T_[:, 1]] - P[T_[:, 0]], P[T_[:, 2]] - P[T_[:, 0]]
            fn[hit] = np.cross(e1, e2)
            dvec[hit] = xc[hit] - cp[hit]
            dist[hit] = np.linalg.norm(dvec[hit], axis=1)
            schraeg[hit] = False
    # Baryzentrische Lage im verformten Dreieck → derselbe Materialpunkt in der Referenzlage
    T = gm["T"][np.where(ok, f, 0)]
    A, B, Cc = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    v0, v1, v2 = B - A, Cc - A, cp - A
    d00, d01, d11 = (np.einsum('ij,ij->i', v0, v0), np.einsum('ij,ij->i', v0, v1), np.einsum('ij,ij->i', v1, v1))
    d20, d21 = np.einsum('ij,ij->i', v2, v0), np.einsum('ij,ij->i', v2, v1)
    den = np.where(np.abs(d00 * d11 - d01 * d01) > 1e-300, d00 * d11 - d01 * d01, 1.0)
    bv, bw = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
    P0 = gm["P0"]
    Xm = (1.0 - bv - bw)[:, None] * P0[T[:, 0]] + bv[:, None] * P0[T[:, 1]] + bw[:, None] * P0[T[:, 2]]
    nrm = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-30)
    if "nk" in gm:
        # glatte Normale am Gegenpunkt (Eckennormalen baryzentrisch, Referenzlage – kleine Drehungen)
        nk = gm["nk"][np.where(ok, f, 0)]
        ng = (1.0 - bv - bw)[:, None] * nk[:, 0] + bv[:, None] * nk[:, 1] + bw[:, None] * nk[:, 2]
        ng /= np.maximum(np.linalg.norm(ng, axis=1, keepdims=True), 1e-30)
        nrm = np.where(ok[:, None], ng, nrm)
    gap = dist * np.where(sg < 0, -1.0, 1.0)
    # KR3: eingedrungene Punkte bis EINDRING_PAAR Voxel Tiefe (mindestens wie bisher bis zum Suchabstand) bleiben gepaart
    # und werden herausgedrückt – vorher galt |Spalt| ≤ Suchabstand, bei kleinem Suchabstand (0,11 mm) bekamen tiefer
    # eingedrungene Punkte nie wieder einen Gegenpunkt
    tief_ = max(EINDRING_PAAR * h_, such_)
    gepaart = ok & (gap <= such_) & (gap >= -tief_) & (np.einsum('ij,ij->i', ns_c, nrm) < FACING_COS)
    gepaart &= ~schraeg
    # Kontaktrichtung von der EBENEN Seite: liegt der Punkt der Kontaktseite auf ebener Fläche, ihre Außennormale
    # (umgekehrt, zeigt von der Gegenseite zur Kontaktseite) – eindeutig, auch wenn der Gegenpunkt auf einer Kante oder
    # Rundung liegt (Hinweis des Nutzers, KS3); liegt er selbst auf einer Kante/engen Rundung, die glatte Normale der
    # Gegenseite. Die Normale der Gegenseite prüft außerdem, ob die Flächen einander zugewandt sind.
    eigen = ok if kantig is None else ok & ~np.asarray(kantig, dtype=bool)
    nrm = np.where(eigen[:, None], -np.asarray(ns_c, dtype=np.float64), nrm)
    return Xm, nrm, gap, ok, gepaart


def _gegenpunkt_lokal(mapper, Xm, versatz, master):
    """Gegenpunkt der Zeile = Materialpunkt Xm + derselbe Versatz wie der Kopplungspunkt (wie cxm + shift beim Aufbau,
    die Zeile koppelt Punkte gleichen Abstands); liegt er außerhalb der Voxel der Gegenseite, Xm selbst.
    Rückgabe: Punkt, Zelle (Index des Mappers, < 0 = nicht gefunden), lokale Koordinaten."""
    X = Xm + versatz
    c, l, _ = mapper.locate(X, master)
    bad = c < 0
    if bad.any():
        c2, l2, _ = mapper.locate(Xm[bad], master)
        c[bad], l[bad], X[bad] = c2, l2, Xm[bad]
    return X, c, l


def _bisect_triangles(surf, max_edge, max_triangles):
    """
    Teildreiecke (T, 3, 3) wie `field_mapping.subdivide_long_triangles` (gleiche Kantenwahl mit Dreiecksbudget, gleiche
    Halbierung an der längsten Kante, gleiche Reihenfolge), aber ohne das Zusammenführen doppelter Kantenmittelpunkte
    und ohne PolyData: die Abtastung braucht nur die Eckpunkte je Dreieck. Doppelte Mittelpunkte (Nachbardreiecke
    halbieren dieselbe Kante) sind bitgleich (0,5·(a + b) = 0,5·(b + a)), die Ecken also dieselben Zahlen. Bis v4.2.29
    kostete das Zusammenführen (Sortieren von Millionen Punkten) bei T08 (Gewinde, 9 932 schmale Dreiecke → 3,8 Mio.
    Teildreiecke) rund 1,5 s, die Halbierung über einen wachsenden Punktspeicher weitere 2 s (Doku 33 „Z6“).
    """
    surf = surf.triangulate()
    pts = np.asarray(surf.points, dtype=np.float64)
    P = pts[surf.faces.reshape(-1, 4)[:, 1:]]
    L = np.stack([np.linalg.norm(P[:, 1] - P[:, 0], axis=1), np.linalg.norm(P[:, 2] - P[:, 1], axis=1),
                  np.linalg.norm(P[:, 0] - P[:, 2], axis=1)], axis=1).max(axis=1)
    if len(L) >= 0.8 * max_triangles:
        return P
    A = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    H = 2.0 * A / np.maximum(L, 1e-30)

    def estimate(e):                                       # wie field_mapping.subdivide_long_triangles
        split = L > e
        n_split = 2.9 * 2.0 * np.maximum(1.0, L[split] / e) * np.maximum(1.0, H[split] / e)
        return float((~split).sum() + n_split.sum())

    e = max_edge
    if estimate(e) > max_triangles:
        lo, hi = e, e * 2.0
        for _ in range(60):
            if estimate(hi) <= max_triangles:
                break
            hi *= 2.0
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if estimate(mid) > max_triangles else (lo, mid)
        e = hi
    e = max(e, np.sqrt(4.5 * float(surf.area) / 10 ** 12))   # wie _subdivide_long_triangles (Budget 10¹²)
    def nrm(v):
        return np.linalg.norm(v, axis=1)
    # Kantenlängen je Dreieck (Kante j: Ecke j → j+1). Die Kinder [a, m, c] und [m, b, c] erben je eine Kante des
    # Eltern-Dreiecks (|a − c| bzw. |c − b|, dieselben Differenzen → dieselben Zahlen) und teilen sich |c − m|
    done = []
    ed = np.stack([nrm(P[:, 1] - P[:, 0]), nrm(P[:, 2] - P[:, 1]), nrm(P[:, 0] - P[:, 2])], axis=1)
    for _ in range(64):
        k = ed.argmax(axis=1)
        i_ = np.arange(len(P))
        long_ = ed[i_, k] > e
        done.append(P[~long_])
        P, k, ed = P[long_], k[long_], ed[long_]
        if len(P) == 0:
            break
        i_ = np.arange(len(P))
        k1, k2 = (k + 1) % 3, (k + 2) % 3
        a, b, c = P[i_, k], P[i_, k1], P[i_, k2]
        m = 0.5 * (a + b)
        e_cm = nrm(c - m)
        ed = np.concatenate([np.stack([nrm(m - a), e_cm, ed[i_, k2]], axis=1),
                             np.stack([nrm(b - m), ed[i_, k1], e_cm], axis=1)])
        P = np.concatenate([np.stack([a, m, c], axis=1), np.stack([m, b, c], axis=1)])
    return np.concatenate(done + ([P] if len(P) else []))


def _sample_surface(surf, max_edge, max_triangles=1_500_000):
    """
    Integrationspunkte (Position, Außennormale, Fläche) mit Abstand ≈ max_edge: Dreiecke auf ≤ max_edge unterteilen,
    dann je Rasterzelle (Kante max_edge) und Normalenrichtung zu einem Punkt zusammenfassen (flächengewichtet).
    Ohne das Zusammenfassen liefern lange, schmale CAD-Dreiecke (Zylinder) durch die Halbierung viele Splitter –
    z.B. 370 000 statt ~20 000 Punkte für 300 mm² (Rechenzeit, Speicher, Überbestimmung).
    """
    P = _bisect_triangles(surf, max_edge, max_triangles)
    cr = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    area = 0.5 * np.linalg.norm(cr, axis=1)
    ok = area > 1e-14
    if not ok.all():
        P, cr, area = P[ok], cr[ok], area[ok]
    x, n, a = (P[:, 0] + P[:, 1] + P[:, 2]) / 3.0, cr / (2.0 * area[:, None]), area     # = P.mean(axis=1), bitgleich
    if len(x) == 0:
        return x, n, a
    # Rasterzelle + grobe Normalenrichtung (Hauptachse und Vorzeichen) als Schlüssel: gegenüberliegende Flächen
    # einer dünnen Wand oder Flächen an Kanten werden nicht vermischt
    cell = np.floor((x - x.min(axis=0)) / max_edge).astype(np.int64)
    ax = np.argmax(np.abs(n), axis=1)
    sg = (n[np.arange(len(n)), ax] > 0).astype(np.int64)
    nc = cell.max(axis=0) + 1
    if int(np.prod(nc)) * 6 <= DENSE_RANK_MAX:
        # Rang über ein dichtes Feld (Zelle, Richtung) statt Sortieren: gleiche, aufsteigende Nummerierung wie
        # np.unique über den Schlüssel unten (lexikografisch nach Zelle x, y, z und Richtung)
        dense = ((cell[:, 0] * nc[1] + cell[:, 1]) * nc[2] + cell[:, 2]) * 6 + ax * 2 + sg
        used = np.zeros(int(np.prod(nc)) * 6, dtype=bool)
        used[dense] = True
        grp = np.searchsorted(np.flatnonzero(used), dense)
    else:
        key = (((cell[:, 0] * 1_000_003 + cell[:, 1]) * 1_000_033 + cell[:, 2]) * 6 + ax * 2 + sg)
        _, grp = np.unique(key, return_inverse=True)
    A = np.bincount(grp, weights=a)
    X = np.stack([np.bincount(grp, weights=a * x[:, d]) for d in range(3)], axis=1) / A[:, None]
    Nn = np.stack([np.bincount(grp, weights=a * n[:, d]) for d in range(3)], axis=1)
    Nn /= np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-30)
    return X, Nn, A


def _normal_spread_deg(n, a):
    """Streuung der Flächennormalen (Grad): 95-%-Quantil des Winkels zur flächengemittelten Normale (Krümmungsmaß)."""
    if len(n) == 0:
        return 0.0
    m = (np.asarray(a)[:, None] * n).sum(axis=0)
    m /= max(float(np.linalg.norm(m)), 1e-30)
    return float(np.percentile(np.degrees(np.arccos(np.clip(n @ m, -1.0, 1.0))), 95))


def _crop(surf, bounds, margin, refine=False):
    """
    Nur Dreiecke im (erweiterten) Hüllquader der Gegenseite – spart Abfragen.
    refine=True (ab v4.2.8, Kontaktpunkte): Dreiecke, die weit über den Quader hinausragen (große ebene CAD-Flächen
    bestehen aus wenigen langen Dreiecken), vorab auf ein Zehntel der Quaderdiagonale unterteilen und neu zuschneiden.
    Sonst zählt die ganze Fläche ins Dreiecksbudget von _sample_surface, die Abtastung wird überall gröber
    (K4 mit Block 120 × 60 mm: 580 statt 2211 Punkte, p₀ +43 %, Doku 33 Paket G2).
    """
    b = np.asarray(bounds, dtype=np.float64).reshape(3, 2)
    b = np.c_[b[:, 0] - margin, b[:, 1] + margin]
    D = float(np.linalg.norm(b[:, 1] - b[:, 0]))
    for _ in range(4 if refine else 1):
        P = np.asarray(surf.points, dtype=np.float64)
        T = surf.faces.reshape(-1, 4)[:, 1:]
        lo, hi = P[T].min(axis=1), P[T].max(axis=1)
        keep = np.all((hi >= b[:, 0]) & (lo <= b[:, 1]), axis=1)
        if not keep.any():
            return None
        surf = pv.PolyData(P, np.hstack([np.full((keep.sum(), 1), 3), T[keep]]).ravel()).clean()
        if not refine or float(np.max(hi[keep] - lo[keep])) <= 0.2 * D:
            break
        try:
            from src.physics.field_mapping import subdivide_long_triangles
        except ImportError:
            from physics.field_mapping import subdivide_long_triangles
        surf = subdivide_long_triangles(surf, 0.1 * D)
    return surf


def kontakt_vorpruefung(part_meshes, contact, h, cache=None):
    """KB1 (N19/N27): schnelle Prüfung VOR der Rechnung, ob ein Kontakt eine Kontaktfläche hat – wie die Paarsuche des
    Lösers (ContactModel), nur ohne Voxelnetz: Oberfläche der einen Seite abtasten, nächster Punkt der anderen.
    Rückgabe {"art": "passt" | "versatz" | "durchdringung" | "keine", "abstand": größter überbrückter Abstand [mm],
    "flaeche": gepaarte Fläche [mm²], "tief": eingesteckte Fläche [mm²], "such": Suchabstand}. „versatz“ = nur mit
    VERBUND_SUCH_VOXEL Voxeln gefunden (Verbund überbrückt das, andere Kontaktarten haben dort keine Wirkung).
    cache: dict für die Warp-Netze je Bauteil (id des Netzes)."""
    a, b = int(contact["part_a"]), int(contact["part_b"])
    hmax = float(np.max(h))
    search = float(contact.get("search") or default_search_distance(part_meshes))
    weit = max(search, VERBUND_SUCH_VOXEL * hmax)
    cache = {} if cache is None else cache
    out = {"art": "keine", "abstand": 0.0, "flaeche": 0.0, "tief": 0.0, "such": search}
    surfs = {}
    for k in (a, b):
        key = ("surf", id(part_meshes[k]))
        if key not in cache:
            cache[key] = _oriented_surface(part_meshes[k])
        surfs[k] = cache[key]
    f_std = f_weit = f_tief = 0.0
    gmax = 0.0
    for s_, m_ in ((a, b), (b, a)):
        sc = _crop(surfs[s_], surfs[m_].bounds, weit, refine=True)
        if sc is None:
            continue
        x, n, ar = _sample_surface(sc, 0.5 * hmax)
        if len(x) == 0:
            continue
        wkey = ("warp", id(part_meshes[m_]))
        if wkey not in cache:
            cache[wkey] = _warp_mesh(surfs[m_])
        cp, fn, sg, found = query_closest(cache[wkey], x, 1.0e6)
        d = np.linalg.norm(x - cp, axis=1)
        zu = np.einsum('ij,ij->i', n, fn) < FACING_COS
        std = found & zu & (d <= search)
        wt = found & zu & (d <= weit)
        tief = found & (sg < 0) & (d > VERBUND_TIEF_VOXEL * hmax) & ~std
        f_std = max(f_std, float(ar[std].sum()))
        f_weit = max(f_weit, float(ar[wt].sum()))
        f_tief = max(f_tief, float(ar[tief].sum()))
        if wt.any():
            gmax = max(gmax, float(d[wt].max()))
    out.update(flaeche=f_std, tief=f_tief)
    if f_tief > 0.5 * max(f_std, f_weit, 1e-30):
        out.update(art="durchdringung", abstand=gmax)
    elif f_std > 0.0:
        out["art"] = "passt"
    elif f_weit > 0.0:
        out.update(art="versatz", abstand=gmax, flaeche=f_weit)
    elif f_tief > 0.0:
        out["art"] = "durchdringung"
    return out


def kontaktergebnis_filtern(res, contacts, voxel_mesh=None, h=1.0):
    """KB1 (N27): Kontaktergebnis eines Ergebnis-Dicts auf die NOCH DEFINIERTEN Kontakte beschränken (nach dem Löschen eines
    Kontakts zeigte das – veraltete – Ergebnis dessen Kontaktdruck weiter, Prüfbaugruppe Variante 2: 15 700 MPa an einem
    gelöschten Kontakt). Punkte gelöschter Bauteilpaare fallen weg; die Knotenfelder (Voxelansicht) werden an Knoten ohne
    verbleibenden Kontaktpunkt desselben Bauteils (≤ 1,5 Voxel) auf 0 gesetzt. Ändert res an Ort und Stelle.
    Rückgabe: Zahl der entfernten Kontaktpunkte."""
    k = (res or {}).get("contact") if isinstance(res, dict) else None
    if not isinstance(k, dict) or "slave_part" not in k or "master_part" not in k:
        return 0
    sp, mp = np.asarray(k["slave_part"], dtype=np.int64), np.asarray(k["master_part"], dtype=np.int64)
    paare = {frozenset((int(c.get("part_a", -1)), int(c.get("part_b", -1)))) for c in mechanische_kontakte(contacts)}
    behalten = np.array([frozenset((int(s), int(m))) in paare for s, m in zip(sp, mp)], dtype=bool)
    weg = int((~behalten).sum())
    if weg == 0:
        return 0
    n = len(sp)
    neu = {}
    for key_, v in k.items():
        a_ = np.asarray(v) if not np.isscalar(v) else v
        neu[key_] = a_[behalten] if hasattr(a_, "shape") and a_.shape[:1] == (n,) else v
    res["contact"] = neu
    nodal = [n_ for n_ in ("nodal_contact_pressure", "nodal_contact_pressure_raw", "nodal_contact_shear",
                           "nodal_contact_gap") if n_ in res]
    if nodal and voxel_mesh is not None:
        try:
            from scipy.spatial import cKDTree
            try:
                from src.geometry.voxelizer import node_parts
            except ImportError:
                from geometry.voxelizer import node_parts
            P = np.asarray(voxel_mesh.points, dtype=np.float64)
            npart = node_parts(voxel_mesh)
            h_ = float(np.max(np.asarray(h if h is not None else 1.0, dtype=np.float64)))
            pts = [(np.asarray(neu["slave_points"]), neu["slave_part"]), (np.asarray(neu["master_points"]), neu["master_part"])]
            for name in nodal:
                v = np.array(res[name], dtype=np.float64, copy=True)
                nz = np.flatnonzero(np.nan_to_num(v) != 0.0)
                if len(nz) == 0:
                    continue
                halten = np.zeros(len(nz), dtype=bool)
                for t in np.unique(npart[nz]):
                    sel = npart[nz] == t
                    q = np.vstack([X[np.asarray(pp) == t] for X, pp in pts]) if len(sp) else np.zeros((0, 3))
                    if len(q):
                        d, _ = cKDTree(q).query(P[nz[sel]], distance_upper_bound=1.5 * h_)
                        halten[np.flatnonzero(sel)] = np.isfinite(d)
                v[nz[~halten]] = 0.0
                res[name] = v
        except Exception as e:                                           # noqa: BLE001 – Anzeige-Bereinigung
            print(f"Kontakt-Knotenfelder nicht bereinigt: {e}")
    return weg


def kontakt_texte(defs, contacts):
    """KB1: Meldungen zu den Kontaktdefinitionen nach dem Aufbau der Kontaktgeometrie (ContactModel.defs) –
    Liste (Stufe, Titel, Text). Namen der Bauteile aus contact["_namen"] (kontakte_mit_flaechen), sonst Nummern."""
    out = []
    for d in defs or []:
        ci = int(d.get("index", -1))
        c = contacts[ci] if 0 <= ci < len(contacts or []) else {}
        a, b = int(c.get("part_a", d.get("slave", 0))), int(c.get("part_b", d.get("master", 0)))
        nm = c.get("_namen") or [f"Bauteil {a + 1}", f"Bauteil {b + 1}"]
        wer = f"Kontakt {ci + 1} ({nm[0]} ↔ {nm[1]}, {TYPE_LABELS.get(d.get('type'), d.get('type'))})"
        if int(d.get("n_points", 0)) == 0:
            # KT3 (N90): sagen, woher der Abstand kommt – fehlt der Wert im Kontakt, rechnet das Programm mit dem Standard
            # (0,5 % der Baugruppe); vorher stand im Dialog dann 0,100 mm und die Meldung nannte 0,114 mm
            such_ = float(d.get("search") or 0.0)
            herkunft = ("Suchabstand" if c.get("search") else
                        "Standard-Suchabstand (0,5 % der Baugruppengröße, im Kontakt kein eigener Wert)")
            out.append(("warnung", "Kontakt ohne Kontaktfläche",
                        f"{wer}: keine Kontaktfläche innerhalb {such_:.3g} mm ({herkunft}) gefunden – der Kontakt "
                        "hat keine Wirkung, die Bauteile sind dort nicht verbunden. Den Suchabstand im Kontakt größer als den "
                        "Abstand der Flächen zu Beginn einstellen, die Flächen prüfen (liegen sie aufeinander?) oder den "
                        "Kontakt löschen."))
            continue
        if d.get("verbund_eingesteckt"):
            out.append(("hinweis", "Bauteile durchdringen sich (Verbund)",
                        f"{wer}: Die Bauteile stecken ineinander ({d['verbund_eingesteckt']:.0f} mm² eingesteckte Fläche, "
                        "z. B. Stange ohne Bohrung). Der Verbund klebt die eingesteckten Flächen an Ort und Stelle fest; im "
                        "Überschneidungsgebiet ist doppelt Werkstoff. Fehlt eine Bohrung, die Geometrie anpassen."))
        if d.get("verbund_versatz") is not None and "verbund_versatz" in d:
            out.append(("hinweis", "Verbund mit Spalt oder Überdeckung",
                        f"{wer}: Die Flächen liegen nicht genau aufeinander (Abstand bis {d['verbund_versatz']:.3g} mm). Der "
                        "Verbund überbrückt den Abstand (Suchabstand erweitert)."))
        if d.get("verbund_luft"):
            a_luft, g_max, a_eng = d["verbund_luft"]
            out.append(("warnung", "Verbund auch über Luft gekoppelt",
                        f"{wer}: Die Bauteile liegen nur auf {a_eng:.0f} mm² aufeinander; daneben stoßen sie nur an einer Kante "
                        f"aneinander. Rapid verbindet dort zusätzlich {a_luft:.0f} mm² über Luft (Spalt bis {g_max:.2g} mm) – "
                        "das wirkt wie eine angeklebte Leiste, die Verformung der Baugruppe kann deutlich zu klein sein "
                        "(Beispiel: −20 % und mehr). Die Rapid-Verformung hier nur als Richtwert nehmen und mit Exact "
                        "gegenrechnen – Exact verbindet nur die aufliegenden Flächen."))
    return out


# ----------------------------------------------------------------------------------------------
# Erkennung für die GUI
# ----------------------------------------------------------------------------------------------
def detect_contact_pairs(part_meshes, search=None):
    """
    Bauteilpaare, deren Oberflächen sich bis auf `search` (mm) nähern.
    Rückgabe: Liste {part_a, part_b, gap (kleinster Abstand), area (ungefähre Kontaktfläche, mm²)}.
    """
    if search is None:
        search = default_search_distance(part_meshes)
    surfs = [_oriented_surface(m) for m in part_meshes]
    meshes = {}                                          # Warp-Netz je Bauteil, einmal gebaut
    out = []
    for i in range(len(surfs)):
        for j in range(i + 1, len(surfs)):
            bi = np.array(surfs[i].bounds).reshape(3, 2)
            bj = np.array(surfs[j].bounds).reshape(3, 2)
            if np.any(bi[:, 0] > bj[:, 1] + search) or np.any(bj[:, 0] > bi[:, 1] + search):
                continue
            si = _crop(surfs[i], surfs[j].bounds, search)
            if si is None:
                continue
            diag = float(np.linalg.norm(bi[:, 1] - bi[:, 0]))
            x, n, a = _sample_surface(si, max(search, diag / 300.0), max_triangles=400_000)
            cp, fn, sg, found = query_closest(_cached_warp_mesh(meshes, surfs, j), x, search * 1.5)
            if not found.any():
                continue
            d = np.linalg.norm(x - cp, axis=1) * np.where(sg < 0, -1.0, 1.0)
            near = found & (d <= search) & (np.einsum('ij,ij->i', n, fn) < FACING_COS)
            if near.any():
                out.append({"part_a": i, "part_b": j, "gap": float(d[near].min()), "area": float(a[near].sum())})
    return out


# ----------------------------------------------------------------------------------------------
# Kontaktmodell für den Solver
# ----------------------------------------------------------------------------------------------
_HEXA8 = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                   [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=np.float64)


def _shape8(loc):
    """Trilineare Ansatzfunktionen (HEXA8-Reihenfolge) an lokalen Koordinaten loc ∈ [0,1]³."""
    loc = np.asarray(loc, dtype=np.float64)
    return np.prod(np.where(_HEXA8[None, :, :] == 1, loc[:, None, :], 1.0 - loc[:, None, :]), axis=2)


def _tangents(n):
    a = np.where(np.abs(n[:, 0:1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    t1 = np.cross(n, a)
    t1 /= np.linalg.norm(t1, axis=1, keepdims=True)
    return t1, np.cross(n, t1)


def _node_groups(x, n, pdef, origin, h, lagen_def=None):
    """
    Kopplung je Knoten: jeder Integrationspunkt verteilt sich mit bilinearen Gewichten auf die 4 Knoten eines Gitters in
    seiner Kontaktebene (Ebene ⟂ zur Hauptachse der Normale, Gitter = Voxelknoten). Schlüssel: Kontaktdefinition,
    Hauptachse und Vorzeichen der Normale (gegenüberliegende Flächen einer dünnen Wand, Flächen an Kanten getrennt),
    2 Gitterindizes in der Ebene. In Normalenrichtung wird NICHT unterschieden – sonst entstünden je Ort zwei fast
    gleiche Zeilen (Knoten über und unter der Fläche) und die Kopplung wäre wieder überbestimmt.
    Rückgabe: Gruppe je Punkt und Ecke (P, 4), Gewichte (P, 4), Schlüssel je Gruppe (G, 4: Definition, Achse·2 +
    Vorzeichen, Gitterindex 1, Gitterindex 2).
    lagen_def: bool je Kontaktdefinition – Lagen in Normalenrichtung trennen (GW2, nur gleitende Kontakte; None = alle).
    """
    P = len(x)
    if P == 0:
        return np.zeros((0, 4), np.int64), np.zeros((0, 4)), np.zeros((0, 4), np.int64)
    f = (x - origin) / h
    ax = np.argmax(np.abs(n), axis=1)
    sg = (n[np.arange(P), ax] > 0).astype(np.int64)
    a1, a2 = (ax + 1) % 3, (ax + 2) % 3
    F1, F2 = f[np.arange(P), a1], f[np.arange(P), a2]
    i1, i2 = np.floor(F1).astype(np.int64), np.floor(F2).astype(np.int64)
    t1, t2 = F1 - i1, F2 - i2
    keys, W = [], []
    for d1, d2 in ((0, 0), (1, 0), (0, 1), (1, 1)):
        keys.append(np.stack([pdef, ax * 2 + sg, i1 + d1, i2 + d2], axis=1))
        W.append((t1 if d1 else 1.0 - t1) * (t2 if d2 else 1.0 - t2))
    K = np.concatenate(keys)
    # GW2: Lagen in Normalenrichtung trennen. Liegen in derselben Gittersäule mehrere gleich orientierte Flächen
    # übereinander (Gewindegänge im Abstand der Steigung, Grund und Spitze eines Zahns), wurden sie bisher zu EINEM
    # Kopplungspunkt gemittelt – der lag dann zwischen den Gängen im Material (Spindel Tr 16×4: Punkte aus z 43,4 / 47,4 /
    # 51,4 → z 46,1; 1 308 von 12 882 Kopplungspunkten auf der falschen Flanke, Rapid mit Zwischenschritten 9,6 statt
    # 11,8 kN). Eine Fläche liefert in ihrer Säule dicht liegende Höhen; eine Lücke > LAGEN_LUECKE Voxel trennt Lagen.
    hk = np.tile(f[np.arange(P), ax], 4)
    o = np.lexsort((hk, K[:, 3], K[:, 2], K[:, 1], K[:, 0]))
    Ks, hs = K[o], hk[o]
    neu = np.ones(len(o), dtype=bool)
    luecke = np.diff(hs) > LAGEN_LUECKE
    if lagen_def is not None:
        # GW2: nur bei gleitenden Kontakten (Gewinde); Verbund bleibt wie vorher gemittelt – getrennte Lagen machten den
        # Verbund-Zapfen mit 1,8 Voxel um 59 % weicher (test_rx1 B3: die Warnung „kleiner Zapfen“ ist dort gewollt)
        luecke &= np.asarray(lagen_def, dtype=bool)[Ks[1:, 0]]
    neu[1:] = np.any(Ks[1:] != Ks[:-1], axis=1) | luecke
    gid = np.cumsum(neu) - 1
    grp = np.empty(len(o), dtype=np.int64)
    grp[o] = gid
    uk = Ks[neu]
    grp = grp.reshape(4, P).T
    return grp, np.stack(W, axis=1), uk


def _drehung_aus_gradient(G):
    """Drehung R (n, 3, 3) aus dem Verschiebungsgradienten G[:, i, j] = ∂u_i/∂x_j: ω = ½ rot u, Rodrigues."""
    n = len(G)
    w_ = 0.5 * np.stack([G[:, 2, 1] - G[:, 1, 2], G[:, 0, 2] - G[:, 2, 0], G[:, 1, 0] - G[:, 0, 1]], axis=1)
    th = np.linalg.norm(w_, axis=1)
    k = w_ / np.maximum(th, 1e-300)[:, None]
    K = np.zeros((n, 3, 3))
    K[:, 0, 1], K[:, 0, 2], K[:, 1, 2] = -k[:, 2], k[:, 1], -k[:, 0]
    K[:, 1, 0], K[:, 2, 0], K[:, 2, 1] = k[:, 2], -k[:, 1], k[:, 0]
    s_, c_ = np.sin(th)[:, None, None], (1.0 - np.cos(th))[:, None, None]
    return np.eye(3)[None] + s_ * K + c_ * np.einsum('nij,njk->nik', K, K)


class ContactModel:
    """
    Kontaktzeilen aller Kontaktdefinitionen + Zustand der Augmented-Lagrange-Iteration.

    Integrationspunkte p (Anzeige/Ausgabe, öffentliche Felder xs, xm, n, area, pdef, normal_row ≥ 0 = mit Normalzeile):
    x_s (Slave, auf der CAD-Fläche), x_m (nächster Punkt der Masterseite), Normale n (außen am Master, zeigt zum
    Slave), Fläche a, Anfangsspalt g0 (> 0 offen, < 0 Überdeckung).
    Kopplungspunkte c (je Knoten der Kontaktfläche, Felder c_*): gewichtete Mittel der Integrationspunkte
    (_node_groups); Punkt p ↔ Kopplungspunkte über grp (P, 4) und gw (P, 4).
    Zeilen r (je Kopplungspunkt): Knoten (16), Gewichte w (48), Richtung, g0_r, Art (ROW_*), Steifigkeit k_r.
    """

    def __init__(self, contacts, part_meshes, voxel_mesh, cells_hexa, materials_E, h, close_gap=DEFAULT_CLOSE_GAP,
                 verbose=True, mapper=None, gleitweg=0.0, nur_kopplung=False):
        """gleitweg > 0 (KS3, großes Gleiten): größter Weg der Wegvorgaben an Kontaktbauteilen [mm]. Kontakte reibungsfrei/
        Reibung nehmen dann ALLE Punkte der Kontaktseite, die auf dem Weg in Kontakt kommen können (Zuschnitt um
        Suchabstand + Gleitweg), offen oder gepaart; neu_paaren() sucht die Gegenpunkte je Teilschritt neu.
        nur_kopplung (TR2, Paare „nur Wärme“): nur Integrations- und Kopplungspunkte (c_Ns, c_Nm, c_area, …), keine
        mechanischen Zeilen (n_rows = 0)."""
        try:
            from src.physics.field_mapping import VoxelFieldMapper
        except ImportError:
            from physics.field_mapping import VoxelFieldMapper
        import time
        t0 = time.time()
        self.h = np.asarray(h, dtype=np.float64)
        hmin = float(self.h.min())
        self.gleitweg = float(gleitweg or 0.0)
        self._gm = {}                                    # KS3: Gegenfläche je Kontaktdefinition mit großem Gleiten
        self.anfang_ueberschneidung = None               # KR2: {tiefe, ort, kontakt} der tiefsten Anfangsüberschneidung
        # Zellsuche: die des Solvers (Zwischenspeicher, gleiches Voxelnetz) oder neu; danach als self.mapper verfügbar
        mapper = self.mapper = mapper if mapper is not None else VoxelFieldMapper(voxel_mesh)
        surfs = _Oberflaechen(part_meshes)               # VB1: erst bei Bedarf (feines Bauteilnetz nur, wenn gebraucht)
        meshes = {}                                      # Warp-Netz je Bauteil, einmal gebaut
        P_xs, P_xm, P_n, P_a, P_g0, P_cid, P_es, P_em, P_Ns, P_Nm, P_ns, P_kt = ([] for _ in range(12))
        P_ks = []                                                     # KR3: Punkt an einer scharfen Kante
        self.defs = []
        for ci, c in enumerate(contacts):
            a, b = int(c["part_a"]), int(c["part_b"])
            if a == b or max(a, b) >= len(surfs):
                continue
            search = float(c.get("search") or default_search_distance(part_meshes))
            ctype = c.get("type", BONDED)
            # Kontakt-Option „großes Gleiten möglich“ (KS6): auch ohne Wegvorgabe, Weg unbekannt → feste Reserve
            gleit_option = bool(c.get("gleit_gross")) and ctype in (FRICTIONLESS, FRICTIONAL)
            gross = (self.gleitweg > 0.0 or gleit_option) and ctype in (FRICTIONLESS, FRICTIONAL)
            weg_c = max(self.gleitweg, GROSS_KRAFT_RESERVE * hmin if gleit_option else 0.0)
            # Von Hand gewählte Kontaktflächen (KS3, kontakte_mit_flaechen): Kontaktpunkte und Gegenpunkte nur dort
            netze = ({a: c["_netz_a"], b: c["_netz_b"]} if c.get("_netz_a") is not None and c.get("_netz_b") is not None
                     else None)
            # KB1 (N19): Verbund ohne Flächenwahl und ohne großes Gleiten – findet der Standard-Suchabstand nichts, zweiter
            # Versuch mit VERBUND_SUCH_VOXEL Voxeln (Flächen mit kleinem Versatz); eingesteckte Flächen (Durchdringung)
            # werden an Ort und Stelle verbunden (tief)
            verbund_frei = ctype == BONDED and not netze and not gross
            # KT2 (K3): Verbund auf gewählten Flächen – die Zweitsuche (kleiner Versatz) gilt auch dort, nur das Verbinden
            # eingesteckter Flächen (tief) bleibt der automatischen Suche vorbehalten
            verbund_zweit = ctype == BONDED and not gross
            such_liste = [search]
            if verbund_zweit and VERBUND_SUCH_VOXEL * float(self.h.max()) > search:
                such_liste.append(VERBUND_SUCH_VOXEL * float(self.h.max()))
            such_standard = search
            for search in such_liste:
                rand = search + (weg_c if gross else 0.0)              # Zuschnitt: alles, was auf dem Weg berühren kann
                # Kontaktseite (Slave) = Bauteil mit der kleineren Fläche in der Kontaktzone; bei fast gleicher Fläche die
                # stärker gekrümmte Seite (SLAVE_AREA_TIE, SLAVE_SPREAD_DEG)
                cand, spread, kanten_seg, kanten_scharf, tief_fl, spalt_max = {}, {}, {}, {}, {}, {}
                for s_, m_ in ((a, b), (b, a)):
                    quelle, ziel = (netze[s_], netze[m_]) if netze else (surfs[s_], surfs[m_])
                    tief_fl[s_], spalt_max[s_] = 0.0, 0.0
                    if gross:
                        q_ = quelle.triangulate()
                        kk_ = _konvexe_kanten(np.asarray(q_.points, dtype=np.float64),
                                              q_.faces.reshape(-1, 4)[:, 1:].astype(np.int64), hmin)
                        kanten_seg[s_], kanten_scharf[s_] = kk_[2], kk_[3]
                    sc = _crop(quelle, ziel.bounds, rand, refine=True)
                    if sc is None:
                        cand[s_], spread[s_] = None, 0.0
                        continue
                    x, n, ar = _sample_surface(sc, 0.5 * hmin)
                    if netze or gross:
                        # Gegenfläche als eigenes Netz (gewählte Flächen offen, sonst die geschlossene Bauteiloberfläche);
                        # bei großem Gleiten wird es je Teilschritt verformt (neu_paaren)
                        key_ = ("gegen", ci, m_)
                        if key_ not in meshes:
                            # GW2: großes Gleiten auf gewählten Flächen – geschlossene Bauteiloberfläche mit Maske der
                            # gewählten Flächen (offene Flächen: Vorzeichen am Rand falsch, Gewinde: 1,19 mm „Eindringung“)
                            voll_ = bool(netze) and gross and surfs[m_] is not None
                            meshes[key_] = _gegenflaeche(surfs[m_] if voll_ else ziel, geschlossen=(not netze) or voll_,
                                                         radius=1.5 * rand, such=search, h=hmin,
                                                         gewaehlt=ziel if voll_ else None)
                        cp, fn, gap, found, _ = _paare(meshes[key_], x, n)   # unverformt: Gegenpunkt = Referenzpunkt
                    else:
                        cp, fn, sg, found = query_closest(_cached_warp_mesh(meshes, surfs, m_), x, search * 1.5)
                        gap = np.linalg.norm(x - cp, axis=1) * np.where(sg < 0, -1.0, 1.0)
                    ok = found & (np.abs(gap) <= search) & (np.einsum('ij,ij->i', n, fn) < FACING_COS)
                    if gross:
                        keep = found                                 # auch offene Punkte (kommen auf dem Weg in Kontakt)
                        cand[s_] = (x[keep], cp[keep], fn[keep], ar[keep], gap[keep], m_, n[keep], ok[keep])
                        spread[s_] = _normal_spread_deg(n[ok], ar[ok])
                        continue
                    tief = np.zeros(len(x), dtype=bool)
                    if verbund_frei and (~ok).any():
                        # KB1: Punkte tief IM anderen Bauteil (Durchdringung) – Abstand zur Oberfläche ohne Grenze suchen
                        rest = np.where(~ok)[0]
                        cp2, _fn2, sg2, f2 = query_closest(_cached_warp_mesh(meshes, surfs, m_), x[rest], 1.0e6)
                        d2 = np.linalg.norm(x[rest] - cp2, axis=1)
                        tief[rest[f2 & (sg2 < 0) & (d2 > VERBUND_TIEF_VOXEL * hmin)]] = True
                    tief_fl[s_] = float(ar[tief].sum())
                    spalt_max[s_] = float(np.abs(gap[ok]).max()) if ok.any() else 0.0
                    sel_ = ok | tief
                    xm_ = np.where(tief[:, None], x, cp)            # eingesteckt: Gegenpunkt = derselbe Ort im anderen Teil
                    fn_ = np.where(tief[:, None], -n, fn)
                    gap_ = np.where(tief, 0.0, gap)
                    cand[s_] = (x[sel_], xm_[sel_], fn_[sel_], ar[sel_], gap_[sel_], m_)
                    spread[s_] = _normal_spread_deg(n[sel_], ar[sel_])
                if gross:
                    # Seitenwahl nach der Fläche der schon gepaarten Punkte (sonst aller Kandidaten)
                    areas = {k_: (v[3][v[7]].sum() if v is not None else 0.0) for k_, v in cand.items()}
                    if all(v_ == 0.0 for v_ in areas.values()):
                        areas = {k_: (v[3].sum() if v is not None else 0.0) for k_, v in cand.items()}
                else:
                    areas = {k_: (v[3].sum() if v is not None else 0.0) for k_, v in cand.items()}
                if any(v_ > 0.0 for v_ in areas.values()):
                    break
            slave = a if areas[a] <= areas[b] or areas[b] == 0 else b
            if (min(areas[a], areas[b]) > (1.0 - SLAVE_AREA_TIE) * max(areas[a], areas[b])
                    and abs(spread[a] - spread[b]) >= SLAVE_SPREAD_DEG):
                slave = a if spread[a] > spread[b] else b
            if verbund_frei and max(tief_fl[a], tief_fl[b]) > 0.5 * max(areas[a], areas[b]):
                # KB1: überwiegend eingesteckt (Stange im Block) – die eingesteckte Seite (größere tiefe Fläche) wird
                # Kontaktseite, sonst klebte nur die kleine Durchstoßfläche des Blocks an der Stange
                slave = a if tief_fl[a] >= tief_fl[b] else b
            if areas[slave] == 0:
                slave = b if slave == a else a
            if cand.get(slave) is None or len(cand[slave][0]) == 0:
                if verbose:
                    print(f"Kontakt {ci + 1} (Bauteil {a + 1}/{b + 1}): keine Kontaktfläche innerhalb {search:.3f} mm gefunden")
                self.defs.append({"index": ci, "type": ctype, "slave": a, "master": b, "n_points": 0, "area": 0.0,
                                  "search": search})
                continue
            verbund_info = {}
            if verbund_zweit and search > such_standard:
                verbund_info["verbund_versatz"] = float(spalt_max[slave])
                if verbose:
                    print(f"Kontakt {ci + 1} (Verbund, Bauteil {a + 1}/{b + 1}): keine Fläche innerhalb {such_standard:.3f} mm – "
                          f"Flächen liegen nicht genau aufeinander (Abstand bis {spalt_max[slave]:.3f} mm), Verbund mit "
                          f"Suchabstand {search:.3f} mm")
            if ctype == BONDED and not gross and not (verbund_zweit and search > such_standard):
                # RX1: Streifen über Luft neben aufliegender Fläche (Linienberührung) – nur melden, Kopplung unverändert
                g_ = np.abs(np.asarray(cand[slave][4], dtype=np.float64))
                a_ = np.asarray(cand[slave][3], dtype=np.float64)
                tol_ = VERBUND_LUFT_TOL_VOXEL * hmin
                luft_ = g_ > tol_
                a_luft, a_eng = float(a_[luft_].sum()), float(a_[~luft_].sum())
                if (a_eng > 0.0 and a_luft >= VERBUND_LUFT_ANTEIL * (a_luft + a_eng)
                        and a_luft >= 2.0 * hmin * hmin):
                    verbund_info["verbund_luft"] = (a_luft, float(g_[luft_].max()), a_eng)
                    if verbose:
                        print(f"Kontakt {ci + 1} (Verbund, Bauteil {a + 1}/{b + 1}): {a_luft:.0f} mm² über Luft (Spalt bis "
                              f"{g_[luft_].max():.3f} mm) neben {a_eng:.0f} mm² Auflage mitgekoppelt")
            if verbund_frei and tief_fl[slave] > 0.0:
                verbund_info["verbund_eingesteckt"] = float(tief_fl[slave])
                if verbose:
                    print(f"Kontakt {ci + 1} (Verbund, Bauteil {a + 1}/{b + 1}): Bauteile durchdringen sich – "
                          f"{tief_fl[slave]:.1f} mm² eingesteckte Fläche an Ort und Stelle verbunden")
            # Großes Gleiten, Kante auf Fläche: die Kontaktrichtung kommt von der jeweils EBENEN Seite (_paare, kantig) –
            # eine Richtung genügt, gleich welches Bauteil Kontaktseite ist (eine Gegenrichtung ist verworfen, Doku 33 „KS3“)
            for slave_ in (slave,):
                xs, xm, nm, ar, g0, master = cand[slave_][:6]
                nrm = nm / np.maximum(np.linalg.norm(nm, axis=1, keepdims=True), 1e-30)
                ns = cand[slave_][6] if gross else -nrm
                if gross:
                    # nicht gepaarte Kandidaten: offen (Spalt groß), Normale = −Außennormale der Kontaktseite (für die
                    # Gruppierung je Knoten); die Gegenpunkte bestimmt neu_paaren je Kopplungspunkt
                    gp = cand[slave_][7]
                    nrm = np.where(gp[:, None], nrm, -ns)
                    g0 = np.where(gp, g0, np.maximum(np.abs(g0), 10.0 * search))
                # Kontaktseite an dieser Stelle auf einer Kante/engen Rundung (≤ 1 Voxel entfernt): Richtung von der Gegenseite
                kt = (_abstand_segmente(xs, kanten_seg[slave_]) <= hmin) if gross else np.zeros(len(xs), dtype=bool)
                # KR3 (Runde 2): davon an einer SCHARFEN Kante (nicht an einer engen Rundung)
                ks = ((_abstand_segmente(xs, kanten_scharf[slave_]) <= hmin) if gross
                      else np.zeros(len(xs), dtype=bool))
                if ctype in (FRICTIONLESS, FRICTIONAL):
                    cg = float(c.get("close_gap", close_gap))
                    g0 = _spalt_schliessen(g0, cg, str(ci + 1))
                # Voxel (Element) beider Seiten und Ansatzfunktionen
                cs, ls, _ = mapper.locate(xs, slave_)
                cm, lm, _ = mapper.locate(xm, master)
                ok = (cs >= 0) & (cm >= 0)
                xs, xm, nrm, ar, g0, cs, ls, cm, lm = xs[ok], xm[ok], nrm[ok], ar[ok], g0[ok], cs[ok], ls[ok], cm[ok], lm[ok]
                P_ns.append(ns[ok])
                P_kt.append(kt[ok])
                P_ks.append(ks[ok])
                if gross:
                    self._gm[len(self.defs)] = dict(meshes[("gegen", ci, master)], master=master,
                                                    close_gap=float(c.get("close_gap", close_gap)))
                P_xs.append(xs); P_xm.append(xm); P_n.append(nrm); P_a.append(ar); P_g0.append(g0)
                P_cid.append(np.full(len(xs), len(self.defs)))
                P_es.append(mapper.cell_ids[cs]); P_em.append(mapper.cell_ids[cm])
                P_Ns.append(_shape8(ls)); P_Nm.append(_shape8(lm))
                self.defs.append({"index": ci, "type": ctype, "mu": float(c.get("mu", 0.2) or 0.0), "slave": slave_,
                                  "master": master, "n_points": len(xs), "area": float(ar.sum()), "search": search,
                                  "area_master": float(areas[master]), "gross": gross, "flaechen": bool(netze),
                                  "E": float(min(materials_E[slave_], materials_E[master])), **verbund_info})
        if P_xs:
            self.xs, self.xm, self.n = np.vstack(P_xs), np.vstack(P_xm), np.vstack(P_n)
            self.area, self.g0p = np.concatenate(P_a), np.concatenate(P_g0)
            self.pdef = np.concatenate(P_cid).astype(np.int64)
            es, em = np.concatenate(P_es), np.concatenate(P_em)
            Ns, Nm = np.vstack(P_Ns), np.vstack(P_Nm)
            self.ns = np.vstack(P_ns)                    # Außennormale der Kontaktseite je Punkt (großes Gleiten)
            self.kt = np.concatenate(P_kt).astype(np.float64)    # Punkt an einer Kante/Rundung der Kontaktseite
            self.ks = np.concatenate(P_ks).astype(np.float64)    # KR3: davon an einer scharfen Kante
        else:
            self.ns = np.zeros((0, 3))
            self.kt = np.zeros(0)
            self.ks = np.zeros(0)
            self.xs = self.xm = self.n = np.zeros((0, 3))
            self.area = self.g0p = np.zeros(0)
            self.pdef = np.zeros(0, dtype=np.int64)
            es = em = np.zeros(0, dtype=np.int64)
            Ns = Nm = np.zeros((0, 8))
        self.n_points = len(self.xs)
        self.elem_s, self.elem_m = es, em
        self.Ns, self.Nm = Ns, Nm

        # ---- Kopplungspunkte je Knoten (Mortar-artig, siehe _node_groups)
        lagen_ = [d["type"] in (FRICTIONLESS, FRICTIONAL) for d in self.defs]
        self.grp, self.gw, gkey = _node_groups(self.xs, self.n, self.pdef, mapper.origin, mapper.h, lagen_def=lagen_)
        G = len(gkey)
        if G:
            wa = (self.gw * self.area[:, None]).ravel()
            gi = self.grp.ravel()
            pi = np.repeat(np.arange(self.n_points), 4)
            A = np.bincount(gi, weights=wa, minlength=G)

            def avg(v):
                return np.stack([np.bincount(gi, weights=wa * v[pi, d], minlength=G) for d in range(v.shape[1])],
                                axis=1) / np.maximum(A, 1e-300)[:, None]
            cxs, cxm = avg(self.xs), avg(self.xm)
            cn = avg(self.n)
            cn /= np.maximum(np.linalg.norm(cn, axis=1, keepdims=True), 1e-30)
            c_ns = avg(self.ns)
            c_ns /= np.maximum(np.linalg.norm(c_ns, axis=1, keepdims=True), 1e-30)
            c_kt = avg(self.kt[:, None])[:, 0] > 0.0
            c_ks = avg(self.ks[:, None])[:, 0] > 0.0                  # KR3: scharfe Kante
            cg0 = np.bincount(gi, weights=wa * self.g0p[pi], minlength=G) / np.maximum(A, 1e-300)
            cdef = gkey[:, 0].copy()
            # Kopplungspunkt in der Ebene GENAU auf den Gitterknoten legen (Höhe in Normalenrichtung = gewichtetes
            # Mittel, Masterpunkt um denselben Betrag verschoben): die Zeile wirkt dann nur auf die Knotensäule
            # (konzentrierte, Dual-Mortar-artige Kopplung). Im Mittel der Punkte läge der Punkt eines Randknotens
            # 0,375 Voxel innen – die Zeile gäbe nur 62,5 % ihrer Kraft an den Randknoten, Randdruck +66 %, Ecken
            # +138 % (K3, erster Versuch).
            axc = gkey[:, 1] // 2
            node = cxs.copy()
            for k_, col in ((1, 2), (2, 3)):
                a_ = (axc + k_) % 3
                node[np.arange(G), a_] = mapper.origin[a_] + gkey[:, col] * mapper.h[a_]
            shift = node - cxs
            cxs, cxm = node, cxm + shift
            # Knoten, die nur ein Eckchen eines Punktes erhalten (Gewicht ≈ 0), tragen nichts – weglassen
            keep = A > 1e-6 * float(A.max())
            if not keep.all():
                newid = np.cumsum(keep) - 1
                self.gw = np.where(keep[self.grp], self.gw, 0.0)
                self.grp = np.where(keep[self.grp], newid[self.grp], 0)
                cxs, cxm, cn, cg0, cdef, A = cxs[keep], cxm[keep], cn[keep], cg0[keep], cdef[keep], A[keep]
                c_ns, shift, c_kt, c_ks = c_ns[keep], shift[keep], c_kt[keep], c_ks[keep]
                G = int(keep.sum())
            # GW2: großes Gleiten sucht den Gegenpunkt direkt vom Kopplungspunkt aus (cxs − shift = gewichtetes Mittel
            # seiner Integrationspunkte). An dünnen Formen (Zahnspitze eines Gewindes, ≈ 5 Voxel breit) liegt dieses Mittel
            # NEBEN der eigenen Oberfläche – Spindel Tr 16×4: 123 Punkte der Mutter lagen laut CAD in der Spindel, „1,19 mm
            # eingedrungen“, Kräfte 40–48 kN statt 11,8 kN. Deshalb hier auf die eigene (geschlossene) Oberfläche legen.
            for d_ in list(self._gm):
                sel_ = np.where(cdef == d_)[0]
                if not len(sel_):
                    continue
                q_ = cxs[sel_] - shift[sel_]
                cp_, _fn, _sg, okp_ = query_closest(_warp_mesh(surfs[self.defs[d_]["slave"]]), q_,
                                                    1.5 * float(np.max(mapper.h)))
                # nur in der Nähe (≤ 1,5 Voxel) und auf eine gleich ausgerichtete Fläche (n_Fläche·n_s > 0,5) – an dünnen Formen
                # sonst auf die Rückseite (Prüfung 20.11.); seit der Lagentrennung liegen die Punkte ohnehin ≤ 0,002 mm daneben
                fe_ = _fn / np.maximum(np.linalg.norm(_fn, axis=1, keepdims=True), 1e-30)
                okp_ = okp_ & (np.einsum('ij,ij->i', fe_, c_ns[sel_]) > 0.5)
                shift[sel_[okp_]] = cxs[sel_[okp_]] - cp_[okp_]
            sl_part = np.array([d["slave"] for d in self.defs], dtype=np.int64)[cdef]
            ms_part = np.array([d["master"] for d in self.defs], dtype=np.int64)[cdef]
            ccs, cls_, _ = mapper.locate(cxs, sl_part)
            ccm, clm, _ = mapper.locate(cxm, ms_part)
            c_es = np.where(ccs >= 0, mapper.cell_ids[np.maximum(ccs, 0)], -1)
            c_em = np.where(ccm >= 0, mapper.cell_ids[np.maximum(ccm, 0)], -1)
            bad_s, bad_m = ccs < 0, ccm < 0
            if bad_s.any() or bad_m.any():
                # Knoten außerhalb des Suchbereichs von locate (grobe Voxel, kleine Bauteile – z.B. Bolzen mit 1,8 mm
                # Voxeln): Voxel des Integrationspunkts mit dem größten Gewicht für diesen Knoten, lokale Koordinaten
                # des Knotens auf [0, 1] begrenzt (nächster Punkt dieses Voxels)
                flat_g, flat_w = self.grp.ravel(), self.gw.ravel()
                order = np.lexsort((-flat_w, flat_g))
                first = np.ones(len(order), dtype=bool)
                first[1:] = flat_g[order][1:] != flat_g[order][:-1]
                rep = np.zeros(G, dtype=np.int64)
                rep[flat_g[order][first]] = order[first] // 4
                vpts = np.asarray(voxel_mesh.points, dtype=np.float64)
                hx = np.asarray(cells_hexa, dtype=np.int64)
                for bad, x_, el, loc in ((bad_s, cxs, es, cls_), (bad_m, cxm, em, clm)):
                    if bad.any():
                        e_ = el[rep[bad]]
                        loc[bad] = np.clip((x_[bad] - vpts[hx[e_, 0]]) / mapper.h, 0.0, 1.0)
                c_es[bad_s], c_em[bad_m] = es[rep[bad_s]], em[rep[bad_m]]
                if verbose:
                    print(f"Kontakt-Kopplung: {int(bad_s.sum() + bad_m.sum())} Kopplungspunkte außerhalb – "
                          f"Voxel des stärksten Integrationspunkts")
            c_Ns, c_Nm = _shape8(cls_), _shape8(clm)
            c_gepaart = np.ones(G, dtype=bool)
            self.anfang_ueberschneidung = None
            for d_, gm in self._gm.items():
                # Großes Gleiten (KS3): Gegenpunkt je KOPPLUNGSpunkt direkt suchen (nicht gemittelt aus den
                # Integrationspunkten – deren Partner liegen bei offenen Punkten beliebig weit auseinander)
                sel = np.where(cdef == d_)[0]
                if not len(sel):
                    continue
                Xm, nn, gap, gef, gep = _paare(gm, cxs[sel] - shift[sel], c_ns[sel], kantig=c_kt[sel], scharf=c_ks[sel])
                pen_ = np.where(gef & (gap < 0.0), -gap, 0.0)
                if len(pen_) and float(pen_.max()) > 0.0:
                    # KR2 (N4c): tiefste Anfangsüberschneidung je Kontakt mit großem Gleiten (Meldung im Löser)
                    j_ = int(np.argmax(pen_))
                    if self.anfang_ueberschneidung is None or pen_[j_] > self.anfang_ueberschneidung["tiefe"]:
                        self.anfang_ueberschneidung = {"tiefe": float(pen_[j_]), "ort": [float(x) for x in cxs[sel][j_]],
                                                       "kontakt": int(self.defs[d_]["index"])}
                gap = _spalt_schliessen(gap, gm["close_gap"])
                Xr, ccm2, clm2 = _gegenpunkt_lokal(mapper, Xm, shift[sel], gm["master"])
                ok2 = gef & (ccm2 >= 0)
                s2 = sel[ok2]
                cxm[s2], cn[s2] = Xr[ok2], nn[ok2]
                c_em[s2], c_Nm[s2] = mapper.cell_ids[ccm2[ok2]], _shape8(clm2[ok2])
                cg0[sel] = np.where(gep, gap, np.maximum(np.abs(gap), 10.0 * gm["such"]))
                c_gepaart[sel] = gep
        else:
            cxs = cxm = cn = c_ns = np.zeros((0, 3))
            c_kt = np.zeros(0, dtype=bool)
            c_ks = np.zeros(0, dtype=bool)
            A = cg0 = np.zeros(0)
            cdef = c_es = c_em = np.zeros(0, dtype=np.int64)
            c_Ns = c_Nm = np.zeros((0, 8))
            c_gepaart = np.zeros(0, dtype=bool)
            shift = np.zeros((0, 3))
        self.c_xs, self.c_xm, self.c_n, self.c_area, self.c_g0, self.c_pdef = cxs, cxm, cn, A, cg0, cdef
        self.c_ns, self.c_es, self.c_em, self.c_gepaart = c_ns, c_es, c_em, c_gepaart
        # Versatz Knoten − Flächenpunkt je Kopplungspunkt (in der Ebene auf den Gitterknoten gelegt): bei schräg im Gitter
        # liegender Fläche bis ≈ 0,5·h·tan(Neigung) neben der Fläche – Abstände misst neu_paaren vom Flächenpunkt aus
        self.c_versatz = shift
        self.c_kantig = c_kt
        self.c_scharf = c_ks                                          # KR3: Kopplungspunkt an einer scharfen Kante
        self.c_Ns, self.c_Nm = c_Ns, c_Nm
        self.n_coupling = G
        if verbose and self.n_points:
            print(f"Kontakt-Kopplung je Knoten: {self.n_points} Integrationspunkte -> {G} Kopplungspunkte")
        if nur_kopplung:
            # TR2: Paare „nur Wärme“ – nur die Kopplungspunkte (Wärmeübergang in physics/waerme.py), keine mechanischen
            # Zeilen, kein Zustand der Kontaktiteration
            self.n_rows = 0
            if verbose:
                print(f"Wärmekopplung „nur Wärme“: {G} Kopplungspunkte in {time.time() - t0:.2f}s")
            return

        # ---- Zeilen (je Kopplungspunkt)
        P = G
        t1, t2 = _tangents(cn) if P else (np.zeros((0, 3)), np.zeros((0, 3)))
        code = {BONDED: 0, NO_SEPARATION: 1, FRICTIONLESS: 2, FRICTIONAL: 3}
        ptype = np.array([code.get(d["type"], 0) for d in self.defs], dtype=np.int64)[cdef] if P else np.zeros(0, np.int64)
        counts = np.array([3, 1, 1, 3], dtype=np.int64)[ptype]
        start = np.zeros(P + 1, dtype=np.int64)
        np.cumsum(counts, out=start[1:])
        r = int(start[-1])
        rp = np.repeat(np.arange(P), counts)
        j = np.arange(r) - start[:-1][rp]                     # Zeile innerhalb des Punktes
        ty = ptype[rp]
        ex = np.eye(3)
        dirs = np.where((ty == 0)[:, None], ex[np.minimum(j, 2)], cn[rp])
        dirs = np.where(((ty == 3) & (j == 1))[:, None], t1[rp], dirs)
        dirs = np.where(((ty == 3) & (j == 2))[:, None], t2[rp], dirs)
        kind = np.full(r, ROW_EQUAL, dtype=np.int64)
        kind[(ty == 2) | ((ty == 3) & (j == 0))] = ROW_NORMAL
        kind[(ty == 3) & (j > 0)] = ROW_TANGENT
        self.c_normal_row = np.where(ptype > 0, start[:-1], -1)
        self.tan_rows = np.full((P, 2), -1, dtype=np.int64)
        fr = ptype == 3
        self.tan_rows[fr, 0] = start[:-1][fr] + 1
        self.tan_rows[fr, 1] = start[:-1][fr] + 2
        # Integrationspunkt → Kopplungspunkt mit dem größten Gewicht (Status, Druck je Knoten)
        self.dom = self.grp[np.arange(self.n_points), np.argmax(self.gw, axis=1)] if self.n_points \
            else np.zeros(0, np.int64)
        self.normal_row = self.c_normal_row[self.dom] if self.n_points else np.zeros(0, np.int64)
        self.n_rows = r
        self.row_point = rp
        self.row_dir = dirs.reshape(-1, 3)
        self.kind = kind
        self.g0 = np.where(kind == ROW_NORMAL, cg0[rp], 0.0) if r else np.zeros(0)
        cells_hexa = self._cells_hexa = np.asarray(cells_hexa, dtype=np.int64)
        self.nodes = np.concatenate([cells_hexa[c_es[rp]], cells_hexa[c_em[rp]]], axis=1) if r else np.zeros((0, 16), np.int64)
        self.elems = np.stack([c_es[rp], c_em[rp]], axis=1) if r else np.zeros((0, 2), np.int64)
        w = np.zeros((r, 16, 3))
        if r:
            w[:, :8, :] = c_Ns[rp][:, :, None] * self.row_dir[:, None, :]
            w[:, 8:, :] = -c_Nm[rp][:, :, None] * self.row_dir[:, None, :]
        self.w = w
        E_row = np.array([self.defs[i]["E"] for i in cdef[rp]]) if r else np.zeros(0)
        # Normalzeilen bei Reibung weicher: steif + Reibung (Kippmoment aus der Reibkraft) schaukelt sich auf
        fric_pt = self.tan_rows[rp, 0] >= 0 if r else np.zeros(0, bool)
        alpha = np.select([self.kind == ROW_EQUAL, self.kind == ROW_TANGENT, fric_pt],
                          [PENALTY_ALPHA_EQ, PENALTY_ALPHA_T, PENALTY_ALPHA_FRIC_N], PENALTY_ALPHA) if r else np.zeros(0)
        self.k = alpha * E_row * A[rp] / hmin if r else np.zeros(0)
        self.mu = np.array([self.defs[i].get("mu", 0.0) for i in cdef[rp]]) if r else np.zeros(0)

        self.nonlinear = bool(np.any((self.kind == ROW_NORMAL) | (self.kind == ROW_TANGENT)))
        # Normalzeilen der Kontakte mit großem Gleiten: weicher Kontakt (WEICH_BREITE)
        self.weich = ((self.kind == ROW_NORMAL) & np.isin(cdef[rp], np.fromiter(self._gm.keys(), dtype=np.int64))
                      if (r and self._gm) else np.zeros(r, dtype=bool))
        self.delta = WEICH_BREITE * hmin
        if r and self._gm:
            # GW2: am Anfang schon berührende Punkte (Spalt ≤ 0 nach dem Schließspalt) mit HARTEM Gesetz wie ohne großes
            # Gleiten. Das weiche Gesetz trägt schon bei Spalt 0 die Kraft k·δ·ln 2 (wirkt wie ≈ 0,7·δ Übermaß): an der
            # Spindel (Flanke und Mutter–Block berühren von Anfang an, steifer geschlossener Kraftfluss) 11,5 kN schon bei
            # 10 % der Drehung, 65 kN im ersten Teilschritt statt ≈ 1,2 kN. Punkte, die erst beim Gleiten in Kontakt
            # kommen, bleiben weich (kein Flackern, Schnapphaken unverändert: dort berührt am Anfang nichts).
            # (GW2 geprüft und verworfen: auch fast berührende Punkte (Anfangsspalt < δ) hart – brachte an der Spindel nichts,
            # test_kr2 Teil B (Haken steckt am Anfang im Block) lief dann auseinander statt mit Meldung abzubrechen)
            self.weich &= ~(self.g0 <= 0.0)
        # GW2: Übergangsbreite je Zeile. Das weiche Gesetz „berührt“ schon im Abstand ≈ δ·ln(k·δ/F) ≈ 9·δ (Spindel: 0,12 mm) –
        # gegenüberliegende Flächen mit kleinem Anfangsspiel (Gewindeflanke 0,1 mm) wurden so zusammengedrückt (Mutter
        # zwischen beiden Flanken eingeklemmt, 13 + 13 kN, −30 %). Für Zeilen mit 0 < Anfangsspalt < SPIEL_TEILER·δ gilt
        # δ_Zeile = Anfangsspalt/SPIEL_TEILER (Wirkabstand ≈ halbes Spiel und weniger); weit entfernte Flächen (Schnapphaken)
        # behalten δ. Überall kleineres δ (0,005 Voxel) verlor am Schnapphaken das Einrasten (test_kr3 20,6 N statt 0).
        self.delta_r = np.full(r, self.delta) if r else np.zeros(0)
        if r:
            eng_ = self.weich & (self.g0 > 0.0) & (self.g0 < SPIEL_TEILER * self.delta)
            self.delta_r[eng_] = np.maximum(self.g0[eng_] / SPIEL_TEILER, 0.01 * self.delta)
        self._weich0 = self.weich.copy()                 # GW2: neu_paaren macht fast berührende Zeilen hart; reset() stellt her
        self._delta_r0 = self.delta_r.copy()
        self.weich_t = ((self.kind == ROW_TANGENT) & np.isin(cdef[rp], np.fromiter(self._gm.keys(), dtype=np.int64))
                        if (r and self._gm) else np.zeros(r, dtype=bool))
        self.eps_t = GLEIT_BREITE * hmin
        # Geometrie bis hier; Reibung dreht später row_dir/w der gleitenden Punkte – Anfangsrichtungen für reset()
        self._row_dir0, self._w0 = self.row_dir.copy(), self.w.copy()
        # Großes Gleiten: neu_paaren ändert auch Gegenseite, Normalen und Spalt – Anfangsgeometrie für reset()
        self._geo0 = None if not self._gm else {
            "nodes": self.nodes.copy(), "elems": self.elems.copy(), "c_xm": self.c_xm.copy(), "c_n": self.c_n.copy(),
            "c_em": self.c_em.copy(), "c_Nm": self.c_Nm.copy(), "c_gepaart": self.c_gepaart.copy(), "g0": self.g0.copy()}
        if r:
            self.nodes_gpu = wp.array(self.nodes.astype(np.int32), dtype=wp.int32)
        self.reset()
        self.setup_time = time.time() - t0
        if verbose:
            for d in self.defs:
                print(f"Kontakt {d['index'] + 1} ({TYPE_LABELS.get(d['type'], d['type'])}): Bauteil {d['slave'] + 1} -> "
                      f"{d['master'] + 1}, {d['n_points']} Punkte, Fläche {d['area']:.2f} mm²"
                      + (f" (Gegenseite {d['area_master']:.3f} mm²)" if "area_master" in d else ""))
            print(f"Kontakt-Geometrie: {self.n_points} Punkte, {self.n_coupling} Kopplungspunkte, {self.n_rows} Zeilen "
                  f"in {self.setup_time:.2f}s")

    # ------------------------------------------------------------------------------------------
    def reset(self):
        """
        Zustand der Augmented-Lagrange-Iteration auf den Anfang (ab v4.2.29, Paket Z6): Kräfte 0, Status aus dem
        Anfangsspalt, Haften, Zeilenrichtungen wie nach dem Aufbau. Die Geometrie (Punkte, Kopplung, Zeilen, Gewichte,
        Steifigkeiten) hängt nur von Netz, Bauteilnetzen, Kontaktdefinitionen und Werkstoffen ab und bleibt im
        Zwischenspeicher des Solvers über Rechnungen und Lastfälle erhalten; jede Rechnung beginnt mit reset() und
        damit im selben Zustand wie mit einem neu gebauten Modell.
        """
        r = self.n_rows
        if self._geo0 is not None:                      # großes Gleiten: Gegenpunkte wie nach dem Aufbau
            for n_, v_ in self._geo0.items():
                setattr(self, n_, v_.copy())
            if r:
                self.nodes_gpu = wp.array(self.nodes.astype(np.int32), dtype=wp.int32)
        if getattr(self, "_weich0", None) is not None:
            self.weich = self._weich0.copy()
        if getattr(self, "_delta_r0", None) is not None:   # GW2: δ je Zeile wie nach dem Aufbau (sonst rechnete eine zweite
            self.delta_r = self._delta_r0.copy()            # Rechnung mit den δ der ersten – Prüfung 20.11.)
        self.row_dir = self._row_dir0.copy()
        self.w = self._w0.copy()
        self.lam = np.zeros(r)
        self.w_korr = None                            # GW2: Drehkorrektur der Kontaktkraft (neu_paaren)
        self._fn_delta = None                         # GW2: letzte Änderung der Normalkraft je Zeile (Reibdämpfung)
        self._gleit_zuerst = False                    # GW2: Rückfall „Gleiten zuerst“ (gleiten_zuerst) in dieser Rechnung genutzt
        self.weich_c = np.zeros(r)                    # GW2: Verschiebung des weichen Gesetzes je Zeile (in δ)
        self.active = np.zeros(r, dtype=bool)
        self.slip = np.zeros(r, dtype=bool)
        self.s = np.zeros(r)
        self.iteration = 0
        self.kfac = np.ones(r)            # Steifigkeitsfaktor je Zeile (Gleiten: konsistente Tangente, siehe update)
        self.dirs_changed = False         # Tangentialrichtungen gedreht → Gewichte/Multigrid neu aufbauen
        # Reibungsgeschichte (Lastschritte, L2a, Doku 48 § 3.4): bleibender Schlupf S_p je Kopplungspunkt (3D, in der
        # Tangentialebene), wirkt über den Anfangsspalt der Tangentialzeilen g0 = −S_p·Richtung; fortgeschrieben nur am
        # Schrittende (schritt_abschliessen). Anfang 0 → tangential g0 = 0 wie ohne Schritte.
        self.S_p = np.zeros((self.n_coupling, 3))
        self.g0 = np.where(self.kind == ROW_NORMAL, self.g0, 0.0) if r else self.g0
        self._sp_aktiv = False
        self._init_state()
        if r:
            self.w_gpu = wp.array(self.w.reshape(r, 48), dtype=wp.float64)

    def _reib_fn(self, fn_neu, fn_alt, rn):
        """GW2: Normalkraft für die Reibgrenze μ·F_n je Punkt. Pendelt F_n einer Zeile (Änderung wechselt das Vorzeichen), wird
        die Grenze gedämpft nachgeführt: F_n,alt + ω·(F_n,neu − F_n,alt), ω = REIB_DAEMPFUNG. Hintergrund: die Reibkraft wirkt in
        der nächsten Lösung als feste Last; bei selbsthemmendem Kontakt (Gewinde, μ′/tan φ = 1,14) verstärkt sich der Fehler je
        Runde um den Faktor ≈ −1,14 (Rapid Spindel μ 0,1: Drehung −0,0116 → +0,054 → −6,65 → … rad). Monoton konvergierende
        Zeilen bleiben ungedämpft (kein Umweg für einfache Fälle)."""
        fn_neu = np.asarray(fn_neu, dtype=np.float64)
        if getattr(self, "_fn_delta", None) is None or len(self._fn_delta) != self.n_rows:
            self._fn_delta = np.zeros(self.n_rows)
        d_neu = fn_neu - fn_alt
        pendel = d_neu * self._fn_delta[rn] < 0.0
        fn = np.where(pendel, fn_alt + REIB_DAEMPFUNG * d_neu, fn_neu)
        self._fn_delta[rn] = np.where(pendel, REIB_DAEMPFUNG * d_neu, d_neu)
        return fn

    def _weich_gesetz(self, g, rows):
        """Weicher Kontakt (WEICH_BREITE): Kraft F(g), Tangente kfac = −F'(g)/k, aktiv (g < δ) für die Zeilen rows."""
        d_ = self.delta_r[rows] if getattr(self, "delta_r", None) is not None else self.delta
        z = -np.asarray(g, dtype=np.float64) / d_
        c_ = getattr(self, "weich_c", None)
        if c_ is not None and len(c_) == self.n_rows:   # GW2: verschobenes Gesetz (neu gepaarte, fast berührende Zeilen)
            z = z - c_[rows]
        F = self.k[rows] * d_ * np.logaddexp(0.0, z)
        kf = 0.5 * (1.0 + np.tanh(0.5 * z))                                 # Sigmoid, überlaufsicher
        return F, kf, z > -30.0

    def _weich_setzen(self, g, rows):
        """Weicher Kontakt für die Zeilen rows bei Spalt g: λ = F(g), kfac, aktiv."""
        self.lam[rows], self.kfac[rows], self.active[rows] = self._weich_gesetz(g, rows)

    def _init_state(self):
        """Startzustand: Gleichheit aktiv; Normalzeilen mit Berührung/Überdeckung (g0 ≤ 0) geschlossen; Haften."""
        self.active[:] = False
        self.active[self.kind == ROW_EQUAL] = True
        self.active[(self.kind == ROW_NORMAL) & (self.g0 <= 0.0)] = True
        if np.any(self.weich):
            wr = np.where(self.weich)[0]
            self._weich_setzen(self.g0[wr], wr)
        tan = self.kind == ROW_TANGENT
        if tan.any():
            nr = self.c_normal_row[self.row_point[tan]]
            self.active[tan] = self.active[nr]
            # GW2 (verworfen 21.11.): „Gleiten zuerst“ (geschlossene Reibzeilen gleitend ohne Kraft starten) – Bauteile, die nur
            # über Haftreibung gehalten werden, rutschten in der ersten, reibungsfreien Lösung weg (K6 Normalkraft 312 statt
            # 10 000 N, LS8G +70 %, test_contact „Reibung Haften“ 190 statt 2 000 N). Die Spindel braucht es nicht (Doku 33 Teil 14).
            # Rückfall siehe gleiten_zuerst() (nur nach einem auseinanderlaufenden ersten Teilschritt)

    def hat_reibung(self):
        """True, wenn es Reibzeilen gibt (Coulomb-Kontakt)."""
        return bool(self.n_rows and np.any(self.kind == ROW_TANGENT))

    def gleiten_zuerst(self):
        """GW2: Rückfall für den ersten Teilschritt mit Reibung, wenn er mit Haften als Start auseinanderläuft: geschlossene
        Reibzeilen gleitend ohne Kraft und mit Restfeder (reibungsfreier Prädiktor; Richtung und μ·F_n setzt update aus der
        ersten Lösung). Mit Haften und voller Penalty-Feder sperrte die erste Lösung das Gewinde (Spindel μ 0,1: M_z −218 Nm
        in Runde 1, Eindringung 10³ mm nach 6–15 Runden); als Standard ungeeignet, weil nur über Haftreibung gehaltene Teile
        im reibungsfreien Prädiktor wegrutschen (K6, Doku 33 GW2 Teil 14)."""
        tan = self.kind == ROW_TANGENT
        ti_ = np.where(tan & self.active)[0]
        self.slip[ti_] = True
        self.lam[ti_] = 0.0
        self.kfac[ti_] = SLIP_PROX
        return len(ti_)

    def k_effective(self):
        """Federsteifigkeit je Zeile im linearen Teilproblem (0 = offen). Gleitende Punkte: konsistente Tangente der
        Coulomb-Projektion (siehe update) – senkrecht zur Gleitrichtung k·μF_n/|F_trial|, in Gleitrichtung nur eine
        kleine Restfeder (sonst wäre ein nur über Reibung gehaltenes Bauteil dort frei → singulär)."""
        return np.where(self.active, self.k * self.kfac, 0.0)

    def rhs_coefficients(self):
        """
        Kraftbeiwert je Zeile: f_c = Σ coef_r c_r (Operator enthält zusätzlich k_r c_r c_rᵀ).
          aktiv (Normal/Gleichheit):  coef = λ − k g0           → Kraft λ − k g (Augmented Lagrange)
          Haften (tangential):        coef = 0                  → Kraft −k s (Penalty, elastischer Schlupf F/k ≈ 1e-5 mm)
          gleitend:                   coef = λ + k' s_alt       → Kraft λ − k' (s − s_alt) (Linearisierung um den
                                                                   letzten Zustand, k' = k · kfac), bei Konvergenz
                                                                   exakt λ = Coulomb-Kraft μ F_n
        Tangential bewusst Penalty statt Augmented Lagrange (übliche Standardwahl bei Reibung): die haftenden Punkte
        tragen in JEDER Iteration sofort die richtige Kraft – mit nachlaufendem λ wuchs die Gleitzone nur
        ringweise (> 60 Iterationen).
        """
        coef = np.zeros(self.n_rows)
        on = self.active & ~self.slip & (self.kind == ROW_NORMAL)        # Gleichheit/Haften: Penalty (coef 0)
        coef[on] = self.lam[on] - self.k[on] * self.g0[on]
        if self._sp_aktiv:
            # Haften mit Vorgeschichte (Lastschritte): Kraft −k (g0 + s) = −k (S − S_p) → coef = −k g0
            st = self.active & ~self.slip & (self.kind == ROW_TANGENT)
            coef[st] = -self.k[st] * self.g0[st]
        sl = self.active & self.slip
        coef[sl] = self.lam[sl] + self.k[sl] * self.kfac[sl] * self.s[sl]
        wa = self.active & self.weich                    # weicher Kontakt: λ(g_n) − k·kfac·(s − s_n)
        coef[wa] = self.lam[wa] + self.k[wa] * self.kfac[wa] * self.s[wa]
        wt = self.active & self.weich_t                  # weiche Reibung: λ(S_n) − k·kfac·(s − s_n) (Tangente)
        coef[wt] = self.lam[wt] + self.k[wt] * self.kfac[wt] * self.s[wt]
        return coef

    def update(self, s, tol_pen):
        """
        Augmented-Lagrange-Schritt nach einer linearen Lösung (s = c·u je Zeile).
        Rückgabe: dict mit Statusänderungen, Eindringung, Kraftänderung (Konvergenz prüft der Solver).
        """
        self.s = s
        g = self.g0 + s
        lam_old = self.lam.copy()
        act_old, slip_old = self.active.copy(), self.slip.copy()
        new_lam = self.lam.copy()
        new_act = self.active.copy()
        new_slip = np.zeros_like(self.slip)
        eq = self.kind == ROW_EQUAL
        new_lam[eq] = -self.k[eq] * g[eq]                     # Penalty: tatsächliche Kopplungskraft
        nr = self.kind == ROW_NORMAL
        trial = self.lam[nr] - self.k[nr] * g[nr]
        new_act[nr] = trial > 0.0
        new_lam[nr] = np.maximum(trial, 0.0)
        kfac_old = self.kfac.copy()
        if np.any(self.weich):                           # weicher Kontakt: Kraft und Tangente aus dem Gesetz
            wr = np.where(self.weich)[0]
            new_lam[wr], kf_w, new_act[wr] = self._weich_gesetz(g[wr], wr)
        new_kfac = np.ones(self.n_rows)
        if np.any(self.weich):
            new_kfac[wr] = np.maximum(kf_w, SLIP_PROX)
        self.dirs_changed = False
        gross_pt = self._gross_punkte()
        tan_pts = np.where((self.tan_rows[:, 0] >= 0) & ~gross_pt)[0]
        if len(tan_pts):
            r1, r2 = self.tan_rows[tan_pts, 0], self.tan_rows[tan_pts, 1]
            rn = self.c_normal_row[tan_pts]
            Fn = self._reib_fn(new_lam[rn], lam_old[rn], rn)
            # Gesamtschlupf (3D, tangential) und Prüfkraft bei angenommenem Haften: F = −k s (Penalty)
            S3 = g[r1][:, None] * self.row_dir[r1] + g[r2][:, None] * self.row_dir[r2]
            kt = self.k[r1]
            T = -kt[:, None] * S3
            mag = np.linalg.norm(T, axis=1)
            limit = self.mu[r1] * Fn
            closed = new_act[rn]
            stick = closed & (mag <= limit)
            if self._sp_aktiv:
                # Richtungsumkehr eines gleitenden Punkts (Entlasten): die Gleitlösung hält die Reibkraft fest und lässt die
                # Platte über den Umkehrpunkt hinaus laufen – die Iteration pendelte zwischen ±Gleiten (LS6, Doku 33 „L2a“).
                # Ein solcher Punkt geht über Haften (volle Feder), die Kraft auf die Coulomb-Grenze begrenzt.
                rev = closed & slip_old[r1] & (np.einsum('ij,ij->i', S3, self.row_dir[r1]) < 0.0)
                if np.any(rev):
                    stick |= rev
                    T = T * np.where(rev & (mag > limit), limit / np.maximum(mag, 1e-300), 1.0)[:, None]
            slide = closed & ~stick
            # Haften: Kräfte in den aktuellen Richtungen
            new_lam[r1] = np.where(stick, np.einsum('ij,ij->i', T, self.row_dir[r1]), 0.0)
            new_lam[r2] = np.where(stick, np.einsum('ij,ij->i', T, self.row_dir[r2]), 0.0)
            # Gleiten: Richtungen auf den Schlupf ausrichten (t1 = Gleitrichtung, t2 ⟂), Kraft −μF_n in t1.
            # Konsistente Tangente der Projektion F = μF_n·T/|T|: senkrecht k·μF_n/|T|, entlang 0 (+ Restfeder).
            sl = np.where(slide)[0]
            if len(sl):
                smag = np.linalg.norm(S3[sl], axis=1)
                ok = smag > 1e-300
                t1 = np.where(ok[:, None], S3[sl] / np.maximum(smag, 1e-300)[:, None], self.row_dir[r1[sl]])
                n_p = self.c_n[tan_pts[sl]]
                t2 = np.cross(n_p, t1)
                t2 /= np.maximum(np.linalg.norm(t2, axis=1, keepdims=True), 1e-300)
                turn = np.einsum('ij,ij->i', t1, self.row_dir[r1[sl]]) < 1.0 - 1e-6
                if np.any(turn):
                    rows1, rows2 = r1[sl][turn], r2[sl][turn]
                    self.row_dir[rows1], self.row_dir[rows2] = t1[turn], t2[turn]
                    for rows in (rows1, rows2):
                        pts = self.row_point[rows]
                        self.w[rows, :8, :] = self.c_Ns[pts][:, :, None] * self.row_dir[rows][:, None, :]
                        self.w[rows, 8:, :] = -self.c_Nm[pts][:, :, None] * self.row_dir[rows][:, None, :]
                    self.dirs_changed = True
                    if self._sp_aktiv:                       # bleibenden Schlupf auf die neuen Richtungen projizieren
                        for rows in (rows1, rows2):
                            self.g0[rows] = -np.einsum('ij,ij->i', self.S_p[self.row_point[rows]], self.row_dir[rows])
                # Schlupf in den (neuen) Richtungen – für den linearisierten Kraftansatz der nächsten Lösung (s ohne den
                # Anfangsspalt g0, wie die Lösung ihn liefert; ohne Vorgeschichte ist g0 = 0)
                g[r1[sl]] = np.einsum('ij,ij->i', S3[sl], self.row_dir[r1[sl]])
                g[r2[sl]] = np.einsum('ij,ij->i', S3[sl], self.row_dir[r2[sl]])
                self.s[r1[sl]], self.s[r2[sl]] = g[r1[sl]] - self.g0[r1[sl]], g[r2[sl]] - self.g0[r2[sl]]
                new_lam[r1[sl]] = -limit[sl]
                new_lam[r2[sl]] = 0.0
                new_kfac[r1[sl]] = SLIP_PROX
                new_kfac[r2[sl]] = np.clip(limit[sl] / np.maximum(mag[sl], 1e-300), SLIP_PROX, 1.0)
            for rr in (r1, r2):
                new_act[rr] = closed
                new_slip[rr] = slide
        g_pts = np.where((self.tan_rows[:, 0] >= 0) & gross_pt)[0]
        if len(g_pts):
            # weiche Reibung (GLEIT_BREITE): T = −μ·F_n·S/ρ, ρ = √(|S|² + ε²); Tangente (symmetrischer Teil) in
            # Schlupfrichtung t1: μ·F_n·ε²/ρ³, quer t2: μ·F_n/ρ (je höchstens die Penalty-Feder); t1 dreht mit dem Schlupf
            r1, r2 = self.tan_rows[g_pts, 0], self.tan_rows[g_pts, 1]
            rn = self.c_normal_row[g_pts]
            Fn = np.maximum(self._reib_fn(new_lam[rn], lam_old[rn], rn), 0.0)
            closed = new_act[rn]
            S3 = g[r1][:, None] * self.row_dir[r1] + g[r2][:, None] * self.row_dir[r2]
            G03 = self.g0[r1][:, None] * self.row_dir[r1] + self.g0[r2][:, None] * self.row_dir[r2]
            Sm = np.linalg.norm(S3, axis=1)
            kt = self.k[r1]
            lim = self.mu[r1] * Fn
            rho = np.sqrt(Sm ** 2 + self.eps_t ** 2)
            T = -(lim / rho)[:, None] * S3
            n_p = self.c_n[g_pts]
            t1 = np.where((Sm > 1e-3 * self.eps_t)[:, None], S3 / np.maximum(Sm, 1e-300)[:, None], self.row_dir[r1])
            t2 = np.cross(n_p, t1)
            t2 /= np.maximum(np.linalg.norm(t2, axis=1, keepdims=True), 1e-300)
            turn = closed & (np.einsum('ij,ij->i', t1, self.row_dir[r1]) < 1.0 - 1e-6)
            if np.any(turn):
                for rows, tt in ((r1[turn], t1[turn]), (r2[turn], t2[turn])):
                    self.row_dir[rows] = tt
                    pts = self.row_point[rows]
                    self.w[rows, :8, :] = self.c_Ns[pts][:, :, None] * tt[:, None, :]
                    self.w[rows, 8:, :] = -self.c_Nm[pts][:, :, None] * tt[:, None, :]
                self.dirs_changed = True
            for rr in (r1, r2):                            # Anfangsspalt und Schlupf in den (neuen) Richtungen
                self.g0[rr] = np.einsum('ij,ij->i', G03, self.row_dir[rr])
                g[rr] = np.einsum('ij,ij->i', S3, self.row_dir[rr])
                self.s[rr] = g[rr] - self.g0[rr]
            # GW2: Sekante μF_n/ρ statt der konsistenten Tangente μF_n·ε²/ρ³ (≈ 0 beim Gleiten): Newton auf dem fast
            # stufenförmigen Gesetz schoss über (Zweierzyklus der Geschlossenen 11 800 ↔ 9 600, Spindel μ 0,1); die Sekante
            # nähert monoton an (wie die Ankersetzung in neu_paaren)
            k_par = np.minimum(kt, lim / rho)
            k_quer = np.minimum(kt, lim / rho)
            gleitet = closed & (Sm > 3.0 * self.eps_t) & (lim > 0.0)
            for rr, kk in ((r1, k_par), (r2, k_quer)):
                new_lam[rr] = np.where(closed, np.einsum('ij,ij->i', T, self.row_dir[rr]), 0.0)
                new_kfac[rr] = np.where(closed, np.maximum(kk / kt, SLIP_PROX), 1.0)
                new_act[rr] = closed
                new_slip[rr] = gleitet
        self.lam, self.active, self.slip = new_lam, new_act, new_slip
        self.iteration += 1
        changed = int(np.count_nonzero(new_act != act_old) + np.count_nonzero(new_slip != slip_old))
        self.kfac = new_kfac
        # Federn (Operator/Multigrid) neu aufbauen? Status gewechselt, Richtungen gedreht oder Tangente deutlich anders
        k_changed = bool(np.any((new_act != act_old) | (new_slip != slip_old)) or self.dirs_changed
                         or np.any(np.abs(new_kfac - kfac_old) > 0.3 * np.maximum(kfac_old, 1e-12)))
        pen = 0.0
        hart = nr & ~self.weich                          # weicher Kontakt: Eindringung gehört zum Gesetz (F/k), kein Kriterium
        # GW2: Eindringung nach dem Flächenanteil des Punkts gewichten (k ∝ Fläche): ein Splitterpunkt am Rand (Schnittzelle,
        # k = 1,4 N/mm gegen ≈ 10⁴ N/mm im Mittel) baut mit dem Augmented-Lagrange-Schritt Δλ = k·g nur Tausendstel Newton je
        # Runde ab – seine Eindringung 3·10⁻³ mm hielt die Spindel mit Reibung 60 Runden je Teilschritt fest, obwohl sich die
        # Kräfte nur noch um 2·10⁻⁵ änderten. Gewichtet zählt die Eindringung wie das eingedrungene Volumen (Fläche × Tiefe)
        # bezogen auf einen Punkt mittlerer Fläche; volle Punkte zählen unverändert.
        gew = np.ones(self.n_rows)
        if np.any(hart):
            k_ref = float(np.median(self.k[hart]))
            if k_ref > 0.0:
                gew = np.minimum(self.k / k_ref, 1.0)
        if np.any(hart & new_act):
            pen = max(pen, float(np.max(np.maximum(-g[hart & new_act], 0.0) * gew[hart & new_act])))
        if np.any(hart & ~new_act):
            pen = max(pen, float(np.max(np.maximum(-g[hart & ~new_act], 0.0) * gew[hart & ~new_act])))  # offen, eingedrungen
        # Konvergenz entscheidet der Solver (Eindringung, Knotenkräfte, Gleichgewicht – Doku 25 § 4, § 15). Die Zahl der
        # Statuswechsel zählt bewusst nicht: einzelne Punkte an Kanten mit Druck ≈ 0 wechseln endlos zwischen
        # offen/geschlossen, ohne die Lösung zu ändern; ändert ein Wechsel die Kräfte, zeigt es das Gleichgewichtsmaß.
        dlam = float(np.linalg.norm(new_lam - lam_old)) if self.n_rows else 0.0
        lmax = float(np.linalg.norm(new_lam)) if self.n_rows else 0.0
        return {"changed": changed, "k_changed": k_changed, "penetration": pen, "dlam": dlam, "lam_max": lmax,
                "closed": int(np.count_nonzero(new_act & nr)), "n_normal": int(np.count_nonzero(nr)),
                "slipping": int(np.count_nonzero(new_slip) // 2)}

    # Zustand der Iteration (ohne Gewichte w, die aus row_dir folgen und nur für die Lösung gebraucht werden): Kopie je
    # Lastschritt für dessen Ergebnis (point_results, summary, raw_pressure)
    _ZUSTAND = ("lam", "active", "slip", "s", "kfac", "row_dir", "g0", "S_p", "iteration", "_sp_aktiv", "c_n")

    def zustand(self):
        """Kopie des Iterationszustands (Lastschritte: Ergebnis je Schritt)."""
        return {n: (getattr(self, n).copy() if isinstance(getattr(self, n), np.ndarray) else getattr(self, n))
                for n in self._ZUSTAND}

    def zustand_setzen(self, z):
        """Iterationszustand aus zustand() einsetzen (nur für die Ergebnisse; Gewichte w bleiben die der Lösung)."""
        for n, v in z.items():
            setattr(self, n, v.copy() if isinstance(v, np.ndarray) else v)

    # Teilschritt-Sicherung (RK1): Iterationszustand UND Paarung (großes Gleiten: neu_paaren ändert Gegenseite, Gewichte,
    # Normalen und Spalt), damit ein gescheiterter Teilschritt (NaN, Pendeln) vollständig zurückgesetzt werden kann
    _SICHERN = tuple(n for n in _ZUSTAND if n != "iteration") + ("nodes", "elems", "w", "c_xm", "c_em", "c_Nm", "c_gepaart", "dirs_changed", "lam_u", "lam_u_dir",
                                                                    # GW2: Zustände, die neu_paaren/update ändern (Prüfung 20.11.)
                                                                    "weich", "weich_c", "delta_r", "w_korr", "_fn_delta")

    def sichern(self):
        """Vollständige Kopie von Zustand und Paarung (Teilschritt-Anfang, RK1)."""
        out = {}
        for n in self._SICHERN:
            v = getattr(self, n, None)
            out[n] = v.copy() if isinstance(v, np.ndarray) else v
        return out

    def wiederherstellen(self, z):
        """Zustand und Paarung aus sichern() einsetzen, GPU-Felder neu (RK1)."""
        for n, v in z.items():
            setattr(self, n, v.copy() if isinstance(v, np.ndarray) else v)
        if self.n_rows:
            self.nodes_gpu = wp.array(self.nodes.astype(np.int32), dtype=wp.int32)
            self.w_gpu = wp.array(self.w.reshape(self.n_rows, 48), dtype=wp.float64)
        self.dirs_changed = True

    def endlich(self):
        """True, wenn alle Kontaktgrößen endliche Zahlen sind (NaN-Schutz, RK1)."""
        return bool(np.all(np.isfinite(self.lam)) and np.all(np.isfinite(self.g0)) and np.all(np.isfinite(self.s)))

    def schritt_abschliessen(self):
        """
        Ende eines Lastschritts (L2a, Doku 48 § 3.4): bleibenden Schlupf S_p der Reibpunkte fortschreiben. Haften →
        unverändert; Gleiten → S_p ← S + T/k_t (S Gesamtschlupf, T Coulomb-Kraft, |T| = μF_n: der elastische Anteil T/k_t
        bleibt rückfederbar); offen → S_p = 0 (kein Gedächtnis ohne Kontakt). Danach Anfangsspalt der Tangentialzeilen
        g0 = −S_p·Richtung. λ, Status, Gleiten, kfac und Zeilenrichtungen bleiben (Warmstart des nächsten Schritts).
        Rückgabe: Zahl der Punkte mit bleibendem Schlupf.
        """
        # Großes Gleiten (KS3): die Reibungsgeschichte steckt im Anker (neu_paaren vor dem nächsten Teilschritt), nicht in S_p
        gross_pt = self._gross_punkte()
        tp = np.where((self.tan_rows[:, 0] >= 0) & ~gross_pt)[0]
        if not len(tp):
            return 0
        r1, r2 = self.tan_rows[tp, 0], self.tan_rows[tp, 1]
        rn = self.c_normal_row[tp]
        g = self.g0 + self.s
        S3 = g[r1][:, None] * self.row_dir[r1] + g[r2][:, None] * self.row_dir[r2]       # S − S_p (Tangentialebene)
        # T: Kraft, die in der Verschiebungslösung wirkt (λ_u, vom Solver je Lösung gesetzt), sonst λ nach dem Schritt
        lam, d = getattr(self, "lam_u", None), getattr(self, "lam_u_dir", None)     # Richtungen dieser Lösung
        if lam is None or d is None or len(lam) != self.n_rows:
            lam, d = self.lam, self.row_dir
        T = lam[r1][:, None] * d[r1] + lam[r2][:, None] * d[r2]
        closed = self.active[rn]
        slide = closed & self.slip[r1]
        kt = self.k[r1]
        self.S_p[tp[slide]] += S3[slide] + T[slide] / kt[slide][:, None]
        self.S_p[tp[~closed]] = 0.0
        tan = (self.kind == ROW_TANGENT) & ~gross_pt[self.row_point]
        self.g0[tan] = -np.einsum('ij,ij->i', self.S_p[self.row_point[tan]], self.row_dir[tan])
        self._sp_aktiv = bool(np.any(self.S_p != 0.0)) or self._sp_aktiv
        return int(np.count_nonzero(np.any(self.S_p != 0.0, axis=1)))

    # ------------------------------------------------------------------------------------------ großes Gleiten (KS3)
    def relativ(self, u):
        """Relativverschiebung Kontaktseite − Gegenseite je Kopplungspunkt (G, 3) für die Lösung u (Ansatzfunktionen der
        aktuellen Paarung) – Maß für Sprünge im Teilschritt, unabhängig von einer gemeinsamen Starrkörperbewegung."""
        if not self.n_rows:
            return np.zeros((self.n_coupling, 3))
        u3 = np.asarray(u, dtype=np.float64).reshape(-1, 3)
        first_row = np.full(self.n_coupling, -1, dtype=np.int64)
        first_row[self.row_point[::-1]] = np.arange(self.n_rows)[::-1]
        nd = self.nodes[first_row]
        return (np.einsum('pk,pkd->pd', self.c_Ns, u3[nd[:, :8]])
                - np.einsum('pk,pkd->pd', self.c_Nm, u3[nd[:, 8:]]))

    def _gross_punkte(self):
        """Kopplungspunkte der Kontaktdefinitionen mit großem Gleiten (bool je Kopplungspunkt)."""
        if not self._gm:
            return np.zeros(self.n_coupling, dtype=bool)
        return np.isin(self.c_pdef, np.fromiter(self._gm.keys(), dtype=np.int64))

    def eindringung(self, u, mapper, roh=False):
        """
        KR3 (Befund N7, Doku 25 § 19.12): Überdeckungsprüfung nach einem Teilschritt mit großem Gleiten. Für ALLE Punkte der
        Kontaktseite (auch nicht gepaarte) den echten Spalt an der Lösung u neu suchen (wie neu_paaren, ohne den Zustand zu
        ändern) und mit dem Spalt vergleichen, den der Löser kennt (Linearisierung g0 + wᵀu; nicht gepaart: kein Kontakt).
        Rückgabe: (größte unbemerkte Eindringung in mm, Ort in der Referenzlage oder None). Die gewollte Eindringung des
        weichen Kontakts unter Last zählt nicht (sie steckt schon im Spalt des Lösers). roh=True: die echte Eindringung
        selbst (ohne Abzug), für die Schrittbegrenzung beim Sprung.
        """
        if not self._gm or not self.n_rows:
            return 0.0, None
        u3 = np.asarray(u, dtype=np.float64).reshape(-1, 3)
        first_row = np.full(self.n_coupling, -1, dtype=np.int64)
        first_row[self.row_point[::-1]] = np.arange(self.n_rows)[::-1]
        uc = np.einsum('pk,pkd->pd', self.c_Ns, u3[self.nodes[first_row, :8]])
        g_lin = self.g0 + self.s
        best, ort = 0.0, None
        for d_, gm in self._gm.items():
            sel = np.where(self.c_pdef == d_)[0]
            if not len(sel):
                continue
            um = mapper.interpolate(gm["P0"], {"u": u3}, part=gm["master"])["u"]
            sicher = []
            _, _, gap, gef, _ = _paare(gm, self._flaechenpunkte(sel, d_, u3, uc, mapper), self.c_ns[sel], um,
                                       kantig=self.c_kantig[sel], scharf=self.c_scharf[sel], sicher=sicher)
            gef = gef & sicher[0]
            rn = self.c_normal_row[sel]
            bekannt = (rn >= 0) & self.c_gepaart[sel]
            gl = np.where(bekannt & (not roh), np.minimum(g_lin[np.maximum(rn, 0)], 0.0), 0.0)
            # nur echte Überdeckung in Reichweite (tief „innen“ liegende Punkte offener Gegenflächen nicht)
            pruef = gef & (gap < 0.0) & (gap > -EINDRING_PAAR * gm["h"])
            if not np.any(pruef):
                continue
            extra = np.where(pruef, gl - gap, 0.0)
            i = int(np.argmax(extra))
            if extra[i] > best:
                best, ort = float(extra[i]), [float(x) for x in self.c_xs[sel[i]]]
        return best, ort

    def kraft_korrektur(self, n_dof):
        """GW2: Zusatzkraft der Drehkorrektur Σ λ_r·(c_gedreht − c)_r (n_dof,) aus den Multiplikatoren der letzten Runde
        (geschlossene Normalzeilen); None ohne Korrektur."""
        wk = getattr(self, "w_korr", None)
        if wk is None or not self.n_rows:
            return None
        lam = np.where(self.active & (self.kind == ROW_NORMAL), self.lam, 0.0)
        if not np.any(lam):
            return None
        f = np.zeros((n_dof // 3, 3))
        np.add.at(f, self.nodes, lam[:, None, None] * wk)
        return f.ravel()

    def _drehung_teil(self, teile):
        """GW2: Drehmatrix je Eintrag aus der Drehung des Lagers seines Bauteils (`teil_drehung`: Bauteil → Drehvektor in rad,
        vom Löser aus den Fernpunkten/Gelenken gesetzt); Bauteile ohne drehendes Lager: Einheitsmatrix."""
        teile = np.asarray(teile, dtype=np.int64)
        R = np.repeat(np.eye(3)[None], len(teile), axis=0)
        for t_, th_ in (getattr(self, "teil_drehung", None) or {}).items():
            m_ = teile == int(t_)
            th_ = np.asarray(th_, dtype=np.float64)
            if m_.any() and np.linalg.norm(th_) > 0.0:
                G_ = np.zeros((1, 3, 3))
                G_[0, 2, 1], G_[0, 1, 2] = th_[0], -th_[0]
                G_[0, 0, 2], G_[0, 2, 0] = th_[1], -th_[1]
                G_[0, 1, 0], G_[0, 0, 1] = th_[2], -th_[2]
                R[m_] = _drehung_aus_gradient(G_)[0]
        return R

    def _teil_von_def(self, seite, pdef):
        """Bauteil (slave/master) je Kontaktdefinition pdef (Feld)."""
        t_ = np.array([d[seite] for d in self.defs], dtype=np.int64)
        return t_[np.asarray(pdef, dtype=np.int64)]

    def _flaechenpunkte(self, sel, d_, u3, uc, mapper):
        """Verformte Lage der Flächenpunkte (Referenz c_xs − c_versatz) der Kopplungspunkte sel für die Gegenpunktsuche.
        GW2: Verschiebung AM FLÄCHENPUNKT (Bauteil der Kontaktseite), nicht die des Gitterknotens: die Gegenfläche wird ebenfalls
        mit den Verschiebungen ihrer Flächenpunkte verformt. Mit der Knotenverschiebung stand bei Drehung θ im Spalt der Fehler
        θ × Versatz (Spindel 0,0033 rad × 0,14 mm ≈ 5·10⁻⁴ mm je Teilschritt wachsend) – bei Penalty-Eindringung ≈ 10⁻⁵ mm
        große falsche Kräfte, die Klemmkraft verdoppelte sich je Teilschritt (Rapid A mit Zwischenschritten). Außerhalb des
        Bauteilgitters (Zelle nicht gefunden): Knotenverschiebung wie bisher."""
        x0 = self.c_xs[sel] - self.c_versatz[sel]
        us = mapper.interpolate(x0, {"u": u3}, part=self.defs[d_]["slave"])["u"]
        us = np.where(np.isfinite(us).all(axis=1)[:, None], us, uc[sel])
        return x0 + us

    def neu_paaren(self, u, mapper):
        """
        Großes Gleiten (KS3, Doku 25 § 19): vor einem Teilschritt den Gegenpunkt jedes Kopplungspunkts auf der VERFORMTEN
        Gegenfläche neu suchen (Lösung u, n_points × 3 bzw. flach). Danach gilt für jede Zeile wieder g = g0 + wᵀu mit
          Normalzeile:      g0 = Spalt(u) − w_neuᵀu         (Spalt aus der Abstandsabfrage, Vorzeichen innen < 0)
          Tangentialzeilen: g0 = e·t_neu − w_neuᵀu          (e = −T/k_t: elastische Dehnung der Reibfeder aus der Kraft T
                                                           der letzten Lösung – der „Anker“: Haften behält seine Kraft,
                                                           Gleiten bleibt an der Coulomb-Grenze, der Gleitweg selbst
                                                           steckt im neuen Gegenpunkt)
        λ normal bleibt für weiter gepaarte Punkte (Warmstart), neu gepaarte beginnen mit 0; Status: gepaart und
        (geschlossen oder Spalt ≤ 0). Rückgabe: dict (gepaart, neu, gelöst, geschlossen) für die Ausgabe.
        """
        if not self._gm or not self.n_rows:
            return {}
        u3 = np.asarray(u, dtype=np.float64).reshape(-1, 3)
        nodes_alt = self.nodes.copy()
        act_alt = self.active.copy()                       # Status der letzten Lösung (für den Anker)
        # Kraft der letzten Lösung (λ_u, Richtungen dieser Lösung) für den Anker
        lam, d = getattr(self, "lam_u", None), getattr(self, "lam_u_dir", None)
        if lam is None or d is None or len(lam) != self.n_rows:
            lam, d = self.lam, self.row_dir
        first_row = np.full(self.n_coupling, -1, dtype=np.int64)
        first_row[self.row_point[::-1]] = np.arange(self.n_rows)[::-1]
        uc = np.einsum('pk,pkd->pd', self.c_Ns, u3[nodes_alt[first_row, :8]])         # Kontaktseite am Kopplungspunkt
        hx = None
        info = {"gepaart": 0, "neu": 0, "geloest": 0}
        for d_, gm in self._gm.items():
            sel = np.where(self.c_pdef == d_)[0]
            if not len(sel):
                continue
            um = mapper.interpolate(gm["P0"], {"u": u3}, part=gm["master"])["u"]
            Xm, nn, gap, gef, gep = _paare(gm, self._flaechenpunkte(sel, d_, u3, uc, mapper), self.c_ns[sel], um,
                                           kantig=self.c_kantig[sel], scharf=self.c_scharf[sel])
            Xr, ccm, clm = _gegenpunkt_lokal(mapper, Xm, self.c_versatz[sel], gm["master"])
            ok = gef & (ccm >= 0)
            gep = gep & ok
            # GW2: Spalt der Linearisierung vor dem Neusuchen (alte Gegenseite, Gewichte, g0) je Kopplungspunkt
            rn_alt = self.c_normal_row[sel]
            ga_ = np.full(len(sel), np.nan)
            v_ = rn_alt >= 0
            ra_ = rn_alt[v_]
            ga_[v_] = self.g0[ra_] + np.einsum('rnd,rnd->r', self.w[ra_], u3[self.nodes[ra_]])
            # GW2: Spalt stetig fortschreiben. Die Suche misst den Spalt an den Dreiecksnetzen beider Seiten neu; deren
            # Facetten (verschiedene Zerlegung) streuen um ±3·10⁻⁴ mm, wachsend mit dem Gleitweg (Spindel Teilschritt 3:
            # ±1·10⁻³ mm). Beim Aufbau schließt der Schließspalt diese Streuung, beim Neusuchen nicht – bei einer
            # Penalty-Eindringung ≈ 10⁻⁵ mm wurden daraus Klemmkräfte, die sich je Teilschritt verdoppelten (Rapid A mit
            # Zwischenschritten, Mutter zwischen beiden Flanken). Bleibt ein Punkt gepaart und weicht der neu gesuchte Spalt
            # weniger als SPALT_TREU Voxel vom Spalt der Linearisierung ab, gilt dieser weiter; größere Änderungen (Gleiten
            # über eine Rundung, Schnapphaken) übernimmt die Suche wie bisher.
            treu_ = (v_ & gep & self.c_gepaart[sel] & np.isfinite(ga_)
                     & (np.abs(gap - np.nan_to_num(ga_)) < SPALT_TREU * gm["h"]))
            gap = np.where(treu_, ga_, gap)
            p_ok = sel[ok]
            self.c_xm[p_ok], self.c_n[p_ok] = Xr[ok], nn[ok]
            self.c_em[p_ok], self.c_Nm[p_ok] = mapper.cell_ids[ccm[ok]], _shape8(clm[ok])
            alt = self.c_gepaart[sel]
            info["gepaart"] += int(gep.sum())
            info["neu"] += int((gep & ~alt).sum())
            info["geloest"] += int((~gep & alt).sum())
            # Zeilen dieser Punkte: Gegenseite, Richtungen, Gewichte
            if hx is None:
                hx = self._cells_hexa
            rows = np.where(np.isin(self.row_point, sel))[0]
            rp = self.row_point[rows]
            self.nodes[rows, 8:] = hx[self.c_em[rp]]
            self.elems[rows, 1] = self.c_em[rp]
            n_p = self.c_n[rp]
            nr = self.kind[rows] == ROW_NORMAL
            dirs = self.row_dir[rows].copy()
            dirs[nr] = n_p[nr]
            # Tangenten: alte t1 in die neue Tangentialebene drehen (Gleitrichtung bleibt), t2 = n × t1
            tp_ = sel[self.tan_rows[sel, 0] >= 0]
            if len(tp_):
                r1, r2 = self.tan_rows[tp_, 0], self.tan_rows[tp_, 1]
                n1 = self.c_n[tp_]
                t1 = self.row_dir[r1] - np.einsum('ij,ij->i', self.row_dir[r1], n1)[:, None] * n1
                tl = np.linalg.norm(t1, axis=1)
                t1f, _ = _tangents(n1)
                t1 = np.where((tl > 1e-6)[:, None], t1 / np.maximum(tl, 1e-30)[:, None], t1f)
                t2 = np.cross(n1, t1)
                pos = {r_: i_ for i_, r_ in enumerate(rows)}
                i1 = np.array([pos[r_] for r_ in r1]); i2 = np.array([pos[r_] for r_ in r2])
                dirs[i1], dirs[i2] = t1, t2
            self.row_dir[rows] = dirs
            # GW2: Kraftrichtung je Seite in deren AUSGANGSLAGE zurückdrehen. Der Löser rechnet in der Ausgangslage, die
            # Richtung stammt aber aus der verformten Lage – nach dem Neupaaren an der gedrehten Spindel (2,66°) wirkte die
            # Kraft am Ausgangsort des Spindelpunkts mit der gedrehten Normale: Momentarm-Fehler θ·r·n_r ≈ 12–14 % (Rapid B
            # mit Zwischenschritten 12,0 Nm zu 16,8 kN statt P/2π; Rapid A −10 %). Mit Rᵀ·n stimmen Kraft und Spaltänderung
            # für die Starrkörperdrehung wie in der verformten Lage.
            # Drehung R = Drehung des LAGERS des Bauteils (Fernpunkt/Gelenk mit freier oder vorgegebener Drehung,
            # `teil_drehung` vom Löser): nur dann dreht sich das Bezugssystem des Teils mit. Ein fest eingespanntes, elastisch
            # gebogenes Teil (Schnapphaken) bekommt KEINE Rückdrehung – mit der örtlichen Drehung aus dem Verschiebungsgradienten
            # war die Kraftrichtung an der festen Einspannung verdreht (test_op1 R_x/R_z 0,141 statt 0,2; Doku 33 GW2 Teil 15).
            Rs_ = self._drehung_teil(self._teil_von_def("slave", self.c_pdef[rp]))
            Rm_ = self._drehung_teil(self._teil_von_def("master", self.c_pdef[rp]))
            # Richtungen aus _paare sind Richtungen der AUSGANGSLAGE: auf ebener Kontaktseite deren eigene Normale (−n_s),
            # an Kanten die glatte Normale der Gegenseite – zuerst mit der Drehung dieser Seite in die verformte Lage, dann
            # je Seite zurück (sonst doppelter Fehler, wenn sich die Kontaktseite dreht: Rapid A +6,6 %)
            kq_ = np.asarray(self.c_kantig[rp], dtype=bool)
            d_cur = np.where(kq_[:, None], np.einsum('rij,rj->ri', Rm_, dirs), np.einsum('rij,rj->ri', Rs_, dirs))
            # KR4: die Kraftkorrektur dreht jede Seite mit der Drehung IHRES Lagers zurück (der Operator unten bleibt bei einer
            # Richtung). Mit einer gemeinsamen Richtung (Rc, Drehung der stärker drehenden Seite) bekam die feste Buchse die um 3°
            # gedrehte Kraft der Welle (M_z 0,46 Nm statt 0); Spindel A/B damit unverändert (Doku 33 „KR4“)
            ds_ = np.einsum('rji,rj->ri', Rs_, d_cur)
            dm_ = np.einsum('rji,rj->ri', Rm_, d_cur)
            # GW2: Operator (Spalt, Steifigkeit) mit der Richtung der verformten Lage – gemeinsames Gleiten bleibt neutral
            # (gedrehte Richtung im Operator wertete Gleiten als Annäherung: Gleitblock 0,4° × 0,39 mm ≈ 3·10⁻³ mm je
            # Teilschritt, test_grosses_gleiten halbierte). Die Drehkorrektur wirkt nur auf die KRAFT: Zusatzkraft
            # λ·(c_gedreht − c) je Normalzeile (kraft_korrektur), damit das Momentengleichgewicht der linear gerechneten,
            # gedrehten Bauteile stimmt (Spindel: Momentarm-Fehler θ·r·n_r ≈ 12 %).
            self.w[rows, :8, :] = self.c_Ns[rp][:, :, None] * dirs[:, None, :]
            self.w[rows, 8:, :] = -self.c_Nm[rp][:, :, None] * dirs[:, None, :]
            if not hasattr(self, "w_korr") or self.w_korr is None or len(self.w_korr) != self.n_rows:
                self.w_korr = np.zeros_like(self.w)
            wk_ = np.zeros((len(rows), 16, 3))
            wk_[:, :8, :] = self.c_Ns[rp][:, :, None] * (ds_ - dirs)[:, None, :]
            wk_[:, 8:, :] = -self.c_Nm[rp][:, :, None] * (dm_ - dirs)[:, None, :]
            wk_[~nr] = 0.0
            self.w_korr[rows] = wk_
            s_neu = np.einsum('rnd,rnd->r', self.w[rows], u3[self.nodes[rows]])
            # Normalzeilen: Spalt der Abfrage; nicht gepaart → offen
            spalt = np.full(self.n_coupling, np.nan)
            spalt[sel] = np.where(gep, gap, np.maximum(np.abs(gap), 10.0 * gm["such"]))
            rn_ = rows[nr]
            self.g0[rn_] = spalt[self.row_point[rn_]] - s_neu[nr]
            gp_pt = np.zeros(self.n_coupling, dtype=bool)
            gp_pt[sel] = gep
            war = self.c_gepaart.copy()
            self.lam[rn_] = np.where(gp_pt[self.row_point[rn_]] & war[self.row_point[rn_]], self.lam[rn_], 0.0)
            self.active[rn_] = gp_pt[self.row_point[rn_]] & (self.active[rn_] | (spalt[self.row_point[rn_]] <= 0.0))
            if getattr(self, "_weich0", None) is not None:  # GW2: gelöste Punkte wieder mit ihrem Anfangsgesetz
                un_ = rn_[~gp_pt[self.row_point[rn_]]]
                self.weich[un_] = self._weich0[un_]
            rw_ = rn_[self.weich[rn_]]
            if len(rw_):
                # GW2: Übergangsbreite je Zeile auch für NEU gepaarte Punkte wie beim Aufbau (δ_Zeile = Spalt/SPIEL_TEILER bei
                # engem Spalt). Sonst trugen Punkte, die erst beim Gleiten einen Gegenpunkt bekommen, mit vollem δ schon bei
                # 0,096 mm Spiel je 50–60 N (Spindel: Mutterflanke bei r ≈ 8,03 neben der Zahnspitze, ab Teilschritt 2
                # Spielflanke 1 015 N, Mutter eingeklemmt). Wieder gelöste Punkte bekommen das Standard-δ zurück.
                sp_w = spalt[self.row_point[rw_]]
                neu_w = gp_pt[self.row_point[rw_]] & ~war[self.row_point[rw_]]
                eng_w = neu_w & (sp_w > 0.0) & (sp_w < SPIEL_TEILER * self.delta)
                self.delta_r[rw_[eng_w]] = np.maximum(sp_w[eng_w] / SPIEL_TEILER, 0.01 * self.delta)
                self.delta_r[rw_[~gp_pt[self.row_point[rw_]]]] = self.delta
                # GW2: neu gepaarte Punkte, die schon fast berühren (Spalt < δ), hart wie beim Aufbau – weich drückten sie
                # bei Spalt 0 schon mit k·δ_Zeile·ln 2 (Spindel: Mutterzahnspitze bis 925 N je Zeile, Spindel kippte)
                hart_w = neu_w & (sp_w > -self.delta) & (sp_w < self.delta)   # nur fast berührend bzw. flach eingedrungen (Spindel −4·10⁻⁴ mm), nicht tief (test_kr2 B)
                # weich lassen (hart stockte der Schnapphaken, test_kr3 bei 6 %), aber das Gesetz um WEICH_VERSCHIEBUNG·δ
                # verschieben: Druck bei Spalt 0 nur k·δ·ln(1 + e^−c) ≈ 0,007·k·δ statt 0,69·k·δ (Spindel 925 → ≈ 5 N)
                if getattr(self, "weich_c", None) is None or len(self.weich_c) != self.n_rows:
                    self.weich_c = np.zeros(self.n_rows)
                self.weich_c[rw_[hart_w]] = WEICH_VERSCHIEBUNG
                if getattr(self, "weich_c", None) is not None and len(self.weich_c) == self.n_rows:
                    self.weich_c[rw_[~gp_pt[self.row_point[rw_]]]] = 0.0
            if len(rw_):                                 # weicher Kontakt: Kraft/Tangente aus dem Spalt, nur gepaarte Punkte
                self._weich_setzen(spalt[self.row_point[rw_]], rw_)
                self.active[rw_] &= gp_pt[self.row_point[rw_]]
                self.lam[rw_] = np.where(self.active[rw_], self.lam[rw_], 0.0)
            if len(tp_):
                # Anker: elastische Dehnung e = −T/k_t aus der letzten Lösung (offen: 0)
                # Anker der weichen Reibung: Schlupf e, der die Kraft T der letzten Lösung wieder ergibt
                # (|e| = ε·q/√(1 − q²), q = |T|/(μ·F_n) ≤ 0,999) – nur der elastische Anteil, der Gleitweg steckt im
                # neuen Gegenpunkt
                T = lam[r1][:, None] * d[r1] + lam[r2][:, None] * d[r2]
                zu = act_alt[self.c_normal_row[tp_]] & gp_pt[tp_]
                T = np.where(zu[:, None], T - np.einsum('ij,ij->i', T, n1)[:, None] * n1, 0.0)
                Tm = np.linalg.norm(T, axis=1)
                lim_ = self.mu[r1] * np.maximum(lam[self.c_normal_row[tp_]], 0.0)
                q = np.clip(Tm / np.maximum(lim_, 1e-300), 0.0, 0.999)
                em = self.eps_t * q / np.sqrt(1.0 - q ** 2)
                e = -T / np.maximum(Tm, 1e-300)[:, None] * em[:, None]
                self.g0[r1] = np.einsum('ij,ij->i', e, t1) - s_neu[i1]
                self.g0[r2] = np.einsum('ij,ij->i', e, t2) - s_neu[i2]
                ks_ = np.where(em > 0.0, Tm / np.maximum(em, 1e-300), self.k[r1])
                for rr in (r1, r2):
                    self.kfac[rr] = np.clip(ks_ / self.k[r1], SLIP_PROX, 1.0)
                Tn = T
                self.lam[r1] = np.where(zu, np.einsum('ij,ij->i', Tn, t1), 0.0)
                self.lam[r2] = np.where(zu, np.einsum('ij,ij->i', Tn, t2), 0.0)
                for rr in (r1, r2):
                    self.active[rr] = self.active[self.c_normal_row[tp_]]
                    self.slip[rr] = self.slip[rr] & self.active[rr]
                    self.kfac[rr] = np.where(self.active[rr], self.kfac[rr], 1.0)
                    self.slip[rr] = self.active[rr] & (q >= 0.99)
            self.s[rows] = s_neu
            self.c_gepaart[sel] = gep
        self._sp_aktiv = bool(np.any(self.g0[self.kind == ROW_TANGENT] != 0.0)) or bool(np.any(self.S_p != 0.0))
        self.nodes_gpu = wp.array(self.nodes.astype(np.int32), dtype=wp.int32)
        self.w_gpu = wp.array(self.w.reshape(self.n_rows, 48), dtype=wp.float64)
        self.dirs_changed = True
        self.lam_u = None
        info["geschlossen"] = int(np.count_nonzero(self.active & (self.kind == ROW_NORMAL)))
        return info

    # ------------------------------------------------------------------------------------------ Ergebnisse
    def _coupling_forces(self):
        """Kraft auf den Slave je Kopplungspunkt (G, 3)."""
        F = np.zeros((self.n_coupling, 3))
        if self.n_rows:
            np.add.at(F, self.row_point, self.lam[:, None] * self.row_dir)
        return F

    def _to_points(self, vals):
        """Werte je Kopplungspunkt (G,) oder (G, k) → Integrationspunkte (bilinear, wie bei der Zusammenfassung)."""
        v = np.asarray(vals, dtype=np.float64)
        one = v.ndim == 1
        v = v[:, None] if one else v
        if not self.n_points:
            out = np.zeros((0, v.shape[1]))
        else:
            out = np.einsum('pk,pkc->pc', self.gw, v[self.grp]) / np.maximum(self.gw.sum(axis=1), 1e-300)[:, None]
        return out[:, 0] if one else out

    def point_results(self):
        """Je Integrationspunkt: Kontaktdruck [MPa] (Druck > 0), Reibschubspannung [MPa], Spalt [mm], Status (0 offen,
        1 haftet/geschlossen, 2 gleitet). Verbund: Normalanteil der Bindungskraft (Zug < 0).
        Spannung = Kraft/Fläche je Kopplungspunkt (Knoten), bilinear an die Integrationspunkte interpoliert – die
        Druckverteilung der Kopplung je Knoten, ohne zusätzliche Glättung."""
        P = self.n_points
        press = np.zeros(P)
        shear = np.zeros(P)
        gap = np.zeros(P)
        status = np.zeros(P, dtype=np.int64)
        if not self.n_rows:
            return press, shear, gap, status
        g = self.g0 + self.s
        Fc = self._coupling_forces()
        Fn = np.einsum('ij,ij->i', Fc, self.c_n)
        Ft = Fc - Fn[:, None] * self.c_n
        press = self._to_points(Fn / np.maximum(self.c_area, 1e-30))
        shear = np.linalg.norm(self._to_points(Ft / np.maximum(self.c_area, 1e-30)[:, None]), axis=1)
        cg = np.zeros(self.n_coupling)
        has_c = self.c_normal_row >= 0
        cg[has_c] = g[self.c_normal_row[has_c]]
        has_n = self.normal_row >= 0
        gap[has_n] = self._to_points(cg)[has_n]
        cstat = np.ones(self.n_coupling, dtype=np.int64)
        cstat[has_c] = np.where(self.active[self.c_normal_row[has_c]], 1, 0)
        tp = (self.tan_rows[:, 0] >= 0) & (cstat == 1)
        # Gleitet = Haftreserve μF_n − |F_t| ausgeschöpft, aus den Kräften statt aus dem Merker der Iteration und mit einer
        # Toleranz relativ zur größten Reibgrenze der Kontaktdefinition (GLEIT_RESERVE): am Rand der Druckzone ist μF_n
        # kleiner als k_t mal das Rauschen der Lösung im Schlupf – dort war der Merker Zufall (LS3: Schritt ohne Last
        # 44,2 → 26,6 mm² bei gleichen Kräften ≤ 1e-8; GL1, Doku 48 § 6.4)
        lim = self.mu[self.tan_rows[tp, 0]] * np.maximum(Fn[tp], 0.0)
        cd = self.c_pdef[tp]
        ref = np.zeros(len(self.defs))
        np.maximum.at(ref, cd, lim)
        cstat[tp] = np.where(lim - np.linalg.norm(Ft[tp], axis=1) <= GLEIT_RESERVE * ref[cd], 2, 1)
        status = cstat[self.dom]
        return press, shear, gap, status

    def coupling_pressure(self):
        """Kontaktdruck je Kopplungspunkt (Knoten) [MPa]: Normalkraft / Knotenfläche."""
        F = self._coupling_forces()
        return np.einsum('ij,ij->i', F, self.c_n) / np.maximum(self.c_area, 1e-30)

    def raw_pressure(self):
        """
        Kontaktdruck ohne Glättung je Integrationspunkt [MPa] (Ausbauplan 1.6): Druck je Kopplungspunkt (Knoten),
        Normalkraft / Knotenfläche, mit denselben bilinearen Gewichten an die Punkte gebracht wie bei der
        Zusammenfassung. Σ Druck·Fläche = Normalkraft exakt (Σ_p w·a = Knotenfläche). Ab v3.7.0 identisch mit dem
        angezeigten Kontaktdruck – es gibt keine Glättung mehr. Bis v3.6 zeigte dieses Feld das Schachbrett der
        überbestimmten Punkt-Kopplung (Spitzen bis +870 %) neben dem geglätteten Druck.
        Verworfen (v3.7.0): Wert des stärksten Knotens bzw. Knotenkraft / Fläche der Punkte mit diesem stärksten
        Knoten – die Punkte liegen nicht auf einem Raster, die zugeordnete Fläche schwankt 0,77…1,15 der Knotenfläche
        → im gleichmäßigen Fall Scheinspitzen bis +28 %.
        """
        if not self.n_rows or not self.n_points:
            return np.zeros(self.n_points)
        return self._to_points(self.coupling_pressure())

    @staticmethod
    def _ring_width(X, N, spacing):
        """
        Schmale Abmessung einer um eine Achse gekrümmten Kontaktzone (Zylinder-/Ringfläche, auch ganze Bohrung).
        Die Normalen liegen in einer Ebene senkrecht zur Achse (kleinster Eigenwert ihrer Kovarianz = Achse). Breite =
        kleinere von axialer Ausdehnung und Bogenlänge (Kreis in der Ebene angepasst, größte Lücke der Winkel abgezogen),
        plus ein Punktabstand. None, wenn die Zone nicht zylindrisch ist (dann gilt der ebene Weg).
        """
        w, V = np.linalg.eigh(N.T @ N / len(N))
        if w[0] > 0.05 * max(w[2], 1e-30):                      # Normalen nicht in einer Ebene: keine Zylinderzone
            return None
        ax = V[:, 0]
        e1, e2 = V[:, 1], V[:, 2]
        t = X @ ax
        ext_ax = float(np.percentile(t, 99.5) - np.percentile(t, 0.5))
        a, b = X @ e1, X @ e2                                   # Kreisanpassung (Kåsa) in der Ebene senkrecht zur Achse
        A = np.c_[2 * a, 2 * b, np.ones(len(a))]
        try:
            sol = np.linalg.lstsq(A, a * a + b * b, rcond=None)[0]
        except np.linalg.LinAlgError:
            return None
        r2 = sol[2] + sol[0] ** 2 + sol[1] ** 2
        if not np.isfinite(r2) or r2 <= 0:
            return None
        ang = np.sort(np.arctan2(b - sol[1], a - sol[0]))
        gaps = np.diff(np.r_[ang, ang[0] + 2 * np.pi])
        span = 2 * np.pi - float(gaps.max())
        arc = float(np.sqrt(r2)) * span
        return min(ext_ax, arc) + spacing

    def _closed_width(self, m, press):
        """
        Breite der geschlossenen Kontaktzone einer Kontaktdefinition [mm]: Ausdehnung entlang der kurzen Hauptachse der
        geschlossenen Punkte (in der mittleren Tangentialebene), plus ein Punktabstand. Für Linien-/Hertz-Kontakte die
        Kontaktbreite 2b, für Kreisflächen der Durchmesser. NaN ohne geschlossene Punkte.
        """
        if not m.any():
            return float("nan")
        pm = press[m]
        closed = pm > 1e-3 * max(float(pm.max()), 1e-30)
        if not closed.any():
            return float("nan")
        X = self.xs[m][closed]
        a = self.area[m][closed]
        spacing = float(np.sqrt(np.mean(a)))
        if len(X) < 3:
            return spacing * len(X)
        N = self.n[m][closed]
        nm = N.mean(axis=0)
        if np.linalg.norm(nm) < RING_CURVED_NORMAL:             # um eine Achse gekrümmte Zone (Bolzen in Bohrung)
            w_ring = self._ring_width(X, N, spacing)
            if w_ring is not None:
                return w_ring
        nm /= max(np.linalg.norm(nm), 1e-30)
        Y = X - X.mean(axis=0)
        Y = Y - np.outer(Y @ nm, nm)                                   # in die Tangentialebene
        _, _, Vt = np.linalg.svd(Y, full_matrices=False)
        minor = Vt[1] if len(Vt) > 1 else Vt[0]                        # kurze Achse in der Ebene (Vt[2] ≈ Normale)
        c = Y @ minor
        return float(np.percentile(c, 99.5) - np.percentile(c, 0.5)) + spacing

    def summary(self):
        """Kräfte je Kontaktdefinition: Normalkraft (Summe der Kopplungskräfte, Druck > 0), Reib-/Schubkraft
        (Integral des Betrags der Schubspannung), geschlossene/gleitende Fläche, max. Kontaktdruck (interpoliert und
        roh)."""
        press, shear, gap, status = self.point_results()
        p_raw = self.raw_pressure()
        F = self._coupling_forces()
        Fn = np.einsum('ij,ij->i', F, self.c_n)                         # exakte Kraftsumme
        out = []
        for di, d in enumerate(self.defs):
            m = self.pdef == di
            mc = self.c_pdef == di
            a = self.area[m]
            out.append({"index": d["index"], "type": d["type"], "slave": d["slave"], "master": d["master"],
                        "normal_force": float(Fn[mc].sum()), "friction_force": float(np.linalg.norm((F[mc] - Fn[mc][:, None] * self.c_n[mc]).sum(axis=0))),
                        "shear_abs_force": float((shear[m] * a).sum()),
                        # EX3 (Entscheid): resultierende Kontaktkraft = Betrag der Vektorsumme der
                        # Kopplungskräfte (die Normalkraft oben ist die Summe der senkrechten Anteile)
                        "resultant_force": float(np.linalg.norm(F[mc].sum(axis=0))),
                        # geschlossen = Integrationspunkte mit (interpoliertem) Kontaktdruck
                        "area": float(a.sum()),
                        "closed_area": float(a[(press[m] > 1e-3 * max(press[m].max(), 1e-30))
                                               | ((self.normal_row[m] < 0) & (status[m] > 0))].sum()) if m.any() else 0.0,
                        "max_pressure": float(press[m].max()) if m.any() else 0.0,
                        "max_pressure_raw": float(p_raw[m].max()) if m.any() else 0.0,
                        # Breite der geschlossenen Zone [mm] – Warnung bei < 10 Voxeln (Ausbauplan 1.6)
                        "width": self._closed_width(m, press),
                        "sliding_area": float(a[status[m] == 2].sum())})
        return out

    def teilschritt_bild(self):
        """Großes Gleiten (KS7, Doku 25 § 19.10): Kurzbild des Kontakts nach einem Teilschritt je Kontaktdefinition mit großem
        Gleiten – tragende Kopplungspunkte (weicher Kontakt: Spalt ≤ EREIGNIS_SPALT·δ; unter kleiner Last sitzt der weiche Kontakt
        bei ≈ δ·ln(kδ/F) ≈ 5δ, P18), ihre Fläche, Normal- und
        Reibkraft, kraftgewichteter Ort auf Kontakt- und Gegenseite (Referenzlage) und mittlere Kontaktnormale. Grundlage der
        Ereignisliste (Kontaktbeginn, Flächenwechsel, Kontaktende) – Liste je Definition."""
        out = []
        if not self._gm or not self.n_rows:
            return out
        F = self._coupling_forces()
        Fn = np.einsum('ij,ij->i', F, self.c_n)
        g = self.g0 + self.s
        for d_ in self._gm:
            sel = np.where((self.c_pdef == d_) & (self.c_normal_row >= 0))[0]
            if not len(sel):
                continue
            rn = self.c_normal_row[sel]
            trag = self.active[rn] & (g[rn] <= EREIGNIS_SPALT * self.delta) & self.c_gepaart[sel]
            p = sel[trag]
            w = np.maximum(Fn[p], 0.0)
            ws = float(w.sum())
            if ws > 0.0:
                ort, ort_g = (w @ self.c_xs[p]) / ws, (w @ self.c_xm[p]) / ws
                nv = w @ self.c_n[p]
                nv = nv / max(float(np.linalg.norm(nv)), 1e-30)
            else:
                ort = ort_g = nv = None
            Ft = F[sel] - Fn[sel][:, None] * self.c_n[sel]
            d = self.defs[d_]
            out.append({"kontakt": int(d["index"]), "seite": int(d["slave"]), "gegen": int(d["master"]),
                        "punkte": int(len(p)), "flaeche": float(self.c_area[p].sum()),
                        "normalkraft": float(Fn[sel].sum()), "reibkraft": float(np.linalg.norm(Ft.sum(axis=0))),
                        "ort": None if ort is None else [float(v) for v in ort],
                        "ort_gegen": None if ort_g is None else [float(v) for v in ort_g],
                        "normale": None if nv is None else [float(v) for v in nv]})
        return out

    def _gross_integrationspunkte(self):
        """KT3: Integrationspunkte der Kontaktdefinitionen mit großem Gleiten (bool je Punkt)."""
        if not self._gm or not self.n_points or not getattr(self, "n_coupling", 0):
            return np.zeros(self.n_points, dtype=bool)
        return np.isin(self.pdef, np.fromiter(self._gm.keys(), dtype=np.int64))

    def punkte_gegenseite(self):
        """
        KT3 (N85, Doku 33 „## KT3“): Gegenpunkt und Kontaktnormale je Integrationspunkt nach dem AKTUELLEN Stand der Paarung.
        Beim großen Gleiten sucht schon der Aufbau und danach neu_paaren die Gegenpunkte je Kopplungspunkt (c_xm, c_em, c_Nm,
        c_n) neu; xm/n je Integrationspunkt blieben auf der Anfangspaarung stehen. Die Anzeige zeichnete den Druck der
        Gegenseite deshalb dort, wo die Fläche zu Beginn lag (P18-Schnapphaken: am unteren Radius der Hakenspitze, 1,7 mm
        neben der Berührung auf der Schräge). Gegenpunkt je Integrationspunkt = eigener Punkt + gewichteter Abstandsvektor
        Kontaktseite → Gegenseite seiner Kopplungspunkte. Ohne großes Gleiten unverändert xm/n.
        """
        sel = self._gross_integrationspunkte()
        if not sel.any():
            return self.xm, self.n
        xm, n = self.xm.copy(), self.n.copy()
        gw = self.gw[sel]
        rel = (self.c_xm - self.c_xs)[self.grp[sel]]                   # (p, 4, 3)
        xm[sel] = self.xs[sel] + np.einsum('pk,pkd->pd', gw, rel) / np.maximum(gw.sum(axis=1), 1e-300)[:, None]
        n[sel] = self.c_n[self.dom[sel]]
        return xm, n

    def nodal_field(self, values, n_nodes, cells_hexa):
        """Flächenwert je Punkt (z.B. Kontaktdruck) als Knotenfeld beider Seiten (flächengewichtet).
        KT3 (N85): die Gegenseite großen Gleitens über die AKTUELLEN Gegenelemente der Kopplungspunkte (c_em, c_Nm, wie die
        Zeilen der Rechnung), nicht über die Gegenelemente der Anfangspaarung."""
        values = np.asarray(values, dtype=np.float64)
        num = np.zeros(n_nodes)
        den = np.zeros(n_nodes)
        cells_hexa = np.asarray(cells_hexa, dtype=np.int64)
        gross = self._gross_integrationspunkte()
        alt = ~gross
        for elems, N, m in ((self.elem_s, self.Ns, None), (self.elem_m, self.Nm, alt)):
            if m is not None:
                elems, N, area, vals = elems[m], N[m], self.area[m], values[m]
            else:
                area, vals = self.area, values
            nodes = cells_hexa[elems]                          # (P, 8)
            wgt = N * area[:, None]
            np.add.at(num, nodes.ravel(), (wgt * vals[:, None]).ravel())
            np.add.at(den, nodes.ravel(), wgt.ravel())
        if gross.any():
            G = self.n_coupling
            wa = self.gw[gross] * self.area[gross][:, None]
            gi = self.grp[gross].ravel()
            A = np.bincount(gi, weights=wa.ravel(), minlength=G)
            V = np.bincount(gi, weights=(wa * values[gross][:, None]).ravel(), minlength=G)
            c = np.where((A > 0) & (self.c_em >= 0))[0]
            nodes = cells_hexa[self.c_em[c]]
            wgt = self.c_Nm[c] * A[c][:, None]
            np.add.at(num, nodes.ravel(), (wgt * (V[c] / A[c])[:, None]).ravel())
            np.add.at(den, nodes.ravel(), wgt.ravel())
        out = np.zeros(n_nodes)
        ok = den > 0
        out[ok] = num[ok] / den[ok]
        return out
