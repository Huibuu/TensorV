# Hinweise zu Fremdsoftware (TensorV)

TensorV (Arbeitsname im Repository: FEM_Now) steht unter der **Apache License 2.0** (Datei [LICENSE](LICENSE), Entscheid N1,
Doku 50 § 5.1). Diese Datei nennt die Fremdbibliotheken, die das Programm benutzt oder beilegt, mit Version und Lizenz.
Sie wird von `tests/test_lizenzen.py` gegen `requirements.txt` geprüft (jedes dort fixierte Paket muss hier stehen).
Bewertung und Herkunft: [dokumentation/50_lizenzen.md](dokumentation/50_lizenzen.md) (Bestandsprüfung LZ3: § 7). Keine Rechtsberatung.
Haftungsausschluss für Simulationsergebnisse: [README.md](README.md) bzw. im Programm (Über TensorV und Lizenzen).

FEM_Now benutzt die folgenden Bibliotheken. Sie werden bei einer Installation per pip von ihren Projekten bezogen und
stehen unter ihren eigenen Lizenzen. Die Lizenztexte liegen in den `*.dist-info/licenses/`-Ordnern der installierten
Pakete.

## Laufzeit (direkt benutzt)

| Komponente | Version | Lizenz | Hinweis |
|---|---|---|---|
| Qt 6 (über PySide6, shiboken6) | 6.11.2 | LGPL-3.0 | dynamisch eingebunden, austauschbar; Quelltext: download.qt.io (Version 6.11.2) |
| Qt-Zusatzmodule (PySide6_Addons, u. a. Qt Charts, Qt Data Visualization) | 6.11.2 | teils nur GPL-3.0 | **nicht Teil des Programms:** `requirements.txt` nennt nur PySide6_Essentials; PySide6_Addons steht nur in `requirements-dev.txt` (Tests brauchen QtPdf, LGPL-3). Das Programm sperrt beim Start alle Qt-Module, die es frei nur unter GPL gibt (`src/qt_lizenz.py`; QtPy würde Qt Data Visualization sonst von selbst laden, LZ3). Bei einem Installationspaket weglassen |
| pyqtgraph | 0.14.0 | MIT (Copyright 2012 University of North Carolina at Chapel Hill, Luke Campagnola) | Diagramme; enthält die Farbkarten CET (Peter Kovesi, colorcet.com, CC BY 4.0) und viridis/magma/plasma/inferno/cividis (CC0), die wir nicht benutzen; Lizenztexte liegen in `pyqtgraph/colors/maps/` |
| XlsxWriter | 3.3.1 | BSD-2-Clause (Copyright (c) 2013-2026, John McNamara) | Excel-Export der Messwerte (.xlsx); reine Python-Bibliothek, nur Schreiben |
| python-pptx | 1.0.2 | MIT (Copyright (c) 2013 Steve Canny) | Bericht als PowerPoint; die mitgelieferte Vorlage `vorlagen/TensorV_Bericht.pptx` ist aus seiner Standardvorlage abgeleitet. Braucht lxml, Pillow, XlsxWriter, typing_extensions |
| lxml | 6.1.3 | BSD-3-Clause (Teile PSF-2.0) | XML-Verarbeitung für python-pptx. Das fertige Rad enthält **statisch eingebunden** libxml2, libxslt, libexslt (MIT), zlib (zlib-Lizenz) und **iconv (LGPL-2.1)**; Texte in `lxml-6.1.3.dist-info/licenses/LICENSES.txt`. Quelltext von lxml und den Beigaben: lxml.de bzw. pypi.org/project/lxml (Version 6.1.3) – damit lässt sich lxml mit geänderter iconv neu bauen |
| PySide6_Essentials / shiboken6 (Bindings; Sammelpaket PySide6 in der Entwicklungs-venv) | 6.11.2 | LGPL-3.0 | im Programmprozess nur QtCore, QtGui, QtWidgets, QtSvg, QtOpenGL, QtOpenGLWidgets, QtTest (geprüft in `tests/test_lizenzen.py`) |
| OpenCASCADE Technology (in cadquery-ocp-novtk) | 8.0 | LGPL-2.1 mit OCCT-Ausnahme | dynamisch eingebunden; Quelltext: Projektseite OpenCASCADE |
| OCP / cadquery-ocp-novtk | 8.0.1.0.0 | Apache-2.0 | |
| Beigaben zu OCP: FreeImage, freetype, OpenEXR/Imath, libpng, zlib, libjpeg, libtiff, libwebp, lcms2, OpenJPEG, OpenJPH, LibRaw, libdeflate, zstd, liblzma | – | FIPL bzw. GPL; FTL; BSD-3; libpng; zlib; IJG; libtiff; BSD-3; MIT; BSD-2; BSD-3; LGPL-2.1 oder CDDL-1.0; MIT; BSD; gemeinfrei | Lizenztexte fehlen im Rad – vor Weitergabe beschaffen |
| build123d | 0.13.0 | Apache-2.0 | NOTICE des Projekts beilegen |
| ocp_gordon, ocpsvg | 0.3.1, 0.7.0 | Apache-2.0 | |
| NVIDIA Warp (warp-lang) | 1.17.0 | Apache-2.0 | enthält NVIDIA NVRTC und libmathdx (NVIDIA-Softwarelizenz, CUDA-EULA), LLVM/Clang (Apache-2.0 mit LLVM-Ausnahme) und weitere Teile mit eigenen Texten |
| VTK | 9.7.1 | BSD-3-Clause | enthält Viskores (BSD), OpenXR-Loader (Apache-2.0) |
| PyVista, pyvistaqt, QtPy, scooby | 0.49.0, 0.13.1, 2.4.3, 0.12.0 | MIT | |
| NumPy | 2.5.3 | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0-1.0) | enthält OpenBLAS (BSD-3) und die gfortran-Laufzeit (GPL-3 mit GCC-Laufzeit-Ausnahme) |
| SciPy | 1.18.1 | BSD-3-Clause | enthält OpenBLAS (BSD-3) |
| psutil | 7.2.2 | BSD-3-Clause | |
| threadpoolctl | 3.7.0 | BSD-3-Clause | |
| Gmsh (Python-Paket `gmsh`) | 4.15.2 | GPL-2.0-or-later mit Ausnahme (Netgen, METIS, OpenCASCADE, ParaView) | läuft **nur in einem eigenen Prozess** (`python -m src.praezise.vernetzer`), Datenaustausch über Dateien; kein `import gmsh` im Programmprozess; Quelltext: gmsh.info (Version 4.15.2); Lizenztext `gmsh-4.15.2.dist-info` bzw. LICENSE.txt auf gmsh.info |

## Laufzeit (indirekt, Abhängigkeiten)

| Lizenz | Komponenten |
|---|---|
| MIT | attrs, charset-normalizer, dataclasses-json, Deprecated, docstring_parser, executing, ezdxf, fonttools, jedi, markdown-it-py, marshmallow, mdurl, mypy_extensions, narwhals, parso, platformdirs, pure_eval, pygltflib, pyparsing, pyvista-validation, rich, rich-rst, six, stack-data, svgelements, svgpathtools, svgwrite, trianglesolver, typing-inspect, urllib3, wcwidth |
| MIT-CMU | Pillow |
| BSD | cloudpickle, colorama, contourpy, cycler, idna, IPython, ipython_pygments_lexers, joblib, kiwisolver, lib3mf, matplotlib-inline, mpmath, pooch, prompt_toolkit, Pygments, scikit-learn, SymPy, traitlets, webcolors, wrapt |
| Apache-2.0 | anytree, asttokens, cyclopts, requests (mit NOTICE), threejs-materials, cadquery-ocp-proxy, packaging (oder BSD-2), python-dateutil (oder BSD) |
| PSF-2.0 / PSF-artig | typing_extensions, matplotlib (mit DejaVu- und STIX-Schriften) |
| MPL-2.0 | certifi |
| Apache-2.0 (laut Projektseite, 04.11.2026) | bd_materials 0.2.4 (Copyright 2026 Bernhard Walter, github.com/bernhard-42/bd_materials; Abhängigkeit von build123d; im Paket selbst steht keine Lizenzangabe, LICENSE-Datei liegt im Projekt-Repository; Lizenzen der enthaltenen Werkstoff-/Oberflächendaten nicht gesondert angegeben) |

## Eigene Prozesse (nicht im Programmprozess)

| Komponente | Lizenz | Hinweis |
|---|---|---|
| Gmsh | GPL-2.0-or-later mit Ausnahme | siehe Tabelle oben; bei einem Installationspaket GPL-Text, Lizenzdatei und Quellarchiv der Version beilegen |
| CalculiX ccx 2.23 (`ccx_static.exe` aus dem offiziellen Windows-Paket `calculix_2.23_4win.zip`, dhondt.de, SHA-256 Paket `87fc4e17…ec72e8`; Copyright 1998–2025 Guido Dhondt) | GPL-2.0-only | eigenes Programm, Datenaustausch über Dateien (Eingabedatei, Ergebnisdatei); wird nicht verändert; **wird nicht mitgeliefert:** der Anwender lädt die Datei auf Knopfdruck selbst beim Autor (Frage beim ersten Start, Hilfe → „Rechenkern einrichten …“; die Prüfsumme wird geprüft, Doku 50 § 7.8). Enthält statisch (Nachweis LZ3 aus den Zeichenketten der Datei, Doku 50 § 7.1): SPOOLES (gemeinfrei), PaStiX (LGPL-3), SCOTCH (CeCILL-C), METIS 5 mit GKlib (Apache-2.0), TAUCS mit AMD/COLAMD/GENMMD (freizügige Lizenzen der Urheber, Hinweispflicht), ARPACK-ng 3.9.1 (BSD-3), OpenBLAS mit LAPACK (BSD-3), hwloc (BSD-3), GCC-15.2-Laufzeit libgfortran/libgomp (GPL-3 mit GCC-Laufzeit-Ausnahme 3.1), mingw-w64 winpthreads (MIT/BSD-3); kein MKL, kein StarPU, kein GLPK. Bei einem Installationspaket: GPL-2-Text, Lizenztexte der enthaltenen Teile und Quellarchiv der Version beilegen (offene Frage LGPL-3/GPL-2: Doku 50 § 2.2b, Entscheid § 7.7); Quelltext: dhondt.de/ccx_2.23.src.tar.bz2 |

## Nur für die automatischen Tests (nicht im Programm, nicht weitergegeben)

GitHub-Aktionen `actions/checkout`, `actions/setup-python`, `actions/upload-artifact`, `mamba-org/setup-micromamba` (alle MIT);
CalculiX 2.23 aus conda-forge (GPL-2.0-only, nur im Testlauf als eigener Prozess; ohne PaStiX → Löser SPOOLES einkernig). Wird nicht weitergegeben (Doku 50 § 7.6).

## Bezugsquellen des Quelltexts (GPL/LGPL-Teile)

| Teil | Lizenz | Quelltext |
|---|---|---|
| Qt 6.11.2 (PySide6) | LGPL-3.0 | download.qt.io (Version 6.11.2); die Qt-Bibliotheken sind als eigene DLLs austauschbar |
| OpenCASCADE Technology 8.0 | LGPL-2.1 mit OCCT-Ausnahme | opencascade.com / github.com/Open-Cascade-SAS/OCCT |
| Gmsh 4.15.2 | GPL-2.0-or-later mit Ausnahme | gmsh.info |
| CalculiX 2.23 | GPL-2.0-only | dhondt.de/ccx_2.23.src.tar.bz2 (SHA-256 `9c88385c…d6e7`) |
| PaStiX, SCOTCH (statisch in `ccx_static.exe`) | LGPL-3 bzw. CeCILL-C | Quellen wie im CalculiX-Quellpaket angegeben (PaStiX4CalculiX), gitlab.inria.fr/scotch/scotch |
| GCC-Laufzeit 15.2 (statisch in `ccx_static.exe`) | GPL-3 mit GCC-Laufzeit-Ausnahme 3.1 | gcc.gnu.org (Ausnahme: kein Quelltext für das Gesamtprogramm nötig) |
| gfortran-Laufzeit (in NumPy/SciPy) | GPL-3 mit GCC-Laufzeit-Ausnahme | gcc.gnu.org |

## Lizenztexte

- **Eigene Lizenz (Apache-2.0):** Datei `LICENSE`. Dieselbe Lizenz gilt für build123d, OCP, ocp_gordon, ocpsvg und Warp.
- **Alle übrigen Pakete:** Der vollständige Lizenztext liegt im Ordner `<Paket>-<Version>.dist-info/licenses/` des
  installierten Pakets (venv) und wird bei einem Installationspaket unverändert mitgeliefert. Dort steht auch der
  Urheberrechtsvermerk des jeweiligen Projekts, den wir nicht abschreiben.
- **MIT, BSD-3-Clause, PSF-2.0, MPL-2.0, LGPL, GPL:** die Standardtexte (opensource.org, gnu.org, python.org, mozilla.org/MPL/2.0)
  gelten in der Fassung, die das jeweilige Paket mitbringt.
- `bd_materials`: Apache-2.0 laut Projektseite; bei einem Installationspaket die LICENSE-Datei des Projekts mitliefern.

## Daten

| Daten | Herkunft | Lizenz |
|---|---|---|
| `src/data/werkstoffe.json` | eigene Zusammenstellung von Richtwerten mit Quellenangabe je Wert (Normen, Taschenbücher) | Einzelwerte sind Tatsachen; keine ganzen Tabellen übernommen (Doku 50 § 4) |
| `beispiele/` (Kragbalken, Lochplatte, Kühlkörper, Topologie-Kragträger) | selbst erzeugt (build123d/OpenCASCADE) | Lizenz von TensorV |
| `beispiele/komplex/Testfile_Komplex_model.stp` (Flügelmutter) | vom Nutzer selbst gezeichnet (Angabe des Nutzers, 15.11.2026) | Lizenz von TensorV |
| `validation/cases/*.stp`, `tests/praezise_zugstab.*` | selbst erzeugt (build123d) bzw. Ausgabe einer eigenen CalculiX-Rechnung | Lizenz von TensorV; Sollwerte aus Literatur mit Quellenangabe |
| Icons (`src/ui/icons.py`) | eigene SVG-Grundformen im Code | Lizenz von TensorV |
