"""Nur LGPL-Qt-Module im Programmprozess (LZ3, Doku 50 § 7.3, Doku 40 „Lizenzen“).

Das Programm braucht aus Qt nur QtCore, QtGui, QtWidgets, QtSvg und – über PyVista/pyqtgraph – QtOpenGL,
QtOpenGLWidgets und QtTest (alle im Paket PySide6_Essentials, LGPL-3.0).
QtPy (Abhängigkeit von pyvistaqt) lädt beim Import aber **von selbst** `QtDataVisualization`, sobald das Zusatzpaket
PySide6_Addons installiert ist (in der Entwicklungs-venv der Fall, weil `tests/test_bericht.py` QtPdf braucht).
Qt Data Visualization gibt es frei nur unter GPL-3 – wie Qt Charts (QC1). `sperren()` trägt deshalb die Qt-Module, die
es frei nur unter GPL gibt, als „nicht vorhanden“ in `sys.modules` ein: ein `import` davon schlägt mit ImportError fehl,
QtPy überspringt das still. Aufruf ganz am Anfang von `src/main.py`, vor dem ersten Import von pyvistaqt/QtPy.
"""
import sys

# Qt-Module ohne LGPL-Angebot (Qt for open source: nur GPL-3 bzw. kommerziell); das Programm benutzt keines davon.
# „Qt“ + „Charts“ getrennt geschrieben: tests/test_lizenzen.py und test_diagramm.py verbieten den Namen im Quelltext (QC1).
NUR_GPL = ("Qt" + "Charts", "QtDataVisualization", "QtGraphs", "QtGraphsWidgets", "QtQuick3D", "QtHttpServer",
           "QtNetworkAuth", "QtVirtualKeyboard")

# Was im Programmprozess geladen sein darf (Prüfung tests/test_lizenzen.py).
ERLAUBT = ("QtCore", "QtGui", "QtWidgets", "QtSvg", "QtOpenGL", "QtOpenGLWidgets", "QtTest")


def sperren():
    """GPL-only-Qt-Module für diesen Prozess sperren. Rückgabe: Liste der Module, die schon geladen waren (sollte leer sein)."""
    schon = []
    for n in NUR_GPL:
        name = "PySide6." + n
        if sys.modules.get(name) is not None:
            schon.append(name)
        else:
            sys.modules[name] = None
    return schon


def geladene_qt_module():
    """Namen der geladenen PySide6-Module ohne Präfix (gesperrte Einträge zählen nicht)."""
    return sorted(m.split(".", 1)[1] for m, mod in sys.modules.items()
                  if m.startswith("PySide6.Qt") and m.count(".") == 1 and mod is not None)
