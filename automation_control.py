"""Executa as rotinas por horário e os perfis por jogo ou app."""
from datetime import datetime

from automation import ProfileSwitcher, due_routines, pick_profile


class AutomationControl:
    """Roda na thread da interface.

    app: config, save(), selections, busy(), log, send_all(sel_for, prefixo), power(ligado),
    paint(seleção), adopt(seleção), changed(), processes() e foreground()."""

    def __init__(self, app):
        self.app = app
        self.data = {'routines': app.config.get('routines') or [], 'profiles': app.config.get('profiles') or []}
        self.switcher, self.last_run = ProfileSwitcher(), {}
        self.pending = None  # ação que esperou o envio anterior terminar
        self.label = ''      # perfil em uso

    def save(self):
        self.app.config.update(self.data)
        self.app.save()

    def run_routine(self, routine):
        """False se já há um envio em andamento (tenta depois)."""
        if routine['action'] == 'apply':
            sel = dict(routine['selection'])
            self.app.adopt(sel)
            if self.switcher.active:
                # Jogo/app aberto: a cor da rotina entra quando ele fechar.
                return True
            self.app.paint(sel)
            return self.app.send_all(lambda part: sel, f"Rotina {routine['time']}:")
        if self.app.busy():
            return False
        self.app.power(routine['action'] == 'on')
        return True

    def _switch(self, decision):
        kind, profile = decision
        if kind == 'apply':
            sel = dict(profile['selection'])
            self.label = profile.get('label') or profile['process']
            self.app.log('Perfil ativado: ' + self.label)
            self.app.paint(sel)
            prefix = f'Perfil {self.label}:'

            def action():
                return self.app.send_all(lambda part: sel, prefix)
        else:
            self.app.log('Perfil encerrado; voltando às cores salvas.')
            self.label = ''
            self.app.paint(self.app.selections['all'])

            def action():
                return self.app.send_all(lambda part: self.app.selections[part], 'Cores restauradas.')
        if not action():
            self.pending = action
        self.app.changed()

    def tick(self, now=None):
        try:
            if self.pending and self.pending():
                self.pending = None
            for routine in due_routines(self.data['routines'], now or datetime.now(), self.last_run):
                self.app.log(f"Rotina {routine['time']}: {routine['action']}")
                if not self.run_routine(routine):
                    self.pending = lambda r=routine: self.run_routine(r)
            if self.data['profiles'] or self.switcher.active:
                decision = self.switcher.decide(
                    pick_profile(self.data['profiles'], self.app.processes(), self.app.foreground()))
                if decision:
                    self._switch(decision)
        except Exception as exc:
            self.app.log('Automação: ' + str(exc))
