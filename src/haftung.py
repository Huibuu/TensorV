"""Haftungsausschluss für Simulationsergebnisse (LZ3, Doku 50 § 7).

Eine Quelle für alle Stellen, an denen der Text erscheint: Bestätigung beim ersten Programmstart, Über-Dialog,
Rechenbericht (Abschnitt 5 und Fußzeile jeder PDF-Seite), VTU-Export (Feld „Hinweis“) und README.md.
Die Texte stehen je Sprache in `TEXTE`; für die englische Oberfläche (EN-Pakete) dort einen Eintrag "en" mit denselben
Schlüsseln ergänzen – `text(sprache)` fällt sonst auf Deutsch zurück.

Ändert sich der Inhalt des Haftungstexts, `STAND` erhöhen: dann fragt das Programm beim nächsten Start erneut nach.
Der Text ist bewusst so gefasst, dass er nach deutschem Recht nicht insgesamt unwirksam wird (Vorsatz, grobe
Fahrlässigkeit, Leben/Körper/Gesundheit und Produkthaftung werden nicht ausgeschlossen) und zu Apache-2.0 §§ 7–8 passt.
Keine Rechtsberatung (Doku 50 § 7).
"""

STAND = "1"                                   # Fassung des Texts; höher setzen, wenn sich der Inhalt ändert
SCHLUESSEL = "haftung/bestaetigt"             # Einstellung: bestätigte Fassung (leer = noch nie bestätigt)

TEXTE = {
    "de": {
        "titel": "Haftungsausschluss",
        "kurz": "Ergebnisse ohne Gewähr – Näherungen, vor Verwendung fachkundig prüfen (siehe Haftungsausschluss)",
        "absaetze": (
            "TensorV berechnet Näherungslösungen. Die Ergebnisse (zum Beispiel Spannungen, Verformungen, Temperaturen, "
            "Kräfte, Sicherheiten und optimierte Formen) hängen vom Modell, vom Netz, von den Werkstoffdaten, von den "
            "Lagern und Lasten und von den Grenzen des Rechenverfahrens ab. Sie können ungenau, unvollständig oder "
            "falsch sein – auch dann, wenn das Programm keine Warnung zeigt.",
            "Lassen Sie jedes Ergebnis vor der Verwendung von einer fachkundigen Person prüfen, zum Beispiel mit einer "
            "Handrechnung, einem Versuch oder einem Nachweis nach den geltenden Normen.",
            "Verwenden Sie die Ergebnisse nicht als alleinige Grundlage für die Auslegung sicherheitsrelevanter Bauteile "
            "oder für Entscheidungen, bei denen Menschen, Tiere, Sachen oder die Umwelt zu Schaden kommen können. "
            "Die Verantwortung für die Verwendung der Ergebnisse liegt beim Anwender.",
            "Das Programm wird unentgeltlich und so, wie es ist, unter der Apache License 2.0 bereitgestellt "
            "(Abschnitte 7 und 8 der Lizenz). Für Richtigkeit, Vollständigkeit und Eignung für einen bestimmten Zweck "
            "wird keine Gewähr übernommen. Die Haftung ist ausgeschlossen, soweit das Gesetz dies zulässt. Unberührt "
            "bleibt die Haftung bei Vorsatz und grober Fahrlässigkeit, für Schäden an Leben, Körper oder Gesundheit, "
            "nach dem Produkthaftungsgesetz sowie in allen anderen Fällen, in denen das Gesetz sie zwingend vorschreibt.",
        ),
        "frage": "Bitte lesen Sie den Hinweis und bestätigen Sie ihn einmal, bevor Sie das Programm benutzen.",
        "ja": "Gelesen und verstanden",
        "nein": "Programm beenden",
    },
}


def text(sprache="de"):
    """Texte der Sprache (Wörterbuch mit titel, kurz, absaetze, frage, ja, nein); unbekannte Sprache → Deutsch."""
    return TEXTE.get(sprache, TEXTE["de"])


def kurz(sprache="de"):
    """Eine Zeile für Fußzeilen (PDF-Bericht) und Dateihinweise (VTU)."""
    return text(sprache)["kurz"]


def kurz_ascii(sprache="de"):
    """Kurzhinweis nur mit ASCII-Zeichen (VTK speichert in VTU-Dateien keine Umlaute): ä → ae, „–“ → „-“ …"""
    t = kurz(sprache)
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss"), ("–", "-")):
        t = t.replace(a, b)
    return t.encode("ascii", "replace").decode("ascii")


def klartext(sprache="de"):
    """Ganzer Text als Klartext (Absätze durch Leerzeile getrennt), für Dateien und Prüfungen."""
    t = text(sprache)
    return t["titel"] + "\n\n" + "\n\n".join(t["absaetze"])


def html(sprache="de", ueberschrift=True):
    """Ganzer Text als HTML (für Über-Dialog und Bestätigung)."""
    from html import escape
    t = text(sprache)
    kopf = f"<h3>{escape(t['titel'])}</h3>" if ueberschrift else ""
    return kopf + "".join(f"<p>{escape(a)}</p>" for a in t["absaetze"])


# ------------------------------------------------------------------------------------------------ erster Programmstart
def bestaetigt(einstellungen):
    """True, wenn die aktuelle Fassung (`STAND`) schon bestätigt wurde."""
    return str(einstellungen.value(SCHLUESSEL, "") or "") == STAND


def setze_bestaetigt(einstellungen, wert=True):
    einstellungen.setValue(SCHLUESSEL, STAND if wert else "")
    einstellungen.sync()


def dialog(parent=None, sprache="de"):
    """Fenster zur einmaligen Bestätigung (Qt erst hier importiert, damit das Modul ohne Qt importierbar bleibt).
    Attribute: text (Textfeld), ja, nein (Tasten)."""
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTextBrowser, QVBoxLayout
    t = text(sprache)
    d = QDialog(parent)
    d.setWindowTitle(f"TensorV – {t['titel']}")
    d.setModal(True)
    d.resize(620, 470)
    lay = QVBoxLayout(d)
    frage = QLabel(t["frage"])
    frage.setWordWrap(True)
    lay.addWidget(frage)
    d.text = QTextBrowser()
    d.text.setHtml(html(sprache))
    lay.addWidget(d.text, 1)
    d.tasten = QDialogButtonBox()
    d.ja = d.tasten.addButton(t["ja"], QDialogButtonBox.AcceptRole)
    d.nein = d.tasten.addButton(t["nein"], QDialogButtonBox.RejectRole)
    d.ja.setDefault(True)
    d.tasten.accepted.connect(d.accept)
    d.tasten.rejected.connect(d.reject)
    lay.addWidget(d.tasten)
    return d


def beim_start_pruefen(win, einstellungen=None, nachfragen=None):
    """Beim Programmstart: ist die aktuelle Fassung noch nicht bestätigt, fragt ein Fenster einmal nach.
    Rückgabe True = weiter (bestätigt oder ohne Bildschirm übersprungen), False = Anwender will beenden.
    `nachfragen`: Fenster zeigen (Standard: nicht ohne Bildschirm, damit Tests nicht hängen)."""
    from PySide6.QtWidgets import QApplication, QDialog
    if einstellungen is None:
        from src.tutorial import _einstellungen
        einstellungen = _einstellungen(win)
    if bestaetigt(einstellungen):
        return True
    if nachfragen is None:
        nachfragen = QApplication.platformName() != "offscreen"
    if not nachfragen:
        return True
    d = dialog(win)
    if d.exec() == QDialog.Accepted:
        setze_bestaetigt(einstellungen)
        return True
    return False
