# Dokumentation – TensorV

Diese Dokumentation beschreibt das Programm so ausführlich, dass für eine Änderung meist nur der passende Abschnitt gelesen werden
muss. **Nicht alles lesen:** unten den Abschnitt suchen, nur ihn öffnen. Zeilenangaben sind Orientierung; maßgeblich sind Datei- und
Funktionsnamen. Zum Einstieg: [../README.md](../README.md), zum Weiterentwickeln: [../ENTWICKELN.md](../ENTWICKELN.md).

## Anwender
| Dokument | Inhalt |
|---|---|
| [02 Installation, Start, Tests](02_installation_start_tests.md) | Einrichten, Start, Testaufrufe |
| [03 Bedienung](03_bedienung.md) | Fensteraufbau, Reiter, Ablauf, Tastatur, Schnitt, Varianten |
| [04 Bericht und Export](04_bericht.md) | PDF, PowerPoint mit eigener Vorlage, Daten, Topologie-Form |
| [05 Materialstudie](05_materialstudie.md) | Werkstoff je Lastfall vergleichen |
| [06 Rechnen und Meldungen](06_exact_rechnen.md) | Rückfragen, Dauer, Hinweise |
| [53 Einsteigertutorial](53_einsteiger.md) | geführte Einführung |

## Programm
| Dokument | Inhalt |
|---|---|
| [01 Überblick und Architektur](01_ueberblick_architektur.md) | Zweck, Technik, Ordner, Datenfluss |
| [10 Hauptfenster](10_main_window.md) | Zustand, Bäume, Signale, Methoden |
| [11 Randbedingungen](11_randbedingungen.md) | Lager, Lasten, Kennungen, Umsetzung im Löser |
| [12 Projekt speichern/laden](12_projekt_speichern_laden.md) | Projektordner, Dateiformat |
| [13 Ergebnisanzeige](13_ergebnisanzeige.md) | Ergebnisgrößen, Anzeige, Messen |
| [14 Schnittansicht](14_schnittansicht.md) · [15 Varianten](15_varianten_vergleich.md) · [16 Modell-Austausch](16_modell_austausch.md) | Schnitt, Varianten und Vergleich, STEP-Update |
| [17 Screenshot, Fortschritt, Einstellungen](17_screenshot_fortschritt_einstellungen.md) · [18 Geometrie anpassen](18_geometrie_anpassen.md) · [34 Oberfläche](34_ui.md) | Oberfläche |
| [37 Python-Schnittstelle](37_python_schnittstelle.md) | Projekte ohne Fenster rechnen |
| [49 Rechenbericht](49_autodokumentation.md) | Aufbau des PDF-Berichts |

## Rechnen (Rapid und Exact)
| Dokument | Inhalt |
|---|---|
| [20 Import und Voxelisierung](20_geometrie_import_voxelisierung.md) · [21 Löser](21_solver.md) · [22 Multigrid](22_multigrid.md) · [23 Feldabbildung](23_feldabbildung.md) · [24 Mathematik](24_mathematik_kennwerte.md) | Rapid |
| [25 Baugruppen und Kontakt](25_kontakt.md) · [26 Elementgenauigkeit](26_elementgenauigkeit_locking.md) | Kontakt, Locking |
| [27 Geschwindigkeit](27_geschwindigkeit.md) · [44 Augmented Lagrange](44_augmented_lagrange_geschwindigkeit.md) | Zeitbilanz, Messungen |
| [28 Genauigkeit](28_genauigkeit_ausbau.md) · [31 Ausbauplan](31_ausbauplan_genauigkeit.md) · [32 Hinweise und Warnungen](32_warnungen.md) · [45 Konvergenzstudie](45_konvergenzstudie.md) | Genauigkeit und Vertrauen |
| [29 Ergebnis-Export](29_ergebnis_export.md) · [38 Submodell](38_submodell.md) · [43 Lagerspannungen (Vorbereitung)](43_lager_spannungen_vorbereitung.md) | Export, Detailzoom |
| [39 Topologieoptimierung](39_topologieoptimierung.md) · [47 Wärmedehnung](47_waermedehnung.md) · [48 Lastschritte](48_lastschritte.md) · [52 Werkstoffe nichtlinear](52_werkstoffe_nichtlinear.md) · [60 Temperaturanalyse](60_temperaturanalyse_konzept.md) | Themen |
| [51 Exact (Tetraedernetz, CalculiX)](51_praezisionsrechnung.md) | Rechenkern, Netz, Kontakt, Ergebnisse |

## Qualität und Regeln
| Dokument | Inhalt |
|---|---|
| [30 Validierung und Tests](30_validierung_tests.md) | Validierungsfälle, Regressionstests, Läufer |
| [33 Wichtige Entscheidungen und Messwerte](33_entscheidungen_messwerte.md) | Zusammenfassung der Entwicklung: Entscheidungen, Messwerte, Grenzen |
| [40 Konventionen und Fallstricke](40_konventionen_fallstricke.md) | Regeln und bekannte Stolperstellen |
| [50 Lizenzen](50_lizenzen.md) | Bestand, Pflichten, Entscheidungen; siehe auch [../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) |
