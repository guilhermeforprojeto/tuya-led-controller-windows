"""Fontes locais para os efeitos reativos das memórias."""
from array import array
from contextlib import contextmanager
import math
from pathlib import Path
import subprocess
import threading
import time


@contextmanager
def screen_input():
    from PIL import Image, ImageGrab

    previous = None

    def read():
        nonlocal previous
        with ImageGrab.grab() as image:
            with image.resize((12, 5), Image.Resampling.BOX) as small:
                pixels = list(small.get_flattened_data() if hasattr(small, 'get_flattened_data')
                              else small.getdata())
        rows = tuple(tuple(pixels[row * 12:(row + 1) * 12]) for row in reversed(range(5)))
        if previous is not None:
            rows = tuple(tuple(tuple(a * 0.48 + b * 0.52 for a, b in zip(old, new))
                               for old, new in zip(old_row, new_row))
                         for old_row, new_row in zip(previous, rows))
        previous = rows
        return rows

    yield read


class AudioMeter:
    """Quatro bandas e queda gradual, com amostras PCM do WASAPI loopback."""
    def __init__(self, rate, channels):
        self.channels = channels
        self.bass_factor = 1 - math.exp(-math.tau * 155 / rate)
        self.mid_factor = 1 - math.exp(-math.tau * 720 / rate)
        self.high_factor = 1 - math.exp(-math.tau * 3200 / rate)
        self.low = self.middle = self.high = 0.0
        self.levels = (0.0, 0.0, 0.0, 0.0)

    def measure(self, pcm):
        samples = array('h', pcm)
        count = len(samples) // self.channels
        if count == 0:
            return self.levels
        bass = low_mid = high_mid = treble = 0.0
        low, middle, high = self.low, self.middle, self.high
        for i in range(0, count * self.channels, self.channels):
            sample = sum(samples[i:i + self.channels]) / (32768 * self.channels)
            low += (sample - low) * self.bass_factor
            middle += (sample - middle) * self.mid_factor
            high += (sample - high) * self.high_factor
            bass += low * low
            low_mid += (middle - low) ** 2
            high_mid += (high - middle) ** 2
            treble += (sample - high) ** 2
        self.low, self.middle, self.high = low, middle, high
        levels = tuple(min(1.0, max(0.0, math.sqrt(energy / count) - 0.003) ** 0.60 * gain)
                       for energy, gain in zip((bass, low_mid, high_mid, treble), (3.2, 3.6, 4.0, 4.2)))
        self.levels = tuple(max(level, old * 0.76) for level, old in zip(levels, self.levels))
        return self.levels


@contextmanager
def audio_input():
    import pyaudiowpatch as audio

    with audio.PyAudio() as backend:
        device = backend.get_default_wasapi_loopback()
        rate, channels = int(device['defaultSampleRate']), device['maxInputChannels']
        meter = AudioMeter(rate, channels)
        latest = (0.0, None)

        def on_audio(pcm, _count, _timing, _flags):
            nonlocal latest
            if pcm:
                latest = time.monotonic(), meter.measure(pcm)
            return None, audio.paContinue

        with backend.open(format=audio.paInt16, channels=channels, rate=rate, input=True,
                          input_device_index=device['index'], frames_per_buffer=max(256, rate // 50),
                          stream_callback=on_audio) as stream:
            def read():
                if not stream.is_active():
                    raise OSError('A saída de áudio mudou.')
                sampled_at, levels = latest
                if time.monotonic() - sampled_at > 0.25:
                    return (0.0, 0.0, 0.0, 0.0)
                return levels

            yield read


def _nvidia_temperature():
    import win32api

    command = Path(win32api.GetSystemDirectory()) / 'nvidia-smi.exe'
    if not command.is_file():
        return None
    completed = subprocess.run([str(command), '--query-gpu=temperature.gpu',
                                '--format=csv,noheader,nounits'],
                               capture_output=True, text=True, timeout=2,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    values = [float(line) for line in completed.stdout.splitlines()
              if line.strip().replace('.', '', 1).isdigit()]
    return ('GPU', max(values)) if completed.returncode == 0 and values else None


@contextmanager
def temperature_input():
    import pythoncom
    import pywintypes
    from win32com.client import GetObject

    def read():
        values = []
        try:
            service = GetObject(r'winmgmts:{impersonationLevel=impersonate}!\\.\root\LibreHardwareMonitor')
            for sensor in service.ExecQuery("SELECT Identifier, Value FROM Sensor WHERE SensorType='Temperature'"):
                hardware = str(sensor.Identifier).strip('/').partition('/')[0].lower()
                value = sensor.Value
                if value is not None and 0 < value < 125:
                    if 'cpu' in hardware:
                        values.append(('CPU', float(value)))
                    elif hardware.startswith('gpu'):
                        values.append(('GPU', float(value)))
        except pywintypes.com_error:
            pass  # o namespace só existe enquanto o LibreHardwareMonitor está aberto
        if not any(kind == 'GPU' for kind, _ in values):
            try:
                nvidia = _nvidia_temperature()
            except (OSError, subprocess.SubprocessError):
                nvidia = None
            if nvidia is not None:
                values.append(nvidia)
        return max(values, key=lambda reading: reading[1], default=None)

    pythoncom.CoInitialize()
    try:
        yield read
    finally:
        pythoncom.CoUninitialize()


@contextmanager
def memory_input():
    """Uso físico global informado pelo Windows, sem dependências extras."""
    import ctypes
    from ctypes import wintypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD),
                    *[(name, ctypes.c_ulonglong) for name in
                      ('total_phys', 'avail_phys', 'total_page', 'avail_page',
                       'total_virtual', 'avail_virtual', 'avail_extended')]]

    query = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
    query.argtypes = [ctypes.POINTER(MemoryStatus)]
    query.restype = wintypes.BOOL

    def read():
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not query(ctypes.byref(status)):
            raise ctypes.WinError(ctypes.get_last_error())
        return status.load

    yield read


class ReactiveInputs:
    SOURCES = {
        'ram_usage': (memory_input, 0.5),
        'screen': (screen_input, 0.10),
        'audio': (audio_input, 0.025),
        'thermometer': (temperature_input, 3.0),
    }
    UNAVAILABLE = {
        'ram_usage': 'A leitura do uso da RAM está indisponível.',
        'screen': 'A captura da tela principal está indisponível.',
        'audio': 'A saída de áudio padrão está indisponível.',
        'thermometer': 'Abra o LibreHardwareMonitor para disponibilizar sensores de CPU/GPU.',
    }
    READY = {'screen': 'Usando as cores da tela principal.', 'audio': 'Ouvindo a saída de áudio padrão.'}

    def __init__(self):
        self._lock = threading.Lock()
        self._workers = {}
        self._samples = {}
        self._unavailable = set()

    def set_active(self, effects):
        with self._lock:
            for effect, (stop, thread) in tuple(self._workers.items()):
                if effect not in effects:
                    stop.set()
                    self._samples.pop(effect, None)
                    self._unavailable.discard(effect)
                if not thread.is_alive():
                    del self._workers[effect]
            for effect in effects - self._workers.keys():
                stop = threading.Event()
                thread = threading.Thread(target=self._run, args=(effect, stop), daemon=True)
                self._workers[effect] = stop, thread
                thread.start()

    def samples(self):
        with self._lock:
            return dict(self._samples)

    def status(self, effect):
        with self._lock:
            if effect in self._unavailable:
                return self.UNAVAILABLE[effect]
            sample = self._samples.get(effect)
            if sample is None:
                return 'Aguardando a fonte de dados…'
            if effect == 'ram_usage':
                return f'RAM em uso · {sample:.0f}%'
            if effect == 'thermometer':
                hardware, celsius = sample
                return f'{hardware} · {celsius:.0f} °C'
            return self.READY[effect]

    def _publish(self, effect, value, stop):
        with self._lock:
            if stop.is_set():
                return
            if value is None:
                self._samples.pop(effect, None)
                self._unavailable.add(effect)
            else:
                self._samples[effect] = value
                self._unavailable.discard(effect)

    def _run(self, effect, stop):
        source, interval = self.SOURCES[effect]
        while not stop.is_set():
            try:
                with source() as sample:
                    while not stop.is_set():
                        self._publish(effect, sample(), stop)
                        stop.wait(interval)
            except Exception:
                # A sessão, dispositivo padrão ou sensor pode voltar depois de desconectar.
                self._publish(effect, None, stop)
                stop.wait(3)
