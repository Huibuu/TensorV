"""Exact-Rechnung (Doku 51): Tet10-Netz aus Gmsh, Rechenkern CalculiX `ccx` – beide als eigene Prozesse.

Bausteine (PR1, Architektur Doku 51 § 2):
    auftrag.py       Datenmodell „Auftrag“ (reine Daten, JSON), Übersetzungstabelle bc["art"] → CalculiX-Karte
    geometrie.py     Bauteile/Flächen aus der CAD-Datei in Programmreihenfolge (B-Rep, ohne Qt)
    inp_schreiben.py Auftrag + Netz → .inp je Lastfall
    ccx_lauf.py      Arbeitsordner, eigener Prozess (ccx, Vernetzer), Fortschritt, Abbruch, Zeitlimit, Fehlertexte
    frd_lesen.py     .frd/.dat → Felder je Lastfall und Schritt, PyVista-Netz, Ergebnisgrößen des Programms, Tet10-Sonde
    vernetzer.py     (PR2) eigener Prozess: B-Rep → Gmsh → Tet10 mit Flächengruppen, Netzgüte, Verbund (gemeinsames Netz)
    rechnung.py      (PR2) Ablauf Auftrag → Vernetzer → .inp → ccx → Ergebnis je Lastfall, Lagerreaktionen
Kein Modul dieses Pakets importiert Qt oder den GPU-Solver; Gmsh lädt nur der Vernetzer-Prozess.
Aufruf ohne Fenster: src.fem_api.praezise_rechnen(projekt, …).
"""
