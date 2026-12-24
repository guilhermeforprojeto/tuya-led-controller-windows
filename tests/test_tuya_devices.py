import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controle_led import Tuya, colour_value, command
from tuya_devices import REGIONS, endpoint, light_profile, profile_key, read_status, translate


def functions(**codes):
    """Resposta de /functions: `values` vem como texto JSON."""
    return {'category': 'dj', 'functions': [
        {'code': code, 'type': kind, 'values': json.dumps(values)}
        for code, (kind, values) in codes.items()]}


MODES = ('Enum', {'range': ['white', 'colour', 'scene', 'music']})
V2 = functions(switch_led=('Boolean', {}), work_mode=MODES,
               bright_value_v2=('Integer', {'min': 10, 'max': 1000}),
               temp_value_v2=('Integer', {'min': 0, 'max': 1000}),
               colour_data_v2=('Json', {'h': {'min': 0, 'max': 360}, 's': {'min': 0, 'max': 1000},
                                        'v': {'min': 0, 'max': 1000}}),
               scene_data_v2=('Json', {}))
V1 = functions(switch_led=('Boolean', {}), work_mode=MODES,
               bright_value=('Integer', {'min': 25, 'max': 255}),
               temp_value=('Integer', {'min': 0, 'max': 255}),
               colour_data=('Json', {}), scene_data=('Json', {}))
WHITE_ONLY = functions(switch_led=('Boolean', {}), bright_value_v2=('Integer', {'min': 10, 'max': 1000}))
RGB_ONLY = functions(switch_led=('Boolean', {}), work_mode=('Enum', {'range': ['colour', 'scene']}),
                     colour_data_v2=('Json', {}))

COLOUR = [command('switch_led', True), command('work_mode', 'colour'),
          command('colour_data_v2', colour_value('#ff0000', 100))]
WHITE = [command('switch_led', True), command('work_mode', 'white'),
         command('bright_value_v2', 500), command('temp_value_v2', 1000)]
SCENE = [command('switch_led', True), command('work_mode', 'scene'),
         command('scene_data_v2', {'scene_num': 1, 'scene_units': []})]


def values(commands):
    return {c['code']: c['value'] for c in commands}


class RegionTests(unittest.TestCase):
    def test_documented_hosts_and_default(self):
        self.assertEqual({endpoint(key) for key, *_ in REGIONS}, {
            'https://openapi.tuyacn.com', 'https://openapi.tuyaus.com',
            'https://openapi-ueaz.tuyaus.com', 'https://openapi.tuyaeu.com',
            'https://openapi-weaz.tuyaeu.com', 'https://openapi.tuyain.com',
            'https://openapi-sg.iotbing.com'})
        # Configurações antigas não têm região: continuam em Western America.
        for old in (None, '', 'inexistente'):
            self.assertEqual(endpoint(old), 'https://openapi.tuyaus.com')

    def test_request_goes_to_the_configured_region(self):
        api = Tuya({'client_id': 'a', 'secret': 'b', 'device_id': 'c', 'region': 'eu'})
        with patch('controle_led.urllib.request.urlopen', side_effect=TimeoutError) as urlopen:
            with self.assertRaises(RuntimeError):
                api.raw('GET', '/x')
        self.assertEqual(urlopen.call_args.args[0].full_url, 'https://openapi.tuyaeu.com/x')


class TranslateTests(unittest.TestCase):
    def test_v2_device_keeps_the_current_commands(self):
        profile = light_profile(V2)
        for commands in (COLOUR, WHITE, SCENE):
            self.assertEqual(translate(commands, profile), commands)

    def test_unknown_profile_keeps_the_current_commands(self):
        self.assertEqual(translate(COLOUR, None), COLOUR)

    def test_v1_device_uses_its_codes_and_ranges(self):
        profile = light_profile(V1)
        colour = values(translate(COLOUR, profile))
        self.assertEqual(json.loads(colour['colour_data']), {'h': 0, 's': 255, 'v': 255})
        self.assertNotIn('colour_data_v2', colour)
        white = values(translate(WHITE, profile))
        self.assertEqual((white['bright_value'], white['temp_value']), (128, 255))
        dim = values(translate([command('bright_value_v2', 10)], profile))
        self.assertEqual(dim['bright_value'], 25)  # mínimo do aparelho

    def test_unversioned_codes_with_the_1000_scale(self):
        # Categoria dd: colour_data sem faixa declarada, mas brilho até 1000.
        profile = light_profile(functions(switch_led=('Boolean', {}), colour_data=('Json', {}),
                                          bright_value=('Integer', {'min': 10, 'max': 1000})))
        colour = values(translate(COLOUR, profile))
        self.assertEqual(json.loads(colour['colour_data'])['s'], 1000)

    def test_white_only_light(self):
        profile = light_profile(WHITE_ONLY)
        self.assertEqual(values(translate(WHITE, profile)), {'switch_led': True, 'bright_value_v2': 500})
        with self.assertRaisesRegex(RuntimeError, 'cores'):
            translate(COLOUR, profile)

    def test_rgb_only_light_approximates_white(self):
        out = values(translate(WHITE, light_profile(RGB_ONLY)))
        self.assertEqual(out['work_mode'], 'colour')
        colour = json.loads(out['colour_data_v2'])
        self.assertEqual(colour['v'], 500)
        self.assertLess(colour['s'], 300)

    def test_brightness_without_white_mode_also_approximates_white(self):
        profile = light_profile(functions(
            switch_led=('Boolean', {}), work_mode=('Enum', {'range': ['colour', 'scene']}),
            bright_value_v2=('Integer', {'min': 10, 'max': 1000}), colour_data_v2=('Json', {})))
        out = values(translate(WHITE, profile))
        self.assertEqual(out['work_mode'], 'colour')
        self.assertIn('colour_data_v2', out)

    def test_effects_need_the_v2_scene(self):
        with self.assertRaisesRegex(RuntimeError, 'efeitos'):
            translate(SCENE, light_profile(V1))

    def test_other_switch_code_and_device_that_is_not_a_light(self):
        profile = light_profile(functions(switch_led_1=('Boolean', {}), bright_value=('Integer', {})))
        self.assertEqual(translate([command('switch_led', False)], profile),
                         [command('switch_led_1', False)])
        lock = light_profile(functions(unlock=('Boolean', {})))
        with self.assertRaises(RuntimeError):
            translate([command('switch_led', True)], lock)

    def test_malformed_answers_mean_unknown(self):
        for answer in (None, {}, {'functions': []}, {'functions': None}, True):
            self.assertIsNone(light_profile(answer))
        odd = {'functions': [{'code': 'switch_led', 'type': 'Boolean', 'values': 'não é json'},
                             {'code': 'bright_value_v2', 'type': 'Integer', 'values': '[]'}]}
        self.assertEqual(values(translate(WHITE, light_profile(odd)))['bright_value_v2'], 500)

    def test_profile_survives_the_config_file(self):
        for answer in (V1, V2, RGB_ONLY):
            profile = light_profile(answer)
            self.assertEqual(json.loads(json.dumps(profile)), profile)

    def test_status_comes_back_in_the_app_scale(self):
        items = [{'code': 'switch_led', 'value': True}, {'code': 'work_mode', 'value': 'colour'},
                 {'code': 'bright_value', 'value': 255}, {'code': 'temp_value', 'value': 0},
                 {'code': 'colour_data', 'value': '{"h":120.0,"s":255.0,"v":255.0}'}]
        state = read_status(items, light_profile(V1))
        self.assertEqual(state['colour_data_v2'], {'h': 120, 's': 1000, 'v': 1000})
        self.assertEqual((state['bright_value_v2'], state['temp_value_v2']), (1000, 0))
        self.assertTrue(state['switch_led'])
        for bad in ('', 'x', None, '{"h":1}'):
            self.assertNotIn('colour_data_v2',
                             read_status([{'code': 'colour_data_v2', 'value': bad}], None))


class LightTests(unittest.TestCase):
    CONFIG = {'client_id': 'a', 'secret': 'b', 'device_id': 'c'}

    def test_learns_once_and_reports_the_profile(self):
        learned = []
        api = Tuya(self.CONFIG, on_profile=learned.append)
        with patch.object(api, 'request', side_effect=[V1, True, True]) as request:
            api.send_light(COLOUR)
            api.send_light(COLOUR)
        self.assertEqual([c.args[:2] for c in request.call_args_list],
                         [('GET', 'functions'), ('POST', 'commands'), ('POST', 'commands')])
        self.assertEqual(learned, [light_profile(V1)])

    def test_failure_to_learn_uses_the_current_commands_without_insisting(self):
        api = Tuya(self.CONFIG)
        with patch.object(api, 'request', side_effect=[RuntimeError('Tuya 1106: permission deny'), True, True]) as request:
            api.send_light(COLOUR)
            api.send_light(COLOUR)
        self.assertEqual(request.call_args.args[2], {'commands': COLOUR})
        self.assertEqual(request.call_count, 3)

    def test_passing_failure_asks_again_on_the_next_command(self):
        for error in ('Erro HTTP 502. x', 'Erro HTTP 429. x', 'Tuya 1010: token invalid'):
            api = Tuya(self.CONFIG)
            with patch.object(api, 'request', side_effect=[RuntimeError(error), True, V1, True]) as request:
                api.send_light(COLOUR)
                api.send_light(COLOUR)
            self.assertIn('colour_data', values(request.call_args.args[2]['commands']))

    def test_offline_does_not_send_untranslated_commands(self):
        api = Tuya(self.CONFIG)
        with patch('controle_led.urllib.request.urlopen', side_effect=TimeoutError) as urlopen:
            with self.assertRaisesRegex(RuntimeError, 'internet'):
                api.send_light(COLOUR)
        urlopen.assert_called_once()
        with patch.object(api, 'request', side_effect=[V1, True]) as request:  # a rede voltou
            api.send_light(COLOUR)
        self.assertIn('colour_data', values(request.call_args.args[2]['commands']))

    def test_saved_profile_only_serves_the_same_device_and_region(self):
        saved = {'key': profile_key(self.CONFIG), 'profile': light_profile(V1)}
        api = Tuya(dict(self.CONFIG, tuya_profile=saved))
        with patch.object(api, 'request', return_value=True) as request:
            api.send_light([command('switch_led', False)], learn=False)  # desligamento do PC
        request.assert_called_once()
        self.assertEqual(api.profile, light_profile(V1))
        for change in ({'device_id': 'outro'}, {'region': 'eu'}):
            self.assertIsNone(Tuya(dict(self.CONFIG, tuya_profile=saved, **change)).profile)


if __name__ == '__main__':
    unittest.main()
