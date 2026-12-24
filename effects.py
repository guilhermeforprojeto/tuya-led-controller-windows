"""Efeitos predefinidos: cenas Tuya (scene_data_v2) e modos de hardware do OpenRGB."""
import colorsys
import math

# chave, nome na tela, usa a cor escolhida, modos OpenRGB em ordem de preferência
EFFECTS = [
    ('static', 'Estático', True, ['Direct', 'Static']),
    ('breathing', 'Respirar', True, ['Breathing', 'Pulse']),
    ('flashing', 'Piscar', True, ['Flashing', 'Strobe', 'Blink']),
    ('rainbow', 'Arco-íris', False, ['Rainbow', 'Rainbow Wave', 'Spectrum Cycle', 'Color Cycle']),
    ('cycle', 'Ciclo de cores', False, ['Spectrum Cycle', 'Color Cycle', 'Rainbow', 'Rainbow Wave']),
    ('chase', 'Perseguição', True, ['Chase Fade', 'Chase']),
    ('flicker', 'Cintilar', False, ['Random Flicker', 'Flashing']),
]
BY_KEY = {e[0]: e for e in EFFECTS}

FLUID_EFFECTS = [
    ('aurora', 'Aurora / Nebulosa', False, []),
    ('cotton_candy', 'Algodão-doce', False, []),
    ('sunset', 'Pôr do sol neon', False, []),
    ('bioluminescence', 'Mar profundo', False, []),
    ('opal', 'Opala', False, []),
    ('moon_tide', 'Maré lunar', False, []),
    ('amber', 'Âmbar e mel', False, []),
    ('jade', 'Jardim de jade', False, []),
    ('twilight', 'Crepúsculo', False, []),
]

FOUR_STICK_EFFECTS = [
    ('brick_breaker', 'Quebra-blocos', False, []),
    ('teleport', 'Teletransporte', False, []),
    ('voltage', 'Tensão', False, []),
    ('countdown', 'Contagem regressiva', False, []),
    ('rhythm', 'Ritmo', False, []),
    ('visor', 'Visor', False, []),
    ('radar', 'Radar', False, []),
    ('flame', 'Chama', False, []),
    ('plasma', 'Plasma', False, []),
    ('spiral', 'Espiral', False, []),
    ('water_ripples', 'Ondas de água', False, []),
    ('realistic_fire', 'Fogo realista', False, []),
    ('led_static', 'Por LED Estático', False, []),
    ('led_breath', 'Por LED Respiração', False, []),
]

MEMORY_EFFECTS = [
    *FLUID_EFFECTS,
    ('screen', 'Ambilight · Tela', False, []),
    ('audio', 'Equalizador · Áudio', False, []),
    ('thermometer', 'Termômetro · CPU/GPU', False, []),
    ('cyberpunk', 'Cyberpunk', False, []),
    ('stars', 'Noite estrelada', False, []),
    ('matrix', 'Matrix · Chuva digital', True, []),
    ('fire', 'Fogo / Lava', False, []),
    *FOUR_STICK_EFFECTS,
]
REACTIVE_EFFECTS = frozenset(('screen', 'audio', 'thermometer'))
PER_LED_EFFECTS = frozenset(('led_static', 'led_breath'))
STILL_EFFECTS = frozenset(('static', 'led_static'))
REQUIRED_STICKS = {key: 4 for key, *_ in FOUR_STICK_EFFECTS}

# Destinos no Geral. A fita aceita somente as cenas Tuya; a placa recebe os
# efeitos clássicos por hardware e os demais por software, exceto os que foram
# desenhados para a geometria específica de quatro pentes. Os outros dispositivos do
# OpenRGB (GPU, teclado…) seguem as regras da placa.
DESTINATIONS = ('ram', 'board', 'strip', 'other')
STRIP_EFFECT_KEYS = frozenset(key for key, *_ in EFFECTS)
BOARD_SOFTWARE_EFFECTS = frozenset(key for key, *_ in MEMORY_EFFECTS) - frozenset(REQUIRED_STICKS)


def compatible_destinations(effect):
    allowed = set(DESTINATIONS)
    if effect in REQUIRED_STICKS:
        allowed -= {'board', 'other'}
    if effect not in STRIP_EFFECT_KEYS:
        allowed.discard('strip')
    return tuple(destination for destination in DESTINATIONS if destination in allowed)


def effect_destinations(effect, selected=None):
    """Filtra a seleção múltipla do Geral pela compatibilidade do efeito."""
    if selected is None:
        selected = DESTINATIONS
    if isinstance(selected, str):
        selected = selected.split(',')
    selected = set(selected)
    return tuple(destination for destination in compatible_destinations(effect)
                 if destination in selected)


def software_board_effect(effect):
    return effect in BOARD_SOFTWARE_EFFECTS


def route_destinations(parts, selection, selected):
    """No Geral, um efeito só alcança os destinos marcados e compatíveis."""
    if selection.get('mode') != 'effect':
        return tuple(parts)
    chosen = effect_destinations(selection.get('effect', 'static'), selected)
    return tuple(part for part in parts if part in chosen)


def memory_effect_available(effect, detected, selected=None):
    required = REQUIRED_STICKS.get(effect)
    return required is None or (detected == required and (selected is None or selected == required))

SPEEDS = [('slow', 'Lenta'), ('medium', 'Média'), ('fast', 'Rápida')]
LEGACY_SPEEDS = {'slow': 0, 'medium': 50, 'fast': 100}


def speed_percent(speed):
    """Normaliza a velocidade, inclusive seleções e perfis de versões anteriores."""
    if isinstance(speed, str) and speed in LEGACY_SPEEDS:
        return LEGACY_SPEEDS[speed]
    try:
        value = float(speed)
    except (TypeError, ValueError):
        return 50
    return max(0, min(100, round(value))) if math.isfinite(value) else 50

# Atalhos do menu da bandeja.
QUICK_COLOURS = [('Vermelho', '#ff0000'), ('Laranja', '#ff6a00'), ('Amarelo', '#ffd000'),
                 ('Verde', '#00ff40'), ('Ciano', '#00e5ff'), ('Azul', '#0040ff'),
                 ('Roxo', '#a020f0'), ('Rosa', '#ff2a9d')]
QUICK_BRIGHTNESS = [10, 25, 50, 75, 100]

RAINBOW_HUES =[0, 30, 60, 120, 180, 240, 280, 320]
FLICKER_HUES = [200, 20, 300, 90, 0, 260, 160, 45]


def uses_colour(effect):
    return BY_KEY.get(effect, BY_KEY['static'])[2]


def openrgb_modes(effect):
    return BY_KEY.get(effect, BY_KEY['static'])[3]


def native_modes(effect):
    """Modos de hardware de um efeito clássico animado; vazio para os demais."""
    return openrgb_modes(effect) if effect in STRIP_EFFECT_KEYS and effect != 'static' else []


def hex_to_hs(hex_colour):
    rgb = tuple(int(hex_colour[i:i+2], 16) / 255 for i in (1, 3, 5))
    h, s, _ = colorsys.rgb_to_hsv(*rgb)
    return round(h * 360), round(s * 1000)


def _durations(speed, factor=1.0):
    """Tuya: 0–100, menor = mais rápido."""
    fraction = speed_percent(speed) / 100
    value = round((85 - 70 * fraction) * factor)
    return max(1, min(100, value))


def _unit(mode, duration, h, s, v):
    return {'unit_change_mode': mode, 'unit_switch_duration': duration,
            'unit_gradient_duration': duration, 'h': h, 's': s, 'v': v,
            'bright': 0, 'temperature': 0}


def tuya_scene(effect, hex_colour, brightness, speed):
    """Monta o valor de scene_data_v2 para a fita (efeitos não estáticos)."""
    v = max(10, min(1000, round(brightness * 10)))
    h, s = hex_to_hs(hex_colour)
    d = _durations(speed)
    if effect == 'breathing':
        units = [_unit('gradient', d, h, s, v), _unit('gradient', d, h, s, 10)]
    elif effect == 'flashing':
        fast = max(1, d // 3)
        units = [_unit('jump', fast, h, s, v), _unit('jump', fast, h, s, 0)]
    elif effect == 'rainbow':
        units = [_unit('jump', d, hue, 1000, v) for hue in RAINBOW_HUES]
    elif effect == 'cycle':
        slow = _durations(speed, 1.15)
        units = [_unit('gradient', slow, hue, 1000, v) for hue in RAINBOW_HUES]
    elif effect == 'chase':
        other = (h + 180) % 360
        units = [_unit('gradient', d, h, s, v), _unit('gradient', d, other, s, v)]
    elif effect == 'flicker':
        fast = max(1, d // 4)
        units = [_unit('jump', fast, hue, 1000, v) for hue in FLICKER_HUES]
    else:
        raise ValueError(f'Efeito desconhecido: {effect}')
    number = [e[0] for e in EFFECTS].index(effect) + 1  # 1–8
    # A Tuya exige objeto JSON aqui (texto dá "1104: type is incorrect").
    return {'scene_num': number, 'scene_units': units}
