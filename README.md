<p align="center"><img src="src/data/tensorv_logo.png" alt="TensorV" width="160"></p>

# TensorV

**Festigkeit, Kontakt, Temperatur und Topologie für Bauteile – am Bildschirm eingerichtet, auf der Grafikkarte gerechnet.**

TensorV ist ein Programm zur Berechnung von Bauteilen mit der Finite-Elemente-Methode (FEM) für Windows. Sie laden ein
CAD-Modell (STEP) oder ein STL, legen Lager, Lasten, Werkstoffe und Kontakte fest und sehen Spannungen, Verformungen und
Temperaturen direkt am Bauteil. Einheiten: mm, N, MPa.

<p align="center">
  <img src="dokumentation/bilder/pr8_1_schritt1.png" alt="Hauptfenster von TensorV mit dem Ergebnis eines Kragbalkens" width="780"><br>
  <em>Hauptfenster: Exact-Ergebnis eines Kragbalkens, Reiter und Werkzeugband oben, Ergebnisauswahl rechts</em>
</p>

## Was TensorV kann

* **Festigkeit:** Spannungen (Von-Mises, Hauptspannungen), Dehnungen, Verschiebungen, Sicherheiten, Lagerreaktionen; mehrere
  Lastfälle und Lastschritte; linear-elastisches, elastisch-plastisches und hyperelastisches (Gummi) Werkstoffverhalten.
* **Baugruppen und Kontakt:** mehrere Bauteile mit eigenem Werkstoff, Verbund, Kontakt mit und ohne Reibung, Schraubenvorspannung,
  Übermaß.
* **Temperatur:** stationäre Wärmeleitung mit Wärmequellen, Konvektion an Luft und Fugen; Wärmedehnung als Last für die Festigkeit.
* **Topologie-Optimierung:** Material dort lassen, wo es trägt; die Form lässt sich als STL ausgeben.
* **Bericht:** Rechenbericht als PDF und als PowerPoint (eigene Vorlage möglich), Daten als VTU, CSV und Excel.

<p align="center">
  <img src="beispiele/schnapphaken/Schnapphaken_vorschau.png" alt="Schnapphaken, Von-Mises-Spannung" width="380">
  <img src="beispiele/kuehlkoerper/Kuehlkoerper_vorschau.png" alt="Kühlkörper" width="380"><br>
  <em>Beispiele aus dem Ordner <code>beispiele</code>: Schnapphaken mit Kontakt (Spannung) und Kühlkörper (Temperatur)</em>
</p>

## Zwei Rechenarten

| | **Rapid** | **Exact** |
|---|---|---|
| Idee | schnelle Voxelrechnung direkt auf der NVIDIA-Grafikkarte (Cut-Cells, Multigrid) | genaue Rechnung mit Tetraedernetz (Gmsh) und dem Rechenkern CalculiX |
| Wofür | Entwürfe, Varianten, Topologie, erste Einschätzung | Nachweise, Kontakt, Plastizität, große Verformung |
| Rechnet auf | Grafikkarte | Prozessor |
| Dauer | Sekunden bis wenige Minuten | Minuten bis Stunden, je nach Netz |

Rapid ist als schnelle Näherung gedacht; Exact ist die Referenz. Der Kontakt in Exact ist noch im **Betastadium**: das Netz
muss dort unter Umständen nachverfeinert werden („Grob“ reicht für Kontaktspannungen nicht aus, „Mittel“ ist deutlich besser).

<p align="center">
  <img src="dokumentation/bilder/v3130_topologie_kragtraeger.png" alt="Topologie-Optimierung eines Kragträgers" width="380">
  <img src="dokumentation/bilder/pr6_hertz_kontaktdruck.png" alt="Kontaktdruck gegen die Hertz-Lösung" width="380"><br>
  <em>Topologie-Optimierung eines Kragträgers · Kontaktdruck im Vergleich mit der Hertzschen Lösung</em>
</p>

## Systemvoraussetzungen

* Windows 10 oder 11 (64 Bit)
* **NVIDIA-Grafikkarte** mit aktuellem Treiber (für Rapid; entwickelt auf einer RTX 3070 Laptop mit 8 GB). Ohne NVIDIA-Karte läuft
  Rapid nur sehr langsam auf dem Prozessor; Exact braucht die Grafikkarte nicht.
* Python 3.12 oder neuer
* Für Exact: den Rechenkern (CalculiX und Gmsh) richtet das Programm auf Knopfdruck ein (Einstellungen → Rechenkern einrichten)

## Schnellstart

```bat
git clone https://github.com/Huibuu/TensorV.git
cd TensorV
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe src\main.py
```

Oder nach der Installation per Doppelklick auf `FEM_starten.bat`. Auf der Startseite des Programms stehen die Beispiele
(Lochplatte, Kragbalken, Schnapphaken, Kühlkörper, Topologie-Kragträger). Eine geführte Einführung finden Sie im Menü Hilfe (?).
Die Bedienung beschreibt [dokumentation/03_bedienung.md](dokumentation/03_bedienung.md).

## Wie TensorV entstanden ist

TensorV ist ein **„Vibe-Coding“-Projekt**: Der gesamte Programmcode, die Tests und die Dokumentation wurden von einer KI
(Claude von Anthropic, über Claude Code) geschrieben. Der Inhaber (Huibuu) hat das Programm vorgegeben, die Ergebnisse geprüft,
die Entscheidungen getroffen und alles am laufenden Programm ausprobiert; er hat den Code nicht selbst geschrieben. Das ist kein
Makel, den man verstecken müsste, aber ein Grund für Vorsicht: Verlassen Sie sich nicht auf „der Code wird schon stimmen“. Die
Validierung gegen Handrechnungen und Literaturwerte (unten) ist deshalb ein fester Teil des Projekts, und Prüfungen durch Menschen
mit Fachwissen, Fehlermeldungen und Verbesserungen sind besonders willkommen.

## Grenzen und Schwächen (ehrlich)

TensorV ist ein junges Programm und **kein zertifiziertes Nachweiswerkzeug**. Was Sie wissen sollten:
* **Kein fertiges Programm zum Doppelklicken.** Es gibt noch keine fertige `.exe` und keinen Installer; Sie brauchen Python und
  müssen die Pakete selbst installieren (siehe Schnellstart). Ein Installer ist geplant, aber noch nicht gebaut.

* **Ergebnisse sind Näherungen.** Sie hängen von Modell, Netz, Werkstoffdaten, Lagern und Lasten ab. Prüfen Sie jedes Ergebnis
  mit einer Handrechnung, einem Versuch oder einem Nachweis nach den geltenden Normen, besonders bei sicherheitsrelevanten Bauteilen.
* **Rapid hängt von der Auflösung ab.** Kleine Kerben und Radien werden schlecht getroffen: ein Kerbradius von 4 Voxeln liegt etwa
  12 % unter dem Sollwert, erst ab etwa 8 Voxeln ist es genau (±2 %). Im Validierungsfall „Lochplatte mit kleinem Loch“ fehlen
  **14,2 %** an der Kerbspannung (Toleranz ±5 %, der Fall ist rot und bleibt es). Auch kleine Zapfen in Verbundkontakten werden zu
  weich (unter etwa 7 Voxel Radius, bis −21 % Steifigkeit). Das Programm warnt davor; Abhilfe: Auflösung erhöhen oder mit Exact nachrechnen.
  Spannungsspitzen an scharfen Innenkanten und Lagerrändern sind Singularitäten und wachsen mit feinerem Netz.
* **Kontakt in Exact ist im Betastadium.** Die Kontaktrechnung ist noch nicht abschließend abgesichert, das Netz muss oft
  nachverfeinert werden („Grob“ reicht für Kontaktspannungen nicht, „Mittel“ ist deutlich besser). Im letzten vollständigen Lauf
  sind mehrere Kontakt- und Zwischenschritt-Prüfungen rot (zum Beispiel Gleitweg je Ausgabezeitpunkt, Kraft hinter einer Kante,
  Spannungen in den Zwischenstellungen); sie stehen offen im [Validierungsbericht](validation/REPORT.md).
* **Exact prüft die Netzkonvergenz nicht selbst.** Ein Ergebnis gilt für das gerechnete Netz; eine automatische Netzstudie gibt es nicht.
  Plastizität rechnet nach der Kennlinie ohne Zeitabhängigkeit. Die Traglast eines ideal-plastischen Balkens lag im Test um 12 % über
  dem Sollwert.
* **Rechenzeit.** Exact mit Kontakt kann Stunden dauern. Die Grafikkarte der Entwicklung (RTX 3070 Laptop) rechnet doppelte
  Genauigkeit nur mit 1/64 der Einfachleistung; andere Karten verhalten sich anders und wurden nicht geprüft.
* **Plattform.** Nur Windows ist getestet; Rapid braucht eine NVIDIA-Karte. Oberfläche und Dokumentation sind deutsch.
* **Umfang.** Keine 2D-Rechnung, keine Dynamik und keine Schwingungen, keine Ermüdung, keine Strömung; Temperatur nur stationär.
  Topologie-Optimierung gibt eine Formempfehlung, keine fertige Konstruktion.
* **Tests.** Nicht alle Tests der Entwicklung sind enthalten (einige brauchen private Modelle). Die Berichtsbilder zeigen die wahre,
  nicht überhöhte Verformung. Einzelne Tests sind rot; ihr Stand steht offen im Bericht.
* **Bedienung.** Es gibt noch Ecken, die ungeschickt oder missverständlich sind; Hilfeseiten können veraltet sein. Bitte melden Sie
  das als Fehler oder Vorschlag.

## Validierung

TensorV wird gegen Handrechnungen und Literaturwerte geprüft (Zugstab, Balken, Rohr nach Lamé, Hohlkugel, Lochplatte, Hertzscher
Kontakt, Reibung, Torsion, Wärmeleitung u. a.; Toleranz höchstens ±5 %). Letzter vollständiger Lauf: **7171 von 7192 Messgrößen
und Prüfungen innerhalb der Toleranz**; die Abweichungen stehen offen im [Validierungsbericht](validation/REPORT.md)
(Ablauf: [dokumentation/30_validierung_tests.md](dokumentation/30_validierung_tests.md)).

## Weiterentwickeln

Eine **eigene Kopie (Fork)** ist ausdrücklich erwünscht (Apache-2.0). **Fehlermeldungen** (Issues) und **Änderungsvorschläge**
(Pull Requests) sind willkommen; der Inhaber prüft sie und übernimmt nur, was er freigibt. Wie Sie das Programm in Ihrer Kopie
einrichten, ändern und testen, steht in [ENTWICKELN.md](ENTWICKELN.md); die Dokumentation beginnt bei
[dokumentation/00_INDEX.md](dokumentation/00_INDEX.md).

## In English

TensorV was written entirely by an AI (Claude Code, "vibe coding") under the direction of its owner, who specified, tested and
decided; it is validated against hand calculations and literature values, but it is not certified software. There is no
ready-made installer or .exe yet. TensorV is a Windows desktop application for finite element analysis of parts: strength, contact, heat conduction and topology
optimization. **Rapid** is a fast voxel solver running on an NVIDIA GPU; **Exact** meshes with Gmsh and solves with CalculiX.
Reports are exported as PDF and PowerPoint. The user interface and documentation are in German; an English version may follow.
Forks, bug reports and pull requests are welcome (see [ENTWICKELN.md](ENTWICKELN.md)); the owner reviews and merges changes.
Licensed under Apache-2.0. Results are approximations and must be verified by a qualified person before use (see disclaimer below).

## Lizenz

TensorV steht unter der **Apache License 2.0** (Datei [LICENSE](LICENSE), Hinweis [NOTICE](NOTICE)). Fremdbibliotheken,
mitgelieferte Programme und Daten mit ihren Lizenzen: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Gmsh und CalculiX laufen als eigene Programme und werden nur über Dateien angesprochen.

## Haftungsausschluss

TensorV berechnet Näherungslösungen. Die Ergebnisse (zum Beispiel Spannungen, Verformungen, Temperaturen, Kräfte, Sicherheiten und optimierte Formen) hängen vom Modell, vom Netz, von den Werkstoffdaten, von den Lagern und Lasten und von den Grenzen des Rechenverfahrens ab. Sie können ungenau, unvollständig oder falsch sein – auch dann, wenn das Programm keine Warnung zeigt.

Lassen Sie jedes Ergebnis vor der Verwendung von einer fachkundigen Person prüfen, zum Beispiel mit einer Handrechnung, einem Versuch oder einem Nachweis nach den geltenden Normen.

Verwenden Sie die Ergebnisse nicht als alleinige Grundlage für die Auslegung sicherheitsrelevanter Bauteile oder für Entscheidungen, bei denen Menschen, Tiere, Sachen oder die Umwelt zu Schaden kommen können. Die Verantwortung für die Verwendung der Ergebnisse liegt beim Anwender.

Das Programm wird unentgeltlich und so, wie es ist, unter der Apache License 2.0 bereitgestellt (Abschnitte 7 und 8 der Lizenz). Für Richtigkeit, Vollständigkeit und Eignung für einen bestimmten Zweck wird keine Gewähr übernommen. Die Haftung ist ausgeschlossen, soweit das Gesetz dies zulässt. Unberührt bleibt die Haftung bei Vorsatz und grober Fahrlässigkeit, für Schäden an Leben, Körper oder Gesundheit, nach dem Produkthaftungsgesetz sowie in allen anderen Fällen, in denen das Gesetz sie zwingend vorschreibt.

Derselbe Text erscheint beim ersten Programmstart (einmal bestätigen), im Fenster „Über TensorV und Lizenzen“ und in
jedem Rechenbericht (Abschnitt 5, Fußzeile jeder Seite).

