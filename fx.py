"""Motor de efeitos por software: a cor de cada LED num instante t.

Um único relógio para tudo: as memórias (vários pentes em ordem), a prévia da
janela e o ícone da bandeja usam a mesma função, então mostram o mesmo efeito
no mesmo ritmo. Os efeitos andam na ordem dos pentes (1 → 2 → 3 → 4).
"""
import colorsys
import math

from effects import (MEMORY_EFFECTS, PER_LED_EFFECTS, REACTIVE_EFFECTS, REQUIRED_STICKS,
                     STILL_EFFECTS, memory_effect_available, speed_percent)

LEDS_PER_STICK = 5
WARM = (255, 186, 107)
COLD = (205, 228, 255)

# Duração de um ciclo, em segundos, por velocidade.
PERIOD = {'slow': 4.0, 'medium': 2.4, 'fast': 1.2}
MEMORY_KEYS = frozenset(key for key, *_ in MEMORY_EFFECTS)
ANIMATED = ({'breathing', 'flashing', 'rainbow', 'cycle', 'chase', 'flicker'} | MEMORY_KEYS) - STILL_EFFECTS

AURORA = ((0, 225, 245), (20, 75, 255), (126, 31, 247), (241, 35, 165))
COTTON = ((152, 211, 255), (205, 181, 255), (255, 163, 208), (255, 207, 229))
SUNSET = ((255, 124, 12), (255, 36, 102), (202, 12, 132), (63, 12, 148))
OPAL = ((112, 195, 209), (170, 167, 238), (241, 167, 186), (239, 214, 169))
TWILIGHT = ((6, 14, 49), (57, 25, 96), (162, 50, 84), (224, 114, 39), (51, 30, 88))
PLASMA = ((28, 10, 104), (139, 41, 216), (249, 68, 141), (23, 211, 203))
VORTEX = ((20, 37, 124), (38, 221, 203), (232, 64, 182), (111, 49, 234))
# Cada quadro tem quatro colunas (pentes) e cinco linhas (LEDs de baixo para cima).
BRICK_TARGETS = ((1, 3), (3, 3), (0, 3), (2, 3), (3, 4), (1, 4), (2, 4), (0, 4))
PADDLE_LANDINGS = (0.4, 2.8, 1.9, 0.25, 2.65, 0.8, 2.3, 1.4, 0.4)


def hex_to_rgb(hex_colour):
    return tuple(int(hex_colour[i:i+2], 16) for i in (1, 3, 5))


def rgb_to_hex(rgb):
    return '#%02x%02x%02x' % tuple(max(0, min(255, round(c))) for c in rgb)


def _scale(rgb, k):
    return tuple(c * k for c in rgb)


def _pure_hue(h):
    return tuple(c * 255 for c in colorsys.hsv_to_rgb(h % 1, 1, 1))


def _noise(i, step):
    """Pseudoaleatório estável (mesmo valor para o mesmo LED e passo)."""
    x = math.sin(i * 12.9898 + step * 78.233) * 43758.5453
    return x - math.floor(x)


def _mix(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def _palette(colours, phase):
    index = (phase % 1) * len(colours)
    start = int(index)
    weight = index - start
    return _mix(colours[start], colours[(start + 1) % len(colours)],
                weight * weight * (3 - 2 * weight))


def _wave(phase):
    return (1 - math.cos(math.tau * phase)) / 2


def _period(speed):
    value = speed_percent(speed) / 50
    if value < 1:
        return PERIOD['slow'] + (PERIOD['medium'] - PERIOD['slow']) * value
    return PERIOD['medium'] + (PERIOD['fast'] - PERIOD['medium']) * (value - 1)


def _brick_breaker(clock, led_counts):
    """Trajetória original em loop, com rebatidas e blocos que somem ao contato."""
    scene = (clock * 1.65) % (len(BRICK_TARGETS) + 1)
    shot = int(scene)
    progress = scene - shot
    paddle = PADDLE_LANDINGS[-1]
    ball_x, ball_y = paddle, 0.85
    if shot < len(BRICK_TARGETS):
        target_x, target_y = BRICK_TARGETS[shot]
        start, finish = PADDLE_LANDINGS[shot:shot + 2]
        paddle = start + (finish - start) * progress * progress * (3 - 2 * progress)
        if progress < 0.5:
            ball_x = start + (target_x - start) * (progress * 2)
        else:
            ball_x = target_x + (finish - target_x) * (progress * 2 - 1)
        ball_y += (target_y - ball_y) * (1 - abs(1 - progress * 2))

    board = []
    for column, leds in enumerate(led_counts):
        row = []
        for led in range(leds):
            y = led * 4 / max(1, leds - 1)
            rgb = (4, 9, 27)
            for hit, (x, brick_y) in enumerate(BRICK_TARGETS):
                if x != column:
                    continue
                brick = (64, 205, 190) if brick_y == 3 else (237, 83, 172)
                visibility = 1 if shot < hit else 0
                if shot == hit:
                    visibility = min(1, max(0, (0.64 - progress) / 0.14))
                elif shot == len(BRICK_TARGETS):
                    visibility = progress * progress * (3 - 2 * progress)
                rgb = _mix(rgb, brick, visibility * max(0, 1 - abs(y - brick_y)))
            if led == 0:
                rgb = _mix(rgb, (85, 114, 255), max(0, 1 - abs(column - paddle) / 1.15))
            if shot < len(BRICK_TARGETS):
                distance = math.hypot(column - ball_x, y - ball_y)
                rgb = _mix(rgb, (255, 245, 200), max(0, 1 - distance / 1.12))
            row.append(rgb)
        board.append(row)
    return board


def _clamp(value):
    return min(1, max(0, value))


def _four_stick_colour(effect, clock, x, y, stick):
    if effect == 'teleport':
        instant = clock * 2.3
        jump = int(instant)
        phase = instant % 1
        destination = (0, 2, 1, 3)[jump % 4]
        previous = (0, 2, 1, 3)[(jump - 1) % 4]
        glow = (1 - _clamp(phase * 3)) * 0.35 if stick == previous else 0.0
        if stick == destination:
            glow = (0.55 + 0.45 * _wave(y * 0.36 - phase)) * (1 - 0.65 * phase)
        return _mix((3, 9, 29), (86, 192, 255), glow)
    if effect == 'voltage':
        sweep = (clock * 0.92) % 1
        arc = 0.5 + 0.30 * math.sin(math.tau * (x * 0.94 - clock * 1.18))
        arc += 0.09 * math.sin(math.tau * (x * 2.7 + clock * 0.9))
        field = _wave(x * 0.5 - sweep) * _clamp(1 - abs(y - arc) * 2.45)
        return _mix((8, 15, 47), _mix((57, 111, 255), (235, 250, 255), field ** 2), field)
    if effect == 'countdown':
        progress = (clock / 3.4) % 1
        units = 4 * (progress / 0.32 if progress < 0.32 else (1 - progress) / 0.68)
        filled = _clamp((units - stick - y) * 4 + 0.8)
        colour = _mix((25, 222, 155), (255, 102, 53), 1 - units / 4)
        return _mix((5, 15, 26), colour, filled)
    if effect == 'rhythm':
        beat = clock * 2.12 - x * 0.30 - y * 0.11
        kick = _wave(beat) ** 7
        echo = 0.40 * _wave(beat * 2 + 0.16) ** 11
        return _mix((22, 7, 53), _mix((104, 94, 241), (255, 92, 163), y), _clamp(kick + echo))
    if effect == 'visor':
        sweep = (clock * 0.82) % 1
        head = _wave(sweep)
        tail = _wave(sweep - 0.13)
        trail = max(math.exp(-abs(x - head) * 8.7), 0.44 * math.exp(-abs(x - tail) * 5.4))
        return _mix((20, 3, 12), (255, 35, 64), trail * (0.8 + 0.2 * _wave(y)))
    if effect == 'radar':
        dx, dy = x - 0.5, (y - 0.5) * 0.87
        radius = math.hypot(dx, dy)
        angle = math.atan2(dy, dx) / math.tau
        trail = (clock * 0.62 - angle) % 1
        sweep = max(0, 1 - trail * 3.7) ** 1.6
        ring = 0.13 * _wave(radius * 3.9) ** 4
        return _mix((3, 20, 18), (45, 245, 172), _clamp(sweep + ring))
    if effect == 'flame':
        wave = _wave(clock * 1.25 - y * 0.93 - x * 0.21)
        warmth = _clamp(0.84 - 0.81 * y + 0.20 * wave)
        return _mix((24, 3, 3), _mix((236, 42, 9), (255, 219, 94), warmth ** 2), 0.18 + 0.82 * warmth)
    if effect == 'plasma':
        flow = 0.34 * _wave(x * 1.3 + clock / 3.3)
        flow += 0.36 * _wave(y * 1.25 - clock / 2.7)
        flow += 0.25 * _wave((x + y) * 0.7 + clock / 4.6)
        return _palette(PLASMA, flow + clock / 17)
    if effect == 'spiral':
        dx, dy = x - 0.5, y - 0.5
        radius = math.hypot(dx, dy)
        angle = math.atan2(dy, dx) / math.tau
        phase = angle + radius * 1.8 - clock / 2.3
        return _scale(_palette(VORTEX, phase), 0.63 + 0.37 * _wave(phase))
    if effect == 'water_ripples':
        age = (clock * 0.76) % 1
        drop = math.floor(clock * 0.76)
        origin_x = 0.18 + 0.64 * _noise(10, drop)
        origin_y = 0.17 + 0.66 * _noise(11, drop)
        distance = math.hypot(x - origin_x, y - origin_y)
        ripple = _clamp(1 - abs(distance - age * 1.32) * 7.8) ** 2
        wake = 0.37 * _clamp(1 - abs(distance - age * 1.32 + 0.23) * 8.9)
        return _mix((5, 20, 64), (69, 211, 245), _clamp(ripple + wake) * _wave(age) ** 0.55)

    # Brasas com altura e duração variadas, independentes por pente e estáveis entre quadros.
    fire = _clamp(0.75 - 0.86 * y + 0.20 * _wave(clock * 2.2 - y * 1.3 + x * 0.8))
    ignition = clock * (1.48 + stick * 0.13) + _noise(stick, 7)
    cycle, age = int(ignition), ignition % 1
    rise = age * (0.63 + 0.42 * _noise(stick, cycle))
    spark = _clamp(1 - abs(y - rise) * 6.4) * _wave(age) * _noise(stick, cycle + 1)
    embers = _mix((18, 2, 2), (255, 87, 12), fire)
    return _mix(embers, (255, 228, 136), spark)


def _memory_colour(effect, clock, x, y, stick, led, leds, sample):
    if effect == 'aurora':
        phase = clock / 4 + 0.5 * x + 0.22 * _wave(clock / 3 - y * 0.5 + x * 0.4)
        return _scale(_palette(AURORA, phase), 0.48 + 0.52 * _wave(phase - y * 0.22))
    if effect == 'cotton_candy':
        return _palette(COTTON, clock / 4.5 + 0.44 * x + 0.18 * y)
    if effect == 'sunset':
        return _palette(SUNSET, clock / 3.5 + 0.24 * x + 0.26 * y)
    if effect == 'bioluminescence':
        pulse = _wave(clock / 2.2 - x * 0.65 - y * 0.32) ** 5
        return _mix((2, 9, 40), _mix((18, 242, 148), (4, 195, 248), y), pulse)
    if effect == 'opal':
        hue = clock / 5.6 + 0.35 * x - 0.2 * y + 0.12 * _wave(clock / 3.7 + y)
        sheen = 0.38 * _wave(clock / 2.6 - x * 0.85 + y * 0.48) ** 3
        return _mix(_palette(OPAL, hue), (252, 248, 230), sheen)
    if effect == 'moon_tide':
        drift = clock / 4.1 - x * 0.82 + y * 0.34
        tide = _wave(drift + 0.12 * _wave(clock / 3.2 + y * 0.65))
        blue = _mix((7, 13, 57), (36, 112, 233), tide)
        return _mix(blue, (193, 220, 255), 0.57 * tide ** 4)
    if effect == 'amber':
        current = _wave(clock / 4.3 + x * 0.57 - y * 0.65)
        streak = _wave(clock / 3.1 - x * 0.36 - y * 0.5)
        copper = _mix((85, 22, 7), (238, 113, 27), current)
        return _mix(copper, (255, 218, 101), 0.72 * current * streak ** 2)
    if effect == 'jade':
        leaves = _wave(clock / 4.8 + x * 0.9 + y * 0.58)
        light = _wave(clock / 3.4 - x * 0.65 + y * 0.3)
        green = _mix((7, 43, 27), (35, 178, 90), leaves)
        return _mix(green, (186, 244, 104), 0.6 * leaves ** 2 * light)
    if effect == 'twilight':
        phase = clock / 6.4 - x * 0.55 + y * 0.17
        return _palette(TWILIGHT, phase)
    if effect == 'cyberpunk':
        ray = _wave(clock * 2.2 - x * 0.8 + y * 0.22) ** 8
        return _mix((34, 3, 67), _mix((8, 121, 255), (255, 15, 168), _wave(clock / 2 + x)), ray)
    pixel = stick * leds + led
    if effect == 'stars':
        frequency = 0.43 + 0.57 * _noise(pixel, 1)
        pulse = _wave(clock * frequency + _noise(pixel, 2)) ** 7
        star = (255, 186, 82) if _noise(pixel, 3) < 0.4 else (215, 233, 255)
        return _mix((1, 3, 14), star, pulse)
    if effect == 'matrix':
        fall = (clock * (0.66 + 0.52 * _noise(stick, 4)) + _noise(stick, 5)) % 1
        head = 1.26 - 1.64 * fall
        tail = y - head
        strength = max(0, 1 - tail * 2.75) if tail >= 0 else max(0, 1 + tail * leds)
        return _mix(_scale(sample, 0.035), sample, strength)
    if effect == 'fire':
        flicker = clock * 5.0 + stick * 0.31 - y
        step = math.floor(flicker)
        weight = flicker - step
        ember = _noise(pixel, step) * (1 - weight) + _noise(pixel, step + 1) * weight
        heat = max(0, min(1, 0.70 + 0.47 * ember - 0.67 * y))
        return _mix((60, 2, 0), (255, 51, 0), heat * 2) if heat < 0.5 else \
            _mix((255, 51, 0), (255, 224, 56), heat * 2 - 1)
    if sample is None:
        return (0, 0, 0)
    if effect == 'screen':
        height = y * (len(sample) - 1)
        bottom = int(height)

        def along(row):
            index = x * (len(row) - 1)
            left = int(index)
            return _mix(row[left], row[min(left + 1, len(row) - 1)], index - left)

        return _mix(along(sample[bottom]), along(sample[min(bottom + 1, len(sample) - 1)]), height - bottom)
    if effect == 'audio':
        height = max(sample[0] * 0.48, sample[stick % len(sample)]) * leds
        intensity = max(0, min(1, height - led))
        return _scale(_mix((0, 231, 177), (255, 58, 140), y), intensity)
    _, temperature = sample
    colours = ((30, (21, 85, 255)), (52, (20, 226, 134)),
               (70, (255, 157, 12)), (88, (255, 19, 12)))
    for (low, a), (high, b) in zip(colours, colours[1:]):
        if temperature <= high:
            return _mix(a, b, max(0, (temperature - low) / (high - low)))
    return colours[-1][1]


GAMMA = 2.2


def with_white(rgb, white):
    """Mistura branco na cor (white em %, 0 = a cor como foi escolhida)."""
    k = max(0, min(100, white or 0)) / 100
    return tuple(c + (255 - c) * k for c in rgb)


def purify(rgb):
    """Cor da tela → cor do LED.

    O monitor é "comprimido" (gama): um canal em 10% quase não aparece na tela,
    mas no LED acende 10% de verdade e lava a cor de branco (#ff1a1a vira um
    vermelho opaco). Corrige cada canal pela gama e devolve o brilho do canal
    mais forte, então só a pureza muda, não o brilho.
    """
    top = max(rgb)
    if top <= 0:
        return (0, 0, 0)
    linear = [(c / 255) ** GAMMA for c in rgb]
    peak = max(linear)
    return tuple(top * v / peak for v in linear)


def led_rgb(sel, rgb):
    """Ajuste final antes de mandar ao hardware. O modo Branco fica como está
    (as temperaturas já foram acertadas no próprio LED)."""
    effect = effect_of(sel)
    return rgb if sel.get('mode') == 'white' or effect in PER_LED_EFFECTS | {'cotton_candy', 'opal'} else purify(rgb)


def led_hex(sel):
    """Cor da seleção já pronta para o LED (fita Tuya e placa-mãe)."""
    return rgb_to_hex(purify(with_white(hex_to_rgb(sel.get('colour', '#ffffff')),
                                        sel.get('white', 0))))


def base_colour(sel):
    if sel.get('mode') == 'white':
        t = max(0, min(1000, sel.get('temperature', 500))) / 1000
        return tuple(a + (b - a) * t for a, b in zip(WARM, COLD))
    return with_white(hex_to_rgb(sel.get('colour', '#ffffff')), sel.get('white', 0))


def effect_of(sel):
    return sel.get('effect', 'static') if sel.get('mode') == 'effect' else 'static'


def is_animated(sel):
    return effect_of(sel) in ANIMATED or bool(sel.get('ram_usage'))


def usage_mask(rows, percent):
    """Limita cada pente ao uso total da RAM, da base ao topo.

    O LED na fronteira recebe brilho proporcional, evitando degraus de 20%
    nos pentes de cinco LEDs. Sem leitura válida, mantém tudo apagado.
    """
    try:
        value = float(percent)
    except (TypeError, ValueError):
        value = 0
    fraction = max(0, min(100, value)) / 100 if math.isfinite(value) else 0
    return [[_scale(rgb, max(0, min(1, fraction * len(row) - i)))
             for i, rgb in enumerate(row)] for row in rows]


def frame(sel, t, sticks=1, leds=LEDS_PER_STICK, inputs=None, palettes=None):
    """Cores RGB (0–255) de cada LED: lista [pente][led], pentes na ordem."""
    level = max(0, min(100, sel.get('brightness', 100))) / 100
    colour = base_colour(sel)
    effect = effect_of(sel)
    period = _period(sel.get('speed', 'medium'))
    counts = (leds,) * sticks if isinstance(leds, int) else leds
    if not memory_effect_available(effect, sticks):
        return [[(0, 0, 0)] * count for count in counts]
    if effect == 'brick_breaker':
        return [[_scale(rgb, level) for rgb in row] for row in _brick_breaker(t / period, counts)]
    phase = (t / period) % 1
    white = sel.get('white', 0)
    sample = (with_white(hex_to_rgb(sel.get('colour', '#23fa75')), white)
              if effect == 'matrix' else (inputs or {}).get(effect))

    def _hue(h):  # arco-íris e cia. também respeitam o "branco na cor"
        return with_white(_pure_hue(h), white)
    out = []
    for s, leds in enumerate(counts):
        row = []
        palette = palettes[s] if palettes else ()
        for led in range(leds):
            # Posição ao longo do conjunto: pente inteiro + um pouco pelo LED.
            x = (s + led / max(1, leds) * 0.6) / max(1, sticks)
            if effect in PER_LED_EFFECTS:
                value = palette[led] if led < len(palette) else None
                try:
                    rgb = hex_to_rgb(value) if value else colour
                except (TypeError, ValueError):
                    rgb = colour
                if effect == 'led_breath':
                    rgb = _scale(rgb, 0.14 + 0.86 * _wave(phase - y_for_led(led, leds) * 0.12))
            elif effect in REQUIRED_STICKS:
                rgb = _four_stick_colour(effect, t / period, s / (sticks - 1), y_for_led(led, leds), s)
            elif effect in MEMORY_KEYS:
                # A primeira luz é a da base do pente. Uma barra isolada espelha o centro da tela.
                horizontal = s / (sticks - 1) if sticks > 1 else 0.5
                height = y_for_led(led, leds)
                position = horizontal if effect == 'screen' else x
                rgb = _memory_colour(effect, t / period, position, height, s, led, leds, sample)
            elif effect == 'breathing':
                k = 0.08 + 0.92 * (0.5 - 0.5 * math.cos(2 * math.pi * phase))
                rgb = _scale(colour, k)
            elif effect == 'flashing':
                rgb = colour if phase < 0.5 else (0, 0, 0)
            elif effect == 'rainbow':
                rgb = _hue(x - phase)
            elif effect == 'cycle':
                rgb = _hue(phase)
            elif effect == 'chase':
                # Um cometa que percorre os pentes em ordem, com rastro.
                if sticks > 1 or leds == 1:
                    d = phase * (sticks + 1) - 0.5 - s
                else:  # um dispositivo só: o cometa percorre os LEDs dele
                    size = max(1, leds * 0.15)
                    d = (phase * (leds + 2.2 * size) - 0.5 * size - led) / size
                k = 1.0 if -0.5 <= d <= 0.5 else max(0.0, 1 - (d - 0.5) / 1.2) if d > 0.5 else 0.0
                rgb = _scale(colour, 0.06 + 0.94 * k)
            elif effect == 'flicker':
                step = math.floor(t / period * 6)
                rgb = _hue(_noise(s * leds + led, step)) if _noise(s * leds + led, step + 0.5) > 0.35 \
                    else (0, 0, 0)
            else:
                rgb = colour
            row.append(_scale(rgb, level))
        out.append(row)
    return out


def y_for_led(led, count):
    return led / max(1, count - 1)


def single(sel, t):
    """Cor de um LED só (prévia e ícone), no mesmo relógio dos pentes."""
    return frame(sel, t, 1, 1)[0][0]


def reactive_effects(sticks):
    active = [stick['sel'] for stick in sticks if stick['on']]
    sources = {effect_of(sel) for sel in active} & REACTIVE_EFFECTS
    if any(sel.get('ram_usage') for sel in active):
        sources.add('ram_usage')
    return sources
