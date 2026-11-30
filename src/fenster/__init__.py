"""Teile des Hauptfensters (N3, ab v4.3.0): Mixin-Klassen, die `src/main.py` zu `MainWindow` zusammensetzt.

Die Methoden wurden wörtlich aus `main.py` verschoben (keine Logik geändert). Module-weite Hilfsfunktionen, die
mehrere Teile brauchen, liegen in `hilfen.py` (damit kein Importzyklus mit `main` entsteht); `main` importiert sie
wieder, die Namen bleiben dort verfügbar.
"""
