# testart: gpu
"""EX4: Exact-Kontakt-Anzeige (Doku 33 „## EX4“, Befunde N179, N169, N181, N185/N187 aus Doku 59 „Nachtest 2“).

Wie im Programm (Hauptfenster offscreen, Projekt laden); das ausgelieferte Beispiel Schnapphaken wird als Kopie geladen.
  A  ohne Rechnung (≈ 1 min):
     N179  gespeichertes Exact-Ergebnis des Beispiels: größter Kontaktdruck und geschlossene Knoten > 0 am Ende und in jeder
           Stellung mit Normalkraft (vorher 0 nach dem Rollentausch); p_max der Knoten = größter Druck im Feld
     N169  Rest „Kontaktdruck roh“ aus dem Rapid-Modus in der Liste → Gruppe „Kontakt“ wählt in Exact den Kontaktdruck (vorher
           Von-Mises); Gegenprobe mit dem alten Verhalten
     N181  eigene Skala 0 … 10 beim Kontaktdruck → Randmarke „über 10“ an der Farbleiste (vorher fehlte das Feld ganz)
     N185  Stellung mit Kontaktdruck über einem Spalt ist im Text der Wiedergabe als unzuverlässig gekennzeichnet
  R  Exact neu gerechnet (≈ 5–8 min, Rapid-Vorlauf GPU + CalculiX): N179 am frischen Ergebnis
Aufruf: venv\\Scripts\\python.exe tests\\test_ex4.py [A|R]   (ohne Angabe beide Abschnitte, je ein eigener Prozess)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass
ERG = []
BEISPIEL = os.path.join(ROOT, "beispiele", "schnapphaken")


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def fenster(mit_ergebnis=True):
    """Beispiel Schnapphaken als Kopie laden (mit oder ohne gespeichertes Exact-Ergebnis)."""
    from tests.test_kr4 import _fenster
    app, M, meld = _fenster()
    ziel = os.path.join(tempfile.mkdtemp(prefix="test_ex4_"), "schnapphaken")
    ign = ["varianten"] + ([] if mit_ergebnis else ["*_praezise"])
    shutil.copytree(BEISPIEL, ziel, ignore=shutil.ignore_patterns(*ign))
    w = M.MainWindow()
    w.resize(1400, 900)
    w.show()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))

    def pump(n=10):
        for _ in range(n):
            app.processEvents()
    pump()
    w.load_project_file(os.path.join(ziel, "Schnapphaken.json"))
    pump()
    return app, w, meld, pump


def kontakt_pruefen(tag, w):
    """N179: Kontaktzahlen am Ende und je Stellung."""
    import numpy as np
    lr = w.praezise_ergebnis.lastfall()
    f = lr.felder
    cs = (f.get("contact_summary") or [None])[0] or {}
    pr = np.nan_to_num(np.asarray(f.get("nodal_contact_pressure"), float))
    print(f"{tag}: Normalkraft {cs.get('normal_force')}, p_max {cs.get('max_pressure')}, Knoten {cs.get('max_pressure_knoten')}, "
          f"Feld {pr.max():.4g}, geschlossen {cs.get('knoten_geschlossen')}", flush=True)
    check(f"{tag} N179: p_max am Ende > 0 bei Normalkraft > 0", (cs.get("normal_force") or 0) > 0.1 and
          (cs.get("max_pressure") or 0) > 0, f"F_n {cs.get('normal_force')}, p_max {cs.get('max_pressure')} (vorher 0)")
    check(f"{tag} N179: geschlossene Knoten am Ende > 0", (cs.get("knoten_geschlossen") or 0) > 0,
          f"{cs.get('knoten_geschlossen')} (vorher 0)")
    pk = cs.get("max_pressure_knoten")
    check(f"{tag} N179: größter Knotendruck der Liste = größter Druck im Feld (Zahl = Bild, ±1 %)",
          pk is not None and abs(pk / max(pr.max(), 1e-30) - 1.0) <= 0.01, f"{pk} gegen {pr.max():.4g} MPa")
    st = [pf for pf in (lr.inkremente or []) if pf.get("zeit") is not None]
    null = []
    for pf in st:
        z = (pf.get("contact_summary") or [None])[0] or {}
        if (z.get("normal_force") or 0.0) > 0.1 and not ((z.get("max_pressure") or 0.0) > 0 and (z.get("knoten_geschlossen") or 0) > 0):
            null.append(round(float(pf["zeit"]), 3))
    check(f"{tag} N179: jede Stellung mit Normalkraft hat p_max > 0 und geschlossene Knoten ({len(st)} Zeitpunkte)",
          len(st) > 0 and not null, f"ohne Druck bei Zeit {null}")
    return w


def liste_text(w):
    t = []
    m = getattr(w, "results_tree", None) or getattr(w, "ergebnis_baum", None)
    if m is None:
        return ""
    from PySide6.QtWidgets import QTreeWidget
    if isinstance(m, QTreeWidget):
        it = [m.topLevelItem(i) for i in range(m.topLevelItemCount())]
        while it:
            x = it.pop(0)
            t.append(" ".join(x.text(c) for c in range(x.columnCount())))
            it += [x.child(i) for i in range(x.childCount())]
    return "\n".join(t)


def teil_a():
    import numpy as np
    app, w, meld, pump = fenster()
    check("A Beispiel: Exact-Ergebnis geladen", w.praezise_ergebnis is not None)
    if w.praezise_ergebnis is None:
        return
    if w.modus != "praezise":
        w.set_modus("praezise")
    w.set_reiter(5)
    pump(20)
    kontakt_pruefen("A Beispiel", w)
    # N181: eigene Skala beim Kontaktdruck → Randmarke „über 10“
    w.result_combo.setCurrentText("Kontaktdruck (MPa)")
    pump(10)
    w.edit_color_range(0.0, 10.0)
    pump(10)
    bars = list(getattr(w.plotter.scalar_bars, "_scalar_bar_actors", {}).values())
    an = [(b.GetDrawAboveRangeSwatch(), b.GetAboveRangeAnnotation()) for b in bars]
    check("A N181: Kontaktdruck mit eigener Skala 0 … 10 – Farbleiste mit Feld „über 10“", bool(an) and
          all(s and str(a).startswith("über 10") for s, a in an), str(an))
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    pump(10)
    bars = list(getattr(w.plotter.scalar_bars, "_scalar_bar_actors", {}).values())
    an = [(b.GetDrawAboveRangeSwatch(), b.GetAboveRangeAnnotation()) for b in bars]
    check("A N181: Wechsel auf Von-Mises mit eigener Skala – Marke mit Wert „über 10“", bool(an) and
          all(s and str(a).startswith("über 10") for s, a in an), str(an))
    w.use_custom_clim.setChecked(False)
    pump(5)
    # N169: Rest „Kontaktdruck roh“ des Rapid-Modus in der Liste
    import src.fenster.praezise as PZ

    def gruppe_kontakt():
        w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
        pump(5)
        w.result_combo.blockSignals(True)
        if w.result_combo.findText("Kontaktdruck roh (MPa)") < 0:
            w.result_combo.insertItem(0, "Kontaktdruck roh (MPa)")
        w.result_combo.blockSignals(False)
        w._praezise_combo_sync(True)
        pump(5)
        gi = next((i for i in range(w.result_group_combo.count()) if w.result_group_combo.itemText(i) == "Kontakt"), -1)
        w.result_group_combo.setCurrentIndex(gi)
        pump(10)
        a = getattr(w, "active_scalar", None)
        return w.result_combo.currentText(), a
    alt = PZ.RAPID_NUR
    PZ.RAPID_NUR = []                                   # Gegenprobe: altes Verhalten (Eintrag bleibt in der Liste)
    vorher = gruppe_kontakt()
    PZ.RAPID_NUR = alt
    nachher = gruppe_kontakt()
    print(f"A N169: vorher {vorher}, nachher {nachher}", flush=True)
    check("A N169 Gegenprobe: mit dem Rapid-Rest springt die Gruppe „Kontakt“ nicht auf den Kontaktdruck (Fehler nachgestellt)",
          vorher[0] != "Kontaktdruck (MPa)", str(vorher))
    check("A N169: Gruppe „Kontakt“ zeigt in Exact den Kontaktdruck", nachher[0] == "Kontaktdruck (MPa)"
          and "Kontaktdruck" in str(nachher[1]), str(nachher))
    check("A N169: „Kontaktdruck roh“ nicht in der Exact-Liste", w.result_combo.findText("Kontaktdruck roh (MPa)") < 0)
    # N185: Stellung mit Druck über einem Spalt gekennzeichnet
    from src.postprocessing import stellungen as ST
    voll = w._wg_voll()
    folge = [x for x in ST.wiedergabefolge(voll, 0) if x["art"] == "stellung"]
    texte = {x["e"]["teil"]: ST.bildtext(dict(x, k=1, j=x["e"]["teil"], n=x["e"]["n_teil"]), 1) for x in folge}
    unsicher = [j for j, t in texte.items() if "unzuverlässig" in t]
    fn = {x["e"]["teil"]: x["e"].get("normalkraft") or 0.0 for x in folge}
    j_max = max(fn, key=fn.get) if fn else None
    print(f"A N185: Stellungen {len(texte)}, größte Normalkraft in Stellung {j_max} ({fn.get(j_max, 0):.3g} N), "
          f"unzuverlässig {unsicher}", flush=True)
    if j_max is not None:
        print("   Text:", texte[j_max], flush=True)
    check("A N185: Stellung mit der Kraftspitze ist als unzuverlässig gekennzeichnet", j_max in unsicher,
          f"Spitze in {j_max}, gekennzeichnet {unsicher}")
    ruhig = [j for j in texte if j not in unsicher and fn.get(j, 0.0) > 0.1]
    check("A N185: Stellungen ohne Spaltdruck tragen keine Kennzeichnung", bool(ruhig))
    e = {"normalkraft": 11.5, "reibkraft": 2.38, "kontakt_spalt": 0.362}
    t = ST.bildtext({"art": "stellung", "e": e, "k": 1, "j": 7, "n": 26}, 1)
    check("A N185: Text nennt den Spalt", "0.36 mm" in t or "0,36 mm" in t, t)
    for m in meld:
        print("Meldung:", m, flush=True)


def teil_r():
    import numpy as np
    app, w, meld, pump = fenster(mit_ergebnis=False)
    if w.modus != "praezise":
        w.set_modus("praezise")
        pump(10)
    t0 = time.perf_counter()
    w.on_solve_praezise()
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
    pump(20)
    dt = time.perf_counter() - t0
    print(f"R Exact Schnapphaken: {dt:.1f} s", flush=True)
    check("R Exact-Ergebnis vorhanden", w.praezise_ergebnis is not None, str([m for m in meld if m[0] == "critical"])[:200])
    if w.praezise_ergebnis is None:
        return
    w.set_reiter(5)
    pump(10)
    kontakt_pruefen("R frisch", w)
    kante = [str(h) for h in w.praezise_ergebnis.hinweise if "Kontakt an einer scharfen Kante" in str(h)]
    print("R Hinweis Kante:", kante[0][:400] if kante else "–", flush=True)
    check("R Entscheid: Hinweis „Kontakt an einer scharfen Kante“ (Rastkante trägt am Ende)", bool(kante)
          and "runden" in kante[0])
    hw = [str(h) for h in w.praezise_ergebnis.hinweise if "Rollentausch an Fläche" in str(h)]
    for h in hw:
        print("R Hinweis:", h[:700], flush=True)
    if hw:
        check("R N185: Hinweis nennt die Stellungen und dass das Endergebnis nicht betroffen ist",
              any("Endergebnis ist davon nicht betroffen" in h for h in hw), hw[0][:200])
    ziel = os.environ.get("EX4_ERGEBNIS_ORDNER")     # Ergebnis zum Übernehmen ins Beispiel (Doku 33 „EX4“)
    if ziel:
        pj = os.path.join(ziel, "Schnapphaken.json")
        os.makedirs(ziel, exist_ok=True)
        print(f"R gespeichert: {w._praezise_ergebnis_speichern(pj) / 1e6:.1f} MB nach {ziel}", flush=True)


def main(teil):
    if teil:
        {"A": teil_a, "R": teil_r}[teil]()
        print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
        return 0 if all(ERG) else 1
    gesamt, ok = 0, 0
    rc = 0
    for t_ in ("A", "R"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL", "SKIP")) or re.match(r"^(A|R) ", z_):
                print(z_, flush=True)
        m_ = re.search(r"(\d+)/(\d+) bestanden", r_.stdout)
        if m_:
            ok += int(m_.group(1))
            gesamt += int(m_.group(2))
        if r_.returncode != 0:
            rc = 1
        if not m_:                       # RR3: ohne Schlusszeile abgebrochen – auch bei Exit-Code 0 ein Fehler
            rc = 1
            print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode} ohne Schlusszeile\n{r_.stderr[-2000:]}", flush=True)
        if "Traceback (most recent call last)" in r_.stderr:      # RR3: Fehlerausgaben des Teillaufs nicht verschlucken
            rc = 1
            sys.stderr.write(r_.stderr[-4000:])
    print(f"\nGESAMT {ok}/{gesamt} bestanden")
    return rc


if __name__ == "__main__":
    rc = main(sys.argv[1] if len(sys.argv) > 1 else None)
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(rc)
