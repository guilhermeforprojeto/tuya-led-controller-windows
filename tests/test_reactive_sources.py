"""Fontes dos efeitos reativos sem capturar tela, áudio nem sensores de verdade."""
import ctypes
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageGrab

import reactive_inputs
from reactive_inputs import (AudioMeter, ReactiveInputs, _nvidia_temperature, audio_input,
                             memory_input, screen_input, temperature_input)


class ScreenTests(unittest.TestCase):
    def frame(self, bottom, top):
        image = Image.new('RGB', (12, 5), bottom)
        image.paste(top, (0, 0, 12, 1))
        return image

    def test_rows_come_bottom_first_and_are_smoothed(self):
        frames = [self.frame((0, 0, 0), (100, 0, 0)), self.frame((0, 0, 0), (200, 0, 0))]
        with patch.object(ImageGrab, 'grab', side_effect=frames), screen_input() as read:
            first = read()
            second = read()
        self.assertEqual((len(first), len(first[0])), (5, 12))
        self.assertEqual(first[-1][0], (100, 0, 0))  # o topo da tela fica na última linha
        self.assertEqual(first[0][0], (0, 0, 0))
        self.assertAlmostEqual(second[-1][0][0], 100 * 0.48 + 200 * 0.52)


class FakeStream:
    def __init__(self):
        self.active = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def is_active(self):
        return self.active


class AudioInputTests(unittest.TestCase):
    def setUp(self):
        self.stream, self.opened = FakeStream(), {}
        backend = MagicMock()
        backend.__enter__.return_value = backend
        backend.get_default_wasapi_loopback.return_value = {
            'defaultSampleRate': 48000.0, 'maxInputChannels': 2, 'index': 7}

        def open_stream(**kwargs):
            self.opened.update(kwargs)
            return self.stream

        backend.open.side_effect = open_stream
        module = SimpleNamespace(PyAudio=lambda: backend, paContinue='continue', paInt16=8)
        self.now = 1000.0
        for patcher in (patch.dict(sys.modules, pyaudiowpatch=module),
                        patch.object(reactive_inputs, 'time',
                                     SimpleNamespace(monotonic=lambda: self.now))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_loud_sound_reaches_the_reader_and_goes_quiet_when_stale(self):
        with audio_input() as read:
            self.assertEqual(read(), (0.0, 0.0, 0.0, 0.0))
            callback = self.opened['stream_callback']
            pcm = (20000).to_bytes(2, 'little', signed=True) * 2000
            self.assertEqual(callback(pcm, 1000, None, 0), (None, 'continue'))
            self.assertGreater(read()[0], 0.5)
            self.now += 0.2
            self.assertGreater(read()[0], 0.5)
            self.now += 0.1
            self.assertEqual(read(), (0.0, 0.0, 0.0, 0.0))
        self.assertEqual(self.opened['input_device_index'], 7)
        self.assertEqual(self.opened['frames_per_buffer'], 960)

    def test_empty_buffer_is_ignored(self):
        with audio_input() as read:
            self.assertEqual(self.opened['stream_callback'](b'', 0, None, 0), (None, 'continue'))
            self.assertEqual(read(), (0.0, 0.0, 0.0, 0.0))

    def test_changed_output_device_raises(self):
        with audio_input() as read:
            self.stream.active = False
            with self.assertRaises(OSError):
                read()

    def test_meter_keeps_levels_when_there_is_no_full_frame(self):
        meter = AudioMeter(48000, 2)
        meter.levels = (0.5, 0.4, 0.3, 0.2)
        self.assertEqual(meter.measure(b''), (0.5, 0.4, 0.3, 0.2))


class NvidiaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patcher = patch.dict(sys.modules, win32api=SimpleNamespace(
            GetSystemDirectory=lambda: str(self.folder)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_tool(self, stdout, code=0):
        (self.folder / 'nvidia-smi.exe').write_bytes(b'')
        done = SimpleNamespace(stdout=stdout, returncode=code)
        with patch.object(reactive_inputs.subprocess, 'run', return_value=done) as run:
            return _nvidia_temperature(), run

    def test_hottest_gpu_is_reported(self):
        result, run = self.run_tool('41\n 63.5 \n[N/A]\n')
        self.assertEqual(result, ('GPU', 63.5))
        self.assertEqual(run.call_args.kwargs['timeout'], 2)

    def test_failure_or_no_number_means_unknown(self):
        self.assertIsNone(self.run_tool('50\n', code=1)[0])
        self.assertIsNone(self.run_tool('[N/A]\n')[0])

    def test_without_the_tool_nothing_is_executed(self):
        with patch.object(reactive_inputs.subprocess, 'run') as run:
            self.assertIsNone(_nvidia_temperature())
        run.assert_not_called()


class ComError(Exception):
    pass


class TemperatureTests(unittest.TestCase):
    def setUp(self):
        self.sensors, self.wmi_error = [], None
        self.pythoncom = SimpleNamespace(CoInitialize=Mock(), CoUninitialize=Mock())

        def get_object(_name):
            if self.wmi_error:
                raise self.wmi_error
            return SimpleNamespace(ExecQuery=lambda _query: list(self.sensors))

        client = types.ModuleType('win32com.client')
        client.GetObject = get_object
        package = types.ModuleType('win32com')
        package.client = client
        for patcher in (patch.dict(sys.modules, {
                'pythoncom': self.pythoncom, 'win32com': package, 'win32com.client': client,
                'pywintypes': SimpleNamespace(com_error=ComError)}),
                        patch.object(reactive_inputs, '_nvidia_temperature', return_value=None)):
            self.nvidia = patcher.start()
            self.addCleanup(patcher.stop)

    def sensor(self, identifier, value):
        return SimpleNamespace(Identifier=identifier, Value=value)

    def read(self):
        with temperature_input() as read:
            return read()

    def test_hottest_valid_cpu_or_gpu_sensor_wins(self):
        self.sensors = [self.sensor('/intelcpu/0/temperature/0', 55),
                        self.sensor('/gpu-nvidia/0/temperature/0', 71),
                        self.sensor('/nvme/0/temperature/0', 99),
                        self.sensor('/amdcpu/0/temperature/1', 200),
                        self.sensor('/amdcpu/0/temperature/2', 0),
                        self.sensor('/amdcpu/0/temperature/3', None)]
        self.assertEqual(self.read(), ('GPU', 71.0))
        self.nvidia.assert_not_called()

    def test_nvidia_tool_complements_a_cpu_only_reading(self):
        self.sensors = [self.sensor('/intelcpu/0/temperature/0', 45)]
        self.nvidia.return_value = ('GPU', 60.0)
        self.assertEqual(self.read(), ('GPU', 60.0))

    def test_without_hardware_monitor_falls_back_to_nvidia(self):
        self.wmi_error = ComError('namespace ausente')
        self.nvidia.return_value = ('GPU', 48.0)
        self.assertEqual(self.read(), ('GPU', 48.0))

    def test_nvidia_failures_mean_no_reading(self):
        self.wmi_error = ComError('namespace ausente')
        for error in (OSError('sumiu'), subprocess.TimeoutExpired('nvidia-smi', 2)):
            self.nvidia.side_effect = error
            self.assertIsNone(self.read())

    def test_com_is_released_even_if_the_reading_fails(self):
        self.wmi_error = ValueError('inesperado')
        with self.assertRaises(ValueError), temperature_input() as read:
            read()
        self.pythoncom.CoInitialize.assert_called_once()
        self.pythoncom.CoUninitialize.assert_called_once()


@unittest.skipUnless(sys.platform == 'win32', 'Usa ctypes do Windows')
class MemoryTests(unittest.TestCase):
    def library(self, load, ok=True):
        def status_ex(ref):
            self.length = ref._obj.length
            ref._obj.load = load
            return ok
        return SimpleNamespace(GlobalMemoryStatusEx=status_ex)

    def test_reports_the_load_percentage(self):
        with patch.object(ctypes, 'WinDLL', return_value=self.library(37)), memory_input() as read:
            self.assertEqual(read(), 37)
        self.assertEqual(self.length, 64)  # tamanho de MEMORYSTATUSEX exigido pelo Windows

    def test_api_failure_raises(self):
        with patch.object(ctypes, 'WinDLL', return_value=self.library(0, ok=False)), \
                memory_input() as read, self.assertRaises(OSError):
            read()


class ReactiveInputsTests(unittest.TestCase):
    def setUp(self):
        self.inputs = ReactiveInputs()
        self.addCleanup(self.stop_all)

    def stop_all(self):
        threads = [thread for _, thread in self.inputs._workers.values()]
        self.inputs.set_active(set())
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive())

    def source(self, value):
        """Fonte que avisa quando a primeira amostra já foi publicada."""
        published, reads = threading.Event(), []

        @contextmanager
        def factory():
            def read():
                reads.append(1)
                if len(reads) > 1:
                    published.set()
                return value
            yield read
        return factory, published

    def test_status_describes_each_kind_of_sample(self):
        for effect, value, text in (
                ('ram_usage', 41.6, 'RAM em uso · 42%'),
                ('thermometer', ('CPU', 58.4), 'CPU · 58 °C'),
                ('screen', ((0,),), ReactiveInputs.READY['screen']),
                ('audio', (0.0,) * 4, ReactiveInputs.READY['audio'])):
            self.assertEqual(self.inputs.status(effect), 'Aguardando a fonte de dados…')
            factory, published = self.source(value)
            with patch.dict(ReactiveInputs.SOURCES, {effect: (factory, 0.001)}):
                self.inputs.set_active({effect})
                self.assertTrue(published.wait(5))
            self.assertEqual(self.inputs.status(effect), text)
            self.assertEqual(self.inputs.samples()[effect], value)

    def test_deactivating_drops_the_sample_and_allows_restarting(self):
        factory, published = self.source(10)
        with patch.dict(ReactiveInputs.SOURCES, {'ram_usage': (factory, 0.001)}):
            self.inputs.set_active({'ram_usage'})
            self.assertTrue(published.wait(5))
            stop, thread = self.inputs._workers['ram_usage']
            self.inputs.set_active(set())
            thread.join(5)
            self.assertTrue(stop.is_set())
            self.assertEqual(self.inputs.samples(), {})
            self.inputs.set_active(set())
            self.assertNotIn('ram_usage', self.inputs._workers)
        again, republished = self.source(11)
        with patch.dict(ReactiveInputs.SOURCES, {'ram_usage': (again, 0.001)}):
            self.inputs.set_active({'ram_usage'})
            self.assertTrue(republished.wait(5))
        self.assertEqual(self.inputs.samples(), {'ram_usage': 11})

    def test_empty_reading_marks_the_source_unavailable_until_it_returns(self):
        stop = threading.Event()
        self.inputs._publish('thermometer', ('CPU', 50), stop)
        self.inputs._publish('thermometer', None, stop)
        self.assertEqual(self.inputs.samples(), {})
        self.assertEqual(self.inputs.status('thermometer'), ReactiveInputs.UNAVAILABLE['thermometer'])
        self.inputs._publish('thermometer', ('CPU', 51), stop)
        self.assertEqual(self.inputs.status('thermometer'), 'CPU · 51 °C')

    def test_stopped_worker_cannot_publish_late_samples(self):
        stop = threading.Event()
        stop.set()
        self.inputs._publish('audio', (1.0,) * 4, stop)
        self.assertEqual(self.inputs.samples(), {})

    def test_broken_source_is_reported_and_retried_after_a_pause(self):
        attempts, seen = [], []

        @contextmanager
        def factory():
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError('dispositivo desconectado')
            yield lambda: 25

        class Stop:
            waits = []
            done = False

            def is_set(self):
                return self.done

            def wait(stop, seconds):
                stop.waits.append(seconds)
                seen.append(self.inputs.status('ram_usage'))
                stop.done = len(stop.waits) == 2

        stop = Stop()
        with patch.dict(ReactiveInputs.SOURCES, {'ram_usage': (factory, 0.5)}):
            self.inputs._run('ram_usage', stop)
        self.assertEqual(stop.waits, [3, 0.5])
        self.assertEqual(seen, [ReactiveInputs.UNAVAILABLE['ram_usage'], 'RAM em uso · 25%'])


if __name__ == '__main__':
    unittest.main()
