"""Transforma uma seleção (cor, branco ou efeito) nos envios para a fita e o PC."""
from effects import PER_LED_EFFECTS, tuya_scene
from fx import effect_of, led_hex
from pc_rgb import OTHER
from tuya_client import colour_value, command

PARTS = {'all': ('strip', 'board', 'ram', 'other'), 'strip': ('strip',),
         'board': ('board',), 'ram': ('ram',), 'other': ('other',)}
PC_TYPES = {'board': 0, 'other': OTHER}
NAMES = {'strip': 'fita', 'board': 'placa-mãe', 'ram': 'memórias', 'other': 'outros dispositivos'}


def tuya_commands(sel):
    mode = sel['mode']
    if mode == 'effect' and sel['effect'] != 'static':
        return [command('switch_led', True), command('work_mode', 'scene'),
                command('scene_data_v2', tuya_scene(sel['effect'], led_hex(sel),
                                                    sel['brightness'], sel['speed']))]
    if mode == 'white':
        return [command('switch_led', True), command('work_mode', 'white'),
                command('bright_value_v2', max(10, sel['brightness']*10)),
                command('temp_value_v2', sel['temperature'])]
    return [command('switch_led', True), command('work_mode', 'colour'),
            command('colour_data_v2', colour_value(led_hex(sel), sel['brightness']))]


def ram_selection(sel, led_colours):
    if effect_of(sel) in PER_LED_EFFECTS:
        return dict(sel, led_colours=led_colours or {})
    return dict(sel)


def make_job(app, parts, sel_for, power_on=None, positions=None):
    """Monta o trabalho do worker. sel_for(part) devolve a seleção da parte.
    Os dados são copiados aqui, na thread da interface.

    app: send_light(comandos), pc (PcLighting), led_colours() e mark_power(partes, ligado)."""
    steps = []
    if 'strip' in parts:
        cmds = ([command('switch_led', power_on)] if power_on is not None
                else tuya_commands(sel_for('strip')))
        steps.append((NAMES['strip'], lambda c=cmds: app.send_light(c)))
    for part in ('board', 'other'):
        if part not in parts:
            continue
        types = (PC_TYPES[part],)
        if power_on is False:
            steps.append((NAMES[part], lambda k=types: app.pc.off(k)))
        else:
            sel = dict(sel_for(part))
            steps.append((NAMES[part], lambda s=sel, k=types: app.pc.apply_selection(s, k)))
    if 'ram' in parts:
        # Na aba Memórias, só os pentes escolhidos; nas outras, todos.
        sel = ram_selection(sel_for('ram'), app.led_colours())
        if power_on is None:
            steps.append((NAMES['ram'], lambda s=sel, p=positions: app.pc.apply_selection(s, (1,), p)))
        else:
            steps.append((NAMES['ram'], lambda on=power_on, s=sel, p=positions:
                          app.pc.ram_power(on, p, fallback=s)))

    def job():
        done, errors = [], []
        for name, step in steps:
            try:
                app.pc.skipped = []
                step()
                skipped = app.pc.skipped
                done.append(name + (f" (sem suporte: {', '.join(skipped)})" if skipped else ''))
            except Exception as exc:
                errors.append(f'{name}: {exc}')
        if errors and not done:
            raise RuntimeError('\n'.join(errors))
        return done, errors
    # Chamado por quem aceita o trabalho: um clique descartado não conta.
    job.accepted = lambda: app.mark_power([part for part in parts if part in PC_TYPES], power_on is not False)
    return job
