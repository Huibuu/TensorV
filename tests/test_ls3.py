# testart: gpu
"""LS3 (Runde P Teil 2, Befunde N78–N83, Block B6 Lastfälle und Lastschritte), offscreen wie tests/gui_like.py:
N81  Lastschrittfenster: 5 Schritte, Schritt 3 auf −5,5 mm; Rückfrage „übrige Schritte gleichmäßig verteilen?“ – beide
     Antworten, danach „Übernehmen“ und eine echte Rechnung (Balken, 5 Schritte): gerechnete Verschiebung je Schritt = angezeigte;
     „Gleichmäßig“ geht vom Endwert aus (ein geänderter Endwert geht nicht verloren).
N82  „Zeile auf Standard“ setzt nur die Zeile zurück, die Schrittzahl bleibt; ohne gewählte Zeile passiert nichts; „Alle auf
     Standard“ fragt zuerst; „Standard“ ist im Fenster erklärt.
N83  „frei“: gesperrte und freie Richtungen getrennt („x −1,67 mm · y frei · z frei“), gleiches Bild nach „Gleichmäßig“.
N78  Vorgegebene Verschiebung hat im 3D-Bild einen Pfeil; er folgt Lastfall und Schritt (Richtung, Länge, 0 = weg).
N79/N80  „Lastfall entfernen“ fragt, welcher (Vorgabe: der aktive; „Keine“ wählt ab; mindestens einer bleibt), höhere rücken nach.
Aufruf: venv/Scripts/python.exe tests/test_ls3.py   (Rechnung Balken 5 Schritte, zweimal, ca. 1–2 Minuten)"""
import os, re, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def main():
    app = QApplication(sys.argv)
    import src.main as M
    import gui_like as G
    from build123d import Box, Align, export_step
    from src.bc_arten import schritt_faktor, schritt_frei
    from src.fenster.lastschritte import LastschrittDialog, vektor_komponenten, vektor_text, verteile_faktoren
    from src.geometry.importer import face_to_polydata

    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    frage = {"antwort": QMessageBox.Yes, "n": 0}

    def question(*a, **k):
        frage["n"] += 1
        return frage["antwort"]
    QMessageBox.question = staticmethod(question)

    import tempfile
    step = os.path.join(tempfile.mkdtemp(prefix="fem_ls3_"), "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)

    def neues_fenster():
        w = M.MainWindow()
        w.on_import_cad(step)
        fl = {n: next(f for f in w.cad_parts[0]["shape"].faces() if "PLANE" in str(f.geom_type).upper()
                      and abs(getattr(f.center(), "XYZ"[a]) - v) < 1e-6) for n, (a, v) in
              {"x0": (0, 0.0), "x1": (0, 200.0), "y0": (1, 0.0)}.items()}

        def ent(f):
            return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}
        w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(fl["x0"])])
        w._apply_bc_to_selection("displacement", "Verschiebung Vektor (mm)", [0.0, 0.0, -5.0], "-5", override_faces=[ent(fl["x1"])])
        key_weg = w.bcs[-1]["key"]
        w._apply_bc_to_selection("force", "Kraft Normal (N)", 100.0, "100", override_faces=[ent(fl["y0"])])
        key_kraft = w.bcs[-1]["key"]
        return w, key_weg, key_kraft

    def zeile(dlg, key):
        return next(j for j, (_, b, _) in enumerate(dlg._zeilen) if b.get("key") == key)

    def bc_von(w, key):
        return next(b for b in w.bcs if b.get("key") == key)

    # ------------------------------------------------------------------ N81: Verteilen (reine Funktion)
    check("verteile_faktoren: letzter Schritt geändert → alle davor gleichmäßig bis zu ihm",
          np.allclose(verteile_faktoren([0.2, 0.4, 0.6, 0.8, 1.1], 5), [0.22, 0.44, 0.66, 0.88, 1.1]))
    check("verteile_faktoren: mittlerer Schritt 1,1 → davor bis 1,1, danach zum Endwert 1",
          np.allclose(verteile_faktoren([0.2, 0.4, 1.1, 0.8, 1.0], 3), [1.1 / 3, 2.2 / 3, 1.1, 1.05, 1.0]))

    # ------------------------------------------------------------------ N81: Lastschrittfenster, beide Antworten + Rechnung
    parts = G.import_shapes([Box(200, 20, 20, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 100)
    lager = G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(parts, G.plane_at(0, 0.0)))
    ergebnis = {}
    for antwort, name, soll in ((QMessageBox.Yes, "Ja (verteilen)", [1.1 / 3, 2.2 / 3, 1.1, 1.05, 1.0]),
                                (QMessageBox.No, "Nein (so übernehmen)", [0.2, 0.4, 1.1, 0.8, 1.0])):
        w, key_weg, _ = neues_fenster()
        zeilen = w._schritt_zeilen()
        dlg = LastschrittDialog(w, zeilen, w)
        i = zeile(dlg, key_weg)
        for _ in range(4):
            dlg.schritt_hinzu()
        check(f"N81 {name}: 5 Spalten", dlg.spalten() == 5, str(dlg.spalten()))
        dlg.gleichmaessig(i)
        fak = [schritt_faktor(dlg._arbeit[i], k, 5) for k in range(1, 6)]
        check(f"N81 {name}: Gleichmäßig k/n = 0,2 … 1", np.allclose(fak, [0.2, 0.4, 0.6, 0.8, 1.0]), str(fak))
        frage["antwort"], frage["n"] = antwort, 0
        ver = dlg._frage_vektor(i, 3, [0.0, 0.0, -5.5], [False] * 3)           # wie die Eingabe im Zellendialog
        check(f"N81 {name}: genau eine Rückfrage, Antwort wird gemeldet", frage["n"] == 1 and ver == (antwort == QMessageBox.Yes),
              f"{frage['n']} {ver}")
        dlg.setze_vektor(i, 3, [0.0, 0.0, -5.5], [False] * 3, ver)
        fak = [schritt_faktor(dlg._arbeit[i], k, 5) for k in range(1, 6)]
        check(f"N81 {name}: Faktoren {np.round(soll, 4).tolist()}", np.allclose(fak, soll), str(fak))
        txt = dlg.zellen_text()[i]
        check(f"N81 {name}: Schritt 3 zeigt −5,5 mm", txt[3].replace("−", "-") == "0;0;-5,5 mm", txt[3])
        frage["n"] = 0
        check(f"N81 {name}: Rückfrage nur, wenn Verteilen etwas ändert",
              dlg.verteilung_aendert(i, 3, 1.1) == (antwort == QMessageBox.No), str(dlg.verteilung_aendert(i, 3, 1.1)))
        w.uebernimm_lastschritte(zeilen, dlg.ergebnis())
        b = bc_von(w, key_weg)
        check(f"N81 {name}: Übernehmen → 5 Schritte im Modell, Faktoren gespeichert",
              w.schrittzahl_modell() == 5 and np.allclose([schritt_faktor(b, k, 5) for k in range(1, 6)], soll),
              f"N={w.schrittzahl_modell()} {b.get('schritte')}")
        angezeigt = [vektor_komponenten(b, k, 5)[2] for k in range(1, 6)]
        # echte Rechnung: Balken, dieselben Schritte
        last = G.bc("displacement", "Verschiebung Vektor (mm)", [0.0, 0.0, -5.0], G.faces(parts, G.plane_at(0, 200.0))) \
            | {"schritte": dict(b["schritte"])}
        r = G.solve(parts, vox, pitch, [lager, last])
        alle = list(r.get("schritte", [])) + [r]
        uz = [float(np.asarray(x["displacements"]).reshape(-1, 3)[:, 2].min()) for x in alle]
        ergebnis[name] = (angezeigt, uz)
        check(f"N81 {name}: Rechnung hat 5 Schritte", len(alle) == 5, str(len(alle)))
        abw = max(abs(u / a - 1) for u, a in zip(uz, angezeigt) if abs(a) > 1e-9)
        check(f"N81 {name}: gerechnete Verschiebung je Schritt = angezeigte (1 %)", abw < 0.01,
              "gerechnet " + ", ".join(f"{u:.4f}" for u in uz) + " | angezeigt " + ", ".join(f"{a:.4f}" for a in angezeigt) + f" | max. Abw. {abw * 100:.3f} %")
        if antwort == QMessageBox.No:       # Gleichmäßig geht vom Endwert aus
            dlg2 = LastschrittDialog(w, w._schritt_zeilen(), w)
            i2 = zeile(dlg2, key_weg)
            dlg2.setze_vektor(i2, 5, [0.0, 0.0, -5.5], [False] * 3, False)
            dlg2.gleichmaessig(i2)
            fak2 = [schritt_faktor(dlg2._arbeit[i2], k, 5) for k in range(1, 6)]
            check("N81: Endwert −5,5 mm, dann Gleichmäßig → 1,1·k/5 (Endwert geht nicht verloren)",
                  np.allclose(fak2, [1.1 * k / 5 for k in range(1, 6)]), str(fak2))
            dlg2.deleteLater()
        dlg.deleteLater()
        w.close()

    # ------------------------------------------------------------------ N82: Zeile auf Standard
    w, key_weg, key_kraft = neues_fenster()
    zeilen = w._schritt_zeilen()
    dlg = LastschrittDialog(w, zeilen, w)
    iw, ik = zeile(dlg, key_weg), zeile(dlg, key_kraft)
    dlg.schritt_hinzu()
    dlg.schritt_hinzu()
    dlg.gleichmaessig(None)
    check("N82: Ausgangslage 3 Schritte, beide Zeilen mit Faktoren", dlg.n_rechnung() == 3 and dlg._arbeit[ik].get("schritte")
          and dlg._arbeit[iw].get("schritte"), str(dlg.n_rechnung()))
    dlg.standard(ik)
    check("N82: Kraft-Zeile auf Standard: Schrittzahl bleibt 3, Weg-Zeile unverändert",
          dlg.n_rechnung() == 3 and dlg._arbeit[ik].get("schritte") is None and len(dlg._arbeit[iw]["schritte"]) == 3,
          f"{dlg.n_rechnung()} {dlg._arbeit[ik].get('schritte')}")
    dlg.standard(iw)                                      # jetzt hält keine Zeile mehr die Schrittzahl: Standard steht ausdrücklich
    fak = [schritt_faktor(dlg._arbeit[iw], k, dlg.n_rechnung()) for k in range(1, dlg.spalten() + 1)]
    check("N82: letzte Zeile auf Standard: Schrittzahl bleibt 3, Faktoren 0 / 0 / 1",
          dlg.n_rechnung() == 3 and dlg.spalten() == 3 and fak == [0.0, 0.0, 1.0], f"{dlg.n_rechnung()} {fak}")
    w.uebernimm_lastschritte(zeilen, dlg.ergebnis())
    check("N82: nach Übernehmen hat das Modell weiter 3 Schritte", w.schrittzahl_modell() == 3, str(w.schrittzahl_modell()))
    dlg2 = LastschrittDialog(w, w._schritt_zeilen(), w)
    check("N82: Fenster neu öffnen: 3 Spalten", dlg2.spalten() == 3, str(dlg2.spalten()))
    stand = [dict(b) for b in dlg2._arbeit]
    dlg2.tabelle.setCurrentCell(-1, -1)
    dlg2._zeile_standard()
    check("N82: „Zeile auf Standard“ ohne gewählte Zeile ändert nichts", [dict(b) for b in dlg2._arbeit] == stand
          and dlg2.n_rechnung() == 3 and "Zeile" in dlg2.info.text(), dlg2.info.text()[:60])
    frage["antwort"], frage["n"] = QMessageBox.No, 0
    dlg2._alle_standard()
    check("N82: „Alle auf Standard“ fragt zuerst; Nein ändert nichts", frage["n"] == 1 and [dict(b) for b in dlg2._arbeit] == stand)
    frage["antwort"] = QMessageBox.Yes
    dlg2._alle_standard()
    check("N82: „Alle auf Standard“ nach Ja: ein Schritt", dlg2.n_rechnung() == 1, str(dlg2.n_rechnung()))
    check("N82: Fenster erklärt „Standard“ in einem Satz", "Standard heißt" in dlg2.info.text()
          and "Zeile auf Standard" in dlg2.info.text() and "Schrittzahl bleibt" in dlg2.std_btn.toolTip() + dlg2.info.text())
    dlg.deleteLater()
    dlg2.deleteLater()
    w.close()

    # ------------------------------------------------------------------ N83: „frei“ lesbar
    w, key_weg, _ = neues_fenster()
    dlg = LastschrittDialog(w, w._schritt_zeilen(), w)
    i = zeile(dlg, key_weg)
    dlg.schritt_hinzu()
    dlg.schritt_hinzu()
    for k in (1, 2, 3):
        dlg.setze_vektor(i, k, [0.0, 0.0, -5.0 * k / 3], [True, True, False])
    muster = re.compile(r"^x frei · y frei · z -?\d+(,\d+)? mm$")
    vor = dlg.zellen_text()[i][1:4]
    check("N83: gesperrte und freie Richtungen getrennt „x frei · y frei · z … mm“", all(muster.match(t.replace("−", "-")) for t in vor), str(vor))
    dlg.gleichmaessig(i)
    nach = dlg.zellen_text()[i][1:4]
    check("N83: gleiches Bild nach „Gleichmäßig“ (gleiche Form, frei bleibt)", all(muster.match(t.replace("−", "-")) for t in nach)
          and all(schritt_frei(dlg._arbeit[i], k) == [True, True, False] for k in (1, 2, 3)), str(nach))
    dlg.setze_vektor(i, 1, [0.0, 0.0, 0.0], [False, True, True])
    t1 = dlg.zellen_text()[i][1].replace("−", "-")
    check("N83: gesperrt und frei gemischt: „x 0 mm · y frei · z frei“ (x auf 0 mm gesperrt)", t1 == "x 0 mm · y frei · z frei", t1)
    check("N83: ohne frei bleibt die kurze Form", vektor_text(bc_von(w, key_weg), 1, 1).replace("−", "-") == "0;0;-5 mm",
          vektor_text(bc_von(w, key_weg), 1, 1))
    dlg.deleteLater()
    w.close()

    # ------------------------------------------------------------------ N78: Pfeil der Verschiebung
    w, key_weg, key_kraft = neues_fenster()

    def pfeil(key):
        acts = w.actors.get(key) or []
        if len(acts) < 2:
            return None
        b = np.array(acts[1].mapper.dataset.bounds, dtype=float)
        return b

    mitte_z = float(np.array(bc_von(w, key_weg)["face_mesh"].center_of_mass())[2])
    b1 = pfeil(key_weg)
    check("N78: Verschiebung (−5 mm, Lastfall 1) hat einen Pfeil", b1 is not None, str(len(w.actors.get(key_weg, []))))
    check("N78: Pfeil liegt in z-Richtung über der Fläche und zeigt nach unten (−z)",
          b1 is not None and b1[4] >= mitte_z - 1e-6 and (b1[5] - b1[4]) > 3 * max(b1[1] - b1[0], b1[3] - b1[2]) * 0.5, str(b1))
    laenge1 = float(b1[5] - b1[4])
    w.add_load_case_column()
    w.add_load_case_column()
    b = bc_von(w, key_weg)
    b["load_cases"] = {"1": [0.0, 0.0, -5.0], "2": [0.0, 0.0, 2.5], "3": [0.0, 0.0, 0.0]}
    w._refresh_load_case_labels()
    w.ansicht_weiter(1)
    check("N78: Ansicht Lastfall 2", w.ansicht_lf == 2, str((w.ansicht_lf, w.ansicht_schritt)))
    b2 = pfeil(key_weg)
    check("N78: Lastfall 2 (+2,5 mm): Pfeil auf der anderen Seite, kürzer als bei −5 mm",
          b2 is not None and b2[5] <= mitte_z + 1e-6 and (b2[5] - b2[4]) < laenge1 - 1e-6, f"{b2} | Länge LF1 {laenge1:.3f}")
    w.ansicht_weiter(1)
    check("N78: Lastfall 3 (Weg 0): kein Pfeil", pfeil(key_weg) is None and len(w.actors[key_weg]) == 1)
    w.ansicht_weiter(1)
    b1b = pfeil(key_weg)
    check("N78: zurück zu Lastfall 1: Pfeil wie zuvor", b1b is not None and abs((b1b[5] - b1b[4]) - laenge1) < 1e-6, str(b1b))
    w.setze_lastschritte(key_weg, schritte={"1": 1 / 3, "2": 2 / 3, "3": 1.0})
    w.ansicht_lf, w.ansicht_schritt = 1, 1
    w._lastpfeile_aktualisieren()
    k1 = pfeil(key_weg)
    w.ansicht_schritt = 3
    w._lastpfeile_aktualisieren()
    k3 = pfeil(key_weg)
    check("N78: Pfeil folgt dem Lastschritt (Schritt 1 von 3 kürzer als Schritt 3)",
          k1 is not None and k3 is not None and (k1[5] - k1[4]) < (k3[5] - k3[4]) - 1e-6,
          f"{(k1[5] - k1[4]) if k1 is not None else None} {(k3[5] - k3[4]) if k3 is not None else None}")
    # Verschiebung Normal (positiv = in das Bauteil hinein): Pfeil von außen auf die Fläche y = 20 (Normale +y), also bei y > 20
    from src.geometry.importer import face_to_polydata as _fp
    fy1 = next(f for f in w.cad_parts[0]["shape"].faces() if "PLANE" in str(f.geom_type).upper()
               and abs(f.center().Y - 20.0) < 1e-6)
    w._apply_bc_to_selection("displacement", "Verschiebung Normal (mm)", 2.0, "2",
                             override_faces=[{"face": fy1, "hash": M.face_hash(fy1), "mesh": _fp(fy1), "part_idx": 0}])
    kn = w.bcs[-1]["key"]
    w.ansicht_lf, w.ansicht_schritt = 1, 3                  # 3 Schritte im Modell: ohne Eingabe wirkt der Weg erst im letzten
    w._lastpfeile_aktualisieren()
    bn = pfeil(kn)
    check("N78: Verschiebung Normal +2 mm (ins Bauteil): Pfeil außen auf der +y-Seite der Fläche, zeigt zur Fläche",
          bn is not None and bn[2] >= 20.0 - 1e-3 and (bn[3] - bn[2]) > 2 * max(bn[1] - bn[0], bn[5] - bn[4]) * 0.5, str(bn))
    w.close()

    # ------------------------------------------------------------------ N79/N80: Lastfall entfernen mit Auswahl
    w, key_weg, key_kraft = neues_fenster()
    w.add_load_case_column()
    w.add_load_case_column()
    b = bc_von(w, key_weg)
    b["load_cases"] = {"1": [0.0, 0.0, -5.0], "2": [0.0, 0.0, -3.0], "3": [0.0, 0.0, -1.0]}
    w.set_load_case_name(3, "Reserve")
    w._refresh_load_case_labels()
    w.ansicht_weiter(1)
    check("N80: aktiver Lastfall der Ansicht ist 2", w.ansicht_lf == 2, str(w.ansicht_lf))
    seen = {}
    orig_exec = QDialog.exec

    def fake_exec(self):
        t = getattr(w, "_lastfall_entfernen_dialog", None)
        if t is None or t[0] is not self:
            return orig_exec(self)
        d, boxen, keine, ok_btn = t
        seen["vorgabe"] = [c.isChecked() for c in boxen]
        seen["texte"] = [c.text() for c in boxen]
        keine.click()
        seen["nach_keine"] = [c.isChecked() for c in boxen]
        seen["ok_aus_keine"] = not ok_btn.isEnabled()
        for c in boxen:
            c.setChecked(True)
        seen["ok_aus_alle"] = not ok_btn.isEnabled()
        keine.click()
        boxen[seen["welcher"]].setChecked(True)
        seen["ok_an"] = ok_btn.isEnabled()
        return QDialog.Accepted
    QDialog.exec = fake_exec
    seen["welcher"] = 0                                    # der Nutzer wählt Lastfall 1 statt der Vorgabe (2)
    stand_vorher = w._n_load_case_columns()
    w.on_remove_load_case_click()
    QDialog.exec = orig_exec
    check("N80: Auswahl nennt alle 3 Lastfälle, Vorgabe = aktiver Lastfall 2", seen.get("vorgabe") == [False, True, False]
          and len(seen["texte"]) == 3 and "Reserve" in seen["texte"][2], str(seen.get("vorgabe")))
    check("N79: „Keine“ wählt alle ab (und sperrt „Entfernen“); alle gewählt ist nicht erlaubt; eine Wahl → Entfernen frei",
          seen.get("nach_keine") == [False] * 3 and seen.get("ok_aus_keine") and seen.get("ok_aus_alle") and seen.get("ok_an"), str(seen))
    b = bc_von(w, key_weg)
    check("N80: Lastfall 1 entfernt, die höheren rücken nach (alt 2 → 1, alt 3 → 2)",
          stand_vorher == 3 and w._n_load_case_columns() == 2 and b["load_cases"] == {"1": [0.0, 0.0, -3.0], "2": [0.0, 0.0, -1.0]}
          and w.load_case_names == {"2": "Reserve"}, f"{w._n_load_case_columns()} {b.get('load_cases')} {w.load_case_names}")
    check("N80: Ansicht zeigt gültigen Lastfall nach dem Entfernen", w.ansicht_lf in (1, 2), str(w.ansicht_lf))
    # Abbruch lässt alles
    QDialog.exec = lambda self: QDialog.Rejected if getattr(w, "_lastfall_entfernen_dialog", (None,))[0] is self else orig_exec(self)
    w.on_remove_load_case_click()
    QDialog.exec = orig_exec
    check("N80: Abbrechen entfernt nichts", w._n_load_case_columns() == 2)
    n_ = w.remove_load_case_column()                       # ohne Angabe: wie bisher der letzte
    check("N80: remove_load_case_column() ohne Angabe entfernt den letzten", n_ == 1 and w._n_load_case_columns() == 1)
    w.close()

    print("\nGESAMT: " + ("ALLE PASS" if ok else "FEHLER"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(code)
