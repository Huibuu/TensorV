"""MS2 (Anwenderwunsch, Doku 11 § 10): Materialstudie – Werkstoff je Lastfall und Bauteil.

Reine Datenlogik (ohne Qt). Der Werkstoffe-Reiter legt den Grundwerkstoff je Bauteil fest (`material`, `part_materials`);
ein Lastfall kann ihn je Bauteil überschreiben. Die Tabelle steht im Projekt unter „load_case_materials“:

    {"<Lastfall>": {"<Bauteil-Index>": {Werkstoff-Dict wie part_materials}}}

Fehlt ein Eintrag, gilt im Lastfall der Grundwerkstoff („wie Grundwerkstoff“). Altprojekte haben den Schlüssel nicht und
rechnen unverändert. Rapid und Exact rechnen jeden Lastfall mit seinen Werkstoffen (Rapid: eigene Steifigkeit/Multigrid je
Werkstoffsatz; Exact: eigene CalculiX-Rechnung je Lastfall, Doku 51)."""
import copy
import json

SCHLUESSEL = "load_case_materials"


def bereinigt(tab, n_teile=None):
    """Tabelle in Normalform: Schlüssel als Text, leere Einträge entfernt, Bauteile ≥ n_teile verworfen (None = alle
    behalten). Werkstoffe als tiefe Kopie."""
    out = {}
    for k, je in (tab or {}).items():
        try:
            k_ = str(int(k))
        except (TypeError, ValueError):
            continue
        z = {}
        for i, m in (je or {}).items():
            try:
                i_ = int(i)
            except (TypeError, ValueError):
                continue
            if m and isinstance(m, dict) and (n_teile is None or 0 <= i_ < int(n_teile)):
                z[str(i_)] = copy.deepcopy(dict(m))
        if z:
            out[k_] = z
    return out


def eintrag(tab, k, i):
    """Werkstoff des Bauteils i im Lastfall k aus der Tabelle oder None („wie Grundwerkstoff“)."""
    return ((tab or {}).get(str(int(k))) or {}).get(str(int(i)))


def hat_eigene(tab, k=None):
    """Hat der Lastfall k (None: irgendein Lastfall) einen eigenen Werkstoff?"""
    if k is None:
        return any(bool(v) for v in (tab or {}).values())
    return bool((tab or {}).get(str(int(k))))


def wirksam(material, part_materials, n_teile, tab, k):
    """Werkstoffe für die Rechnung des Lastfalls k: (Grundwerkstoff, Liste je Bauteil – None = Grundwerkstoff), wie der
    Rapid-Löser sie erwartet. Ein Modell ohne Bauteilliste (n_teile 0) hat nur den Grundwerkstoff; ein Eintrag für
    Bauteil 0 ersetzt ihn dann."""
    pm = part_materials or {}
    if not n_teile:
        e = eintrag(tab, k, 0) if k is not None else None
        return (dict(e) if e else material), []
    liste = []
    for i in range(int(n_teile)):
        e = eintrag(tab, k, i) if k is not None else None
        liste.append(dict(e) if e else pm.get(i))
    return material, liste


def ohne_lastfall(tab, k):
    """Tabelle nach dem Entfernen von Lastfall k: höhere Lastfälle rücken nach (wie die Lastfalltabelle, N80)."""
    k = int(k)
    return {str(int(j) - (1 if int(j) > k else 0)): v for j, v in (tab or {}).items() if int(j) != k}


def bauteile_umnummern(tab, neu_nr):
    """Bauteile umnummern (Bauteil gelöscht): neu_nr {alter Index: neuer Index}; fehlende Bauteile fallen weg."""
    out = {}
    for k, je in (tab or {}).items():
        z = {str(neu_nr[int(i)]): m for i, m in (je or {}).items() if int(i) in neu_nr}
        if z:
            out[k] = z
    return out


def name(m):
    """Kurzer Anzeigename eines Werkstoffs: Name aus der Liste (bib_name), sonst „starr“ bzw. „E = … MPa“."""
    m = m or {}
    if m.get("bib_name"):
        return str(m["bib_name"])
    if m.get("starr"):
        return "starr"
    try:
        return f"E = {float(m.get('E')):g} MPa"
    except (TypeError, ValueError):
        return "Werkstoff"


def kurzname(m):
    """Kürzer für Lastfall-Namen und den Modellbaum, aber eindeutig: Steht vor der Klammer schon ein Kurzzeichen mit Ziffer
    („PA6 (Polyamid 6)“, „PA66-GF30 (…)“), nur das Kurzzeichen; sonst Name mit Zusatz ohne Klammer („Baustahl (S235JR)“ →
    „Baustahl S235JR“, „Aluminium (Hochfest 7075)“ → „Aluminium Hochfest 7075“), „(Standard)“ entfällt."""
    n = name(m)
    if " (" not in n or n.startswith("E =") or not n.endswith(")"):
        return n
    vor, zusatz = n.split(" (", 1)
    zusatz = zusatz[:-1].strip()
    if any(c.isdigit() for c in vor) or zusatz.lower() == "standard":
        return vor.strip()
    return f"{vor.strip()} {zusatz}"


_RECHENWERTE = ("E", "nu", "rho", "Re", "Rm", "sprod", "alpha", "lam", "c", "t_max", "starr", "verhalten", "kennlinie",
                "verfestigung", "hyper_modell", "hyper_parameter", "temperatur_daten", "temperatur", "zustand")


def gleich(a, b):
    """Zwei Werkstoffe rechnerisch gleich? Verglichen werden nur die Werte, die in die Rechnung oder Bewertung eingehen
    (nicht Name, Gruppe, Quellenangaben): ein Projektwerkstoff ohne Namen mit den Werten von Baustahl ist gleich „Baustahl“
    aus der Liste (Prüfbaugruppe, MS2 Doku 33 Nr. 12). Fehlendes „verhalten“ = linear."""
    def kern(m):
        m = dict(m or {})
        m.setdefault("verhalten", "linear")
        out = {}
        for k in _RECHENWERTE:
            v = m.get(k)
            if v in (None, "", False, [], {}):
                continue
            out[k] = round(float(v), 9) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
        if out.get("verhalten") == "linear":                 # Zusatzdaten ohne Wirkung bei linearem Verhalten
            for k in ("kennlinie", "verfestigung", "hyper_modell", "hyper_parameter"):
                out.pop(k, None)
        return json.dumps(out, sort_keys=True, default=str)
    return kern(a) == kern(b)


def signatur(material, liste):
    """Prüfsumme eines Werkstoffsatzes (Zwischenspeicher je Werkstoffsatz, nie vermischen)."""
    return json.dumps([material or {}, [m or {} for m in liste]], sort_keys=True, default=str)


def lastfall_text(tab, k, teilnamen):
    """Text „Werkstoff: PA6“ bzw. „Werkstoff: Teil A PA6, Teil B Alu“ für die Lastfälle mit eigenem Werkstoff ('' ohne)."""
    je = (tab or {}).get(str(int(k))) or {}
    if not je:
        return ""
    teile = []
    for i in sorted(int(x) for x in je):
        m = je[str(i)]
        if len(teilnamen) > 1:
            n = teilnamen[i] if 0 <= i < len(teilnamen) else f"Bauteil {i + 1}"
            teile.append(f"{n} {kurzname(m)}")
        else:
            teile.append(kurzname(m))
    return "Werkstoff: " + ", ".join(teile)


def masse_kg(volumen_mm3, m):
    """Masse in kg aus Volumen (mm³) und Dichte (g/cm³); None ohne Dichte oder bei starrem Werkstoff."""
    try:
        if m.get("starr") or not m.get("rho") or not volumen_mm3:
            return None
        return float(volumen_mm3) * float(m["rho"]) * 1e-6
    except (TypeError, ValueError, AttributeError):
        return None
