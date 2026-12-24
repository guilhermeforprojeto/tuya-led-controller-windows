"""Leitura e gravação da configuração do app."""
import json
import time

DAMAGED = 'config-danificada.json'
TRIES, PAUSE = 6, 0.02  # espera curta: a gravação acontece na thread da janela


def load(path, log):
    """Configuração salva, ou {} se não houver. Um arquivo ilegível é guardado ao lado:
    sem isso, a próxima gravação apagaria as chaves de vez."""
    try:
        data = path.read_bytes()
    except OSError:
        return {}
    try:
        saved = json.loads(data.decode('utf-8'))
        if isinstance(saved, dict):
            return saved
        problem = 'conteúdo inesperado'
    except ValueError as exc:
        problem = type(exc).__name__
    try:
        copy = path.with_name(DAMAGED)
        if copy.exists():  # a primeira cópia pode ser a que tem as chaves
            copy = path.with_name(time.strftime('config-danificada-%Y%m%d-%H%M%S.json'))
        path.replace(copy)
        log(f'Configuração ilegível ({problem}); cópia guardada em {copy.name}.')
    except OSError as exc:
        log(f'Configuração ilegível ({problem}); não foi possível guardar a cópia: {exc}')
    return {}


def save(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, indent=2), encoding='utf-8')
    for attempt in range(1, TRIES + 1):
        try:
            temp.replace(path)
            return
        except PermissionError:  # antivírus ou backup lendo o arquivo por um instante
            if attempt == TRIES:
                raise
            time.sleep(PAUSE)
