"""Consultas ao Windows (winproc) com kernel32, user32 e registro simulados."""
import ctypes
import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import winproc


class FakeKernel:
    """Toolhelp32 de mentira: devolve os processos informados, um por vez."""

    def __init__(self, processes, snapshot=123, fail_on_next=False):
        self.items = list(processes)
        self.index = 0
        self.fail_on_next = fail_on_next
        self.CreateToolhelp32Snapshot = Mock(return_value=snapshot)
        self.CloseHandle = Mock()

    def _fill(self, ref):
        if self.index >= len(self.items):
            return False
        ref._obj.th32ProcessID, ref._obj.szExeFile = self.items[self.index]
        self.index += 1
        return True

    def Process32FirstW(self, _snap, ref):
        return self._fill(ref)

    def Process32NextW(self, _snap, ref):
        if self.fail_on_next:
            raise OSError('falha no meio da lista')
        return self._fill(ref)


class FakeUser:
    """Janelas: {hwnd: dict(visible, owner, title, pid)}."""

    def __init__(self, windows=None, foreground=0):
        self.windows = windows or {}
        self.foreground = foreground

    def GetForegroundWindow(self):
        return self.foreground

    def GetWindowThreadProcessId(self, hwnd, ref):
        ref._obj.value = self.windows[hwnd]['pid']
        return 1

    def IsWindowVisible(self, hwnd):
        return self.windows[hwnd].get('visible', True)

    def GetWindow(self, hwnd, _relation):
        return self.windows[hwnd].get('owner', 0)

    def GetWindowTextLengthW(self, hwnd):
        return len(self.windows[hwnd].get('title', ''))

    def GetWindowTextW(self, hwnd, buffer, _size):
        buffer.value = self.windows[hwnd]['title']

    def EnumWindows(self, callback, extra):
        for hwnd in self.windows:
            callback(hwnd, extra)


@contextmanager
def windows_api(kernel=None, user=None):
    libraries = {'kernel32': kernel, 'user32': user}
    with patch.object(winproc.ctypes, 'WinDLL', lambda name, **_: libraries[name]):
        yield


@unittest.skipUnless(os.name == 'nt', 'Usa ctypes do Windows')
class ProcessListTests(unittest.TestCase):
    def test_lists_every_process_and_closes_the_snapshot(self):
        kernel = FakeKernel([(4, 'System'), (10, 'Chrome.EXE'), (11, 'chrome.exe')])
        with windows_api(kernel):
            self.assertEqual(winproc.processes(), {4: 'System', 10: 'Chrome.EXE', 11: 'chrome.exe'})
        kernel.CloseHandle.assert_called_once_with(123)

    def test_names_are_lowercase_and_unique(self):
        with windows_api(FakeKernel([(10, 'Chrome.EXE'), (11, 'chrome.exe')])):
            self.assertEqual(winproc.process_names(), {'chrome.exe'})

    def test_invalid_snapshot_returns_nothing(self):
        for invalid in (None, ctypes.wintypes.HANDLE(-1).value):
            kernel = FakeKernel([(1, 'a.exe')], snapshot=invalid)
            with windows_api(kernel):
                self.assertEqual(winproc.processes(), {})
            kernel.CloseHandle.assert_not_called()

    def test_snapshot_is_closed_even_when_the_listing_fails(self):
        kernel = FakeKernel([(1, 'a.exe')], fail_on_next=True)
        with windows_api(kernel), self.assertRaises(OSError):
            winproc.processes()
        kernel.CloseHandle.assert_called_once_with(123)

    def test_real_listing_contains_this_process(self):
        self.assertTrue(winproc.processes()[os.getpid()].lower().endswith('.exe'))

    def test_foreground_process_is_lowercase(self):
        user = FakeUser({7: {'pid': 20}}, foreground=7)
        with windows_api(FakeKernel([(20, 'Game.EXE')]), user):
            self.assertEqual(winproc.foreground_process(), 'game.exe')

    def test_foreground_without_window_or_with_unknown_process_is_empty(self):
        with windows_api(user=FakeUser(foreground=0)):
            self.assertEqual(winproc.foreground_process(), '')
        with windows_api(FakeKernel([(1, 'a.exe')]), FakeUser({7: {'pid': 99}}, foreground=7)):
            self.assertEqual(winproc.foreground_process(), '')

    def test_windowed_apps_keeps_only_visible_titled_main_windows_once(self):
        kernel = FakeKernel([(1, 'zeta.exe'), (2, 'Alpha.exe'), (3, 'hidden.exe'), (4, 'owned.exe'),
                             (5, 'untitled.exe'), (6, 'Explorer.EXE')])
        user = FakeUser({
            1: {'pid': 1, 'title': 'Zeta'},
            2: {'pid': 2, 'title': 'Primeira janela'},
            3: {'pid': 2, 'title': 'Segunda janela'},
            4: {'pid': 3, 'title': 'Oculta', 'visible': False},
            5: {'pid': 4, 'title': 'Diálogo', 'owner': 1},
            6: {'pid': 5, 'title': ''},
            7: {'pid': 6, 'title': 'Área de trabalho'},
            8: {'pid': 77, 'title': 'Processo que já saiu'},
        })
        with windows_api(kernel, user):
            self.assertEqual(winproc.windowed_apps(),
                             [('Alpha.exe', 'Primeira janela'), ('zeta.exe', 'Zeta')])


class OtherSystemsTests(unittest.TestCase):
    def test_every_query_is_empty_outside_windows(self):
        with patch.object(winproc, 'os', SimpleNamespace(name='posix')):
            self.assertEqual(winproc.processes(), {})
            self.assertEqual(winproc.foreground_process(), '')
            self.assertEqual(winproc.windowed_apps(), [])
            self.assertEqual(winproc.installed_programs(), [])
            self.assertEqual(winproc.store_apps(), [])


class RemovalCommandTests(unittest.TestCase):
    CODE = '{01234567-89ab-cdef-0123-456789abcdef}'

    def test_repair_command_becomes_silent_removal(self):
        for text in (f'MsiExec.exe /I{self.CODE}', f'msiexec /x {self.CODE}',
                     fr'"C:\Windows\System32\MsiExec.exe" /I{self.CODE}'):
            self.assertEqual(winproc.removal_command(text),
                             f'MsiExec.exe /X{self.CODE} IGNOREDEPENDENCIES=ALL /qb /norestart')

    def test_quiet_command_that_only_repairs_is_not_trusted(self):
        self.assertIn(f'/X{self.CODE}', winproc.removal_command('', f'MsiExec.exe /I{self.CODE} /qn'))
        quiet = f'MsiExec.exe /X{self.CODE} /qn'
        self.assertEqual(winproc.removal_command('', quiet), quiet)

    def test_quiet_command_wins_and_other_uninstallers_are_untouched(self):
        self.assertEqual(winproc.removal_command('setup.exe /remove', 'setup.exe /S'), 'setup.exe /S')
        self.assertEqual(winproc.removal_command('setup.exe /remove'), 'setup.exe /remove')
        self.assertEqual(winproc.removal_command(None), '')
        self.assertEqual(winproc.removal_command(''), '')


class Key:
    def __init__(self, values=None, children=None):
        self.values = values or {}
        self.children = children or {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def fake_winreg(trees):
    """winreg de mentira; trees é {(colmeia, caminho): Key}. Um filho None dá erro ao abrir."""
    def open_key(parent, path):
        node = parent.children.get(path) if isinstance(parent, Key) else trees.get((parent, path))
        if node is None:
            raise OSError('chave ausente')
        return node

    def query_value(key, name):
        if name not in key.values:
            raise OSError('valor ausente')
        return key.values[name], 1

    return SimpleNamespace(HKEY_LOCAL_MACHINE='HKLM', HKEY_CURRENT_USER='HKCU', OpenKey=open_key,
                           QueryInfoKey=lambda key: (len(key.children), 0, 0),
                           EnumKey=lambda key, i: list(key.children)[i], QueryValueEx=query_value)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(winproc, 'os', SimpleNamespace(name='nt'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_installed_programs_from_both_hives_sorted_with_package_first(self):
        native, wow = winproc.UNINSTALL_KEYS
        trees = {
            ('HKLM', native): Key(children={
                'msi': Key({'DisplayName': 'Zeta', 'UninstallString': 'MsiExec /I{%s}' % ('1' * 36)}),
                'nameless': Key({'UninstallString': 'x.exe'}),
                'broken': None,
                'bare': Key({'DisplayName': 'alfa'}),
            }),
            ('HKLM', wow): Key(children={
                'package': Key({'DisplayName': 'Zeta', 'UninstallString': 'zeta-setup.exe'})}),
            ('HKCU', native): Key(children={
                'again': Key({'DisplayName': 'alfa'}),
                'quiet': Key({'DisplayName': 'Beta', 'UninstallString': 'b.exe',
                              'QuietUninstallString': 'b.exe /S'})}),
        }
        with patch.dict(sys.modules, winreg=fake_winreg(trees)):
            found = winproc.installed_programs()
        self.assertEqual(found, [
            ('alfa', ''),
            ('Beta', 'b.exe /S'),
            ('Zeta', 'zeta-setup.exe'),
            ('Zeta', 'MsiExec.exe /X{%s} IGNOREDEPENDENCIES=ALL /qb /norestart' % ('1' * 36)),
        ])

    def test_store_apps_lists_package_names(self):
        trees = {('HKCU', winproc.APPX_KEY): Key(children={'App.One_1': Key(), 'App.Two_2': Key()})}
        with patch.dict(sys.modules, winreg=fake_winreg(trees)):
            self.assertEqual(winproc.store_apps(), ['App.One_1', 'App.Two_2'])

    def test_missing_keys_give_empty_lists(self):
        with patch.dict(sys.modules, winreg=fake_winreg({})):
            self.assertEqual(winproc.store_apps(), [])
            self.assertEqual(winproc.installed_programs(), [])


if __name__ == '__main__':
    unittest.main()
