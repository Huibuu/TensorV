"""
Ergebnisart in zwei Stufen (ab v3.8.0, dokumentation/34_ui.md § 4): Gruppe (Spannung, Dehnung, …) und Größe
(Von-Mises, Worst Principal, …). Die vollständigen Namen ("Spannung Von-Mises (MPa)") bleiben die Schlüssel der
Punktfelder; die beiden Auswahllisten werden aus ihnen abgeleitet.
"""
import re

# (Gruppe, Präfixe der vollständigen Namen) – Reihenfolge = Reihenfolge in der Auswahl
GROUPS = [
    ("Verschiebung", ("Verschiebung", "Verdrehung")),
    ("Spannung", ("Spannung ", "Hauptspannung ", "Vergleichsspannung ")),
    ("Dehnung", ("Dehnung ", "Hauptdehnung ")),
    ("Kontakt", ("Kontakt",)),
    ("Festigkeit", ("Sicherheit", "Auslastung")),
    ("Unsicherheit", ("Spannungsunsicherheit",)),
    ("Temperatur", ("Temperatur", "Wärmestrom")),          # TM2: Temperatur, ΔT, Gefälle, Wärmestromdichte
]
# gebräuchliche Größen zuerst (der Rest in der Reihenfolge der Ergebnisliste)
_FIRST = ["Von-Mises", "Worst Principal", "GDH", "S1", "S2", "S3", "E1", "E2", "E3"]

# Anzeigenamen der Größen (zweite Liste); alles andere: Name ohne Gruppenwort und ohne Einheit
_SHORT = {
    "Verschiebung (mm)": "Betrag",
    "Verschiebung X (mm)": "X-Richtung",
    "Verschiebung Y (mm)": "Y-Richtung",
    "Verschiebung Z (mm)": "Z-Richtung",
    "Verdrehung (°)": "Verdrehung um Achse (°)",
    "Vergleichsspannung GDH (MPa)": "Größte Dehnung (GDH)",
    "Hauptspannung S1 (MPa)": "S1 (größte Hauptspannung)",
    "Hauptspannung S2 (MPa)": "S2 (mittlere Hauptspannung)",
    "Hauptspannung S3 (MPa)": "S3 (kleinste Hauptspannung)",
    "Hauptdehnung E1 (%)": "E1 (größte Hauptdehnung)",
    "Hauptdehnung E2 (%)": "E2 (mittlere Hauptdehnung)",
    "Hauptdehnung E3 (%)": "E3 (kleinste Hauptdehnung)",
    "Sicherheit gegen Fließen (-)": "Sicherheit gegen Fließen (Re/σ_vM)",
    "Auslastung (%)": "Auslastung (σ_vM/Re)",
    "Kontaktdruck (MPa)": "Druck",
    "Kontaktdruck roh (MPa)": "Druck roh",
    "Kontakt-Reibspannung (MPa)": "Reibspannung",
    "Kontaktspalt (mm)": "Spalt",
    "Kontaktstatus": "Status (offen / haftet / gleitet)",
    "Spannungsunsicherheit (MPa)": "absolut",
    "Spannungsunsicherheit (%)": "relativ",
    "Temperatur (°C)": "Temperatur (°C)",
    "Temperaturänderung ΔT (K)": "Änderung ΔT gegen Bezug (K)",
    "Temperaturgefälle (K/mm)": "Gefälle (K/mm)",
    "Wärmestromdichte (W/m²)": "Wärmestromdichte Betrag (W/m²)",
    "Wärmestromdichte X (W/m²)": "Wärmestromdichte X (W/m²)",
    "Wärmestromdichte Y (W/m²)": "Wärmestromdichte Y (W/m²)",
    "Wärmestromdichte Z (W/m²)": "Wärmestromdichte Z (W/m²)",
}


def group_of(name):
    for g, prefixes in GROUPS:
        if any(str(name).startswith(p) for p in prefixes):
            return g
    return "Weitere"


def unit_of(name):
    """Einheit im Namen, im gewählten Einheitensystem (F16): 'Spannung … (MPa)' → 'GPa', wenn GPa gewählt ist."""
    from src import units as UN
    return UN.feld_einheit(name)


def short_name(name):
    if name in _SHORT:
        return _SHORT[name]
    s = re.sub(r"\s*\([^)]*\)\s*$", "", str(name))
    for p in ("Hauptspannung ", "Vergleichsspannung ", "Spannung ", "Hauptdehnung ", "Dehnung "):
        if s.startswith(p):
            return s[len(p):]
    return s


def group_label(group, names):
    """Gruppe mit Einheit, wenn alle Größen dieselbe haben: 'Spannung (MPa)'."""
    units = {unit_of(n) for n in names}
    return f"{group} ({units.pop()})" if len(units) == 1 and "" not in units else group


def structure(full_names):
    """
    full_names: verfügbare Ergebnisarten (Reihenfolge der bisherigen Liste).
    Rückgabe: Liste [(Gruppe, Gruppenbeschriftung, [(Anzeigename, vollständiger Name), …]), …] ohne leere Gruppen.
    """
    by_group = {}
    for n in full_names:
        by_group.setdefault(group_of(n), []).append(n)
    out = []
    for g in [g for g, _ in GROUPS] + ["Weitere"]:
        names = by_group.get(g)
        if not names:
            continue

        def rank(n):
            s = short_name(n)
            for i, f in enumerate(_FIRST):
                if s.startswith(f):
                    return i
            return len(_FIRST) + names.index(n)
        names = sorted(names, key=rank)
        out.append((g, group_label(g, names), [(short_name(n), n) for n in names]))
    return out
