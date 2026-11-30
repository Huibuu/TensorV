"""
Ergebnis-Export für die Weiterverarbeitung (Doku 29 § Export VTU/CSV).

* `export_vtu(voxel_mesh, results, pfad)` – das gesamte Voxelnetz mit allen Knotenfeldern der Rechnung (ParaView u. a.).
* `export_csv(flaeche, felder, pfad)` – Punkte einer Fläche (oder des Netzes) mit beliebigen Feldern als Tabelle.

Reine Funktionen ohne Qt; kein Zugriff auf `main.py`. Die Feldnamen entsprechen der Ergebnisart-Auswahl der Anzeige
(`main.EXTRA_NODAL_FIELDS` und `update_results_visualization`) – bei neuen Ergebnisgrößen beide Tabellen pflegen.
"""
import csv
import os

import numpy as np

from src import units as UN

PART_ARRAY = "part_id"      # wie geometry.voxelizer.PART_ARRAY (Zellarray, 0-basiert)
PART_NAME = "Bauteil-ID"    # Ausgabename (1-basiert wie in der Anzeige „Bauteil 1“)

# Ergebnis-Schlüssel → Feldname (identisch zur Anzeige)
NODAL_NAMES = {
    "nodal_stress_vm": "Spannung Von-Mises (MPa)", "nodal_stress_wp": "Spannung Worst Principal (MPa)",
    "nodal_stress_xx": "Spannung XX (MPa)", "nodal_stress_yy": "Spannung YY (MPa)", "nodal_stress_zz": "Spannung ZZ (MPa)",
    "nodal_stress_xy": "Spannung XY (MPa)", "nodal_stress_yz": "Spannung YZ (MPa)", "nodal_stress_xz": "Spannung XZ (MPa)",
    "nodal_stress_p1": "Hauptspannung S1 (MPa)", "nodal_stress_p2": "Hauptspannung S2 (MPa)",
    "nodal_stress_p3": "Hauptspannung S3 (MPa)", "nodal_stress_gdh": "Vergleichsspannung GDH (MPa)",
    "nodal_strain_vm": "Dehnung Von-Mises (%)", "nodal_strain_wp": "Dehnung Worst Principal (%)",
    "nodal_strain_xx": "Dehnung XX (%)", "nodal_strain_yy": "Dehnung YY (%)", "nodal_strain_zz": "Dehnung ZZ (%)",
    "nodal_strain_xy": "Dehnung XY (%)", "nodal_strain_yz": "Dehnung YZ (%)", "nodal_strain_xz": "Dehnung XZ (%)",
    "nodal_strain_p1": "Hauptdehnung E1 (%)", "nodal_strain_p2": "Hauptdehnung E2 (%)", "nodal_strain_p3": "Hauptdehnung E3 (%)",
    "nodal_contact_pressure": "Kontaktdruck (MPa)", "nodal_contact_pressure_raw": "Kontaktdruck roh (MPa)",
    "nodal_contact_shear": "Kontakt-Reibspannung (MPa)", "nodal_contact_gap": "Kontaktspalt (mm)",
    "nodal_stress_err": "Spannungsunsicherheit (MPa)", "nodal_stress_err_rel": "Spannungsunsicherheit (%)",
    # Wärmerechnung (TM4, Doku 60 § 4.6): Namen wie in der Anzeige und im Exact-Export (frd_lesen.ANZEIGE)
    "nodal_temperature": "Temperatur (°C)", "nodal_delta_t": "Temperaturänderung ΔT (K)",
    "nodal_heat_flux": "Wärmestromdichte (W/m²)", "nodal_heat_flux_x": "Wärmestromdichte X (W/m²)",
    "nodal_heat_flux_y": "Wärmestromdichte Y (W/m²)", "nodal_heat_flux_z": "Wärmestromdichte Z (W/m²)",
    "nodal_temp_gradient": "Temperaturgefälle (K/mm)",
}
# Zellgrößen (ein Wert je Voxel), nur wenn die Länge zur Zellzahl passt
CELL_NAMES = {
    "stress_vm": "Spannung Von-Mises Zelle (MPa)", "strain_vm": "Dehnung Von-Mises Zelle (%)",
    "cell_volume_fraction": "Volumenanteil Zelle",
}


def _ensure_ext(pfad, ext):
    pfad = os.fspath(pfad)
    return pfad if pfad.lower().endswith(ext) else pfad + ext


def _node_part(grid):
    """Bauteil-Index je Knoten (0-basiert; Knoten ohne Zelle: 0)."""
    n = grid.n_points
    out = np.zeros(n, dtype=np.int64)
    if PART_ARRAY not in grid.cell_data or grid.n_cells == 0:
        return out
    cp = np.asarray(grid.cell_data[PART_ARRAY], dtype=np.int64)
    cells = np.asarray(grid.cells).reshape(-1, 9)[:, 1:]
    out[cells.ravel()] = np.repeat(cp, 8)
    return out


def build_result_grid(voxel_mesh, results):
    """Voxelnetz (Kopie) mit allen Knoten- und Zellfeldern der Rechnung. Rückgabe: (Gitter, Liste der Feldnamen).

    voxel_mesh: pyvista.UnstructuredGrid (VTK_VOXEL, Zellarray „part_id“ optional)
    results:    Ergebnis-Dict von `WarpSolver.solve()` (displacements, nodal_*, stress_vm, …); bei gedrehtem Gitter
                (results["grid_R"], `grid_frame.ergebnis_ins_modell`) stehen Komponenten im Modellsystem, die Punkte
                werden mit Rᵀ zurückgedreht
    Das übergebene Netz wird nicht verändert. Länge der Felder passt nicht zum Netz → ValueError (veraltetes Ergebnis).
    """
    import pyvista as pv
    if results is None or "displacements" not in results:
        raise ValueError("Kein Ergebnis zum Exportieren (keine Verschiebungen vorhanden).")
    n_pts, n_cells = voxel_mesh.n_points, voxel_mesh.n_cells
    disp = np.asarray(results["displacements"], dtype=np.float64).reshape(-1, 3)
    if len(disp) != n_pts:
        raise ValueError(f"Ergebnis passt nicht zum Netz: {len(disp)} Verschiebungen, aber {n_pts} Knoten "
                         "(Netz seit der Rechnung geändert?).")

    pts = np.asarray(voxel_mesh.points)
    R = results.get("grid_R")                                   # Gitterausrichtung (F21): Punkte im CAD-System ausgeben
    if R is not None and not np.allclose(np.asarray(R, dtype=float), np.eye(3), atol=1e-14):
        pts = (pts.astype(np.float64) @ np.asarray(R, dtype=float))          # Rᵀ·x als Zeilenvektoren
    grid = pv.UnstructuredGrid(voxel_mesh.cells, voxel_mesh.celltypes, pts)
    names = []

    def put(name, arr):
        grid.point_data[name] = np.ascontiguousarray(arr)
        names.append(name)

    put("Verschiebung (mm)", disp)                                     # Vektor, in ParaView als 3 Komponenten
    put("Verschiebung Betrag (mm)", np.linalg.norm(disp, axis=1))
    for k, ax in enumerate("XYZ"):
        put(f"Verschiebung {ax} (mm)", disp[:, k])
    for key, name in NODAL_NAMES.items():
        if key in results and results[key] is not None:
            a = np.asarray(results[key])
            if a.ndim == 1 and len(a) == n_pts:
                put(name, a.astype(np.float32))
    for key in sorted(results):                                         # unbekannte nodal_*-Felder nicht verlieren
        if key.startswith("nodal_") and key not in NODAL_NAMES and key not in ("nodal_counts", "nodal_forces"):
            a = np.asarray(results[key])
            if a.ndim == 1 and len(a) == n_pts and a.dtype.kind in "fiu":
                put(key, a.astype(np.float32))
    if "nodal_forces" in results:
        nf = np.asarray(results["nodal_forces"]).reshape(-1, 3)
        if len(nf) == n_pts:
            put("Knotenkraft K·u (N)", nf)
    if "node_part" in results and len(np.asarray(results["node_part"])) == n_pts:
        part = np.asarray(results["node_part"], dtype=np.int64)
    else:
        part = _node_part(voxel_mesh)
    put(PART_NAME, part + 1)

    for key, name in CELL_NAMES.items():
        if key in results:
            a = np.asarray(results[key])
            if a.ndim == 1 and len(a) == n_cells:
                grid.cell_data[name] = a.astype(np.float32)
                names.append(name)
    if PART_ARRAY in voxel_mesh.cell_data:
        grid.cell_data[PART_NAME] = np.asarray(voxel_mesh.cell_data[PART_ARRAY], dtype=np.int64) + 1
        names.append(PART_NAME + " (Zelle)")
    return grid, names


def export_vtu(voxel_mesh, results, pfad):
    """Voxelnetz mit allen Knoten- und Zellfeldern der Rechnung als VTU schreiben. Rückgabe: Liste der Feldnamen
    (ValueError bei veraltetem Ergebnis, siehe `build_result_grid`)."""
    grid, names = build_result_grid(voxel_mesh, results)
    from src import haftung
    grid.field_data["Hinweis"] = [haftung.kurz_ascii()]               # LZ3: Haftungshinweis in der Datei (kein Knoten-/Zellfeld)
    grid.save(_ensure_ext(pfad, ".vtu"))
    return names


def _csv_spalte(name):
    """(Spaltenname, Faktor) im gewählten Einheitensystem (F16). Im Standardsystem: Name unverändert, Faktor 1.
    Die Kraft des Feldes „Knotenkraft K·u (N)“ kennt `units.feld_art` nicht und wird hier gesondert behandelt."""
    if str(name).endswith("(N)"):
        return str(name)[:-3] + f"({UN.einheit('F')})", UN.faktor("F")
    return UN.feld_anzeigename(name), UN.feld_faktor(name)


def export_csv(flaeche, felder, pfad):
    """Punkte (x, y, z) und gewählte Felder als CSV (Trennzeichen „;“, Dezimalpunkt, UTF-8 mit BOM für Excel).
    Spaltenköpfe mit Einheit des gewählten Systems (units.py), Werte darin umgerechnet; im Standardsystem (mm, N, MPa)
    unverändert. (Die VTU bleibt dagegen immer in mm, N, MPa: Koordinaten tragen dort keine Einheit.)

    flaeche: pyvista-Netz (Fläche oder Voxelnetz) mit `points` und `point_data`
    felder:  Liste der Feldnamen (None = alle Punktfelder); Vektorfelder werden in _x/_y/_z aufgeteilt
    Rückgabe: Anzahl geschriebener Zeilen.
    """
    pts = np.asarray(flaeche.points, dtype=np.float64).reshape(-1, 3)
    pd = flaeche.point_data
    avail = [k for k in pd.keys() if not str(k).startswith("_")]
    if felder is None:
        felder = avail
    felder = list(felder)
    fl, el = UN.faktor("L"), UN.einheit("L")
    cols, head = [pts[:, 0] * fl, pts[:, 1] * fl, pts[:, 2] * fl], [f"x ({el})", f"y ({el})", f"z ({el})"]
    for name in felder:
        if name not in pd:
            raise KeyError(f"Feld „{name}“ nicht vorhanden – verfügbar: {', '.join(avail)}")
        a = np.asarray(pd[name])
        if len(a) != len(pts):
            raise ValueError(f"Feld „{name}“ hat {len(a)} Werte für {len(pts)} Punkte.")
        kopf, fak = _csv_spalte(name)
        if a.ndim == 1:
            cols.append(a.astype(np.float64) * fak)
            head.append(kopf)
        else:
            a = a.reshape(len(a), -1)
            for j in range(a.shape[1]):
                suffix = "xyz"[j] if a.shape[1] == 3 else str(j + 1)
                cols.append(a[:, j].astype(np.float64) * fak)
                head.append(f"{kopf}_{suffix}")
    data = np.column_stack(cols)
    pfad = _ensure_ext(pfad, ".csv")
    with open(pfad, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(head)
        for row in data:
            w.writerow([f"{v:.8g}" for v in row])
    return len(data)
