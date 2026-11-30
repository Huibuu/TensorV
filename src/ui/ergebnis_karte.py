"""Ergebniskarte (UA4, U47, Plan A.7 Vorschlag 4; seit UX1 als Eintrag in der Ergebnisliste statt Popup): Kurzfassung nach der Rechnung – Ampel, größte
Vergleichsspannung, kleinste Sicherheit, größte Verschiebung, Rechenzeit; alles Weitere hinter „Details“."""
AMPEL_FARBE = {"gruen": "#2e9e4f", "gelb": "#e0a800", "rot": "#d6372f", None: "#9e9e9e"}
AMPEL_TEXT = {"gruen": "ausreichend sicher", "gelb": "knapp", "rot": "Streckgrenze überschritten", None: "Rechnung fertig – keine Streckgrenze hinterlegt"}


# EA1 (N67/N72): Ergebnisliste und Hinweise nennen den größten Knotenwert, das Fähnchen im Bild den Wert auf der Oberfläche
KNOTEN_HINWEIS = " (Knotenwert; das Fähnchen im Bild zeigt den Oberflächenwert, er kann leicht abweichen)"


def gesamturteil(ampel, grenzen=None, nicht_bewertet=None, teilweise=False):
    """EA1 (N76): Gesamturteil aus ALLEN Bauteilen und Grenzwerten – (Stufe, Kopftext). `ampel` ist die Stufe der Sicherheit
    gegen Fließen (nur Bauteile mit Streckgrenze) oder None; `grenzen` = überschrittene Werkstoff-Temperaturgrenzen
    ([{bauteil, t_max, t_max_zul}]); `nicht_bewertet` = Namen der Bauteile ohne Streckgrenze. Eine überschrittene Grenze
    macht das Urteil nie grün; Bauteile ohne Kennwert stehen als „nicht bewertet“ im Kopf statt stillschweigend grün."""
    grenzen = list(grenzen or [])
    nb = [str(n) for n in (nicht_bewertet or [])]
    zusatz = " – Teilergebnis" if teilweise else ""
    if grenzen:
        if ampel == "rot":
            return "rot", "Streckgrenze und Werkstoffgrenze überschritten" + zusatz
        return "rot", "Werkstoffgrenze überschritten (Temperatur)" + zusatz
    kopf = AMPEL_TEXT[ampel]
    if ampel is not None and nb:
        kopf += " (nicht bewertet: " + ", ".join(nb) + ")"
    return ampel, kopf + zusatz


def karte_zeilen(vm, sicherheit, bauteil, verschiebung, dauer_s, ampel, einheit_s="MPa", einheit_l="mm", teilweise=False,
                 grenzen=None, nicht_bewertet=None):
    """(Kopfzeile, [3 Zeilen]) als Text; Zahlen schon formatiert übergeben (`vm`, `verschiebung` als Text mit Einheit).
    `sicherheit` Zahl oder None, `ampel` "gruen"/"gelb"/"rot"/None."""
    kopf = gesamturteil(ampel, grenzen, nicht_bewertet, teilweise)[1]
    if sicherheit is not None:
        z2 = f"Kleinste Sicherheit gegen Fließen: {sicherheit:.2f}".replace(".", ",") + (f" ({bauteil})" if bauteil else "")
    else:
        z2 = "Kleinste Sicherheit: nicht bestimmt (Streckgrenze im Werkstoff eintragen)"
    z3 = f"Größte Verschiebung: {verschiebung}"
    if dauer_s is not None:
        z3 += f" · Rechenzeit {dauer_s:.1f} s".replace(".", ",")
    zeilen = [f"Größte Vergleichsspannung (Von-Mises): {vm}" + KNOTEN_HINWEIS, z2, z3]
    for g in grenzen or []:
        zeilen.append(f"Werkstoffgrenze: „{g['bauteil']}“ erreicht {g['t_max']:.1f} °C, zulässig {g['t_max_zul']:.1f} °C".replace(".", ",") + KNOTEN_HINWEIS)
    if nicht_bewertet and ampel is not None:
        zeilen.append("Nicht bewertet (keine Streckgrenze hinterlegt): " + ", ".join(str(n) for n in nicht_bewertet))
    return kopf, zeilen
