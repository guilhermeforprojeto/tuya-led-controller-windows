"""Diferenças entre contas e controladores Tuya: região da API e códigos de comando.

O app monta os comandos numa forma única (códigos `_v2`, escala 0–1000). Aqui eles
são traduzidos para o que cada controlador declara em `/functions`, e o estado lido
volta para a mesma forma.
"""
import colorsys
import json

from pc_rgb import white_rgb

# chave, nome na tela, host (https://developer.tuya.com/en/docs/iot/api-request)
REGIONS = [
    ('us', 'Western America', 'https://openapi.tuyaus.com'),
    ('us-e', 'Eastern America', 'https://openapi-ueaz.tuyaus.com'),
    ('eu', 'Central Europe', 'https://openapi.tuyaeu.com'),
    ('eu-w', 'Western Europe', 'https://openapi-weaz.tuyaeu.com'),
    ('in', 'India', 'https://openapi.tuyain.com'),
    ('sg', 'Singapore', 'https://openapi-sg.iotbing.com'),
    ('cn', 'China', 'https://openapi.tuyacn.com'),
]
DEFAULT_REGION = 'us'
_HOSTS = {key: host for key, _, host in REGIONS}

SWITCHES = ('switch_led', 'switch_led_1', 'led_switch', 'switch_1', 'switch')


def region_of(config):
    region = config.get('region')
    return region if region in _HOSTS else DEFAULT_REGION


def endpoint(region):
    return _HOSTS.get(region, _HOSTS[DEFAULT_REGION])


def profile_key(config):
    return f"{region_of(config)}:{config.get('device_id', '')}"


def _values(item):
    try:
        values = json.loads(item.get('values') or '{}')
    except (TypeError, ValueError):
        return {}
    return values if isinstance(values, dict) else {}


def _range(values, low, high):
    values = values if isinstance(values, dict) else {}
    try:
        lo, hi = float(values.get('min', low)), float(values.get('max', high))
    except (TypeError, ValueError):
        return [low, high]
    return [round(lo), round(hi)] if hi > lo else [low, high]


def light_profile(answer):
    """Resume `/functions` no que o app usa. None = resposta sem informação."""
    items = answer.get('functions') if isinstance(answer, dict) else None
    codes = {item['code']: _values(item) for item in items or []
             if isinstance(item, dict) and item.get('code')}
    if not codes:
        return None

    def pick(*names):
        return next((name for name in names if name in codes), None)

    profile = {'switch': pick(*SWITCHES), 'modes': None, 'bright': None, 'temp': None,
               'colour': None, 'scene': pick('scene_data_v2')}
    if 'work_mode' in codes:
        modes = codes['work_mode'].get('range')
        profile['modes'] = list(modes) if isinstance(modes, list) else []
    bright = pick('bright_value_v2', 'bright_value')
    if bright:
        limits = (10, 1000) if bright.endswith('_v2') else (25, 255)
        profile['bright'] = {'code': bright, 'range': _range(codes[bright], *limits)}
    temp = pick('temp_value_v2', 'temp_value')
    if temp:
        top = 1000 if temp.endswith('_v2') else 255
        profile['temp'] = {'code': temp, 'range': _range(codes[temp], 0, top)}
    colour = pick('colour_data_v2', 'colour_data')
    if colour:
        # Sem faixa declarada, a escala da cor acompanha a do brilho do aparelho.
        wide = colour.endswith('_v2') or bool(profile['bright'] and profile['bright']['range'][1] > 255)
        top = 1000 if wide else 255
        profile['colour'] = {'code': colour,
                             's': _range(codes[colour].get('s'), 0, top)[1],
                             'v': _range(codes[colour].get('v'), 0, top)[1]}
    return profile


def _command(code, value):
    return {'code': code, 'value': value}


def _colour(h, s, v):
    return json.dumps({'h': h, 's': s, 'v': v}, separators=(',', ':'))


def _white_as_colour(values):
    """Fita só RGB: branco quente/frio aproximado com os LEDs coloridos."""
    r, g, b = (c / 255 for c in white_rgb(values.get('temp_value_v2', 500)))
    h, s, _ = colorsys.rgb_to_hsv(r, g, b)
    return _colour(round(h * 360), round(s * 1000), values.get('bright_value_v2', 1000))


def translate(commands, profile):
    """Comandos do app → comandos do controlador. Sem perfil, seguem como estão."""
    if not profile:
        return commands
    if not profile['switch']:
        raise RuntimeError('Este dispositivo Tuya não é um controlador de luz compatível.')
    given = {c['code']: c['value'] for c in commands}
    no_white = not profile['bright'] or bool(profile['modes'] and 'white' not in profile['modes'])
    if 'bright_value_v2' in given and no_white and profile['colour']:
        commands = [c for c in commands if c['code'] not in ('work_mode', 'bright_value_v2', 'temp_value_v2')]
        commands += [_command('work_mode', 'colour'), _command('colour_data_v2', _white_as_colour(given))]
    out = []
    for c in commands:
        code, value = c['code'], c['value']
        if code == 'switch_led':
            out.append(_command(profile['switch'], value))
        elif code == 'work_mode':
            if value == 'colour' and not profile['colour']:
                raise RuntimeError('Este controlador não tem cores; use o modo Branco.')
            if value == 'scene' and not (profile['scene'] and (not profile['modes'] or 'scene' in profile['modes'])):
                raise RuntimeError('Este controlador não aceita os efeitos do app; use Cor ou Branco.')
            if value == 'white' and not profile['bright']:
                raise RuntimeError('Este controlador não permite ajustar o branco.')
            # Sem work_mode (ou sem esse valor na lista), o próprio dado define o modo.
            if profile['modes'] is not None and (not profile['modes'] or value in profile['modes']):
                out.append(c)
        elif code == 'bright_value_v2':
            if profile['bright']:
                lo, hi = profile['bright']['range']
                out.append(_command(profile['bright']['code'], max(lo, min(hi, round(value / 1000 * hi)))))
        elif code == 'temp_value_v2':
            if profile['temp']:
                lo, hi = profile['temp']['range']
                out.append(_command(profile['temp']['code'], round(lo + (hi - lo) * value / 1000)))
        elif code == 'colour_data_v2':
            colour, target = json.loads(value), profile['colour']
            if not target:
                raise RuntimeError('Este controlador não tem cores; use o modo Branco.')
            out.append(_command(target['code'], _colour(
                colour['h'], round(colour['s'] / 1000 * target['s']),
                max(1, round(colour['v'] / 1000 * target['v'])))))
        else:
            out.append(c)
    return out


def read_status(items, profile):
    """Estado do controlador → {código do app: valor}, na escala 0–1000 e com a
    cor já como dicionário. Valores ilegíveis ficam de fora."""
    raw = {item['code']: item.get('value') for item in items or []
           if isinstance(item, dict) and item.get('code')}
    profile = profile or {}
    out = {}
    switch = profile.get('switch') or 'switch_led'
    if switch in raw:
        out['switch_led'] = bool(raw[switch])
    if 'work_mode' in raw:
        out['work_mode'] = raw['work_mode']
    bright = profile.get('bright') or {'code': 'bright_value_v2', 'range': [10, 1000]}
    temp = profile.get('temp') or {'code': 'temp_value_v2', 'range': [0, 1000]}
    colour = profile.get('colour') or {'code': 'colour_data_v2', 's': 1000, 'v': 1000}
    try:
        out['bright_value_v2'] = round(raw[bright['code']] / bright['range'][1] * 1000)
    except (KeyError, TypeError):
        pass
    try:
        lo, hi = temp['range']
        out['temp_value_v2'] = max(0, min(1000, round((raw[temp['code']] - lo) / (hi - lo) * 1000)))
    except (KeyError, TypeError):
        pass
    try:
        value = raw[colour['code']]
        value = json.loads(value) if isinstance(value, str) else value
        out['colour_data_v2'] = {'h': round(value['h']), 's': round(value['s'] / colour['s'] * 1000),
                                 'v': round(value['v'] / colour['v'] * 1000)}
    except (KeyError, TypeError, ValueError):
        pass
    return out
