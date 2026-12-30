"""Acesso à Tuya Cloud: assinatura das chamadas, token e envio dos comandos da fita."""
import colorsys
import hashlib
import hmac
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from tuya_devices import endpoint, light_profile, profile_key, read_status, translate


def colour_value(hex_colour, brightness):
    rgb = tuple(int(hex_colour[i:i+2], 16) / 255 for i in (1, 3, 5))
    h, s, _ = colorsys.rgb_to_hsv(*rgb)
    return json.dumps({'h': round(h*360), 's': round(s*1000),
                       'v': max(10, min(1000, round(brightness*10)))}, separators=(',', ':'))


def make_headers(client, secret, method, path, body, token='', timestamp=None):
    t = str(timestamp if timestamp is not None else int(time.time()*1000))
    to_sign = method + '\n' + hashlib.sha256(body).hexdigest() + '\n\n' + path
    signature = hmac.new(secret.encode(), (client+token+t+to_sign).encode(), hashlib.sha256).hexdigest().upper()
    headers = {'client_id': client, 't': t, 'sign': signature,
               'sign_method': 'HMAC-SHA256', 'Content-Type': 'application/json'}
    if token:
        headers['access_token'] = token
    return headers


# Recusas que não mudam sozinhas: permissão, API não autorizada, serviço vencido.
PERMANENT = re.compile(r'Tuya (1106|1108|28841\d+):|Erro HTTP 4(?!29)\d\d')


class Offline(RuntimeError):
    """Sem acesso à Tuya: não diz nada sobre o que o controlador aceita."""


class Tuya:
    def __init__(self, config, on_profile=None):
        self.config = dict(config)
        self.on_profile = on_profile  # recebe o perfil lido do controlador, para guardar
        saved = self.config.get('tuya_profile') or {}
        self.profile = saved.get('profile') if saved.get('key') == profile_key(self.config) else None
        self.learn_after = 0
        self.token = ''
        self.expires = 0
        self.timeout = 15

    def raw(self, method, path, payload=None, token=''):
        body = b'' if payload is None else json.dumps(payload, separators=(',', ':')).encode()
        headers = make_headers(self.config['client_id'], self.config['secret'], method, path, body, token)
        req = urllib.request.Request(endpoint(self.config.get('region'))+path, data=body if payload is not None else None,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f'Erro HTTP {exc.code}. Confira a conexão e as permissões da Tuya.') from None
        except (urllib.error.URLError, TimeoutError):
            raise Offline('Não foi possível acessar a Tuya. Confira sua internet.') from None
        if not data.get('success'):
            code = str(data.get('code', '?'))
            hints = {'1004': 'Confira Access ID e Secret do projeto atual.',
                     '1010': 'Token inválido. Tente novamente.',
                     '1106': 'Confira região, APIs autorizadas e permissão de controle.',
                     '28841002': 'Confira a validade do serviço IoT Core na Tuya.'}
            raise RuntimeError(f"Tuya {code}: {data.get('msg', 'Falha na API')}. {hints.get(code, '')}")
        return data.get('result')

    def request(self, method, suffix, payload=None):
        if time.time() >= self.expires:
            auth = self.raw('GET', '/v1.0/token?grant_type=1')
            self.token = auth['access_token']
            self.expires = time.time() + max(0, int(auth.get('expire_time', 7200))-60)
        device = urllib.parse.quote(self.config['device_id'], safe='')
        try:
            return self.raw(method, f'/v1.0/iot-03/devices/{device}/{suffix}', payload, self.token)
        except RuntimeError as exc:
            if 'Tuya 1010:' in str(exc):
                self.expires = 0
            raise

    def send(self, commands):
        result = self.request('POST', 'commands', {'commands': commands})
        if result is False:
            raise RuntimeError('A Tuya não aceitou o comando.')
        return result

    def learn(self):
        """Lê uma vez os códigos e as faixas do controlador. Se não der, o app segue
        com os comandos padrão e só pergunta de novo depois de dez minutos."""
        if self.profile is not None or time.time() < self.learn_after:
            return
        self.learn_after = time.time() + 600
        try:
            self.profile = light_profile(self.request('GET', 'functions'))
        except Offline:
            self.learn_after = 0  # pergunta de novo assim que a internet voltar
            raise
        except RuntimeError as exc:
            if not PERMANENT.search(str(exc)):
                self.learn_after = 0  # instabilidade: pergunta de novo no próximo comando
            return
        if self.profile is not None and self.on_profile:
            self.on_profile(self.profile)

    def send_light(self, commands, learn=True):
        """Envia comandos do app já traduzidos para este controlador."""
        if learn:
            self.learn()
        return self.send(translate(commands, self.profile))

    def read_light(self):
        self.learn()
        return read_status(self.request('GET', 'status'), self.profile)


def command(code, value):
    return {'code': code, 'value': value}
