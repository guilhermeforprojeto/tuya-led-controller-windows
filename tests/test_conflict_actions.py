"""Ações contra programas de RGB sem tocar em serviços, processos, UAC ou PowerShell."""
import base64
import subprocess
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import conflicts
import winproc


def temp_folder(test):
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return Path(folder.name)


def finding(**extra):
    base = dict(key='icue', name='Corsair iCUE', services=[], process_ids=[], running=[],
                active=True, severity='active')
    base.update(extra)
    return base


class ServiceStateTests(unittest.TestCase):
    def setUp(self):
        self.api = SimpleNamespace(
            SC_MANAGER_CONNECT=1, SERVICE_QUERY_STATUS=4, SERVICE_QUERY_CONFIG=1, SERVICE_RUNNING=4,
            OpenSCManager=Mock(return_value='scm'), OpenService=Mock(return_value='svc'),
            QueryServiceStatus=Mock(return_value=(16, 4)),
            QueryServiceConfig=Mock(return_value=(16, 2)), CloseServiceHandle=Mock())
        for patcher in (patch.dict(sys.modules, win32service=self.api),
                        patch.object(conflicts, 'os', SimpleNamespace(name='nt'))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def closed(self):
        return [c.args[0] for c in self.api.CloseServiceHandle.call_args_list]

    def test_reports_running_and_start_type_and_closes_handles(self):
        self.assertEqual(conflicts.service_state('LightingService'), (True, 2))
        self.assertEqual(self.closed(), ['svc', 'scm'])
        self.api.QueryServiceStatus.return_value = (16, 1)
        self.assertEqual(conflicts.service_state('LightingService'), (False, 2))

    def test_missing_service_is_none_and_releases_the_manager(self):
        self.api.OpenService.side_effect = OSError('não existe')
        self.assertIsNone(conflicts.service_state('Nada'))
        self.assertEqual(self.closed(), ['scm'])

    def test_denied_service_manager_is_none(self):
        self.api.OpenSCManager.side_effect = OSError('negado')
        self.assertIsNone(conflicts.service_state('Nada'))
        self.api.OpenService.assert_not_called()

    def test_handles_are_closed_when_the_query_fails(self):
        self.api.QueryServiceStatus.side_effect = OSError('falhou')
        with self.assertRaises(OSError):
            conflicts.service_state('LightingService')
        self.assertEqual(self.closed(), ['svc', 'scm'])

    def test_outside_windows_there_are_no_services(self):
        with patch.object(conflicts, 'os', SimpleNamespace(name='posix')):
            self.assertIsNone(conflicts.service_state('LightingService'))
        self.api.OpenSCManager.assert_not_called()


class StartupShortcutTests(unittest.TestCase):
    def test_finds_openrgb_shortcuts_in_existing_startup_folders(self):
        root = temp_folder(self)
        user = root / 'user' / r'Microsoft\Windows\Start Menu\Programs\Startup'
        user.mkdir(parents=True)
        for name in ('OpenRGB.lnk', 'Outro.lnk', 'openrgb.txt'):
            (user / name).write_bytes(b'')
        with patch.dict(os.environ, APPDATA=str(root / 'user'), PROGRAMDATA=str(root / 'ausente')):
            self.assertEqual(conflicts.startup_folders(), [user])
            self.assertEqual(conflicts.openrgb_shortcuts(), [user / 'OpenRGB.lnk'])


class FindConflictsTests(unittest.TestCase):
    def find(self, procs, installed=(), shortcuts=(), service=None):
        with patch.object(winproc, 'processes', return_value=procs), \
                patch.object(winproc, 'installed_programs', return_value=list(installed)), \
                patch.object(winproc, 'store_apps', return_value=[]), \
                patch.object(conflicts, 'service_state',
                             side_effect=lambda n: service if n == 'OpenRGB' else None), \
                patch.object(conflicts, 'openrgb_shortcuts', return_value=list(shortcuts)):
            return conflicts.find_conflicts()

    def test_attaches_the_process_ids_of_each_program(self):
        found = self.find({30: 'iCUE.exe', 12: 'icue.exe', 5: 'chrome.exe'})
        self.assertEqual([f['key'] for f in found], ['icue'])
        self.assertEqual(found[0]['process_ids'], [(12, 'icue.exe'), (30, 'iCUE.exe')])

    def test_second_openrgb_copy_is_a_conflict(self):
        found = self.find({1: 'OpenRGB.exe', 2: 'openrgb.exe'})
        self.assertEqual([f['key'] for f in found], ['openrgb'])
        self.assertEqual(found[0]['process_ids'], [(1, 'OpenRGB.exe'), (2, 'openrgb.exe')])

    def test_startup_shortcut_only_matters_when_the_service_exists(self):
        shortcut = Path('OpenRGB.lnk')
        self.assertEqual(self.find({1: 'openrgb.exe'}, shortcuts=[shortcut]), [])
        found = self.find({1: 'openrgb.exe'}, shortcuts=[shortcut], service=(True, 2))
        self.assertEqual(found[0]['shortcuts'], [shortcut])

    def test_clean_pc_has_no_findings_or_warning(self):
        self.assertEqual(self.find({1: 'chrome.exe'}), [])
        self.assertEqual(conflicts.summary([]), '')


class StopScriptTests(unittest.TestCase):
    def test_stops_running_services_and_matching_processes_only(self):
        script = conflicts.stop_script([finding(
            services=[('CorsairService', True), ('Parado', False)],
            process_ids=[(10, 'icue.exe'), (11, 'OpenRGB.exe')])], 'C:\\bk')
        self.assertIn("Stop-Service -Name 'CorsairService' -Force", script)
        self.assertNotIn("Stop-Service -Name 'Parado'", script)
        self.assertNotIn('Set-Service', script)
        self.assertIn("Get-Process -Id 10 ", script)
        self.assertIn("-eq 'icue'", script)
        self.assertNotIn('-Id 11 ', script)
        self.assertNotIn('Get-NetTCPConnection', script)

    def test_backs_up_shortcuts_keeps_the_sdk_server_and_escapes_quotes(self):
        script = conflicts.stop_script([finding(key='openrgb', shortcuts=["C:\\d'a\\OpenRGB.lnk"])],
                                       "C:\\bk's")
        self.assertIn("Move-Item -LiteralPath 'C:\\d''a\\OpenRGB.lnk' -Destination 'C:\\bk''s'", script)
        self.assertIn(f'-LocalPort {conflicts.SDK_PORT}', script)
        self.assertIn('$_.Id -ne $server', script)

    def test_removal_script_disables_services_and_logs_each_command(self):
        script = conflicts.remove_script(['a.exe /S', ''], [finding(services=[('Svc', False)])],
                                         'C:\\bk', 'C:\\log.txt')
        self.assertIn("Set-Service -Name 'Svc' -StartupType Disabled", script)
        self.assertIn("$log = 'C:\\log.txt'", script)
        self.assertEqual(script.count('Start-Process'), 1)
        self.assertIn("'/c \"a.exe /S\"'", script)

    def test_removal_script_without_findings_or_log(self):
        script = conflicts.remove_script(['a.exe'])
        self.assertIn('$log = $null', script)
        self.assertNotIn('Stop-Service', script)


class StopNowTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(sys.modules, win32api=SimpleNamespace(
            GetSystemDirectory=lambda: r'C:\Windows\System32'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def stop(self, after, findings):
        with patch.object(conflicts, '_run_elevated', return_value=True) as run, \
                patch.object(conflicts, 'find_conflicts', return_value=after):
            return conflicts.stop_now(findings, 'C:\\dados'), run

    def test_sends_the_stop_script_encoded_to_system_powershell(self):
        items = [finding(services=[('CorsairService', True)])]
        result, run = self.stop([], items)
        self.assertTrue(result)
        executable, params = run.call_args.args
        self.assertTrue(executable.endswith(r'WindowsPowerShell\v1.0\powershell.exe'))
        script = base64.b64decode(params.split('-EncodedCommand ')[1]).decode('utf-16-le')
        self.assertEqual(script, conflicts.stop_script(items, Path('C:\\dados') / 'backup-inicializar'))

    def test_program_still_detected_is_an_error_but_others_are_ignored(self):
        with self.assertRaisesRegex(RuntimeError, 'Corsair iCUE'):
            self.stop([finding()], [finding()])
        self.assertTrue(self.stop([finding(key='nzxt')], [finding()])[0])


class RemoveProgramsTests(unittest.TestCase):
    def test_writes_the_script_with_msi_first_and_runs_it_elevated(self):
        folder = temp_folder(self)
        with patch.object(conflicts, '_run_elevated', return_value=True) as run:
            self.assertTrue(conflicts.remove_programs(['setup.exe /S', '', 'MsiExec.exe /X{1}'],
                                                      str(folder)))
        script = folder / 'remover-programas-rgb.ps1'
        raw = script.read_bytes()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))  # PowerShell 5 precisa do BOM
        text = raw.decode('utf-8-sig')
        self.assertLess(text.index('MsiExec.exe /X{1}'), text.index('setup.exe /S'))
        self.assertIn(str(folder / 'remocao.log'), text)
        self.assertTrue(run.call_args.args[0].endswith(r'WindowsPowerShell\v1.0\powershell.exe'))
        self.assertIn('-EncodedCommand', run.call_args.args[1])

    @unittest.skipUnless(os.name == 'nt', 'usa o PowerShell do Windows')
    def test_script_changed_before_the_permission_does_not_run(self):
        # Sem elevação e com um script inofensivo: só cria um arquivo na pasta temporária.
        folder = temp_folder(self)
        script, proof = folder / "remover d'água.ps1", folder / 'rodou.txt'
        script.write_text(f"Set-Content -LiteralPath {conflicts._ps_quote(proof)} -Value 'memórias'",
                          encoding='utf-8-sig')
        command = [conflicts.powershell(), *conflicts.checked_script(script).split()]
        self.assertEqual(subprocess.run(command, timeout=60).returncode, 0)
        self.assertTrue(proof.exists())
        proof.unlink()
        script.write_text(f"Set-Content -LiteralPath {conflicts._ps_quote(proof)} -Value 'trocado'",
                          encoding='utf-8-sig')
        self.assertEqual(subprocess.run(command, timeout=60).returncode, conflicts.TAMPERED)
        self.assertFalse(proof.exists())

    def test_cancelled_permission_is_reported(self):
        with patch.object(conflicts, '_run_elevated', return_value=False):
            self.assertFalse(conflicts.remove_programs(['a.exe'], temp_folder(self)))

    def test_without_an_uninstall_command_nothing_runs(self):
        with patch.object(conflicts, '_run_elevated') as run, \
                self.assertRaisesRegex(RuntimeError, 'Configurações'):
            conflicts.remove_programs(['', None], temp_folder(self))
        run.assert_not_called()

    def test_opens_the_windows_apps_page(self):
        with patch.object(conflicts.os, 'startfile', create=True) as start:
            conflicts.open_apps_settings()
        start.assert_called_once_with('ms-settings:appsfeatures')


class ShellError(Exception):
    def __init__(self, winerror, strerror=''):
        super().__init__(winerror, strerror)
        self.winerror, self.strerror = winerror, strerror


class ElevationTests(unittest.TestCase):
    """_run_elevated com o shell totalmente falso: nenhum pedido de permissão aparece."""

    def setUp(self):
        self.handle = MagicMock()
        self.shell = SimpleNamespace(ShellExecuteEx=Mock(return_value={'hProcess': self.handle}))
        package = types.ModuleType('win32com')
        shell_package = types.ModuleType('win32com.shell')
        shell_package.shell = self.shell
        shell_package.shellcon = SimpleNamespace(SEE_MASK_NOCLOSEPROCESS=0x40)
        package.shell = shell_package
        self.event = SimpleNamespace(WAIT_OBJECT_0=0, WaitForSingleObject=Mock(return_value=0))
        self.process = SimpleNamespace(GetExitCodeProcess=Mock(return_value=0))
        patcher = patch.dict(sys.modules, {
            'win32com': package, 'win32com.shell': shell_package,
            'pywintypes': SimpleNamespace(error=ShellError), 'win32con': SimpleNamespace(SW_HIDE=0),
            'win32event': self.event, 'win32process': self.process})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_success_waits_for_the_elevated_process(self):
        self.assertTrue(conflicts._run_elevated('x.exe', '-a'))
        kwargs = self.shell.ShellExecuteEx.call_args.kwargs
        self.assertEqual((kwargs['lpVerb'], kwargs['lpFile'], kwargs['lpParameters']),
                         ('runas', 'x.exe', '-a'))
        self.handle.Close.assert_called_once()

    def test_cancelled_prompt_returns_false(self):
        self.shell.ShellExecuteEx.side_effect = ShellError(1223)
        self.assertFalse(conflicts._run_elevated('x.exe', ''))

    def test_other_launch_errors_are_explained(self):
        self.shell.ShellExecuteEx.side_effect = ShellError(2, 'Arquivo não encontrado')
        with self.assertRaisesRegex(RuntimeError, 'Arquivo não encontrado'):
            conflicts._run_elevated('x.exe', '')

    def test_timeout_and_failure_code_raise_and_close_the_handle(self):
        self.event.WaitForSingleObject.return_value = 258
        with self.assertRaisesRegex(RuntimeError, 'ainda está executando'):
            conflicts._run_elevated('x.exe', '')
        self.event.WaitForSingleObject.return_value = 0
        self.process.GetExitCodeProcess.return_value = 5
        with self.assertRaisesRegex(RuntimeError, 'código 5'):
            conflicts._run_elevated('x.exe', '')
        self.assertEqual(self.handle.Close.call_count, 2)


if __name__ == '__main__':
    unittest.main()
