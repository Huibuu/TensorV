# testart: cpu
"""
UA8 (Doku 57 § 2.2 E1, § 4 U114–U119, U123, § 6.1): Ablauf Rapid → Vernetzen → Exact in der Oberfläche.

Prüft zunächst den Zustand (ohne Rechnung): Exact-Netzeinstellungen machen nur das Exact-Ergebnis veraltet,
nie das Rapid-Ergebnis; danach ist „Verfeinern aus Rapid“ wieder nutzbar.

Aufruf: venv\\Scripts\\python.exe tests\\test_ua8.py     (offscreen, keine Rechnung)
"""
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


class _Stub:
    """Ersatz für einen VTK-Actor (nur Sichtbarkeit); Zustand, keine Darstellung."""
    def __init__(self):
        self.vis = True
        self.mapper = self                                   # _update_steps liest mapper.GetInput().n_cells (Titel „Voxelnetz erzeugen (n Voxel)“)
        self.n_cells = 0

    def GetInput(self):
        return self

    def SetVisibility(self, v):
        self.vis = bool(v)

    def GetVisibility(self):
        return self.vis


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings                                                          # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                       # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                          # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ua8_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: QMessageBox.Yes))


def pump(n=8):
    for _ in range(n):
        app.processEvents()


w = M.MainWindow()
w.show()
pump()

print("== E1 Exact-Einstellungen machen nur Exact veraltet", flush=True)
# Ein gültiges Rapid-Ergebnis vortäuschen (nur Zustandsflags, keine Rechnung)
w.computed_results = {"nodal_stress_vm": [0.0]}
w.actors["voxel"] = [_Stub()]
w._results_stale = False
check("Rapid-Ergebnis vor Änderung nutzbar", w.einstellungen_voxel_nutzbar())

w.praezise_ergebnis = {"dummy": True}
w._praezise_stale = False
w._praezise_einst_veraltet("Netzeinstellungen Exact geändert (Test)")
check("Exact-Ergebnis veraltet", w._praezise_stale is True)
check("Rapid-Ergebnis NICHT veraltet", w._results_stale is False)
check("Rapid-Feinheit (Voxel) weiter nutzbar", w.einstellungen_voxel_nutzbar())
check("Rapid-Ergebnis-Daten erhalten", w.computed_results is not None and w.actors.get("voxel"))

print("== 2 Verfeinern aus Rapid: ausgegraut ohne Rapid-Ergebnis", flush=True)
w.computed_results = None
w.actors["voxel"] = []
check("ohne Rapid-Ergebnis nicht nutzbar", not w.einstellungen_voxel_nutzbar())
w.computed_results = {"nodal_stress_vm": [0.0]}
w.actors["voxel"] = [_Stub()]
w._results_stale = False
check("mit Rapid-Ergebnis wieder nutzbar", w.einstellungen_voxel_nutzbar())

print("== 2b Knopf „Verfeinern aus Rapid“ ausgegraut mit Grund", flush=True)
w.computed_results = None
w.actors["voxel"] = []
w._praezise_knoepfe()
check("Knopf ohne Rapid-Ergebnis deaktiviert", not w.praezise_verfeinern_btn.isEnabled())
check("Grund im Hinweis genannt", "Rapid" in w.praezise_verfeinern_btn.toolTip()
      and "Noch kein Rapid-Ergebnis" in w.praezise_verfeinern_btn.toolTip(), w.praezise_verfeinern_btn.toolTip()[-80:])
w.computed_results = {"nodal_stress_vm": [0.0]}
w.actors["voxel"] = [_Stub()]
w._results_stale = True
w._praezise_knoepfe()
check("Knopf bei veraltetem Rapid-Ergebnis deaktiviert mit anderem Grund",
      not w.praezise_verfeinern_btn.isEnabled() and "veraltet" in w.praezise_verfeinern_btn.toolTip())
w._results_stale = False
w._praezise_knoepfe()
check("Knopf mit gültigem Rapid-Ergebnis aktiv", w.praezise_verfeinern_btn.isEnabled())

print("== 2c Moduswechsel Rapid ↔ Exact 5× ohne Verlust", flush=True)
w.contacts = [{"part_a": 0, "part_b": 1, "type": "bonded", "marke": "kontakt-marke"}]    # TR3: Dict statt Text – der Modellbaum liest c.get(...) (KB2)
ergebnis_vorher = w.computed_results
kontakt_vorher = w.contacts
w.praezise_ergebnis = None          # Exact ohne Ergebnis: Wechsel prüft nur Rapid-Daten und Kontakt
vox_vorher = w.actors.get("voxel")
w.actors["voxel"] = []              # Darstellung der Voxel-Hülle im Test nicht nachgebildet; Daten bleiben
fehler = None
try:
    for _ in range(5):
        w.set_modus("praezise")
        pump(2)
        w.set_modus("schnell")
        pump(2)
except Exception as e:                                       # noqa: BLE001
    fehler = e
w.actors["voxel"] = vox_vorher
check("5× Wechsel ohne Ausnahme", fehler is None, repr(fehler)[:120])
check("Rapid-Ergebnis nach 5× Wechsel erhalten", w.computed_results is ergebnis_vorher)
check("Kontakt-Daten nach 5× Wechsel erhalten", w.contacts is kontakt_vorher)
check("Rapid-Ergebnis nach Wechsel weiter nutzbar", w.einstellungen_voxel_nutzbar())

print("== 3 U106 Inkremente im Exact-Ergebnis wählbar", flush=True)


class _LR:
    schritte = [{"marker": "s1"}, {"marker": "s2"}]
    inkremente = [{"schritt": 1, "inkrement": 1, "zeit": 0.5, "marker": "i0"},
                  {"schritt": 2, "inkrement": 1, "zeit": 1.0, "marker": "i1"}]


class _PE:
    lastfaelle = {1: _LR()}

    def lastfall(self, k):
        return self.lastfaelle[k]


w.praezise_ergebnis = _PE()
w._praezise_lf = 1
w._praezise_schritt = None
w._praezise_inkr = None
w._praezise_auswahl_fuellen()
texte = [w.schritt_combo.itemText(i) for i in range(w.schritt_combo.count())]
check("U106 Liste: Schritte und Inkremente",
      w.schritt_combo.count() == 4 and any(t.startswith("Inkrement 1.1") for t in texte), texte)
check("U106 Auswahlfeld sichtbar, wenn nur Inkremente da sind", not w.schritt_combo.isHidden())
from src.praezise.ccx_lauf import Fortschritt                 # noqa: E402
_f_u123 = Fortschritt(phase="rechnen")
_f_u123.inkrement, _f_u123.versuch = 3, 2
check("U123 Lauf zeigt kleinere Schrittweite nach Halbierung", "kleinere Schrittweite" in _f_u123.zeile(), _f_u123.zeile())
_f_u123.versuch = 1
check("U123 ohne Wiederholung kein Hinweis", "kleinere Schrittweite" not in _f_u123.zeile())
w._praezise_anzeige_neu = lambda: None                        # Bild hier nicht nachgebildet (Daten-Prüfung)
w._praezise_schritt_gewaehlt(w.schritt_combo.findData(1001))
check("U106 Inkrement gewählt → Felder dieses Inkrements", w._praezise_inkr == 1
      and w._praezise_felder()["marker"] == "i1", str(w._praezise_inkr))
w._praezise_schritt_gewaehlt(w.schritt_combo.findData(1))
check("U106 zurück auf Schritt 1", w._praezise_inkr is None and w._praezise_schritt == 1)
w.praezise_ergebnis = None
del w._praezise_anzeige_neu

print("== 5a U115 Netzdialog ohne Modus, Flächenwahl live", flush=True)
from src.ui import netz_einstellungen as NE                 # noqa: E402
dlg_n = NE.NetzEinstellungen(None, {}, auswahl=[])
dlg_n.setModal(False)
dlg_n.show()
w._netz_dialog_offen = dlg_n
check("U115 Netzdialog nicht modal", not dlg_n.isModal())
w.selected_faces = [{"hash": "flaeche_a", "mesh": None}, {"hash": "flaeche_b", "mesh": None}]
w._netz_auswahl_live()
check("U115 Zähler im offenen Dialog nachgeführt", "(2)" in dlg_n.dazu_btn.text() and dlg_n.dazu_btn.isEnabled(),
      dlg_n.dazu_btn.text())
w.selected_faces = []
w._netz_auswahl_live()
check("U115 Auswahl leer → Knopf aus", not dlg_n.dazu_btn.isEnabled())
dlg_n.close()
w._netz_dialog_offen = None
w.selected_faces = []

print("== 5 U114 Netzansicht ohne Lager-/Lastzeichen", flush=True)
import numpy as np                                          # noqa: E402
import pyvista as pv                                        # noqa: E402
w.actors["bc_test_lager"] = [_Stub()]
w._praezise_netz = (pv.Sphere(), None, np.eye(3))
modus_vor, reiter_vor = w.modus, w._reiter
w.modus, w._reiter = "praezise", 3                          # Netz zeigt sich nur im Modus Exact, Reiter „Netz & Modus“
w._praezise_vorschau_wahl("netz")
lager = w.actors["bc_test_lager"][0]
check("U114 Lagerzeichen über dem Netz aus", not lager.GetVisibility())
w._reiter = 2                                               # anderer Reiter: Netz weg, Lagerzeichen wieder da
w._sichtbarkeit_anwenden()
check("U114 anderer Reiter: Lagerzeichen wieder an", lager.GetVisibility())
w._reiter = 3
w._sichtbarkeit_anwenden()
check("U114 zurück im Netz-Reiter: wieder aus", not lager.GetVisibility())
w._praezise_vorschau_wahl(None)
check("U114 Lagerzeichen nach Netzansicht wieder an", lager.GetVisibility())
w._praezise_netz = None
w.modus, w._reiter = modus_vor, reiter_vor
w._sichtbarkeit_anwenden()

print("== 5b Gelbes Band bei veraltetem Netz im Modus Exact", flush=True)
w.praezise_ergebnis = None
w._praezise_netz = (pv.Sphere(), None, np.eye(3))              # ein Netz ist erzeugt, noch kein Ergebnis
w._praezise_netz_veraltet = False
w.modus = "praezise"
w._praezise_band()
check("Band bei frischem Netz aus", w.stale_band.isHidden())
w._praezise_einst_veraltet("Netzeinstellungen Exact geändert (Test)")
check("Band bei veraltetem Netz an, mit Text „Netz veraltet“",
      not w.stale_band.isHidden() and "Netz veraltet" in w.stale_band.text(), w.stale_band.text()[:50])
w.modus = "schnell"
w._praezise_band()
check("im Modus Rapid kein Band wegen des Exact-Netzes", w.stale_band.isHidden() or "Netz veraltet" not in w.stale_band.text())
w._praezise_netz_veraltet = False
w._praezise_netz = None

print("== 5c Meldung nach dem Vernetzen sagt, ob das Rapid-Ergebnis benutzt wurde", flush=True)
w.praezise_einst["aus_voxel"] = True
w._praezise_voxel_grund = "kein aktuelles Rapid-Ergebnis"
text_ohne = w._praezise_quelle_text(None)
check("ohne Rapid-Ergebnis: Meldung nennt, dass der Regler nicht wirkt",
      "Genauigkeitsregler wirkt deshalb nicht" in text_ohne, text_ohne[-70:])
text_mit = w._praezise_quelle_text(True)
check("mit Rapid-Ergebnis: Meldung nennt das Rapid-Ergebnis als Quelle",
      "aus dem Rapid-Ergebnis" in text_mit and "Regler wirkt" not in text_mit, text_mit[:60])

print("== 5d Rapid-Ergebnis mit mehreren Lastschritten ist für das Verfeinern nutzbar (Regler-Fehler beim Nutzer)", flush=True)
from types import SimpleNamespace                            # noqa: E402
from src.praezise import netzsteuerung as NS                  # noqa: E402
_n = 5
_rng = np.random.default_rng(3)


def _felder(skala):
    d = {"nodal_stress_vm": _rng.random(_n) * skala, "displacements": _rng.random(_n * 3)}
    for k in ("xx", "yy", "zz", "xy", "yz", "xz"):
        d[f"nodal_stress_{k}"] = _rng.random(_n)
    return d


_d0 = _felder(1.0)
_d0["schritte"] = [_felder(5.0), _felder(0.1), _felder(0.0)]      # Zahlenfelder (numpy) wie im Programm, nicht Listen
_erg = SimpleNamespace(daten=_d0, _R=np.eye(3), _vox=SimpleNamespace(points=_rng.random((_n, 3))),
                       _p=SimpleNamespace(_w=SimpleNamespace(voxel_mesh=None)))
try:
    _v = NS.voxel_aus_ergebnis(_erg)
    _fehler = None
except Exception as e_:                                       # noqa: BLE001
    _v, _fehler = None, repr(e_)
check("Rapid-Ergebnis mit mehreren Lastschritten (numpy-Felder) lässt sich umwandeln", _v is not None, _fehler)
check("der Schritt mit der größten Spannung wird genommen (EX1/E4)",
      _v is not None and abs(float(np.nanmax(_v.vm)) - float(np.nanmax(_d0["schritte"][0]["nodal_stress_vm"]))) < 1e-12)

print("== 6 U131/U134 Rapid-Feinheit ausblenden, Umschalter macht nur Exact veraltet", flush=True)
w.praezise_ergebnis = {"dummy": True}
w._results_stale = False
w._praezise_stale = False
w.set_reiter(3)                      # UB1 (N102): die Netzleiste gehört nur in „Netz & Modus“ (das Band entscheidet je Reiter)
w._praezise_voxel_ausblenden(True)
check("U131 Rapid-Feinheit im Modus Exact ausgeblendet", w.res_gruppe.isHidden())
w._praezise_voxel_ausblenden(False)
check("U131 Rapid-Feinheit zurück im Modus Rapid", not w.res_gruppe.isHidden())
w.on_praezise_verfeinern_toggled(not w.praezise_einst.get("aus_voxel", True))
check("U134 Umschalter macht Exact veraltet", w._praezise_stale is True)
check("U134 Umschalter lässt Rapid-Ergebnis gültig", w._results_stale is False and w.einstellungen_voxel_nutzbar())
w.praezise_ergebnis = None
vox_u131 = w.actors.get("voxel")
w.actors["voxel"] = []                                       # Voxel-Darstellung im Test nicht nachgebildet
w.set_modus("praezise")
pump(2)
# TR3: seit OP2 (v5.3.2) speichert der Knopf im Modus Exact das Exact-Ergebnis; ohne Exact-Ergebnis bleibt er aus, mit diesem Grund
check("U131 Variante speichern in Exact ausgegraut mit Grund",
      not w.snapshot_btn.isEnabled() and "zuerst im Modus Exact rechnen" in w.snapshot_btn.toolTip(), w.snapshot_btn.toolTip()[:60])
w.set_modus("schnell")
pump(2)
w.actors["voxel"] = vox_u131
check("U131 Variante speichern zurück in Rapid wieder bedienbar (Rapid-Ergebnis da) mit altem Hinweis",
      w.snapshot_btn.isEnabled() and "Modus Rapid" not in w.snapshot_btn.toolTip(), w.snapshot_btn.toolTip()[:60])
print("== 7 Schrittweite in der Laufmeldung (U123)", flush=True)
# Zeilenfolge wie im Konsolenprotokoll von ccx (rechenkern/messung/uk4/s04/job.log, Inkrement 1 nach Nichtkonvergenz
# mit kleinerer Schrittweite wiederholt): „increment size=“ je Versuch, „the increment size is decreased to …“ davor
from src.praezise.ccx_lauf import CcxZeilen, schrittweite_text                                # noqa: E402
from src.ui.praezise_fenster import schritt_text                                              # noqa: E402

folge = [" STEP 1", " increment 1 attempt 1", " increment size= 2.500000e-01", " iteration 1",
         " largest residual force= 1.000000e+01 in node 5 and dof 1",
         " the increment size is decreased to 1.250000e-01", " the increment is reattempted",
         " increment 1 attempt 2", " increment size= 1.250000e-01", " iteration 1",
         " largest residual force= 5.000000e+00 in node 5 and dof 1"]
p = CcxZeilen(phase="rechnen", schritte=1)
fs = [p.zeile(z) for z in folge]
check("Versuch 1: Schrittweite 0,25 in der Meldung", fs[4] is not None and fs[4].schrittweite == 0.25,
      fs[4].schrittweite if fs[4] else None)
check("Verkleinerung übernommen: Versuch 2 mit Schrittweite 0,125",
      fs[7] is not None and fs[7].schrittweite == 0.125 and fs[7].versuch == 2,
      (fs[7].schrittweite, fs[7].versuch) if fs[7] else None)
check("Versuch 2: Schrittweite im Zeilentext (Komma)", fs[10] is not None and "Schrittweite 0,125" in fs[10].zeile(),
      fs[10].zeile() if fs[10] else "")
check("Laufmeldung unter dem Balken zeigt „Schrittweite 0,125“",
      fs[10] is not None and "Schrittweite 0,125" in schritt_text(fs[10]), schritt_text(fs[10]) if fs[10] else "")

p_rest = CcxZeilen(phase="rechnen", schritte=1)
rest = [p_rest.zeile(z) for z in [" increment 1 attempt 1", " increment size= 2.500000e-01", " iteration 1",
                                  " the increment size exceeds the remainder of the step and is decreased to 2.906250e-01",
                                  " largest residual force= 1.000000e+00 in node 5 and dof 1"]]
check("Rest des Schritts (‚exceeds the remainder‘) ändert die Schrittweite nicht", rest[-1] is not None
      and rest[-1].schrittweite == 0.25, rest[-1].schrittweite if rest[-1] else None)

p_schr = CcxZeilen(phase="rechnen", schritte=2)
for z_ in [" STEP 1", " increment 1 attempt 1", " increment size= 5.000000e-01", " iteration 1"]:
    p_schr.zeile(z_)
f_s1 = p_schr.zeile(" largest residual force= 1.000000e+00 in node 5 and dof 1")
f_s2 = p_schr.zeile(" STEP 2")
check("Schrittwechsel: Schritt 1 zeigt 0,5, Meldung zu Schritt 2 ohne alte Schrittweite",
      f_s1 is not None and f_s1.schrittweite == 0.5 and f_s2 is not None and f_s2.schrittweite is None,
      (f_s1.schrittweite if f_s1 else None, f_s2.schrittweite if f_s2 else None))
check("leere und unlesbare Zeilen: keine Meldung, kein Absturz",
      CcxZeilen().zeile("") is None and CcxZeilen().zeile(" increment size= abc") is None)
neu = p.zeile(" increment 2 attempt 1")
check("neues Inkrement setzt die alte Schrittweite zurück", neu is not None and neu.schrittweite is None,
      neu.schrittweite if neu else None)
check("Formatierung: 0,025 und 1,00e-05 (wissenschaftlich, Komma)",
      schrittweite_text(0.025) == "0,025" and schrittweite_text(1e-5) == "1,00e-05", (schrittweite_text(0.025), schrittweite_text(1e-5)))

print("== 3 Vorläufig während des Laufs, Rückmeldung je Teilschritt (U106/E5, Fake-Daten)", flush=True)
import threading                                                                              # noqa: E402
from src.praezise.ccx_lauf import Fortschritt                                                  # noqa: E402


class _FakeFenster:
    """Ersatz für das Fortschrittsfeld: nimmt nur die Meldungen an."""

    def __init__(self):
        self.abbruch = threading.Event()
        self._lastfall = "Lastfall 1"
        self.angezeigt = []

    def neuer_lastfall(self):
        pass

    def fortschritt(self, f):
        self.angezeigt.append(f)


f_ohne = Fortschritt(phase="rechnen", schritt=2, schritte=4, ccx_schritt=5, ccx_schritte=9, text="Lastfall 1")
z_ohne = f_ohne.zeile()
check("Laufmeldung ohne Zwischenstand nicht vorläufig", "vorläufig" not in z_ohne, z_ohne)
check("Laufmeldung nennt den Teilschritt", "Teilschritt 5 von 9" in z_ohne, z_ohne)

f_zw = Fortschritt(phase="rechnen", schritt=2, schritte=4, ccx_schritt=6, ccx_schritte=9, zwischenstand=1,
                   zwischen_lesen=lambda: None, text="Lastfall 1")
z_zw = f_zw.zeile()
check("Laufmeldung mit Zwischenstand als vorläufig", "vorläufig" in z_zw and "Lastschritt 1 lesbar" in z_zw, z_zw)

fake = _FakeFenster()
w._praezise_fenster = fake
w._zwischen_schluessel = None
w._zwischen_thread = None
aufrufe = []
w._zwischen_starten = lambda f: aufrufe.append((f.zwischenstand, f.durchlauf))         # Lesen hier nicht prüfen

w._praezise_fortschritt(Fortschritt(phase="rechnen", schritt=1, schritte=2, ccx_schritt=1, ccx_schritte=3, text="Lastfall 1"))
check("Statusleiste zeigt den Teilschritt", "Teilschritt 1 von 3" in w.statusBar().currentMessage(),
      w.statusBar().currentMessage())
w.statusBar().showMessage("MARKE")
w._praezise_fortschritt(Fortschritt(phase="rechnen", schritt=1, schritte=2, ccx_schritt=1, ccx_schritte=3,
                                    iteration=2, residuum=1e-3, text="Lastfall 1"))
check("gleicher Teilschritt: keine neue Meldung je Iteration", w.statusBar().currentMessage() == "MARKE",
      w.statusBar().currentMessage())
w._praezise_fortschritt(Fortschritt(phase="rechnen", schritt=1, schritte=2, ccx_schritt=2, ccx_schritte=3, text="Lastfall 1"))
check("nächster Teilschritt meldet sich neu", "Teilschritt 2 von 3" in w.statusBar().currentMessage(),
      w.statusBar().currentMessage())
check("Fenster bekommt alle Meldungen (3 bisher)", len(fake.angezeigt) == 3, len(fake.angezeigt))
fake._lastfall = "Lastfall 2"                                       # Randfall: neuer Lastfall mit gleichem Schritt/Teilschritt
w.statusBar().showMessage("MARKE")
w._praezise_fortschritt(Fortschritt(phase="rechnen", schritt=1, schritte=2, ccx_schritt=2, ccx_schritte=3, text="Lastfall 2"))
check("neuer Lastfall meldet sich trotz gleicher Schrittnummern", "Teilschritt 2 von 3" in w.statusBar().currentMessage(),
      w.statusBar().currentMessage())
w.statusBar().showMessage("MARKE")
w._praezise_fortschritt(Fortschritt(phase="rechnen", schritt=0, inkrement=0, ccx_schritt=0, text="Lastfall 2"))
check("ohne Teilschritt (ccx_schritt 0) keine Meldung", w.statusBar().currentMessage() == "MARKE")
w._praezise_fortschritt(Fortschritt(phase="vernetzen", schritt=1, ccx_schritt=3, text="Netz"))
check("andere Phase meldet keinen Teilschritt", w.statusBar().currentMessage() == "MARKE")
fake._lastfall = "Lastfall 1"
fake.angezeigt.clear()
w._teil_gemeldet = None

w._praezise_fortschritt(f_zw)
check("Zwischenstand wird angestoßen (einmal)", aufrufe == [(1, 0)], aufrufe)
w._praezise_fortschritt(f_zw)
check("gleicher Zwischenstand nicht erneut", len(aufrufe) == 1, aufrufe)

del w._zwischen_starten                                                                       # echte Methode wieder nutzen
w._zwischen_schluessel = None
w._praezise_fortschritt(Fortschritt(phase="rechnen", schritt=2, schritte=2, ccx_schritt=7, ccx_schritte=9,
                                    zwischenstand=2, zwischen_lesen=lambda: None, text="Lastfall 1"))
msg = w.statusBar().currentMessage()
check("Statusleiste: Zwischenstand wird als vorläufig gemeldet", "Zwischenstand nach Lastschritt 2" in msg
      and "vorläufig" in msg, msg)
if w._zwischen_thread is not None:
    w._zwischen_thread.wait(5000)
pump()
check("Lesefaden beendet, kein Zwischenstand-Rest", w._zwischen_thread is None)
w._praezise_fenster = None
print("== U118 Auswahl bleibt orange (Kontaktfarben nur an den Kontaktflächen)", flush=True)
import pyvista as pv                                                                          # noqa: E402


def farbe_von(act):
    return tuple(round(v, 3) for v in act.GetProperty().GetColor())


w.clear_selection()
w.selected_faces = [{"mesh": pv.Cube(), "hash": "h1", "part_idx": 1},
                    {"mesh": pv.Cube(x_length=2), "hash": "h2", "part_idx": 0}]
w.update_selection_visuals()
farben = [farbe_von(a) for a in w.selected_actors]
check("gewählte Flächen beider Körper sind orange", len(farben) == 2 and farben[0] == farben[1]
      and farben[0][0] == 1.0 and 0.6 < farben[0][1] < 0.7 and farben[0][2] == 0.0, farben)
w.clear_selection()

print()
print("ERGEBNIS:", "ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
