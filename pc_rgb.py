"""LEDs do PC (placa-mãe e memórias) via servidor SDK do OpenRGB.

O SDK Aura do Armoury Crate não enumera dispositivos nas versões atuais,
então a integração usa o OpenRGB, que suporta o controlador Aura USB das
placas ASUS B550 e memórias DDR4 RGB (ex.: ADATA XPG Spectrix).
"""
import copy
import os
import re
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

from effects import (REQUIRED_STICKS, memory_effect_available, native_modes, openrgb_modes, software_board_effect,
                     speed_percent, uses_colour)
from fx import LEDS_PER_STICK, effect_of, frame, is_animated, led_hex, led_rgb, usage_mask

HOST = '127.0.0.1'
PORT = 6742
# Tipos do OpenRGB: 0 = placa-mãe (inclui headers ARGB), 1 = memória RAM.
TARGET_TYPES = (0, 1)
# Qualquer outro tipo (placa de vídeo, teclado, mouse, cooler…). Só entra quando pedido.
OTHER = 'other'

OPENRGB_DIRS = [r'D:\Program Files\OpenRGB', r'C:\Program Files\OpenRGB',
                os.path.expandvars(r'%LOCALAPPDATA%\Programs\OpenRGB')]

WARM = (255, 186, 107)
COLD = (205, 228, 255)
SDK_HEADER = struct.Struct('<4sIII')
SDK_VERSION = 40
SDK_RESCAN = 140
SDK_DETECTION_COMPLETE = 103
UNMAPPED_STICK = '0x77'  # endereço de fábrica das memórias ENE antes da detecção


def hex_to_rgb(hex_colour):
    return tuple(int(hex_colour[i:i+2], 16) for i in (1, 3, 5))


def white_rgb(temperature):
    """Converte temperatura Tuya (0 quente … 1000 frio) em RGB aproximado."""
    t = max(0, min(1000, temperature)) / 1000
    return tuple(round(a + (b - a) * t) for a, b in zip(WARM, COLD))


def white_hex(temperature):
    return '#%02x%02x%02x' % white_rgb(temperature)


def find_openrgb(extra=None):
    installed = [str(Path(os.environ[name]) / 'OpenRGB')
                 for name in ('ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)') if os.environ.get(name)]
    for folder in ([extra] if extra else []) + installed + OPENRGB_DIRS:
        exe = Path(folder)
        exe = exe if exe.suffix.lower() == '.exe' else exe / 'OpenRGB.exe'
        if exe.is_file():
            return str(exe)
    # PATH à mão: no Windows, shutil.which olha antes a pasta atual, de onde nunca
    # se deve abrir um programa.
    for folder in os.environ.get('PATH', '').split(os.pathsep):
        exe = Path(folder.strip('"')) / 'OpenRGB.exe'
        if exe.is_absolute() and exe.is_file():
            return str(exe)
    return None


def launch_openrgb(exe):
    """Abre o OpenRGB minimizado na bandeja, já com o servidor SDK ligado."""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
    subprocess.Popen([exe, '--server', '--startminimized'], cwd=str(Path(exe).parent),
                     creationflags=flags, close_fds=True)


def rescan_openrgb(host, port):
    """Pede nova detecção e espera a conclusão via SDK 6 do OpenRGB."""
    # O openrgb-python usa SDK 4. Negocia SDK 6 numa conexão separada
    # para receber o evento de conclusão, pois a lista é zerada ao iniciar.
    deadline = time.monotonic() + 8
    with socket.create_connection((host, port), timeout=2) as connection:
        with connection.makefile('rb') as stream:
            def receive():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('OpenRGB não concluiu a detecção.')
                connection.settimeout(remaining)
                header = stream.read(SDK_HEADER.size)
                if len(header) != SDK_HEADER.size:
                    raise OSError('OpenRGB encerrou a detecção.')
                magic, _, kind, size = SDK_HEADER.unpack(header)
                if magic != b'ORGB' or size > 65536:
                    raise OSError('Resposta inválida do OpenRGB.')
                return kind, stream.read(size)

            connection.sendall(SDK_HEADER.pack(b'ORGB', 0, SDK_VERSION, 4) + struct.pack('<I', 6))
            kind, data = receive()
            if kind != SDK_VERSION or len(data) != 4 or struct.unpack('<I', data)[0] < 6:
                return
            connection.sendall(SDK_HEADER.pack(b'ORGB', 0, SDK_RESCAN, 0))
            while receive()[0] != SDK_DETECTION_COMPLETE:
                pass


def scale(rgb, brightness):
    """Aplica brilho de 0–100% à cor; LEDs de PC não têm canal de brilho."""
    factor = max(0, min(100, brightness)) / 100
    return tuple(round(c * factor) for c in rgb)


class PcLighting:
    """Cliente simples e seguro para várias threads; reconecta quando preciso."""

    def __init__(self, host=HOST, port=PORT, types=TARGET_TYPES, client_factory=None,
                 launcher=None, wait=20, inputs=None):
        self.host, self.port, self.types = host, port, tuple(types)
        self._factory = client_factory
        self._launcher = launcher  # função sem argumentos que abre o OpenRGB
        self._wait = wait
        self._launched = 0
        self._client = None
        self._lock = threading.RLock()  # o animador consulta dispositivos dentro de _run
        self._modes = {}
        self.ram = RamAnimator(self, inputs)
        self.board = BoardAnimator(self, inputs)
        # Menos quadros: um teclado ou uma placa de vídeo lentos seguram a mesma
        # conexão usada pela animação das memórias.
        self.other = BoardAnimator(self, inputs, types=(OTHER,), label='outros dispositivos', fps=10)
        self._local = threading.local()

    @property
    def skipped(self):
        """Dispositivos sem modo compatível no último comando desta thread."""
        return getattr(self._local, 'skipped', [])

    @skipped.setter
    def skipped(self, names):
        self._local.skipped = names

    def _connect(self, launch=True):
        if self._client is None:
            factory = self._factory
            if factory is None:
                try:
                    from openrgb import OpenRGBClient
                except ImportError:
                    raise RuntimeError('Biblioteca openrgb-python não instalada.') from None
                factory = OpenRGBClient
            self._client = self._open(factory, launch)
            self._modes.clear()
        return self._client

    def _open(self, factory, launch):
        try:
            return factory(self.host, self.port, 'Controle LED')
        except (OSError, ConnectionError, TimeoutError):
            pass
        # Servidor fora do ar: abre o OpenRGB (no máximo uma vez por minuto).
        if launch and self._launcher and time.time() - self._launched > 60:
            self._launched = time.time()
            try:
                self._launcher()
            except OSError:
                self._launched = 0  # não abriu: vale tentar de novo já
            else:
                deadline = time.time() + self._wait
                while time.time() < deadline:
                    time.sleep(1)
                    try:
                        client = factory(self.host, self.port, 'Controle LED')
                    except (OSError, ConnectionError, TimeoutError):
                        continue
                    time.sleep(2)  # dá tempo de detectar memórias e placa
                    client.update()
                    return client
        raise RuntimeError('OpenRGB não está aberto. Abra o OpenRGB e ative o servidor '
                           '(aba Servidor SDK → Iniciar servidor).')

    def _disconnect(self):
        if self._client is not None:
            try:
                self._client.disconnect()
            except Exception:
                pass
        self._client = None
        self._modes.clear()

    def _targets(self, client, types=None):
        types = self.types if types is None else tuple(types)
        return [d for d in client.devices
                if int(d.type) in types or (OTHER in types and int(d.type) not in TARGET_TYPES)]

    def _run(self, action, launch=True):
        with self._lock:
            for attempt in range(2):
                try:
                    return action(self._connect(launch))
                except RuntimeError:
                    raise
                except Exception as exc:
                    # Conexão caiu (OpenRGB reiniciado etc.): tenta mais uma vez.
                    self._disconnect()
                    if attempt:
                        raise RuntimeError(f'Falha no OpenRGB: {exc}') from None

    def devices(self, types=None):
        """Lista os nomes dos dispositivos que serão controlados."""
        return self._run(lambda c: [d.name for d in self._targets(c, types)])

    def present(self, launch=False):
        """Partes que o OpenRGB está vendo: 'board', 'ram' e/ou 'other'."""
        kinds = {0: 'board', 1: 'ram'}
        return self._run(lambda c: {kinds.get(int(d.type), 'other') for d in c.devices}, launch=launch)

    def scan(self, rescan=True):
        """Pede ao OpenRGB uma nova detecção e lista tudo o que ele encontrou,
        inclusive tipos que o app não controla, com as zonas e os LEDs de cada um."""
        with self._lock:
            if rescan:
                self._connect()  # abre o OpenRGB se ele estiver fechado
                # A redetecção zera a lista e pode mudar os índices do SDK.
                self._disconnect()
                try:
                    rescan_openrgb(self.host, self.port)
                except OSError:
                    pass

            def read(client):
                if not rescan and hasattr(client, 'update'):
                    client.update()
                return [{'name': d.name, 'type': int(d.type),
                         'zones': [(z.name, len(getattr(z, 'leds', []) or []))
                                   for z in getattr(d, 'zones', []) or []]}
                        for d in client.devices]
            return self._run(read)

    def _apply_device(self, device, mode_names, colour, speed, solid=True, off=False):
        mode = solid_mode(device) if solid else pick_mode(device, mode_names)
        if mode is None and off:
            mode = pick_mode(device, ['Off'])
        if mode is None:
            raise Incompatible(f'{device.name}: nenhum modo compatível.')
        mode = copy.copy(mode)
        if getattr(mode, 'speed', None) is not None and mode.speed_min is not None:
            fraction = speed_percent(speed) / 100
            mode.speed = round(mode.speed_min + (mode.speed_max - mode.speed_min) * fraction)
        colour_mode = getattr(mode.color_mode, 'name', str(mode.color_mode))
        if colour_mode == 'MODE_SPECIFIC' and colour is not None and mode.colors_max:
            mode.colors = [colour] * mode.colors_max
        key = (mode.id, getattr(mode, 'speed', None))
        # Cor por LED no mesmo modo: só troca a cor (rápido, sem gravar na placa).
        if colour_mode != 'PER_LED' or self._modes.get(device.id) != key or device.active_mode != mode.id:
            device.set_mode(mode)
            self._modes[device.id] = key
        if colour_mode == 'PER_LED' and colour is not None:
            device.set_color(colour, fast=True)

    def set_effect(self, effect, rgb=None, speed='medium', types=None, off=False):
        types = self.types if types is None else tuple(types)
        if 0 in types:
            # Um modo de hardware substitui a animação por software da placa.
            self.board.clear()
        if OTHER in types:
            self.other.clear()
        mode_names = openrgb_modes(effect)
        animated = bool(native_modes(effect))
        attempts = 0

        def action(client):
            nonlocal attempts
            attempts += 1
            targets = self._targets(client, types)
            if not targets:
                raise RuntimeError('OpenRGB não encontrou o dispositivo. Para as memórias, '
                                   'abra o OpenRGB como administrador.')
            colour = None if rgb is None else self._colour_class()(*rgb)
            done, self.skipped, problems, failure = 0, [], [], None
            for device in targets:
                if animated and by_software(device, mode_names):
                    continue  # quem chamou anima este dispositivo em modo Direct
                try:
                    self._apply_device(device, mode_names, colour, speed, not animated, off)
                    done += 1
                except OSError:
                    raise  # conexão com o OpenRGB: reconecta e tenta de novo
                except Incompatible as exc:
                    self.skipped.append(device.name)
                    problems.append(str(exc))
                except Exception as exc:  # só este dispositivo: segue com os demais
                    failure = failure or (device.name, exc)
            if failure:
                if attempts == 1:
                    raise failure[1]  # a lista pode estar desatualizada: reconecta e repete
                raise RuntimeError(f'{failure[0]}: {failure[1]}')
            if not done and problems and len(problems) == len(targets):
                raise RuntimeError(' '.join(problems))
            return done
        return self._run(action)

    def set_rgb(self, rgb, types=None):
        return self.set_effect('static', rgb, types=types)

    def apply_selection(self, sel, types=None, sticks=None):
        """Aplica uma seleção da tela (cor, branco ou efeito) aos dispositivos.
        Memórias (tipo 1) vão para o animador; sticks = posições 1–4 (None = todos)."""
        types = self.types if types is None else tuple(types)
        result = 0
        if 1 in types:
            required = effect_of(sel) in REQUIRED_STICKS
            addresses = self.ram.resolve(sticks, refresh=required)
            if not addresses:
                raise RuntimeError('OpenRGB não encontrou as memórias. Abra o OpenRGB como administrador.')
            self.ram.set(sel, addresses)
            result += len(addresses)
        rest = tuple(t for t in types if t != 1)
        if 0 in rest and software_board_effect(effect_of(sel)):
            # Efeitos de memória sem equivalente no hardware da placa usam o
            # mesmo motor e as mesmas entradas reativas, em modo Direct.
            result += self.board.set(sel)
            rest = tuple(t for t in rest if t != 0)
        if OTHER in rest and software_board_effect(effect_of(sel)):
            result += self.other.set(sel)
            rest = tuple(t for t in rest if t != OTHER)
        if rest:
            result += self._apply_hardware(sel, rest)
        return result

    def ram_power(self, on, sticks=None, fallback=None):
        addresses = self.ram.resolve(sticks, refresh=on and effect_of(fallback or {}) in REQUIRED_STICKS)
        if not addresses:
            raise RuntimeError('OpenRGB não encontrou as memórias. Abra o OpenRGB como administrador.')
        self.ram.power(on, addresses, fallback)
        return len(addresses)

    def _apply_hardware(self, sel, types):
        level = sel.get('brightness', 100)
        if sel.get('mode') == 'white':
            return self.set_rgb(scale(white_rgb(sel.get('temperature', 500)), level), types)
        rgb = scale(hex_to_rgb(led_hex(sel)), level)
        if sel.get('mode') == 'effect':
            effect = sel.get('effect', 'static')
            result, failure = 0, None
            try:
                result = self.set_effect(effect, rgb if uses_colour(effect) else None,
                                         sel.get('speed', 'medium'), types)
            except RuntimeError as exc:
                failure = exc  # os demais ainda recebem o efeito calculado pelo app
            # Sem o modo no hardware, o app calcula o mesmo efeito em modo Direct.
            skipped = self.skipped
            for kind, animator in ((0, self.board), (OTHER, self.other)):
                if kind in types and native_modes(effect):
                    result += animator.set(sel, optional=True)
            self.skipped = skipped
            if failure:
                raise failure
            return result
        return self.set_rgb(rgb, types)

    def apply(self, hex_colour, brightness, types=None):
        return self.set_rgb(scale(hex_to_rgb(hex_colour), brightness), types)

    def apply_white(self, temperature, brightness, types=None):
        return self.set_rgb(scale(white_rgb(temperature), brightness), types)

    def off(self, types=None):
        types = self.types if types is None else tuple(types)
        result = 0
        if 1 in types:
            addresses = self.ram.resolve(None)
            self.ram.power(False, addresses)
            # Desligamento do PC: grava já, sem esperar o próximo quadro.
            self.ram._send(time.time())
            result += len(addresses)
        rest = tuple(t for t in types if t != 1)
        if rest:
            result += self.set_effect('static', (0, 0, 0), types=rest, off=True)
        return result

    def close(self):
        self.ram.stop()
        self.board.stop()
        self.other.stop()
        with self._lock:
            self._disconnect()

    def _colour_class(self):
        if self._factory is not None:
            return lambda r, g, b: (r, g, b)
        from openrgb.utils import RGBColor
        return RGBColor


class Incompatible(RuntimeError):
    """O dispositivo não tem um modo que faça o que foi pedido."""


DEVICE_KINDS = {0: 'Placa-mãe', 1: 'Memória', 2: 'Placa de vídeo', 3: 'Cooler', 4: 'Fita de LED',
                5: 'Teclado', 6: 'Mouse', 7: 'Mousepad', 8: 'Headset', 9: 'Suporte de headset',
                10: 'Controle', 11: 'Luz', 12: 'Caixa de som', 13: 'Virtual', 14: 'Armazenamento',
                15: 'Gabinete', 16: 'Microfone', 17: 'Acessório', 18: 'Teclado numérico'}


def part_missing(part, present, seen):
    """A parte não existe neste PC? Só responde sim quando o OpenRGB já listou algo
    e ela nunca apareceu: hardware conhecido que sumiu precisa gerar aviso. Os outros
    dispositivos (teclado, mouse…) são removíveis, então a ausência deles é normal."""
    return bool(present) and part not in present and (part == 'other' or part not in seen)


NO_RAM = 'Nenhuma memória RGB encontrada. Se este PC tem, abra o OpenRGB como administrador.'


def describe_devices(found, other=False):
    """Texto curto para a tela a partir do resultado de PcLighting.scan()."""
    if not found:
        return 'O OpenRGB não encontrou nenhum dispositivo RGB. Abra o OpenRGB como administrador.'
    groups = {}  # dispositivos iguais (ex.: 4 pentes) aparecem numa linha só
    for item in found:
        key = (item['type'], item['name'], tuple(item['zones']))
        groups[key] = groups.get(key, 0) + 1
    lines = []
    for (kind, name, zones), count in groups.items():
        line = f'• {DEVICE_KINDS.get(kind, "Outro")}: {name}'
        if count > 1:
            line += f' ×{count}'
        if kind not in TARGET_TYPES and not other:
            line += ' · não controlado pelo app'
        if len(zones) > 1:  # uma zona só não acrescenta informação
            for zone, leds in zones:
                line += f'\n    {zone}: ' + (f'{leds} LEDs' if leds else 'sem LEDs configurados')
        lines.append(line)
    if any(not leds for item in found for _, leds in item['zones']):
        lines.append('Zona sem LEDs: ajuste o tamanho dela no OpenRGB (Resize zone).')
    if not any(item['type'] == 1 for item in found):
        lines.append(NO_RAM)
    return 'Encontrados:\n' + '\n'.join(lines)


def stick_address(device):
    """Endereço do pente no barramento (ex.: '0x70'), estável entre reinícios."""
    location = getattr(getattr(device, 'metadata', None), 'location', '') or ''
    match = re.search(r'0x[0-9a-fA-F]+', location)
    return match.group(0).lower() if match else location or str(getattr(device, 'id', ''))


def stick_colours(sticks, ordered, t, led=False, inputs=None, detected=None, led_counts=None):
    """{endereço: [rgb por LED]}: pentes com a mesma seleção (grupo) animam juntos,
    na ordem de `ordered`. sticks: endereço → {'sel', 'on', 'group'}.
    led=True: cores ajustadas para o LED (a prévia usa as da tela)."""
    out, groups = {}, {}
    counts = led_counts or {}
    for a in ordered:
        st = sticks.get(a)
        if st is None:
            continue
        if not st['on']:
            out[a] = [(0, 0, 0)] * counts.get(a, LEDS_PER_STICK)
        else:
            groups.setdefault(st['group'], []).append(a)
    if detected is None:
        detected = len(ordered)
    for members in groups.values():
        sel = sticks[members[0]]['sel']
        effect = effect_of(sel)
        sizes = [counts.get(a, LEDS_PER_STICK) for a in members]
        if memory_effect_available(effect, detected, len(members)):
            palette = sel.get('led_colours') or {}
            rows = frame(sel, t, sticks=len(members), leds=sizes, inputs=inputs,
                         palettes=[palette.get(a) or () for a in members] if palette else None)
        else:
            rows = [[(0, 0, 0)] * size for size in sizes]
        if sel.get('ram_usage'):
            rows = usage_mask(rows, (inputs or {}).get('ram_usage'))
        for a, row in zip(members, rows):
            if led and (sel.get('ram_usage') or effect in REQUIRED_STICKS or effect in ('matrix', 'audio', 'screen')):
                # A animação usa a base como origem, mas o pente enumera seus LEDs pelo topo.
                row = reversed(row)
            out[a] = [led_rgb(sel, rgb) for rgb in row] if led else row
    return out


def board_colours(sel, t, led_count=LEDS_PER_STICK, inputs=None, led=False):
    """Cores de uma zona da placa, na ordem informada pelo OpenRGB.

    No Equalizador, a placa resume as quatro bandas pelo pico; as memórias
    continuam mostrando uma banda por pente. Ambos recebem o mesmo `inputs`.
    """
    if effect_of(sel) == 'audio' and inputs:
        bands = inputs.get('audio') or ()
        if bands:
            inputs = dict(inputs, audio=(max(bands),) * 4)
    row = frame(sel, t, sticks=1, leds=led_count, inputs=inputs)[0]
    return [led_rgb(sel, rgb) for rgb in row] if led else row


class BoardAnimator:
    """Saída por software para os LEDs endereçáveis da placa-mãe ou de outros tipos."""

    FPS = 30
    TROUBLE_PAUSE = 30
    autostart = True

    def __init__(self, pc, inputs=None, types=(0,), label='a placa-mãe', fps=None):
        self.pc = pc
        self.types, self.label = tuple(types), label
        self.FPS = fps or self.FPS
        self._trouble = {}  # dispositivo com erro → instante em que volta a receber quadros
        self.skipped = []  # nomes sem o modo Direct, que não recebem efeitos por software
        self.inputs = inputs
        self.led_counts = {}
        self.known = []
        self.sel = None
        self.on = False
        self._dirty = False
        self._cond = threading.Condition()
        self._stop = False
        self._error_until = 0
        self._thread = None

    def _inventory(self, devices, sel=None):
        native = native_modes(effect_of(sel or self.sel or {}))
        self.known = []
        self.led_counts = {}
        self.skipped = []
        for device in devices:
            leds = getattr(device, 'leds', None)
            if leds is not None and not leds:
                continue  # header ARGB presente, mas sem posições: não é um destino
            if native and pick_mode(device, native) is not None:
                continue  # efeito clássico que o próprio hardware executa
            if pick_mode(device, DIRECT_MODES) is None:
                self.skipped.append(device.name)
                continue
            self.known.append(device.id)
            self.led_counts[device.id] = len(leds) if leds is not None else LEDS_PER_STICK
        return list(self.known)

    def addresses(self, refresh=False, launch=True, sel=None):
        def read(client):
            if refresh:
                client.update()
            return self._inventory(self.pc._targets(client, self.types), sel)
        return self.pc._run(read, launch=launch)

    def set(self, sel, optional=False):
        addresses = self.addresses(sel=sel)
        if not addresses:
            if optional:
                return 0
            if self.skipped:
                raise RuntimeError('Este efeito precisa do modo Direct, que não existe em: '
                                   + ', '.join(self.skipped) + '.')
            raise RuntimeError(f'OpenRGB não encontrou {self.label} com LEDs endereçáveis.')
        self.pc.skipped = list(self.skipped)
        with self._cond:
            self.sel, self.on = dict(sel), True
            self._touch()
        return len(addresses)

    def restore(self, sel):
        """Retoma um efeito salvo sem esperar uma nova escolha na janela."""
        with self._cond:
            self.sel, self.on = dict(sel), True
            self._touch()

    def selection(self):
        with self._cond:
            return dict(self.sel) if self.sel is not None and self.on else None

    def clear(self):
        # Não apaga nem escreve no hardware: apenas entrega o controle ao modo
        # solicitado pelo comando que chamou clear().
        with self._cond:
            self.sel, self.on = None, False
            self._dirty = False
            self._cond.notify_all()

    def stop(self):
        with self._cond:
            self._stop = True
            self._cond.notify_all()

    def _touch(self):
        self._dirty = True
        self._cond.notify_all()
        if self.autostart and (self._thread is None or not self._thread.is_alive()):
            self._stop = False
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def preview(self, sel, t):
        with self._cond:
            count = next(iter(self.led_counts.values()), LEDS_PER_STICK)
        samples = self.inputs() if self.inputs is not None else None
        return board_colours(sel, t, count, samples)

    def _animated(self):
        return self.on and self.sel is not None and is_animated(self.sel)

    def _loop(self):
        while True:
            with self._cond:
                if self._stop:
                    return
                if not self._dirty and not self._animated():
                    self._cond.wait(1.0)
                    continue
                self._dirty = False
            if time.time() < self._error_until:
                time.sleep(0.5)
                continue
            try:
                self._send(time.time())
            except Exception:
                with self._cond:
                    self._error_until = time.time() + 3
                    self._dirty = True
            time.sleep(1 / self.FPS)

    def _send(self, t):
        with self._cond:
            if self.sel is None:
                return
        colour_cls = self.pc._colour_class()

        def action(client):
            devices = self.pc._targets(client, self.types)
            self._inventory(devices)
            if devices and not self.known and native_modes(effect_of(self.sel or {})):
                self.clear()  # restaurado ao abrir, mas o hardware já faz sozinho
                return
            devices = [device for device in devices if device.id in self.known]
            with self._cond:
                if self.sel is None:
                    return
                sel = dict(self.sel)
                on = self.on
            failure = None
            for device in devices:
                if self._trouble.get(device.id, t) > t:
                    continue
                count = self.led_counts.get(device.id, LEDS_PER_STICK)
                samples = self.inputs() if self.inputs is not None else None
                rgbs = (board_colours(sel, t, count, samples, led=True) if on
                        else [(0, 0, 0)] * count)
                try:
                    if self.pc._modes.get(device.id) != 'direct-board-sw':
                        device.set_mode(pick_mode(device, DIRECT_MODES))
                        self.pc._modes[device.id] = 'direct-board-sw'
                    device.set_colors([colour_cls(*(round(c) for c in rgb)) for rgb in rgbs], fast=True)
                    self._trouble.pop(device.id, None)
                except OSError:
                    raise
                except Exception as exc:
                    # Primeira falha: reconecta (a lista pode ter mudado). Se repetir,
                    # só este dispositivo descansa; os demais seguem animando.
                    if device.id in self._trouble:
                        self._trouble[device.id] = t + self.TROUBLE_PAUSE
                    else:
                        self._trouble[device.id] = t
                        failure = exc
            if failure:
                raise failure
        self.pc._run(action)


class RamAnimator:
    """Controla cada pente de memória separadamente, em modo Direct.

    Cada pente recebe uma seleção (cor, branco ou efeito) ou fica desligado.
    Pentes com a mesma seleção formam um grupo, e o efeito do grupo percorre
    os pentes na ordem escolhida (1 → 4), num relógio único: fica sincronizado.
    """
    FPS = 30

    def __init__(self, pc, inputs=None):
        self.pc = pc
        self.inputs = inputs
        self.led_counts = {}
        self.order = []          # endereços na ordem da pessoa (posição 1, 2, 3, 4)
        self.sticks = {}         # endereço → {'sel': {...}, 'on': bool, 'group': int}
        self._group = 0
        self._flash = {}         # endereço → instante em que termina o "piscar"
        self._dirty = True
        self._cond = threading.Condition()
        self._stop = False
        self._error_until = 0
        self._thread = None
        self._scan_on_restore = False

    # ---- estado
    def addresses(self, refresh=False, launch=True):
        """Endereços detectados, na ordem escolhida (os novos vão para o fim)."""
        def read(client):
            if refresh:
                before = [(d.id, stick_address(d), int(d.type)) for d in client.devices]
                client.update()
                after = [(d.id, stick_address(d), int(d.type)) for d in client.devices]
                if before != after:
                    self.pc._modes.clear()
            previous = self.led_counts
            found = self._inventory(self.pc._targets(client, (1,)))
            with self._cond:
                if previous != self.led_counts and self.sticks:
                    self._touch()
            return found
        return self.pc._run(read, launch=launch)

    def resolve(self, positions, refresh=False):
        """Posições 1–4 → endereços; None = todos."""
        ordered = self.addresses(refresh=refresh)
        if positions is None:
            return ordered
        return [ordered[p - 1] for p in sorted(set(positions)) if 0 < p <= len(ordered)]

    def set(self, sel, addresses):
        with self._cond:
            self._check_count(sel, len(addresses))
            self._group += 1
            for a in addresses:
                self.sticks[a] = {'sel': dict(sel), 'on': True, 'group': self._group}
            self._touch()

    def power(self, on, addresses, fallback=None):
        with self._cond:
            if on and fallback and effect_of(fallback) in REQUIRED_STICKS:
                if any(a not in self.sticks for a in addresses):
                    self.set(fallback, addresses)
                    return
            if on:
                for a in addresses:
                    if a in self.sticks:
                        self._check_count(self.sticks[a]['sel'])
            for a in addresses:
                st = self.sticks.get(a)
                if st is None:
                    if not on or fallback is None:
                        self.sticks[a] = {'sel': dict(fallback or {}), 'on': on, 'group': 0}
                        continue
                    self._group += 1
                    st = self.sticks[a] = {'sel': dict(fallback), 'on': True, 'group': self._group}
                st['on'] = on
            self._touch()

    def _check_count(self, sel, selected=None):
        effect = effect_of(sel)
        if not memory_effect_available(effect, len(self.known), selected):
            required = REQUIRED_STICKS[effect]
            suffix = ' e selecionados' if selected is not None else ''
            raise RuntimeError(f'Este efeito requer {required} pentes detectados{suffix}.')

    solo = None  # calibração: só este pente aceso (branco), os outros apagados

    def set_solo(self, address, fallback=None):
        """Acende só um pente. Ao terminar (None), pentes que o app ainda não
        controlava recebem a seleção `fallback` em vez de ficarem apagados."""
        with self._cond:
            if address is None and fallback is not None:
                missing = [a for a in self.known if a not in self.sticks]
                if missing:
                    self._group += 1
                    for a in missing:
                        self.sticks[a] = {'sel': dict(fallback), 'on': True, 'group': self._group}
            self.solo = address
            self._touch()

    def position_states(self):
        """[ligado?] por posição 1–N, na ordem escolhida."""
        with self._cond:
            return [self.sticks.get(a, {'on': True})['on'] for a in self.known]

    def identify(self, address, seconds=2.0):
        with self._cond:
            self._flash[address] = time.time() + seconds
            self._touch()

    def snapshot(self):
        with self._cond:
            return {a: {'sel': dict(s['sel']), 'on': s['on'], 'group': s['group']}
                    for a, s in self.sticks.items()}

    def restore(self, data):
        with self._cond:
            self.sticks = {a: {'sel': dict(s.get('sel') or {}), 'on': bool(s.get('on', True)),
                               'group': int(s.get('group', 0))} for a, s in (data or {}).items()}
            self._group = max([s['group'] for s in self.sticks.values()] + [0])
            self._scan_on_restore = bool(self.sticks)
            self._touch()

    autostart = True  # testes desligam o laço e chamam _send direto

    def _touch(self):
        self._dirty = True
        self._cond.notify_all()
        if self.autostart and (self._thread is None or not self._thread.is_alive()):
            self._stop = False
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self):
        with self._cond:
            self._stop = True
            self._cond.notify_all()

    # ---- cálculo (puro, testável)
    def colours(self, t, ordered):
        """{endereço: [rgb por LED]} para o instante t."""
        if self.solo is not None:
            return {a: [(255, 255, 255) if a == self.solo else (0, 0, 0)] * self.led_counts.get(a, LEDS_PER_STICK)
                    for a in ordered}
        samples = self.inputs() if self.inputs is not None else None
        out = stick_colours(self.sticks, ordered, t, led=True, inputs=samples, led_counts=self.led_counts)
        for a, until in list(self._flash.items()):
            if until > t:
                on = int((until - t) * 6) % 2 == 0
                out[a] = [(255, 255, 255) if on else (0, 0, 0)] * self.led_counts.get(a, LEDS_PER_STICK)
            else:
                del self._flash[a]
                self._dirty = True  # volta ao estado normal do pente
        return out

    def _animated(self, now):
        if self.solo is not None:
            return False
        if any(until > now for until in self._flash.values()):
            return True
        return any(s['on'] and is_animated(s['sel']) for s in self.sticks.values())

    # ---- laço
    def _loop(self):
        while True:
            with self._cond:
                if self._stop:
                    return
                now = time.time()
                if not self._dirty and not self._animated(now):
                    self._cond.wait(1.0)
                    continue
                self._dirty = False
            if time.time() < self._error_until:
                time.sleep(0.5)
                continue
            try:
                with self._cond:
                    scan = self._scan_on_restore
                    self._scan_on_restore = False
                self._send(time.time(), scan)
            except Exception:
                self._error_until = time.time() + 3  # OpenRGB fora: tenta de novo depois
                self._dirty = True
            time.sleep(1 / self.FPS)

    def _send(self, t, scan=False):
        colour_cls = self.pc._colour_class()

        def action(client):
            nonlocal scan
            sticks = self.pc._targets(client, (1,))
            if self._incomplete(sticks, scan, t):
                scan = False
                self._last_rescan = t
                # A redetecção pode mudar os índices do SDK, inclusive o da placa.
                self.pc._disconnect()
                try:
                    rescan_openrgb(self.pc.host, self.pc.port)
                except OSError:
                    pass
                sticks = self.pc._targets(self.pc._connect(), (1,))
            devices = {stick_address(d): d for d in sticks}
            ordered = self._inventory(sticks)
            with self._cond:
                frame_colours = self.colours(t, ordered)
            for a, rgbs in frame_colours.items():
                d = devices.get(a)
                if d is None or not rgbs:
                    continue
                if self.pc._modes.get(d.id) != 'direct-sw':
                    direct = pick_mode(d, DIRECT_MODES)
                    if direct is None:
                        continue
                    d.set_mode(direct)
                    self.pc._modes[d.id] = 'direct-sw'
                d.set_colors([colour_cls(*(round(c) for c in rgb)) for rgb in rgbs], fast=True)
        self.pc._run(action)

    RESCAN_INTERVAL = 60
    _last_rescan = float('-inf')

    def _incomplete(self, sticks, restoring, t):
        """Pede redetecção quando o OpenRGB não separou todos os pentes.

        As memórias ENE ligam todas em 0x77 e o OpenRGB muda cada uma para um
        endereço próprio; se a detecção roda cedo (boot, volta da suspensão),
        sobra um pente em 0x77 e os outros somem da lista."""
        addresses = {stick_address(d) for d in sticks}
        if restoring:
            return not sticks or UNMAPPED_STICK in addresses or len(addresses) < len(set(self.order))
        # Em uso: só o sinal inequívoco (0x77), no máximo uma vez por minuto.
        return UNMAPPED_STICK in addresses and t - self._last_rescan >= self.RESCAN_INTERVAL

    def _inventory(self, devices):
        self.led_counts = {stick_address(device): len(device.leds) if hasattr(device, 'leds') else LEDS_PER_STICK
                           for device in devices}
        return self.order_known(self.led_counts)

    def order_known(self, found):
        detected = set(found)
        known = [a for a in dict.fromkeys(self.order) if a in detected]
        self.known = known + sorted(detected.difference(known))
        return list(self.known)

    known = []  # últimos endereços vistos, na ordem escolhida


def by_software(device, native):
    """O dispositivo não tem o efeito no hardware, mas aceita cores quadro a quadro?"""
    leds = getattr(device, 'leds', None)
    return (pick_mode(device, native) is None and pick_mode(device, DIRECT_MODES) is not None
            and (leds is None or bool(leds)))


# Modo de cor por LED controlado pelo programa; algumas marcas o chamam de Custom.
DIRECT_MODES = ['Direct', 'Custom']


def solid_mode(device):
    """Modo de cor fixa, com os nomes usados por marcas diferentes. Só serve um modo
    que receba a cor: um "On" de cor própria acenderia o dispositivo ao desligar."""
    for name in ('Direct', 'Static', 'Custom', 'Solid Color', 'Solid', 'On'):
        mode = pick_mode(device, [name])
        if mode is not None and getattr(mode.color_mode, 'name', str(mode.color_mode)) in ('PER_LED', 'MODE_SPECIFIC'):
            return mode
    return None


def pick_mode(device, names):
    modes = getattr(device, 'modes', None) or []
    for name in names:
        for mode in modes:
            if mode.name.lower() == name.lower():
                return mode
    return None
