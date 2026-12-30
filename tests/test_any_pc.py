"""PCs diferentes do original: sem placa-mãe RGB, com GPU/teclado, modos com outros nomes."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from effects import compatible_destinations
from pc_rgb import OTHER, PcLighting, board_colours, describe_devices, find_openrgb, part_missing
from test_pc_rgb import device, mode

RED = {'mode': 'colour', 'colour': '#ff0000', 'brightness': 100}
AURORA = {'mode': 'effect', 'effect': 'aurora', 'brightness': 100}


def lighting(*devices):
    client = SimpleNamespace(devices=list(devices), disconnect=Mock(), update=Mock())
    pc = PcLighting(client_factory=Mock(return_value=client))
    for animator in (pc.ram, pc.board, pc.other):
        animator.autostart = False
    return pc


class OtherDeviceTests(unittest.TestCase):
    def setUp(self):
        self.board, self.gpu, self.keyboard = (
            device(0, 0, 'Placa'), device(1, 2, 'GPU'), device(2, 5, 'Teclado'))
        self.pc = lighting(self.board, self.gpu, self.keyboard)

    def test_other_reaches_everything_but_board_and_ram(self):
        self.assertEqual(self.pc.apply_selection(RED, (OTHER,)), 2)
        self.board.set_color.assert_not_called()
        for d in (self.gpu, self.keyboard):
            d.set_color.assert_called_once_with((255, 0, 0), fast=True)

    def test_other_stays_out_unless_requested(self):
        self.assertEqual(self.pc.devices(), ['Placa'])
        self.pc.off()
        self.gpu.set_color.assert_not_called()

    def test_software_effect_and_board_are_independent(self):
        self.pc.apply_selection(AURORA, (0,))
        self.pc.apply_selection(AURORA, (OTHER,))
        self.pc.other._send(0)
        self.board.set_colors.assert_not_called()
        self.gpu.set_colors.assert_called_once()
        self.pc.apply_selection(RED, (OTHER,))
        self.assertIsNone(self.pc.other.selection())
        self.assertIsNotNone(self.pc.board.selection())

    def test_software_effect_without_direct_mode_is_reported(self):
        self.gpu.modes = [mode(1, 'Static', 'MODE_SPECIFIC', colors_max=1)]
        self.pc.apply_selection(AURORA, (OTHER,))  # o teclado aceita
        self.assertEqual(self.pc.other.skipped, ['GPU'])
        self.keyboard.modes = self.gpu.modes
        with self.assertRaisesRegex(RuntimeError, 'Direct'):
            self.pc.apply_selection(AURORA, (OTHER,))

    def test_one_incompatible_device_does_not_stop_the_others(self):
        self.gpu.modes = [mode(0, 'Off', 'NONE')]
        self.assertEqual(self.pc.apply_selection(RED, (OTHER,)), 1)
        self.keyboard.set_color.assert_called_once()
        self.keyboard.modes = self.gpu.modes
        with self.assertRaisesRegex(RuntimeError, 'GPU'):
            self.pc.apply_selection(RED, (OTHER,))

    def test_mode_names_from_other_brands(self):
        self.gpu.modes = [mode(0, 'Custom', 'PER_LED'), mode(1, 'Rainbow Wave', 'NONE')]
        self.pc.apply_selection({'mode': 'effect', 'effect': 'rainbow', 'brightness': 100}, (OTHER,))
        self.assertEqual(self.gpu.set_mode.call_args.args[0].name, 'Rainbow Wave')
        self.pc.apply_selection(RED, (OTHER,))
        self.gpu.set_color.assert_called_once()

    def test_classic_effect_without_native_mode_runs_by_software(self):
        rainbow = {'mode': 'effect', 'effect': 'rainbow', 'brightness': 100}
        self.gpu.modes = [mode(0, 'Direct', 'PER_LED')]
        self.assertEqual(self.pc.apply_selection(rainbow, (OTHER,)), 2)
        self.assertEqual(self.keyboard.set_mode.call_args.args[0].name, 'Rainbow')  # nativo
        self.pc.other._send(0)
        self.assertTrue(any(any(c) for c in self.gpu.set_colors.call_args.args[0]))
        self.keyboard.set_colors.assert_not_called()

    def test_classic_effect_with_neither_native_nor_direct_is_reported(self):
        breathing = {'mode': 'effect', 'effect': 'breathing', 'colour': '#ff0000', 'brightness': 100}
        self.gpu.modes = [mode(0, 'Static', 'MODE_SPECIFIC', colors_max=1)]
        self.assertEqual(self.pc.apply_selection(breathing, (OTHER,)), 1)
        self.assertEqual(self.pc.skipped, ['GPU'])
        self.gpu.set_mode.assert_not_called()

    def test_restored_classic_effect_only_animates_where_needed(self):
        rainbow = {'mode': 'effect', 'effect': 'rainbow', 'brightness': 100}
        self.pc.other.restore(rainbow)
        self.pc.other._send(0)  # todos têm modo nativo: nada a animar
        self.gpu.set_colors.assert_not_called()
        self.assertIsNone(self.pc.other.selection())
        self.gpu.modes = [mode(0, 'Direct', 'PER_LED')]
        self.pc.other.restore(rainbow)
        self.pc.other._send(0)
        self.gpu.set_colors.assert_called_once()

    def test_unexpected_device_error_is_isolated_but_connection_errors_reconnect(self):
        self.gpu.set_color.side_effect = ValueError('LED inválido')
        with self.assertRaisesRegex(RuntimeError, 'GPU: LED inválido'):  # não é "sem suporte"
            self.pc.apply_selection(RED, (OTHER,))
        self.keyboard.set_color.assert_called_with((255, 0, 0), fast=True)
        self.assertEqual(self.pc.skipped, [])
        for error in (ConnectionResetError(), ValueError('lista desatualizada')):
            self.gpu.set_color.side_effect = [error, None]
            self.pc._client.disconnect.reset_mock()
            self.assertEqual(self.pc.apply_selection(RED, (OTHER,)), 2)
            self.pc._client.disconnect.assert_called_once()

    def test_off_never_turns_a_device_on(self):
        self.gpu.modes = [mode(0, 'Off', 'NONE'), mode(1, 'On', 'NONE'), mode(2, 'Rainbow', 'NONE')]
        self.assertEqual(self.pc.off((OTHER,)), 2)
        self.assertEqual(self.gpu.set_mode.call_args.args[0].name, 'Off')
        self.pc.apply_selection(RED, (OTHER,))
        self.assertEqual(self.pc.skipped, ['GPU'])  # "On" não recebe a cor escolhida
        self.gpu.set_mode.assert_called_once()

    def test_broken_device_does_not_stop_the_animation_of_the_others(self):
        self.pc.apply_selection(AURORA, (OTHER,))
        self.gpu.set_colors.side_effect = ValueError('defeito')
        self.pc.other._send(0)
        self.pc._client.disconnect.assert_called_once()  # tenta reconectar uma vez
        for t in (1, 2, 3):
            self.pc.other._send(t)
        self.assertGreaterEqual(self.keyboard.set_colors.call_count, 4)
        self.pc._client.disconnect.assert_called_once()
        self.assertEqual(self.gpu.set_colors.call_count, 2)  # em pausa
        self.gpu.set_colors.side_effect = None
        self.pc.other._send(100)
        self.assertEqual(self.gpu.set_colors.call_count, 3)

    def test_skipped_belongs_to_the_thread_that_sent_the_command(self):
        self.pc.skipped = ['GPU']
        seen = []
        thread = threading.Thread(target=lambda: seen.append(list(self.pc.skipped)))
        thread.start()
        thread.join()
        self.assertEqual((seen, self.pc.skipped), ([[]], ['GPU']))

    def test_failed_launch_can_be_retried_at_once(self):
        launcher = Mock(side_effect=OSError)
        pc = PcLighting(client_factory=Mock(side_effect=ConnectionRefusedError), launcher=launcher, wait=0)
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                pc.devices()
        self.assertEqual(launcher.call_count, 2)
        launcher.side_effect = None
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                pc.devices()
        self.assertEqual(launcher.call_count, 3)  # abriu: respeita o intervalo

    def test_chase_runs_along_a_single_device(self):
        chase = {'mode': 'effect', 'effect': 'chase', 'colour': '#00ff00', 'brightness': 100}
        peaks = []
        for t in range(0, 40):
            row = board_colours(chase, t / 10, 20)
            if max(c[1] for c in row) > 200:
                peaks.append(max(range(20), key=lambda i: row[i][1]))
                self.assertLess(min(c[1] for c in row), 60)
        self.assertGreater(len(set(peaks)), 5)

    def test_four_stick_effects_never_go_to_other(self):
        self.assertNotIn('other', compatible_destinations('brick_breaker'))
        self.assertIn('other', compatible_destinations('audio'))

    def test_description_follows_the_option(self):
        found = [{'name': 'GPU', 'type': 2, 'zones': [('a', 1)]}]
        self.assertIn('como administrador', describe_devices(found))  # sem memórias na lista
        self.assertIn('não controlado', describe_devices(found))
        self.assertNotIn('não controlado', describe_devices(found, other=True))


class PresenceTests(unittest.TestCase):
    def test_parts_found(self):
        self.assertEqual(lighting(device(0, 1, 'RAM', address='0x70')).present(), {'ram'})
        self.assertEqual(lighting(device(0, 0, 'Placa'), device(1, 2, 'GPU')).present(), {'board', 'other'})

    def test_only_hardware_never_seen_is_left_out(self):
        self.assertTrue(part_missing('board', {'ram'}, seen=()))
        self.assertFalse(part_missing('ram', {'ram'}, seen=()))
        # Já existiu neste PC: a falha de detecção precisa aparecer, não sumir.
        self.assertFalse(part_missing('board', {'ram'}, seen=('board',)))
        # Teclado e mouse são removíveis: ausentes, não são falha.
        self.assertTrue(part_missing('other', {'board'}, seen=('board', 'other')))
        # Sem resposta do OpenRGB, ou ainda detectando: nada é descartado.
        self.assertFalse(part_missing('board', None, seen=()))
        self.assertFalse(part_missing('board', set(), seen=()))


class FindOpenRgbTests(unittest.TestCase):
    def test_never_runs_a_file_from_the_current_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'OpenRGB.exe').touch()
            before = os.getcwd()
            os.chdir(folder)
            try:
                with patch('pc_rgb.OPENRGB_DIRS', []):
                    for path in ('', '.', os.pathsep):
                        with patch.dict(os.environ, {'PATH': path}, clear=True):
                            self.assertIsNone(find_openrgb())
            finally:
                os.chdir(before)

    def test_program_files_from_windows_and_path(self):
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / 'OpenRGB' / 'OpenRGB.exe'
            exe.parent.mkdir()
            exe.touch()
            with patch('pc_rgb.OPENRGB_DIRS', []):
                with patch.dict(os.environ, {'ProgramFiles': folder}):
                    self.assertEqual(find_openrgb(), str(exe))
                with patch.dict(os.environ, {}, clear=True):
                    self.assertIsNone(find_openrgb())
                    self.assertEqual(find_openrgb(str(exe)), str(exe))
            with patch('pc_rgb.OPENRGB_DIRS', []), patch.dict(os.environ, {'PATH': str(exe.parent)}, clear=True):
                self.assertEqual(find_openrgb(), str(exe))


if __name__ == '__main__':
    unittest.main()
