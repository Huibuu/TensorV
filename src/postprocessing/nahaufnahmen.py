"""Nahaufnahmen der kritischen Stellen für Sicherheit und Kontaktdruck (BF4, v5.3.128; Anwenderwunsch), wie bei der
Vergleichsspannung nach von Mises. Gemeinsam für PDF-Bericht und PowerPoint: beide holen ihre Bilder über `bericht.bilder`,
das hier `stellen` und `erzeuge` aufruft.

Bildnamen (mit dem Präfix des Lastfalls): `sf_krit_uebersicht`, `sf_krit_<n>` (Sicherheit), `kd_krit_uebersicht`, `kd_krit_<n>`
(Kontaktdruck). Die Stellen (Nr., Wert, Ort, Bauteil …) liefert `stellen`; `bericht.sammle` legt sie unter
`daten["kritisch_zusatz"]` ab, `bericht.bilder(..., hots_out=h)` zusätzlich unter `h["sf"]` und `h["kd"]`.

Der Kontaktdruck liegt auf Flächen, die das Gegenstück verdeckt: Übersicht und Nahaufnahmen zeigen deshalb das Bauteil der
Stelle allein, die übrigen durchsichtig (`trennen`, aufgerufen aus `bericht._ergebnis_zeigen`)."""
import numpy as np

from src.postprocessing.festigkeit_felder import SAFETY_NAME

KONTAKTDRUCK = "Kontaktdruck (MPa)"
ARTEN = (("sf", SAFETY_NAME), ("kd", KONTAKTDRUCK))


def stellen(fenster):
    """{"sf": [...], "kd": [...]} – kritische Stellen wie `bericht._hotspots`; leere Liste, wenn die Größe fehlt oder nichts
    zu zeigen ist (kein Festigkeitskennwert, kein Kontaktdruck)."""
    from src.postprocessing import bericht as B
    out = {}
    for kurz, feld in ARTEN:
        try:
            out[kurz] = B._hotspots(fenster, feld=feld)
        except Exception as e:                                   # noqa: BLE001 – Zusatzbilder, der Bericht entsteht trotzdem
            print(f"Nahaufnahmen {kurz}: Stellen nicht ermittelt: {e}")
            out[kurz] = []
    return out


def erzeuge(pl, fenster, praefix, groesse, klein, fertig, hots):
    """Übersicht mit Rahmen und Nahaufnahmen je Art in den Offscreen-Plotter von `bericht.bilder` zeichnen und speichern."""
    from src.postprocessing import bericht as B
    for kurz, feld in ARTEN:
        if hots.get(kurz):
            B._krit_aufnahmen(pl, fenster, feld, hots[kurz], f"{praefix}{kurz}_", groesse, klein, fertig)


def trennen(netz, teil_je_punkt, teil):
    """(Netz des Bauteils `teil`, Netz der übrigen) aus der Ergebnisfläche; ohne Bauteilangabe oder bei nur einem Bauteil
    (netz, None)."""
    if teil is None or teil_je_punkt is None or len(teil_je_punkt) != netz.n_points:
        return netz, None
    wahl = np.asarray(teil_je_punkt) == teil
    if not wahl.any() or wahl.all():
        return netz, None
    eigen = netz.extract_points(wahl, adjacent_cells=False).extract_surface()
    if not eigen.n_cells:
        return netz, None
    return eigen, netz.extract_points(~wahl, adjacent_cells=False).extract_surface()
