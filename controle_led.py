"""Controle pessoal de fita Tuya RGB+CCT para Windows."""
import colorsys
import hashlib
import hmac
import json
import os
import re
import sys
import queue
import threading
import time
import urllib.request
import urllib.parse
import urllib.error
from collections import deque
from pathlib import Path

from tuya_devices import (REGIONS, endpoint, light_profile, profile_key, read_status, region_of,
                          translate)

DEVICE = ''


def colour_value(hex_colour, brightness):
    rgb = tuple(int(hex_colour[i:i+2], 16) / 255 for i in (1, 3, 5))
    h, s, _ = colorsys.rgb_to_hsv(*rgb)
    return json.dumps({'h': round(h*360), 's': round(s*1000),
                       'v': max(10, min(1000, round(brightness*10)))}, separators=(',', ':'))


def make_headers(client, secret, method, path, body, token='', timestamp=None):
    t = str(timestamp if timestamp is not None else int(time.time()*1000))
    to_sign = method + '\n' + hashlib.sha256(body).hexdigest() + '\n\n' + path
    signature = hmac.new(secret.encode(), (client+token+t+to_sign).encode(), hashlib.sha256).hexdigest().upper()
    headers = {'client_id': client, 't': t, 'sign': signature,
               'sign_method': 'HMAC-SHA256', 'Content-Type': 'application/json'}
    if token:
        headers['access_token'] = token
    return headers


# Recusas que não mudam sozinhas: permissão, API não autorizada, serviço vencido.
PERMANENT = re.compile(r'Tuya (1106|1108|28841\d+):|Erro HTTP 4(?!29)\d\d')


class Offline(RuntimeError):
    """Sem acesso à Tuya: não diz nada sobre o que o controlador aceita."""


class Tuya:
    def __init__(self, config, on_profile=None):
        self.config = dict(config)
        self.on_profile = on_profile  # recebe o perfil lido do controlador, para guardar
        saved = self.config.get('tuya_profile') or {}
        self.profile = saved.get('profile') if saved.get('key') == profile_key(self.config) else None
        self.learn_after = 0
        self.token = ''
        self.expires = 0
        self.timeout = 15

    def raw(self, method, path, payload=None, token=''):
        body = b'' if payload is None else json.dumps(payload, separators=(',', ':')).encode()
        headers = make_headers(self.config['client_id'], self.config['secret'], method, path, body, token)
        req = urllib.request.Request(endpoint(self.config.get('region'))+path, data=body if payload is not None else None,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f'Erro HTTP {exc.code}. Confira a conexão e as permissões da Tuya.') from None
        except (urllib.error.URLError, TimeoutError):
            raise Offline('Não foi possível acessar a Tuya. Confira sua internet.') from None
        if not data.get('success'):
            code = str(data.get('code', '?'))
            hints = {'1004': 'Confira Access ID e Secret do projeto atual.',
                     '1010': 'Token inválido. Tente novamente.',
                     '1106': 'Confira região, APIs autorizadas e permissão de controle.',
                     '28841002': 'Confira a validade do serviço IoT Core na Tuya.'}
            raise RuntimeError(f"Tuya {code}: {data.get('msg', 'Falha na API')}. {hints.get(code, '')}")
        return data.get('result')

    def request(self, method, suffix, payload=None):
        if time.time() >= self.expires:
            auth = self.raw('GET', '/v1.0/token?grant_type=1')
            self.token = auth['access_token']
            self.expires = time.time() + max(0, int(auth.get('expire_time', 7200))-60)
        device = urllib.parse.quote(self.config['device_id'], safe='')
        try:
            return self.raw(method, f'/v1.0/iot-03/devices/{device}/{suffix}', payload, self.token)
        except RuntimeError as exc:
            if 'Tuya 1010:' in str(exc):
                self.expires = 0
            raise

    def send(self, commands):
        result = self.request('POST', 'commands', {'commands': commands})
        if result is False:
            raise RuntimeError('A Tuya não aceitou o comando.')
        return result

    def learn(self):
        """Lê uma vez os códigos e as faixas do controlador. Se não der, o app segue
        com os comandos padrão e só pergunta de novo depois de dez minutos."""
        if self.profile is not None or time.time() < self.learn_after:
            return
        self.learn_after = time.time() + 600
        try:
            self.profile = light_profile(self.request('GET', 'functions'))
        except Offline:
            self.learn_after = 0  # pergunta de novo assim que a internet voltar
            raise
        except RuntimeError as exc:
            if not PERMANENT.search(str(exc)):
                self.learn_after = 0  # instabilidade: pergunta de novo no próximo comando
            return
        if self.profile is not None and self.on_profile:
            self.on_profile(self.profile)

    def send_light(self, commands, learn=True):
        """Envia comandos do app já traduzidos para este controlador."""
        if learn:
            self.learn()
        return self.send(translate(commands, self.profile))

    def read_light(self):
        self.learn()
        return read_status(self.request('GET', 'status'), self.profile)


def command(code, value):
    return {'code': code, 'value': value}


def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    import pystray
    from windows_integration import SessionListener, startup_enabled, set_startup
    from pc_rgb import NO_RAM, OTHER, PcLighting, describe_devices, find_openrgb, launch_openrgb, part_missing
    startup_launch = '--startup' in sys.argv
    mutex = None
    if os.name == 'nt':
        import win32api, win32event, winerror
        mutex = win32event.CreateMutex(None, False, r'Local\ControleLED-Pessoal')
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            messagebox.showinfo('Controle LED', 'O aplicativo já está aberto. Procure o ícone perto do relógio.')
            return
    from PIL import ImageTk
    from icon_art import draw_icon, icon_for
    from conflicts import (find_conflicts, stop_now, remove_programs, open_apps_settings,
                           alerts as conflict_alerts, stoppable)
    from dialogs import ConflictsWindow, AutomationWindow
    from flyout import TrayFlyout, tray_icon_class
    from dialogs import PhoneWindow, StickOrderWindow
    from fx import LEDS_PER_STICK, effect_of, led_hex, reactive_effects
    from pc_rgb import stick_colours
    from reactive_inputs import ReactiveInputs
    from colour_picker import ColourPicker
    from palettes import remember as remember_colour
    from phone import PhoneControl
    from automation import due_routines, pick_profile, ProfileSwitcher
    from winproc import process_names, foreground_process, windowed_apps
    from datetime import datetime

    folder = Path(os.environ.get('APPDATA', str(Path.home()))) / 'ControleLED'
    folder.mkdir(parents=True, exist_ok=True)
    config_path = folder / 'config.json'
    config = {'client_id': '', 'secret': '', 'device_id': DEVICE, 'led_on_start': False,
              'led_off_shutdown': False, 'pc_sync': False, 'other_sync': False,
              'region': '', 'last': {}}
    try:
        config.update(json.loads(config_path.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        pass

    def tuya_ready():
        return all(config.get(k) for k in ('client_id', 'secret', 'device_id'))

    def save_config(data):
        temp = config_path.with_suffix('.tmp')
        temp.write_text(json.dumps(data, indent=2), encoding='utf-8')
        temp.replace(config_path)

    def log(message):
        try:
            with (folder / 'eventos.log').open('a', encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + message + '\n')
        except OSError:
            pass

    def shutdown_off():
        if config.get('pc_sync'):
            try:
                state['pc'].off((0, 1, OTHER) if config.get('other_sync') else (0, 1))  # local e rápido: vem antes da nuvem
                log('Desligamento: LEDs do PC apagados.')
            except Exception as exc:
                log('Desligamento: falha no OpenRGB: ' + str(exc))
        if not tuya_ready():
            return
        try:
            api = Tuya(config)
            api.timeout = 1
            # Reutiliza o token já obtido para reduzir o tempo no encerramento.
            current = state['api']
            api.token, api.expires = current.token, current.expires
            api.profile = current.profile
            api.send_light([command('switch_led', False)], learn=False)
            log('Desligamento: comando aceito pela Tuya.')
        except Exception as exc:
            log('Desligamento: falha ao enviar comando: ' + str(exc))

    listener = SessionListener(lambda: config.get('led_off_shutdown', False), shutdown_off, log)
    root = tk.Tk()
    root.title('Controle LED · PC')
    from interface import LedPaletteWindow, scrolling_text, setup_theme, build_panel, build_menu
    setup_theme(root)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill='both', expand=True)
    tasks, results = queue.Queue(), queue.Queue()
    tray_actions = deque()
    def openrgb_launcher():
        exe = find_openrgb(config.get('openrgb_path'))
        if not exe:
            raise OSError('OpenRGB.exe não encontrado')
        log('Abrindo OpenRGB: ' + exe)
        launch_openrgb(exe)

    from types import SimpleNamespace
    from effects import (EFFECTS, PER_LED_EFFECTS, REACTIVE_EFFECTS, compatible_destinations,
                         effect_destinations, memory_effect_available, route_destinations,
                         speed_percent, tuya_scene)

    # Seleção salva por aba: cor, branco ou efeito, com brilho e velocidade.
    last = config.get('last') or {}
    default = {'mode': last.get('mode', 'colour'), 'colour': last.get('colour', '#a020f0'),
               'brightness': last.get('brightness', 50), 'temperature': last.get('temperature', 500),
               'effect': 'breathing', 'speed': 50, 'white': 0, 'ram_usage': False}
    selections = {key: dict(default, **(config.get('selections') or {}).get(key, {}))
                  for key in ('all', 'strip', 'board', 'ram', 'other')}
    sources = ReactiveInputs()

    def make_api():
        key = profile_key(config)
        return Tuya(config, on_profile=lambda p: results.put(('tuya_profile', {'key': key, 'profile': p}, None)))

    state = {'api': make_api(), 'present': None, 'pc': PcLighting(launcher=openrgb_launcher, inputs=sources.samples), 'busy': False,
             'loading': False, 'detecting_ram': False}
    # Memórias: ordem dos pentes e o estado de cada um (cor/efeito ou desligado).
    state['pc'].ram.order = list(config.get('ram_order') or [])
    ready = tuya_ready() or config.get('pc_sync')
    v = SimpleNamespace(
        target=tk.StringVar(value='all'),
        mode=tk.StringVar(), colour=tk.StringVar(), brightness=tk.IntVar(),
        temperature=tk.IntVar(), effect=tk.StringVar(), speed=tk.IntVar(), white=tk.IntVar(),
        ram_usage=tk.BooleanVar(),
        effect_targets=tk.StringVar(value=','.join(effect_destinations(
            'static', config.get('effect_targets') or ('ram', 'board', 'strip')))),
        pc_sync=tk.BooleanVar(value=config.get('pc_sync', False)),
        power=tk.StringVar(value='Fita: estado não consultado'),
        warning_short=tk.StringVar(value=''),
        parts=tk.StringVar(value=''),  # partes do PC com aba própria
        source_status=tk.StringVar(value=''),
        sticks=tk.StringVar(value=config.get('ram_selected') or '1234'),
        detected_sticks=tk.IntVar(value=0),
        stick_count=tk.IntVar(value=int(config.get('ram_count') or 4)),
        stick_on=tk.StringVar(value='1111'),
        status=tk.StringVar(value='Escolha a aba, a cor ou o efeito e clique em Aplicar.' if ready
                            else 'Configure as credenciais para começar.'))
    status, power = v.status, v.power
    SEL_KEYS = ('mode', 'colour', 'brightness', 'temperature', 'effect', 'speed', 'white', 'ram_usage')

    def part_ready(part):
        if part == 'strip':
            return tuya_ready()
        return bool(config.get('pc_sync')) and (part != 'other' or bool(config.get('other_sync')))

    def seen_parts():
        # Configurações antigas não têm a lista; a ordem salva prova que há memórias.
        return config.get('seen_parts') or (['ram'] if config.get('ram_order') else [])

    def part_exists(part):
        # Até o OpenRGB responder, vale o que já foi visto neste PC (se houver registro).
        present = state['present'] or set(config.get('seen_parts') or ())
        return part == 'strip' or not part_missing(part, present, seen_parts())

    def sync_parts():
        shown = ','.join(p for p in ('board', 'ram', 'other') if part_ready(p) and part_exists(p))
        if shown != v.parts.get():
            loading, state['loading'] = state['loading'], True  # detectar não envia nada aos LEDs
            v.parts.set(shown)
            ensure_effect_targets()
            state['loading'] = loading

    def ensure_effect_targets():
        if v.target.get() != 'all' or v.mode.get() != 'effect':
            return
        effect = v.effect.get()
        if any(part_exists(part) for part in effect_destinations(effect, v.effect_targets.get())):
            return
        # Ao trocar de uma cena da fita para um efeito exclusivo do PC, já
        # deixa Memórias + Placa-mãe prontos para o primeiro caso do Geral.
        ready = [part for part in compatible_destinations(effect)
                 if part_ready(part) and part_exists(part)]
        allowed = compatible_destinations(effect)
        v.effect_targets.set(','.join(ready or allowed[:1]))

    def load_selection(*_):
        loading, state['loading'] = state['loading'], True
        sel = selections[v.target.get()]
        for key in SEL_KEYS:  # seleções antigas (rotinas, perfis) podem não ter 'white'
            value = sel.get(key, default[key])
            getattr(v, key).set(speed_percent(value) if key == 'speed' else value)
        state['loading'] = loading
        ensure_effect_targets()

    def store_selection(*_):
        if not state['loading']:
            selections[v.target.get()] = {key: getattr(v, key).get() for key in SEL_KEYS}
            ensure_effect_targets()

    load_selection()
    v.target.trace_add('write', load_selection)
    for key in SEL_KEYS:
        getattr(v, key).trace_add('write', store_selection)

    def worker():
        while True:
            item = tasks.get()
            if item is None:
                return
            func, callback = item
            try:
                results.put((callback, func(), None))
            except Exception as exc:
                results.put((callback, None, str(exc)))

    threading.Thread(target=worker, daemon=True).start()

    def submit(func, callback=None, needs_tuya=False):
        if state['busy']:
            if state.get('phone_busy'):  # o celular está enviando: o clique no PC espera a vez
                tray_actions.append(lambda: submit(func, callback, needs_tuya))
            return
        if not tuya_ready() and (needs_tuya or not config.get('pc_sync')):
            settings()
            return
        state['busy'] = True
        getattr(func, 'accepted', lambda: None)()
        status.set('Enviando comando…')
        tasks.put((func, callback))

    PARTS = {'all': ('strip', 'board', 'ram', 'other'), 'strip': ('strip',),
             'board': ('board',), 'ram': ('ram',), 'other': ('other',)}
    PC_TYPES = {'board': 0, 'other': OTHER}
    NAMES = {'strip': 'fita', 'board': 'placa-mãe', 'ram': 'memórias', 'other': 'outros dispositivos'}

    def active_parts(target):
        # No Geral, hardware que este PC nunca teve fica de fora em vez de dar erro.
        return [part for part in PARTS[target]
                if part_ready(part) and (target != 'all' or part_exists(part))]

    def route_parts(parts, sel, target):
        if target != 'all':
            return list(parts)
        return list(route_destinations(parts, sel, v.effect_targets.get()))

    def tuya_commands(sel):
        mode = sel['mode']
        if mode == 'effect' and sel['effect'] != 'static':
            return [command('switch_led', True), command('work_mode', 'scene'),
                    command('scene_data_v2', tuya_scene(sel['effect'], led_hex(sel),
                                                        sel['brightness'], sel['speed']))]
        if mode == 'white':
            return [command('switch_led', True), command('work_mode', 'white'),
                    command('bright_value_v2', max(10, sel['brightness']*10)),
                    command('temp_value_v2', sel['temperature'])]
        return [command('switch_led', True), command('work_mode', 'colour'),
                command('colour_data_v2', colour_value(led_hex(sel), sel['brightness']))]

    def stick_positions():
        return [int(c) for c in v.sticks.get() if c.isdigit()] or None

    def ram_selection(sel):
        if effect_of(sel) in PER_LED_EFFECTS:
            return dict(sel, led_colours=config.get('ram_led_colours') or {})
        return dict(sel)

    def mark_power(parts, on):
        """Lembra quais partes foram desligadas, para não acendê-las ao abrir o app."""
        before = set(config.get('parts_off') or ())
        after = before - set(parts) if on else before | set(parts)
        if after != before:
            config['parts_off'] = sorted(after)
            try:
                save_config(config)
            except OSError:
                pass

    def make_job(parts, sel_for, power_on=None, positions=None):
        """Monta o trabalho do worker. sel_for(part) devolve a seleção da parte.
        Os dados são copiados aqui, na thread da interface."""
        steps = []
        if 'strip' in parts:
            cmds = ([command('switch_led', power_on)] if power_on is not None
                    else tuya_commands(sel_for('strip')))
            steps.append(('fita', lambda c=cmds: state['api'].send_light(c)))
        for part in ('board', 'other'):
            if part not in parts:
                continue
            types = (PC_TYPES[part],)
            if power_on is False:
                steps.append((NAMES[part], lambda k=types: state['pc'].off(k)))
            else:
                sel = dict(sel_for(part))
                steps.append((NAMES[part], lambda s=sel, k=types: state['pc'].apply_selection(s, k)))
        if 'ram' in parts:
            # Na aba Memórias, só os pentes escolhidos; nas outras, todos.
            sel = ram_selection(sel_for('ram'))
            if power_on is None:
                steps.append((NAMES['ram'], lambda s=sel, p=positions:
                              state['pc'].apply_selection(s, (1,), p)))
            else:
                steps.append((NAMES['ram'], lambda on=power_on, s=sel, p=positions:
                              state['pc'].ram_power(on, p, fallback=s)))

        def job():
            done, errors = [], []
            for name, step in steps:
                try:
                    state['pc'].skipped = []
                    step()
                    skipped = state['pc'].skipped
                    done.append(name + (f" (sem suporte: {', '.join(skipped)})" if skipped else ''))
                except Exception as exc:
                    errors.append(f'{name}: {exc}')
            if errors and not done:
                raise RuntimeError('\n'.join(errors))
            return done, errors
        # Chamado por quem aceita o trabalho: um clique descartado não conta.
        job.accepted = lambda: mark_power([part for part in parts if part in PC_TYPES], power_on is not False)
        return job

    def report(result):
        done, errors = result
        text = 'Aplicado: ' + ', '.join(done) + '.'
        if errors:
            text += ' Aviso: ' + ' '.join(errors)
            log(text)
        status.set(text)
        if 'memórias' in done:
            save_ram_state()
        if any(name != 'fita' for name in done):
            check_conflicts()

    def sync_stick_on():
        states = state['pc'].ram.position_states()
        if states:
            v.stick_on.set(''.join('1' if on else '0' for on in states))

    def update_ram_detection(detected):
        if not v.pc_sync.get():
            return
        shown = min(9, detected)
        previous = v.stick_count.get()
        if shown and shown != previous:
            previous_positions = {int(pos) for pos in v.sticks.get() if pos.isdigit()}
            available = set(range(1, shown + 1))
            chosen = previous_positions & available
            if previous_positions == set(range(1, previous + 1)) or not chosen:
                chosen = available
            v.stick_count.set(shown)
            v.sticks.set(''.join(str(pos) for pos in sorted(chosen)))
        if v.detected_sticks.get() != detected:
            v.detected_sticks.set(detected)
        if detected:
            sync_stick_on()

    def update_presence(present):
        if present and 'ram' not in present and 'ram' not in seen_parts() and not state['present']:
            status.set(NO_RAM)
        state['present'] = present
        seen = set(seen_parts())
        if present and not present <= seen:
            config['seen_parts'] = sorted(seen | present)
            try:
                save_config(config)
            except OSError:
                pass
        sync_parts()

    def detect_ram():
        if v.pc_sync.get() and not state['detecting_ram']:
            state['detecting_ram'] = True

            def probe():
                try:
                    detected = len(state['pc'].ram.addresses(refresh=True, launch=False))
                    present = state['pc'].present()
                except RuntimeError:
                    detected, present = 0, None
                results.put(('ram_detection', (detected, present), None))

            threading.Thread(target=probe, daemon=True).start()
        root.after(4000, detect_ram)

    def stick_power(on_for, label):
        """on_for(posição) → True/False/None (None = não mexe)."""
        count = v.stick_count.get()
        plan = {p: on_for(p) for p in range(1, count + 1)}
        plan = {p: on for p, on in plan.items() if on is not None}
        sel = ram_selection(selections['ram'])

        def job():
            for on in (True, False):
                chosen = [p for p, value in plan.items() if value is on]
                if chosen:
                    state['pc'].ram_power(on, chosen, fallback=sel)
            return [NAMES['ram']], []

        def done(result):
            report(result)
            status.set(label)
        submit(job, done)

    def toggle_stick(position):
        current = v.stick_on.get()[position - 1:position] != '0'
        stick_power(lambda p: (not current) if p == position else None,
                    f"Pente {position} {'desligado' if current else 'ligado'}.")

    def only_selected():
        chosen = set(stick_positions() or [])
        stick_power(lambda p: None if p in chosen else False,
                    'Pentes não marcados apagados.')

    def save_ram_state():
        """Guarda o estado de cada pente para restaurar ao abrir o app."""
        sync_stick_on()
        config['selections'] = selections
        config['effect_targets'] = list(effect_destinations('static', v.effect_targets.get()))
        config['ram_sticks'] = state['pc'].ram.snapshot()
        config['ram_selected'] = v.sticks.get()
        try:
            save_config(config)
        except OSError:
            pass

    def show_error(error):
        if not state.get('error_open'):
            state['error_open'] = True
            try:
                messagebox.showerror('Controle LED', error, parent=root)
            finally:
                state['error_open'] = False

    def poll():
        try:
            while True:
                cb, value, error = results.get_nowait()
                if cb == 'startup_done':
                    state['busy'] = False
                    if error:
                        status.set('Falha ao ligar na inicialização. Use Ligar para tentar novamente.')
                        log('Inicialização: ' + error)
                    else:
                        report(value)
                    continue
                if cb == 'ram_detection':
                    state['detecting_ram'] = False
                    update_ram_detection(value[0])
                    update_presence(value[1])
                    continue
                if cb == 'tuya_profile':
                    if value['key'] == profile_key(config):
                        config['tuya_profile'] = value
                        try:
                            save_config(config)
                        except OSError:
                            pass
                    continue
                if cb == 'quit':
                    quit_app()
                    return
                if cb == 'conflicts':
                    show_conflicts(value)
                    continue
                if cb == 'fix':
                    open_conflicts()
                    continue
                if cb == 'flyout':
                    state['flyout'].toggle()
                    continue
                if cb == 'phone':
                    state['phone'].deliver(value)
                    continue
                if cb == 'phone_window':
                    open_phone()
                    continue
                if cb == 'live':
                    live_done(value, error)
                    continue
                if cb == 'removed':
                    state['fixing'] = False
                    if error:
                        set_conflict_status(error)
                        log('Remover programas: ' + error)
                    elif value:
                        log('Remoção de programas de RGB concluída; verificando de novo.')
                        set_conflict_status('Remoção concluída. Verificando de novo…')
                        reapply_pc()
                        check_conflicts()
                    else:
                        set_conflict_status('Cancelado no pedido de permissão.')
                    continue
                if cb == 'fixed':
                    state['fixing'] = False
                    if error:
                        set_conflict_status(error)
                        log('Parar programas: ' + error)
                    elif value[0]:
                        log('O Windows confirmou que os processos e serviços selecionados pararam.')
                        set_conflict_status('Processos e serviços verificados após a ação.')
                        if value[1]:
                            reapply_pc()
                    else:
                        set_conflict_status('Cancelado no pedido de permissão.')
                    check_conflicts()
                    continue
                state['busy'] = False
                if error:
                    status.set(error)
                    root.after(1, show_error, error)  # fora daqui: o aviso aberto não para a fila
                else:
                    status.set('Comando aceito.' if cb is None else 'Estado atualizado.')
                    if cb:
                        cb(value)
        except queue.Empty:
            pass
        while tray_actions and not state['busy']:
            tray_actions.popleft()()
        state['phone'].flush()
        root.after(100, poll)

    def nothing_to_control():
        status.set('Nada para controlar nesta aba. Configure a Tuya ou ative a placa-mãe e memórias.')

    def set_power(value, target=None, positions=None):
        target = target or v.target.get()
        parts = active_parts(target)
        if not parts:
            return nothing_to_control()

        def done(result):
            if 'strip' in parts:
                power.set('Fita: ligada' if value else 'Fita: desligada')
            report(result)
        # Ligar no PC restaura a seleção salva de cada parte (e de cada pente).
        if target == 'ram' and positions is None:
            positions = stick_positions()
        submit(make_job(parts, lambda part: selections[part], value, positions), done)

    def remember():
        config['selections'] = selections
        config['effect_targets'] = list(effect_destinations('static', v.effect_targets.get()))
        try:
            save_config(config)
        except OSError:
            pass

    def apply():
        target = v.target.get()
        sel = dict(selections[target])
        parts = route_parts(active_parts(target), sel, target)
        if not parts:
            if target == 'all' and sel.get('mode') == 'effect':
                status.set('Marque ao menos um destino disponível para este efeito.')
                return
            return nothing_to_control()
        if target == 'all':
            # Destinos fora da escolha conservam inclusive a seleção salva.
            destinations = parts if sel.get('mode') == 'effect' else PARTS['all']
            for part in destinations:
                selections[part] = dict(sel)
            paint_icon(sel)
        remember()

        def done(result):
            if 'strip' in parts:
                power.set('Fita: ligada')
            report(result)
        positions = stick_positions() if target == 'ram' else None
        submit(make_job(parts, lambda part: sel, positions=positions), done)

    # ---- Aplicação ao vivo: placa-mãe e memórias (OpenRGB, no próprio PC) mudam
    # ao selecionar; a fita (nuvem Tuya) continua esperando o Aplicar.
    live = {'pending': None, 'timer': None, 'event': threading.Event()}

    def live_worker():
        while True:
            live['event'].wait()
            live['event'].clear()
            job = live['pending']
            live['pending'] = None
            if job is None:
                continue
            try:
                results.put(('live', job(), None))
            except Exception as exc:
                results.put(('live', None, str(exc)))

    threading.Thread(target=live_worker, daemon=True).start()

    def schedule_live(*_):
        if state['loading'] or not config.get('pc_sync'):
            return
        if live['timer']:
            root.after_cancel(live['timer'])
        target = v.target.get()
        positions = stick_positions() if target == 'ram' else None
        live['timer'] = root.after(90, live_apply, target, positions)  # junta arrastes rápidos

    def live_apply(target, positions):
        live['timer'] = None
        sel = dict(selections[target])
        parts = [p for p in route_parts(active_parts(target), sel, target) if p != 'strip']
        if not parts:
            if target == 'all':
                remember()
            return
        if target == 'all':
            for part in parts:
                selections[part] = dict(sel)
        # Mesmo trabalho do Aplicar: a falha de uma parte não impede as outras.
        job = make_job(parts, lambda part: sel, positions=positions)  # só o mais recente importa
        job.accepted()
        live['pending'] = job
        live['event'].set()

    def live_done(result, error):
        if error:
            status.set('LEDs do PC: ' + error)
            return
        done, errors = result
        notes = errors + [name for name in done if 'sem suporte' in name]
        if notes:
            status.set('Aviso: ' + ' '.join(notes))
        if live['timer'] is None and live['pending'] is None:
            if v.target.get() == 'all':
                paint_icon(selections['all'])
            save_ram_state()

    for key in SEL_KEYS:
        getattr(v, key).trace_add('write', schedule_live)
    v.effect_targets.trace_add('write', schedule_live)

    def quick_apply(changes, target='all', positions=None):
        """Aplica ao destino escolhido na bandeja, preservando a ordem dos comandos."""
        if state['busy']:
            tray_actions.append(lambda: quick_apply(changes, target, positions))
            return
        sel = dict(selections[target], **changes)
        parts = route_parts(active_parts(target), sel, target)
        if not parts:
            if target == 'all' and sel.get('mode') == 'effect':
                status.set('Marque ao menos um destino disponível para este efeito.')
                return
            return nothing_to_control()
        destinations = (parts if target == 'all' and sel.get('mode') == 'effect'
                        else selections if target == 'all' else (target,))
        for key in destinations:
            selections[key] = dict(sel)
        selections[target] = dict(sel)
        if target == 'all' or target == v.target.get():
            load_selection()
        remember()
        if target == 'all':
            paint_icon(sel)

        def done(result):
            if 'strip' in parts:
                power.set('Fita: ligada')
            report(result)
        submit(make_job(parts, lambda part: sel, positions=positions), done)
        state['flyout'].refresh()

    # ---- Celular: o servidor entrega os comandos aqui, na thread da interface.
    def phone_is_on(part):
        if part == 'strip':
            return {'Fita: ligada': True, 'Fita: desligada': False}.get(power.get())
        if part == 'ram':
            return '1' in v.stick_on.get()
        return part not in (config.get('parts_off') or ())

    def phone_start(job, callback):
        state['busy'] = state['phone_busy'] = True
        getattr(job, 'accepted', lambda: None)()
        status.set('Enviando comando do celular…')

        def finished(value):
            state['phone_busy'] = False
            callback(value)
        tasks.put((job, finished))

    def phone_changed(target):
        remember()
        if target == 'all' or v.target.get() in ('all', target):
            loading, state['loading'] = state['loading'], True  # a tela só acompanha, sem reenviar
            load_selection()
            state['loading'] = loading
        if target == 'all':
            paint_icon(selections['all'])
        state['flyout'].refresh()

    def phone_report(result, on):
        if 'fita' in result[0]:
            power.set('Fita: ligada' if on else 'Fita: desligada')
        if result[0]:
            report(result)
        else:
            status.set('Celular: ' + ' '.join(result[1]))
        state['flyout'].refresh()

    def phone_read_strip():
        if not tuya_ready():
            return
        api = state['api']

        def read():
            try:
                return api.read_light()
            except Exception as exc:
                log('Celular: estado da fita não lido: ' + str(exc))
        phone_start(read, lambda values: loaded(values) if values else None)

    def phone_save():
        try:
            save_config(config)
        except OSError as exc:
            log('Celular: configuração não salva: ' + str(exc))

    state['phone'] = PhoneControl(SimpleNamespace(
        config=config, save=phone_save, selections=selections, busy=lambda: state['busy'], start=phone_start,
        active_parts=active_parts, is_on=phone_is_on, ram_sticks=v.detected_sticks.get, make_job=make_job,
        changed=phone_changed, report=phone_report, read_strip=phone_read_strip, log=log,
        post=lambda entry: results.put(('phone', entry, None))))
    state['phone_win'] = None

    def phone_tick():
        try:
            state['phone'].tick()
        except Exception as exc:
            log('Celular: ' + str(exc))
        root.after(500, phone_tick)

    def open_phone():
        show()
        win = state['phone_win']
        if win and win.win.winfo_exists():
            win.win.lift()
        else:
            state['phone_win'] = PhoneWindow(root, state['phone'])

    # Conflitos: outros programas que trocam as cores da placa e das memórias.
    state['conflicts'] = []
    state['alerts'] = []
    state['fixing'] = False

    state['conflict_win'] = None
    state['notified'] = set()

    def check_conflicts():
        if os.name != 'nt':
            return
        if not config.get('pc_sync'):
            # Sem placa/memórias no app, os outros programas não atrapalham.
            show_conflicts([])
            return

        def run():
            try:
                found = find_conflicts()
            except Exception as exc:
                log('Verificação de conflitos falhou: ' + str(exc))
                found = []
            results.put(('conflicts', found, None))
        threading.Thread(target=run, daemon=True).start()

    def notify(title, message):
        try:
            icon.notify(message, title)
        except Exception:
            pass

    def show_conflicts(found):
        # Aviso só para o que muda as cores; restos inativos ficam só na janela.
        serious = conflict_alerts(found)
        new = [f for f in serious if f['key'] not in state['notified']]
        if new:
            log('Possíveis conflitos de iluminação: ' + ', '.join(f['name'] for f in serious))
            notify('Possíveis conflitos de iluminação',
                   ', '.join(f['name'] for f in new) + '. Abra o Controle LED e clique em Resolver.')
        if state['alerts'] and not serious:
            log('Nenhum programa interferindo nos LEDs.')
        state['notified'] = {f['key'] for f in serious}
        state['conflicts'] = found
        state['alerts'] = serious
        if len(serious) == 1:
            v.warning_short.set(f"Possível conflito de iluminação com {serious[0]['name']}.")
        elif serious:
            v.warning_short.set(f'{len(serious)} programas podem interferir na iluminação.')
        else:
            v.warning_short.set('')
        win = state['conflict_win']
        if win and win.win.winfo_exists():
            win.refresh(found)
        if state.get('flyout'):
            state['flyout'].refresh()
        try:
            icon.title = ('⚠ Programas interferindo · ' if serious else '') + 'Controle LED · PC'
            icon.update_menu()
        except Exception:
            pass

    def set_conflict_status(text):
        status.set(text)
        win = state['conflict_win']
        if win:
            win.set_status(text)

    def open_conflicts():
        show()
        win = state['conflict_win']
        if win and win.win.winfo_exists():
            win.win.lift()
        else:
            win = state['conflict_win'] = ConflictsWindow(root, {
                'stop': stop_conflicts, 'remove': remove_selected,
                'settings': open_apps_settings, 'recheck': recheck_conflicts})
        win.refresh(state['conflicts'])
        check_conflicts()

    def stop_conflicts():
        if state['fixing']:
            return
        found = stoppable(state['conflicts'])
        if not found:
            return set_conflict_status('Nenhum processo ou serviço ativo para parar.')
        state['fixing'] = True
        set_conflict_status('Parando os programas… confirme o pedido de permissão do Windows.')

        def run():
            try:
                stopped = stop_now(found, folder)
                results.put(('fixed', (stopped, any(f['active'] for f in found)), None))
            except Exception as exc:
                results.put(('fixed', None, str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def remove_selected(commands, found):
        if state['fixing']:
            return set_conflict_status('Aguarde a ação anterior terminar.')
        state['fixing'] = True
        set_conflict_status('Removendo… confirme o pedido de permissão do Windows. '
                            'Pode levar alguns minutos.')

        def run():
            try:
                results.put(('removed', remove_programs(commands, folder, found), None))
            except Exception as exc:
                results.put(('removed', None, str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def recheck_conflicts():
        set_conflict_status('Verificando…')
        check_conflicts()

    def reapply_pc():
        parts = [p for p in active_parts('all') if p != 'strip']
        if parts:
            submit(make_job(parts, lambda part: selections[part]), report)

    def periodic_check():
        # A cada minuto: o aviso some assim que o programa é removido e volta se ele voltar.
        check_conflicts()
        root.after(60 * 1000, periodic_check)

    # Rotinas por horário e perfis por jogo/app.
    auto = {'routines': config.get('routines') or [], 'profiles': config.get('profiles') or []}
    switcher = ProfileSwitcher()
    state['last_run'] = {}
    state['pending'] = None  # ação que esperou o envio anterior terminar
    state['auto_win'] = None
    state['profile_label'] = ''

    def save_automation():
        config['routines'], config['profiles'] = auto['routines'], auto['profiles']
        try:
            save_config(config)
        except OSError:
            pass

    def send_all(sel_for, prefix):
        """Envia para tudo. False se já há um envio em andamento (tenta depois)."""
        parts = active_parts('all')
        if not parts:
            return True
        if state['busy']:
            return False

        def done(result):
            if 'strip' in parts:
                power.set('Fita: ligada')
            report(result)
            status.set(prefix + ' ' + status.get())
        submit(make_job(parts, sel_for), done)
        return True

    def run_routine(r):
        if r['action'] == 'apply':
            sel = dict(r['selection'])
            for key in selections:
                selections[key] = dict(sel)
            load_selection()
            remember()
            if switcher.active:
                # Jogo/app aberto: a cor da rotina entra quando ele fechar.
                return True
            paint_icon(sel)
            return send_all(lambda part: sel, f"Rotina {r['time']}:")
        if state['busy']:
            return False
        set_power(r['action'] == 'on', 'all')
        return True

    def automation_tick():
        try:
            if state['pending'] and state['pending']():
                state['pending'] = None
            for r in due_routines(auto['routines'], datetime.now(), state['last_run']):
                log(f"Rotina {r['time']}: {r['action']}")
                if not run_routine(r):
                    state['pending'] = lambda r=r: run_routine(r)
            if auto['profiles'] or switcher.active:
                profile = pick_profile(auto['profiles'], process_names(), foreground_process())
                decision = switcher.decide(profile)
                if decision:
                    kind, p = decision
                    if kind == 'apply':
                        sel = dict(p['selection'])
                        state['profile_label'] = p.get('label') or p['process']
                        log('Perfil ativado: ' + state['profile_label'])
                        paint_icon(sel)
                        action = lambda: send_all(lambda part: sel, f"Perfil {state['profile_label']}:")
                    else:
                        log('Perfil encerrado; voltando às cores salvas.')
                        state['profile_label'] = ''
                        paint_icon(selections['all'])
                        action = lambda: send_all(lambda part: selections[part], 'Cores restauradas.')
                    if not action():
                        state['pending'] = action
                    try:
                        icon.update_menu()
                    except Exception:
                        pass
        except Exception as exc:
            log('Automação: ' + str(exc))
        root.after(3000, automation_tick)

    def open_automation():
        show()
        win = state['auto_win']
        if win and win.win.winfo_exists():
            win.win.lift()
            return
        state['auto_win'] = AutomationWindow(root, auto, EFFECTS, lambda: dict(selections['all']),
                                             windowed_apps, save_automation)

    def open_picker(initial, on_pick, parent=None):
        def picked(colour):
            config['recent_colours'] = remember_colour(config.get('recent_colours') or [], colour)
            try:
                save_config(config)
            except OSError:
                pass
            on_pick(colour)
        ColourPicker(parent or root, initial, picked, config.get('recent_colours') or [])

    def pick():
        def chosen(colour):
            v.colour.set(colour)
            if v.mode.get() == 'white':
                v.mode.set('colour')
        open_picker(v.colour.get(), chosen)

    def loaded(values):
        if 'switch_led' in values:
            power.set('Fita: ligada' if values['switch_led'] else 'Fita: desligada')
        sel = selections['strip']
        current = values.get('work_mode')
        if current in ('white', 'colour'):
            sel['mode'] = current
        if current == 'colour':
            c = values.get('colour_data_v2')
            if c:
                sel['brightness'] = max(1, round(c['v']/10))
                rgb = colorsys.hsv_to_rgb(c['h']/360, c['s']/1000, 1)
                sel['colour'] = '#' + ''.join(f'{round(x*255):02x}' for x in rgb)
        elif current == 'white':
            sel['brightness'] = max(1, round(values.get('bright_value_v2', 500)/10))
        sel['temperature'] = values.get('temp_value_v2', sel['temperature'])
        if v.target.get() == 'strip':
            load_selection()

    def refresh():
        api = state['api']
        submit(api.read_light, loaded, needs_tuya=True)

    def settings():
        win = tk.Toplevel(root)
        win.title('Configuração Tuya')
        win.resizable(False, False)
        win.transient(root)
        win.grab_set()
        box = ttk.Frame(win, padding=18)
        box.pack()
        ttk.Label(box, text='Use as chaves e o data center do projeto vinculado à fita.', justify='left').pack(anchor='w', pady=(0, 12))
        entries = {}
        for key, label in [('client_id', 'Access ID / Client ID'), ('secret', 'Access Secret'), ('device_id', 'Device ID')]:
            ttk.Label(box, text=label).pack(anchor='w')
            var = tk.StringVar(value=config[key])
            ttk.Entry(box, textvariable=var, width=43, show='*' if key == 'secret' else '').pack(pady=(2, 9))
            entries[key] = var
        ttk.Label(box, text='Data center do projeto').pack(anchor='w')
        region_names = {name: key for key, name, _ in REGIONS}
        region = tk.StringVar(value=next(n for n, key in region_names.items() if key == region_of(config)))
        ttk.Combobox(box, textvariable=region, values=list(region_names), state='readonly').pack(
            fill='x', pady=(2, 9))
        ttk.Separator(box).pack(fill='x', pady=6)
        auto = tk.BooleanVar(value=startup_enabled())
        led_start = tk.BooleanVar(value=config.get('led_on_start', False))
        led_stop = tk.BooleanVar(value=config.get('led_off_shutdown', False))
        ttk.Checkbutton(box, text='Iniciar aplicativo com o Windows', variable=auto).pack(anchor='w')
        ttk.Checkbutton(box, text='Ligar LEDs ao iniciar com o Windows', variable=led_start).pack(anchor='w')
        ttk.Checkbutton(box, text='Desligar LEDs ao desligar/reiniciar o PC', variable=led_stop).pack(anchor='w')
        ttk.Separator(box).pack(fill='x', pady=6)
        pc_sync = tk.BooleanVar(value=v.pc_sync.get())
        ttk.Checkbutton(box, text='Sincronizar placa-mãe e memórias (OpenRGB)', variable=pc_sync).pack(anchor='w')
        other_sync = tk.BooleanVar(value=config.get('other_sync', False))
        ttk.Checkbutton(box, text='Incluir placa de vídeo, teclado, mouse e outros', variable=other_sync).pack(
            anchor='w')
        openrgb_path = tk.StringVar(value=config.get('openrgb_path') or '')
        located = find_openrgb(openrgb_path.get())
        pc_info = tk.StringVar(value='Requer o OpenRGB aberto com o servidor SDK ativo.' if located else
                               'OpenRGB não encontrado neste PC. Instale-o ou indique onde está.')

        def locate():
            chosen = filedialog.askopenfilename(parent=win, title='Localizar o OpenRGB',
                                                filetypes=[('OpenRGB', 'OpenRGB.exe'), ('Programas', '*.exe')])
            if chosen:
                openrgb_path.set(chosen)
                pc_info.set('OpenRGB: ' + chosen + '\nSalve para usar este caminho.')
        found = queue.Queue()

        def verify_pc():
            # Nova detecção no OpenRGB: encontra o que foi ligado depois de abrir.
            if verify_button.instate(['disabled']):
                return
            verify_button.state(['disabled'])
            pc_info.set('Procurando dispositivos novos… (até 10 segundos)')
            include_other = other_sync.get()

            def run():
                try:
                    found.put(describe_devices(state['pc'].scan(), include_other))
                except Exception as exc:
                    found.put(str(exc))
            threading.Thread(target=run, daemon=True).start()
            win.after(200, verify_done)

        def verify_done():
            if not win.winfo_exists():
                return
            try:
                text = found.get_nowait()
            except queue.Empty:
                win.after(200, verify_done)
                return
            pc_info.set(text)
            verify_button.state(['!disabled'])
        pc_buttons = ttk.Frame(box)
        pc_buttons.pack(fill='x', pady=(6, 0))
        verify_button = ttk.Button(pc_buttons, text='Verificar dispositivos', command=verify_pc)
        verify_button.pack(side='left', expand=True, fill='x', padx=(0, 4))
        ttk.Button(pc_buttons, text='Localizar OpenRGB…', command=locate).pack(
            side='left', expand=True, fill='x', padx=(4, 0))
        scrolling_text(box, pc_info).pack(fill='x', pady=(4, 0))
        ttk.Label(box, text='Inicia após entrar na sua conta, na bandeja.\nDesligamento requer app aberto e internet.\nFechar a janela mantém o app ativo; Sair encerra.',
                  wraplength=320).pack(anchor='w', pady=8)
        def save():
            if state['busy']:
                messagebox.showinfo('Aguarde', 'Espere o comando atual terminar.', parent=win)
                return
            new = {k: v.get().strip() for k, v in entries.items()}
            filled = [bool(v) for v in new.values()]
            if not all(filled) and (any(filled) or not pc_sync.get()):
                messagebox.showerror('Configuração', 'Preencha os três campos da Tuya.', parent=win)
                return
            new.update(led_on_start=led_start.get(), led_off_shutdown=led_stop.get(),
                       pc_sync=pc_sync.get(), other_sync=other_sync.get(),
                       region=region_names[region.get()], openrgb_path=openrgb_path.get(),
                       tuya_profile=None)  # relê o que o controlador aceita
            previous_startup = startup_enabled()
            try:
                set_startup(auto.get())
                save_config({**config, **new})
            except OSError:
                try:
                    set_startup(previous_startup)
                except OSError:
                    pass
                messagebox.showerror('Configuração', 'Não foi possível salvar. Confira as permissões do Windows.', parent=win)
                return
            other_changed = bool(config.get('other_sync')) != new['other_sync']
            config.update(new)
            state['api'] = make_api()
            win.destroy()
            if other_changed:
                other_sync_changed()
            if v.pc_sync.get() != new['pc_sync']:
                v.pc_sync.set(new['pc_sync'])
            if tuya_ready():
                refresh()
            else:
                status.set('Configuração salva. Escolha a cor e clique em Aplicar.')
        ttk.Button(box, text='Salvar e testar conexão', command=save).pack(fill='x')
        ttk.Label(box, text='As chaves ficam em um arquivo local no seu perfil.').pack(pady=(10, 0))

    def other_sync_changed():
        on = config['other_sync']
        chosen = set(v.effect_targets.get().split(',')) - {'other'} | ({'other'} if on else set())
        state['loading'] = True  # marcar a opção não troca a cor de nada
        v.effect_targets.set(','.join(effect_destinations('static', chosen)))
        if not on:
            state['pc'].other.clear()
        sync_parts()
        ensure_effect_targets()
        state['loading'] = False

    def pc_sync_changed(*_):
        config['pc_sync'] = v.pc_sync.get()
        sync_parts()
        if not config['pc_sync']:
            v.detected_sticks.set(0)
        try:
            save_config(config)
        except OSError:
            pass
        check_conflicts()
        if config['pc_sync']:
            status.set('Placa-mãe e memórias ativadas. Use as abas para escolher cada uma.')
        elif not tuya_ready():
            settings()
    v.pc_sync.trace_add('write', pc_sync_changed)

    def ram_preview(t, sel, positions):
        """Prévia dos pentes: os escolhidos com a seleção da tela, os outros como estão."""
        count = v.stick_count.get()
        ram = state['pc'].ram
        saved = ram.snapshot()
        order = ram.known or list(dict.fromkeys(ram.order + sorted(saved)))
        names = order[:count] + [f'preview-{i}' for i in range(len(order), count)]
        sticks = {}
        current = ram_selection(sel)
        unassigned = ram_selection(selections['ram'])
        for name in names:
            sticks[name] = saved.get(name) or {'sel': unassigned, 'on': True, 'group': -1}
        for p in positions:
            if 0 < p <= count:
                sticks[names[p - 1]] = {'sel': current, 'on': True, 'group': -2}
        colours = stick_colours(sticks, names, t, inputs=sources.samples(),
                               detected=v.detected_sticks.get(), led_counts=ram.led_counts)
        return [colours.get(n, [(0, 0, 0)] * LEDS_PER_STICK) for n in names]

    def board_preview(t, sel):
        return state['pc'].board.preview(sel, t)

    def edit_leds():
        selection = selections['ram']
        effect = effect_of(selection)
        if effect not in PER_LED_EFFECTS:
            return
        ram = state['pc'].ram
        addresses = list(ram.known)
        counts = ram.led_counts
        positions = stick_positions() or ()
        if (not memory_effect_available(effect, v.detected_sticks.get(), len(set(positions))) or
                len(addresses) != 4 or any(not counts.get(a) for a in addresses)):
            status.set('O editor exige 4 pentes detectados e selecionados.')
            return
        editor = state.get('led_editor')
        if editor is not None and editor.window.winfo_exists():
            editor.window.lift()
            return

        def save(colours):
            config['ram_led_colours'] = {**(config.get('ram_led_colours') or {}), **colours}
            remember()
            quick_apply({'mode': 'effect', 'effect': effect}, 'ram', [1, 2, 3, 4])

        state['led_editor'] = LedPaletteWindow(
            root, [(address, counts[address]) for address in addresses], config.get('ram_led_colours') or {},
            selection.get('colour', '#a020f0'), lambda parent, colour, callback: open_picker(colour, callback, parent), save)

    def open_stick_order():
        show()
        StickOrderWindow(root, state['pc'], on_order_saved, fallback=dict(selections['ram']))

    def on_order_saved(order):
        config['ram_order'] = list(order)
        config['ram_count'] = len(order)
        v.stick_count.set(len(order))
        state['pc'].ram.order = list(order)
        state['pc'].ram.order_known(list(order))
        sync_stick_on()
        save_ram_state()
        status.set('Ordem dos pentes salva.')

    sync_parts()
    panel = build_panel(frame, v, pick, apply, set_power, EFFECTS,
                        lambda: results.put(('fix', None, None)),
                        SimpleNamespace(preview=ram_preview, board_preview=board_preview,
                                        open_order=open_stick_order, toggle=toggle_stick,
                                        only_selected=only_selected, strip_ready=tuya_ready,
                                        edit_leds=edit_leds))
    set_header_icon = panel.set_icon

    def show():
        root.deiconify()
        root.lift()
        root.focus_force()

    def quit_app():
        listener.stop()
        state['phone'].stop()
        sources.set_active(set())
        state['pc'].close()
        icon.stop()
        tasks.put(None)
        root.destroy()

    build_menu(root, settings, refresh, root.withdraw, quit_app,
               [('Controlar pelo celular…', open_phone),
                ('Rotinas e perfis por jogo/app…', open_automation),
                ('Programas que interferem nos LEDs…', open_conflicts)])

    def live_art(sel, t=None):
        """Desenho do ícone: fixo, na cor escolhida (não acompanha o efeito,
        para não ficar piscando na barra de tarefas)."""
        return icon_for(sel)

    def paint_window_icon(sel, t=None):
        art = live_art(sel, t)
        window_icon = ImageTk.PhotoImage(draw_icon(size=64, **art))
        root.iconphoto(True, window_icon)
        set_header_icon(ImageTk.PhotoImage(draw_icon(size=44, **art)))
        state['window_icon'] = window_icon

    def paint_icon(sel, t=None, menu=True):
        paint_window_icon(sel, t)
        try:
            icon.icon = draw_icon(size=64, **live_art(sel, t))
            if menu:
                icon.update_menu()  # no Windows o menu não se refaz sozinho
        except Exception:
            pass

    def animation_tick():
        """Relógio da prévia (30 fps), no mesmo instante que as memórias.
        Os ícones ficam fixos."""
        t = time.time()
        try:
            if root.state() == 'normal':
                panel.tick(t)
        except Exception as exc:
            log('Animação: ' + str(exc))
        root.after(33, animation_tick)

    def update_sources():
        active = set()
        selected = None
        if config.get('pc_sync'):
            active = reactive_effects(state['pc'].ram.snapshot().values())
            for animator in (state['pc'].board, state['pc'].other):
                running = animator.selection()
                if running is not None and effect_of(running) in REACTIVE_EFFECTS:
                    active.add(effect_of(running))
            if root.state() == 'normal' and v.target.get() in ('all', 'ram'):
                target = v.target.get()
                selected = effect_of(selections[target])
                pc_selected = target == 'ram' or any(
                    part != 'strip' for part in effect_destinations(selected, v.effect_targets.get()))
                if selected in REACTIVE_EFFECTS and pc_selected:
                    active.add(selected)
        if config.get('pc_sync') and root.state() == 'normal' and v.target.get() in ('all', 'ram'):
            if v.ram_usage.get():
                active.add('ram_usage')
        sources.set_active(active)
        status_text = sources.status(selected) if selected in REACTIVE_EFFECTS else ''
        if 'ram_usage' in active and v.target.get() in ('all', 'ram') and v.ram_usage.get():
            status_text = ' · '.join(filter(None, (status_text, sources.status('ram_usage'))))
        if status_text != v.source_status.get():
            v.source_status.set(status_text)
        root.after(180, update_sources)

    paint_window_icon(selections['all'])

    def flyout_show(target):
        v.target.set(target)
        show()

    def flyout_pick(target, positions, effect=None):
        flyout_show(target)
        mode = {'mode': 'effect', 'effect': effect} if effect else {'mode': 'colour'}
        open_picker(selections[target].get('colour'),
                    lambda c: quick_apply(dict(mode, colour=c), target, positions))

    def flyout_edit_leds():
        flyout_show('ram')
        edit_leds()

    def flyout_power(on, target, positions):
        if state['busy']:
            tray_actions.append(lambda: set_power(on, target, positions))
        else:
            set_power(on, target, positions)

    def flyout_subtitle(target):
        pc_names = {'board': 'Placa-mãe', 'ram': 'Memórias', 'other': 'Outros dispositivos'}
        if target in pc_names:
            return pc_names[target] + ' · OpenRGB'
        profile = state['profile_label']
        return power.get() + (' · Perfil: ' + profile if target == 'all' and profile else '')

    flyout = TrayFlyout(root, SimpleNamespace(
        selection=lambda target: dict(selections[target]),
        targets=lambda: [key for key in PARTS if key == 'all' or (active_parts(key) and part_exists(key))],
        sticks=v.sticks, stick_count=v.stick_count, detected_sticks=v.detected_sticks,
        quick=quick_apply, pick_colour=flyout_pick, power=flyout_power, edit_leds=flyout_edit_leds,
        open_main=flyout_show, open_auto=open_automation, open_conflicts=open_conflicts,
        quit=quit_app, warning=v.warning_short, status=status, subtitle=flyout_subtitle,
        icon_image=lambda target, size: ImageTk.PhotoImage(draw_icon(size=size, **live_art(selections[target])))))
    state['flyout'] = flyout
    IconClass = (tray_icon_class(lambda: results.put(('flyout', None, None)))
                 if os.name == 'nt' else pystray.Icon)
    icon = IconClass('ControleLED', draw_icon(size=64, **icon_for(selections['all'])),
                        'Controle LED · PC', menu=pystray.Menu(
        pystray.MenuItem('Abrir painel', lambda *_: results.put(('flyout', None, None)), default=True),
        pystray.MenuItem('Controlar pelo celular…', lambda *_: results.put(('phone_window', None, None))),
        pystray.MenuItem('Sair', lambda *_: results.put(('quit', None, None)))))
    threading.Thread(target=icon.run, daemon=True).start()
    root.protocol('WM_DELETE_WINDOW', root.withdraw)
    try:
        listener.start()
    except RuntimeError as exc:
        status.set(str(exc))
        messagebox.showwarning('Integração Windows', str(exc), parent=root)
    root.after(100, poll)
    root.after(1500, periodic_check)
    root.after(4000, automation_tick)
    root.after(2500, flyout.prepare)
    root.after(500, animation_tick)
    root.after(500, update_sources)
    root.after(300, detect_ram)
    state['phone'].sync()
    root.after(1000, phone_tick)
    if config.get('pc_sync') and config.get('ram_sticks'):
        # Efeitos das memórias são animados pelo app: retoma o estado salvo de cada pente.
        def restore_sticks():
            ram = state['pc'].ram
            ram.restore(config['ram_sticks'])
            sync_stick_on()
        root.after(2000, restore_sticks)
    off = config.get('parts_off') or ()
    if part_ready('board') and 'board' not in off and effect_of(selections['board']) != 'static':
        # Efeitos por software não permanecem na placa quando o app é fechado; os que o
        # hardware executa sozinho são ignorados pelo animador.
        root.after(2200, lambda: state['pc'].board.restore(dict(selections['board'])))
    if part_ready('other') and 'other' not in off and effect_of(selections['other']) != 'static':
        root.after(2200, lambda: state['pc'].other.restore(dict(selections['other'])))
    if not ready:
        root.after(200, settings)
    if startup_launch and ready:
        root.withdraw()
        if config.get('led_on_start', False):
            def startup_on(job):
                last_error = None
                for attempt in range(6):
                    try:
                        done, errors = job()
                        if errors and attempt < 5:
                            raise RuntimeError(' '.join(errors))
                        return done, errors
                    except Exception as exc:
                        last_error = exc
                        if attempt < 5:
                            time.sleep(5)
                raise last_error
            def begin_startup():
                if state['busy']:
                    root.after(500, begin_startup)
                    return
                state['busy'] = True
                # Fita: só liga (mantém a cor dela). PC: restaura a seleção salva
                # de cada parte, pois a placa volta ao padrão após reiniciar.
                job = make_job(active_parts('all'), lambda part: selections[part], True)
                job.accepted()
                tasks.put((lambda: startup_on(job), 'startup_done'))
            root.after(3000, begin_startup)
    root.mainloop()


if __name__ == '__main__':
    main()
