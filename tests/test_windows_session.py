"""Integração com a sessão do Windows: registro e janela oculta, tudo simulado."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import windows_integration
from windows_integration import (RUN_KEY, RUN_NAME, SessionListener, set_startup,
                                 startup_command, startup_enabled)

WM_CLOSE, WM_DESTROY, WM_ENDSESSION, WM_QUERYENDSESSION = 0x10, 0x2, 0x16, 0x11


def system(name):
    return patch.object(windows_integration, 'os', SimpleNamespace(name=name))


class StartupCommandTests(unittest.TestCase):
    def test_source_run_prefers_pythonw_and_points_to_the_app(self):
        with patch.object(Path, 'exists', return_value=True), \
                patch.object(sys, 'executable', r'C:\Meu Python\python.exe'), \
                patch.object(sys, 'frozen', False, create=True):
            command = startup_command()
        self.assertTrue(command.startswith('"C:\\Meu Python\\pythonw.exe" '))
        self.assertIn('controle_led.py', command)
        self.assertTrue(command.endswith(' --startup'))

    def test_source_run_without_pythonw_uses_the_current_interpreter(self):
        with patch.object(Path, 'exists', return_value=False), \
                patch.object(sys, 'executable', r'C:\py\python.exe'), \
                patch.object(sys, 'frozen', False, create=True):
            self.assertTrue(startup_command().startswith(r'C:\py\python.exe '))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = SimpleNamespace(
            HKEY_CURRENT_USER='HKCU', REG_SZ=1, OpenKey=MagicMock(), CreateKey=MagicMock(),
            QueryValueEx=Mock(return_value=('cmd', 1)), SetValueEx=Mock(), DeleteValue=Mock())
        for patcher in (patch.dict(sys.modules, winreg=self.registry), system('nt')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_startup_is_enabled_when_the_value_exists(self):
        self.assertTrue(startup_enabled())
        self.registry.OpenKey.assert_called_once_with('HKCU', RUN_KEY)
        self.assertEqual(self.registry.QueryValueEx.call_args.args[1], RUN_NAME)

    def test_startup_is_disabled_when_the_value_is_missing(self):
        self.registry.QueryValueEx.side_effect = FileNotFoundError
        self.assertFalse(startup_enabled())

    def test_disabling_twice_is_harmless(self):
        self.registry.DeleteValue.side_effect = FileNotFoundError
        set_startup(False)
        self.registry.DeleteValue.assert_called_once()
        self.registry.SetValueEx.assert_not_called()


class OtherSystemsTests(unittest.TestCase):
    def test_startup_is_unavailable(self):
        with system('posix'):
            self.assertFalse(startup_enabled())
            with self.assertRaises(OSError):
                set_startup(True)

    def test_listener_does_not_start(self):
        with system('posix'), patch.object(windows_integration.threading, 'Thread') as thread:
            SessionListener(Mock(), Mock(), Mock()).start()
        thread.assert_not_called()


class FakeGui:
    """win32gui de mentira: PumpMessages só devolve quando recebe WM_CLOSE."""

    def __init__(self):
        self.closed = threading.Event()
        self.destroyed, self.posted, self.quit = [], [], 0
        self.error = None
        self.proc = None

    def WNDCLASS(self):
        return SimpleNamespace()

    def RegisterClass(self, cls):
        if self.error:
            raise self.error
        self.proc = cls.lpfnWndProc
        return 'atom'

    def CreateWindow(self, *_):
        return 555

    def PumpMessages(self):
        self.closed.wait(5)

    def PostMessage(self, hwnd, msg, wparam, lparam):
        self.posted.append((hwnd, msg))
        self.closed.set()

    def DestroyWindow(self, hwnd):
        self.destroyed.append(hwnd)

    def PostQuitMessage(self, _code):
        self.quit += 1

    def DefWindowProc(self, hwnd, msg, wparam, lparam):
        return 'padrão'


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.gui = FakeGui()
        for patcher in (patch.dict(sys.modules, {
                'win32gui': self.gui,
                'win32api': SimpleNamespace(GetModuleHandle=lambda _: 1),
                'win32con': SimpleNamespace(WM_CLOSE=WM_CLOSE, WM_DESTROY=WM_DESTROY)}),
                        system('nt')):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.gui.closed.set)
        self.switch_off, self.log = Mock(), Mock()
        self.listener = SessionListener(lambda: True, self.switch_off, self.log)

    def test_start_creates_the_hidden_window_and_stop_closes_it(self):
        self.listener.start()
        self.assertEqual(self.listener.hwnd, 555)
        self.listener.stop()
        self.assertEqual(self.gui.posted, [(555, WM_CLOSE)])

    def test_window_procedure_routes_messages(self):
        self.listener.start()
        proc = self.gui.proc
        self.assertEqual(proc(555, WM_QUERYENDSESSION, 0, 0), 1)
        self.assertEqual(proc(555, WM_ENDSESSION, 1, 0), 0)
        self.switch_off.assert_called_once()
        self.assertEqual(proc(555, WM_CLOSE, 0, 0), 0)
        self.assertEqual(self.gui.destroyed, [555])
        self.assertEqual(proc(555, WM_DESTROY, 0, 0), 0)
        self.assertEqual(self.gui.quit, 1)
        self.assertEqual(proc(555, 0x9999, 0, 0), 'padrão')

    def test_signed_logoff_flag_from_pywin32_does_not_switch_off(self):
        self.assertEqual(self.listener.handle(WM_ENDSESSION, 1, -0x80000000), 0)
        self.switch_off.assert_not_called()

    def test_registration_failure_is_logged_and_raised(self):
        self.gui.error = OSError('classe recusada')
        with self.assertRaisesRegex(RuntimeError, 'classe recusada'):
            self.listener.start()
        self.assertIn('classe recusada', self.log.call_args.args[0])
        self.assertIsNone(self.listener.hwnd)

    def test_window_that_never_becomes_ready_is_an_error(self):
        self.listener.ready = Mock(is_set=Mock(return_value=False))
        with patch.object(windows_integration.threading, 'Thread'), \
                self.assertRaisesRegex(RuntimeError, 'encerramento'):
            self.listener.start()
        self.listener.ready.wait.assert_called_once_with(2)

    def test_stop_before_start_sends_nothing(self):
        self.listener.stop()
        self.assertEqual(self.gui.posted, [])


if __name__ == '__main__':
    unittest.main()
