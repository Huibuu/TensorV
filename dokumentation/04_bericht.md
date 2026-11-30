# 04 – Bericht und Export

[← Bedienung](03_bedienung.md)

Alles auf dieser Seite finden Sie im Reiter **Bericht**. Voraussetzung ist ein gültiges Ergebnis: Steht am Ergebnis das gelbe Band
„Ergebnis veraltet“, rechnen Sie zuerst neu. Es gilt jeweils das angezeigte Ergebnis (Rapid oder Exact).

## Bericht (PDF)

Knopf **Bericht (PDF)**: Dateiname wählen, ein Fortschrittsfenster zeigt die Bilder, danach öffnet sich der Bericht.

| Abschnitt | Inhalt |
|---|---|
| 1 Systembeschreibung | Bauteile, Werkstoffe, Netz, Kontakte, Materialstudie |
| 2 Randbedingungen | Lager und Lasten mit Bildern |
| 3 Ergebnisse | Bilder, größte Werte mit Ort, Lagerreaktionen und Kräftebilanz, Kontaktkräfte, Temperatur, Exact-Angaben |
| 4 Nachweis | Auslastung und Sicherheit je Bauteil mit eingesetzten Zahlen |
| 5 Verlässlichkeit | alle Hinweise, Konvergenzstudie, Grenzen, Validierungsstand, Haftungsausschluss |

* **Bericht anpassen** wählt Abschnitte, Bilder und Titel.
* Ist die Rechnung abgebrochen oder nicht auskonvergiert, steht das fett im Bericht (**Teilergebnis**). Solche Werte nicht als
  Nachweis verwenden.
* Bei mehreren Lastfällen gilt der Bericht für den angezeigten Lastfall; bei einer [Materialstudie](05_materialstudie.md) enthält er
  Bilder und Nachweis für jeden Werkstoff.

## Bericht (PowerPoint)

Knopf **Bericht (PowerPoint)**: dieselben Inhalte als Folien, die Sie weiterbearbeiten können. Die Gliederung entspricht dem PDF; auf
der Folie zur Von-Mises-Spannung kommen Nahaufnahmen der kritischsten Stellen dazu. Lange Tabellen laufen auf Folgefolien weiter.

**Eigene Vorlage** (Logo, Farben, Schrift): Einstellungen (Zahnrad) → **PowerPoint-Vorlage …**.

1. **Vorlagen-Ordner öffnen**. Das ist der Ordner `vorlagen` im Programmordner von TensorV (dort liegen `TensorV_Bericht.pptx`,
   die mitgelieferte Vorlage, und die Anleitung `LIESMICH.md`). Legen Sie eine **Kopie** der Vorlage an, am besten **außerhalb**
   des Programmordners, zum Beispiel unter `Dokumente\Meine_Vorlage.pptx`; so bleibt sie bei einem Programm-Update erhalten.
2. Die Kopie in PowerPoint anpassen. Die Namen der Folienlayouts und Platzhalter nicht ändern (Anleitung: `LIESMICH.md` im Ordner `vorlagen`).
3. **Eigene Vorlage wählen …** und Ihre Kopie auswählen. Mit **Mitgelieferte verwenden** kehren Sie zurück.

Fehlt in Ihrer Vorlage etwas, benutzt das Programm die mitgelieferte und nennt in einer Meldung, was fehlt.

## Daten weitergeben

| Knopf | Ergebnis |
|---|---|
| **Messwerte (Excel)** | Messpunkte und Messlinien über alle Lastschritte und Stellungen als Excel-Datei oder CSV |
| **Knotenwerte (CSV)** | alle Knotenpunkte mit allen Feldern als Tabelle |
| **Ergebnis (VTU)** | alle Felder für ParaView |
| **Modell (STEP)** | das Modell als CAD-Datei oder STL |

**Topologie-Form weitergeben:** Liegt eine optimierte Form vor, fragt **Modell (STEP)**, ob die Form oder das Modell ohne Form
gespeichert werden soll. Die Form besteht aus vielen kleinen ebenen Flächen (facettiert), deshalb ist die Datei groß. STL ist meist
der bessere Weg. Dasselbe leistet **Form exportieren …** im Ergebnisfenster der Topologie.

## Zahlen

Zahlen erscheinen mit Dezimalkomma und im eingestellten Einheitensystem (Einstellungen → Einheiten …).
