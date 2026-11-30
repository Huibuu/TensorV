"""Sauberes Prozessende für Testskripte (TR3).

Mehrere GUI-Tests beendeten sich bisher mit `os._exit(code)` und lieferten trotz „ALLE BESTANDEN“ den Exit-Code 139
(Windows: Zugriffsverletzung 0xC0000005). Ursache (faulthandler, test_rueckgaengig): der Absturz passiert INNERHALB von
`os._exit` – Windows ruft beim Beenden (`ExitProcess`) die Abmelderoutinen (DLL_PROCESS_DETACH) der geladenen Bibliotheken
auf, und eine davon (Qt-/VTK-OpenGL oder Warp/CUDA) greift auf schon freigegebene Teile zu. `TerminateProcess` überspringt
diese Routinen; der Prozess endet sofort mit genau dem gegebenen Code.
"""
import ctypes
import os
import sys


def beenden(code=0):
    """Prozess sofort beenden, Ausgaben vorher leeren; Exit-Code = `code`."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except (OSError, ValueError):
            pass
    if os.name == "nt":
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p          # Pseudo-Handle −1: ohne Typangabe wird er auf 32 Bit gekürzt
        k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k32.TerminateProcess(k32.GetCurrentProcess(), int(code))
    os._exit(int(code))
