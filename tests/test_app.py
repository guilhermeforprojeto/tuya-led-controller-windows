"""O app inteiro, do clique ao comando enviado, com tudo que é externo simulado."""
import json
import threading
import time
import unittest

from app_harness import TUYA, AppTest, desktop, run, walk

PC = {**TUYA, 'pc_sync': True, 'seen_parts': ['board', 'ram'], 'ram_order': ['0x70', '0x71', '0x72', '0x73']}


def colour(value, **extra):
    return {'mode': 'colour', 'colour': value, 'brightness': 100, 'temperature': 500,
            'effect': 'breathing', 'speed': 50, 'white': 0, 'ram_usage': False, **extra}


def hue(command):
    return json.loads(command['colour_data_v2'])['h']


class ApplyTests(AppTest):
    def test_everything_gets_the_general_colour(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.colour.set('#00ff00')
            app.v.brightness.set(100)
            app.button('Aplicar na fita')()
            yield app.said('Aplicado: fita')
            self.assertEqual(hue(app.commands()[-1]), 120)
            self.assertEqual(app.device('Placa').set_color.call_args.args[0], (0, 255, 0))
            self.assertEqual({key: app.config['selections'][key]['colour'] for key in ('strip', 'board', 'ram')},
                             dict.fromkeys(('strip', 'board', 'ram'), '#00ff00'))
        app = run(scenario, PC)
        self.assertFalse(app.listener.running)
        self.assertTrue(app.tray.stopped)

    def test_each_tab_keeps_its_own_selection(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.target.set('board')
            app.v.colour.set('#ff0000')
            yield lambda: app.device('Placa').set_color.called
            app.v.target.set('strip')
            app.v.mode.set('white')
            app.v.brightness.set(40)
            app.v.temperature.set(700)
            yield 0.2
            self.assertEqual(app.sent, [])  # a fita espera o Aplicar
            app.apply()
            yield app.said('Aplicado: fita')
            sent = app.commands()[-1]
            self.assertEqual((sent['work_mode'], sent['bright_value_v2'], sent['temp_value_v2']), ('white', 400, 700))
            app.v.target.set('board')
            self.assertEqual((app.v.mode.get(), app.v.colour.get()), ('colour', '#ff0000'))
        run(scenario, PC)

    def test_power_off_is_remembered_per_part(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.target.set('board')
            app.button('Desligar')()
            yield app.said('Aplicado: placa-mãe')
            self.assertEqual(app.config['parts_off'], ['board'])
            self.assertEqual(app.device('Placa').set_color.call_args.args[0], (0, 0, 0))
            app.button('Ligar')()
            yield app.idle
            self.assertEqual(app.config['parts_off'], [])
            app.v.target.set('strip')
            app.power(False)
            yield lambda: app.v.power.get() == 'Fita: desligada'
            self.assertEqual(app.commands()[-1], {'switch_led': False})
        run(scenario, PC)

    def test_one_part_failing_does_not_stop_the_others(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.tuya_error = RuntimeError('Tuya fora do ar')
            app.apply()
            yield app.said('Aviso: fita: Tuya fora do ar')
            self.assertIn('Aplicado: placa-mãe, memórias', app.status)
            self.assertEqual(app.boxes, [])
            app.v.target.set('strip')
            app.apply()
            yield lambda: app.boxes
            self.assertEqual(app.boxes, [('showerror', 'Controle LED', 'fita: Tuya fora do ar')])
            app.tuya_error = None
            app.apply()
            yield app.said('Aplicado: fita')
        run(scenario, PC)

    def test_effect_goes_only_to_the_chosen_destinations(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.effect_targets.set('strip')
            app.v.effect.set('rainbow')
            app.v.mode.set('effect')
            yield 0.2
            before = app.device('Placa').set_color.call_count
            app.apply()
            yield app.said('Aplicado: fita.')
            self.assertEqual(app.commands()[-1]['work_mode'], 'scene')
            self.assertEqual(app.device('Placa').set_color.call_count, before)
            self.assertEqual(app.config['selections']['board']['mode'], 'colour')
            self.assertEqual(app.config['effect_targets'], ['strip'])
        run(scenario, PC)

    def test_sticks_are_switched_one_by_one(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.target.set('ram')
            app.apply()
            yield app.said('Aplicado: memórias')
            app.tools.toggle(2)
            yield app.said('Pente 2 desligado.')
            self.assertEqual(app.v.stick_on.get(), '1011')
            app.v.sticks.set('1')
            yield 0.2
            app.tools.only_selected()
            yield app.said('Pentes não marcados apagados.')
            self.assertEqual(app.v.stick_on.get(), '1000')
            app.tools.toggle(2)
            yield app.said('Pente 2 ligado.')
            self.assertTrue(app.config['ram_sticks']['0x71']['on'])
        run(scenario, PC)

    def test_reads_the_strip(self):
        def scenario(app):
            app.light = [{'code': 'switch_led', 'value': True}, {'code': 'work_mode', 'value': 'colour'},
                         {'code': 'colour_data_v2', 'value': '{"h":240,"s":1000,"v":300}'}]
            app.v.target.set('strip')
            app.menu['Atualizar']()
            yield app.said('Estado atualizado.')
            self.assertEqual((app.v.colour.get(), app.v.brightness.get(), app.v.power.get()),
                             ('#0000ff', 30, 'Fita: ligada'))
            app.light = [{'code': 'switch_led', 'value': False}, {'code': 'work_mode', 'value': 'white'},
                         {'code': 'bright_value_v2', 'value': 800}, {'code': 'temp_value_v2', 'value': 100}]
            app.menu['Atualizar']()
            yield lambda: app.v.power.get() == 'Fita: desligada'
            self.assertEqual((app.v.mode.get(), app.v.brightness.get(), app.v.temperature.get()), ('white', 80, 100))
        run(scenario, TUYA)


class SettingsTests(AppTest):
    TITLE = 'Configuração Tuya'

    def fields(self, app):
        from tkinter import ttk
        from app_harness import walk
        return [w for w in walk(app.window(self.TITLE)) if type(w) is ttk.Entry]

    def test_nothing_to_control(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.flyout.ctx.quick({'brightness': 10}, 'other')
            self.assertIn('Nada para controlar nesta aba', app.status)
            app.flyout.ctx.power(True, 'other', None)
            self.assertIn('Nada para controlar nesta aba', app.status)
            app.v.effect.set('aurora')
            app.v.mode.set('effect')
            app.v.effect_targets.set('other')
            app.flyout.ctx.quick({'brightness': 10}, 'all')
            self.assertIn('Marque ao menos um destino', app.status)
        run(scenario, PC)

    def test_first_run_asks_for_the_keys_and_saves_them(self):
        def scenario(app):
            yield lambda: app.window(self.TITLE)
            window = app.window(self.TITLE)
            app.button('Salvar e testar conexão', window)()
            self.assertEqual(app.boxes[-1][2], 'Preencha os três campos da Tuya.')
            for entry, text in zip(self.fields(app), (' id ', 'segredo', 'fita')):
                entry.insert(0, text)
            app.button('Iniciar aplicativo com o Windows', window)()
            app.button('Salvar e testar conexão', window)()
            yield app.said('Estado atualizado.')
            self.assertIsNone(app.window(self.TITLE))
            self.assertEqual([app.config[k] for k in ('client_id', 'secret', 'device_id')], ['id', 'segredo', 'fita'])
            self.assertTrue(app.startup)
        run(scenario)

    def test_other_devices_can_be_included_and_removed(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            for shown in (True, False):
                app.menu['Configurações']()
                window = app.window(self.TITLE)
                app.button('Incluir placa de vídeo, teclado, mouse e outros', window)()
                app.button('Salvar e testar conexão', window)()
                yield lambda: app.config['other_sync'] is shown
                yield lambda: ('other' in app.v.parts.get().split(',')) is shown
                self.assertEqual('other' in app.v.effect_targets.get(), shown)
                yield app.said('Estado atualizado.')
            app.device('GPU').set_color.assert_not_called()  # marcar a opção não muda cor
        run(scenario, PC, desktop(gpu=True))

    def test_verify_and_locate_openrgb(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.menu['Configurações']()
            window = app.window(self.TITLE)
            texts = lambda: ' '.join(self.info(window))
            app.button('Verificar dispositivos', window)()
            yield lambda: 'Placa-mãe de teste' in texts()
            app.chosen_file = r'D:\Apps\OpenRGB.exe'
            app.button('Localizar OpenRGB…', window)()
            app.button('Salvar e testar conexão', window)()
            yield lambda: app.config.get('openrgb_path') == r'D:\Apps\OpenRGB.exe'
        run(scenario, PC)

    @staticmethod
    def info(window):
        import tkinter as tk
        from app_harness import walk
        for widget in walk(window):
            if isinstance(widget, tk.Text):
                yield widget.get('1.0', 'end')
            elif 'text' in widget.keys():
                yield str(widget.cget('text'))

    def test_turning_the_pc_off_hides_its_tabs(self):
        def scenario(app):
            yield lambda: app.v.parts.get() == 'board,ram'
            app.v.pc_sync.set(False)
            yield lambda: app.v.parts.get() == ''
            self.assertFalse(app.config['pc_sync'])
            app.v.target.set('board')  # aba escondida: volta para o Geral
            self.assertEqual(app.v.target.get(), 'all')
            app.v.pc_sync.set(True)
            self.assertIn('Placa-mãe e memórias ativadas', app.status)
            yield lambda: app.v.parts.get() == 'board,ram'
        run(scenario, PC)


class TrayTests(AppTest):
    def test_quick_actions_wait_for_the_command_in_progress(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.gate = threading.Event()
            ctx = app.flyout.ctx
            ctx.quick({'mode': 'colour', 'colour': '#ff0000'}, 'strip')
            ctx.quick({'mode': 'colour', 'colour': '#0000ff'}, 'strip')
            ctx.power(False, 'strip', None)
            yield 0.2
            app.gate.set()
            yield lambda: len(app.sent) == 3
            red, blue, off = app.commands()
            self.assertEqual((hue(red), hue(blue), off), (0, 240, {'switch_led': False}))
            yield lambda: ctx.subtitle('strip') == 'Fita: desligada'
            self.assertEqual(ctx.targets(), ['all', 'strip', 'board', 'ram'])
        run(scenario, PC)

    def test_menu_items(self):
        def scenario(app):
            app.tray.items['Controlar pelo celular…'](None)
            yield lambda: app.window('Controlar pelo celular')
            app.tray.items['Abrir painel'](None)
            yield lambda: app.flyout.visible
            app.flyout.hide()
            app.menu['Rotinas e perfis por jogo/app…']()
            yield lambda: app.window('Rotinas e perfis')
            app.quits = True
            app.tray.items['Sair'](None)
            yield lambda: app.tray.stopped
        run(scenario, TUYA)


class PhoneTests(AppTest):
    def command(self, app, seq, part, change=None, on=None):
        app.phone.app.post({'part': part, 'change': change or {}, 'on': on, 'seq': seq,
                            'key': app.phone.server.token})

    def test_phone_and_pc_take_turns(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4 and app.phone.server
            app.gate = threading.Event()
            self.command(app, 1, 'strip', {'mode': 'colour', 'colour': '#ff0000'})
            yield app.said('Enviando comando do celular…')
            app.v.target.set('strip')
            app.v.colour.set('#0000ff')
            app.apply()  # clique no PC durante o envio do celular: espera, não some
            yield 0.1
            app.gate.set()
            yield lambda: len(app.sent) == 2
            self.assertEqual([hue(c) for c in app.commands()], [0, 240])
            yield lambda: app.phone.done == 1
            app.tuya_error = RuntimeError('Tuya fora do ar')
            self.command(app, 2, 'strip', {'colour': '#123456'})
            yield lambda: app.phone.done == 2
            self.assertEqual((app.phone.error, app.boxes), ('fita: Tuya fora do ar', []))
            app.tuya_error = None
            self.command(app, 3, 'all', on=False)
            yield lambda: app.phone.done == 3
            self.assertEqual([p['on'] for p in app.phone.snapshot()['parts']], [False] * 3)
        run(scenario, {**PC, 'phone_on': True, 'phone_host': '127.0.0.1'})

    def test_first_visit_reads_the_strip(self):
        def scenario(app):
            yield lambda: app.phone.server
            app.light = [{'code': 'switch_led', 'value': False}]
            app.phone.server.seen()
            yield lambda: app.v.power.get() == 'Fita: desligada'
        run(scenario, {**TUYA, 'phone_on': True, 'phone_host': '127.0.0.1'})


class ConfigTests(AppTest):
    def test_damaged_file_is_kept_and_the_app_opens(self):
        for damaged in ('{"client_id": "id", "secr', '["lista"]', '\0\0\0'):
            with self.subTest(damaged):
                def prepare(app, text=damaged):
                    app.path.write_text(text, encoding='utf-8')

                def scenario(app, text=damaged):
                    yield lambda: app.window('Configuração Tuya')
                    copy = app.path.with_name('config-danificada.json')
                    self.assertEqual(copy.read_text(encoding='utf-8'), text)
                    self.assertIn('Configuração ilegível', app.log)
                run(scenario, prepare=prepare)

    def test_disk_full_does_not_stop_the_app(self):
        def scenario(app):
            from unittest.mock import patch
            yield 0.1
            with patch('pathlib.Path.write_text', side_effect=OSError('disco cheio')):
                app.apply()
                yield app.said('Aplicado: fita')
            self.assertEqual(len(app.sent), 1)
        run(scenario, TUYA)


class SourceTests(AppTest):
    def test_reactive_source_runs_only_while_needed(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.target.set('ram')
            app.v.effect.set('audio')
            app.v.mode.set('effect')
            yield lambda: app.v.source_status.get() == 'fonte audio'
            app.v.mode.set('colour')
            app.v.ram_usage.set(True)
            yield lambda: app.v.source_status.get() == 'fonte ram_usage'
            app.v.ram_usage.set(False)
            yield lambda: app.v.source_status.get() == ''
        run(scenario, PC)

    def test_opens_openrgb_where_the_user_said(self):
        def scenario(app):
            yield 0.1
            with self.assertRaisesRegex(OSError, 'não encontrado'):
                app.launcher()
            app.openrgb = r'D:\OpenRGB.exe'
            app.launcher()
            self.assertEqual(app.launched, [r'D:\OpenRGB.exe'])
        run(scenario, PC)


class QueueTests(AppTest):
    def test_a_broken_answer_does_not_stop_the_app(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.phone.deliver = lambda entry: entry['falta']
            app.phone.app.post({})
            yield lambda: 'Falha interna' in app.log
            app.path.with_name('eventos.log').unlink()
            app.apply()
            yield app.said('Aplicado: fita')
        run(scenario, PC)


class StartupTests(AppTest):
    def test_windows_startup_turns_everything_on(self):
        calls = []

        def prepare(app):
            app.tuya_error = RuntimeError('sem rede ainda')

        def scenario(app):
            self.assertEqual(app.root.state(), 'withdrawn')
            yield lambda: app.device('Placa').set_color.called
            app.tuya_error = None
            yield app.said('Aplicado: fita')
            calls.append(app.commands()[-1])
        run(scenario, {**PC, 'led_on_start': True}, argv=['--startup'], prepare=prepare)
        self.assertEqual(calls, [{'switch_led': True}])

    def test_effects_come_back_except_where_switched_off(self):
        effect = colour('#ff0000', mode='effect', effect='aurora')
        saved = {**PC, 'selections': {'board': effect, 'other': effect}, 'other_sync': True, 'parts_off': ['other'],
                 'seen_parts': ['board', 'ram', 'other'],
                 'ram_sticks': {f'0x7{i}': {'sel': colour('#00ff00'), 'on': i != 2, 'group': 0} for i in range(4)}}

        def scenario(app):
            yield lambda: app.device('Placa').set_colors.called
            yield lambda: app.v.stick_on.get() == '1101'
            yield 0.3
            app.device('GPU').set_colors.assert_not_called()
        run(scenario, saved, desktop(gpu=True))

    def test_shutdown_turns_the_leds_off(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            self.assertTrue(app.listener.should())
            app.listener.off()
            self.assertEqual(app.commands()[-1], {'switch_led': False})
            self.assertEqual(app.device('Placa').set_color.call_args.args[0], (0, 0, 0))
            app.tuya_error = app.pc_error = RuntimeError('caiu')
            app.listener.off()
            self.assertIn('Desligamento: falha ao enviar comando: caiu', app.log)
        run(scenario, {**PC, 'led_off_shutdown': True})

    def test_second_copy_only_warns(self):
        from unittest.mock import patch
        import win32api
        import winerror
        import controle_led
        with patch('config_store.load', side_effect=AssertionError('leu a configuração real')), \
                patch('win32event.CreateMutex'), patch.object(win32api, 'GetLastError',
                                                           return_value=winerror.ERROR_ALREADY_EXISTS), \
                patch('tkinter.messagebox.showinfo') as shown, patch('tkinter.Tk') as root:
            controle_led.main()
        shown.assert_called_once()
        root.assert_not_called()


ASUS = {'key': 'asus', 'name': 'Armoury Crate', 'running': ['lightingservice.exe'], 'services': [('LightingService', True)],
        'installed': [('AURA DRAM', 'msiexec /x{1}')], 'store': ['Asus.ArmouryCrate_1'], 'active': True,
        'severity': 'active', 'steps': ['Passo'], 'help_url': 'https://example.com', 'process_ids': [(10, 'lightingservice.exe')]}


class ConflictTests(AppTest):
    TITLE = 'Programas que interferem nos LEDs'

    def test_warns_once_and_stops_the_program(self):
        def prepare(app):
            app.conflicts = [ASUS]

        def scenario(app):
            yield lambda: app.v.warning_short.get()
            self.assertIn('Armoury Crate', app.v.warning_short.get())
            app.fix()
            yield lambda: app.window(self.TITLE)
            window = app.window(self.TITLE)
            app.button('Parar como administrador', window)()
            app.conflicts = []
            yield lambda: app.v.warning_short.get() == ''
            self.assertEqual([kind for kind, _ in app.elevated], ['parar'])
            self.assertEqual(len(app.notes), 1)
            yield lambda: app.device('Placa').set_color.called  # as cores do PC voltam
            app.button('Parar como administrador', window)()
            self.assertIn('Nenhum processo', app.status)
            self.assertNotIn('⚠', app.tray.title)
        run(scenario, PC, prepare=prepare)

    def test_removal_refused_failed_and_done(self):
        def prepare(app):
            app.conflicts = [ASUS]

        def scenario(app):
            yield lambda: app.v.warning_short.get()
            app.menu['Programas que interferem nos LEDs…']()
            window = app.window(self.TITLE)
            app.answer = False
            app.button('Remover todos', window)()
            yield app.said('Cancelado no pedido de permissão.')
            app.answer = RuntimeError('código 5')
            app.button('Desinstalar', window)()
            yield app.said('código 5')
            app.answer = True
            app.conflicts = []
            app.button('Remover todos', window)()
            yield lambda: app.v.warning_short.get() == ''
            self.assertEqual(app.elevated[0][1][0], ['msiexec /x{1}'])
            self.assertEqual(len(app.elevated), 3)
        run(scenario, PC, prepare=prepare)

    def test_not_checked_without_the_pc_leds(self):
        def prepare(app):
            app.conflicts = [ASUS]

        def scenario(app):
            yield 0.6
            self.assertEqual((app.v.warning_short.get(), app.notes), ('', []))
        run(scenario, TUYA, prepare=prepare)


class AutomationTests(AppTest):
    def test_game_profile_applies_and_restores(self):
        profile = {'id': 'p', 'enabled': True, 'process': 'jogo.exe', 'label': 'Jogo', 'when': 'open',
                   'selection': colour('#ff0000')}
        saved = {**TUYA, 'profiles': [profile], 'selections': {'strip': colour('#00ff00')}}

        def scenario(app):
            app.running = {'jogo.exe'}
            yield app.said('Perfil Jogo: Aplicado: fita.')
            self.assertEqual(hue(app.commands()[-1]), 0)
            self.assertIn('Perfil: Jogo', app.flyout.ctx.subtitle('all'))
            app.running = set()
            yield app.said('Cores restauradas.')
            self.assertEqual(hue(app.commands()[-1]), 120)
            self.assertEqual(app.config['selections']['strip']['colour'], '#00ff00')
        run(scenario, saved)

    def routine(self, action):
        now = time.strftime('%H:%M')
        later = time.strftime('%H:%M', time.localtime(time.time() + 60))  # se o minuto virar no meio
        return [{'id': f'{action}{i}', 'enabled': True, 'time': when, 'days': list(range(7)), 'action': action,
                 'selection': colour('#0000ff')} for i, when in enumerate((now, later))]

    def test_routine_applies_a_colour(self):
        def scenario(app):
            yield app.said('Rotina ')
            self.assertEqual(hue(app.commands()[-1]), 240)
            self.assertEqual(app.config['selections']['strip']['colour'], '#0000ff')
        run(scenario, {**TUYA, 'routines': self.routine('apply')})

    def test_routine_waits_for_its_turn_and_switches_off(self):
        def scenario(app):
            app.gate = threading.Event()
            app.v.target.set('strip')
            app.apply()
            yield lambda: ': off' in app.log
            self.assertEqual(app.sent, [])
            app.gate.set()
            yield lambda: app.commands()[-1:] == [{'switch_led': False}]
        run(scenario, {**TUYA, 'routines': self.routine('off')})


class MemoryTests(AppTest):
    def test_order_saved_by_the_calibration(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.tools.open_order()
            window = app.window('Calibrar pentes')
            yield lambda: self.has(app, 'Começar calibração', window)
            app.button('Começar calibração', window)()
            for number in ('2', '1', '3'):  # o último encaixe é deduzido
                app.button(number, window)()
            app.button('Salvar ordem', window)()
            yield app.said('Ordem dos pentes salva.')
            self.assertEqual(app.config['ram_order'], ['0x71', '0x70', '0x72', '0x73'])
        run(scenario, PC)

    @staticmethod
    def has(app, text, window):
        try:
            return bool(app.button(text, window))
        except AssertionError:
            return False

    def test_led_editor_saves_and_applies(self):
        def scenario(app):
            yield lambda: app.v.detected_sticks.get() == 4
            app.v.target.set('ram')
            app.v.effect.set('led_static')
            app.v.mode.set('effect')
            yield 0.2
            app.v.sticks.set('12')
            app.tools.edit_leds()
            self.assertIn('exige 4 pentes', app.status)
            app.v.sticks.set('1234')
            app.tools.edit_leds()
            yield lambda: self.editor(app)
            window = self.editor(app)
            app.button('1', window)()
            picker = app.window('Escolher cor') or next(w for w in window.winfo_children()
                                                        if w.winfo_class() == 'Toplevel')
            entry = next(w for w in walk(picker) if w.winfo_class() == 'Entry')
            entry.delete(0, 'end')
            entry.insert(0, '#010203')
            app.button('Usar esta cor', picker)()
            app.button('Salvar e aplicar', window)()
            yield app.said('Aplicado: memórias')
            self.assertEqual(app.config['ram_led_colours']['0x70'][0], '#010203')
            self.assertEqual(app.config['recent_colours'][0], '#010203')
        run(scenario, PC)

    @staticmethod
    def editor(app):
        import tkinter as tk
        from app_harness import walk
        return next((w for w in walk(app.root) if isinstance(w, tk.Toplevel) and 'LED' in w.title()), None)


if __name__ == '__main__':
    unittest.main()
