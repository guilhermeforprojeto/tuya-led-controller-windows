"""Janela de configuração: chaves da Tuya, início com o Windows e OpenRGB."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from interface import later, scrolling_text
from tuya_devices import REGIONS, region_of

KEYS = [('client_id', 'Access ID / Client ID'), ('secret', 'Access Secret'), ('device_id', 'Device ID')]
WIDE = 43


class SettingsWindow:
    """app: config, pc_sync(), busy(), store(novos), saved(novos), scan(), describe(achados, outros),
    find_openrgb(caminho), startup_enabled() e set_startup(ligado)."""

    def __init__(self, root, app):
        self.app = app
        win = self.win = tk.Toplevel(root)
        win.title('Configuração Tuya')
        win.resizable(False, False)
        win.transient(root)
        win.grab_set()
        box = ttk.Frame(win, padding=18)
        box.pack()
        self._tuya(box)
        ttk.Separator(box).pack(fill='x', pady=6)
        config = app.config
        self.startup = self._check(box, 'Iniciar aplicativo com o Windows', app.startup_enabled())
        self.led_start = self._check(box, 'Ligar LEDs ao iniciar com o Windows', config.get('led_on_start', False))
        self.led_stop = self._check(box, 'Desligar LEDs ao desligar/reiniciar o PC',
                                    config.get('led_off_shutdown', False))
        ttk.Separator(box).pack(fill='x', pady=6)
        self.pc_sync = self._check(box, 'Sincronizar placa-mãe e memórias (OpenRGB)', app.pc_sync())
        self.other_sync = self._check(box, 'Incluir placa de vídeo, teclado, mouse e outros',
                                      config.get('other_sync', False))
        self._openrgb(box)
        ttk.Label(box, text='Inicia após entrar na sua conta, na bandeja.\nDesligamento requer app aberto e internet.\n'
                  'Fechar a janela mantém o app ativo; Sair encerra.', wraplength=320).pack(anchor='w', pady=8)
        ttk.Button(box, text='Salvar e testar conexão', command=self.save).pack(fill='x')
        ttk.Label(box, text='As chaves ficam em um arquivo local no seu perfil.').pack(pady=(10, 0))

    @staticmethod
    def _check(box, text, value):
        variable = tk.BooleanVar(value=value)
        ttk.Checkbutton(box, text=text, variable=variable).pack(anchor='w')
        return variable

    def _tuya(self, box):
        ttk.Label(box, text='Use as chaves e o data center do projeto vinculado à fita.',
                  justify='left').pack(anchor='w', pady=(0, 12))
        self.entries = {}
        for key, label in KEYS:
            ttk.Label(box, text=label).pack(anchor='w')
            var = self.entries[key] = tk.StringVar(value=self.app.config[key])
            ttk.Entry(box, textvariable=var, width=WIDE, show='*' if key == 'secret' else '').pack(pady=(2, 9))
        ttk.Label(box, text='Data center do projeto').pack(anchor='w')
        self.regions = {name: key for key, name, _ in REGIONS}
        current = region_of(self.app.config)
        self.region = tk.StringVar(value=next(n for n, key in self.regions.items() if key == current))
        ttk.Combobox(box, textvariable=self.region, values=list(self.regions), state='readonly').pack(
            fill='x', pady=(2, 9))

    # ---- OpenRGB
    def _openrgb(self, box):
        self.openrgb_path = tk.StringVar(value=self.app.config.get('openrgb_path') or '')
        located = self.app.find_openrgb(self.openrgb_path.get())
        self.pc_info = tk.StringVar(value='Requer o OpenRGB aberto com o servidor SDK ativo.' if located else
                                    'OpenRGB não encontrado neste PC. Instale-o ou indique onde está.')
        self.found = queue.Queue()
        buttons = ttk.Frame(box)
        buttons.pack(fill='x', pady=(6, 0))
        self.verify_button = ttk.Button(buttons, text='Verificar dispositivos', command=self.verify)
        self.verify_button.pack(side='left', expand=True, fill='x', padx=(0, 4))
        ttk.Button(buttons, text='Localizar OpenRGB…', command=self.locate).pack(
            side='left', expand=True, fill='x', padx=(4, 0))
        scrolling_text(box, self.pc_info).pack(fill='x', pady=(4, 0))

    def locate(self):
        chosen = filedialog.askopenfilename(parent=self.win, title='Localizar o OpenRGB',
                                            filetypes=[('OpenRGB', 'OpenRGB.exe'), ('Programas', '*.exe')])
        if chosen:
            self.openrgb_path.set(chosen)
            self.pc_info.set('OpenRGB: ' + chosen + '\nSalve para usar este caminho.')

    def verify(self):
        # Nova detecção no OpenRGB: encontra o que foi ligado depois de abrir.
        if self.verify_button.instate(['disabled']):
            return
        self.verify_button.state(['disabled'])
        self.pc_info.set('Procurando dispositivos novos… (até 10 segundos)')
        # Só o necessário vai para a thread: as variáveis do Tk pertencem à da janela.
        include_other, found, scan, describe = self.other_sync.get(), self.found, self.app.scan, self.app.describe

        def run():
            try:
                found.put(describe(scan(), include_other))
            except Exception as exc:
                found.put(str(exc))
        threading.Thread(target=run, daemon=True).start()
        later(self.win, 200, self._verified)

    def _verified(self):
        try:
            text = self.found.get_nowait()
        except queue.Empty:
            later(self.win, 200, self._verified)
            return
        self.pc_info.set(text)
        self.verify_button.state(['!disabled'])

    # ---- salvar
    def save(self):
        if self.app.busy():
            messagebox.showinfo('Aguarde', 'Espere o comando atual terminar.', parent=self.win)
            return
        new = {key: var.get().strip() for key, var in self.entries.items()}
        filled = [bool(value) for value in new.values()]
        if not all(filled) and (any(filled) or not self.pc_sync.get()):
            messagebox.showerror('Configuração', 'Preencha os três campos da Tuya.', parent=self.win)
            return
        new.update(led_on_start=self.led_start.get(), led_off_shutdown=self.led_stop.get(),
                   pc_sync=self.pc_sync.get(), other_sync=self.other_sync.get(),
                   region=self.regions[self.region.get()], openrgb_path=self.openrgb_path.get(),
                   tuya_profile=None)  # relê o que o controlador aceita
        previous = self.app.startup_enabled()
        try:
            self.app.set_startup(self.startup.get())
            self.app.store(new)
        except OSError:
            try:
                self.app.set_startup(previous)
            except OSError:
                pass
            messagebox.showerror('Configuração', 'Não foi possível salvar. Confira as permissões do Windows.',
                                 parent=self.win)
            return
        self.win.destroy()
        self.app.saved(new)
