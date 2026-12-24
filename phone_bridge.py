"""Liga o controle pelo celular ao app: o servidor entrega os comandos aqui, na thread da interface."""
from types import SimpleNamespace


class PhoneBridge:
    """app: config, save_config(config), selections, busy(), set_busy(), queue(trabalho, retorno), status(texto),
    power (StringVar), stick_on (StringVar), ram_sticks(), active_parts, make_job, remember(), show_selection(alvo),
    paint(seleção), refresh_tray(), report(resultado), tuya_ready(), api(), loaded(valores), log e post(entrada)."""

    def __init__(self, app, control_class):
        self.app, self.sending = app, False
        self.control = control_class(SimpleNamespace(
            config=app.config, save=self.save, selections=app.selections, busy=app.busy, start=self.start,
            active_parts=app.active_parts, is_on=self.is_on, ram_sticks=app.ram_sticks, make_job=app.make_job,
            changed=self.changed, report=self.report, read_strip=self.read_strip, log=app.log, post=app.post))

    def is_on(self, part):
        if part == 'strip':
            return {'Fita: ligada': True, 'Fita: desligada': False}.get(self.app.power.get())
        if part == 'ram':
            return '1' in self.app.stick_on.get()
        return part not in (self.app.config.get('parts_off') or ())

    def start(self, job, callback):
        self.sending = True
        self.app.set_busy()
        getattr(job, 'accepted', lambda: None)()
        self.app.status('Enviando comando do celular…')

        def finished(value):
            self.sending = False
            callback(value)
        self.app.queue(job, finished)

    def changed(self, target):
        self.app.remember()
        self.app.show_selection(target)
        if target == 'all':
            self.app.paint(self.app.selections['all'])
        self.app.refresh_tray()

    def report(self, result, on):
        if 'fita' in result[0]:
            self.app.power.set('Fita: ligada' if on else 'Fita: desligada')
        if result[0]:
            self.app.report(result)
        else:
            self.app.status('Celular: ' + ' '.join(result[1]))
        self.app.refresh_tray()

    def read_strip(self):
        if not self.app.tuya_ready():
            return
        api = self.app.api()

        def read():
            try:
                return api.read_light()
            except Exception as exc:
                self.app.log('Celular: estado da fita não lido: ' + str(exc))
        self.start(read, lambda values: self.app.loaded(values) if values else None)

    def save(self):
        try:
            self.app.save_config(self.app.config)
        except OSError as exc:
            self.app.log('Celular: configuração não salva: ' + str(exc))

    def tick(self):
        try:
            self.control.tick()
        except Exception as exc:
            self.app.log('Celular: ' + str(exc))
