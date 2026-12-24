"""Pentes de memória: detecção, liga/desliga individual, ordem, prévia e cores por LED."""
import threading

import jobs
from effects import PER_LED_EFFECTS, effect_destinations, memory_effect_available
from fx import LEDS_PER_STICK, effect_of
from pc_rgb import stick_colours


class MemoryControl:
    """Roda na thread da interface; só a busca dos pentes roda à parte.

    app: root, pc (PcLighting), v (variáveis da tela), config, store(), selections, samples(), show(),
    submit(trabalho, retorno), report(resultado), presence(partes), post(função, valor, erro), remember(),
    quick(mudanças, alvo, pentes), pick_colour(janela, cor, retorno), order_window e led_window."""

    def __init__(self, app):
        self.app, self.ram, self.v = app, app.pc.ram, app.v
        self.detecting, self.editor = False, None

    def positions(self):
        return [int(c) for c in self.v.sticks.get() if c.isdigit()] or None

    def led_colours(self):
        return self.app.config.get('ram_led_colours') or {}

    def selection(self, sel=None):
        return jobs.ram_selection(self.app.selections['ram'] if sel is None else sel, self.led_colours())

    # ---- detecção
    def sync_on(self):
        states = self.ram.position_states()
        if states:
            self.v.stick_on.set(''.join('1' if on else '0' for on in states))

    def update_count(self, detected):
        v = self.v
        if not v.pc_sync.get():
            return
        shown = min(9, detected)
        previous = v.stick_count.get()
        if shown and shown != previous:
            before = {int(pos) for pos in v.sticks.get() if pos.isdigit()}
            available = set(range(1, shown + 1))
            chosen = before & available
            if before == set(range(1, previous + 1)) or not chosen:
                chosen = available
            v.stick_count.set(shown)
            v.sticks.set(''.join(str(pos) for pos in sorted(chosen)))
        if v.detected_sticks.get() != detected:
            v.detected_sticks.set(detected)
        if detected:
            self.sync_on()

    def detect(self):
        if self.v.pc_sync.get() and not self.detecting:
            self.detecting = True

            def probe():
                try:
                    found = len(self.ram.addresses(refresh=True, launch=False)), self.app.pc.present()
                except Exception:  # qualquer falha: tenta de novo na próxima volta
                    found = 0, None
                self.app.post(self._detected, found, None)

            threading.Thread(target=probe, daemon=True).start()
        self.app.root.after(4000, self.detect)

    def _detected(self, found, _error):
        self.detecting = False
        self.update_count(found[0])
        self.app.presence(found[1])

    # ---- liga e desliga
    def _power(self, on_for, label):
        """on_for(posição) → True/False/None (None = não mexe)."""
        plan = {p: on_for(p) for p in range(1, self.v.stick_count.get() + 1)}
        sel = self.selection()

        def job():
            for on in (True, False):
                chosen = [p for p, value in plan.items() if value is on]
                if chosen:
                    self.app.pc.ram_power(on, chosen, fallback=sel)
            return [jobs.NAMES['ram']], []

        def done(result):
            self.app.report(result)
            self.v.status.set(label)
        self.app.submit(job, done)

    def toggle(self, position):
        current = self.v.stick_on.get()[position - 1:position] != '0'
        self._power(lambda p: (not current) if p == position else None,
                    f"Pente {position} {'desligado' if current else 'ligado'}.")

    def only_selected(self):
        chosen = set(self.positions() or [])
        self._power(lambda p: None if p in chosen else False, 'Pentes não marcados apagados.')

    # ---- estado guardado
    def save(self):
        """Guarda o estado de cada pente para restaurar ao abrir o app."""
        self.sync_on()
        self.app.config.update(
            selections=self.app.selections, ram_sticks=self.ram.snapshot(), ram_selected=self.v.sticks.get(),
            effect_targets=list(effect_destinations('static', self.v.effect_targets.get())))
        self.app.store()

    def restore(self):
        self.ram.restore(self.app.config['ram_sticks'])
        self.sync_on()

    # ---- prévia
    def preview(self, t, sel, positions):
        """Prévia dos pentes: os escolhidos com a seleção da tela, os outros como estão."""
        count, ram = self.v.stick_count.get(), self.ram
        saved = ram.snapshot()
        order = ram.known or list(dict.fromkeys(ram.order + sorted(saved)))
        names = order[:count] + [f'preview-{i}' for i in range(len(order), count)]
        current, unassigned = self.selection(sel), self.selection()
        sticks = {name: saved.get(name) or {'sel': unassigned, 'on': True, 'group': -1} for name in names}
        for p in positions:
            if 0 < p <= count:
                sticks[names[p - 1]] = {'sel': current, 'on': True, 'group': -2}
        colours = stick_colours(sticks, names, t, inputs=self.app.samples(),
                                detected=self.v.detected_sticks.get(), led_counts=ram.led_counts)
        return [colours.get(n, [(0, 0, 0)] * LEDS_PER_STICK) for n in names]

    # ---- janelas
    def edit_leds(self):
        selection = self.app.selections['ram']
        effect = effect_of(selection)
        if effect not in PER_LED_EFFECTS:
            return
        addresses, counts = list(self.ram.known), self.ram.led_counts
        positions = self.positions() or ()
        if (not memory_effect_available(effect, self.v.detected_sticks.get(), len(set(positions))) or
                len(addresses) != 4 or any(not counts.get(a) for a in addresses)):
            self.v.status.set('O editor exige 4 pentes detectados e selecionados.')
            return
        if self.editor is not None and self.editor.window.winfo_exists():
            self.editor.window.lift()
            return

        def save(colours):
            self.app.config['ram_led_colours'] = {**self.led_colours(), **colours}
            self.app.remember()
            self.app.quick({'mode': 'effect', 'effect': effect}, 'ram', [1, 2, 3, 4])

        self.editor = self.app.led_window(
            self.app.root, [(address, counts[address]) for address in addresses], self.led_colours(),
            selection.get('colour', '#a020f0'), self.app.pick_colour, save)

    def open_order(self):
        self.app.show()
        self.app.order_window(self.app.root, self.app.pc, self.save_order,
                              fallback=dict(self.app.selections['ram']))

    def save_order(self, order):
        self.app.config.update(ram_order=list(order), ram_count=len(order))
        self.v.stick_count.set(len(order))
        self.ram.order = list(order)
        self.ram.order_known(list(order))
        self.save()
        self.v.status.set('Ordem dos pentes salva.')
