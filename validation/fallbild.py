"""Ergebnisbild je Validierungsfall (Anwenderwunsch, „Bilder zu allen Tests“; VR1).

Läuft ein Fall, für den unter `screenshots/ergebnisse/<Fall-ID>.png` noch kein Bild liegt, legt der Läufer eines aus dem Ergebnis
der ohnehin laufenden Rechnung ab (kein eigener Lauf nur für das Bild): Rapid = Von-Mises auf der Voxeloberfläche (bei Wärme
zusätzlich die Temperatur), Exact = Von-Mises auf der verformten Oberfläche des Tet10-Netzes (wie der Bericht). Die Bilder
werden nicht committet (.gitignore: screenshots/). Das Bild darf die Rechnung nie stören: jede Ausnahme wird nur gemeldet.
Abschalten: Umgebungsvariable FEM_FALLBILD=0.
"""
import os
import shutil
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
ZIEL = os.path.join(os.path.dirname(HIER), "screenshots", "ergebnisse")


def pfad(case_id):
    return os.path.join(ZIEL, f"{case_id}.png")


def noetig(case_id):
    """True, wenn für den Fall noch kein Bild liegt (und das Erzeugen nicht abgeschaltet ist)."""
    return os.environ.get("FEM_FALLBILD", "1") != "0" and not os.path.isfile(pfad(case_id))


def _melde(case_id, ok, text=""):
    print(f"Ergebnisbild {case_id}: {'abgelegt' if ok else 'nicht erzeugt'}{(' – ' + text) if text else ''}", flush=True)


def speichere_rapid(vox, res, case_id):
    """Von-Mises (und Temperatur, falls gerechnet) des Voxelergebnisses `res` auf dem Voxelnetz `vox` (pyvista) als PNG."""
    if not noetig(case_id):
        return None
    try:
        import numpy as np
        import pyvista as pv
        os.makedirs(ZIEL, exist_ok=True)
        g = vox.copy()
        felder = []
        vm = res.get("nodal_stress_vm")
        if vm is not None:
            g.point_data["Spannung Von-Mises (MPa)"] = np.asarray(vm, dtype=float)
            felder.append(("Spannung Von-Mises (MPa)", "turbo"))
        t = res.get("nodal_temperature")
        if t is not None and np.isfinite(np.asarray(t, dtype=float)).any():
            g.point_data["Temperatur (°C)"] = np.asarray(t, dtype=float)
            felder.append(("Temperatur (°C)", "inferno"))
        if not felder:
            _melde(case_id, False, "kein Von-Mises- und kein Temperaturfeld")
            return None
        surf = g.extract_surface()
        pl = pv.Plotter(off_screen=True, shape=(1, len(felder)), window_size=(900 * len(felder), 700))
        pl.set_background("white")
        for i, (name, cmap) in enumerate(felder):
            pl.subplot(0, i)
            pl.add_mesh(surf, scalars=name, cmap=cmap, show_scalar_bar=True,
                        scalar_bar_args={"title": name, "color": "black", "vertical": False, "width": 0.6, "position_x": 0.2,
                                         "position_y": 0.04, "n_labels": 5, "fmt": "%.4g"})
            pl.add_text(f"{case_id} (Rapid)", font_size=9, color="black")
            pl.view_isometric()
        pl.screenshot(pfad(case_id))
        pl.close()
        _melde(case_id, True)
        return pfad(case_id)
    except Exception as e:  # noqa: BLE001 – das Bild darf die Rechnung nie stören
        _melde(case_id, False, str(e)[:160])
        return None


def speichere_praezise(erg, case_id):
    """Von-Mises des Exact-Ergebnisses `erg` (PraeziseErgebnis) auf der verformten Oberfläche als PNG (wie der Bericht)."""
    if not noetig(case_id):
        return None
    tmp = tempfile.mkdtemp(prefix="fallbild_")
    try:
        from src.postprocessing import bericht
        os.makedirs(ZIEL, exist_ok=True)
        bi = bericht.praezise_bilder(erg, None, None, None, tmp)
        quelle = bi.get("pz_ergebnis")
        if not quelle:
            _melde(case_id, False, "kein Von-Mises-Feld im Exact-Ergebnis")
            return None
        shutil.copyfile(quelle, pfad(case_id))
        _melde(case_id, True)
        return pfad(case_id)
    except Exception as e:  # noqa: BLE001 – das Bild darf die Rechnung nie stören
        _melde(case_id, False, str(e)[:160])
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
