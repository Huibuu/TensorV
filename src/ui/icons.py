"""
Icons der Werkzeugleiste (ab v3.8.0, dokumentation/34_ui.md § 3).

Eigene, schlichte Linien-Icons im Stil von Material Symbols (24 × 24, Strichstärke 2), als SVG-Text im Code – keine
zusätzliche Abhängigkeit, keine Lizenzfrage, keine Emojis (die sehen unter Windows je nach Schrift verschieden aus).
Die Farbe wird beim Erzeugen eingesetzt („currentColor“ → Farbe des Themes), damit die Icons im hellen und im dunklen
Theme gut lesbar sind.
"""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

_HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
         'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">')

# Nur Pfade/Formen; Kopf und Fuß werden ergänzt
_SVG = {
    "new": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>'
           '<path d="M12 12v6M9 15h6"/>',
    "open": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v1"/><path d="M3 7v11a2 2 0 0 0 2 2h13l3-9H7l-3 9"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    "save": '<path d="M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8V3"/>'
            '<rect x="7" y="13" width="10" height="8"/>',
    "import": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>'
              '<path d="M16 2.5l3.5 0 0 3.5" /><path d="M19.5 2.5l-4 4"/>',
    "section": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M2 14l20-6" stroke-dasharray="2 2"/>'
               '<path d="M4 16.5l8 4.5 8-4.5v-3.5L4 13.5z" fill="currentColor" fill-opacity="0.35" stroke="none"/>',
    "section_edit": '<path d="M12 2v6M12 22v-6M2 12h6M22 12h-6"/><path d="M9.5 4.5L12 2l2.5 2.5M9.5 19.5L12 22l2.5-2.5'
                    'M4.5 9.5L2 12l2.5 2.5M19.5 9.5L22 12l-2.5 2.5"/><circle cx="12" cy="12" r="2.2"/>',
    "screenshot": '<path d="M4 8a2 2 0 0 1 2-2h2l1.5-2h5L16 6h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/>'
                  '<circle cx="12" cy="12.5" r="3.5"/>',
    "material": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/><path d="M3 17l9 5 9-5" opacity="0.6"/>',
    "swap": '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
    "geometry": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M15 9l4-4 1.5 1.5-4 4H15z" fill="currentColor"/>',
    "view": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1'
                'a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3'
                'l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1'
                'a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9'
                'a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8'
                'l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "voxelize": '<rect x="3" y="3" width="8" height="8"/><rect x="13" y="3" width="8" height="8"/>'
                '<rect x="3" y="13" width="8" height="8"/><rect x="13" y="13" width="8" height="8"/>',
    "solve": '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
    "force": '<path d="M12 3v14M7 12l5 5 5-5"/><path d="M5 21h14"/>',
    "support": '<path d="M12 4l7 10H5z"/><path d="M4 18h16M6 21l2-3M10 21l2-3M14 21l2-3M18 21l2-3"/>',
    "contact": '<rect x="3" y="4" width="18" height="6" rx="1"/><rect x="3" y="14" width="18" height="6" rx="1"/>'
               '<path d="M8 10v4M12 10v4M16 10v4" stroke-dasharray="1.5 1.5"/>',
    "gravity": '<circle cx="12" cy="9" r="6"/><path d="M6 9h12M12 3c2 2 2 10 0 12M12 3c-2 2-2 10 0 12"/>'
               '<path d="M12 17v5M9.5 19.5L12 22l2.5-2.5"/>',
    "delete": '<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 13a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-13"/>'
              '<path d="M9 7V4h6v3"/>',
    "minmax": '<path d="M5 21V4"/><path d="M5 4h11l-2 3.5 2 3.5H5" fill="currentColor" fill-opacity="0.35"/>'
              '<path d="M19 21V13"/><path d="M19 13h-7l1.5 2.5-1.5 2.5h7" fill="currentColor" fill-opacity="0.15"/>',
    "compare": '<rect x="3" y="4" width="8" height="16" rx="1"/><rect x="13" y="4" width="8" height="16" rx="1"/>',
    "snapshot": '<path d="M6 3h12v18l-6-4-6 4z"/>',
    "probe": '<circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>',
    "recent": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "animate": '<path d="M3 12c3-6 6-6 9 0s6 6 9 0"/><path d="M3 19h18" stroke-dasharray="2 2"/>',
    "path": '<circle cx="5" cy="18" r="2"/><circle cx="19" cy="6" r="2"/><path d="M6.5 16.5L17.5 7.5" stroke-dasharray="2 2"/>'
            '<path d="M3 22h18"/>',
    "ruler": '<path d="M3 17L17 3l4 4L7 21z"/><path d="M7 13l2 2M10 10l2 2M13 7l2 2"/>',
    "bbox": '<path d="M4 8l8-4 8 4v8l-8 4-8-4z" stroke-dasharray="2 1.5"/><path d="M4 8l8 4 8-4M12 12v8"/>',
    "submodel":'<rect x="3" y="3" width="18" height="18" rx="1"/><rect x="11" y="11" width="7" height="7" stroke-dasharray="2 1.5"/>'
                '<path d="M4 20l7-7"/>',
    "konvergenz": '<path d="M3 20h18M3 20V4"/><path d="M5 8c3 6 7 8 14 9" /><circle cx="6" cy="9" r="1.2"/><circle cx="11" cy="14" r="1.2"/><circle cx="17" cy="16.5" r="1.2"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 12.5l9 5 9-5"/><path d="M3 17l9 5 9-5" opacity="0.6"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5"/>',
    "kraftweg": '<path d="M3 20h18M3 20V4"/><path d="M5 18l5-9 4 5 5-10"/><path d="M17 4h2v2" />',
    "splitview": '<rect x="3" y="5" width="18" height="14" rx="1"/><path d="M12 5v14"/><path d="M5.5 15l2-3 2 2M14.5 15l2-3 2 2"/>',
    "tabelle": '<rect x="3" y="4" width="18" height="16" rx="1"/><path d="M3 9.5h18M3 14.5h18M9 4v16M15 4v16"/>',
    "parallel": '<path d="M4 8l8-4 8 4v8l-8 4-8-4z"/><path d="M4 8l8 4 8-4M12 12v8"/><path d="M12 4v8M4 8v8M20 8v8" opacity="0.5"/>',
    "explode": '<rect x="2" y="9" width="6" height="6"/><rect x="16" y="9" width="6" height="6"/><path d="M10 12h4M12 4v3M12 17v3"/>',
    "principal": '<path d="M5 19L19 5M8 8l8 8" /><path d="M16 5h3v3M5 16v3h3" />',
    "topology": '<path d="M3 5h18M3 19h18M3 5v14M21 5v14M3 19L9 5l6 14 6-14"/>',
    "theme": '<path d="M12 3a9 9 0 1 0 9 9 7 7 0 0 1-9-9z"/>',
    # ab v5 (Oberfläche aufgeräumt): Export nicht mehr wie Speichern, Bericht, Kontakte erkennen, Temperatur, Netzvorschau
    "export": '<path d="M12 3v12M7.5 7.5L12 3l4.5 4.5"/><path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/>',
    "report": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>'
              '<path d="M8 13h8M8 17h5"/>',
    "detect": '<rect x="3" y="4" width="14" height="5" rx="1"/><rect x="3" y="12" width="14" height="5" rx="1"/>'
              '<circle cx="17" cy="17" r="3"/><path d="M19.2 19.2L22 22"/>',
    "thermo": '<path d="M10 4a2 2 0 0 1 4 0v9.2a4 4 0 1 1-4 0z"/><path d="M12 9v7"/>',
    "meshview": '<path d="M3 18L9 5l5 9 3-5 4 9z"/><path d="M9 5l-3 13M9 5l5 9M14 14l-5 4M17 9l-3 5"/>',
    "grid": '<path d="M4 4h16v16H4z"/><path d="M4 9.3h16M4 14.7h16M9.3 4v16M14.7 4v16"/>',
    # ab UA5 (Modellbaum): Art des Eintrags auf einen Blick – Bauteil, Moment, Druck, Verschiebung, Ergebnis
    "part": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
    "moment": '<path d="M19 12a7 7 0 1 1-2.5-5.4"/><path d="M19 4v4h-4"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/>',
    "druck": '<path d="M4 20h16"/><path d="M6 4v9M12 4v9M18 4v9"/><path d="M3.5 10.5L6 13l2.5-2.5M9.5 10.5L12 13l2.5-2.5M15.5 10.5L18 13l2.5-2.5"/>',
    "verschiebung": '<path d="M4 12h14M13 7l5 5-5 5"/><path d="M4 5v14"/>',
    "result": '<path d="M4 20V11M9.5 20V5M15 20v-7M20.5 20V8"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.6 2.6 0 1 1 3.6 2.4c-.7.4-1.1 1-1.1 1.8"/><path d="M12 17v.2"/>',
}


def svg(name, color):
    """SVG-Text eines Icons in der gewünschten Farbe ('#rrggbb')."""
    return (_HEAD + _SVG[name] + "</svg>").replace("currentColor", color)


def icon(name, color="#e0e0e0", disabled_color=None, size=48):
    """QIcon aus dem SVG (Pixmap size × size, für HiDPI scharf); disabled_color: Farbe im gesperrten Zustand."""
    ic = QIcon()
    for mode, col in ((QIcon.Normal, color), (QIcon.Disabled, disabled_color or "#808080")):
        r = QSvgRenderer(QByteArray(svg(name, col).encode("utf-8")))
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        r.render(p, QRectF(0, 0, size, size))
        p.end()
        ic.addPixmap(pm, mode)
    return ic


_BAUM_CACHE = {}
BAUM_ICON_GROESSE = 20            # logische Pixel der Zeichnung im Modellbaum
BAUM_GRAU = "#8a8a8a"


def baum_icon(name, farbe, aus=False, einzug=0, groesse=BAUM_ICON_GROESSE):
    """Icon für einen Modellbaum-Eintrag (UA5, U52). An: in `farbe`. Aus: grau, blass und diagonal durchgestrichen. `einzug`
    schiebt die Zeichnung um so viele logische Pixel nach rechts (Unterpunkte eines Bauteils). Zwischenspeicher je Kombination."""
    schluessel = (name, farbe, bool(aus), int(einzug), int(groesse))
    ic = _BAUM_CACHE.get(schluessel)
    if ic is not None:
        return ic
    dpr = 2
    pm = QPixmap((groesse + einzug) * dpr, groesse * dpr)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if aus:
        p.setOpacity(0.7)
    QSvgRenderer(QByteArray(svg(name, BAUM_GRAU if aus else farbe).encode("utf-8"))).render(
        p, QRectF(einzug, 0, groesse, groesse))
    if aus:
        from PySide6.QtGui import QColor, QPen
        p.setOpacity(1.0)
        stift = QPen(QColor(BAUM_GRAU))
        stift.setWidthF(2.0)
        stift.setCapStyle(Qt.RoundCap)
        p.setPen(stift)
        p.drawLine(int(einzug + groesse * 0.14), int(groesse * 0.86), int(einzug + groesse * 0.86), int(groesse * 0.14))
    p.end()
    ic = QIcon(pm)
    _BAUM_CACHE[schluessel] = ic
    return ic


NAMES = tuple(_SVG)
