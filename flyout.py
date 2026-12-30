"""Painel rápido da bandeja no visual do app.

Substitui o menu nativo do Windows. É montado uma vez e só mostrado/escondido,
então abre na hora; mostra "Enviando…/Aplicado" para cada toque.
"""
import ctypes
import time
import tkinter as tk
from tkinter import ttk

from effects import PER_LED_EFFECTS, REACTIVE_EFFECTS, STILL_EFFECTS, speed_percent
from interface import (BG, TEXT, MUTED, ACCENT, FONT, DISPLAY, PillButton,
                       ChipGrid, EffectPicker, Segmented, Slider, StickChips, Swatches,
                       section, warning_banner, Switch)
from palettes import FAVOURITES

WIDTH = 372
WHITES = [('0', 'Quente'), ('500', 'Neutro'), ('1000', 'Frio')]
SCOPES = [('all', 'Geral'), ('strip', 'Fita'), ('board', 'Placa-mãe'), ('ram', 'Memórias'),
          ('other', 'Outros')]


class SmallSwatches(Swatches):
    SIZE, GAP = 24, 8


def tray_icon_class(on_click):
    """Abre o mesmo painel nos cliques esquerdo e direito da bandeja."""
    from pystray import _win32
    buttons = (_win32.win32.WM_LBUTTONUP, getattr(_win32.win32, 'WM_RBUTTONUP', 0x0205))

    class TrayIcon(_win32.Icon):
        def _on_notify(self, wparam, lparam):
            if lparam in buttons:
                on_click()
                return
            return super()._on_notify(wparam, lparam)
    return TrayIcon


def _round_corners(win):
    """Cantos arredondados nativos do Windows 11 (ignorado em versões antigas)."""
    try:
        hwnd = int(win.wm_frame(), 16)
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
    except Exception:
        pass


def _anchor(win):
    try:
        import win32api
        cx, cy = win32api.GetCursorPos()
        left, top, right, bottom = win32api.GetMonitorInfo(
            win32api.MonitorFromPoint((cx, cy), 2))['Work']
    except Exception:
        cx, cy = win.winfo_pointerxy()
        left, top, right, bottom = 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()
    return cx, cy, left, top, right, bottom


def _place(win, height, anchor):
    """Mantém o painel na mesma âncora ao trocar seções ou abrir o seletor."""
    cx, cy, left, top, right, bottom = anchor
    width = min(WIDTH, right - left - 16)
    height = min(height, bottom - top - 16)
    x = max(left + 8, min(cx - width // 2, right - width - 8))
    y = bottom - height - 8 if cy > (top + bottom) / 2 else top + 8
    win.geometry(f'{width}x{height}+{x}+{y}')


class TrayFlyout:
    def __init__(self, root, ctx):
        self.root, self.ctx = root, ctx
        self.win = None
        self.visible = False
        self.closed_at = 0
        self._syncing = False
        self._slider_timer = self._pending_sliders = self._resize_job = None

    # ---- abrir/fechar
    def toggle(self):
        if self.visible:
            self.hide()
        elif time.time() - self.closed_at > 0.3:  # o clique que fechou não reabre
            self.show()

    def show(self):
        if self.win is None:
            self._build()
        self._origin = _anchor(self.win)
        self._sync(reset_view=True)
        win = self.win
        self.visible = True
        self._fit()
        win.deiconify()
        _round_corners(win)
        win.lift()
        self.target_control.focus_force()

    def prepare(self):
        """Monta o painel com antecedência (a primeira abertura também fica instantânea)."""
        if self.win is None:
            self._build()

    def hide(self):
        if self.win is not None and self.visible:
            self.visible = False
            self._flush_sliders()
            self.win.withdraw()
            self.closed_at = time.time()

    close = hide

    def _maybe_hide(self):
        if not self.visible:
            return
        try:
            focused = self.win.focus_get()
        except (KeyError, tk.TclError):
            focused = None
        if focused is None or not str(focused).startswith(str(self.win)):
            self.hide()

    def _request_fit(self):
        if self.visible and self._resize_job is None:
            self._resize_job = self.win.after_idle(self._fit)

    def _fit(self):
        self._resize_job = None
        if self.visible:
            self.win.update_idletasks()
            height = self.content.winfo_reqheight()
            self.viewport.configure(scrollregion=(0, 0, self.content.winfo_width(), height))
            overflow = height > self._origin[5] - self._origin[3] - 16
            if overflow and not self.scrollbar.winfo_manager():
                self.scrollbar.pack(side='right', fill='y', before=self.viewport)
            elif not overflow:
                self.scrollbar.pack_forget()
                self.viewport.yview_moveto(0)
            _place(self.win, height, self._origin)

    def _scroll(self, event):
        if self.scrollbar.winfo_manager():
            self.viewport.yview_scroll(-1 if event.delta > 0 else 1, 'units')
            return 'break'

    def _ensure_visible(self, event):
        widget = event.widget
        if not self.visible or not self.scrollbar.winfo_manager() or not str(widget).startswith(str(self.content) + '.'):
            return
        offset = widget.winfo_rooty() - self.viewport.winfo_rooty()
        bottom = offset + widget.winfo_height()
        viewport_height = self.viewport.winfo_height()
        if offset < 0 or bottom > viewport_height:
            movement = offset - 4 if offset < 0 else bottom - viewport_height + 4
            position = self.viewport.canvasy(0) + movement
            self.viewport.yview_moveto(max(0, position) / self.content.winfo_reqheight())

    def _send(self, changes):
        if not self._syncing:
            self._flush_sliders()
            target = self.target.get()
            self.ctx.quick(changes, target, self._positions(target))

    def _positions(self, target):
        return tuple(int(item) for item in self.ctx.sticks.get() if item.isdigit()) if target == 'ram' else None

    def _power(self, on):
        self._flush_sliders()
        target = self.target.get()
        self.ctx.power(on, target, self._positions(target))

    def _build(self):
        ctx = self.ctx
        win = self.win = tk.Toplevel(self.root, bg=BG)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        self.viewport = tk.Canvas(win, bg=BG, bd=0, highlightthickness=0, yscrollincrement=24)
        self.viewport.pack(side='left', fill='both', expand=True)
        self.scrollbar = ttk.Scrollbar(win, orient='vertical', command=self.viewport.yview)
        self.viewport.configure(yscrollcommand=self.scrollbar.set)
        box = self.content = tk.Frame(self.viewport, bg=BG, padx=18, pady=16)
        content = self.viewport.create_window(0, 0, window=box, anchor='nw')
        self.viewport.bind('<Configure>', lambda e: self.viewport.itemconfigure(content, width=e.width))
        box.bind('<Configure>', lambda _: self._request_fit())

        def label(parent, text='', fg=MUTED, font=None, **kw):
            return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=fg,
                            font=font or (FONT, 9), **kw)

        head = tk.Frame(box, bg=BG)
        head.pack(fill='x')
        self.icon_label = tk.Label(head, bg=BG)
        self.icon_label.pack(side='left', padx=(0, 12))
        titles = tk.Frame(head, bg=BG)
        titles.pack(side='left', fill='x', expand=True)
        label(titles, 'Controle LED', fg=TEXT, font=(DISPLAY, 13, 'bold')).pack(anchor='w')
        self.subtitle = label(titles, wraplength=230, justify='left')
        self.subtitle.pack(anchor='w')
        self.anchor = head
        self.banner = warning_banner(box, ctx.warning, self._then(ctx.open_conflicts), wraplength=170)

        self.target = tk.StringVar(win, 'all')
        self.target_control = Segmented(box, self.target, SCOPES, height=34, font_size=8)
        self.target_control.pack(fill='x', pady=(14, 0))
        self.stick_control = StickChips(box, ctx.sticks, ctx.stick_count, height=31)

        power = tk.Frame(box, bg=BG)
        self.power_row = power
        power.pack(fill='x', pady=(10, 0))
        PillButton(power, 'Ligar', lambda: self._power(True), height=35).pack(
            side='left', expand=True, fill='x', padx=(0, 4))
        PillButton(power, 'Desligar', lambda: self._power(False), height=35).pack(
            side='left', expand=True, fill='x', padx=(4, 0))

        self.view = tk.StringVar(win, 'colour')
        Segmented(box, self.view, [('colour', 'Cor e branco'), ('effect', 'Efeitos')],
                  height=32).pack(fill='x', pady=(14, 0))
        controls = tk.Frame(box, bg=BG)
        controls.pack(fill='x', pady=(10, 0))
        self.colour_controls = tk.Frame(controls, bg=BG)
        self.colour = tk.StringVar()
        SmallSwatches(self.colour_controls, self.colour, FAVOURITES,
                      self._then(lambda: ctx.pick_colour(self.target.get(), self._positions(self.target.get())))).pack(fill='x')
        self.colour.trace_add('write', lambda *_: self.colour.get() and
                              self._send({'mode': 'colour', 'colour': self.colour.get()}))
        self.white = tk.StringVar()
        ChipGrid(self.colour_controls, self.white, WHITES, columns=3, chip_h=30).pack(fill='x', pady=(8, 0))
        self.white.trace_add('write', lambda *_: self.white.get() and
                             self._send({'mode': 'white', 'temperature': int(self.white.get())}))

        self.effect = tk.StringVar(win)
        self.effect_picker = EffectPicker(controls, self.effect, on_layout=self._request_fit)
        self.edit_leds = PillButton(controls, 'Editar cores por LED', self._then(ctx.edit_leds), height=34)
        self.matrix_colour = PillButton(controls, 'Cor da chuva', self._then(
            lambda: ctx.pick_colour('ram', self._positions('ram'), 'matrix')), height=34)
        self.speed_controls = tk.Frame(controls, bg=BG)
        self.speed_value = section(self.speed_controls, 'Velocidade', '')
        self.speed = tk.IntVar(win, 50)
        Slider(self.speed_controls, self.speed, 0, 100, step=5).pack(fill='x')

        self.ram_usage = tk.BooleanVar(win, False)
        self.usage_control = Switch(box, self.ram_usage, 'Iluminar conforme uso da RAM')
        self.ram_usage.trace_add('write', lambda *_: self._send({'ram_usage': self.ram_usage.get()}))

        self.percent = section(box, 'Brilho', '')
        self.bright = tk.IntVar(value=100)
        Slider(box, self.bright, 1, 100, step=5).pack(fill='x')
        self.bright.trace_add('write', lambda *_: self._slider_changed('brightness', self.bright, self.percent))
        self.speed.trace_add('write', lambda *_: self._slider_changed('speed', self.speed, self.speed_value))
        self.effect.trace_add('write', self._effect_changed)
        self.target.trace_add('write', self._target_changed)
        ctx.sticks.trace_add('write', lambda *_: self._layout())
        ctx.detected_sticks.trace_add('write', lambda *_: self._layout())
        self.view.trace_add('write', lambda *_: self._layout() if not self._syncing else None)

        label(box, textvariable=ctx.status, wraplength=300, justify='left',
              anchor='w').pack(fill='x', pady=(14, 0))
        ctx.status.trace_add('write', lambda *_: self._request_fit())

        foot = tk.Frame(box, bg=BG)
        foot.pack(fill='x', pady=(12, 0))
        for text, fn, side in [('Abrir controles', lambda: ctx.open_main(self.target.get()), 'left'),
                               ('Rotinas e perfis', ctx.open_auto, 'left'),
                               ('Sair', ctx.quit, 'right')]:
            base = ACCENT if side == 'left' else MUTED
            link = label(foot, text, fg=base, cursor='hand2', takefocus=True)
            link.pack(side=side, padx=(0, 14) if side == 'left' else 0)
            link.bind('<Button-1>', lambda _e, f=fn: self._then(f)())
            link.bind('<Return>', lambda _e, f=fn: self._then(f)())
            link.bind('<Enter>', lambda _e, w=link: w.configure(fg=TEXT))
            link.bind('<Leave>', lambda _e, w=link, c=base: w.configure(fg=c))

        win.bind('<Escape>', lambda _: self.hide())
        win.bind('<FocusOut>', lambda _: win.after(150, self._maybe_hide))
        win.bind('<FocusIn>', self._ensure_visible)
        win.bind('<MouseWheel>', self._scroll)
        self._sync(reset_view=True)

    def _then(self, fn):
        def run(*_):
            self.hide()
            fn()
        return run

    def _slider_changed(self, key, variable, label):
        label.configure(text=f'{variable.get()}%')
        if self._syncing:
            return
        target = self.target.get()
        positions = self._positions(target)
        if self._pending_sliders and self._pending_sliders[:2] != (target, positions):
            self._flush_sliders()
        if self._pending_sliders is None:
            self._pending_sliders = (target, positions, {})
        self._pending_sliders[2][key] = variable.get()
        if self._slider_timer is not None:
            self.win.after_cancel(self._slider_timer)
        self._slider_timer = self.win.after(280 if target in ('strip', 'all') else 100, self._flush_sliders)

    def _flush_sliders(self):
        if self._slider_timer is not None:
            self.win.after_cancel(self._slider_timer)
            self._slider_timer = None
        if self._pending_sliders:
            target, positions, changes = self._pending_sliders
            self._pending_sliders = None
            self.ctx.quick(changes, target, positions)

    def _effect_changed(self, *_):
        if not self._syncing and self.effect.get():
            self._layout()
            self._send({'mode': 'effect', 'effect': self.effect.get()})

    def _target_changed(self, *_):
        if not self._syncing:
            self._flush_sliders()
            self._sync(reset_view=True)

    def _update_effect_availability(self):
        self.effect_picker.set_ram(self.target.get() == 'ram', self.ctx.detected_sticks.get(),
                                   self.ctx.sticks.get())

    def _layout(self):
        if self.target.get() == 'ram':
            self.stick_control.pack(fill='x', pady=(8, 0), before=self.power_row)
        else:
            self.stick_control.pack_forget()
        if self.target.get() == 'ram':
            self.usage_control.pack(fill='x', pady=(8, 0), after=self.power_row)
        else:
            self.usage_control.pack_forget()
        self._update_effect_availability()
        if self.view.get() == 'effect':
            self.colour_controls.pack_forget()
            if not self.effect_picker.winfo_manager():
                self.effect_picker.pack(fill='x')
        else:
            self.effect_picker.pack_forget()
            self.colour_controls.pack(fill='x')
        if self.view.get() == 'effect' and self.effect.get() not in REACTIVE_EFFECTS | STILL_EFFECTS | {''}:
            self.speed_controls.pack(fill='x')
        else:
            self.speed_controls.pack_forget()
        if (self.view.get() == 'effect' and self.effect.get() in PER_LED_EFFECTS
                and self.effect_picker.available(self.effect.get())):
            if not self.edit_leds.winfo_manager():
                self.edit_leds.pack(fill='x', pady=(8, 0))
        else:
            self.edit_leds.pack_forget()
        if self.view.get() == 'effect' and self.target.get() == 'ram' and self.effect.get() == 'matrix':
            self.matrix_colour.pack(fill='x', pady=(8, 0))
        else:
            self.matrix_colour.pack_forget()
        self._request_fit()

    def _sync(self, reset_view=False):
        """Traz o painel para o estado atual sem disparar envios."""
        self._syncing = True
        try:
            available = self.ctx.targets()
            if self.target.get() not in available:
                self.target.set('all')
                reset_view = True
            self.target_control.set_visible(available)
            target = self.target.get()
            sel = self.ctx.selection(target)
            self.ram_usage.set(bool(sel.get('ram_usage', False)))
            mode = sel.get('mode')
            if reset_view:
                self.view.set('effect' if mode == 'effect' else 'colour')
            self.colour.set(sel.get('colour', '') if mode == 'colour' else '')
            self.white.set(str(sel.get('temperature')) if mode == 'white' else '')
            self.effect.set(sel.get('effect', '') if mode == 'effect' else '')
            if not self._pending_sliders or self._pending_sliders[0] != target:
                self.bright.set(sel.get('brightness', 100))
                self.speed.set(speed_percent(sel.get('speed')))
        finally:
            self._syncing = False
        photo = self.ctx.icon_image(target, 36)
        self.icon_label.configure(image=photo)
        self.icon_label.image = photo
        self.subtitle.configure(text=self.ctx.subtitle(target))
        if self.ctx.warning.get():
            self.banner.pack(fill='x', pady=(14, 0), after=self.anchor)
        else:
            self.banner.pack_forget()
        self._layout()

    def refresh(self):
        """Atualiza o painel aberto (ex.: depois de aplicar)."""
        if self.visible:
            self._sync()
