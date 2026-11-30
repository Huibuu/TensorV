"""Verwaltung der Bedienfenster von Lager, Last, Wärme, Kontakt und Werkstoff (BF2).

Es ist immer höchstens eines dieser Fenster offen (ein neues schließt das alte, ohne zu übernehmen) – so liegen nie zwei
Fenster übereinander, und die Flächenwahl im 3D-Bild gehört eindeutig zum offenen Fenster. Das Messfenster (BF1) wird dabei
geschlossen (die Messungen bleiben im Bild)."""
from src.ui.formularfenster import FormularFenster


class BedienfensterMixin:
    def _bf_register(self):
        return self.__dict__.setdefault("_bf_fenster", {})

    def _bf_offen(self, name=None):
        """Das offene Formular-Bedienfenster `name` (None: irgendeines), sonst None."""
        for n, f in self._bf_register().items():
            if (name is None or n == name) and f.isVisible():
                return f
        return None

    def _bf_oeffnen(self, name, titel, breite=400, bearbeitet=None, **kw):
        """Neues Bedienfenster `name` anlegen (Inhalt füllt der Aufrufer) – ein schon offenes wird zuvor geschlossen. Gezeigt wird
        es erst mit `_bf_zeigen`."""
        # AN1 (N108): Schnitt und Explosion wirken sofort im Bild. Öffnet der Nutzer ein anderes Fenster (z. B. „Schnitt“,
        # während „Explosion“ offen ist), bleibt die gezeigte Einstellung stehen – vorher machte das Schließen sie rückgängig
        # (Explosion im Fenster ausgeschaltet → Klick auf „Schnitt“ → Explosion wieder an).
        reg = self._bf_register()
        for n_ in [n for n in ("schnitt", "explosion") if n != name and n in reg]:
            f_ = reg.pop(n_)
            try:
                if f_.isVisible():
                    f_.schliessen()
                f_.deleteLater()
            except RuntimeError:                                    # Fenster schon zerstört
                pass
        self._bf_schliessen_alle()
        mf = getattr(self, "mess_fenster", None)
        if mf is not None and mf.isVisible():
            mf.schliessen()
        f = FormularFenster(self, name, titel, ansicht=getattr(self, "plotter", None), breite=breite, **kw)
        f.bearbeitet = bearbeitet
        self._bf_register()[name] = f
        return f

    def _bf_zeigen(self, fenster):
        """Fenster zeigen (nicht blockierend) und den Zustand der Auswahl einmal einlesen."""
        fenster.auswahl_geaendert()
        fenster.zeigen()
        return fenster

    def _bf_schliessen_alle(self):
        """Alle offenen Formular-Bedienfenster schließen, ohne zu übernehmen (neues Projekt, Rückgängig, neues Fenster)."""
        reg = self._bf_register()
        for n in list(reg):
            f = reg.pop(n)
            try:
                f.abbrechen_und_schliessen()
            except RuntimeError:                                    # Fenster schon zerstört
                pass
            try:
                f.deleteLater()
            except RuntimeError:
                pass

    def _bf_schliessen_fuer(self, bearbeitet):
        """Fenster schließen, das gerade diese Randbedingung bzw. diesen Kontakt ändert (gelöscht)."""
        for f in list(self._bf_register().values()):
            if f.bearbeitet is not None and f.bearbeitet == bearbeitet and f.isVisible():
                f.abbrechen_und_schliessen()

    def _bedienfenster_auswahl_live(self):
        """Aus `update_selection_visuals`: offene Bedienfenster zeigen die Auswahl mit (Zahl, Vorschau-Pfeil)."""
        for f in list(self._bf_register().values()):
            if f.isVisible():
                try:
                    f.auswahl_geaendert()
                except RuntimeError:
                    pass

    def _bf_auswahl_text(self, fenster, art="Flächen"):
        """Auswahlzeile im Fenster: „Flächen: 2 gewählt“ oder die Aufforderung, im Bild anzuklicken (Knopf „leeren“)."""
        n = len(getattr(self, "selected_faces", None) or [])
        if n:
            fenster.set_auswahl(f"{art}: {n} gewählt (im 3D-Bild weiterklicken: Strg + Klick = dazu, nochmal anklicken = weg)",
                                "leeren", self.clear_selection)
        else:
            fenster.set_auswahl(f"{art}: noch keine – bitte im 3D-Bild anklicken (orange)", None, None)
        return n

    def _bf_schliessen_name(self, name):
        """Das Fenster `name` schließen (ohne zu übernehmen)."""
        f = self._bf_register().get(name)
        if f is not None and f.isVisible():
            f.abbrechen_und_schliessen()

    # ------------------------------------------------------------------ Ändern aus dem Baum (Doppelklick / Enter)
    def _baum_item_zu(self, schluessel):
        """Baumzeile (Spalte 0) mit diesem Schlüssel suchen, sonst None."""
        def suche(eltern):
            for r in range(eltern.rowCount()):
                it = eltern.child(r, 0)
                if it is None:
                    continue
                if it.data() == schluessel:
                    return it
                gefunden = suche(it)
                if gefunden is not None:
                    return gefunden
            return None
        wurzel = self.setup_model.invisibleRootItem()
        return suche(wurzel)

    def _baum_aktiviert(self, index):
        """Doppelklick oder Enter auf einer Baumzeile: Bedienfenster des Eintrags zum Ändern öffnen (Lager, Last, Wärme, Kontakt,
        Werkstoff). Bauteile behalten das Umbenennen per Doppelklick."""
        try:
            item = self.setup_model.itemFromIndex(index.siblingAtColumn(0))
        except (AttributeError, RuntimeError):
            return None
        if item is None:
            return None
        return self.bedienfenster_aendern(item.data(), item)

    def bedienfenster_aendern(self, schluessel, item=None):
        """Bedienfenster zum Ändern des Baumeintrags `schluessel` öffnen: `bc_…` (Lager, Last, Wärme), `contact_<i>`
        (Kontakt), `mat_<i>` (Werkstoff des Bauteils). Rückgabe: das Fenster, sonst None."""
        from src.fenster.modellbaum import kontakt_nummer
        k = str(schluessel or "")
        if item is None:
            item = self._baum_item_zu(schluessel)
        ci = kontakt_nummer(k)
        if ci is not None:
            return self._kontakt_aendern(ci, item)
        if k.startswith("mat_"):
            try:
                pi = int(k.split("_")[1])
            except ValueError:
                return None
            return self.on_material(pi, danach=lambda: self._show_part_properties_refresh(pi))
        if k.startswith("bc_"):
            return self._bc_aendern(k, item)
        if k.startswith("wteil_"):                    # WB1 (N70): Wärmewert eines Bauteils → „Wärme definieren“, Bauteil gewählt
            from src.fenster.modellbaum import wteil_zerlegen
            art, pi = wteil_zerlegen(k)
            if pi is None:
                return None
            return self.on_apply_waerme({"quelle": 5, "halten": 7}.get(art, 7), bauteil=pi)
        return None

    def _bc_aendern(self, key, item):
        bc = next((b for b in getattr(self, "bcs", []) if b.get("key") == key), None)
        if bc is None or item is None:
            return None
        typ = bc.get("type")
        name, titel = {"support": ("lager", "Lager ändern"), "thermal": ("waerme", "Wärme ändern")}.get(typ, ("last", "Last ändern"))
        f = self._bf_oeffnen(name, titel, breite=440, bearbeitet=key)
        n = len(bc.get("face_entries") or bc.get("faces") or [])
        f.set_auswahl(f"{n} Fläche{'n' if n != 1 else ''} (gelb im 3D-Bild) – geändert werden Art und Werte", None, None)
        f.geschlossen.connect(self._clear_bc_highlight)
        self._show_bc_properties(key, item, ziel=f.form, fenster=f)
        return self._bf_zeigen(f)

    def _kontakt_aendern(self, ci, item):
        if not (0 <= ci < len(self.contacts)):
            return None
        f = self._bf_oeffnen("kontakt", "Kontakt ändern", breite=440, bearbeitet=("kontakt", ci))
        names = self._part_names()
        c = self.contacts[ci]
        f.set_auswahl(f"{names[c['part_a']]} ↔ {names[c['part_b']]}", None, None)
        f.geschlossen.connect(self._clear_contact_highlight)
        self._show_contact_properties(ci, item, ziel=f.form, fenster=f)
        return self._bf_zeigen(f)
