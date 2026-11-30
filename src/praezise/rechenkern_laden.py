"""Rechenkern CalculiX auf Knopfdruck einrichten (LZ3, Entscheid, Doku 50 § 7.7).

TensorV liefert `ccx_static.exe` nicht mit (Lizenz: CalculiX nur GPL-2 mit eingebautem PaStiX unter LGPL-3, Doku 50
§ 2.2b). Stattdessen lädt der Anwender auf Knopfdruck **genau das geprüfte Paket** beim Autor (dhondt.de):
1. Paket `calculix_2.23_4win.zip` herunterladen (https, sonst http) – Größe und SHA-256 müssen stimmen,
2. daraus nur `ccx_static.exe` entpacken – SHA-256 muss stimmen,
3. nach `%LOCALAPPDATA%\\TensorV\\rechenkern\\bin` legen (immer beschreibbar; `ccx_lauf.finde_ccx` sucht dort).
Eine andere Datei (neue Version, verändertes Paket) wird abgelehnt – so rechnen alle mit derselben Version.

Gefragt wird beim ersten Programmstart (einmal) und bei jedem Exact-Rechnen, solange der Rechenkern fehlt; dazu Menü
Hilfe → „Rechenkern einrichten …“. Ohne Bildschirm (Tests) wird nie gefragt.
"""
import hashlib
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile

VERSION = "2.23"
QUELLEN = (                                              # Reihenfolge = Versuche; Inhalt prüft die Prüfsumme, nicht die Quelle
    "https://www.dhondt.de/calculix_2.23_4win.zip",
    "http://www.dhondt.de/calculix_2.23_4win.zip",
    # Ersatzquelle (eigene Kopie) nur nach Entscheid des Nutzers eintragen: das wäre eine Weitergabe (Doku 50 § 7.7).
)
PAKET_BYTES = 61_675_985
PAKET_SHA256 = "87fc4e1721df37370ec67d0a244bb14f9bf804b0a95df49e2ae7369d30ec72e8"
EXE_NAME = "ccx_static.exe"
EXE_IM_PAKET = "calculix_2.23_4win/ccx_static.exe"
EXE_SHA256 = "e18360eb32a5cd48f91a212c57069212cd8e27d2f798a599a78106bd0b3ecc1f"
ZEITLIMIT_S = 30                                         # je Verbindungsversuch / Lesevorgang
SCHLUESSEL_GEFRAGT = "rechenkern/beim_start_gefragt"


class LadeFehler(RuntimeError):
    """Einrichten fehlgeschlagen; Text ist für den Anwender geschrieben (Ursache und Abhilfe)."""


class Abgebrochen(LadeFehler):
    pass


def ziel_ordner():
    """%LOCALAPPDATA%\\TensorV\\rechenkern\\bin (ohne Datenübernahme, auch im Rechenprozess billig)."""
    from src import appdaten
    return os.path.join(appdaten._basis_lokal(), appdaten.NAME, "rechenkern", "bin")


def _sha256(pfad):
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _herunterladen(url, datei, fortschritt, abbrechen):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "TensorV"}),
                                timeout=ZEITLIMIT_S) as r, open(datei, "wb") as f:
        gesamt = int(r.headers.get("Content-Length") or PAKET_BYTES)
        geladen = 0
        while True:
            if abbrechen and abbrechen():
                raise Abgebrochen("Einrichten abgebrochen – es wurde nichts verändert.")
            block = r.read(1 << 16)
            if not block:
                break
            f.write(block)
            geladen += len(block)
            if geladen > PAKET_BYTES * 2:
                raise LadeFehler("Die Datei auf dem Server ist viel größer als erwartet – vermutlich eine andere Version.")
            if fortschritt:
                fortschritt(geladen, gesamt)


def einrichten(ziel=None, quellen=None, fortschritt=None, abbrechen=None):
    """Lädt, prüft und legt `ccx_static.exe` ab. Rückgabe: Pfad der Datei. Wirft LadeFehler (bzw. Abgebrochen).
    `fortschritt(geladen, gesamt)` und `abbrechen()` dürfen aus einem anderen Faden aufgerufen werden."""
    ziel = ziel or ziel_ordner()
    quellen = list(quellen or QUELLEN)
    with tempfile.TemporaryDirectory(prefix="tensorv_rechenkern_") as tmp:
        paket = os.path.join(tmp, "paket.zip")
        letzte = None
        for url in quellen:
            try:
                _herunterladen(url, paket, fortschritt, abbrechen)
                letzte = None
                break
            except Abgebrochen:
                raise
            except LadeFehler as e:
                letzte = e
            except (urllib.error.URLError, OSError, ValueError) as e:
                letzte = e
        if letzte is not None:
            if isinstance(letzte, LadeFehler):
                raise letzte
            raise LadeFehler("Der Rechenkern konnte nicht heruntergeladen werden (keine Verbindung zu dhondt.de).\n"
                             f"Ursache: {letzte}\n"
                             "Abhilfe: Internetverbindung prüfen und es erneut versuchen (Hilfe → „Rechenkern einrichten …“ "
                             "oder beim nächsten Rechnen im Modus Exact).")
        if os.path.getsize(paket) != PAKET_BYTES or _sha256(paket) != PAKET_SHA256:
            raise LadeFehler("Die heruntergeladene Datei ist nicht das geprüfte Paket CalculiX 2.23 (Fingerabdruck stimmt "
                             "nicht). Vermutlich hat der Autor die Datei ersetzt oder die Übertragung war fehlerhaft.\n"
                             "Abhilfe: es später erneut versuchen. Bleibt der Fehler, braucht TensorV eine Aktualisierung "
                             "(eine andere CalculiX-Version wird bewusst nicht verwendet).")
        try:
            with zipfile.ZipFile(paket) as z:
                with z.open(EXE_IM_PAKET) as quelle, open(os.path.join(tmp, EXE_NAME), "wb") as aus:
                    shutil.copyfileobj(quelle, aus, 1 << 20)
        except (KeyError, zipfile.BadZipFile) as e:
            raise LadeFehler(f"Das Paket ließ sich nicht entpacken ({e}).")
        neu = os.path.join(tmp, EXE_NAME)
        if _sha256(neu) != EXE_SHA256:
            raise LadeFehler("Der entpackte Rechenkern hat nicht den erwarteten Fingerabdruck – er wird nicht verwendet.")
        try:
            os.makedirs(ziel, exist_ok=True)
            zwischen = os.path.join(ziel, EXE_NAME + ".neu")
            shutil.copyfile(neu, zwischen)
            os.replace(zwischen, os.path.join(ziel, EXE_NAME))
        except OSError as e:
            raise LadeFehler(f"Der Rechenkern konnte nicht abgelegt werden ({e}).\nZiel: {ziel}\n"
                             "Abhilfe: freien Speicherplatz prüfen (ca. 100 MB) und es erneut versuchen.")
    with open(os.path.join(ziel, "HERKUNFT.txt"), "w", encoding="utf-8") as f:
        f.write(f"CalculiX {VERSION} ccx_static.exe, vom Anwender über TensorV vom Autor geladen ({quellen[0]}).\n"
                f"SHA-256 Paket {PAKET_SHA256}\nSHA-256 ccx_static.exe {EXE_SHA256}\n"
                "Lizenz: GNU General Public License Version 2; Quelltext: https://www.dhondt.de/ccx_2.23.src.tar.bz2\n")
    return os.path.join(ziel, EXE_NAME)


def fehlt():
    """True, wenn kein Rechenkern gefunden wird."""
    from src.praezise import ccx_lauf as C
    try:
        C.finde_ccx()
        return False
    except C.RechenkernFehlt:
        return True


# ------------------------------------------------------------------------------------------------ Oberfläche
FRAGE_TITEL = "Rechenkern für den Modus Exact einrichten"
FRAGE_TEXT = (
    "Für den Modus <b>Exact</b> braucht TensorV den Rechenkern <b>CalculiX {v}</b>. Ohne ihn funktioniert nur der "
    "Modus <b>Rapid</b>.<br><br>"
    "TensorV kann ihn jetzt automatisch einrichten: Download vom Autor (dhondt.de, kostenlos, ca. 60 MB, "
    "etwa eine Minute), Prüfung, fertig. Dafür ist eine Internetverbindung nötig.<br><br>"
    "<small>CalculiX steht unter der GNU General Public License Version 2 (Autor: Guido Dhondt).</small>")


def _ohne_bildschirm():
    from PySide6.QtWidgets import QApplication
    return QApplication.platformName() == "offscreen"


def anbieten(win, grund="", nachfragen=None, ziel=None, quellen=None):
    """Fragt, ob der Rechenkern eingerichtet werden soll, und richtet ihn mit Fortschrittsanzeige ein.
    Rückgabe True = Rechenkern ist (jetzt) da. `nachfragen=False` (Standard ohne Bildschirm): nicht fragen."""
    from PySide6.QtWidgets import QMessageBox
    if not fehlt() and ziel is None:
        return True
    if nachfragen is None:
        nachfragen = not _ohne_bildschirm()
    if not nachfragen:
        return False
    box = QMessageBox(win)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(FRAGE_TITEL)
    box.setText((f"<p>{grund}</p>" if grund else "") + FRAGE_TEXT.format(v=VERSION))
    ja = box.addButton("Jetzt einrichten", QMessageBox.AcceptRole)
    box.addButton("Später", QMessageBox.RejectRole)
    box.setDefaultButton(ja)
    box.exec()
    if box.clickedButton() is not ja:
        return False
    return einrichten_mit_anzeige(win, ziel=ziel, quellen=quellen)


def einrichten_mit_anzeige(win, ziel=None, quellen=None):
    """Einrichten in einem eigenen Faden mit Fortschrittsfenster (Abbrechen möglich). Rückgabe True bei Erfolg."""
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QMessageBox, QProgressDialog
    stand = {"geladen": 0, "gesamt": PAKET_BYTES, "fertig": False, "fehler": None, "pfad": None, "abbruch": False}
    dlg = QProgressDialog("CalculiX wird heruntergeladen …", "Abbrechen", 0, 1000, win)
    dlg.setWindowTitle(FRAGE_TITEL)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    dlg.canceled.connect(lambda: stand.__setitem__("abbruch", True))

    def lauf():
        try:
            stand["pfad"] = einrichten(ziel, quellen, lambda g, n: stand.update(geladen=g, gesamt=n),
                                       lambda: stand["abbruch"])
        except LadeFehler as e:
            stand["fehler"] = e
        except Exception as e:                                  # noqa: BLE001 – dem Anwender zeigen, nicht abstürzen
            stand["fehler"] = LadeFehler(f"Unerwarteter Fehler beim Einrichten: {e}")
        stand["fertig"] = True

    schleife = QEventLoop()
    takt = QTimer()
    takt.setInterval(100)

    def zeigen():
        n = max(1, stand["gesamt"])
        dlg.setValue(min(999, int(1000 * stand["geladen"] / n)))
        dlg.setLabelText(f"CalculiX wird heruntergeladen … {stand['geladen'] / 1e6:.0f} von {n / 1e6:.0f} MB"
                         if stand["geladen"] < n else "Prüfen und einrichten …")
        if stand["fertig"]:
            takt.stop()
            schleife.quit()

    takt.timeout.connect(zeigen)
    faden = threading.Thread(target=lauf, daemon=True)
    faden.start()
    takt.start()
    dlg.show()
    schleife.exec()
    faden.join(timeout=5)
    dlg.close()
    if stand["fehler"] is not None:
        if not isinstance(stand["fehler"], Abgebrochen):
            QMessageBox.warning(win, FRAGE_TITEL, str(stand["fehler"]))
        return False
    QMessageBox.information(win, FRAGE_TITEL, "Rechenkern eingerichtet – der Modus Exact ist jetzt bereit.")
    try:
        win.statusBar().showMessage("Rechenkern CalculiX eingerichtet – Exact ist bereit.", 10000)
    except Exception:                                           # noqa: BLE001
        pass
    return True


def beim_start_anbieten(win, einstellungen=None, nachfragen=None):
    """Beim ersten Programmstart einmal fragen (Nein → beim Rechnen in Exact erneut). Rückgabe wie `anbieten`."""
    if not fehlt():
        return True
    if nachfragen is None:
        nachfragen = not _ohne_bildschirm()
    if not nachfragen:
        return False
    if einstellungen is None:
        from src.tutorial import _einstellungen
        einstellungen = _einstellungen(win)
    if str(einstellungen.value(SCHLUESSEL_GEFRAGT, "") or "") == "ja":
        return False
    einstellungen.setValue(SCHLUESSEL_GEFRAGT, "ja")
    einstellungen.sync()
    return anbieten(win, nachfragen=True)
