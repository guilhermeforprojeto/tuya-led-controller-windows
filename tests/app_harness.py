"""Roda o app inteiro (controle_led.main) sem LEDs, rede, registro ou avisos de verdade.

Um cenário é um gerador que recebe o App: cada `yield` espera uma condição (função)
ou um tempo em segundos, com a janela funcionando. Tudo que sairia do processo é
trocado por um simulador; o que escapar falha em vez de alcançar o PC.
"""
import json
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
import traceback
import unittest
from collections import OrderedDict
from contextlib import ExitStack
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import conflicts
import controle_led
import flyout
import interface
import pc_rgb
import phone
import reactive_inputs
import tuya_client
import windows_integration
import winproc
from test_pc_rgb import device

SPEED = 5       # os relógios da janela andam cinco vezes mais rápido
LIMIT = 15      # segundos que uma espera pode levar
KEPT = []       # raízes vivas até o fim: o Tcl não pode ser liberado por outra thread
TUYA = {'client_id': 'id', 'secret': 'segredo', 'device_id': 'fita', 'region': 'us',
        'tuya_profile': None}


def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)


def desktop(sticks=4, gpu=False):
    """Dispositivos do OpenRGB: placa-mãe, pentes e, se pedido, uma placa de vídeo."""
    devices = [device(0, 0, 'Placa-mãe de teste')]
    devices += [device(1 + i, 1, 'ENE DRAM', address=f'0x7{i}') for i in range(sticks)]
    if gpu:
        devices.append(device(9, 2, 'GPU de teste'))
    for item in devices:
        item.leds = [0] * 8
    return devices


class App:
    """O que o cenário enxerga: janela, configuração salva e tudo que saiu do app."""

    def __init__(self, folder, devices):
        self.path = Path(folder) / 'ControleLED' / 'config.json'
        self.devices = devices
        self.sent, self.boxes, self.errors, self.notes, self.elevated = [], [], [], [], []
        self.tuya_error = self.pc_error = None
        self.gate = None            # threading.Event que segura o envio à fita
        self.light = [{'code': 'switch_led', 'value': True}]
        self.conflicts, self.running, self.foreground = [], set(), ''
        self.startup = False
        self.root = self.v = self.panel = self.flyout = self.phone = self.listener = self.tray = None
        self.menu = {}
        self.quits = False           # o próprio cenário encerra o app
        self.finished = False
        self.escapes = []            # tentativas de usar um recurso real

    # ---- leitura
    @property
    def config(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    @property
    def log(self):
        log = self.path.with_name('eventos.log')
        return log.read_text(encoding='utf-8') if log.exists() else ''

    @property
    def status(self):
        return self.v.status.get()

    def commands(self):
        """Comandos aceitos pela fita, na ordem, como {código: valor}."""
        return [{c['code']: c['value'] for c in item['commands']} for item in self.sent]

    def device(self, name):
        return next(d for d in self.devices if name in d.name)

    def said(self, text):
        return lambda: text in self.status

    def idle(self):
        return not self.status.startswith('Enviando')

    def window(self, title):
        return next((w for w in walk(self.root) if isinstance(w, tk.Toplevel) and w.title() == title), None)

    def button(self, text, inside=None):
        for widget in walk(inside or self.root):
            if isinstance(widget, interface.PillButton) and widget.text == text:
                return widget.command
            if isinstance(widget, (ttk.Button, ttk.Checkbutton)) and str(widget.cget('text')) == text:
                return widget.invoke
        raise AssertionError(f'Botão não encontrado: {text}')

    # ---- simuladores
    def raw(self, _tuya, method, path, payload=None, token=''):
        if 'token' in path:
            return {'access_token': 't', 'expire_time': 7200}
        if self.tuya_error:
            raise self.tuya_error
        if path.endswith('functions'):
            return None
        if path.endswith('status'):
            return self.light
        if self.gate:
            self.gate.wait(LIMIT)
        self.sent.append(payload)
        return True

    openrgb = None

    def lighting(self, original, given):
        self.launcher = given.get('launcher')
        self.launched = []
        return original(client_factory=self.client, inputs=given.get('inputs'))

    def client(self, *_):
        if self.pc_error:
            raise self.pc_error
        return SimpleNamespace(devices=self.devices, disconnect=Mock(), update=Mock())

    def box(self, kind):
        def show(title=None, message=None, **_):
            self.boxes.append((kind, title, message))
            return 'ok'
        return show

    def keep(self, name, original):
        def init(target, *args, **kwargs):
            setattr(self, name, target)
            return original(target, *args, **kwargs)
        return init


class _Sources:
    """Entradas reativas sem capturar tela, áudio ou sensores."""
    def __init__(self):
        self.active = set()
        KEPT.append(self)

    def set_active(self, effects):
        self.active = set(effects)

    def samples(self):
        return {}

    def status(self, effect):
        return f'fonte {effect}' if effect else ''


def _forbidden(app, name):
    def refuse(*_, **__):
        app.escapes.append(name)  # o app trata exceções; a lista reprova o teste no fim
        raise AssertionError(f'O teste tentou usar o recurso real: {name}')
    return refuse


def run(scenario, config=None, devices=None, argv=(), prepare=None):
    """Abre o app com a configuração dada, conduz o cenário e o encerra pelo Sair."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, ExitStack() as stack:
        app = App(folder, desktop() if devices is None else devices)
        app.path.parent.mkdir()
        if config is not None:
            app.path.write_text(json.dumps(config), encoding='utf-8')
        if prepare:
            prepare(app)
        failure = []

        class Root(tk.Tk):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                KEPT.append(self)
                app.root = self
                self.geometry('+6000+6000')  # fora da tela: não atrapalha quem usa o PC
                self.report_callback_exception = lambda *e: app.errors.append(
                    ''.join(traceback.format_exception(*e)))
                super().after(50, self.drive, scenario(app), None, time.time())

            def after(self, ms, func=None, *args):
                return super().after(max(1, ms // SPEED) if isinstance(ms, int) else ms, func, *args)

            def focus_force(self):
                pass

            def destroy(self):
                for timer in self.tk.splitlist(self.tk.call('after', 'info')):
                    self.tk.call('after', 'cancel', timer)  # os relógios do app não sobrevivem à janela
                super().destroy()

            def drive(self, steps, waiting, since):
                try:
                    if waiting is not None:
                        ready = time.time() - since >= waiting if isinstance(waiting, (int, float)) else waiting()
                        if not ready:
                            if time.time() - since > LIMIT:
                                steps.throw(AssertionError(f'A espera não terminou. Estado: {app.status!r}'))
                            return super().after(15, self.drive, steps, waiting, since)
                    waiting = next(steps)
                    return super().after(1, self.drive, steps, waiting, time.time())
                except StopIteration:
                    app.finished = True
                except BaseException as exc:
                    failure.append(exc)
                try:
                    app.menu['Sair']()
                except BaseException as exc:
                    failure.append(exc)
                    self.destroy()

        class Listener:
            def __init__(self, should, off, log):
                app.listener = SimpleNamespace(should=should, off=off, log=log, running=False)

            def start(self):
                app.listener.running = True

            def stop(self):
                app.listener.running = False

        class Tray:
            def __init__(self, _name, image, title, menu):
                app.tray, self.icon, self.title = self, image, title
                self.items = {str(item.text): item for item in menu}
                self.stopped = False

            def run(self):
                pass

            def update_menu(self):
                pass

            def notify(self, message, title):
                app.notes.append((title, message))

            def stop(self):
                self.stopped = True

        build_panel, build_menu = interface.build_panel, interface.build_menu

        def panel(frame, v, pick, apply, power, effects, fix, tools):
            app.v, app.pick, app.apply, app.power, app.fix, app.tools = v, pick, apply, power, fix, tools
            app.panel = build_panel(frame, v, pick, apply, power, effects, fix, tools)
            return app.panel

        def menu(root, settings, refresh, minimize, quit_app, extras=()):
            app.menu = {'Configurações': settings, 'Atualizar': refresh, 'Sair': quit_app, **dict(extras)}
            return build_menu(root, settings, refresh, minimize, quit_app, extras)

        def elevated(kind, answer=True):
            def act(*args):
                app.elevated.append((kind, args))
                result = getattr(app, 'answer', answer)
                if isinstance(result, Exception):
                    raise result
                return result
            return act

        lighting, sleep, images = pc_rgb.PcLighting, time.sleep, OrderedDict()
        KEPT.append(images)
        replaced = [
            (os.environ, 'APPDATA', folder),
            (sys, 'argv', ['controle_led.py', *argv]),
            (threading, 'excepthook', lambda e: app.errors.append(f'{e.thread.name}: {e.exc_value!r}')),
            (tk, 'Tk', Root),
            (time, 'sleep', lambda seconds: sleep(min(seconds, 0.02))),
            (tuya_client.Tuya, 'raw', lambda tuya, *args: app.raw(tuya, *args)),
            (tuya_client.urllib.request, 'urlopen', _forbidden(app, 'internet')),
            (pc_rgb, 'PcLighting', lambda **k: app.lighting(lighting, k)),
            (pc_rgb, 'rescan_openrgb', lambda *_: None),
            (pc_rgb, 'find_openrgb', lambda *_: app.openrgb),
            (pc_rgb, 'launch_openrgb', lambda exe: app.launched.append(exe)),
            (reactive_inputs, 'ReactiveInputs', _Sources),
            (windows_integration, 'SessionListener', Listener),
            (windows_integration, 'startup_enabled', lambda: app.startup),
            (windows_integration, 'set_startup', lambda on: setattr(app, 'startup', on)),
            (conflicts, 'find_conflicts', lambda: list(app.conflicts)),
            (conflicts, 'stop_now', elevated('parar')),
            (conflicts, 'remove_programs', elevated('remover')),
            (conflicts, 'open_apps_settings', elevated('aplicativos')),
            (winproc, 'process_names', lambda: set(app.running)),
            (winproc, 'foreground_process', lambda: app.foreground),
            (winproc, 'windowed_apps', lambda: [('jogo.exe', 'Jogo de teste')]),
            (interface, '_AA_CACHE', images),  # as imagens guardadas valem só para uma janela
            (interface, 'build_panel', panel),
            (interface, 'build_menu', menu),
            (flyout, 'tray_icon_class', lambda on_click: Tray),
            (flyout.TrayFlyout, '__init__', app.keep('flyout', flyout.TrayFlyout.__init__)),
            (phone.PhoneControl, '__init__', app.keep('phone', phone.PhoneControl.__init__)),
        ]
        from tkinter import filedialog, messagebox
        replaced += [(messagebox, name, app.box(name)) for name in ('showerror', 'showinfo', 'showwarning')]
        replaced.append((filedialog, 'askopenfilename', lambda **_: getattr(app, 'chosen_file', '')))
        import win32api
        import win32event
        # Sem isto o teste disputaria a trava de "já está aberto" com o app do usuário.
        replaced += [(win32event, 'CreateMutex', lambda *_: object()), (win32api, 'GetLastError', lambda: 0)]
        for target, name, value in replaced:
            stack.enter_context(patch.dict(target, {name: value}) if target is os.environ
                                else patch.object(target, name, value))
        controle_led.main()
        if failure:
            raise failure[0]
        if app.errors:
            raise AssertionError('Erro na janela:\n' + '\n'.join(app.errors))
        if 'Falha interna' in app.log:
            raise AssertionError(app.log)
        if app.escapes:
            raise AssertionError(f'O teste tentou usar recursos reais: {app.escapes}')
        if not (app.finished or app.quits):
            raise AssertionError('O app fechou antes do fim do cenário.')
        return app


@unittest.skipUnless(os.name == 'nt', 'O app inteiro só abre no Windows')
class AppTest(unittest.TestCase):
    pass
