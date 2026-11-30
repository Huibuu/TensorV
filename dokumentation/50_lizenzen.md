# 50 – Lizenzen: Bestand, Pflichten, Empfehlung (LZ1, 26.10.2026)

> **Keine Rechtsberatung.** Gesichert ist, was aus den Paketdaten der venv, den Lizenztexten und den Projektseiten
> stammt (Spalte „Quelle“). Alles mit **Einschätzung** markierte ist eine begründete Lesart, keine Rechtsauskunft.
> Vor einem Verkauf oder einer geschlossenen Weitergabe: Fachanwalt für IT-/Urheberrecht fragen.

Fragen des Nutzers:
1. Welche Module müssen unter welcher Lizenz veröffentlicht werden?
2. Müssen wir aus Lizenzgründen überhaupt alles so veröffentlichen?

**Kurzantwort:**
- **Nein**, aus Lizenzgründen muss heute nichts von unserem Code veröffentlicht werden, solange wir nur den Quelltext
  verteilen und die Anwender selbst per pip installieren (Fall a).
- Eine Pflicht zur Offenlegung entsteht erst, wenn wir ein **fertiges Paket mit beigelegten Bibliotheken** weitergeben
  (Fall b/c). Auch dann gilt sie nur für **GPL-Teile im selben Prozess**. **Qt Charts** war die einzige solche Stelle und
  ist seit **QC1 (v5.0.0)** ersetzt (pyqtgraph, MIT, § 2.3); geplant ist noch **Gmsh, falls im selben Prozess**.
- **CalculiX** als eigener Prozess über Dateien verpflichtet nur zu Lizenztext und Quelltext von CalculiX selbst.
- Heute fehlt eine `LICENSE`. Das ist unkritisch, solange das Repository **privat** ist (Stand 26.10.: GitHub `PRIVATE`,
  keine Forks). Vor einer Veröffentlichung muss sie angelegt werden, sonst darf niemand außer dem Urheber den Code nutzen.
- **Entscheid N1 (Nutzer, 26.10.2026): siehe § 5.1.**
- **Bestandsprüfung und Haftungsausschluss (LZ3, 15.11.2026): siehe § 7.**

## 1. Bestand der venv (Python 3.12, `importlib.metadata`, 26.10.2026)

### 1.1 Direkt vom Programm benutzt (Importe in `src/`)

| Paket | Version | Lizenz | Benutzt in `src/` | Mitgelieferte Fremdbibliotheken (Binärdateien im Rad) |
|---|---|---|---|---|
| PySide6 / PySide6_Essentials / shiboken6 | 6.11.2 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | QtWidgets, QtCore, QtGui, QtSvg | Qt 6 (`Qt6Core.dll` …): LGPL-3 |
| PySide6_Addons | 6.11.2 | wie oben (Binding) | **seit QC1 (v5.0.0) kein Modul mehr**; vorher QtCharts in 5 Dateien (`fenster/auswertung.py`, `fenster/konvergenz_dialog.py`, `fenster/submodell.py`, `postprocessing/path_chart.py`, `progress_window.py`) | enthält `Qt6Charts.dll` (nur GPL-3.0 oder kommerziell), wird aber nicht mehr geladen; `src/` braucht aus Addons nichts mehr (nur `tests/test_bericht.py` liest mit QtPdf ein PDF), bei einem Installationspaket **PySide6_Addons weglassen** |
| **pyqtgraph** (neu seit QC1) | 0.14.0 | MIT (Copyright 2012 University of North Carolina at Chapel Hill, Luke Campagnola) | `ui/diagramm.py` (alle Diagramme) | reine Python-Bibliothek (7,6 MB), hängt nur an NumPy und colorama (BSD). Enthält Daten: Farbkarten **CET** (Peter Kovesi, **CC BY 4.0**, Namensnennung) und viridis/magma/plasma/inferno/cividis (CC0) unter `pyqtgraph/colors/maps/` – wir benutzen sie nicht, sie liegen aber im Paket; CC-BY-Text liegt dabei |
| **XlsxWriter** (neu seit ME1, v5.3.83) | 3.3.1 | BSD-2-Clause (Copyright 2013-2026 John McNamara) | `postprocessing/messreihe.py` (Excel-Datei .xlsx der Messwerte, mit eingebauten Diagrammen) | reine Python-Bibliothek ohne weitere Abhängigkeiten, nur Schreiben (kein Lesen), keine Daten/Icons; Lizenz-Text liegt im Rad (`licenses/LICENSE.txt`); Regel „im Programmprozess nur MIT/BSD/Apache/PSF/MPL/LGPL“ erfüllt |
| cadquery-ocp-novtk (OCP) | 8.0.1.0.0 | Apache-2.0 (Binding) | `OCP.*` (BRep, TopoDS, …) | **OpenCASCADE 8.0** (`TK*.dll`): LGPL-2.1 mit OCCT-Ausnahme; dazu FreeImage (FIPL oder GPL), freetype (FTL oder GPL-2), OpenEXR/Imath (BSD-3), libpng, zlib, jpeg (IJG), libtiff, libwebp (BSD-3), lcms2 (MIT), openjp2/openjph (BSD), LibRaw `raw.dll` (LGPL-2.1 oder CDDL-1.0), deflate/zstd (MIT/BSD), liblzma (gemeinfrei), MSVC-Laufzeit. **Kein Lizenztext im Rad** – beim Beilegen selbst ergänzen |
| build123d | 0.13.0 | Apache-2.0 (+ NOTICE) | Geometrie, Import | – |
| **python-pptx** (neu seit PP1, v5.3.112) | 1.0.2 | MIT (Copyright 2013 Steve Canny) | `bericht_pptx.py` (Bericht als PowerPoint), `vorlagen/erzeuge_vorlage.py`; Vorlage aus seiner Standardvorlage abgeleitet | reine Python-Bibliothek; Lizenztext `python_pptx-1.0.2.dist-info/LICENSE`; braucht lxml, Pillow, XlsxWriter, typing_extensions |
| **lxml** (neu seit PP1, v5.3.112; über python-pptx) | 6.1.3 | BSD-3-Clause (Teile PSF-2.0) | indirekt | statisch in `etree.pyd`/`objectify.pyd`: libxml2 2.11.9, libxslt 1.1.45, libexslt (MIT), zlib, **iconv (LGPL-2.1)**. Abweichung von „LGPL nur als austauschbare DLL“: Austausch nur durch Neubau von lxml (quelloffen, BSD) – bei Weitergabe als fertiges Paket (§ 3.2) LGPL-Text und Quellarchive beilegen; bei Weitergabe nur als Quelltext (pip lädt lxml selbst, § 3.1) keine Pflicht. Ordner `lxml/isoschematron` (teils ohne Lizenzangabe, ungenutzt) beim Paketbau weglassen |
| ocp_gordon, ocpsvg | 0.3.1 / 0.7.0 | Apache-2.0 | indirekt (build123d) | – |
| warp-lang | 1.17.0 | Apache-2.0 | `warp` (Solver, Voxelisierung) | **`warp.dll` enthält statisch NVIDIA NVRTC und libmathdx** (NVIDIA-Softwarelizenz/CUDA-EULA, proprietär, als „distributable“ weitergebbar); LLVM/Clang in `warp-clang.dll` (Apache-2.0 mit LLVM-Ausnahme); weitere kleine Teile (NanoVDB, cuBQL, dlpack, fp16, svd …, je eigene Datei unter `warp_lang-*.dist-info/licenses/licenses/`). Der CUDA-Treiber (`nvcuda.dll`) gehört zum System, nicht zum Rad |
| vtk | 9.7.1 | BSD-3-Clause | `vtk` | Viskores (BSD), OpenXR-Loader (Apache-2.0), MSVC-Laufzeit |
| pyvista, pyvistaqt, QtPy, scooby | 0.49.0 / 0.13.1 / 2.4.3 / 0.12.0 | MIT | Anzeige | – |
| numpy | 2.5.3 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | überall | **OpenBLAS** (`libscipy_openblas64_*.dll`, BSD-3) mit gfortran-Laufzeit (GPL-3 mit **GCC-Laufzeit-Ausnahme**), kein MKL |
| scipy | 1.18.1 | BSD-3-Clause (+ Teile BSD/MIT) | `sparse`, `spatial`, `optimize`, `interpolate` | OpenBLAS (BSD-3) wie oben, kein MKL |
| psutil | 7.2.2 | BSD-3-Clause | Speicherabfrage | – |
| threadpoolctl | 3.7.0 | BSD-3-Clause | `physics/multigrid.py` (optional) | – |

### 1.2 Nur indirekt (Abhängigkeiten der obigen Pakete)

Ermittelt als Hülle der `Requires-Dist`-Angaben ab `requirements.txt`.

| Lizenz | Pakete |
|---|---|
| MIT | attrs, charset-normalizer, dataclasses-json, Deprecated, docstring_parser, executing, ezdxf, fonttools, jedi, markdown-it-py, marshmallow, mdurl, mypy_extensions, narwhals, parso, platformdirs, pure_eval, pygltflib, pyparsing, pyvista-validation, rich, rich-rst, six, stack-data, svgelements, svgpathtools, svgwrite, trianglesolver, typing-inspect, urllib3, wcwidth |
| MIT-CMU | pillow |
| BSD-2/3 | cloudpickle, colorama, contourpy, cycler, idna, ipython, ipython_pygments_lexers, joblib, kiwisolver, lib3mf, matplotlib-inline, mpmath, pooch, prompt_toolkit, Pygments, scikit-learn, sympy, traitlets, webcolors, wrapt |
| Apache-2.0 | anytree, asttokens, cyclopts, requests (+ NOTICE), threejs-materials, cadquery-ocp-proxy; packaging (Apache-2.0 OR BSD-2) |
| Apache-2.0 / BSD (doppelt) | python-dateutil |
| PSF-2.0 | typing_extensions |
| PSF-artig (+ DejaVu-, STIX-Schriften) | matplotlib (Abhängigkeit von pyvista; nicht direkt in `src/`) |
| MPL-2.0 | certifi (Datei unverändert lassen, Quelle nennen) |
| **ohne Lizenzangabe** | **bd_materials 0.2.4** (Abhängigkeit von build123d; kein Lizenzfeld, keine Lizenzdatei im Rad) – vor einem Installationspaket im Projekt nachsehen |

### 1.3 Nur Tests/Entwicklung bzw. nicht gebraucht

| Paket | Lizenz | Rolle |
|---|---|---|
| pytest, iniconfig, pluggy | MIT | `requirements-dev.txt` |
| ruff | MIT | `requirements-dev.txt` |
| matplotlib | PSF-artig | `requirements-dev.txt`, Tests (ohnehin indirekt installiert) |
| pip | MIT | Werkzeug |
| PyPDF2 3.0.1, trimesh 5.1.0 | BSD / MIT | seit v5.2.7 (RL1) aus der venv entfernt (weder in `src/` noch in `requirements*.txt`; Grep belegt) – nicht beilegen |

**Fazit Bestand:**
- Alle Laufzeitpakete sind freizügig (MIT/BSD/Apache/PSF/MPL) oder LGPL.
- Ausnahme 1: **Qt Charts (GPL-3)** – erledigt in QC1: ersetzt durch pyqtgraph (MIT), § 2.3.
- Ausnahme 2: die proprietären NVIDIA-Teile in `warp.dll`. Sie sind für Weitergabe freigegeben, aber nicht frei
  im Sinne der GPL.

## 2. Neu geplante Bausteine (Plan V5 § 1.3)

| Baustein | Lizenz (gesichert) | Ausnahme / Besonderheit | Einbindung laut Plan |
|---|---|---|---|
| **Gmsh** (pip `gmsh`, 4.15) | GPL-2.0-or-later mit Ausnahme (`LICENSE.txt` auf gmsh.info) | Die Ausnahme erlaubt nur, Gmsh mit dem Code aus der Standardausgabe von **Netgen, METIS, OpenCASCADE und ParaView** zu kombinieren und das Ganze unter der GPL von Gmsh und den Lizenzen dieser Teile weiterzugeben (deren Quelltext beilegen, soweit die GPL es verlangt). Wer Gmsh verändert, muss die Ausnahme nicht weitergeben. **Für unseren eigenen Code gilt sie nicht.** | eigener Python-Prozess (`-m src.praezise.vernetzer`) |
| **CalculiX `ccx`** | **GPL-2.0-only** (Quelltextköpfe „version 2“, ohne „or later“; korrigiert in CX1, 14.11.2026) | seit CX1 das offizielle Windows-Paket `ccx_static.exe` (dhondt.de, unverändert; SPOOLES gemeinfrei, PaStiX, SCOTCH, OpenBLAS statisch, **keine MKL, kein GLPK**, § 2.2b); conda-forge-`ccx.exe` nur Rückfall bis RG2. Varianten mit **Intel MKL PARDISO (proprietär)** kommen nicht in Frage | eigener Prozess, Austausch über `.inp`/`.frd`/`.dat` |
| GetFEM (Rückfall) | LGPL-3.0-or-later mit GCC-Laufzeit-Ausnahme 3.1 (getfem.org/license) | nur conda-forge; dynamisch, austauschbar | – |
| Netgen/NGSolve (Rückfall Vernetzer) | LGPL-2.1 (laut Plan V5 § 2.3; Paketangabe vor Einbau prüfen) | dynamisch, austauschbar; auch im selben Prozess unkritisch | – |

### 2.1 Gmsh im selben Prozess oder in einem eigenen (Einschätzung)

Mit `import gmsh` im Programmprozess lädt Python `gmsh-4.15.dll`. Die Bibliothek tauscht Datenstrukturen mit
unserem Code aus. Nach der verbreiteten Lesart der FSF ist das ein **gemeinsames Werk**.

Folgen eines gemeinsamen Werks:
1. Wird es weitergegeben (Fall b/c), muss es als Ganzes unter einer GPL-verträglichen Lizenz stehen.
   Unser Code dürfte dann **nicht proprietär** sein; Apache-2.0 und MIT sind GPL-3-verträglich.
2. **Neu gefunden – die Kollision mit Warp:** Im selben Prozess liegt auch `warp.dll` mit **proprietärem NVRTC**.
   - Die GPL verlangt, dass das ganze Werk ohne Zusatzbeschränkungen weitergegeben werden kann.
   - Ausgenommen sind nur „Systembibliotheken“. Der CUDA-Treiber ist eine; das in Warp eingebaute NVRTC eher nicht.
   - Wir können für Gmsh keine Ausnahme erteilen, weil wir nicht die Urheber sind.
   - **Einschätzung:** Gmsh und Warp in einem Prozess, als Paket weitergegeben, verstößt wahrscheinlich gegen die
     GPL von Gmsh – **unabhängig davon, welche Lizenz wir für unseren Code wählen.**

Im **eigenen Prozess** gilt dagegen (**Einschätzung**, stützt sich auf die GPL-FAQ zu „aggregate“ und
Kommunikation über Kommandozeile/Dateien):
- Aufruf und Datenaustausch laufen über Dateien (BREP rein, `.msh`/`.inp` raus), im eigenen Python-Prozess.
- Das ist eine **Zusammenstellung („aggregate“)**, kein gemeinsames Werk.
- Pflichten nur für Gmsh selbst: GPL-Text, Hinweis, Quelltext bzw. Angebot für die mitgelieferte Gmsh-Version.

**Grenze dieser Einschätzung:** Ein eigener Prozess, der nur dazu dient, die GPL zu umgehen, und eng über
Programmstrukturen kommuniziert, kann trotzdem als ein Werk gelten. Mit Dateien als Schnittstelle und einem
eigenständig aufrufbaren Vernetzer ist das Risiko gering.

### 2.2 ccx als eigener Prozess (Einschätzung)

- `ccx.exe` ist ein eigenständiges Programm mit eigener Eingabesprache.
- Wir schreiben eine `.inp`-Textdatei, starten `ccx` und lesen `.frd`/`.dat`. Das ist eine **Zusammenstellung**
  getrennter Programme im Sinne der GPL.
- Unser Code (Schreiber/Leser für Dateiformate) ist kein abgeleitetes Werk von CalculiX.
- Beim Beilegen von `ccx.exe` gilt:
  1. GPL-2-Text beilegen.
  2. Quelltext genau dieser ccx-Version beilegen oder schriftlich anbieten (GPL-2 § 3; drei Jahre).
     Praktisch: das Quellarchiv ins Paket oder auf dieselbe Release-Seite legen.
  3. Den Build so wählen, dass seine eigenen Teile GPL-verträglich sind (siehe MKL oben).
- Ohne Beilegen, also mit „Anwender lädt `ccx` selbst“: **keine** Pflicht für uns.

### 2.2a Geprüfter Kandidat (nicht übernommen): MSYS2-Build von CalculiX 2.23 (PK2, 29.10.2026)

Der Rechenkern war bis CX1 der conda-forge-Build (Doku 51 § 1.2), seit CX1 das offizielle Windows-Paket (§ 2.2b). Der MSYS2-Build wurde in PK2 geprüft, aber **nicht
übernommen** (er liefert mehrkernig in einzelnen Läufen stillschweigend falsche Ergebnisse, Doku 33 „PK2“). Seine
Lizenzlage steht hier für den Fall, dass er später doch gebraucht wird. Das Paket `mingw-w64-ucrt-x86_64-calculix-ccx-2.23-1` (Bezug: `mirror.msys2.org/mingw/ucrt64`,
32 Pakete, Liste `rechenkern/msys2/pkgs/urls.txt`, Ablage lokal und nicht im Repository). Gebraucht werden `ccx.exe` und
31 DLLs (73 MB); **keine Intel MKL, kein PARDISO** (der Löser ist SPOOLES; die MKL-Varianten des offiziellen Windows-Pakets
`ccx_i4/ccx_dynamic` mit `mkl_rt.2.dll` kommen nicht in Frage). Lizenzen laut Paketangaben (`.PKGINFO`, SPDX):

| Paket (DLL) | Lizenz |
|---|---|
| calculix-ccx (`ccx.exe`; enthält SPOOLES, gemeinfrei) | GPL-2.0-or-later laut Paketangabe – die Quelltextköpfe sagen „version 2“ (GPL-2.0-only, CX1) |
| arpack (`libarpack`) | BSD-3-Clause |
| openblas (`libopenblas`) | BSD-3-Clause |
| pastix (`libpastix*`; im Build vorhanden, nicht benutzt – stürzt ab) | LGPL (Paketangabe) |
| scotch (`libscotch*`) | CeCILL-C (LGPL-artig) |
| metis (`libmetis`) | Apache-2.0 |
| suitesparse (`libamd`, `libcolamd`, `libsuitesparseconfig`) | je Teil BSD-3 / LGPL-2.1+ / LGPL-3+ / GPL-2+ / Apache-2.0 (Paketangabe gesamt) |
| starpu (`libstarpu`) | LGPL-2.1-or-later |
| hwloc (`libhwloc`) | BSD-3-Clause |
| hdf5 (`libhdf5`), libaec (`libsz`) | BSD-3-Clause, BSD-2-Clause |
| glpk (`libglpk`) | **GPL-3.0-or-later** |
| gmp (`libgmp`) | LGPL-3 / GPL (Doppellizenz) |
| leveldb (`libleveldb`) | BSD |
| opencl-icd (`OpenCL.dll`) | Apache-2.0 |
| libltdl | LGPL-2.0-or-later mit Libtool-Ausnahme |
| gcc-Laufzeit 16.2.0 (`libgcc_s`, `libgfortran`, `libgomp`, `libquadmath`, `libstdc++`) | GPL-3.0-or-later mit GCC-Laufzeit-Ausnahme 3.1 (libquadmath: LGPL-2.1+) |
| libwinpthread | MIT und BSD-3-Clause |
| bzip2, xz, zlib, zlib-ng | bzip2-Lizenz, 0BSD/LGPL-2.1+/GPL-2+ (xz), Zlib |

Einschätzung (korrigiert in CX1): Alle Teile laufen im Prozess `ccx.exe`, der nur über Dateien angesprochen wird (§ 2.2).
Früher stand hier „GPL-2.0-or-later und GPL-3 (glpk) vereinbar“ – das gilt nicht: CalculiX ist **nur GPL-2**, GPL-3 (glpk,
über StarPU geladen) ist damit **nicht** verträglich. Der MSYS2-Build bleibt verworfen. Beim Beilegen wären GPL-Text,
Lizenztexte der Pakete (`ucrt64/share/licenses`) und Quellangebot für ccx und die GPL/LGPL-Teile nötig. Das offizielle
Windows-Paket `calculix_2.23_4win.zip` (dhondt.de) ist seit CX1 der Rechenkern (§ 2.2b); `ccx_i4.exe`/`ccx_dynamic.exe`
daraus brauchen `mkl_rt.2.dll` (MKL) und kommen nicht in Frage.

### 2.2b Rechenkern seit CX1: offizielles Windows-Paket `ccx_static.exe` (14.11.2026)

| Datei | Herkunft | SHA-256 |
|---|---|---|
| `calculix_2.23_4win.zip` | http://www.dhondt.de/calculix_2.23_4win.zip (offizielle Seite des CalculiX-Autors, Binaries von R. Brzegowy), 61 675 985 Byte, Server-Datum 06.11.2025 | `87fc4e1721df37370ec67d0a244bb14f9bf804b0a95df49e2ae7369d30ec72e8` |
| daraus `ccx_static.exe` (unverändert, Ablage `rechenkern/bin/`, nicht im Repository) | gebaut 24.10.2025 (MSYS2 gcc 15.2), SPOOLES, PaStiX (CalculiX-eigene Fassung), SCOTCH, OpenBLAS statisch; nur Windows-System-DLLs | `e18360eb32a5cd48f91a212c57069212cd8e27d2f798a599a78106bd0b3ecc1f` |
| Quelltext `ccx_2.23.src.tar.bz2` | http://www.dhondt.de/ccx_2.23.src.tar.bz2 (Kopie `rechenkern/quelle/`) | `9c88385c10fb04f5dc6c4e98027a51bebdd8aee3920e05190d6c1dd08357d6e7` |

- **Lizenz:** CalculiX GPL-2.0-only; enthaltene Teile: SPOOLES gemeinfrei, OpenBLAS BSD-3, SCOTCH CeCILL-C, PaStiX
  LGPL-3 (statisch, vom CalculiX-Autor selbst so ausgeliefert). **Kein MKL, kein StarPU/GLPK.**
- **Eigene Nutzung** (Programm und Paket getrennt, Anwender legt `ccx_static.exe` in `rechenkern\bin`): keine Pflichten.
- **Weitergabe im Installationspaket:** unverändertes Programm des Rechteinhabers; GPL-2-Text, Quellarchiv bzw. schriftliches
  Quellangebot (3 Jahre), Lizenztexte von PaStiX (LGPL-3), SCOTCH (CeCILL-C), OpenBLAS (BSD-3) beilegen. Offene Frage
  (keine Rechtsberatung): nach Lesart der FSF ist LGPL-3 mit „nur GPL-2“ bei gemeinsamer Weitergabe nicht verträglich; der
  CalculiX-Autor liefert das Paket selbst so aus. Vor einem öffentlichen Installationspaket klären (schriftliche Zustimmung
  des Autors oder Rechtsrat) – sonst `ccx_static.exe` nicht beilegen, sondern vom Anwender laden lassen (§ 2.2 letzter Punkt).

### 2.3 Qt Charts (Bestand, Einschätzung zu den Folgen) – **erledigt in QC1 (v5.0.0)**

- `QtCharts` gab es frei nur unter **GPL-3**. Unser Programm importierte es im selben Prozess wie Warp (NVRTC).
- Als fertiges Paket (Fall b/c) wäre dieselbe Kollision entstanden wie bei Gmsh (§ 2.1); unser Code hätte außerdem
  GPL-3-verträglich sein müssen.
- **Umgesetzt (QC1, 26.10.2026):** alle 5 Stellen (Fortschrittsfenster, Pfad im Hauptfenster, Pfad im Vergleichsfenster,
  Submodell-Vergleich, Konvergenzstudie) zeichnen über die gemeinsame Hilfe `src/ui/diagramm.py` mit **pyqtgraph 0.14.0
  (MIT)**. Wahl mit Zahlen: Doku 33 „QC1“. Gegenkandidat matplotlib (PSF-artig, Qt-Backend) wurde gemessen und ist
  nicht nötig.
- **Lizenz pyqtgraph:** MIT; Pflicht: Urheberhinweis und Lizenztext beilegen (`THIRD_PARTY_NOTICES.md`). Abhängigkeiten:
  NumPy (BSD-3) und colorama (BSD-3), beide schon im Bestand. Die mitgelieferten Farbkarten-Daten (CET unter CC BY 4.0
  mit Namensnennung „Peter Kovesi, colorcet.com“; CC0-Karten) werden nicht benutzt; bei einem Installationspaket
  entweder den Ordner `pyqtgraph/colors/maps/` weglassen oder die Namensnennung beilegen (steht in den Hinweisen).
- **Sicherung:** `tests/test_diagramm.py` prüft, dass in `src/` und `tests/` kein Qt-Charts-Name vorkommt und das Modul
  nicht geladen wird (läuft in der Suite mit).
- Das Programm (`src/`) hängt jetzt nur noch an den LGPL-Qt-Modulen QtCore, QtGui, QtWidgets und QtSvg (PySide6_Essentials).

## 3. Pflichten und Folgen nach Weitergabeart und eigener Lizenz

Voraussetzung für alle Zeilen: **Gmsh und ccx laufen in eigenen Prozessen** (wie geplant).
Bei Fall b/c außerdem **Qt Charts ersetzt** (erledigt in QC1); wo das nicht so ist, steht es in der Zelle.

### 3.1 Fall (a): nur Quelltext auf GitHub, Anwender installiert selbst per pip

Wir verteilen keine fremden Binärdateien. Die Anwender beziehen jede Bibliothek unter deren Lizenz selbst.
Die Pflichten aus fremden Lizenzen sind dann praktisch null.
Fremde Dateien im Repository (STEP-Geometrien, Bilder) zählen trotzdem: siehe § 4.

| Eigene Lizenz | erlaubt? | Was beilegen | Folgen |
|---|---|---|---|
| GPL-3.0-or-later | ja | `LICENSE` (GPL-3-Text), Kopfhinweis; empfohlen: Zusatzerlaubnis nach GPL-3 § 7 für NVIDIA-CUDA-Teile/Warp | Wer weitergibt, muss Quelltext offenlegen; keine geschlossenen Ableger. Qt Charts passt lizenzlich zu GPL-3; wer später ein Paket mit Warp baut, trifft auf dieselbe Kollision wie in § 2.1 |
| Apache-2.0 | ja | `LICENSE`, `NOTICE` (eigener Hinweis), `THIRD_PARTY_NOTICES.md` als Übersicht (freiwillig) | Jeder darf nutzen, ändern, auch geschlossen weitergeben; Patentlizenz und Patent-Rückfallklausel; Hinweise erhalten |
| MIT | ja | `LICENSE` | wie Apache, ohne Patentklausel, kürzer |
| proprietär / „nur lesbar“ | ja (eigener Code) | `LICENSE` mit eigenen Bedingungen | Öffentlich lesbar, aber Nutzung nur mit Erlaubnis; keine Beiträge Dritter ohne Vereinbarung. Qt Charts unkritisch, da nicht weitergegeben (**Einschätzung**, unter Juristen umstritten, ob ein für eine GPL-Bibliothek geschriebenes Programm allein schon abgeleitet ist) |

### 3.2 Fall (b): fertiges Installationspaket (Python, venv-Inhalt, `ccx.exe`, ggf. Gmsh)

Wir verteilen alle Bibliotheken mit. Ihre Pflichten treffen uns.

**Pflichten unabhängig von der eigenen Lizenz** („Grundpaket“):
1. `THIRD_PARTY_NOTICES` vollständig, mit allen Lizenztexten:
   - MIT/BSD-Copyright-Zeilen,
   - Apache-`NOTICE` von build123d und requests,
   - NVIDIA-EULA-Texte von Warp,
   - LGPL-3 und GPL-3 (für die LGPL-Teile),
   - OCCT-LGPL-2.1 mit Ausnahme und die Beigaben in `cadquery_ocp_novtk.libs` (selbst ergänzen).
2. **LGPL-Teile austauschbar** lassen (Qt 6, OpenCASCADE, LibRaw):
   - als eigene DLLs, nicht statisch,
   - keine Sperre gegen Austausch,
   - Quelltext der genutzten Version oder ein schriftliches Angebot (LGPL-3 § 4/§ 6, LGPL-2.1 § 6).
   - Praktisch: Link auf die Quellarchive der genauen Versionen **plus** eigene Kopie auf der Release-Seite.
     Ein bloßer Link auf die Herstellerseite gilt bei GPL-2/LGPL-2.1 nicht sicher als ausreichend.
3. **ccx.exe:** GPL-2-Text, Quellarchiv dieser Version (§ 2.2).
4. **Gmsh (eigener Prozess):** GPL-2-Text, Lizenzdatei mit Ausnahme, Quellarchiv der Version.
5. gfortran-Laufzeit in OpenBLAS: GCC-Laufzeit-Ausnahme, nur Hinweis.
6. Ein Hinweis im Programm (Über-Dialog) auf die Lizenzen ist bei LGPL-3 § 4 b sinnvoll und bei Apache üblich.

| Eigene Lizenz | erlaubt? | zusätzlich zum Grundpaket | Folgen |
|---|---|---|---|
| GPL-3.0-or-later | ja, **mit § 7-Zusatzerlaubnis** für NVIDIA-Teile (eigener Code) | eigener Quelltext (liegt auf GitHub; Link + Version genügt bei GPL-3 § 6 d) | Kein geschlossener Ableger möglich. Qt Charts dürfte bleiben, aber die Warp-Kollision für Qt Charts bleibt (**Einschätzung**) → trotzdem ersetzen |
| Apache-2.0 | ja | `LICENSE`, `NOTICE` | sauber, solange Qt Charts ersetzt und Gmsh/ccx eigene Prozesse sind |
| MIT | ja | `LICENSE` | wie Apache |
| proprietär | ja, nur **ohne Qt Charts** und mit Gmsh/ccx in **eigenen Prozessen** | eigene Endnutzerlizenz; die darf Austausch der LGPL-DLLs und Rückentwicklung dafür nicht verbieten (LGPL-2.1 § 6, LGPL-3 § 4) | Quelltext unseres Codes bleibt geschlossen; Pflichtangebote für Qt, OCCT, ccx, Gmsh bleiben |

### 3.3 Fall (c): Weitergabe ohne Quelltext (z. B. als Programm an Firmen)

Das ist dasselbe wie Fall (b), nur ohne unseren Quelltext. Damit ist es **nur mit proprietärer oder freizügiger
eigener Lizenz** möglich.

| Eigene Lizenz | erlaubt? | Bedingung |
|---|---|---|
| GPL-3.0-or-later | **nein** (GPL verlangt Quelltext oder Angebot) | – |
| Apache-2.0 / MIT | ja (eigene Lizenz erlaubt es; Dritte dürften das auch) | Grundpaket wie (b) |
| proprietär | ja | wie (b) proprietär; **Qt Charts muss weg**, Gmsh/ccx nur als eigene Prozesse, Quellangebote für alle GPL/LGPL-Teile |

### 3.4 Gmsh im selben Prozess – Übersicht

| Eigene Lizenz | Fall (a) | Fall (b) | Fall (c) |
|---|---|---|---|
| GPL-3.0-or-later | ja | nein wegen Warp/NVRTC (**Einschätzung**) | nein |
| Apache-2.0 / MIT | ja | nein wegen Warp/NVRTC (**Einschätzung**) | nein |
| proprietär | ja (**Einschätzung**, umstritten) | nein | nein |

**Folge: Gmsh bleibt in jedem Fall ein eigener Prozess.** Die eigene Lizenz ändert daran nichts. Das bestätigt den
Plan V5 § 1.3, und damit ist die Frage „Gmsh im selben Prozess, wenn GPL-3?“ erledigt.

## 4. Was heute fehlt

| Punkt | Stand 26.10. | Pflicht? | Vorschlag (LZ2) |
|---|---|---|---|
| `LICENSE` | fehlt (Repository privat) | erst bei Veröffentlichung; ohne sie ist der Code „alle Rechte vorbehalten“ | bei Veröffentlichung Apache-2.0 anlegen (N1) |
| `NOTICE` (eigen) | fehlt | bei Apache-2.0 üblich | „FEM_Now, Copyright &lt;Jahre&gt; &lt;Urheber&gt;“ (Angaben vom Nutzer) |
| `THIRD_PARTY_NOTICES.md` | **Entwurf** in der Wurzel (dieses Paket) | für Fall b/c ja | vor einem Installationspaket automatisch aus der venv erzeugen (Lizenztexte voll einbinden) |
| Hinweis im Programm (Über-Dialog) | kein Über-Dialog | Fall b: LGPL-3 § 4 b verlangt einen Hinweis in der Oberfläche, wenn sie Urheberhinweise zeigt | Menü Hilfe → „Über … / Lizenzen“ mit Version, eigener Lizenz, Liste der Bibliotheken |
| `pyproject.toml` | nur pytest/ruff, kein `[project]` | nein | `[project] license = "<SPDX>"`, `license-files`, `authors`, `requires-python` |
| Kopfzeilen in Quelldateien | keine | nein | optional `# SPDX-License-Identifier: …` |
| Werkstoffdaten `src/data/werkstoffe.json` | 22 Quellenangaben nur bei α (Taschenbücher, DIN EN 1993/1999/10088); E, ν, R_p ohne Quelle | Einzelwerte sind Tatsachen und **nicht urheberrechtlich geschützt**. Das Datenbankrecht (§ 87b UrhG) greift erst, wenn ein **wesentlicher Teil** einer Tabelle übernommen wird. Bei einigen Dutzend Richtwerten aus mehreren Quellen: **Einschätzung** unkritisch | Quelle je Wert ergänzen (WD1), keine ganzen Tabellen abschreiben, Normwerte als „Richtwert nach …“ |
| Validierungsfälle mit Literatur | Sollwerte aus Lehrbüchern/Normen mit Zitat | Zitieren mit Quellenangabe ist erlaubt (§ 51 UrhG); Formeln und Zahlen sind frei | so lassen |
| Eigene STEP-Dateien `validation/cases/*.stp` | selbst erzeugt (build123d) | nein | fallen unter die eigene Lizenz |
| Icons `src/ui/icons.py` | eigene SVG-Pfade „im Stil von Material Symbols“, keine Dateien | einige Pfade ähneln stark freien Icon-Sätzen (Feather/Lucide, MIT/ISC) | **Einschätzung:** einfache Grundformen kaum schutzfähig; wenn Pfade übernommen wurden, MIT-Hinweis von Lucide in THIRD_PARTY_NOTICES aufnehmen |
| Schriften | keine eigenen; matplotlib bringt DejaVu/STIX mit (freie Lizenzen, in matplotlib enthalten); pyqtgraph bringt keine Schriften mit (nimmt die Systemschrift) | nein | nichts |
| Bilder in `dokumentation/bilder/` | eigene Bildschirmfotos | nein | eigene Lizenz |

## 5. Empfehlung (für Entscheid N1)

**Empfehlung: Apache-2.0** für den eigenen Code.

Begründung:
- Die naheliegende Alternative GPL-3.0-or-later bringt hier **keinen Vorteil**. Gmsh muss wegen der proprietären
  NVIDIA-Teile in Warp ohnehin in einem eigenen Prozess laufen (§ 2.1).
- GPL-3 bräuchte außerdem eine eigene § 7-Zusatzerlaubnis für Warp/CUDA und schlösse eine spätere Weitergabe ohne
  Quelltext aus.
- Apache-2.0 passt zu build123d, OCP und Warp, enthält eine Patentklausel und lässt alle drei Weitergabearten offen.
- Bedingungen:
  1. Gmsh und ccx laufen in eigenen Prozessen und werden über Dateien angesprochen.
  2. **Qt Charts ersetzen** (5 Dateien) – erledigt in QC1 (v5.0.0, pyqtgraph).
  3. **Referenzhalterung.stp** wird mit Herkunft gekennzeichnet bzw. aus dem Repository genommen.
- Wer will, dass Ableger offen bleiben müssen, wählt GPL-3.0-or-later mit der Warp-Zusatzerlaubnis. Die übrigen
  Pflichten sind dann dieselben.

**Entscheidungsfrage N1 (zum Einfügen):**

> **N1 – Lizenz des eigenen Programms.**
> Unter welcher Lizenz soll FEM_Now veröffentlicht werden?
> (1) **Apache-2.0** (empfohlen): Jeder darf nutzen, ändern und auch geschlossen weitergeben; Namensnennung und
>     Patentklausel; alle Weitergabewege bleiben offen.
> (2) **GPL-3.0-or-later** mit Zusatzerlaubnis für die NVIDIA-Teile von Warp: Ableger müssen offen bleiben; keine
>     Weitergabe ohne Quelltext.
> (3) **MIT**: wie (1), kürzer, ohne Patentklausel.
> (4) **Proprietär / nur lesbar**: Code bleibt sichtbar, Nutzung nur mit Erlaubnis.
> In jedem Fall gilt: Gmsh und CalculiX laufen als eigene Prozesse. Vor einem Installationspaket wird Qt Charts
> ersetzt, und Referenzhalterung.stp wird gekennzeichnet oder entfernt.
> Zusatzfrage: Ist ein fertiges Installationspaket (mit ccx.exe) geplant oder nur Quelltext plus pip?

### 5.1 Entscheid N1 (Nutzer, 26.10.2026)

- **Heute nicht veröffentlichen.** Das Repository bleibt privat; `LICENSE` wird erst bei der Veröffentlichung angelegt.
- **Später Lizenz (1) Apache-2.0.** Ziel des Nutzers: Jeder soll das Programm nutzen können, wie er will.
  Apache-2.0 erlaubt genau das, auch kommerziell und ohne Quelltext.
  `Referenzhalterung_reference.npz` kommen nicht ins öffentliche Repository bzw. Paket. Der Fall lädt die Daten dann per
  **Seit v5.3.68 (LB1, N47):** Der Name des Datensatzes steht im Programm nirgends mehr – nicht im Quelltext `src/` (Kommentare
  nennen die „Messhalterung“), nicht in `THIRD_PARTY_NOTICES.md` (Über-Dialog, Lizenzliste), nicht in Menüs oder Berichten. Das Programm
  Programms); beim Veröffentlichen fallen sie weg (GH1).
- **Vorgabe:** Alle fremden Lizenzen werden korrekt eingehalten. Daraus folgt für die Veröffentlichung (Aufgaben LZ2/VT1):
  1. Gmsh und CalculiX nur als eigene Prozesse über Dateien (§ 2.1, § 2.2).
  2. Qt Charts ersetzen (5 Dateien, § 2.3), damit nur LGPL-Qt-Module bleiben – **erledigt in QC1 (v5.0.0)**.
  3. `THIRD_PARTY_NOTICES` vollständig mit allen Lizenztexten; bei einem Installationspaket das Grundpaket aus § 3.2
     (LGPL-DLLs austauschbar, Quellarchive von Qt, OpenCASCADE, ccx, Gmsh).
  4. Herkunft von bd_materials klären, Icon-Pfade prüfen (§ 4).
  5. Über-Dialog mit Lizenzhinweisen, `[project] license = "Apache-2.0"` in `pyproject.toml`, `NOTICE`.

### 5.2 Umsetzung (LZ2, 04.11.2026)

- `LICENSE` (Apache-2.0, Standardtext) in der Wurzel. Das Repository bleibt privat (N1); Datei liegt schon bereit.
- `THIRD_PARTY_NOTICES.md` ist kein Entwurf mehr: alle fixierten Pakete aus `requirements.txt` mit Version und Lizenz,
  Gmsh (4.15.2, eigener Prozess) neu in der Tabelle, Abschnitte „Bezugsquellen des Quelltexts“ und „Lizenztexte“.
- `pyproject.toml`: `[project]` mit `license = "Apache-2.0"`, `license-files`, `authors`.
- Über-Dialog `src/ui/ueber_dialog.py` (Einstellungen → „Über TensorV und Lizenzen …“): Version, Lizenz, Fremdbibliotheken,
  Quelltext-Bezug; die Tabellen liest er aus `THIRD_PARTY_NOTICES.md`.
- Prüfung `tests/test_lizenzen.py` (CPU, 32 Prüfpunkte): jedes Paket und jede fixierte Version aus `requirements.txt` steht in
  den Hinweisen, LICENSE/pyproject stimmen, kein QtCharts in `src/`, Dialog baut sich auf.
- `NOTICE` angelegt („Copyright 2026 Huibuu“, vom Nutzer bestätigt 04.11.2026).
- `bd_materials` geprüft (04.11.2026, Projektseite): **Apache-2.0**; im installierten Paket fehlt die Lizenzdatei, bei einem
  Installationspaket die LICENSE des Projekts mitliefern (Urheber laut Projekt: Copyright 2026 Bernhard Walter). Lizenzen der enthaltenen Daten sind dort nicht gesondert genannt.
- **Offen:** Icon-Pfade (§ 4), Referenzhalterung bei Veröffentlichung weglassen, Lizenztexte aller Pakete bei einem Installationspaket
  beilegen (VT1).
- `src/version.py` bleibt vorerst 5.1.0: eine Anhebung auf 5.2.0 macht `tests/test_startpruefung.py` rot (Migration über alle Projekte, einzelne `aufbau.json` tragen schon 5.1.0). Test nicht gelockert; Anhebung nur zusammen mit dem Testbefund, vor der Veröffentlichung.

## 6. Quellen

- Paketdaten: `importlib.metadata`, `*.dist-info/licenses/*` in `venv/Lib/site-packages` (26.10.2026),
  Abhängigkeitshülle ab `requirements.txt`.
- Mitgelieferte DLLs: `cadquery_ocp_novtk.libs/`, `numpy.libs/`, `scipy.libs/`, `vtk.libs/`, `warp/bin/`,
  Lizenzdateien `warp_lang-1.17.0.dist-info/licenses/licenses/` (cuda, nvrtc, libmathdx, llvm …).
- Qt Charts: Qt-6-Dokumentation, Seite „Qt Charts“, Abschnitt Licenses (kommerziell oder GPL-3).
- Gmsh: `LICENSE.txt` auf gmsh.info (GPL-2-or-later, Ausnahme Netgen/METIS/OpenCASCADE/ParaView).
- GetFEM: getfem.org/license (LGPL-3-or-later + GCC-Laufzeit-Ausnahme 3.1).
- Referenzhalterung: E. Whalen, A. Beyene, C. Mueller, „Referenzhalterung: Simulated Jet Engine Bracket Dataset“, Computer Graphics Forum
  40(5), 2021 (arXiv 2105.03534), Abschnitt Lizenz.
- Urheberrecht: §§ 51, 87a/87b UrhG (Zitat, Datenbankhersteller).

## 7. Bestandsprüfung und Haftungsausschluss (LZ3, 15.11.2026, v5.3.65)

> **Keine Rechtsberatung.** Gesichert ist, was belegt ist (Spalte „Beleg“). Vor Verkauf oder gewerblicher Weitergabe
> (Installationspaket an Firmen, Bezahlversion) einen Fachanwalt für IT-/Urheberrecht die Hinweise und den
> Haftungsausschluss prüfen lassen.

### 7.1 Bestand (was das Programm wirklich nutzt)

Belege: `importlib.metadata` der venv (89 Pakete), Importe in `src/` (grep), geladene Module und DLLs des
Programmprozesses (`psutil.memory_maps` nach `import src.main`), Zeichenketten in `rechenkern/bin/ccx_static.exe`
(Quelldateinamen, Fehlermeldungen der Bibliotheken), Kopfzeilen der STEP-Dateien, `git ls-files`.

| Bestandteil | Lizenz | Nutzung | Pflichten bei Weitergabe | erfüllt? |
|---|---|---|---|---|
| eigener Code (`src/`, `tests/`, `validation/`) | Apache-2.0 | – | LICENSE, NOTICE beilegen | ja (LICENSE = Originaltext, SHA-256 geprüft; NOTICE; pyproject `license-files` jetzt mit NOTICE) |
| Qt 6.11.2 über PySide6_Essentials/shiboken6 | LGPL-3.0 | im Prozess, dynamisch: QtCore, QtGui, QtWidgets, QtSvg, QtOpenGL, QtOpenGLWidgets, QtTest | Lizenztext, Quelltext/Angebot, DLLs austauschbar, Hinweis in der Oberfläche | ja (eigene DLLs, Über-Dialog nennt Quelle); Quellarchiv bei Installationspaket beilegen (VT1) |
| Qt-Zusatzmodule (PySide6_Addons) | teils nur GPL-3 (Qt Charts, Qt Data Visualization …) | **vor LZ3 im Prozess geladen** (QtPy lädt Qt Data Visualization von selbst), jetzt gesperrt | – | **behoben** (§ 7.3) |
| OpenCASCADE 8.0 (OCP) + Beigaben | LGPL-2.1 mit Ausnahme; Beigaben § 1.1 | im Prozess, dynamisch | wie LGPL; Lizenztexte der Beigaben fehlen im Rad | Pflicht nur bei Installationspaket (VT1) |
| Warp 1.17.0 (NVRTC, libmathdx) | Apache-2.0 + NVIDIA-Lizenz (weitergebbar) | im Prozess | NVIDIA-Texte beilegen | Texte liegen im Rad (`warp_lang-*.dist-info/licenses/`) |
| übrige Python-Pakete (§ 1.1/1.2) | MIT/BSD/Apache/PSF/MPL | im Prozess | Hinweise und Texte beilegen; Apache-NOTICE von build123d, requests | Texte in den `dist-info`; bd_materials und OCP ohne Lizenzdatei im Rad (bei Paket ergänzen) |
| Gmsh 4.15.2 | GPL-2.0-or-later mit Ausnahme | **eigener Prozess** (`python -m src.praezise.vernetzer`); im Programmprozess nachweislich nicht geladen | GPL-Text, Quelltext/Angebot | ja (Prozessgrenze geprüft in `test_lizenzen`) |
| CalculiX 2.23 `ccx_static.exe` | GPL-2.0-only | eigener Prozess über Dateien; **nicht im Repository** | GPL-2-Text, Quellarchiv/Angebot, Texte der enthaltenen Teile | heute keine Weitergabe; Paketfrage § 7.7 |
| darin statisch (Nachweis LZ3) | SPOOLES gemeinfrei; PaStiX LGPL-3; SCOTCH CeCILL-C; METIS 5 + GKlib Apache-2.0; TAUCS mit AMD/COLAMD/GENMMD (freizügig, Urheberhinweis); ARPACK-ng 3.9.1 BSD-3; OpenBLAS/LAPACK BSD-3; hwloc BSD-3; GCC-15.2-Laufzeit (libgfortran, libgomp) GPL-3 mit Laufzeit-Ausnahme; winpthreads MIT/BSD-3 | – | Texte beilegen | bisher fehlten TAUCS, METIS, ARPACK, hwloc, GCC-Laufzeit, winpthreads in den Hinweisen → **ergänzt**. Kein MKL, kein StarPU, kein GLPK (keine Zeichenkette) |
| CalculiX aus conda-forge (nur Testlauf auf GitHub) | GPL-2.0-only | eigener Prozess im Testlauf | keine (nicht weitergegeben) | ja; Kommentar im Testlauf korrigiert (vorher „or-later“) |
| Werkstoffdaten `src/data/werkstoffe.json` | Tatsachen mit Quelle je Wert | Daten | keine ganzen Tabellen übernehmen | ja (§ 4) |
| Beispiele `beispiele/` (Kragbalken, Lochplatte, Kühlkörper, Topologie, Schnapphaken) | eigene, aus build123d/OpenCASCADE erzeugt (STEP-Kopf); Schnapphaken: `tests/erzeuge_faelle_pr6.py` → `validation/cases/P18_Schnapphaken.stp`, Beispiel `tests/beispiel_schnapphaken_bauen.py` (BS1 v5.3.92); die Referenzkopie des Nutzers unter X:Referenzen wurde nur gelesen, nicht übernommen | Daten | – | ja |
| `beispiele/lochplatte/Lochplatte_STL.stl` (STL-Übung der Einführung, HT1) | eigene: aus `Lochplatte_model.step` mit `tests/erzeuge_beispiel_stl.py`. Die früher benutzte Datei im lokalen Ordner `beispiele/STL_Import/` stammt **nicht** vom Nutzer (Angabe 26.11.2026): nie mitliefern oder einchecken (war nie im Repository) | Beispiel | – | ja (Lizenz von TensorV) |
| `beispiele/komplex/Testfile_Komplex_model.stp` (Flügelmutter) | vom Nutzer selbst gezeichnet (Angabe 15.11.2026; Kopf der Datei: CAD-Programm, 13.01.2026) | Beispiel/Testdatei | – | ja (Lizenz von TensorV) |
| `validation/cases/*.stp` (64), `tests/praezise_zugstab.*` | eigene (build123d) bzw. eigene CalculiX-Ausgabe | Daten | – | ja |
| Logo `src/data/tensorv_logo.png`/`.ico` | vom Nutzer mit einem KI-Bilddienst erstellt | Oberfläche | Bedingungen des Dienstes | vermerkt (LZ2) |
| Icons `src/ui/icons.py` | eigene SVG-Grundformen im Code | Oberfläche | – | ja (Einschätzung § 4) |
| Schriften | keine eigenen (Systemschrift; matplotlib nur Tests) | – | – | ja |

### 7.2 Richtig notiert – Korrekturen

- `THIRD_PARTY_NOTICES.md`: CalculiX-Zeile um die statisch enthaltenen Teile ergänzt (§ 7.1); Qt-Zusatzmodule statt
  nur Qt Charts; PySide6_Essentials genannt; Daten-Tabelle um Werkstoffdaten, Beispiele, Validierungsdateien, Icons und
  die Flügelmutter ergänzt; GCC-Laufzeit in der Quelltext-Tabelle; SCOTCH-Quelle aktualisiert; toter Verweis
  „Doku 50 § 5.3“ ersetzt (§ 7.6).
- Über-Dialog: CalculiX stand dort als „GPL-2.0-or-later“ bei calculix.de → jetzt „GPL-2.0-only“ bei dhondt.de; die
  Tabelle „Daten“ erscheint jetzt mit im Reiter „Fremdbibliotheken“.
- Testlauf `.github/workflows/tests.yml`: Kommentar „GPL-2.0-or-later“ → „GPL-2.0-only“.
- `pyproject.toml`: `license-files` ohne NOTICE (Apache-2.0 § 4 d verlangt die Weitergabe der NOTICE) → ergänzt; `readme`.
- `README.md` fehlte ganz → angelegt (Zweck, Start, Lizenz, Haftungsausschluss); DK1 baut sie später aus.
- Jedes der 89 installierten Pakete steht in den Hinweisen (außer pip/pytest/iniconfig/pluggy/ruff, nur Entwicklung) –
  neu geprüft in `tests/test_lizenzen.py`.

### 7.3 Richtig genutzt – Befund Qt Data Visualization (behoben)

- **Befund:** Nach `import src.main` lagen im Programmprozess `PySide6.QtDataVisualization` und `Qt6DataVisualization.dll`.
  Ursache: QtPy (Abhängigkeit von pyvistaqt) importiert beim Laden still `QtDataVisualization`, sobald das Paket
  PySide6_Addons installiert ist (`qtpy/__init__.py`, „backward compatibility“). Qt Data Visualization gibt es frei nur
  unter GPL-3 – derselbe Fall wie Qt Charts (§ 2.3), obwohl unser Code das Modul nie benutzt.
- **Behebung 1:** `src/qt_lizenz.py` sperrt vor dem ersten Import von pyvistaqt alle Qt-Module, die es frei nur unter
  GPL gibt (Eintrag `None` in `sys.modules`; QtPy übergeht den ImportError still). Nachher geladen: QtCore, QtGui,
  QtOpenGL, QtOpenGLWidgets, QtSvg, QtTest, QtWidgets – alle LGPL-3 aus PySide6_Essentials; DLLs entsprechend.
- **Behebung 2:** `requirements.txt` nennt `PySide6_Essentials==6.11.2` statt des Sammelpakets `PySide6` (das zieht
  PySide6_Addons mit allen GPL-Zusatzmodulen nach). PySide6_Addons steht nur noch in `requirements-dev.txt` (die Tests
  lesen PDF-Berichte mit QtPdf, LGPL-3). Die Startprüfung sucht entsprechend `PySide6_Essentials`.
  `requirements-lock.txt` (pip freeze der Entwicklungs-venv) bleibt unverändert; für ein Installationspaket ohne
  PySide6/PySide6_Addons bauen (VT1).
- Gmsh: im Programmprozess nicht geladen (`netzsteuerung` importiert aus `vernetzer` nur Funktionen ohne Gmsh; geprüft).
- LGPL-Teile alle dynamisch (eigene DLLs), Warp/NVIDIA unverändert. Keine weitere Abweichung gefunden.

### 7.4 Eigene Lizenz

- `LICENSE`: unveränderter Apache-2.0-Originaltext (SHA-256 `cfc7749b…3d30`, Prüfung in `test_lizenzen`).
- `NOTICE`: „TensorV (FEM_Now), Copyright 2026 Huibuu“ – Name vom Nutzer am 04.11.2026 (LZ2) und erneut am 15.11.2026 bestätigt (§ 7.7).
- `pyproject.toml`: SPDX `Apache-2.0`, `license-files` LICENSE, NOTICE, THIRD_PARTY_NOTICES.md.
- Name „TensorV“: Websuche 15.11.2026 ohne Treffer für ein Programm dieses Namens (ähnlich nur Bibliotheks- und
  Klassennamen wie „TensorV2“, „TensorVision“). Eine Markenrecherche (DPMA/EUIPO) ist das nicht – vor einem Verkauf
  dort nachsehen.

### 7.5 Haftungsausschluss

- **Ein Text, eine Quelle:** `src/haftung.py` (`TEXTE["de"]`, vorbereitet für `"en"` in den EN-Paketen; `STAND` erhöhen,
  wenn sich der Inhalt ändert – dann fragt das Programm erneut).
- **Inhalt:** Ergebnisse sind Näherungen und können falsch sein, auch ohne Warnung; vor Verwendung fachkundig prüfen
  (Handrechnung, Versuch, Normnachweis); nicht alleinige Grundlage für sicherheitsrelevante Auslegung; Verantwortung beim
  Anwender; unentgeltlich „wie es ist“ unter Apache-2.0 §§ 7–8, keine Gewähr, Haftung ausgeschlossen soweit gesetzlich
  zulässig.
- **Warum die Ausnahmen im Text stehen (Einschätzung):** Nach deutschem Recht kann die Haftung für Vorsatz und grobe
  Fahrlässigkeit sowie für Schäden an Leben, Körper und Gesundheit nicht ausgeschlossen werden (§ 276 Abs. 3, § 309 Nr. 7
  BGB), die Produkthaftung ebenfalls nicht (§ 14 ProdHaftG). Ein Text, der „jede Haftung“ ausschließt, kann deshalb
  insgesamt unwirksam sein. Der Text schließt darum nur aus, „soweit das Gesetz dies zulässt“, und nennt die Ausnahmen
  ausdrücklich. Bei unentgeltlicher Überlassung gilt ohnehin eine gemilderte Haftung (§§ 521, 524 BGB).
- **Wo er erscheint:** beim ersten Programmstart einmal zu bestätigen („Gelesen und verstanden“ / „Programm beenden“, vor
  Startprüfung und Einführung; ohne Bildschirm übersprungen); im Über-Dialog als erster Reiter und als Kurzhinweis im
  Kopf; im Rechenbericht am Ende von Abschnitt 5 (Standard- und angepasster Bericht, auch HTML-Kopie) und als Fußzeile jeder
  PDF-Seite; im VTU-Export als Feld „Hinweis“ (nur ASCII, VTK speichert keine Umlaute); in `README.md`.
- **Bewusst nicht:** CSV-Tabellen bleiben reine Datentabellen (eine Textzeile darin würde Excel-Auswertungen und
  Skripte stören); STEP-/STL-Geometrie ohne Hinweis. Entscheid LZ3, änderbar.
- **Ehrlich:** Der Text ist keine Rechtsberatung. Für Verkauf oder gewerbliche Weitergabe (Firmenkunden, Bezahlversion,
  Wartungsvertrag) gelten andere Regeln (Kaufrecht, AGB-Recht); dann den Text von einem Anwalt prüfen lassen.

### 7.6 Testlauf auf GitHub (conda-forge)

Der automatische Testlauf (`.github/workflows/tests.yml`) holt CalculiX 2.23 aus conda-forge (GPL-2.0-only) nur für die
Dauer des Laufs und ruft es als eigenen Prozess auf; nichts davon wird eingecheckt oder weitergegeben. Keine Pflichten.

### 7.7 Entscheide für den Nutzer (gesammelt)

1. **Rechteinhaber in NOTICE:** **Entscheid des Nutzers (15.11.2026): „Huibuu“ bleibt.** Frage war: „Huibuu“ (Pseudonym, bestätigt 04.11.) beibehalten oder echten Namen eintragen?
   Empfehlung: beibehalten – ein Pseudonym ist als Urhebernennung zulässig (§ 13 UrhG); der echte Name wird erst bei
   einem Verkauf (Impressum, Verträge) gebraucht.
2. **Bestätigung beim ersten Start:** umgesetzt als einmaliges Bestätigen (Empfehlung). Alternative: nur Hinweis ohne
   Bestätigung (ein Klick weniger, rechtlich schwächer).
3. **CalculiX im späteren Installationspaket:** **Entscheid des Nutzers (15.11.2026): nicht beilegen, sondern auf
   Knopfdruck vom Autor laden** – Abfrage beim ersten Programmstart mit dem Hinweis, dass Exact ohne Rechenkern nicht
   geht; wer „Später“ wählt, wird beim Rechnen in Exact erneut gefragt (umgesetzt, § 7.8). Ursprüngliche Empfehlung:
   **nicht beilegen**, sondern beim ersten Exact-Start vom
   Anwender von dhondt.de laden lassen (Knopf/Anleitung, VT1). Grund: `ccx_static.exe` verbindet „nur GPL-2“ mit PaStiX
   (LGPL-3); ob das bei Weitergabe durch uns zulässig ist, ist offen (§ 2.2b). Lädt der Anwender selbst, sind wir kein
   Weitergeber. Alternative: beilegen mit GPL-2-Text, Quellarchiv und allen Texten – dann vorher Zustimmung des
   CalculiX-Autors oder Rechtsrat.
4. **Flügelmutter im Beispiel „Komplex“:** **Antwort des Nutzers (15.11.2026): selbst gezeichnet** → steht unter der Lizenz von TensorV (Hinweise angepasst). Ursprüngliche Frage: selbst gezeichnet? Wenn ja: unter Apache-2.0 vermerken. Wenn nein oder
   unklar: vor der Veröffentlichung durch ein eigenes Modell ersetzen (wie Referenzhalterung weglassen).

### 7.8 Rechenkern auf Knopfdruck einrichten (Entscheid 15.11.2026, umgesetzt)

- **Warum so:** Der Anwender lädt `ccx_static.exe` selbst beim Autor (dhondt.de). TensorV gibt die Datei nicht weiter;
  die offene Frage LGPL-3/GPL-2 (§ 2.2b) betrifft uns damit nicht (**Einschätzung**, keine Rechtsberatung). Die
  Prüfsumme sorgt dafür, dass alle mit derselben Version rechnen.
- **Ablauf** (`src/praezise/rechenkern_laden.py`): Paket `calculix_2.23_4win.zip` über https (sonst http) laden →
  Größe 61 675 985 Byte und SHA-256 `87fc4e17…ec72e8` prüfen → nur `calculix_2.23_4win/ccx_static.exe` entpacken →
  SHA-256 `e18360eb…c1f` prüfen → nach `%LOCALAPPDATA%\TensorV\rechenkern\bin` legen (immer beschreibbar, auch wenn
  das Programm unter „Programme“ installiert ist) mit `HERKUNFT.txt` (Lizenz GPL-2, Quelltext-Adresse).
  `ccx_lauf.finde_ccx` sucht dort nach dem Programmordner. Eine andere Datei wird abgelehnt.
- **Wann gefragt wird:** beim ersten Programmstart einmal (nach dem Haftungsausschluss, vor Startprüfung und Einführung),
  danach bei jedem Rechnen bzw. jeder Netzvorschau in Exact, solange der Rechenkern fehlt; jederzeit über Hilfe →
  „Rechenkern einrichten …“. Fortschrittsfenster mit Abbrechen; Fehler (keine Verbindung, anderer Fingerabdruck, kein
  Platz) als verständliche Meldung mit Abhilfe.
  eingetragen – sie anderen anzubieten wäre eine Weitergabe durch uns (§ 2.2b). Verschwindet die Datei beim Autor:
  Nutzer entscheidet dann (Ersatzquelle in `QUELLEN` eintragen oder neue Version prüfen).
- **Prüfung:** `tests/test_rechenkern_laden.py` (CPU, ohne Internet über einen lokalen Server; echtes Paket aus der
  lokalen Kopie); einmal echt vom Server des Autors geladen (15.11.2026): Fingerabdruck stimmt.
