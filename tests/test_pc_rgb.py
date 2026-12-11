import sys, unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pc_rgb import PcLighting, describe_devices, scale, white_rgb, hex_to_rgb


def mode(id, name, colour_mode, speed=None, colors_max=None):
    return SimpleNamespace(id=id, name=name, color_mode=SimpleNamespace(name=colour_mode),
                           speed=speed, speed_min=4 if speed is not None else None,
                           speed_max=0 if speed is not None else None,
                           colors_max=colors_max, colors=None)


def device(id, type, name, specific=False, address=None):
    kind = 'MODE_SPECIFIC' if specific else 'PER_LED'
    modes = [mode(0, 'Direct', 'PER_LED'), mode(1, 'Breathing', kind, 2, 1 if specific else None),
             mode(2, 'Rainbow', 'NONE', 2)]
    location = f'I2C: SMBus 0, address {address}' if address else 'HID: x'
    d = SimpleNamespace(id=id, type=type, name=name, modes=modes, active_mode=0, set_color=Mock(),
                        set_colors=Mock(), metadata=SimpleNamespace(location=location))
    def set_mode(m):
        d.active_mode = m.id
    d.set_mode = Mock(side_effect=set_mode)
    return d


class PcRgbTests(unittest.TestCase):
    def setUp(self):
        self.devs = [device(0, 0, 'ASUS TUF B550M-PLUS', specific=True),
                     device(1, 1, 'ENE DRAM', address='0x71'), device(2, 2, 'GPU'),
                     device(3, 1, 'ENE DRAM', address='0x70')]
        self.client = SimpleNamespace(devices=self.devs, disconnect=Mock(), update=Mock())
        self.factory = Mock(return_value=self.client)
        self.pc = PcLighting(client_factory=self.factory)
        self.pc.ram.autostart = False
        self.pc.board.autostart = False

    def last_colours(self, dev):
        return dev.set_colors.call_args.args[0]

    def test_colour_math(self):
        self.assertEqual(hex_to_rgb('#ff8000'), (255, 128, 0))
        self.assertEqual(scale((255, 128, 0), 50), (128, 64, 0))
        self.assertEqual(white_rgb(0), (255, 186, 107))
        self.assertEqual(white_rgb(1000), (205, 228, 255))

    def test_only_motherboard_and_ram(self):
        self.assertEqual(self.pc.devices(), ['ASUS TUF B550M-PLUS', 'ENE DRAM', 'ENE DRAM'])
        self.pc.apply('#ff0000', 100, types=(0,))
        self.devs[2].set_color.assert_not_called()
        self.devs[0].set_color.assert_called_once_with((255, 0, 0), fast=True)

    def test_board_direct_mode_once_and_off(self):
        self.devs[0].active_mode = 1
        self.pc.apply('#00ff00', 100, types=(0,))
        self.pc.off((0,))
        self.devs[0].set_mode.assert_called_once()  # só na primeira vez
        self.assertEqual(self.devs[0].set_color.call_args.args[0], (0, 0, 0))
        self.factory.assert_called_once()

    def test_board_effect_colour_and_speed(self):
        self.pc.apply_selection({'mode': 'effect', 'effect': 'breathing', 'colour': '#ff0000',
                                 'brightness': 100, 'speed': 'fast'}, (0,))
        board_mode = self.devs[0].set_mode.call_args.args[0]
        self.assertEqual((board_mode.name, board_mode.colors, board_mode.speed), ('Breathing', [(255, 0, 0)], 0))
        self.devs[0].set_color.assert_not_called()  # cor vai no próprio modo

    def test_board_equalizer_and_ram_share_the_same_audio_input(self):
        meter = Mock(return_value={'audio': (0.1, 0.2, 0.3, 0.9)})
        self.pc.board.inputs = self.pc.ram.inputs = meter
        selection = {'mode': 'effect', 'effect': 'audio', 'brightness': 100}
        self.assertEqual(self.pc.apply_selection(selection, (0, 1)), 3)
        self.assertIs(self.pc.board.inputs, self.pc.ram.inputs)
        self.pc.board._send(0)
        self.pc.ram._send(0)
        board_colours = self.last_colours(self.devs[0])
        self.assertEqual(len(board_colours), 5)
        self.assertTrue(any(any(colour) for colour in board_colours))
        self.assertEqual(self.devs[0].set_mode.call_args.args[0].name, 'Direct')
        self.devs[0].set_color.assert_not_called()
        for stick in (self.devs[1], self.devs[3]):
            self.assertTrue(any(any(colour) for colour in self.last_colours(stick)))
        self.assertGreaterEqual(meter.call_count, 2)

    def test_board_software_effect_uses_reported_led_count_without_four_stick_rule(self):
        self.devs[0].leds = [None] * 9
        selection = {'mode': 'effect', 'effect': 'aurora', 'brightness': 100}
        self.assertEqual(self.pc.apply_selection(selection, (0,)), 1)
        self.pc.board._send(0)
        self.assertEqual(len(self.last_colours(self.devs[0])), 9)
        self.assertTrue(any(any(colour) for colour in self.last_colours(self.devs[0])))

    def test_board_ignores_addressable_headers_with_zero_leds(self):
        header = device(8, 0, 'Addressable RGB Header 1')
        header.leds = []
        self.devs.append(header)
        selection = {'mode': 'effect', 'effect': 'audio', 'brightness': 100}
        self.assertEqual(self.pc.apply_selection(selection, (0,)), 1)
        self.pc.board._send(0)
        header.set_mode.assert_not_called()
        header.set_colors.assert_not_called()
        self.assertEqual(len(self.last_colours(self.devs[0])), 5)

    def test_hardware_selection_stops_board_software_animation(self):
        audio = {'mode': 'effect', 'effect': 'audio', 'brightness': 100}
        self.pc.apply_selection(audio, (0,))
        self.pc.board._send(0)
        self.devs[0].set_colors.reset_mock()
        self.pc.apply_selection({'mode': 'effect', 'effect': 'breathing', 'colour': '#ff0000',
                                 'brightness': 100}, (0,))
        self.assertIsNone(self.pc.board.selection())
        self.pc.board._send(1)
        self.devs[0].set_colors.assert_not_called()
        self.assertEqual(self.devs[0].set_mode.call_args.args[0].name, 'Breathing')

    def test_ram_sticks_in_address_order_and_direct(self):
        self.assertEqual(self.pc.ram.addresses(), ['0x70', '0x71'])
        self.pc.apply_selection({'mode': 'colour', 'colour': '#ff0000', 'brightness': 100}, (1,))
        self.pc.ram._send(0)
        for d in (self.devs[1], self.devs[3]):
            self.assertEqual(d.set_mode.call_args.args[0].name, 'Direct')
            self.assertEqual(self.last_colours(d), [(255, 0, 0)] * 5)
        self.devs[0].set_mode.assert_not_called()

    def test_per_led_effect_writes_the_count_reported_by_each_module(self):
        self.devs.extend([device(4, 1, 'ENE DRAM', address='0x72'),
                          device(5, 1, 'ENE DRAM', address='0x73')])
        self.devs[1].leds = [None] * 12
        self.devs[3].leds = [None] * 5
        selection = {'mode': 'effect', 'effect': 'led_static',
                     'led_colours': {'0x71': ['#ff0000'] * 11 + ['#00ffff']}}
        self.pc.apply_selection(selection, (1,))
        self.pc.ram._send(0)
        self.assertEqual(self.pc.ram.led_counts, {'0x70': 5, '0x71': 12, '0x72': 5, '0x73': 5})
        self.assertEqual(self.last_colours(self.devs[1]), [(0, 255, 255)] + [(255, 0, 0)] * 11)
        self.assertEqual(len(self.last_colours(self.devs[3])), 5)

    def test_restore_redetects_missing_ram_and_refreshes_device_indices(self):
        self.client.devices = [self.devs[0]]
        board = device(1, 0, 'ASUS TUF B550M-PLUS')
        stick = device(0, 1, 'ENE DRAM', address='0x70')
        recovered = SimpleNamespace(devices=[stick, board], disconnect=Mock())
        self.factory.side_effect = [self.client, recovered]
        self.pc.ram.restore({'0x70': {'sel': {'mode': 'colour', 'colour': '#ff0000'}}})
        self.pc.apply('#ffffff', 100, (0,))
        with patch('pc_rgb.rescan_openrgb') as rescan:
            self.pc.ram._send(0, scan=self.pc.ram._scan_on_restore)
        rescan.assert_called_once_with('127.0.0.1', 6742)
        self.client.disconnect.assert_called_once()
        self.assertEqual(self.last_colours(stick), [(255, 0, 0)] * 5)
        self.pc.apply('#ffffff', 100, (0,))
        board.set_mode.assert_called_once()
        board.set_color.assert_called_once_with((255, 255, 255), fast=True)

    def test_scan_redetects_and_lists_every_device(self):
        zone = lambda name, n: SimpleNamespace(name=name, leds=[0] * n)
        board = device(0, 0, 'ASUS TUF B550M-PLUS')
        board.zones = [zone('Aura Mainboard', 5), zone('Addressable RGB Header 1', 120)]
        sticks = [device(i, 1, 'ENE DRAM', address=f'0x7{i}') for i in (1, 2)]
        for s in sticks:
            s.zones = [zone('DRAM', 5)]
        gpu = device(3, 2, 'GPU')
        fresh = SimpleNamespace(devices=[board, *sticks, gpu], disconnect=Mock())
        self.factory.side_effect = [self.client, fresh]
        with patch('pc_rgb.rescan_openrgb') as rescan:
            found = self.pc.scan()
        rescan.assert_called_once_with('127.0.0.1', 6742)
        self.client.disconnect.assert_called_once()
        self.assertEqual(found[0]['zones'], [('Aura Mainboard', 5), ('Addressable RGB Header 1', 120)])
        text = describe_devices(found)
        self.assertIn('Placa-mãe: ASUS TUF B550M-PLUS\n    Aura Mainboard: 5 LEDs', text)
        self.assertIn('Addressable RGB Header 1: 120 LEDs', text)
        self.assertIn('Memória: ENE DRAM ×2', text)
        self.assertIn('Placa de vídeo: GPU · não controlado pelo app', text)
        self.assertNotIn('Resize zone', text)

    def test_describe_flags_empty_zone_and_nothing_found(self):
        found = [{'name': 'Placa', 'type': 0, 'zones': [('Aura', 5), ('Addressable RGB Header 2', 0)]}]
        text = describe_devices(found)
        self.assertIn('Addressable RGB Header 2: sem LEDs configurados', text)
        self.assertIn('Resize zone', text)
        self.assertIn('não encontrou nenhum', describe_devices([]))

    def test_restore_redetects_when_only_part_of_the_ram_was_found(self):
        # Detecção cedo demais: só um pente, ainda no endereço de fábrica 0x77.
        self.client.devices = [self.devs[0], device(1, 1, 'ENE DRAM', address='0x77')]
        sticks = [device(i, 1, 'ENE DRAM', address=a) for i, a in enumerate(('0x70', '0x71', '0x74', '0x75'))]
        recovered = SimpleNamespace(devices=sticks, disconnect=Mock())
        self.factory.side_effect = [self.client, recovered]
        self.pc.ram.order = ['0x70', '0x71', '0x72', '0x73']
        self.pc.ram.restore({'0x70': {'sel': {'mode': 'colour', 'colour': '#ff0000'}}})
        with patch('pc_rgb.rescan_openrgb') as rescan:
            self.pc.ram._send(0, scan=self.pc.ram._scan_on_restore)
        rescan.assert_called_once_with('127.0.0.1', 6742)
        self.assertEqual(self.pc.ram.known, ['0x70', '0x71', '0x74', '0x75'])

    def test_unmapped_stick_during_use_redetects_at_most_once_a_minute(self):
        self.client.devices = [self.devs[0], device(1, 1, 'ENE DRAM', address='0x77')]
        with patch('pc_rgb.rescan_openrgb') as rescan:
            self.pc.ram._send(100)
            self.pc.ram._send(130)
            self.pc.ram._send(161)
        self.assertEqual(rescan.call_count, 2)

    def test_restore_does_not_redetect_when_ram_is_available(self):
        self.pc.ram.restore({'0x70': {'sel': {'mode': 'colour', 'colour': '#ff0000'}}})
        with patch('pc_rgb.rescan_openrgb') as rescan:
            self.pc.ram._send(0, scan=self.pc.ram._scan_on_restore)
        rescan.assert_not_called()
        self.assertEqual(self.last_colours(self.devs[3]), [(255, 0, 0)] * 5)

    def test_only_selected_sticks_change(self):
        red = {'mode': 'colour', 'colour': '#ff0000', 'brightness': 100}
        blue = {'mode': 'colour', 'colour': '#0000ff', 'brightness': 100}
        self.pc.apply_selection(red, (1,))
        self.pc.apply_selection(blue, (1,), sticks=[2])   # posição 2 = 0x71
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[3])[0], (255, 0, 0))
        self.assertEqual(self.last_colours(self.devs[1])[0], (0, 0, 255))
        self.pc.ram_power(False, [1])
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[3]), [(0, 0, 0)] * 5)
        self.pc.ram_power(True, [1])
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[3])[0], (255, 0, 0))

    def test_brick_breaker_requires_four_detected_and_selected_sticks(self):
        selection = {'mode': 'effect', 'effect': 'brick_breaker'}
        with self.assertRaisesRegex(RuntimeError, '4 pentes'):
            self.pc.apply_selection(selection, (1,))
        self.assertEqual(self.pc.ram.snapshot(), {})

        two_sticks = list(self.devs)
        self.devs.extend([device(4, 1, 'ENE DRAM', address='0x72'),
                          device(5, 1, 'ENE DRAM', address='0x73')])
        with self.assertRaisesRegex(RuntimeError, 'selecionados'):
            self.pc.apply_selection(selection, (1,), sticks=[1, 2])
        self.assertEqual(self.pc.ram.snapshot(), {})
        self.assertEqual(self.pc.apply_selection(selection, (1,), sticks=[1, 2, 3, 4]), 4)
        self.pc.ram._send(0)
        self.assertNotEqual(self.last_colours(self.devs[1]), [(0, 0, 0)] * 5)

        self.client.update.side_effect = lambda: setattr(self.client, 'devices', two_sticks)
        self.assertEqual(len(self.pc.ram.addresses(refresh=True, launch=False)), 2)
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[1]), [(0, 0, 0)] * 5)

        self.client.update.side_effect = lambda: setattr(self.client, 'devices', self.devs)
        self.assertEqual(len(self.pc.ram.addresses(refresh=True, launch=False)), 4)
        self.pc.ram._send(0)
        self.assertNotEqual(self.last_colours(self.devs[1]), [(0, 0, 0)] * 5)

    def test_calibration_lights_only_one_stick(self):
        self.pc.ram.addresses()
        self.pc.ram.set_solo('0x71')
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[1]), [(255, 255, 255)] * 5)
        self.assertEqual(self.last_colours(self.devs[3]), [(0, 0, 0)] * 5)
        # Ao terminar, pentes sem estado recebem a seleção atual em vez de ficarem apagados.
        self.pc.ram.set_solo(None, {'mode': 'colour', 'colour': '#00ff00'})
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[3])[0], (0, 255, 0))

    def test_position_states_follow_order(self):
        self.pc.ram.order = ['0x71', '0x70']
        self.pc.apply_selection({'mode': 'colour', 'colour': '#ff0000'}, (1,))
        self.pc.ram_power(False, [2])   # posição 2 = 0x70
        self.assertEqual(self.pc.ram.position_states(), [True, False])
        self.assertFalse(self.pc.ram.snapshot()['0x70']['on'])

    def test_custom_order(self):
        self.pc.ram.order = ['0x71', '0x70']
        self.assertEqual(self.pc.ram.resolve([1]), ['0x71'])

    def test_white_selection(self):
        self.pc.apply_selection({'mode': 'white', 'temperature': 0, 'brightness': 100}, (1,))
        self.pc.ram._send(0)
        self.assertEqual(self.last_colours(self.devs[3])[0], (255, 186, 107))
    def test_reconnects_once_after_failure(self):
        self.devs[0].set_color.side_effect = [ConnectionResetError(), None]
        self.pc.apply('#0000ff', 100)
        self.assertEqual(self.factory.call_count, 2)

    def test_server_missing(self):
        pc = PcLighting(client_factory=Mock(side_effect=ConnectionRefusedError()))
        with self.assertRaisesRegex(RuntimeError, 'OpenRGB'):
            pc.off()

    def test_no_devices(self):
        self.client.devices = [self.devs[2]]
        with self.assertRaisesRegex(RuntimeError, 'administrador'):
            self.pc.off()

    def test_launches_openrgb_when_closed(self):
        factory = Mock(side_effect=[ConnectionRefusedError(), ConnectionRefusedError(), self.client])
        self.client.update = Mock()
        launcher = Mock()
        with patch('pc_rgb.time.sleep'):
            pc = PcLighting(client_factory=factory, launcher=launcher, wait=5)
            self.assertEqual(pc.apply('#ffffff', 100, types=(0,)), 1)
        launcher.assert_called_once()

    def test_launch_not_repeated(self):
        launcher = Mock()
        pc = PcLighting(client_factory=Mock(side_effect=ConnectionRefusedError()), launcher=launcher, wait=0)
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, 'OpenRGB'):
                pc.off()
        launcher.assert_called_once()


if __name__ == '__main__':
    unittest.main()
