"""Controle pelo celular: servidor local, validação e aplicação dos comandos."""
import http.client
import json
import socket
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import phone


def selection(**changes):
    return dict({'mode': 'colour', 'colour': '#8a2bff', 'brightness': 80, 'temperature': 500,
                 'effect': 'static', 'speed': 50, 'white': 0, 'ram_usage': False}, **changes)


class CleanTests(unittest.TestCase):
    def test_accepts_known_fields(self):
        self.assertEqual(phone.clean({'part': 'ram', 'change': {'mode': 'colour', 'colour': '#FF0000'}}),
                         {'part': 'ram', 'on': None, 'change': {'mode': 'colour', 'colour': '#ff0000', 'white': 0}})
        self.assertEqual(phone.clean({'part': 'all', 'on': False}), {'part': 'all', 'on': False, 'change': {}})

    def test_rejects_everything_else(self):
        for data in (None, [], 'x', {}, {'part': 'gpu', 'on': True}, {'part': 'all'}, {'part': 'all', 'on': 1},
                     {'part': ['all'], 'on': True}, {'part': 'all', 'change': []},
                     {'part': 'all', 'change': {'client_id': 'x'}}, {'part': 'all', 'change': {'white': 10}},
                     {'part': 'all', 'change': {'colour': 'red'}}, {'part': 'all', 'change': {'colour': '#ff00001'}},
                     {'part': 'all', 'change': {'brightness': 0}}, {'part': 'all', 'change': {'brightness': 101}},
                     {'part': 'all', 'change': {'brightness': True}}, {'part': 'all', 'change': {'brightness': 5.5}},
                     {'part': 'all', 'change': {'temperature': 1001}}, {'part': 'all', 'change': {'speed': -1}},
                     {'part': 'all', 'change': {'effect': 'nada'}}, {'part': 'all', 'change': {'effect': []}},
                     {'part': 'all', 'change': {'mode': 'x'}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                phone.clean(data)


class MergeTests(unittest.TestCase):
    def add(self, queue, part, on=None, **change):
        return phone.merge(queue, {'part': part, 'on': on, 'change': change, 'seq': len(queue) + 1})

    def test_burst_keeps_the_latest(self):
        queue = []
        for value in range(1, 60):
            queue = self.add(queue, 'strip', brightness=value)
        self.assertEqual([e['change'] for e in queue], [{'brightness': 59}])

    def test_order_between_parts_is_kept(self):
        queue = self.add(self.add(self.add([], 'strip', colour='#ff0000'), 'all', colour='#0000ff'),
                         'strip', brightness=5)
        self.assertEqual([e['part'] for e in queue], ['strip', 'all', 'strip'])

    def test_power_and_change(self):
        off = self.add(self.add([], 'ram', brightness=5), 'ram', on=False)
        self.assertEqual((off[0]['on'], off[0]['change']), (False, {'brightness': 5}))
        self.assertIsNone(self.add(off, 'ram', brightness=9)[0]['on'])


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.got = []
        self.server = phone.PhoneServer('127.0.0.1', 0, 'segredo', self.got.append)
        self.server.publish({'parts': [{'key': 'strip'}]})
        self.addCleanup(self.server.stop)

    def call(self, method='GET', path='/api/state', token='segredo', body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.port, timeout=5)
        try:
            conn.request(method, path, body, {**({'X-Token': token} if token is not None else {}), **(headers or {})})
            answer = conn.getresponse()
            return answer.status, answer.read(), dict(answer.getheaders())
        finally:
            conn.close()

    def test_page_opens_without_secrets(self):
        status, body, headers = self.call(path='/', token=None)
        self.assertEqual(status, 200)
        self.assertNotIn(b'segredo', body)
        self.assertNotIn(b'__', body)
        self.assertNotIn(b'https://', body)  # nada vem de fora
        self.assertIn("default-src 'none'", headers['Content-Security-Policy'])
        self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_token_is_required(self):
        for token in (None, '', 'errado', 'segred', 'segredo2', 'é'):
            with self.subTest(token=token):
                self.assertEqual(self.call(token=token)[0], 401)
                self.assertEqual(self.call('POST', '/api/apply', token, '{"part":"all","on":true}')[0], 401)
        self.assertEqual(self.got, [])

    def test_revoking_disconnects(self):
        self.assertEqual(self.call()[0], 200)
        self.server.token = 'outro'
        self.assertEqual(self.call()[0], 401)

    def test_first_contact_asks_for_the_strip_state_once(self):
        self.call()
        self.call()
        self.assertEqual(self.got, [{'refresh': True, 'key': 'segredo'}])
        self.assertTrue(self.server.last_seen)

    def test_command_reaches_the_app(self):
        status, body, _ = self.call('POST', '/api/apply', body='{"part":"ram","change":{"brightness":30}}')
        self.assertEqual((status, json.loads(body)), (202, {'seq': 1}))
        self.assertEqual(self.got[-1], {'part': 'ram', 'on': None, 'change': {'brightness': 30}, 'seq': 1,
                                         'key': 'segredo'})

    def test_command_finished_after_revoking_is_refused(self):
        body = b'{"part":"ram","on":true}'
        with socket.create_connection(('127.0.0.1', self.server.port), timeout=5) as conn:
            conn.sendall(b'POST /api/apply HTTP/1.0\r\nX-Token: segredo\r\nContent-Length: %d\r\n\r\n' % len(body))
            time.sleep(0.2)
            self.server.token = 'novo'
            conn.sendall(body)
            self.assertIn(b' 401 ', conn.recv(200))
        self.assertEqual(self.got, [])

    def test_open_connections_are_limited_and_expire(self):
        with patch.object(phone, 'MAX_PER_PHONE', 3), patch.object(phone, 'DEADLINE', 0.6), \
                patch.object(phone._Handler, 'timeout', 0.5):
            idle = [socket.create_connection(('127.0.0.1', self.server.port), timeout=5) for _ in range(12)]
            time.sleep(0.2)
            self.assertEqual(len(self.server._http.active), 3)
            for _ in range(8):  # um byte de cada vez renovaria a espera para sempre
                time.sleep(0.15)
                for conn in idle:
                    try:
                        conn.send(b'G')
                    except OSError:
                        pass
            self.assertEqual(len(self.server._http.active), 0)
            self.assertEqual(self.call()[0], 200)
            for conn in idle:
                conn.close()

    def test_bad_requests(self):
        for body in ('', '{', '[]', '{"part":"all","change":{"brightness":999}}', b'\xff\xfe', '[' * 1500):
            with self.subTest(body=body):
                self.assertEqual(self.call('POST', '/api/apply', body=body)[0], 400)
        self.assertEqual(self.call('POST', '/api/apply', body='x' * 5000)[0], 413)
        self.assertEqual(self.call('POST', '/api/apply', headers={'Content-Length': '-1'})[0], 413)
        self.assertEqual(self.call('POST', '/api/apply', headers={'Content-Length': '0000005024'})[0], 413)
        self.assertEqual(self.call(path='/../config.json')[0], 404)
        self.assertEqual(self.call('POST', '/api/state', body='{}')[0], 404)
        self.assertEqual(self.call('PUT', '/api/apply', body='{}')[0], 501)

    def test_works_without_console(self):
        # No EXE sem console, sys.stderr é None e o log padrão derrubaria a resposta.
        with patch.object(sys, 'stderr', None):
            self.assertEqual(self.call()[0], 200)
            self.assertEqual(self.call(path='/nada')[0], 404)

    def test_busy_port_uses_the_next(self):
        other = phone.PhoneServer('127.0.0.1', self.server.port, 'x', self.got.append)
        self.addCleanup(other.stop)
        self.assertNotEqual(other.port, self.server.port)


class AddressTests(unittest.TestCase):
    def test_only_home_and_tailscale_addresses(self):
        found = [(0, 0, 0, '', (ip, 0)) for ip in
                 ('26.1.2.3', '192.168.0.10', '169.254.1.1', '127.0.0.1', '100.101.1.2', '8.8.8.8', '192.168.0.10')]
        with patch('phone.socket.getaddrinfo', return_value=found):
            self.assertEqual(phone.addresses(), ['192.168.0.10', '100.101.1.2'])
        self.assertIn('Tailscale', phone.describe('100.101.1.2'))
        self.assertIn('Rede local', phone.describe('192.168.0.10'))

    def test_qr_has_quiet_margin_and_contrast(self):
        image = phone.qr_image(phone.link('192.168.100.100', 8765, 'x' * 43), 280).convert('L')
        self.assertLessEqual(image.width, 280)
        colours = {value for _, value in image.getcolors()}
        self.assertEqual(colours, {0, 255})
        first = next(x for x in range(image.width) if image.getpixel((x, x)) == 0)
        module = next(x for x in range(first, image.width) if image.getpixel((x, x)) == 255) - first
        self.assertEqual(first, 4 * module)


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.selections = {'all': selection(), 'strip': selection(colour='#ff0000'),
                           'board': selection(colour='#00ff00'), 'ram': selection(colour='#0000ff'),
                           'other': selection()}
        self.config = {}
        self.busy = False
        self.jobs = []
        self.parts = ['strip', 'board', 'ram']
        self.fail = None

        def make_job(parts, sel_for, power_on=None, positions=None):
            made = {p: dict(sel_for(p)) for p in parts}

            def job():
                if self.fail:
                    raise RuntimeError(self.fail)
                self.jobs.append((made, power_on, positions))
                return list(parts), []
            job.accepted = Mock()
            return job

        def start(job, done):
            job.accepted()
            done(job())
        self.app = SimpleNamespace(
            config=self.config, save=Mock(), selections=self.selections, busy=lambda: self.busy, start=start,
            active_parts=lambda target: [p for p in self.parts if target in ('all', p)],
            is_on=lambda part: {'strip': None}.get(part, True), ram_sticks=lambda: 4, make_job=make_job,
            changed=Mock(), report=Mock(), read_strip=Mock(), post=Mock(), log=Mock())
        self.control = phone.PhoneControl(self.app)
        self.addCleanup(self.control.stop)

    def send(self, part, on=None, seq=1, **change):
        self.control.receive({'part': part, 'on': on, 'change': change, 'seq': seq})

    def test_brightness_on_everything_keeps_each_colour(self):
        self.send('all', brightness=20)
        sent = self.jobs[0][0]
        self.assertEqual({p: (s['colour'], s['brightness']) for p, s in sent.items()},
                         {'strip': ('#ff0000', 20), 'board': ('#00ff00', 20), 'ram': ('#0000ff', 20)})
        self.assertEqual(self.selections['all']['brightness'], 20)
        self.assertEqual(self.selections['board']['colour'], '#00ff00')

    def test_effect_skips_incompatible_parts(self):
        self.send('all', mode='effect', effect='aurora')
        self.assertEqual(set(self.jobs[0][0]), {'board', 'ram'})
        self.assertEqual(self.selections['strip']['mode'], 'colour')
        self.send('strip', mode='effect', effect='aurora')
        self.assertEqual(len(self.jobs), 1)
        self.assertIn('Fita', self.control.snapshot()['error'])

    def test_four_stick_effect_needs_four(self):
        self.app.ram_sticks = lambda: 2
        self.send('ram', mode='effect', effect='radar')
        self.assertEqual(self.jobs, [])
        self.assertNotIn('radar', [e['key'] for e in self.control.snapshot()['effects']])

    def test_busy_waits_and_sends_only_the_latest(self):
        self.busy = True
        for seq, value in enumerate((10, 20, 30), 1):
            self.send('strip', seq=seq, brightness=value)
        self.assertEqual(self.jobs, [])
        self.assertEqual(self.control.snapshot()['done'], 0)
        self.busy = False
        self.control.flush()
        self.assertEqual([j[0]['strip']['brightness'] for j in self.jobs], [30])
        self.assertEqual(self.control.snapshot()['done'], 3)

    def test_power(self):
        self.send('ram', on=False)
        self.send('ram', on=True)
        self.assertEqual([(set(j[0]), j[1], j[2]) for j in self.jobs], [({'ram'}, False, None), ({'ram'}, True, None)])

    def test_failure_is_returned_and_never_raised(self):
        self.fail = 'Tuya fora do ar'
        self.send('strip', on=True)
        self.assertEqual(self.control.snapshot()['error'], 'Tuya fora do ar')
        self.fail = None
        self.send('strip', on=True, seq=2)
        self.assertEqual(self.control.snapshot()['error'], '')

    def test_broken_command_does_not_escape(self):
        self.app.make_job = Mock(side_effect=ValueError('x'))
        self.send('strip', on=True)
        self.assertTrue(self.control.snapshot()['error'])

    def test_missing_part(self):
        self.send('other', on=True)
        self.assertEqual(self.jobs, [])
        self.assertTrue(self.control.snapshot()['error'])

    def test_snapshot_has_no_credentials(self):
        self.config.update(client_id='ID-SECRETO', secret='CHAVE', device_id='DEV', phone_token='TOKEN')
        text = json.dumps(self.control.snapshot())
        for value in ('ID-SECRETO', 'CHAVE', 'DEV', 'TOKEN'):
            self.assertNotIn(value, text)

    def test_snapshot_handles_every_effect_and_old_selections(self):
        for key in phone.EFFECT_KEYS:
            self.selections['ram'] = {'mode': 'effect', 'effect': key, 'colour': '#ff0000'}
            part = self.control.snapshot()['parts'][2]
            self.assertTrue(all(len(c) == 7 for c in part['light']), key)
        self.assertIsNone(self.control.snapshot()['parts'][0]['on'])

    def test_colour_shown_is_the_one_chosen(self):
        # A cor enviada ao LED é corrigida, mas o botão tocado precisa continuar marcado.
        self.send('ram', mode='colour', colour='#ff1a1a')
        self.assertEqual(self.control.snapshot()['parts'][2]['colour'], '#ff1a1a')

    def test_each_effect_group_reaches_the_same_parts(self):
        groups = {}
        for effect in self.control.snapshot()['effects']:
            groups.setdefault(effect['group'], set()).add(tuple(effect['parts']))
        self.assertEqual(len(groups), 4)
        self.assertTrue(all(len(parts) == 1 for parts in groups.values()), groups)

    def test_turning_off_reaches_parts_without_the_effect(self):
        self.busy = True
        self.send('all', mode='effect', effect='aurora')
        self.send('all', on=False, seq=2)
        self.busy = False
        self.control.flush()
        self.assertEqual((set(self.jobs[0][0]), self.jobs[0][1]), ({'strip', 'board', 'ram'}, False))
        self.assertEqual((self.selections['strip']['mode'], self.selections['ram']['effect']), ('colour', 'aurora'))

    def test_effect_speed_and_colour_skip_parts_without_effect(self):
        self.selections['board'] = selection(mode='effect', effect='aurora', colour='#00ff00')
        self.send('all', speed=90)
        self.send('all', colour='#123456')
        self.assertEqual([set(j[0]) for j in self.jobs], [{'board'}, {'board'}])
        self.assertEqual((self.selections['ram']['mode'], self.selections['ram']['colour']), ('colour', '#0000ff'))
        self.busy = True
        self.send('all', brightness=10)
        self.send('all', speed=20)
        self.busy = False
        self.control.flush()
        self.assertEqual({p: s['brightness'] for p, s in self.jobs[-1][0].items()}, {'strip': 10, 'board': 10, 'ram': 10})

    def test_revoking_or_turning_off_drops_waiting_commands(self):
        self.config.update(phone_on=True, phone_host='127.0.0.1')
        with patch.object(phone, 'PORT', 0):
            self.control.sync()
            old = {'part': 'ram', 'on': True, 'change': {}, 'seq': 1, 'key': self.config['phone_token']}
            for stop in (self.control.disconnect_all, lambda: self.control.set_enabled(False)):
                old['key'] = self.config['phone_token']
                self.busy = True
                self.control.deliver(old)
                self.assertEqual(len(self.control.queue), 1)
                stop()
                self.control.deliver(old)
                self.busy = False
                self.control.flush()
                self.assertEqual((self.jobs, self.control.queue), ([], []))

    def test_numbering_continues_after_restart(self):
        self.config.update(phone_on=True, phone_host='127.0.0.1')
        self.control.done = 7
        with patch.object(phone, 'PORT', 0):
            self.control.sync()
        self.assertEqual(self.control.server.accept({'part': 'ram'}, 'x'), 8)

    def test_same_network_problem_is_logged_once(self):
        self.config.update(phone_on=True, phone_host='192.0.2.77')
        self.control.sync()
        self.control.sync()
        self.assertEqual(self.app.log.call_count, 1)

    def test_off_by_default_then_on_change_token_and_off(self):
        self.control.sync()
        self.assertIsNone(self.control.server)
        self.config['phone_host'] = '127.0.0.1'
        with patch.object(phone, 'PORT', 0):
            self.control.set_enabled(True)
        self.assertTrue(self.config['phone_on'])
        first = self.control.url()
        self.assertIn('#' + self.config['phone_token'], first)
        self.control.disconnect_all()
        self.assertNotEqual(first, self.control.url())
        self.assertEqual(self.control.server.token, self.config['phone_token'])
        self.control.set_enabled(False)
        self.assertIsNone(self.control.server)
        self.assertEqual(self.control.url(), '')

    def test_address_that_vanished_is_reported(self):
        self.config.update(phone_on=True, phone_host='192.0.2.77')
        self.control.sync()
        self.assertIsNone(self.control.server)
        self.assertTrue(self.control.problem)


if __name__ == '__main__':
    unittest.main()
