"""Startet ein Testskript so, dass unbehandelte Ausnahmen als FAIL-Zeile sichtbar werden (Paket TS1, Doku 57 § 3.2 T3).

Aufruf (so starten die pytest-Hülle und die Validierungssuite jedes `tests/test_*.py`):

    python tests/testhelfer.py tests/test_xyz.py

Ohne diesen Helfer landet eine Ausnahme in einem Qt-Slot oder Thread nur auf stderr, und das Skript läuft grün weiter.
Hier setzen `sys.excepthook` (auch für Qt-Slots) und `threading.excepthook` zusätzlich die Zeile
`FAIL Unbehandelte Ausnahme … | <Typ>: <Text>` auf stdout; der Traceback bleibt auf stderr. Die Auswerter
(`tests/testauswertung.py`) werten beides als Fehler. Das Skript selbst bleibt unverändert und läuft auch direkt.

Auslassungen meldet ein Skript mit `ausgelassen(name, grund)` → Zeile `SKIP <Name> | <Grund>` (zählt nicht als bestanden)."""
import os
import sys
import threading
import traceback


def ausgelassen(name, grund, pflicht=True):
    """Abschnitt ausgelassen. Normal: Zeile `SKIP <Name> | <Grund>` (zählt nicht als bestanden). Mit FEM_CCX_PFLICHT=1
    (GitHub) und `pflicht=True` ist ein fehlender Rechenkern (ccx/Gmsh) ein FAIL. Rückgabe: False bei FAIL, sonst True."""
    if pflicht and os.environ.get("FEM_CCX_PFLICHT") == "1":
        print(f"FAIL {name} | Rechenkern fehlt, aber FEM_CCX_PFLICHT=1: {grund}", flush=True)
        return False
    print(f"SKIP {name} | {grund}", flush=True)
    return True


def _meldung(art, typ, wert, tb):
    text = str(wert).replace("\n", " ")[:300]
    print(f"FAIL Unbehandelte Ausnahme ({art}) | {getattr(typ, '__name__', typ)}: {text}", flush=True)
    traceback.print_exception(typ, wert, tb, file=sys.stderr)
    sys.stderr.flush()


def installiere():
    def sys_hook(typ, wert, tb):
        if issubclass(typ, KeyboardInterrupt):
            sys.__excepthook__(typ, wert, tb)
            return
        _meldung("Hauptprozess/Qt-Slot", typ, wert, tb)

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        _meldung(f"Thread {getattr(args.thread, 'name', '?')}", args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook


def starte(pfad):
    """Skript `pfad` als `__main__` ausführen (mit installierten Haken)."""
    pfad = os.path.abspath(pfad)
    sys.path.insert(0, os.path.dirname(pfad))
    sys.argv = [pfad] + sys.argv[2:]
    installiere()
    import __main__                                      # im Namensraum von __main__ ausführen wie beim direkten Start
    g = __main__.__dict__                                # (runpy.run_path räumt am Ende auf; das ließ Qt beim Beenden abstürzen)
    g["__file__"] = pfad
    try:
        with open(pfad, encoding="utf-8") as f:
            code = compile(f.read(), pfad, "exec")
        exec(code, g)                                    # noqa: S102
    except SystemExit:
        raise
    except BaseException:                                # Ausnahme im Hauptstrang des Skripts: FAIL-Zeile, Exit-Code 1
        typ, wert, tb = sys.exc_info()
        _meldung("Skript", typ, wert, tb)
        sys.stdout.flush()
        os._exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Aufruf: python tests/testhelfer.py tests/test_xyz.py")
        sys.exit(2)
    starte(sys.argv[1])
