"""Interface Tkinter do Controle LED.

Cantos contínuos (squircle) desenhados no Canvas e raios concêntricos:
o raio de um elemento interno é o raio do externo menos o espaço entre eles.
Poucas superfícies: seções separadas por espaço e título, só a prévia é card.
"""
import ctypes
import math
import sys
import time
import tkinter as tk
import webbrowser
from collections import OrderedDict
from contextlib import contextmanager
from tkinter import font as tkfont, ttk
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageTk

from fx import is_animated as fx_animated, rgb_to_hex, single as fx_single
from effects import (EFFECTS, FLUID_EFFECTS, MEMORY_EFFECTS, PER_LED_EFFECTS, REACTIVE_EFFECTS,
                     REQUIRED_STICKS, STILL_EFFECTS, compatible_destinations, effect_destinations,
                     memory_effect_available)
from palettes import FAVOURITES, name_for
from shapes import concentric, squircle_points

# Cores
BG = '#0d111a'
SURFACE = '#161c29'
SURFACE_2 = '#202839'
SURFACE_3 = '#2c3549'
LINE = '#2a3346'
TEXT = '#f2f4fa'
TEXT_2 = '#c9d0de'
MUTED = '#8f9ab0'
ACCENT = '#c6a0ff'
ACCENT_HOVER = '#d6bbff'
ACCENT_SOFT = '#e4d4ff'
ACCENT_TEXT = '#1a1030'
WARN = '#ffbf5e'
WARN_BG = '#251d12'
OK = '#5fd39a'

# Raios: padroniza os de fora e calcula os de dentro.
CARD_R, CARD_PAD = 16, 12
CHIP_R = concentric(CARD_R, CARD_PAD)          # 4: chip dentro de card
FREE_R = 9                                      # chip/botão solto na tela
SEG_R, SEG_PAD = 12, 3
SEG_ITEM_R = concentric(SEG_R, SEG_PAD)        # 9
BTN_R = 10
BANNER_R, BANNER_PAD = 14, 8
BANNER_BTN_R = concentric(BANNER_R, BANNER_PAD)  # 6

# Windows 11 tem a Segoe UI Variable (melhor leitura em tamanhos pequenos).
_W11 = sys.platform == 'win32' and sys.getwindowsversion().build >= 22000
FONT = 'Segoe UI Variable Text' if _W11 else 'Segoe UI'
DISPLAY = 'Segoe UI Variable Display' if _W11 else 'Segoe UI'


def mix(a, b, t):
    """Mistura duas cores #rrggbb (t=0 → a, t=1 → b)."""
    ca = [int(a[i:i+2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i+2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))


def white_preview(temperature):
    t = temperature / 1000
    return '#%02x%02x%02x' % tuple(round(a+(b-a)*t) for a, b in zip((255, 186, 107), (205, 228, 255)))


def draw_warning(canvas, x, y, size, colour):
    """Ícone de alerta desenhado (triângulo com exclamação)."""
    s = size
    canvas.create_polygon(x + s / 2, y + 1, x + s - 1, y + s - 2, x + 1, y + s - 2,
                          fill='', outline=colour, width=1.6, joinstyle='round')
    canvas.create_line(x + s / 2, y + s * 0.38, x + s / 2, y + s * 0.62, fill=colour,
                       width=1.8, capstyle='round')
    canvas.create_oval(x + s / 2 - 1.1, y + s * 0.74, x + s / 2 + 1.1, y + s * 0.74 + 2.2,
                       fill=colour, outline='')


def _colorref(hex_colour):
    r, g, b = (int(hex_colour[i:i+2], 16) for i in (1, 3, 5))
    return r | g << 8 | b << 16


def dark_chrome(win):
    """Barra de título na cor do fundo do app: a janela vira uma peça só.
    Windows 11 aceita a cor exata; no 10 fica só o modo escuro."""
    if sys.platform != 'win32':
        return
    try:
        if win.wm_overrideredirect():
            return
        hwnd = int(win.wm_frame(), 16)
        dwm = ctypes.windll.dwmapi
    except (tk.TclError, ValueError, AttributeError, OSError):
        return
    # 20 = modo escuro (botões claros), 35 = fundo, 36 = texto, 34 = borda.
    for attribute, value in ((20, 1), (35, _colorref(BG)), (36, _colorref(TEXT_2)),
                             (34, _colorref(LINE))):
        value = ctypes.c_int(value)
        dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4)


# Suavização: o Tk desenha formas sem antialiasing (bordas em degrau). As formas
# são desenhadas 4× maiores com o Pillow, reduzidas e postas como imagem.
SUPERSAMPLE = 4
_AA_KEYS = {'fill', 'outline', 'width', 'tags', 'state', 'capstyle', 'joinstyle'}
_AA_CACHE = OrderedDict()
_AA_LIMIT = 800


def _flat(values):
    out = []
    for value in values:
        if isinstance(value, (list, tuple)):
            out.extend(_flat(value))
        else:
            out.append(float(value))
    return out


def _render(kind, points, width, fill, outline, round_caps, round_joins):
    """Imagem RGBA da forma; pontos já relativos à origem da imagem."""
    s = SUPERSAMPLE
    size_w = int(math.ceil(max(points[0::2]) + width / 2 + 1))
    size_h = int(math.ceil(max(points[1::2]) + width / 2 + 1))
    big = [p * s for p in points]
    pairs = list(zip(big[0::2], big[1::2]))
    stroke = max(1, round(width * s))

    def mask():
        return Image.new('L', (size_w * s, size_h * s), 0)

    fill_mask = line_mask = None
    if fill is not None and kind != 'line':
        fill_mask = mask()
        draw = ImageDraw.Draw(fill_mask)
        if kind == 'oval':
            draw.ellipse(big, fill=255)
        else:
            draw.polygon(pairs, fill=255)
    if outline is not None:
        line_mask = mask()
        draw = ImageDraw.Draw(line_mask)
        half = width * s / 2
        if kind == 'oval':
            x0, y0, x1, y1 = big
            draw.ellipse((x0 - half, y0 - half, x1 + half, y1 + half), outline=255, width=stroke)
        elif kind == 'polygon':
            draw.line(pairs + pairs[:2], fill=255, width=stroke, joint='curve')
        else:
            draw.line(pairs, fill=255, width=stroke, joint='curve' if round_joins else None)
            for x, y in (pairs[:1] + pairs[-1:] if round_caps else []):
                draw.ellipse((x - half, y - half, x + half, y + half), fill=255)
    base = fill if fill is not None else outline
    image = Image.new('RGBA', (size_w, size_h), base + (0,))
    for colour, layer in ((fill, fill_mask), (outline, line_mask)):
        if layer is not None:
            image.paste(colour + (255,), (0, 0), layer.reduce(s))
    return image


def _composite(layer, image, x, y):
    """Sobrepõe `image` em `layer` na posição (x, y), cortando o que sair."""
    left, top = max(0, -x), max(0, -y)
    right = min(image.width, layer.width - x)
    bottom = min(image.height, layer.height - y)
    if right > left and bottom > top:
        layer.alpha_composite(image, (x + left, y + top), (left, top, right, bottom))


class _Canvas(tk.Canvas):
    def __init__(self, parent, **kwargs):
        kwargs.setdefault('bg', parent.cget('bg'))
        super().__init__(parent, highlightthickness=0, bd=0, **kwargs)

    # ---- formas suavizadas (mesma assinatura do Tk)
    def create_oval(self, *args, **kwargs):
        return self._smooth('oval', args, kwargs, '', 'black') or super().create_oval(*args, **kwargs)

    def create_polygon(self, *args, **kwargs):
        return self._smooth('polygon', args, kwargs, 'black', '') or super().create_polygon(*args, **kwargs)

    def create_line(self, *args, **kwargs):
        points = _flat(args)
        # Linhas retas de ponta reta já saem nítidas (e emendam sem costura).
        straight = len(points) == 4 and (points[0] == points[2] or points[1] == points[3])
        if straight and kwargs.get('capstyle', 'butt') == 'butt':
            return super().create_line(*args, **kwargs)
        return self._smooth('line', args, kwargs, None, 'black') or super().create_line(*args, **kwargs)

    def _colour(self, value):
        if value in (None, ''):
            return None
        if len(value) == 7 and value[0] == '#':  # caminho rápido, sem ir ao Tk
            return tuple(int(value[i:i+2], 16) for i in (1, 3, 5))
        return tuple(c >> 8 for c in self.winfo_rgb(value))

    def _smooth(self, kind, args, kwargs, default_fill, default_outline):
        if not set(kwargs) <= _AA_KEYS:
            return None
        points = _flat(args)
        if len(points) < 4 or len(points) % 2:
            return None
        try:
            width = float(kwargs.get('width', 1))
            if kind == 'line':
                fill, outline = None, self._colour(kwargs.get('fill', default_outline))
            else:
                fill = self._colour(kwargs.get('fill', default_fill))
                outline = self._colour(kwargs.get('outline', default_outline))
        except tk.TclError:
            return None
        if fill is None and outline is None:
            return None
        pad = (width / 2 if outline is not None else 0) + 1
        ox = math.floor(min(points[0::2]) - pad)
        oy = math.floor(min(points[1::2]) - pad)
        q = SUPERSAMPLE
        rel = tuple(round((p - (ox if i % 2 == 0 else oy)) * q) / q for i, p in enumerate(points))
        round_caps = kwargs.get('capstyle') == 'round'
        round_joins = kwargs.get('joinstyle') == 'round'
        key = (kind, rel, width, fill, outline, round_caps, round_joins)
        entry = _AA_CACHE.get(key)
        if entry is None:
            entry = _AA_CACHE[key] = [_render(kind, list(rel), width, fill, outline,
                                              round_caps, round_joins), None]
            while len(_AA_CACHE) > _AA_LIMIT:
                _AA_CACHE.popitem(last=False)
        else:
            _AA_CACHE.move_to_end(key)
        layer = self.__dict__.get('_layer')
        if layer is not None:
            _composite(layer, entry[0], ox, oy)
            return self._layer_item
        if entry[1] is None:
            entry[1] = ImageTk.PhotoImage(entry[0], master=self._root())
        photo = entry[1]
        extra = {k: kwargs[k] for k in ('tags', 'state') if k in kwargs}
        item = self.create_image(ox, oy, image=photo, anchor='nw', **extra)
        # A imagem precisa viver enquanto o item existir, mesmo fora do cache.
        self.__dict__.setdefault('_aa_live', {})[item] = photo
        return item

    @contextmanager
    def layer(self, tags):
        """Junta as formas suavizadas do bloco numa imagem só. Para desenhos
        animados (a prévia redesenha dezenas de LEDs 30× por segundo): uma
        imagem por quadro em vez de uma por LED. Textos continuam por cima."""
        size = (max(1, self.winfo_width()), max(1, self.winfo_height()))
        self._layer = Image.new('RGBA', size, (0, 0, 0, 0))
        self._layer_item = self.create_image(0, 0, anchor='nw', tags=tags)
        try:
            yield
        finally:
            image, self._layer = self._layer, None
            photo = ImageTk.PhotoImage(image, master=self._root())
            self.itemconfigure(self._layer_item, image=photo)
            self.__dict__.setdefault('_aa_live', {})[self._layer_item] = photo

    def gradient_bar(self, x0, x1, y, width, start, end):
        """Trilho em pílula com degradê horizontal, numa imagem só (sem emendas)."""
        s, r = SUPERSAMPLE, width / 2
        ox, oy = math.floor(x0 - r), math.floor(y - r)
        size = (int(math.ceil(x1 + r)) - ox, int(math.ceil(y + r)) - oy)
        key = ('gradient', size, x0 - ox, y - oy, width, start, end)
        photo = _AA_CACHE.get(key)
        if photo is None:
            a, b = self._colour(start), self._colour(end)
            span = max(1, size[0] - 1)
            row = Image.new('RGB', (size[0], 1))
            row.putdata([tuple(round(p + (q - p) * i / span) for p, q in zip(a, b))
                         for i in range(size[0])])
            image = row.resize(size).convert('RGBA')
            mask = Image.new('L', (size[0] * s, size[1] * s), 0)
            cy = (y - oy) * s
            ImageDraw.Draw(mask).rounded_rectangle(
                ((x0 - ox - r) * s, cy - r * s, (x1 - ox + r) * s, cy + r * s), radius=r * s, fill=255)
            image.putalpha(mask.reduce(s))
            photo = _AA_CACHE[key] = ImageTk.PhotoImage(image, master=self._root())
        item = self.create_image(ox, oy, image=photo, anchor='nw')
        self.__dict__.setdefault('_aa_live', {})[item] = photo
        return item

    def delete(self, *items):
        live = self.__dict__.get('_aa_live')
        if live:
            if 'all' in items:
                live.clear()
            else:
                for tag in items:
                    for item in self.find_withtag(tag):
                        live.pop(item, None)
        return super().delete(*items)

    def has_focus(self):
        try:
            return self.focus_get() is self
        except (KeyError, tk.TclError):  # foco num menu suspenso
            return False

    def shape(self, x0, y0, x1, y1, radius, **kwargs):
        kwargs.setdefault('outline', '')
        return self.create_polygon(squircle_points(x0, y0, x1, y1, radius), **kwargs)

    def watch(self, variable):
        """Redesenha quando a variável muda (e solta o vínculo ao destruir)."""
        trace = variable.trace_add('write', lambda *_: self.redraw())
        self.bind('<Destroy>', lambda e: e.widget is self and variable.trace_remove('write', trace),
                  add='+')


class RoundBox(_Canvas):
    """Card com canto contínuo; o conteúdo vai em .body."""
    def __init__(self, parent, radius=CARD_R, pad=CARD_PAD, fill=SURFACE, outline=''):
        super().__init__(parent, height=2 * pad)
        self.radius, self.pad, self.fill, self.outline = radius, pad, fill, outline
        self.body = tk.Frame(self, bg=fill)
        self._win = self.create_window(pad, pad, window=self.body, anchor='nw')
        self.body.bind('<Configure>', self._fit, add='+')
        self.bind('<Configure>', self._fit, add='+')

    def _fit(self, _=None):
        w = max(2 * self.pad + 2, self.winfo_width())
        self.itemconfigure(self._win, width=w - 2 * self.pad)
        h = self.body.winfo_reqheight() + 2 * self.pad
        if int(float(self.cget('height'))) != h:
            self.configure(height=h)
        self.delete('shape')
        self.shape(0, 0, w - 1, h - 1, self.radius, fill=self.fill,
                   outline=self.outline, tags='shape')
        self.tag_lower('shape')


class PillButton(_Canvas):
    def __init__(self, parent, text, command, radius=BTN_R, height=40, fill=SURFACE_2,
                 hover=SURFACE_3, fg=TEXT, font=None):
        # largura mínima: quem define o tamanho é o pack/grid (botões lado a lado iguais)
        super().__init__(parent, height=height, width=10, cursor='hand2', takefocus=True)
        self.text, self.command, self.radius = text, command, radius
        self.colours = {'fill': fill, 'hover': hover, 'fg': fg}
        self.font = font or (FONT, 10, 'bold')
        self._hover = self._focus = self._down = False
        for seq, fn in [('<Configure>', lambda _: self.redraw()),
                        ('<Enter>', lambda _: self._set('_hover', True)),
                        ('<Leave>', lambda _: self._set('_hover', False) or self._set('_down', False)),
                        ('<FocusIn>', lambda _: self._set('_focus', True)),
                        ('<FocusOut>', lambda _: self._set('_focus', False)),
                        ('<ButtonPress-1>', lambda _: self._set('_down', True)),
                        ('<ButtonRelease-1>', self._click),
                        ('<Return>', lambda _: self.command()),
                        ('<space>', lambda _: self.command())]:
            self.bind(seq, fn)

    def _set(self, name, value):
        setattr(self, name, value)
        self.redraw()

    def _click(self, event):
        self._set('_down', False)
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self.command()

    def set_text(self, text):
        self.text = text
        self.redraw()

    def redraw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        fill = self.colours['hover' if self._hover else 'fill']
        if self._down:  # resposta imediata ao clique
            fill = mix(fill, BG, 0.18)
        self.shape(0, 0, w - 1, h - 1, self.radius, fill=fill,
                   outline=ACCENT if self._focus else '', width=2)
        self.create_text(w / 2, h / 2, text=self.text, fill=self.colours['fg'], font=self.font)


class Segmented(_Canvas):
    """Abas em pílula: o item escolhido fica concêntrico ao contêiner."""
    def __init__(self, parent, variable, options, height=40, font_size=10):
        super().__init__(parent, height=height, cursor='hand2', takefocus=True)
        self.variable, self.options = variable, list(options)
        self.visible = [k for k, _ in self.options]
        self.font_size, self._hover = font_size, None
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Button-1>', self._click)
        self.bind('<Motion>', self._motion)
        self.bind('<Leave>', lambda _: self._motion(None))
        self.bind('<Left>', lambda _: self._step(-1))
        self.bind('<Right>', lambda _: self._step(1))
        self.bind('<FocusIn>', lambda _: self.redraw())
        self.bind('<FocusOut>', lambda _: self.redraw())
        self.watch(variable)

    def set_visible(self, keys):
        self.visible = [k for k, _ in self.options if k in keys]
        self.redraw()

    def _index_at(self, x):
        n = len(self.visible)
        span = (self.winfo_width() - 2 * SEG_PAD) / max(1, n)
        return max(0, min(n - 1, int((x - SEG_PAD) // span)))

    def _click(self, event):
        self.focus_set()
        self.variable.set(self.visible[self._index_at(event.x)])

    def _motion(self, event):
        hover = None if event is None else self._index_at(event.x)
        if hover != self._hover:
            self._hover = hover
            self.redraw()

    def _step(self, amount):
        if self.variable.get() in self.visible:
            i = self.visible.index(self.variable.get())
            self.variable.set(self.visible[max(0, min(len(self.visible) - 1, i + amount))])

    def redraw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        self.shape(0, 0, w - 1, h - 1, SEG_R, fill=SURFACE,
                   outline=ACCENT if self.has_focus() else '', width=2)
        labels = dict(self.options)
        n = len(self.visible)
        span = (w - 2 * SEG_PAD) / max(1, n)
        for i, key in enumerate(self.visible):
            x0 = SEG_PAD + i * span
            selected = key == self.variable.get()
            if selected or i == self._hover:
                self.shape(x0, SEG_PAD, x0 + span, h - SEG_PAD, SEG_ITEM_R,
                           fill=SURFACE_3 if selected else SURFACE_2)
            self.create_text(x0 + span / 2, h / 2, text=labels[key],
                             fill=TEXT if selected else MUTED,
                             font=(FONT, self.font_size, 'bold' if selected else 'normal'))


EFFECT_GROUPS = (
    ('classic', 'Clássicos', tuple(key for key, *_ in EFFECTS)),
    ('fluid', 'Fluidos', tuple(key for key, *_ in FLUID_EFFECTS)),
    ('reactive', 'Reativos', ('screen', 'audio', 'thermometer')),
    ('themed', 'Temáticos', ('cyberpunk', 'stars', 'matrix', 'fire')),
    ('four', '4 pentes', tuple(key for key, count in REQUIRED_STICKS.items() if count == 4)),
)
FOUR_FLUIDS = frozenset(('flame', 'plasma', 'spiral', 'water_ripples', 'realistic_fire'))
FOUR_STICK_GROUPS = (
    ('motion', 'Movimento', tuple(key for key in REQUIRED_STICKS if key not in FOUR_FLUIDS | PER_LED_EFFECTS)),
    ('organic', 'Fluidos', tuple(key for key in REQUIRED_STICKS if key in FOUR_FLUIDS)),
    ('led', 'Por LED', tuple(key for key in REQUIRED_STICKS if key in PER_LED_EFFECTS)),
)
EFFECT_SWATCHES = {
    'static': ('#ad88fc', '#ad88fc', '#ad88fc'),
    'breathing': ('#503577', '#ae81f3', '#503577'),
    'flashing': ('#48385f', '#ff9cbb', '#48385f'),
    'rainbow': ('#f670ad', '#ffcc72', '#5de7c0'),
    'cycle': ('#63c4ff', '#ae8dff', '#f87cb7'),
    'chase': ('#2f4764', '#55cefb', '#aaf4f8'),
    'flicker': ('#dd6eff', '#63bbfa', '#ffcf80'),
    'aurora': ('#4de0f5', '#8f75ff', '#fb72c9'),
    'cotton_candy': ('#9cd9ff', '#cfb7ff', '#fbb9df'),
    'sunset': ('#ffab65', '#fc619e', '#a17aff'),
    'bioluminescence': ('#2868a5', '#40d1bc', '#8bf6cf'),
    'opal': ('#70c3d1', '#aaa7ee', '#f1a7ba'),
    'moon_tide': ('#314384', '#2470e9', '#c1dcff'),
    'amber': ('#a43f16', '#ee711b', '#ffda65'),
    'jade': ('#2d7756', '#23b25a', '#baf468'),
    'twilight': ('#30255c', '#914276', '#e07227'),
    'screen': ('#ff9d78', '#a491fa', '#76dcf8'),
    'audio': ('#44e2b8', '#79afea', '#fa82b3'),
    'thermometer': ('#65b4ff', '#79e5af', '#ff8078'),
    'cyberpunk': ('#9860f7', '#52bbff', '#fc66d6'),
    'stars': ('#515d89', '#dce6ff', '#fcce8d'),
    'matrix': ('#214d48', '#37a777', '#70e9a7'),
    'fire': ('#f36b6d', '#fb9c57', '#ffda89'),
    'brick_breaker': ('#40cdbe', '#ed53ac', '#fff5c8'),
    'teleport': ('#253b85', '#56c0ff', '#aef0ff'),
    'voltage': ('#394eff', '#7cb2ff', '#ebfaff'),
    'countdown': ('#19de9b', '#ffaa48', '#ff6635'),
    'rhythm': ('#3d2176', '#685ef1', '#ff5ca3'),
    'visor': ('#4d101d', '#ff2340', '#ff7386'),
    'radar': ('#154c3a', '#27b980', '#2df5ac'),
    'flame': ('#8e1906', '#ec2a09', '#ffdb5e'),
    'plasma': ('#8b29d8', '#f9448d', '#17d3cb'),
    'spiral': ('#263b9e', '#26ddcb', '#e840b6'),
    'water_ripples': ('#1a367f', '#2d8ccb', '#45d3f5'),
    'realistic_fire': ('#651000', '#ff570c', '#ffe488'),
    'led_static': ('#48bfe3', '#ac8bf5', '#f272aa'),
    'led_breath': ('#474497', '#ac75ff', '#e79adf'),
}


class EffectTile(PillButton):
    """Opção de efeito com amostra de cor, estado selecionado e foco visível."""
    def __init__(self, parent, text, command):
        self.effect = ''
        self.selected = False
        self.enabled = True
        super().__init__(parent, text, command, height=38, radius=10, font=(FONT, 9, 'bold'))

    def redraw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if w < 26:
            return
        fill = SURFACE_3 if self._hover or self._down else SURFACE_2
        if self._down:
            fill = mix(fill, BG, 0.18)
        if self.selected:
            fill = mix(fill, ACCENT, 0.16)
        border = ACCENT if self._focus else mix(LINE, ACCENT, 0.43) if self.selected else LINE
        if not self.enabled:
            fill, border = SURFACE, LINE
        self.shape(1, 1, w - 2, h - 2, self.radius, fill=fill, outline=border)
        y = h / 2
        colors = EFFECT_SWATCHES.get(self.effect, (MUTED, MUTED, MUTED))
        if not self.enabled:
            colors = tuple(mix(fill, color, 0.35) for color in colors)
        for index, color in enumerate(colors):
            x = 10 + index * 5
            self.create_line(x, y - 5, x, y + 5, fill=color, width=2, capstyle='round')
        self.create_text(29, y, anchor='w', text=self.text, width=max(1, w - 46),
                         fill=TEXT if self.enabled else MUTED, font=self.font)
        if self.selected and self.enabled:
            self.create_line(w - 16, y, w - 12, y + 3, w - 7, y - 3,
                             fill=ACCENT_SOFT, width=1.5, capstyle='round', joinstyle='round')


class EffectPicker(tk.Frame):
    """Catálogo de efeitos com as categorias sempre à vista nas memórias."""
    def __init__(self, parent, variable, on_layout=None):
        super().__init__(parent, bg=parent.cget('bg'))
        self.variable = variable
        self.on_layout = on_layout
        self.labels = {key: label for key, label, *_ in (*EFFECTS, *MEMORY_EFFECTS)}
        self.groups = {key: effects for key, _, effects in EFFECT_GROUPS}
        self.four_groups = {key: effects for key, _, effects in FOUR_STICK_GROUPS}
        self.group = tk.StringVar(self, 'classic')
        self.four_group = tk.StringVar(self, 'motion')
        self.ram = False
        self.detected = self.selected = 0
        self.destinations = self.destination_key = None
        self.categories = Segmented(self, self.group, [(key, name) for key, name, _ in EFFECT_GROUPS],
                                    height=34, font_size=8)
        self.four_categories = Segmented(self, self.four_group, [(key, name) for key, name, _ in FOUR_STICK_GROUPS],
                                         height=30, font_size=8)
        self.tiles = tk.Frame(self, bg=self.cget('bg'))
        self.tiles.pack(fill='x')
        self.hint = tk.Label(self, bg=self.cget('bg'), fg=MUTED, font=(FONT, 9),
                             anchor='w', justify='left', wraplength=300)
        self.tiles.grid_columnconfigure((0, 1), weight=1, uniform='effect')
        self.buttons = {}
        self.group.trace_add('write', lambda *_: self._draw_group())
        self.four_group.trace_add('write', lambda *_: self._draw_group() if self.group.get() == 'four' else None)
        trace = variable.trace_add('write', lambda *_: self._update_selection())
        self.bind('<Destroy>', lambda e: e.widget is self and variable.trace_remove('write', trace))
        self._draw_group()

    def set_ram(self, enabled, detected=0, positions='', destinations=None):
        selected = len({int(position) for position in positions
                        if position.isdigit() and 1 <= int(position) <= detected})
        destination_key = None if destinations is None else tuple(destinations)
        if ((enabled, detected, selected, destination_key) ==
                (self.ram, self.detected, self.selected, self.destination_key)):
            return
        changed_scope = self.ram != enabled
        self.ram, self.detected, self.selected = enabled, detected, selected
        self.destinations, self.destination_key = destinations, destination_key
        if changed_scope:
            if self.ram:
                self.categories.pack(fill='x', before=self.tiles, pady=(0, 8))
                key = self.variable.get()
                if key in REQUIRED_STICKS:
                    self.four_group.set(next(group for group, effects in self.four_groups.items() if key in effects))
                self.group.set(next((group for group, effects in self.groups.items() if key in effects), 'classic'))
            else:
                self.categories.pack_forget()
                self.group.set('classic')
            return
        self._update_selection()
        self._notify_layout()

    def available(self, effect):
        if effect not in REQUIRED_STICKS:
            return True
        if not self.ram or (self.destinations is not None and 'ram' not in self.destinations):
            return False
        return memory_effect_available(effect, self.detected, self.selected)

    def _update_selection(self):
        key = self.variable.get()
        for effect, button in self.buttons.items():
            button.selected = effect == key
            button.enabled = self.available(effect)
            button.configure(takefocus=button.enabled, cursor='hand2' if button.enabled else 'arrow')
            button.redraw()
        unavailable = next((effect for effect in self.buttons if not self.available(effect)), None)
        if unavailable:
            required = REQUIRED_STICKS[unavailable]
            if self.destinations is not None and 'ram' not in self.destinations:
                text = 'Marque Memórias nos destinos para usar este efeito.'
            elif self.detected == required:
                text = f'Selecione os {required} pentes para liberar este efeito.'
            else:
                text = f'O OpenRGB detectou {self.detected}. Este efeito precisa de {required} pentes.'
            self.hint.configure(text=text)
            self.hint.pack(fill='x', pady=(1, 4))
        elif self.group.get() == 'four':
            self.hint.configure(text='Os quatro pentes estão prontos para este efeito.')
            self.hint.pack(fill='x', pady=(1, 4))
        else:
            self.hint.pack_forget()

    def _draw_group(self):
        for widget in self.tiles.winfo_children():
            widget.destroy()
        self.buttons.clear()
        group = self.group.get()
        if group == 'four':
            self.four_categories.pack(fill='x', before=self.tiles, pady=(0, 8))
            choices = self.four_groups[self.four_group.get()]
        else:
            self.four_categories.pack_forget()
            choices = self.groups[group]
        for index, key in enumerate(choices):
            label = self.labels[key].partition(' · ')[0].partition(' / ')[0]
            button = EffectTile(self.tiles, label, lambda effect=key: self._choose(effect))
            button.effect = key
            row, column = divmod(index, 2)
            button.grid(row=row, column=column, sticky='ew', padx=(0, 3) if column == 0 else (3, 0),
                        pady=(0, 5))
            self.buttons[key] = button
        self._update_selection()
        self._notify_layout()

    def _choose(self, effect):
        if self.available(effect):
            self.variable.set(effect)

    def _notify_layout(self):
        if self.on_layout is not None:
            self.on_layout()


class ChipGrid(_Canvas):
    """Grade de opções. Discreta: só o item escolhido ganha cor."""
    def __init__(self, parent, variable, options, columns=4, chip_h=32, gap=6,
                 chip_fill=None, radius=FREE_R, font_size=9):
        self.rows = -(-len(options) // columns)
        super().__init__(parent, height=self.rows * chip_h + (self.rows - 1) * gap, cursor='hand2')
        self.variable, self.options = variable, list(options)
        self.columns, self.chip_h, self.gap, self.radius = columns, chip_h, gap, radius
        self.chip_fill = chip_fill or mix(self.cget('bg'), SURFACE_2, 0.75)
        self.font_size, self._hover = font_size, None
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Button-1>', self._click)
        self.bind('<Motion>', lambda e: self._set_hover(self._index_at(e.x, e.y)))
        self.bind('<Leave>', lambda _: self._set_hover(None))
        self.watch(variable)

    def _cell(self, index):
        w = (self.winfo_width() - (self.columns - 1) * self.gap) / self.columns
        r, c = divmod(index, self.columns)
        x0, y0 = c * (w + self.gap), r * (self.chip_h + self.gap)
        return x0, y0, x0 + w, y0 + self.chip_h

    def _index_at(self, x, y):
        for i in range(len(self.options)):
            x0, y0, x1, y1 = self._cell(i)
            if x0 <= x <= x1 and y0 <= y <= y1:
                return i
        return None

    def _set_hover(self, index):
        if index != self._hover:
            self._hover = index
            self.redraw()

    def _click(self, event):
        i = self._index_at(event.x, event.y)
        if i is not None:
            self.variable.set(self.options[i][0])

    def redraw(self):
        self.delete('all')
        for i, (key, text) in enumerate(self.options):
            x0, y0, x1, y1 = self._cell(i)
            selected = str(key) == str(self.variable.get())
            fill = (mix(self.cget('bg'), ACCENT, 0.24) if selected else
                    mix(self.chip_fill, '#ffffff', 0.06) if i == self._hover else self.chip_fill)
            self.shape(x0, y0, x1, y1, self.radius, fill=fill)
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text,
                             fill=ACCENT_SOFT if selected else TEXT_2,
                             font=(FONT, self.font_size, 'bold' if selected else 'normal'))


class DestinationPicker(_Canvas):
    """Destinos simultâneos de um efeito, com incompatíveis desabilitados."""

    OPTIONS = (('ram', 'Memórias'), ('board', 'Placa-mãe'), ('strip', 'Fita'),
               ('other', 'Outros'))

    def __init__(self, parent, variable, effect, height=34, gap=6):
        super().__init__(parent, height=height, cursor='hand2', takefocus=True)
        self.variable, self.effect, self.gap = variable, effect, gap
        self.row_h = height
        self.options = self.OPTIONS[:3]  # "Outros" é opcional
        self._hover = None
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Button-1>', self._click)
        self.bind('<Motion>', lambda event: self._set_hover(self._index_at(event.x, event.y)))
        self.bind('<Leave>', lambda _: self._set_hover(None))
        for number in range(1, len(self.OPTIONS) + 1):
            self.bind(str(number), lambda _event, n=number: self.press(n))
        self.watch(variable)
        self.watch(effect)

    def chosen(self):
        shown = [key for key, _ in self.options]
        return tuple(key for key in effect_destinations(self.effect.get(), self.variable.get()) if key in shown)

    def set_visible(self, keys):
        options = tuple(option for option in self.OPTIONS if option[0] in keys)
        if options != self.options:
            self.options = options
            # Quatro destinos em duas linhas: numa só, os nomes não cabem na coluna.
            rows = 2 if len(options) > 3 else 1
            self.configure(height=rows * self.row_h + (rows - 1) * self.gap)
            self.redraw()

    def _cell(self, index):
        columns = 2 if len(self.options) > 3 else max(1, len(self.options))
        width = (self.winfo_width() - (columns - 1) * self.gap) / columns
        row, column = divmod(index, columns)
        x, y = column * (width + self.gap), row * (self.row_h + self.gap)
        return x, y, x + width, y + self.row_h

    def _index_at(self, x, y):
        for index in range(len(self.options)):
            x0, y0, x1, y1 = self._cell(index)
            if x0 <= x <= x1 and y0 <= y <= y1:
                return index
        return None

    def _set_hover(self, index):
        if index != self._hover:
            self._hover = index
            self.redraw()

    def press(self, number):
        if number <= len(self.options):
            self.toggle(self.options[number - 1][0])

    def toggle(self, destination):
        if (destination not in compatible_destinations(self.effect.get()) or
                destination not in (key for key, _ in self.options)):
            return
        chosen = set(self.chosen())
        if destination in chosen and len(chosen) == 1:
            return  # a aplicação de um efeito sempre conserva um destino
        chosen.symmetric_difference_update((destination,))
        self.variable.set(','.join(key for key, _ in self.OPTIONS if key in chosen))

    def _click(self, event):
        self.focus_set()
        index = self._index_at(event.x, event.y)
        if index is not None:
            self.toggle(self.options[index][0])

    def redraw(self):
        self.delete('all')
        allowed = compatible_destinations(self.effect.get())
        chosen = set(self.chosen())
        for index, (key, text) in enumerate(self.options):
            start, top, end, bottom = self._cell(index)
            selected, enabled = key in chosen, key in allowed
            base = mix(self.cget('bg'), SURFACE_2, 0.75)
            fill = (mix(self.cget('bg'), ACCENT, 0.24) if selected else
                    mix(base, '#ffffff', 0.06) if index == self._hover and enabled else base)
            if not enabled:
                fill = self.cget('bg')
            self.shape(start, top, end, bottom - 1, FREE_R, fill=fill,
                       outline=ACCENT if self.has_focus() and selected else LINE)
            label = ('✓ ' if selected else '') + text
            self.create_text((start + end) / 2, (top + bottom) / 2, text=label,
                             fill=ACCENT_SOFT if selected else TEXT_2 if enabled else MUTED,
                             font=(FONT, 9, 'bold' if selected else 'normal'))


class StickChips(_Canvas):
    """Escolha de pentes (vários ao mesmo tempo). variable guarda as posições,
    ex.: '134'. Nunca fica vazio: o último escolhido não desmarca."""
    def __init__(self, parent, variable, count, height=32, gap=6):
        super().__init__(parent, height=height, cursor='hand2', takefocus=True)
        self.variable, self.count, self.gap = variable, count, gap
        self._hover = None
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Button-1>', self._click)
        self.bind('<Motion>', lambda e: self._set_hover(self._index_at(e.x)))
        self.bind('<Leave>', lambda _: self._set_hover(None))
        for n in range(1, 10):
            self.bind(str(n), lambda _e, n=n: self.toggle(n))
        self.watch(variable)
        self.watch(count)

    def _n(self):
        return max(1, self.count.get())

    def _cell(self, i):
        n = self._n() + 1  # +1: "Todos"
        w = (self.winfo_width() - (n - 1) * self.gap) / n
        return i * (w + self.gap), i * (w + self.gap) + w

    def _index_at(self, x):
        for i in range(self._n() + 1):
            x0, x1 = self._cell(i)
            if x0 <= x <= x1:
                return i
        return None

    def _set_hover(self, i):
        if i != self._hover:
            self._hover = i
            self.redraw()

    def chosen(self):
        return [int(c) for c in self.variable.get() if c.isdigit() and 0 < int(c) <= self._n()]

    def toggle(self, n):
        now = set(self.chosen())
        now ^= {n}
        if now:
            self.variable.set(''.join(str(i) for i in sorted(now)))

    def _click(self, event):
        self.focus_set()
        i = self._index_at(event.x)
        if i is None:
            return
        if i == self._n():
            self.variable.set(''.join(str(k) for k in range(1, self._n() + 1)))
        else:
            self.toggle(i + 1)

    def redraw(self):
        self.delete('all')
        h = self.winfo_height()
        chosen = set(self.chosen())
        every = len(chosen) == self._n()
        for i in range(self._n() + 1):
            x0, x1 = self._cell(i)
            on = every if i == self._n() else (i + 1) in chosen
            base = mix(self.cget('bg'), SURFACE_2, 0.75)
            fill = (mix(self.cget('bg'), ACCENT, 0.24) if on else
                    mix(base, '#ffffff', 0.06) if i == self._hover else base)
            self.shape(x0, 0, x1, h - 1, FREE_R, fill=fill)
            self.create_text((x0 + x1) / 2, h / 2, text='Todos' if i == self._n() else str(i + 1),
                             fill=ACCENT_SOFT if on else TEXT_2,
                             font=(FONT, 10, 'bold' if on else 'normal'))


class StickPower(StickChips):
    """Linha de baixo dos pentes: Ligar/Desligar de cada um e, na coluna
    "Todos", Apagar outros (apaga os não marcados). states: '1' ligado, '0'."""
    def __init__(self, parent, states, count, on_toggle, on_others, height=26):
        self.states, self.on_toggle, self.on_others = states, on_toggle, on_others
        super().__init__(parent, states, count, height=height)

    def _click(self, event):
        i = self._index_at(event.x)
        if i is None:
            return
        if i == self._n():
            self.on_others()
        else:
            self.on_toggle(i + 1)

    def toggle(self, n):
        self.on_toggle(n)

    def redraw(self):
        self.delete('all')
        h = self.winfo_height()
        states = self.states.get()
        for i in range(self._n() + 1):
            x0, x1 = self._cell(i)
            base = self.cget('bg')
            if i == self._n():
                text, fg, fill = 'Apagar outros', MUTED, base
            else:
                on = states[i:i + 1] != '0'
                text, fg = ('Desligar', MUTED) if on else ('Ligar', WARN)
                fill = base if on else mix(base, WARN, 0.12)
            if i == self._hover:
                fill, fg = mix(base, '#ffffff', 0.07), TEXT
            self.shape(x0, 0, x1, h - 1, FREE_R, fill=fill)
            self.create_text((x0 + x1) / 2, h / 2, text=text, fill=fg, font=(FONT, 8))


class Swatches(_Canvas):
    """Paleta em círculos; o anel marca a cor atual. O último abre o seletor."""
    SIZE, GAP = 28, 10

    def __init__(self, parent, variable, colours, pick):
        super().__init__(parent, height=self.SIZE + 8, cursor='hand2')
        self.variable, self.colours, self.pick = variable, colours, pick
        self._hover = None
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Button-1>', self._click)
        self.bind('<Motion>', lambda e: self._set_hover(self._index_at(e.x, e.y)))
        self.bind('<Leave>', lambda _: self._set_hover(None))
        self.watch(variable)

    def _centre(self, i):
        return 4 + self.SIZE / 2 + i * (self.SIZE + self.GAP), 4 + self.SIZE / 2

    def _index_at(self, x, y):
        for i in range(len(self.colours) + 1):
            cx, cy = self._centre(i)
            if abs(x - cx) <= self.SIZE / 2 + 3 and abs(y - cy) <= self.SIZE / 2 + 3:
                return i
        return None

    def _set_hover(self, index):
        if index != self._hover:
            self._hover = index
            self.redraw()

    def _click(self, event):
        i = self._index_at(event.x, event.y)
        if i == len(self.colours):
            self.pick()
        elif i is not None:
            self.variable.set(self.colours[i])

    def redraw(self):
        self.delete('all')
        r = self.SIZE / 2
        current = self.variable.get().lower()
        for i, colour in enumerate(self.colours):
            x, y = self._centre(i)
            grow = 1.5 if i == self._hover else 0
            if colour.lower() == current:
                self.create_oval(x - r - 3, y - r - 3, x + r + 3, y + r + 3, outline=TEXT, width=2)
            self.create_oval(x - r + 1 - grow, y - r + 1 - grow, x + r - 1 + grow, y + r - 1 + grow,
                             fill=colour, outline='')
        x, y = self._centre(len(self.colours))
        custom = bool(current) and current not in [c.lower() for c in self.colours]
        hover = self._hover == len(self.colours)
        if custom:
            self.create_oval(x - r - 3, y - r - 3, x + r + 3, y + r + 3, outline=TEXT, width=2)
        self.create_oval(x - r + 1, y - r + 1, x + r - 1, y + r - 1,
                         fill=self.variable.get() if custom else (SURFACE_3 if hover else SURFACE_2),
                         outline='')
        # "+" desenhado
        mark = '#000000' if custom and _luma(self.variable.get()) > 0.6 else TEXT
        self.create_line(x - 5, y, x + 5, y, fill=mark, width=2, capstyle='round')
        self.create_line(x, y - 5, x, y + 5, fill=mark, width=2, capstyle='round')


def _luma(hex_colour):
    r, g, b = (int(hex_colour[i:i+2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class Slider(_Canvas):
    """Barra com puxador, clique, arraste, roda do mouse e setas."""
    def __init__(self, parent, variable, lo, hi, gradient=None, step=1):
        super().__init__(parent, height=28, cursor='hand2', takefocus=True)
        self.variable, self.lo, self.hi, self.gradient, self.unit = variable, lo, hi, gradient, step
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Button-1>', self.select)
        self.bind('<B1-Motion>', self.select)
        self.bind('<MouseWheel>', lambda e: self.step(1 if e.delta > 0 else -1))
        for key, amount in [('Left', -1), ('Right', 1), ('Down', -1), ('Up', 1)]:
            self.bind('<' + key + '>', lambda _e, n=amount: self.step(n))
        self.bind('<FocusIn>', lambda _: self.redraw())
        self.bind('<FocusOut>', lambda _: self.redraw())
        self.watch(variable)

    def set_value(self, value):
        self.variable.set(max(self.lo, min(self.hi, round(value))))
        return 'break'

    def step(self, amount):
        return self.set_value(self.variable.get() + amount * self.unit)

    def select(self, event):
        self.focus_set()
        span = max(1, self.winfo_width() - 24)
        self.set_value(self.lo + (self.hi - self.lo) * (event.x - 12) / span)

    def redraw(self):
        self.delete('all')
        w = max(30, self.winfo_width())
        y = 14
        frac = (max(self.lo, min(self.hi, self.variable.get())) - self.lo) / (self.hi - self.lo)
        x = 12 + (w - 24) * frac
        if self.gradient:
            a, b = self.gradient
            self.gradient_bar(12, w - 12, y, 6, a, b)
        else:
            self.create_line(12, y, w - 12, y, fill=SURFACE_3, width=6, capstyle='round')
            self.create_line(12, y, x, y, fill=ACCENT, width=6, capstyle='round')
        if self.has_focus():
            self.create_oval(x - 12, y - 12, x + 12, y + 12, fill=mix(BG, ACCENT, 0.35), outline='')
        self.create_oval(x - 8, y - 8, x + 8, y + 8, fill='#ffffff', outline='')


class Switch(_Canvas):
    """Interruptor ligado/desligado com rótulo clicável."""
    def __init__(self, parent, variable, text):
        super().__init__(parent, height=24, cursor='hand2', takefocus=True)
        self.variable, self.text = variable, text
        self.bind('<Configure>', lambda _: self.redraw())
        for seq in ('<Button-1>', '<space>', '<Return>'):
            self.bind(seq, lambda _: self.variable.set(not self.variable.get()))
        self.watch(variable)

    def redraw(self):
        self.delete('all')
        on = bool(self.variable.get())
        # Trilho em pílula; puxador concêntrico (pílula dentro de pílula).
        self.create_line(12, 12, 28, 12, width=20, capstyle='round',
                         fill=ACCENT if on else SURFACE_3)
        x = 28 if on else 12
        self.create_oval(x - 7, 5, x + 7, 19, fill='#ffffff' if on else MUTED, outline='')
        self.create_text(50, 12, anchor='w', text=self.text, fill=TEXT_2 if on else MUTED,
                         font=(FONT, 9))


def setup_theme(root):
    root.configure(bg=BG)
    # Toda janela do app (principal e diálogos) ganha a barra de título escura.
    for window_class in ('Tk', 'Toplevel'):
        root.bind_class(window_class, '<Map>', lambda e: dark_chrome(e.widget), add='+')
    root.update_idletasks()
    dark_chrome(root)
    root.minsize(460, 360)
    root.resizable(True, True)
    root.option_add('*Font', (FONT, 10))
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', background=BG, foreground=TEXT)
    style.configure('TFrame', background=BG)
    style.configure('TLabel', background=BG, foreground=TEXT)
    style.configure('TButton', background=SURFACE_2, foreground=TEXT, padding=9, borderwidth=0)
    style.map('TButton', background=[('active', SURFACE_3)])
    style.configure('TCheckbutton', background=BG, foreground=TEXT)
    style.map('TCheckbutton', background=[('active', BG)])
    style.configure('TEntry', fieldbackground=SURFACE_2, foreground=TEXT, insertcolor=TEXT)
    style.configure('TCombobox', fieldbackground=SURFACE_2, background=SURFACE_3, foreground=TEXT,
                    arrowcolor=TEXT_2, bordercolor=SURFACE_3, lightcolor=SURFACE_2, darkcolor=SURFACE_2, padding=4)
    style.map('TCombobox', fieldbackground=[('readonly', SURFACE_2)], foreground=[('readonly', TEXT)],
              selectbackground=[('readonly', SURFACE_2)], selectforeground=[('readonly', TEXT)],
              bordercolor=[('focus', ACCENT)])
    for option, value in (('background', SURFACE_2), ('foreground', TEXT),
                          ('selectBackground', ACCENT), ('selectForeground', ACCENT_TEXT)):
        root.option_add('*TCombobox*Listbox.' + option, value)
    style.configure('TSeparator', background=LINE)
    style.configure('Vertical.TScrollbar', background=SURFACE_3, troughcolor=BG, bordercolor=BG,
                    arrowcolor=MUTED, lightcolor=SURFACE_3, darkcolor=SURFACE_3)
    style.map('Vertical.TScrollbar', background=[('active', MUTED)])


TARGETS = [('all', 'Geral'), ('strip', 'Fita'), ('board', 'Placa-mãe'), ('ram', 'Memórias'),
           ('other', 'Outros')]
PC_TARGETS = ('board', 'ram', 'other')
PALETTE = FAVOURITES[:7]
RAINBOW = ['#ff4040', '#ffb040', '#f0f040', '#40e080', '#40a0ff', '#b060ff']


def section(parent, title, value=None, *, top_gap=18):
    """Título de seção (e um valor à direita, se houver)."""
    row = tk.Frame(parent, bg=parent.cget('bg'))
    row.pack(fill='x', pady=(top_gap, 6))
    tk.Label(row, text=title, bg=row.cget('bg'), fg=TEXT_2, font=(FONT, 10, 'bold')).pack(side='left')
    right = None
    if value is not None:
        right = tk.Label(row, text=value, bg=row.cget('bg'), fg=TEXT_2, font=(FONT, 10))
        right.pack(side='right')
    return right


def warning_banner(parent, variable, on_click, wraplength=300):
    """Aviso curto com ícone desenhado e botão Resolver."""
    banner = RoundBox(parent, radius=BANNER_R, pad=BANNER_PAD, fill=WARN_BG, outline='#4a3818')
    mark = _Canvas(banner.body, width=20, height=20)
    mark.pack(side='left', padx=(4, 8))
    draw_warning(mark, 1, 1, 18, WARN)
    tk.Label(banner.body, textvariable=variable, bg=WARN_BG, fg=WARN, wraplength=wraplength,
             justify='left', font=(FONT, 9)).pack(side='left', fill='x', expand=True)
    button = PillButton(banner.body, 'Resolver', on_click, radius=BANNER_BTN_R, height=30,
                        fill=WARN, hover='#ffd28c', fg='#2a1c05', font=(FONT, 9, 'bold'))
    button.configure(width=84)
    button.pack(side='right', padx=(8, 0))
    return banner


def later(widget, ms, func):
    """after() que é cancelado junto com o widget, em vez de disparar depois que ele fechou."""
    timers = widget.__dict__.get('_timers')
    if timers is None:
        timers = widget._timers = set()

        def close(event):
            while event.widget is widget and timers:
                widget.after_cancel(timers.pop())
        widget.bind('<Destroy>', close, add='+')

    def run():
        timers.discard(timer)
        func()
    timer = widget.after(ms, run)
    timers.add(timer)


def scrolling_text(parent, variable, max_lines=4):
    """Texto que cresce até max_lines e depois rola, para não empurrar os botões da janela."""
    frame = tk.Frame(parent, bg=BG)
    text = tk.Text(frame, width=1, height=1, wrap='word', bg=BG, fg=TEXT, bd=0, font=(FONT, 9),
                   highlightthickness=1, highlightbackground=BG, highlightcolor=ACCENT,
                   selectbackground=ACCENT, selectforeground=ACCENT_TEXT, state='disabled')
    text.pack(side='left', fill='both', expand=True)
    bar = ttk.Scrollbar(frame, orient='vertical', command=text.yview)
    text.configure(yscrollcommand=bar.set)

    waiting = []

    def fit(*_):
        lines = (text.count('1.0', 'end', 'displaylines') or (1,))
        lines = lines[0] if isinstance(lines, tuple) else lines
        text.configure(height=max(1, min(max_lines, lines)), takefocus=lines > max_lines)
        if lines > max_lines:
            bar.pack(side='right', fill='y', before=text)
        else:
            bar.pack_forget()

    def show(*_):
        text.configure(state='normal')
        text.delete('1.0', 'end')
        text.insert('1.0', variable.get())
        text.configure(state='disabled')
        cancel()
        waiting.append(text.after_idle(fit))

    def cancel():
        while waiting:
            text.after_cancel(waiting.pop())

    def close(_):
        cancel()  # um temporizador órfão chamaria a função de outra janela
        variable.trace_remove('write', trace)

    trace = variable.trace_add('write', show)
    text.bind('<Configure>', fit)
    text.bind('<Destroy>', close)
    show()
    return frame


class PanelViewport(tk.Frame):
    """Coluna central com largura máxima e rolagem quando os controles excedem a janela."""
    MAX_WIDTH = 900

    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, bd=0, highlightthickness=0, width=752, height=584)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.body = tk.Frame(self.canvas, bg=BG)
        self._window = self.canvas.create_window(0, 0, window=self.body, anchor='n')
        self.canvas.bind('<Configure>', self._resize)
        self.body.bind('<Configure>', self._measure)
        window = self.winfo_toplevel()
        window.bind('<MouseWheel>', self._wheel, add='+')
        window.bind('<FocusIn>', self._follow_focus, add='+')

    def _resize(self, event):
        self.canvas.coords(self._window, event.width / 2, 0)
        self.canvas.itemconfigure(self._window, width=min(event.width, self.MAX_WIDTH))
        self._measure()

    def _measure(self, _event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        content_height = self.body.winfo_reqheight()
        self.canvas.configure(scrollregion=(0, 0, width, max(height, content_height)))
        if content_height > height + 1:
            self.scrollbar.grid(row=0, column=1, sticky='ns', padx=(4, 0))
        else:
            self.scrollbar.grid_remove()
            self.canvas.yview_moveto(0)

    def _wheel(self, event):
        if str(event.widget).startswith(str(self) + '.') and self.scrollbar.winfo_manager():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units')
            return 'break'

    def _follow_focus(self, event):
        if not self.scrollbar.winfo_manager() or not str(event.widget).startswith(str(self.body) + '.'):
            return
        top = event.widget.winfo_rooty() - self.canvas.winfo_rooty()
        bottom = top + event.widget.winfo_height()
        height = self.canvas.winfo_height()
        if top < 0 or bottom > height:
            delta = top - 8 if top < 0 else bottom - height + 8
            self.canvas.yview_moveto((self.canvas.canvasy(0) + delta) / self.body.winfo_reqheight())


class LedPaletteWindow:
    """Editor de cores por pente, do LED da base para o do topo."""
    def __init__(self, parent, layout, saved, fallback, pick_colour, save):
        self.window = window = tk.Toplevel(parent, bg=BG)
        window.title('Cores por LED')
        window.transient(parent)
        window.minsize(420, 300)
        window.geometry('550x440')
        window.bind('<Escape>', lambda _: window.destroy())
        self.draft = {}

        shell = tk.Frame(window, bg=BG, padx=16, pady=14)
        shell.pack(fill='both', expand=True)
        tk.Label(shell, text='Cores por LED', bg=BG, fg=TEXT, font=(DISPLAY, 15, 'bold')).pack(anchor='w')
        total = sum(count for _, count in layout)
        tk.Label(shell, text=f'{total} LEDs detectados. O LED 1 fica na base de cada pente.',
                 bg=BG, fg=MUTED, wraplength=360, justify='left', font=(FONT, 9)).pack(anchor='w', pady=(2, 12))

        footer = tk.Frame(shell, bg=BG)
        footer.pack(side='bottom', fill='x', pady=(12, 0))
        PillButton(footer, 'Cancelar', window.destroy, height=38).pack(side='left', expand=True, fill='x', padx=(0, 4))

        def finish():
            save(self.draft)
            window.destroy()

        PillButton(footer, 'Salvar e aplicar', finish, height=38, fill=ACCENT,
                   hover=ACCENT_HOVER, fg=ACCENT_TEXT).pack(side='left', expand=True, fill='x', padx=(4, 0))

        viewport = PanelViewport(shell)
        viewport.pack(fill='both', expand=True)
        columns = min(12, max(count for _, count in layout))
        for number, (address, count) in enumerate(layout, start=1):
            existing = saved.get(address) or []
            colours = self.draft[address] = [existing[i] if i < len(existing) else fallback for i in range(count)]
            section(viewport.body, f'Pente {number}', f'{count} LEDs', top_gap=10)
            row = tk.Frame(viewport.body, bg=BG)
            row.pack(fill='x')
            row.grid_columnconfigure(tuple(range(columns)), weight=1, uniform='led')

            def paint(button, colour):
                button.colours.update(fill=colour, hover=mix(colour, BG, 0.18),
                                      fg=BG if _luma(colour) > 0.55 else '#ffffff')
                button.redraw()

            def edit(index, values, button):
                def chosen(colour):
                    values[index] = colour
                    paint(button, colour)
                pick_colour(window, values[index], chosen)

            for index, colour in enumerate(colours):
                button = PillButton(row, str(index + 1), None, radius=7, height=30, font=(FONT, 8, 'bold'))
                button.command = lambda i=index, values=colours, b=button: edit(i, values, b)
                paint(button, colour)
                y, x = divmod(index, columns)
                button.grid(row=y, column=x, sticky='ew', padx=(0, 4), pady=(0, 4))


def build_panel(frame, v, pick, apply_selection, set_power, effects, fix_conflicts,
                ram=None):
    """v: namespace com as variáveis Tk (target, mode, colour, brightness,
    temperature, effect, speed, pc_sync, power, status, warning_short, sticks,
    stick_count). ram: preview(t, sel, posições) → [lista de cores por pente] e
    open_order() para escolher a ordem dos pentes."""
    memory_effects = [*effects, *MEMORY_EFFECTS]
    effect_info = {key: (name, colour) for key, name, colour, _ in memory_effects}
    frame.configure(style='TFrame')

    def label(parent, text=None, fg=TEXT, **kwargs):
        return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=fg, **kwargs)

    viewport = PanelViewport(frame)
    viewport.pack(fill='both', expand=True)
    shell = viewport.body

    # Cabeçalho
    top = tk.Frame(shell, bg=BG)
    top.pack(fill='x')
    icon_label = tk.Label(top, bg=BG)
    icon_label.pack(side='left', padx=(0, 12))
    titles = tk.Frame(top, bg=BG)
    titles.pack(side='left')
    label(titles, 'Controle LED', font=(DISPLAY, 17, 'bold')).pack(anchor='w')
    label(titles, textvariable=v.power, fg=MUTED, font=(FONT, 9)).pack(anchor='w')

    banner = warning_banner(shell, v.warning_short, fix_conflicts)

    targets = Segmented(shell, v.target, TARGETS)
    targets.pack(fill='x', pady=(16, 0))

    workspace = tk.Frame(shell, bg=BG)
    workspace.pack(fill='x', pady=(12, 0))
    library = tk.Frame(workspace, bg=BG)
    controls = tk.Frame(workspace, bg=BG)

    arranged_wide = None

    def arrange(event):
        nonlocal arranged_wide
        wide = event.width >= 720
        if wide == arranged_wide:
            return
        arranged_wide = wide
        workspace.grid_columnconfigure(0, weight=5 if wide else 1)
        workspace.grid_columnconfigure(1, weight=4 if wide else 0)
        library.grid(row=0, column=0, sticky='new', padx=(0, 12 if wide else 0))
        controls.grid(row=0 if wide else 1, column=1 if wide else 0, sticky='new',
                      padx=(12 if wide else 0, 0), pady=(0 if wide else 16, 0))

    library.grid(row=0, column=0, sticky='new')
    controls.grid(row=1, column=0, sticky='new', pady=(16, 0))
    workspace.grid_columnconfigure(0, weight=1)
    workspace.bind('<Configure>', arrange)

    # Aba Memórias: quais pentes (1–4) recebem o comando.
    stick_box = tk.Frame(controls, bg=BG)
    stick_head = tk.Frame(stick_box, bg=BG)
    stick_head.pack(fill='x', pady=(0, 6))
    tk.Label(stick_head, text='Pentes', bg=BG, fg=TEXT_2, font=(FONT, 10, 'bold')).pack(side='left')
    order_link = tk.Label(stick_head, text='Calibrar ordem', bg=BG, fg=ACCENT,
                          cursor='hand2', takefocus=True, font=(FONT, 9))
    order_link.pack(side='right')
    for sequence in ('<Button-1>', '<Return>', '<space>'):
        order_link.bind(sequence, lambda _: ram and ram.open_order())
    order_link.bind('<Enter>', lambda _: order_link.configure(fg=ACCENT_SOFT))
    order_link.bind('<Leave>', lambda _: order_link.configure(fg=ACCENT))
    StickChips(stick_box, v.sticks, v.stick_count).pack(fill='x')
    StickPower(stick_box, v.stick_on, v.stick_count,
               lambda p: ram and ram.toggle(p), lambda: ram and ram.only_selected()).pack(
        fill='x', pady=(4, 0))
    stick_hint = tk.Label(stick_box, bg=BG, fg=MUTED, font=(FONT, 8), anchor='w')
    stick_hint.pack(fill='x', pady=(5, 0))

    usage_box = tk.Frame(controls, bg=BG)
    Switch(usage_box, v.ram_usage, 'Iluminar conforme uso da RAM').pack(fill='x')
    label(usage_box, 'Limita os LEDs de cada pente da base ao topo.\nPreserva as cores e o efeito escolhidos.',
          fg=MUTED, font=(FONT, 8), justify='left').pack(anchor='w', pady=(4, 0))
    usage_status = label(usage_box, textvariable=v.source_status, fg=MUTED, font=(FONT, 9))

    power_row = tk.Frame(controls, bg=BG)
    power_row.pack(fill='x', pady=(10, 0))
    PillButton(power_row, 'Ligar', lambda: set_power(True), height=38).pack(
        side='left', expand=True, fill='x', padx=(0, 4))
    PillButton(power_row, 'Desligar', lambda: set_power(False), height=38).pack(
        side='left', expand=True, fill='x', padx=(4, 0))
    Switch(controls, v.pc_sync, 'Controlar LEDs do PC (OpenRGB)').pack(fill='x', pady=(10, 0))

    Segmented(library, v.mode, [('colour', 'Cor'), ('white', 'Branco'), ('effect', 'Efeitos')],
              height=36).pack(fill='x')

    preview = _Canvas(controls, height=92, cursor='hand2')
    preview.pack(fill='x', before=power_row)
    preview.bind('<Button-1>', lambda _: pick())
    preview.bind('<Configure>', lambda _: update())

    destination_box = tk.Frame(controls, bg=BG)
    section(destination_box, 'Destinos do efeito', '')
    destination_picker = DestinationPicker(destination_box, v.effect_targets, v.effect)
    destination_picker.pack(fill='x')

    tools = tk.Frame(library, bg=BG)
    tools.pack(fill='x')
    effect_tools = tk.Frame(tools, bg=BG)
    effect_picker = EffectPicker(effect_tools, v.effect)
    effect_picker.pack(fill='x', pady=(10, 0))
    edit_leds = PillButton(effect_tools, 'Editar cores por LED', lambda: ram.edit_leds() if ram else None,
                          height=36)
    source_hint = label(effect_tools, textvariable=v.source_status, fg=MUTED, font=(FONT, 9),
                        justify='left', wraplength=420)
    speed_tools = tk.Frame(effect_tools, bg=BG)
    speed_label = section(speed_tools, 'Velocidade', '')
    Slider(speed_tools, v.speed, 0, 100, step=5).pack(fill='x')
    speed_ends = tk.Frame(speed_tools, bg=BG)
    speed_ends.pack(fill='x')
    label(speed_ends, 'Mais lento', fg=MUTED, font=(FONT, 8)).pack(side='left')
    label(speed_ends, 'Mais rápido', fg=MUTED, font=(FONT, 8)).pack(side='right')

    colour_tools = tk.Frame(tools, bg=BG)
    section(colour_tools, 'Cor')
    Swatches(colour_tools, v.colour, PALETTE, pick).pack(fill='x')
    white_amount = section(colour_tools, 'Branco na cor', '')
    Slider(colour_tools, v.white, 0, 100, gradient=('#ff2d55', '#ffe3e8'), step=5).pack(fill='x')

    white_tools = tk.Frame(tools, bg=BG)
    temperature_label = section(white_tools, 'Temperatura', '')
    Slider(white_tools, v.temperature, 0, 1000, gradient=('#ffba6b', '#cde4ff'), step=25).pack(fill='x')
    ends = tk.Frame(white_tools, bg=BG)
    ends.pack(fill='x')
    label(ends, 'Quente', fg=MUTED, font=(FONT, 8)).pack(side='left')
    label(ends, 'Frio', fg=MUTED, font=(FONT, 8)).pack(side='right')

    percent = section(controls, 'Brilho', '')
    bright_slider = Slider(controls, v.brightness, 1, 100, step=5)
    bright_slider.pack(fill='x')

    action = PillButton(controls, '', apply_selection, radius=12, height=42, fill=ACCENT,
                        hover=ACCENT_HOVER, fg=ACCENT_TEXT, font=(FONT, 11, 'bold'))
    action.pack(fill='x', pady=(22, 0))
    live_hint = tk.Label(controls, bg=BG, fg=MUTED, font=(FONT, 9), anchor='w', justify='left',
                         wraplength=340)
    live_hint.pack(fill='x', pady=(8, 0))

    footer = tk.Frame(shell, bg=BG)
    footer.pack(fill='x', pady=(16, 0))
    footer_status = tk.Label(footer, textvariable=v.status, bg=BG, fg=MUTED, wraplength=420,
                             justify='left', anchor='w', font=(FONT, 9))
    footer_status.pack(fill='x')
    footer.bind('<Configure>', lambda event: footer_status.configure(wraplength=max(120, event.width - 8)))
    brand = tk.Label(footer, text='System Bee Solutions ↗', bg=BG, fg=MUTED,
                     cursor='hand2', takefocus=True, font=(FONT, 8), pady=4)
    brand.pack(anchor='w', pady=(4, 0))
    brand.bind('<Enter>', lambda _: brand.configure(fg=ACCENT))
    brand.bind('<Leave>', lambda _: brand.configure(fg=MUTED))
    for sequence in ('<Button-1>', '<Return>', '<space>'):
        brand.bind(sequence, lambda _: webbrowser.open('https://systembee.com.br/'))

    def current_sel():
        return {k: getattr(v, k).get() for k in
                ('mode', 'colour', 'brightness', 'temperature', 'effect', 'speed', 'white', 'ram_usage')}

    def sticks_mode():
        return v.target.get() == 'ram' and ram is not None

    def general_effect():
        return v.target.get() == 'all' and v.mode.get() == 'effect'

    def general_destinations():
        return destination_picker.chosen()  # só os destinos que existem neste PC

    def composite_mode():
        return (general_effect() and ram is not None and v.pc_sync.get() and
                any(part in ('ram', 'board') for part in general_destinations()))

    def led_area():
        if composite_mode():
            return 110 if 'ram' in general_destinations() else 18
        return 52 + 22 + 30 if not sticks_mode() else 20 + v.stick_count.get() * 20 + 24

    def draw_led(t=None):
        """Parte animada da prévia: o LED (ou os pentes), no relógio do efeito."""
        t = time.time() if t is None else t
        preview.delete('led')
        with preview.layer('led'):  # uma imagem por quadro, não uma por LED
            _draw_led(t)

    def _draw_led(t):
        h = preview.winfo_height()
        sel = current_sel()
        if composite_mode():
            w = preview.winfo_width()
            destinations = general_destinations()
            if 'ram' in destinations:
                positions = list(range(1, v.stick_count.get() + 1))
                rows = ram.preview(t, sel, positions) or []
                top, bottom = 12, 60
                for index, row in enumerate(rows):
                    x = 18 + index * 20
                    preview.shape(x, top, x + 14, bottom, 4, fill=SURFACE_3,
                                  outline=ACCENT, width=1, tags='led')
                    step = (bottom - top - 6) / max(1, len(row))
                    for led, rgb in enumerate(reversed(row)):
                        y = top + 3 + led * step + step / 2
                        radius = max(1.2, min(3.2, step * 0.40))
                        preview.create_oval(x + 7 - radius, y - radius, x + 7 + radius, y + radius,
                                            fill=rgb_to_hex(rgb), outline='', tags='led')
                    preview.create_text(x + 7, 70, text=str(index + 1), fill=ACCENT_SOFT,
                                        font=(FONT, 7), tags='led')
                preview.create_text(18, 82, anchor='w', text='Memórias', fill=MUTED,
                                    font=(FONT, 8), tags='led')
            if 'board' in destinations:
                colours = ram.board_preview(t, sel) if hasattr(ram, 'board_preview') else []
                right = w - 18
                left, top, bottom = right - 76, h - 65, h - 27
                preview.shape(left, top, right, bottom, 7, fill=SURFACE_2,
                              outline=LINE, tags='led')
                count = max(1, len(colours))
                for index, rgb in enumerate(colours):
                    x = left + 10 + index * (56 / max(1, count - 1))
                    y = (top + bottom) / 2
                    preview.create_oval(x - 3, y - 3, x + 3, y + 3,
                                        fill=rgb_to_hex(rgb), outline='', tags='led')
                preview.create_text((left + right) / 2, h - 12, text='Placa-mãe', fill=MUTED,
                                    font=(FONT, 8), tags='led')
            return
        if sticks_mode():
            positions = [int(c) for c in v.sticks.get() if c.isdigit()]
            rows = ram.preview(t, sel, positions) or []
            x = 20
            for i, row in enumerate(rows):
                chosen = (i + 1) in positions
                top, bottom = 14, h - 24
                preview.shape(x, top, x + 14, bottom, 4, fill=SURFACE_3 if chosen else SURFACE_2,
                              outline=ACCENT if chosen else '', width=1, tags='led')
                step = (bottom - top - 8) / max(1, len(row))
                for k, rgb in enumerate(reversed(row)):  # LED 1 embaixo, como no pente
                    y = top + 4 + k * step + step / 2
                    c = rgb_to_hex(rgb)
                    radius = max(1.25, min(4, step * 0.43))
                    preview.create_oval(x + 7 - radius, y - radius, x + 7 + radius, y + radius,
                                        fill=c, outline='', tags='led')
                preview.create_text(x + 7, h - 12, text=str(i + 1), tags='led',
                                    fill=ACCENT_SOFT if chosen else MUTED,
                                    font=(FONT, 8, 'bold' if chosen else 'normal'))
                x += 20
            return
        colour = rgb_to_hex(fx_single(sel, t))
        glow = mix(SURFACE, colour, 1.0)
        cx, cy, r = 52, h / 2, 22
        for i in range(6, 0, -1):  # halo
            rr = r + i * 3
            preview.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline='', tags='led',
                                fill=mix(SURFACE, glow, 0.03 + (6 - i) * 0.05))
        preview.create_oval(cx - r, cy - r, cx + r, cy + r, fill=colour, outline='', tags='led')

    def draw_preview(mode, colour, effect_name, effect_colour):
        preview.delete('all')
        w, h = preview.winfo_width(), preview.winfo_height()
        preview.shape(0, 0, w - 1, h - 1, CARD_R, fill=SURFACE)
        cy = h / 2
        rainbow = mode == 'effect' and not effect_colour
        draw_led()
        name = name_for(colour)
        if mode == 'white':
            title, detail = 'Branco', 'Ajuste a temperatura abaixo'
        elif mode == 'effect':
            title = effect_name.partition(' · ')[0]
            detail = 'Cores próprias do efeito' if rainbow else (name or colour.upper())
        else:
            title = name or colour.upper()
            detail = colour.upper() + ' · clique para mais cores' if name else 'Clique para mais cores'
        if composite_mode():
            cy = 38
            names = {'ram': 'Memórias', 'board': 'Placa-mãe', 'strip': 'Fita ao Aplicar', 'other': 'Outros'}
            detail = ' · '.join(names[part] for part in general_destinations())
        elif sticks_mode():
            detail = 'Prévia das memórias'
        x = led_area()
        text_width = max(60, w - x - 12)
        preview.create_text(x, cy - 4, anchor='sw', text=title, fill=TEXT,
                            font=(DISPLAY, 14, 'bold'), width=text_width)
        preview.create_text(x, cy + 6, anchor='nw', fill=MUTED, font=(FONT, 9),
                            text=detail, width=text_width)

    tool_layout = None

    def update(*_):
        nonlocal tool_layout
        parts = v.parts.get().split(',') if v.pc_sync.get() else []
        if v.target.get() in PC_TARGETS and v.target.get() not in parts:
            v.target.set('all')
            return
        targets.set_visible([k for k, _ in TARGETS if k in parts or k not in PC_TARGETS])
        destination_picker.set_visible(['strip', *parts] if v.pc_sync.get() else ['ram', 'board', 'strip'])
        mode = v.mode.get()
        if general_effect():
            if not destination_box.winfo_manager():
                destination_box.pack(fill='x', before=preview, pady=(0, 10))
        else:
            destination_box.pack_forget()
        preview_height = 150 if composite_mode() else 92
        if int(float(preview.cget('height'))) != preview_height:
            preview.configure(height=preview_height)
        percent.configure(text=f'{v.brightness.get()}%')
        white_amount.configure(text='0% · cor pura' if not v.white.get() else f'{v.white.get()}%')
        temperature_label.configure(text=f'{round(v.temperature.get()/10)}% frio')
        effect_name, effect_colour = effect_info.get(v.effect.get(), ('Estático', True))
        reactive = v.effect.get() in REACTIVE_EFFECTS and (sticks_mode() or composite_mode())
        speed_label.configure(text=f'{v.speed.get()}%')
        layout = v.target.get(), mode, v.effect.get() if mode == 'effect' else None
        if layout != tool_layout:
            tool_layout = layout
            for part in (effect_tools, colour_tools, white_tools):
                part.pack_forget()
            if mode == 'effect':
                effect_tools.pack(fill='x')
                for widget in (source_hint, speed_tools):
                    widget.pack_forget()
                if reactive:
                    source_hint.pack(fill='x', pady=(6, 0))
                elif v.effect.get() not in STILL_EFFECTS:
                    speed_tools.pack(fill='x')
            if mode == 'white':
                white_tools.pack(fill='x')
            elif mode == 'colour' or effect_colour:
                colour_tools.pack(fill='x')
        catalogue = sticks_mode() or (v.target.get() == 'all' and v.pc_sync.get())
        effect_picker.set_ram(catalogue, v.detected_sticks.get(), v.sticks.get(),
                              general_destinations() if general_effect() else None)
        if (mode == 'effect' and sticks_mode() and v.effect.get() in PER_LED_EFFECTS and
                effect_picker.available(v.effect.get())):
            if not edit_leds.winfo_manager():
                edit_leds.pack(fill='x', pady=(8, 0))
        else:
            edit_leds.pack_forget()
        if sticks_mode():
            stick_box.pack(fill='x', before=power_row, pady=(12, 0))
            detected = v.detected_sticks.get()
            count = sum(str(number) in v.sticks.get() for number in range(1, min(detected, 9) + 1))
            stick_hint.configure(text=(f'{count} de {detected} pentes selecionados' if detected
                                       else 'Aguardando a detecção do OpenRGB.'))
        else:
            stick_box.pack_forget()
        if sticks_mode():
            usage_box.pack(fill='x', before=power_row, pady=(8, 0))
            if v.ram_usage.get():
                usage_status.pack(anchor='w', pady=(4, 0))
            else:
                usage_status.pack_forget()
        else:
            usage_box.pack_forget()
        # Placa-mãe e memórias (OpenRGB, no PC) mudam ao selecionar; a fita
        # (nuvem Tuya) só quando clica, para não mandar um comando a cada toque.
        target = v.target.get()
        local = v.pc_sync.get()
        strip = ram.strip_ready() if ram is not None and hasattr(ram, 'strip_ready') else True
        if local and target in PC_TARGETS:
            show_action, text, hint = False, '', ''
        elif local and target == 'all':
            strip_selected = mode != 'effect' or 'strip' in general_destinations()
            show_action, text = strip and strip_selected, 'Aplicar na fita'
            if mode == 'effect':
                hint = ('Os destinos do PC mudam ao selecionar; a fita muda ao clicar em Aplicar.'
                        if show_action else 'Os destinos selecionados mudam ao selecionar.')
            else:
                hint = 'A fita muda ao clicar em Aplicar.' if strip else ''
        else:
            show_action, text, hint = True, 'Aplicar na fita', ''
        action.set_text(text)
        live_hint.configure(text=hint)
        if show_action:
            # Ancora no brilho: o aviso pode estar fora da tela (texto vazio).
            action.pack(fill='x', pady=(22, 0), after=bright_slider)
        else:
            action.pack_forget()
        if hint:
            live_hint.pack(fill='x', pady=(8 if show_action else 22, 0), after=bright_slider)
            if show_action:
                live_hint.pack_configure(after=action)
        else:
            live_hint.pack_forget()
        colour = white_preview(v.temperature.get()) if mode == 'white' else v.colour.get()
        draw_preview(mode, colour, effect_name, effect_colour)

    def update_warning(*_):
        if v.warning_short.get():
            banner.pack(fill='x', pady=(16, 0), after=top)
        else:
            banner.pack_forget()

    for variable in (v.target, v.mode, v.colour, v.brightness, v.temperature, v.effect, v.pc_sync,
                     v.speed, v.sticks, v.stick_count, v.detected_sticks, v.white, v.effect_targets, v.ram_usage, v.parts):
        variable.trace_add('write', update)
    v.warning_short.trace_add('write', update_warning)
    update()
    update_warning()

    def set_icon(photo):
        icon_label.configure(image=photo)
        icon_label.image = photo

    def tick(t):
        """Chamado pelo relógio de animação; só redesenha o que se move."""
        if sticks_mode() or fx_animated(current_sel()):
            draw_led(t)

    return SimpleNamespace(set_icon=set_icon, tick=tick, redraw=update)


class MenuButton(_Canvas):
    """Item da barra de menu desenhada pelo app (a nativa do Windows é sempre clara)."""
    def __init__(self, parent, text, menu):
        self.text, self.menu, self.font = text, menu, (FONT, 9)
        self._hover = self._open = False
        width = tkfont.Font(font=self.font).measure(text) + 20
        super().__init__(parent, width=width, height=26, takefocus=True)
        self.bind('<Configure>', lambda _: self.redraw())
        self.bind('<Enter>', lambda _: self._enter())
        self.bind('<Leave>', lambda _: self._set('_hover', False))
        for seq in ('<Button-1>', '<Return>', '<space>', '<Down>'):
            self.bind(seq, lambda _: self.open())
        self.bind('<FocusIn>', lambda _: self.redraw())
        self.bind('<FocusOut>', lambda _: self.redraw())

    def _set(self, name, value):
        setattr(self, name, value)
        self.redraw()

    def open(self):
        # Clique no mesmo botão com o menu aberto: só fecha (a perda de foco já fechou).
        if self._open or time.monotonic() - self.menu.closed_at < 0.25 and self.menu.owner is self:
            return 'break'
        self._set('_open', True)

        def closed():
            if self.winfo_exists():
                self._set('_open', False)
        self.menu.post(self, self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 4, closed)
        return 'break'

    def _enter(self):
        # Com outro menu aberto, passar o mouse troca de menu, como na barra nativa.
        self._set('_hover', True)
        if PopupMenu.current is not None and PopupMenu.current is not self.menu:
            PopupMenu.current.close()
            self.open()

    def redraw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        active = self._hover or self._open
        if active or self.has_focus():
            self.shape(0, 0, w - 1, h - 1, FREE_R, fill=SURFACE_2 if active else BG,
                       outline=ACCENT if self.has_focus() else '')
        self.create_text(w / 2, h / 2, text=self.text, font=self.font,
                         fill=TEXT if active else TEXT_2)


MENU_R, MENU_PAD = 8, 4                    # Windows 11 arredonda a janela em ~8 px
MENU_ITEM_R = concentric(MENU_R, MENU_PAD)  # 4


class PopupMenu:
    """Menu suspenso desenhado pelo app. O tk.Menu do Windows mantém moldura e
    divisória claras, que não aceitam cor; este segue o tema escuro inteiro."""
    current = None

    def __init__(self, root):
        self.root, self.entries = root, []
        self.win = self.owner = None
        self.closed_at = 0.0
        self._rows, self._active, self._on_close = [], None, None

    def add_command(self, label, command):
        self.entries.append((label, command))

    def add_separator(self):
        self.entries.append(None)

    def post(self, owner, x, y, on_close=None):
        self.close()
        PopupMenu.current, self.owner, self._on_close = self, owner, on_close
        win = self.win = tk.Toplevel(self.root, bg=SURFACE_2)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        box = tk.Frame(win, bg=SURFACE_2, padx=MENU_PAD, pady=MENU_PAD)
        box.pack(fill='both', expand=True)
        font = tkfont.Font(font=(FONT, 10))
        width = max([font.measure(e[0]) for e in self.entries if e] + [120]) + 48
        self._rows = []
        for entry in self.entries:
            if entry is None:
                tk.Frame(box, bg=LINE, height=1).pack(fill='x', padx=8, pady=MENU_PAD)
                continue
            row = _Canvas(box, width=width, height=30, bg=SURFACE_2, cursor='hand2')
            row.pack(fill='x')
            index = len(self._rows)
            row.bind('<Enter>', lambda _e, i=index: self._highlight(i))
            row.bind('<ButtonRelease-1>', lambda _e, i=index: self._choose(i))
            row.bind('<Configure>', lambda _e, i=index: self._draw(i))
            self._rows.append((row, entry))
        win.bind('<Up>', lambda _: self._step(-1))
        win.bind('<Down>', lambda _: self._step(1))
        win.bind('<Return>', lambda _: self._active is not None and self._choose(self._active))
        win.bind('<space>', lambda _: self._active is not None and self._choose(self._active))
        win.bind('<Escape>', lambda _: self.close(refocus=True))
        win.bind('<FocusOut>', lambda _: win.after(1, self._focus_left))
        win.geometry(f'+{x}+{y}')
        win.deiconify()
        _round_window(win)
        win.focus_force()

    def _focus_left(self):
        if self.win is None:
            return
        try:
            focus = self.win.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        if focus is None or not str(focus).startswith(str(self.win)):
            self.close()

    def _draw(self, index):
        row, (label, _command) = self._rows[index]
        row.delete('all')
        w, h = row.winfo_width(), row.winfo_height()
        if index == self._active:
            row.shape(0, 0, w - 1, h - 1, MENU_ITEM_R, fill=SURFACE_3)
        row.create_text(12, h / 2, anchor='w', text=label, font=(FONT, 10),
                        fill=TEXT if index == self._active else TEXT_2)

    def _highlight(self, index):
        previous, self._active = self._active, index
        for i in {previous, index} - {None}:
            self._draw(i)

    def _step(self, amount):
        count = len(self._rows)
        start = -1 if self._active is None and amount > 0 else self._active or 0
        self._highlight((start + amount) % count)
        return 'break'

    def _choose(self, index):
        command = self._rows[index][1][1]
        self.close(refocus=True)
        self.root.after_idle(command)
        return 'break'

    def close(self, refocus=False):
        if self.win is None:
            return
        win, self.win, self._active, self._rows = self.win, None, None, []
        if PopupMenu.current is self:
            PopupMenu.current = None
        self.closed_at = time.monotonic()
        win.destroy()
        if refocus and self.owner is not None and self.owner.winfo_exists():
            self.owner.focus_set()
        if self._on_close:
            self._on_close()


def _round_window(win):
    """Cantos arredondados e borda fina do Windows 11 (ignorado no 10)."""
    if sys.platform != 'win32':
        return
    try:
        win.update_idletasks()
        hwnd = int(win.wm_frame(), 16)
        dwm = ctypes.windll.dwmapi
        for attribute, value in ((33, 2), (34, _colorref(LINE))):  # 2 = DWMWCP_ROUND
            value = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4)
    except (tk.TclError, ValueError, AttributeError, OSError):
        pass


def _dropdown(root):
    return PopupMenu(root)


def build_menu(root, settings, refresh, minimize, quit_app, extras=()):
    file_menu = _dropdown(root)
    file_menu.add_command(label='Minimizar para a bandeja', command=minimize)
    file_menu.add_separator()
    file_menu.add_command(label='Sair', command=quit_app)
    options = _dropdown(root)
    options.add_command(label='Configurações…', command=settings)
    for text, command in extras:
        options.add_command(label=text, command=command)
    options.add_separator()
    options.add_command(label='Atualizar estado da fita', command=refresh)
    # Barra no mesmo fundo da janela e da barra de título: uma peça só.
    bar = tk.Frame(root, bg=BG)
    first = root.pack_slaves()
    bar.pack(side='top', fill='x', padx=10, pady=(4, 0), **({'before': first[0]} if first else {}))
    buttons = [MenuButton(bar, 'Arquivo', file_menu), MenuButton(bar, 'Opções', options)]
    for button in buttons:
        button.pack(side='left', padx=(0, 2))
    # F10 abre o menu, como na barra nativa.
    root.bind('<F10>', lambda _: buttons[0].open())
    return bar
