"""
Netz und Ressourcen (ab v3.8.0, dokumentation/34_ui.md § 6).

* Voxelzahl frei eintippen ("2,5 Mio", "800000", "1.2e6", "300 k") → Voxel entlang der längsten Kante (die bisherige
  „Auflösung“, im Projekt weiter "resolution").
* Schätzung vor dem Rechnen (Voxel, Kantenlänge, ungefährer GPU-Speicher).
* Nach dem Lösen: tatsächlich genutzter GPU-Speicher (Spitzenwert, gemessen), Arbeitsspeicher und Rechenzeit, daraus
  „Verfeinerung möglich bis ca. … Voxel“ – in Worten, die man ohne FEM-Wissen versteht.
"""
import json
import os
import re
import threading
import time
import numpy as np

# Speicherbedarf VOR der Rechnung (Paket V3b, Doku 32 § 11; Messung tests/messung_grundlast.py, Anhang C1):
# Spitze des Warp-Speicherpools = Grundlast + Byte je Voxel · Voxelzahl.
#   ohne Kontakt (Quader, 0,25–4,4 Mio. Voxel) 530–570 Byte/Voxel; Messhalterung (2,6 Mio.) 634; 13,09 Mio. gelaufen mit
#   7383 MB (545 Byte/Voxel + 245 MB); mit Kontakt (zwei Quader, 0,2–5,8 Mio.) 606–649 Byte/Voxel.
# CUDA-Kontext und Bildschirm liegen außerhalb des Pools (auf der 8-GB-Karte ~1,1 GB): darum wird gegen den
# tatsächlich freien Speicher geprüft, nicht gegen die Gesamtgröße.
GPU_BYTES_PER_VOXEL = 580.0
GPU_BYTES_PER_VOXEL_KONTAKT = 620.0
GPU_BYTES_BASE = 250 * 2 ** 20
# Arbeitsspeicher: grobe Annahme (Voxelnetz + Ergebnisfelder + Darstellung), nicht als Spitze gemessen
RAM_BYTES_PER_VOXEL = 400.0
RAM_BYTES_BASE = 1.5 * 2 ** 30
RESERVE_FRACTION = 0.10      # 10 % des GPU-Speichers frei lassen (Treiber, Anzeige, Schwankung)


def parse_voxel_count(text):
    """'2,5 Mio' / '2.5 mio.' / '800000' / '800 000' / '1.2e6' / '300 k' / '300 Tsd' → int oder None."""
    if text is None:
        return None
    s = str(text).strip().lower().replace("voxel", "").strip()
    if not s:
        return None
    mult = 1.0
    for suf, f in (("millionen", 1e6), ("mio.", 1e6), ("mio", 1e6), ("m", 1e6), ("tsd.", 1e3), ("tsd", 1e3),
                   ("tausend", 1e3), ("k", 1e3)):
        if s.endswith(suf):
            mult, s = f, s[: -len(suf)].strip()
            break
    s = s.replace(" ", "").replace("'", "")
    if "," in s and "." in s:                 # 1.200.000,5 oder 1,200,000.5
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:                     # 1.200.000
        s = s.replace(".", "")
    try:
        v = float(s) * mult
    except ValueError:
        return None
    return int(round(v)) if np.isfinite(v) and v > 0 else None


def fmt_count(n):
    """1234567 → '1,23 Mio.'; 85000 → '85 000'."""
    n = float(n)
    if n >= 1e6:
        return f"{n / 1e6:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " Mio."
    return f"{int(round(n)):,}".replace(",", " ")


def fmt_bytes(b):
    b = float(b)
    if b >= 1024 ** 3:
        return f"{b / 1024 ** 3:.1f}".replace(".", ",") + " GB"
    return f"{b / 1024 ** 2:.0f} MB"


def fmt_time(s):
    s = float(s)
    if s < 90:
        return f"{s:.0f} s"
    if s < 3600:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h".replace(".", ",")


def resolution_for_count(n_target, volume, extent):
    """
    Voxel entlang der längsten Kante für eine gewünschte Gesamtzahl: Voxelzahl ≈ Volumen / Kante³, Kante = extent/res.
    volume: Bauteilvolumen [mm³] (Voxel liegen nur im Material), extent: längste Kante des Hüllquaders [mm].
    """
    if not n_target or not volume or not extent:
        return None
    pitch = (float(volume) / float(n_target)) ** (1.0 / 3.0)
    return int(round(float(extent) / pitch))


def count_for_resolution(res, volume, extent):
    if not res or not volume or not extent:
        return 0
    pitch = float(extent) / float(res)
    return float(volume) / pitch ** 3


class GpuMemorySampler:
    """Spitzenwert des GPU-Speichers (Warp-Speicherpool) während einer Rechnung, im Hintergrund alle 50 ms abgefragt."""

    def __init__(self, device="cuda:0", interval=0.05):
        self.device, self.interval = device, interval
        self.peak = 0
        self.base = 0
        self._stop = threading.Event()
        self._t = None
        self.total = self.free_at_start = self.free_at_end = None

    def _used(self):
        import warp as wp
        return int(wp.get_mempool_used_mem_current(self.device))

    def start(self):
        try:
            import warp as wp
            d = wp.get_device(self.device)
            self.total, self.free_at_start = int(d.total_memory), int(d.free_memory)
            self.base = self.peak = self._used()
        except Exception:                     # noqa: BLE001 – ohne GPU-Abfrage keine Ressourcenanzeige, Rechnung geht
            return self
        self._stop.clear()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            try:
                self.peak = max(self.peak, self._used())
            except Exception:                 # noqa: BLE001
                return
            time.sleep(self.interval)

    def stop(self):
        self._stop.set()
        if self._t is not None:
            self._t.join(timeout=1.0)
            try:
                import warp as wp
                self.peak = max(self.peak, self._used())
                self.free_at_end = int(wp.get_device(self.device).free_memory)
            except Exception:                 # noqa: BLE001
                pass
        return self


def evaluate(n_voxels, pitch, solve_time, gpu_peak, gpu_total, gpu_free_at_end, gpu_base=0, ram_used=None,
             ram_total=None):
    """
    Auswertung nach dem Lösen. Speicher wächst etwa linear mit der Voxelzahl, die Rechenzeit (Multigrid, Kontakt
    ausgenommen) etwas mehr als linear (Exponent 1,15, an der Validierung abgeschätzt).
    Rückgabe: dict mit Kennzahlen und 'text' (mehrzeilig, für Statusleiste/Auswertungsbaum).
    """
    out = {"n": n_voxels, "pitch": pitch, "time": solve_time, "gpu_peak": gpu_peak, "gpu_total": gpu_total}
    lines = []
    use = max(int(gpu_peak) - int(gpu_base or 0), 1)
    if gpu_total:
        lines.append(f"GPU-Speicher: {fmt_bytes(gpu_peak)} von {fmt_bytes(gpu_total)} genutzt "
                     f"({100 * gpu_peak / gpu_total:.0f} %)")
    if ram_used and ram_total:
        lines.append(f"Arbeitsspeicher: {fmt_bytes(ram_used)} von {fmt_bytes(ram_total)}")
    lines.append(f"Rechenzeit: {fmt_time(solve_time)} für {fmt_count(n_voxels)} Voxel")
    # Verfügbar für die Rechnung = nach der Rechnung freier Speicher + was die Rechnung selbst belegt hat, minus
    # Reserve. NICHT der beim Start „freie“ Speicher: Warp hält Speicher im Pool fest (reserviert, aber gerade
    # unbelegt) – der zählte weder als frei noch als belegt, die Reserve wurde viel zu klein geschätzt (Rückmeldung
    # Nutzer v3.8.0: „73 % genutzt, aber Speicher zu knapp“).
    avail = float(gpu_free_at_end or 0) + use - RESERVE_FRACTION * float(gpu_total or 0)
    if gpu_total and gpu_free_at_end is not None and avail > 0:
        factor = avail / use                       # wie viel mehr Voxel in den Speicher passen
        out["max_voxels"] = n_max = n_voxels * factor
        if factor >= 1.3:
            lin = factor ** (1.0 / 3.0)
            t_new = solve_time * factor ** 1.15
            de = lambda x, f: format(x, f).replace(".", ",")      # noqa: E731 – Zahl mit deutschem Komma
            lines.append(f"Feiner möglich: bis ca. {fmt_count(n_max)} Voxel – je Richtung {de(lin, '.1f')}× feiner, "
                         f"Voxelkante {de(pitch / lin, '.3g')} statt {de(pitch, '.3g')} mm, "
                         f"Rechenzeit dann ca. {fmt_time(t_new)}")
        elif factor >= 1.05:
            lines.append("Feiner kaum möglich: der GPU-Speicher ist fast ausgelastet")
        else:
            lines.append("Feiner geht nicht mehr: der GPU-Speicher ist ausgelastet")
        out["factor"] = factor
    out["text"] = "\n".join(lines)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Prüfung vor der Rechnung: reicht der PC, wie lange dauert es? (Paket V3b, Doku 32 § 11)
# ---------------------------------------------------------------------------------------------------------------------
def gpu_bedarf(n_voxel, kontakt=False):
    """Voraussichtlicher GPU-Speicher (Byte) der Rechnung."""
    return GPU_BYTES_BASE + (GPU_BYTES_PER_VOXEL_KONTAKT if kontakt else GPU_BYTES_PER_VOXEL) * float(n_voxel)


def ram_bedarf(n_voxel):
    """Grob geschätzter Arbeitsspeicher (Byte) des Programms mit Netz und Ergebnissen."""
    return RAM_BYTES_BASE + RAM_BYTES_PER_VOXEL * float(n_voxel)


def gpu_status(device="cuda:0"):
    """(vorhanden, frei [Byte], gesamt [Byte], Name). Ohne CUDA: (False, 0, 0, ""); nicht abfragbar: (None, 0, 0, "")."""
    try:
        import warp as wp
        if not wp.is_cuda_available():
            return False, 0, 0, ""
        d = wp.get_device(device)
        return True, int(d.free_memory), int(d.total_memory), str(getattr(d, "name", "") or "")
    except Exception:                                  # noqa: BLE001 – ohne Abfrage keine Prüfung, Rechnung geht
        return None, 0, 0, ""


def ram_status():
    """(frei [Byte], gesamt [Byte]) des Arbeitsspeichers oder (None, None)."""
    try:
        import psutil
        vm = psutil.virtual_memory()
        return int(vm.available), int(vm.total)
    except Exception:                                  # noqa: BLE001
        return None, None


# --- Rechendauer ----------------------------------------------------------------------------------------------------
# Grundmodell (Messung tests/messung_grundlast.py, RTX 3070 Laptop, ein Lastfall ohne Kontakt: 16 000 Voxel 1,0 s,
# 1,0 Mio. 4,5 s, 2,66 Mio. 9,0 s, 4,39 Mio. 13,1 s): t = ZEIT_T0 + ZEIT_JE_VOXEL · n. Weitere Lastfälle brauchen
# ~62 % des ersten (Messhalterung 8,4 gegen 13,5 s, Zwischenspeicher der Lagerung). Kontakt (gemessen, 1,7–5,8 Mio. Voxel,
# zwei Quader): verbunden ×2,0, reibungsfrei ×2,5; reibungsbehaftet und weitere Kontakte sind Annahmen.
ZEIT_T0 = 0.8
ZEIT_JE_VOXEL = 3.0e-6
ZEIT_WEITERER_LASTFALL = 0.62
KONTAKT_ZUSCHLAG = {"bonded": 1.0, "no_separation": 1.0, "frictionless": 1.5, "frictional": 2.0}   # Zuschlag zum Faktor 1
KONTAKT_WEITERER = 0.5            # Annahme: jeder weitere Kontakt kostet halb so viel wie der erste
_KALIBRIER_MAX = 10               # so viele frühere Rechnungen der Maschine fließen in den Ausgleich ein
_KALIBRIER_GRENZEN = (0.3, 3.0)   # Ausgleichsfaktor wird begrenzt (Ausreißer, andere Last auf der Maschine)


def _kontakt_zuschlag(kontakte):
    z = sorted((KONTAKT_ZUSCHLAG.get(str(k), 1.5) for k in kontakte), reverse=True)
    return sum(v if i == 0 else v * KONTAKT_WEITERER for i, v in enumerate(z))


def zeit_modell(n_voxel, lastfaelle=1, kontakte=(), teilschritte=1):
    """Rechendauer [s] nach dem Grundmodell, ohne Ausgleich durch frühere Rechnungen. EF1 (N149): mit gleitendem Kontakt
    kostet jeder Teilschritt je Lastschritt (großes Gleiten, Zwischenschritte) den Kontaktzuschlag erneut – Schnapphaken 3 mm:
    154 105 Voxel, 28 Teilschritte, gemessen 39,2 s gegen 2,2 s ohne Teilschritte (Faktor 18); mit Teilschritten 27 s."""
    lf = max(int(lastfaelle or 1), 1)
    nv = ZEIT_JE_VOXEL * float(n_voxel) * (1.0 + ZEIT_WEITERER_LASTFALL * (lf - 1))
    kz = _kontakt_zuschlag(list(kontakte or ()))
    gleitend = any(str(k) in ("frictionless", "frictional") for k in (kontakte or ()))
    if gleitend:
        kz *= max(int(teilschritte or 1), 1)
    return ZEIT_T0 * lf + nv * (1.0 + kz)


def zeitdatei():
    """Zeiten früherer Rechnungen: %LOCALAPPDATA%\\TensorV\\rechenzeiten.json (überschreibbar über FEM_RECHENZEITEN)."""
    env = os.environ.get("FEM_RECHENZEITEN")
    if env:
        return env
    from src import appdaten
    return os.path.join(appdaten.datenordner(), "rechenzeiten.json")


def _lade_zeiten(pfad=None):
    try:
        with open(pfad or zeitdatei(), encoding="utf-8") as f:
            d = json.load(f)
        return [r for r in d if isinstance(r, dict) and r.get("n") and r.get("t")] if isinstance(d, list) else []
    except Exception:                                  # noqa: BLE001 – fehlt oder kaputt: keine Vorgeschichte
        return []


def zeit_merken(n_voxel, sekunden, lastfaelle=1, kontakte=(), geraet="", pfad=None, teilschritte=1):
    """Gemessene Rechenzeit speichern (die letzten 50). True, wenn geschrieben. Nicht konvergierte, abgebrochene oder
    sehr kurze Rechnungen soll der Aufrufer nicht melden."""
    try:
        n, t = float(n_voxel), float(sekunden)
        if not (n > 0 and t > 0.2 and np.isfinite(t)):
            return False
        if pfad is None and not os.environ.get("FEM_RECHENZEITEN") and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return False        # EF1: Testläufe (ohne Bildschirm) verfälschten die Zeiten dieses PCs (Nutzer-Datei voller 1-s-Läufe)
        pfad = pfad or zeitdatei()
        recs = _lade_zeiten(pfad)
        recs.append({"n": int(n), "t": round(t, 2), "lf": max(int(lastfaelle or 1), 1),
                     "kontakte": [str(k) for k in (kontakte or ())], "teil": max(int(teilschritte or 1), 1), "geraet": str(geraet or ""),
                     "zeit": time.strftime("%Y-%m-%d %H:%M:%S")})
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(recs[-50:], f, ensure_ascii=False, indent=1)
        return True
    except Exception:                                  # noqa: BLE001 – Zusatz, darf die Rechnung nie stören
        return False


def zeit_ausgleich(geraet="", pfad=None):
    """(Faktor, Anzahl): Median von gemessen/Modell über die letzten Rechnungen dieser Maschine (nur gleiches Gerät,
    wenn der Name bekannt ist). Ohne Vorgeschichte (1,0, 0)."""
    recs = [r for r in _lade_zeiten(pfad) if not geraet or not r.get("geraet") or r.get("geraet") == geraet]
    q = []
    for r in recs[-_KALIBRIER_MAX:]:
        m = zeit_modell(r["n"], r.get("lf", 1), r.get("kontakte", ()), r.get("teil", 1))
        if m > 0:
            q.append(float(r["t"]) / m)
    if not q:
        return 1.0, 0
    return float(np.clip(np.median(q), *_KALIBRIER_GRENZEN)), len(q)


def zeit_schaetzen(n_voxel, lastfaelle=1, kontakte=(), geraet="", pfad=None, teilschritte=1):
    """Geschätzte Rechendauer: dict {t [s], t_modell, faktor, n_frueher}."""
    t0 = zeit_modell(n_voxel, lastfaelle, kontakte, teilschritte)
    f, k = zeit_ausgleich(geraet, pfad)
    return {"t": t0 * f, "t_modell": t0, "faktor": f, "n_frueher": k}


def zeit_text(n_voxel, lastfaelle=1, kontakte=(), geraet="", pfad=None, teilschritte=1):
    """Satz für die Modellprüfung, z. B. „ca. 40 s (1 Lastfall, 1 Kontakt, nach 3 früheren Rechnungen dieses PCs)“."""
    z = zeit_schaetzen(n_voxel, lastfaelle, kontakte, geraet, pfad, teilschritte)
    lf = max(int(lastfaelle or 1), 1)
    teile = ["1 Lastfall" if lf == 1 else f"{lf} Lastfälle"]
    nk = len(list(kontakte or ()))
    if nk:
        teile.append("1 Kontakt" if nk == 1 else f"{nk} Kontakte")
    if int(teilschritte or 1) > 1 and any(str(k) in ("frictionless", "frictional") for k in (kontakte or ())):
        teile.append(f"etwa {int(teilschritte)} Teilschritte je Lastschritt")
    k = z["n_frueher"]
    teile.append("Erfahrungswert, noch keine Rechnung dieses PCs gespeichert" if not k else
                 "nach 1 früheren Rechnung dieses PCs" if k == 1 else f"nach {k} früheren Rechnungen dieses PCs")
    return f"ca. {fmt_time(z['t'])} ({', '.join(teile)})"


def statuszeile_schaetzung(n_voxel, lastfaelle=1, kontakte=(), geraet="", pfad=None, teilschritte=1):
    """Kurztext für die Statuszeile vor dem Lösen, z. B. „Geschätzte Rechendauer ca. 40 s“ (leer bei unbekannter
    Voxelzahl). Der Aufruf aus main.py ist ein Einhängepunkt (koordination.md)."""
    if not n_voxel:
        return ""
    return f"Geschätzte Rechendauer ca. {fmt_time(zeit_schaetzen(n_voxel, lastfaelle, kontakte, geraet, pfad, teilschritte)['t'])}"
