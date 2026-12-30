"""Controle pelo celular: um servidor pequeno na rede local, aberto só por quem tem o link do QR Code.

As requisições chegam em threads próprias. Elas só leem o retrato já publicado e
entregam comandos validados à thread da interface, que é a única a mexer no app."""
import hmac
import ipaddress
import json
import re
import secrets
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from effects import EFFECTS, FLUID_EFFECTS, FOUR_STICK_EFFECTS, MEMORY_EFFECTS, compatible_destinations, memory_effect_available, speed_percent
from fx import effect_of, led_hex, rgb_to_hex, single
from phone_page import page

PORT = 8765
MAX_BODY = 2048
MAX_OPEN, MAX_PER_PHONE, DEADLINE = 64, 8, 15  # conexões ao mesmo tempo e segundos de vida
TAILSCALE = ipaddress.ip_network('100.64.0.0/10')
LABELS = {'strip': 'Fita', 'board': 'Placa-mãe', 'ram': 'Memórias', 'other': 'Outros'}
MODES = ('colour', 'white', 'effect')
CATALOGUE = [e for e in [*EFFECTS, *MEMORY_EFFECTS] if e[0] != 'static']
EFFECT_KEYS = frozenset(e[0] for e in CATALOGUE)
GROUPS = {**{e[0]: 'Temáticos e reativos' for e in CATALOGUE}, **{e[0]: 'Clássicos' for e in EFFECTS},
          **{e[0]: 'Suaves' for e in FLUID_EFFECTS}, **{e[0]: 'Para quatro pentes' for e in FOUR_STICK_EFFECTS}}
RANGES = {'brightness': (1, 100), 'temperature': (0, 1000), 'speed': (0, 100)}


# ---- comandos

def clean(data):
    """Aceita só os campos conhecidos, nas faixas certas. ValueError para o resto."""
    if not isinstance(data, dict):
        raise ValueError('Pedido inválido.')
    part, on, change = data.get('part'), data.get('on'), data.get('change', {})
    if not isinstance(part, str) or (part != 'all' and part not in LABELS):
        raise ValueError('Destino desconhecido.')
    if on is not None and not isinstance(on, bool):
        raise ValueError('Estado inválido.')
    if not isinstance(change, dict) or (on is None and not change):
        raise ValueError('Nada para mudar.')
    result = {}
    for key, value in change.items():
        if key in RANGES:
            low, high = RANGES[key]
            valid = type(value) is int and low <= value <= high
        elif key == 'colour':
            valid = isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value)
        elif key == 'mode':
            valid = value in MODES
        else:
            valid = key == 'effect' and isinstance(value, str) and value in EFFECT_KEYS
        if not valid:
            raise ValueError('Valor inválido.')
        result[key] = value
    if 'colour' in result:
        result.update(colour=result['colour'].lower(), white=0)  # a cor escolhida é a que acende
    return {'part': part, 'on': on, 'change': result}


def merge(queue, entry):
    """Junta comandos seguidos ao mesmo destino: num arraste, só o último valor importa."""
    last = queue[-1] if queue else {}
    if 'part' not in entry or last.get('part') != entry['part']:
        return [*queue, entry]
    # Mudar a cor de algo desligado acende; desligar depois de mudar guarda a mudança.
    on = None if entry['change'] else entry['on']
    if on is True and last['change']:
        on = None
    return [*queue[:-1], {**entry, 'on': on, 'change': {**last['change'], **entry['change']}}]


# ---- rede

def _usable(ip):
    address = ipaddress.ip_address(ip)
    return address in TAILSCALE or (address.is_private and not address.is_loopback and not address.is_link_local)


def addresses():
    """Endereços deste PC em que um celular conseguiria entrar (casa e Tailscale)."""
    try:
        found = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return list(dict.fromkeys(item[4][0] for item in found if _usable(item[4][0])))


def default_address():
    """Endereço da rede principal. Conectar um socket UDP só consulta a rota: nada é enviado."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))
            ip = probe.getsockname()[0]
        if _usable(ip):
            return ip
    except OSError:
        pass
    return next(iter(addresses()), '')


def describe(ip):
    return ('Tailscale' if ipaddress.ip_address(ip) in TAILSCALE else 'Rede local') + ' · ' + ip


def link(host, port, token):
    # O token vai depois do '#': o navegador não o envia na abertura da página.
    return f'http://{host}:{port}/#{token}'


def qr_image(text, size):
    """QR preto no branco, com a margem de 4 módulos e módulos de tamanho inteiro."""
    import segno
    from PIL import Image
    code = segno.make(text, error='m', micro=False)
    rows = [bytes(0 if dark else 255 for dark in row) for row in code.matrix_iter(border=4)]
    image = Image.frombytes('L', (len(rows), len(rows)), b''.join(rows))
    scale = max(1, size // len(rows))
    return image.resize((len(rows) * scale,) * 2, Image.Resampling.NEAREST).convert('RGB')


class _Handler(BaseHTTPRequestHandler):
    timeout = 5  # por leitura; o prazo total é DEADLINE
    server_version, sys_version = 'ControleLED', ''

    def log_message(self, *_):
        pass  # no EXE sem console não existe stderr

    def _answer(self, status, body, kind='application/json; charset=utf-8', extra=()):
        self.send_response(status)
        for name, value in (('Content-Type', kind), ('Content-Length', str(len(body))),
                            ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                            ('Referrer-Policy', 'no-referrer'), *extra):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        self._answer(status, json.dumps(data).encode())

    def _allowed(self):
        given = self.headers.get('X-Token', '').encode('utf-8', 'replace')
        if hmac.compare_digest(given, self.server.owner.token.encode()):
            return True
        self._json(401, {'error': 'Acesso encerrado.'})
        return False

    def do_GET(self):
        owner = self.server.owner
        if self.path == '/':
            nonce = secrets.token_urlsafe(16)
            policy = ("default-src 'none'; connect-src 'self'; img-src data:; style-src 'unsafe-inline'; "
                      f"script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            self._answer(200, page(nonce).encode(), 'text/html; charset=utf-8',
                         [('Content-Security-Policy', policy)])
        elif self.path == '/api/state':
            if self._allowed():
                owner.seen()
                self._answer(200, owner.state)
        else:
            self._json(404, {'error': 'Não encontrado.'})

    def do_POST(self):
        owner = self.server.owner
        if self.path != '/api/apply':
            return self._json(404, {'error': 'Não encontrado.'})
        if not self._allowed():
            return
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdigit() or len(length) > 9 or int(length) > MAX_BODY:
            return self._json(413, {'error': 'Pedido grande demais.'})
        try:
            command = clean(json.loads(self.rfile.read(int(length))))
        except (ValueError, RecursionError):  # JSON e UTF-8 inválidos também são ValueError
            return self._json(400, {'error': 'Pedido inválido.'})
        if self._allowed():  # o acesso pode ter sido encerrado enquanto o corpo chegava
            owner.seen()
            self._json(202, {'seq': owner.accept(command, self.headers['X-Token'])})


class _Listener(ThreadingHTTPServer):
    allow_reuse_address = False  # no Windows, reutilizar esconderia uma porta já ocupada
    daemon_threads = True
    block_on_close = False

    def __init__(self, *args):
        self.active, self._guard = {}, threading.Lock()  # conexão → (celular, prazo)
        super().__init__(*args)

    def process_request(self, request, client_address):
        # Sem limite, um aparelho da rede prenderia centenas de threads sem ter o código.
        with self._guard:
            mine = sum(ip == client_address[0] for ip, _ in self.active.values())
            accepted = len(self.active) < MAX_OPEN and mine < MAX_PER_PHONE
            if accepted:
                self.active[request] = (client_address[0], time.monotonic() + DEADLINE)
        if accepted:
            super().process_request(request, client_address)
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._guard:
                self.active.pop(request, None)

    def service_actions(self):
        now = time.monotonic()
        with self._guard:
            late = [request for request, (_, limit) in self.active.items() if now > limit]
        for request in late:
            try:
                request.shutdown(socket.SHUT_RDWR)  # a leitura em espera termina no próximo byte ou no timeout
            except OSError:
                pass

    def server_bind(self):
        # O padrão pergunta o nome do PC ao DNS, o que pode travar por segundos.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, *_):
        pass  # celular que saiu da rede no meio da resposta


class PhoneServer:
    def __init__(self, host, port, token, on_command, seq=0):
        self.host, self.token, self._on_command = host, token, on_command
        self.state, self.last_seen = b'{}', 0
        self._seq, self._lock = seq, threading.Lock()
        for candidate in range(port, port + 5):
            try:
                self._http = _Listener((host, candidate), _Handler)
                break
            except OSError:
                if candidate == port + 4:
                    raise
        self._http.owner = self
        self.port = self._http.server_port
        threading.Thread(target=self._http.serve_forever, args=(0.1,), daemon=True).start()

    def publish(self, state):
        self.state = json.dumps(state).encode()

    def seen(self):
        with self._lock:
            first = time.time() - self.last_seen > 600
            self.last_seen = time.time()
        if first:
            self._on_command({'refresh': True, 'key': self.token})  # a fita pode ter mudado por fora do app

    def accept(self, command, key):
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._on_command({**command, 'seq': seq, 'key': key})
        return seq

    def stop(self):
        self._http.shutdown()
        self._http.server_close()


class PhoneControl:
    """Liga o servidor ao app. Fora app.post, tudo aqui roda na thread da interface."""

    def __init__(self, app):
        self.app, self.server, self.problem = app, None, ''
        self.queue, self.done, self.error = [], 0, ''
        self._checked = 0

    # ---- ligar e desligar
    def set_enabled(self, on):
        self.app.config['phone_on'] = bool(on)
        self.app.save()
        self.sync()

    def set_host(self, host):
        """'' acompanha a rede principal; outro valor fixa o endereço."""
        self.app.config['phone_host'] = host
        self.app.save()
        self.sync()

    def disconnect_all(self):
        self.app.config['phone_token'], self.queue = secrets.token_urlsafe(32), []
        self.app.save()
        if self.server:
            self.server.token, self.server.last_seen = self.app.config['phone_token'], 0

    def sync(self):
        """Deixa o servidor como a configuração pede, inclusive se o IP do PC mudou."""
        config, self._checked = self.app.config, time.time()
        if not config.get('phone_on'):
            self.problem, self.queue = '', []
            return self.stop()
        host = config.get('phone_host') or default_address()
        if self.server and self.server.host == host:
            return
        self.stop()
        if not host:
            self.problem = 'Este PC está sem rede. Conecte-o ao Wi-Fi ou ao cabo.'
            return
        if not config.get('phone_token'):
            self.disconnect_all()
        try:
            self.server = PhoneServer(host, PORT, config['phone_token'], self.app.post, self.done)
        except OSError as exc:
            problem = f'Não foi possível usar o endereço {host}. Escolha outro na lista.'
            if problem != self.problem:
                self.app.log(f'Celular: {exc}')
            self.problem = problem
            return
        self.problem = self.error = ''
        self.server.publish(self.snapshot())

    def stop(self):
        server, self.server = self.server, None
        if server:
            server.stop()

    def url(self):
        return link(self.server.host, self.server.port, self.server.token) if self.server else ''

    def tick(self):
        if time.time() - self._checked > 15:
            self.sync()
        if self.server:
            self.server.publish(self.snapshot())

    # ---- estado mostrado no celular
    def _accepts(self, part, effect):
        return part in compatible_destinations(effect) and (
            part != 'ram' or memory_effect_available(effect, self.app.ram_sticks()))

    def _part(self, part):
        sel = self.app.selections[part]
        effect = effect_of(sel)
        mode = 'colour' if sel.get('mode') == 'effect' and effect == 'static' else sel.get('mode', 'colour')
        try:
            # Instantes fixos: o desenho só muda quando a escolha muda.
            light = [rgb_to_hex(single({**sel, 'brightness': 100, 'ram_usage': False}, 1000 + 0.7 * i))
                     for i in range(5 if mode == 'effect' else 1)]
        except (KeyError, TypeError, ValueError):
            light = [led_hex(sel)]
        return {'key': part, 'name': LABELS[part], 'on': self.app.is_on(part), 'mode': mode,
                'colour': sel.get('colour', '#ffffff').lower(), 'light': light, 'brightness': sel.get('brightness', 50),
                'temperature': sel.get('temperature', 500), 'effect': effect,
                'speed': speed_percent(sel.get('speed', 50))}

    def snapshot(self):
        parts = self.app.active_parts('all')
        effects = [{'key': key, 'name': name, 'group': GROUPS[key], 'colour': colour,
                    'parts': [p for p in parts if self._accepts(p, key)]} for key, name, colour, _ in CATALOGUE]
        return {'parts': [self._part(p) for p in parts], 'effects': [e for e in effects if e['parts']],
                'sticks': self.app.ram_sticks() or 4, 'done': self.done, 'error': self.error}

    # ---- comandos vindos do celular
    def deliver(self, entry):
        """Recebe do servidor; descarta o que chegou com um acesso já encerrado."""
        if self.server and entry.get('key') == self.server.token:
            self.receive(entry)

    def receive(self, entry):
        self.queue = merge(self.queue, entry)
        self.flush()

    def flush(self):
        if not self.queue or self.app.busy():
            return
        entry, *self.queue = self.queue
        try:
            if entry.get('refresh'):
                self.app.read_strip()
            else:
                self._run(entry)
        except Exception as exc:  # um pedido do celular nunca pode parar o app
            self.app.log(f'Celular: {type(exc).__name__}: {exc}')
            self._finish(entry, 'Não foi possível aplicar. Tente de novo.')

    def _finish(self, entry, error=''):
        self.done, self.error = entry.get('seq', self.done), error
        if self.server:
            self.server.publish(self.snapshot())

    def _run(self, entry):
        target, change, selections = entry['part'], entry['change'], self.app.selections
        parts = self.app.active_parts(target)
        if not parts:
            return self._finish(entry, 'Este destino não está disponível no PC.')
        # Cada peça conserva o que não foi mexido: brilho em Tudo não iguala as cores.
        new = {part: dict(selections[part]) for part in parts}
        if change:
            wanted = {}
            for part in parts:
                own = change
                if target == 'all' and 'mode' not in change and effect_of(selections[part]) == 'static':
                    # Cor e velocidade do efeito não valem para quem está sem efeito.
                    own = {key: value for key, value in change.items() if key == 'brightness'}
                sel = {**selections[part], **own}
                if own and self._accepts(part, effect_of(sel)):
                    wanted[part] = sel
            if not wanted and entry['on'] is not False:
                return self._finish(entry, f'{LABELS.get(target, "Este destino")}: efeito não disponível.')
            # Desligar alcança todas as peças, mesmo as que não aceitam o efeito pedido antes.
            new = {**new, **wanted} if entry['on'] is False else wanted
            selections.update(wanted)
            if target == 'all':
                selections['all'] = {**selections['all'], **change}
            self.app.changed(target)
        job = self.app.make_job(list(new), lambda part: new[part], entry['on'])

        def safe():
            try:
                return job()
            except Exception as exc:
                return [], [str(exc)]  # sem erro na fila do app: lá ele abriria uma janela no PC
        safe.accepted = job.accepted

        def finished(result):
            self.app.report(result, entry['on'] is not False)
            self._finish(entry, ' '.join(result[1]))
        self.app.start(safe, finished)
