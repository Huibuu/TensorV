# Vorlage anpassen (Bericht als PowerPoint)

`TensorV_Bericht.pptx` ist die mitgelieferte Vorlage. Sie liegt im Ordner `vorlagen` im Programmordner von TensorV (neben dieser
Datei; im Programm öffnet ihn **Einstellungen → PowerPoint-Vorlage … → Vorlagen-Ordner öffnen**). Der Befehl
**Bericht → Bericht (PowerPoint)** füllt die Vorlage mit den Folien der aktuellen Rechnung.

## So geht es
1. `TensorV_Bericht.pptx` **kopieren** (z. B. nach „Dokumente\Meine_Vorlage.pptx“). Das Original bleibt unverändert.
2. Die Kopie in PowerPoint öffnen: **Ansicht → Folienmaster**.
   - **Logo:** auf der obersten Folie (dem Master) **Einfügen → Bilder** und das Logo oben rechts ablegen
     (dort ist Platz frei, etwa 40 × 14 mm). Es erscheint dann auf allen Folien.
   - **Farben:** **Folienmaster → Farben → Farben anpassen** (Akzent 1 färbt Streifen und Tabellenköpfe).
   - **Schrift:** **Folienmaster → Schriftarten → Schriftarten anpassen**. Bitte eine Schrift wählen, die auf den
     Rechnern der Empfänger vorhanden ist (z. B. Calibri oder Arial).
   - Platzhalter dürfen verschoben und in der Größe geändert werden.
3. Speichern (`.pptx` oder `.potx`).
4. In TensorV: **Einstellungen (Zahnrad) → PowerPoint-Vorlage … → Eigene Vorlage wählen**.

## Nicht umbenennen
TensorV findet die Stellen allein über diese Namen (Groß-/Kleinschreibung ist egal):

| Layout | Platzhalter |
|---|---|
| Titel | Titel, Untertitel, Angaben |
| Abschnitt | Titel, Untertitel |
| Bild groß | Titel, Bild, Unterschrift |
| Bild und Text | Titel, Bild, Text |
| Tabelle | Titel, Tabelle, Unterschrift |
| Bewertung | Titel, Ampel, Text, Tabelle |
| Bild mit Nahaufnahmen | Titel, Bild, Nahaufnahmen, Unterschrift |
| Text | Titel, Text, Unterschrift |

Der Platzhalter „Nahaufnahmen“ gibt nur die Fläche vor, in der die kleinen Ausschnittbilder der höchsten Spannungen
angeordnet werden (bis zu vier).

Platzhalternamen sieht man in der Folienmaster-Ansicht unter **Start → Anordnen → Auswahlbereich**.
Fehlt ein Layout oder ein Platzhalter (oder ist die Datei nicht mehr da), verwendet TensorV die mitgelieferte Vorlage
und sagt, was fehlt.

Weitere Layouts und Beispielfolien in der eigenen Vorlage stören nicht; Beispielfolien werden im Bericht nicht
übernommen. Die Farben der Ampel (grün, gelb, rot) sind fest.

Neu erzeugen lässt sich die mitgelieferte Vorlage mit `venv\Scripts\python.exe vorlagen\erzeuge_vorlage.py`.
