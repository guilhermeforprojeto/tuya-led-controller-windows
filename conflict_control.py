"""Vigia os outros programas de RGB e conduz a janela que os para ou remove."""
import os
import threading


class ConflictControl:
    """Tudo aqui roda na thread da interface; as buscas e ações rodam à parte.

    app: root, folder, log, status(texto), warning (StringVar), notify(título, texto), show(),
    pc_enabled(), reapply(), changed(há_alertas), post(função, valor, erro) e as ações
    find, alerts, stoppable, stop, remove, open_settings e window, vindas de fora para
    que os testes nunca alcancem os programas de verdade."""

    def __init__(self, app):
        self.app = app
        self.found, self.serious, self.notified = [], [], set()
        self.fixing, self.window = False, None

    def _run(self, work, callback):
        def run():
            try:
                self.app.post(callback, work(), None)
            except Exception as exc:
                self.app.post(callback, None, str(exc) or type(exc).__name__)
        threading.Thread(target=run, daemon=True).start()

    # ---- verificação
    def check(self):
        if os.name != 'nt':
            return
        if not self.app.pc_enabled():
            # Sem placa/memórias no app, os outros programas não atrapalham.
            return self.show([])
        self._run(self.app.find, self._checked)

    def _checked(self, found, error):
        if error:
            self.app.log('Verificação de conflitos falhou: ' + error)
        self.show(found or [])

    def periodic(self):
        # A cada minuto: o aviso some assim que o programa é removido e volta se ele voltar.
        self.check()
        self.app.root.after(60 * 1000, self.periodic)

    def show(self, found):
        # Aviso só para o que muda as cores; restos inativos ficam só na janela.
        serious = self.app.alerts(found)
        new = [f for f in serious if f['key'] not in self.notified]
        if new:
            self.app.log('Possíveis conflitos de iluminação: ' + ', '.join(f['name'] for f in serious))
            self.app.notify('Possíveis conflitos de iluminação',
                            ', '.join(f['name'] for f in new) + '. Abra o Controle LED e clique em Resolver.')
        if self.serious and not serious:
            self.app.log('Nenhum programa interferindo nos LEDs.')
        self.found, self.serious = found, serious
        self.notified = {f['key'] for f in serious}
        if len(serious) == 1:
            self.app.warning.set(f"Possível conflito de iluminação com {serious[0]['name']}.")
        elif serious:
            self.app.warning.set(f'{len(serious)} programas podem interferir na iluminação.')
        else:
            self.app.warning.set('')
        if self.window and self.window.win.winfo_exists():
            self.window.refresh(found)
        self.app.changed(bool(serious))

    # ---- janela e ações
    def set_status(self, text):
        self.app.status(text)
        if self.window:
            self.window.set_status(text)

    def open(self):
        self.app.show()
        if self.window and self.window.win.winfo_exists():
            self.window.win.lift()
        else:
            self.window = self.app.window(self.app.root, {
                'stop': self.stop, 'remove': self.remove,
                'settings': self.app.open_settings, 'recheck': self.recheck})
        self.window.refresh(self.found)
        self.check()

    def recheck(self):
        self.set_status('Verificando…')
        self.check()

    def stop(self):
        if self.fixing:
            return
        found = self.app.stoppable(self.found)
        if not found:
            return self.set_status('Nenhum processo ou serviço ativo para parar.')
        self.fixing = True
        self.set_status('Parando os programas… confirme o pedido de permissão do Windows.')
        self._run(lambda: (self.app.stop(found, self.app.folder), any(f['active'] for f in found)), self._stopped)

    def _stopped(self, value, error):
        self.fixing = False
        if error:
            self.set_status(error)
            self.app.log('Parar programas: ' + error)
        elif value[0]:
            self.app.log('O Windows confirmou que os processos e serviços selecionados pararam.')
            self.set_status('Processos e serviços verificados após a ação.')
            if value[1]:
                self.app.reapply()
        else:
            self.set_status('Cancelado no pedido de permissão.')
        self.check()

    def remove(self, commands, found):
        if self.fixing:
            return self.set_status('Aguarde a ação anterior terminar.')
        self.fixing = True
        self.set_status('Removendo… confirme o pedido de permissão do Windows. '
                        'Pode levar alguns minutos.')
        self._run(lambda: self.app.remove(commands, self.app.folder, found), self._removed)

    def _removed(self, value, error):
        self.fixing = False
        if error:
            self.set_status(error)
            self.app.log('Remover programas: ' + error)
        elif value:
            self.app.log('Remoção de programas de RGB concluída; verificando de novo.')
            self.set_status('Remoção concluída. Verificando de novo…')
            self.app.reapply()
            self.check()
        else:
            self.set_status('Cancelado no pedido de permissão.')
