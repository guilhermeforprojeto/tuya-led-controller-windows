"""Aplicação ao vivo: placa-mãe e memórias (OpenRGB, no próprio PC) mudam ao selecionar;
a fita (nuvem Tuya) continua esperando o Aplicar."""
import threading


class LiveApply:
    """app: root, enabled(), target(), positions(), selections, route(alvo, seleção), make_job, remember(),
    post(função, valor, erro), status(texto) e applied()."""

    def __init__(self, app):
        self.app = app
        self.pending, self.timer, self.event = None, None, threading.Event()
        self._lock = threading.Lock()
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        while True:
            self.event.wait()
            self.event.clear()
            with self._lock:  # sem a trava, o pedido mais novo poderia sumir na troca
                job, self.pending = self.pending, None
            if job is None:
                continue
            try:
                self.app.post(self._done, job(), None)
            except Exception as exc:
                self.app.post(self._done, None, str(exc))

    def schedule(self, *_):
        if not self.app.enabled():
            return
        if self.timer:
            self.app.root.after_cancel(self.timer)
        target = self.app.target()
        positions = self.app.positions() if target == 'ram' else None
        self.timer = self.app.root.after(90, self._apply, target, positions)  # junta arrastes rápidos

    def _apply(self, target, positions):
        self.timer = None
        sel = dict(self.app.selections[target])
        parts = [p for p in self.app.route(target, sel) if p != 'strip']
        if not parts:
            if target == 'all':
                self.app.remember()
            return
        if target == 'all':
            for part in parts:
                self.app.selections[part] = dict(sel)
        # Mesmo trabalho do Aplicar: a falha de uma parte não impede as outras.
        job = self.app.make_job(parts, lambda part: sel, positions=positions)
        job.accepted()
        with self._lock:
            self.pending = job  # só o mais recente importa
        self.event.set()

    def _done(self, result, error):
        if error:
            self.app.status('LEDs do PC: ' + error)
            return
        done, errors = result
        notes = errors + [name for name in done if 'sem suporte' in name]
        if notes:
            self.app.status('Aviso: ' + ' '.join(notes))
        if self.timer is None and self.pending is None:
            self.app.applied()
