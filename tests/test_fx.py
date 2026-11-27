import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fx import frame, single, is_animated, led_rgb, PERIOD
from pc_rgb import stick_colours
from effects import (FLUID_EFFECTS, MEMORY_EFFECTS, REACTIVE_EFFECTS,
                     memory_effect_available, speed_percent)


def brightest(rows):
    return max(range(len(rows)), key=lambda i: sum(rows[i][0]))


class FxTests(unittest.TestCase):
    def test_static_colour_and_brightness(self):
        rows = frame({'mode': 'colour', 'colour': '#ff0000', 'brightness': 50}, 0, sticks=2)
        self.assertEqual(rows[0][0], (127.5, 0, 0))
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[0]), 5)

    def test_chase_walks_sticks_in_order(self):
        sel = {'mode': 'effect', 'effect': 'chase', 'colour': '#00ff00', 'speed': 'medium'}
        period = PERIOD['medium']
        heads = [brightest(frame(sel, period * f, sticks=4)) for f in (0.15, 0.35, 0.55, 0.75)]
        self.assertEqual(heads, sorted(heads))
        self.assertEqual(heads[0], 0)
        self.assertEqual(heads[-1], 3)

    def test_all_sticks_share_one_clock(self):
        sel = {'mode': 'effect', 'effect': 'breathing', 'colour': '#ffffff'}
        rows = frame(sel, 1.0, sticks=4)
        self.assertTrue(all(row == rows[0] for row in rows))
        self.assertEqual(single(sel, 1.0), rows[0][0])

    def test_led_colour_is_pure_and_keeps_brightness(self):
        from fx import purify, led_hex
        r, g, b = purify((255, 26, 26))           # "Vermelho" da paleta
        self.assertEqual(r, 255)
        self.assertLess(g, 3)                      # de 10% para ~1%: vermelho puro
        self.assertEqual(max(purify((128, 13, 13))), 128)  # brilho preservado
        self.assertEqual(purify((0, 0, 0)), (0, 0, 0))
        self.assertEqual(led_hex({'colour': '#ff0000'}), '#ff0000')
        # Com branco pedido de propósito, o branco aparece de verdade no LED.
        self.assertGreater(int(led_hex({'colour': '#ff0000', 'white': 50})[3:5], 16), 40)

    def test_white_in_colour_mixes_towards_white(self):
        from fx import with_white
        self.assertEqual(with_white((255, 0, 0), 0), (255, 0, 0))
        self.assertEqual(with_white((255, 0, 0), 100), (255, 255, 255))
        rows = frame({'mode': 'colour', 'colour': '#ff0000', 'white': 50}, 0)
        self.assertEqual(rows[0][0], (255, 127.5, 127.5))

    def test_animated_flags(self):
        self.assertFalse(is_animated({'mode': 'colour'}))
        self.assertFalse(is_animated({'mode': 'effect', 'effect': 'static'}))
        self.assertTrue(is_animated({'mode': 'effect', 'effect': 'rainbow'}))

    def test_memory_presets_produce_distinct_animated_frames_and_respect_brightness(self):
        signatures = []
        for key, *_ in MEMORY_EFFECTS:
            if key in REACTIVE_EFFECTS:
                continue
            with self.subTest(effect=key):
                selection = {'mode': 'effect', 'effect': key, 'speed': 55, 'brightness': 40}
                frames = [frame(selection, t, 4) for t in (0, 0.75, 1.5, 2.25)]
                self.assertTrue(any(item != frames[0] for item in frames[1:]))
                self.assertTrue(all(0 <= channel <= 102 for item in frames for row in item
                                    for colour in row for channel in colour))
                signatures.append(tuple(frames[0][0]))
        self.assertEqual(len(set(signatures)), len(MEMORY_EFFECTS) - len(REACTIVE_EFFECTS))

    def test_fluid_effects_keep_smooth_transitions_at_maximum_speed(self):
        for key, *_ in FLUID_EFFECTS:
            with self.subTest(effect=key):
                selection = {'mode': 'effect', 'effect': key, 'speed': 100}
                frames = [frame(selection, step / 30, sticks=4) for step in range(241)]
                self.assertTrue(any(len({tuple(row) for row in sample}) > 1 for sample in frames))
                largest_step = max(abs(a - b)
                                   for before, after in zip(frames, frames[1:])
                                   for first_row, next_row in zip(before, after)
                                   for first_led, next_led in zip(first_row, next_row)
                                   for a, b in zip(first_led, next_led))
                self.assertLess(largest_step, 22)

    def test_speed_slider_preserves_legacy_settings_and_adds_intermediate_values(self):
        selection = {'mode': 'effect', 'effect': 'aurora'}
        for original, percent in [('slow', 0), ('medium', 50), ('fast', 100)]:
            self.assertEqual(speed_percent(original), percent)
            self.assertEqual(frame(dict(selection, speed=original), 0.8),
                             frame(dict(selection, speed=percent), 0.8))
        self.assertNotEqual(frame(dict(selection, speed=42), 0.8),
                            frame(dict(selection, speed=43), 0.8))
        self.assertEqual(speed_percent('invalid'), 50)

    def test_brick_breaker_removes_a_brick_after_impact_only_with_four_sticks(self):
        selection = {'mode': 'effect', 'effect': 'brick_breaker', 'speed': 'medium'}
        for count in (1, 2, 3, 5):
            self.assertFalse(memory_effect_available('brick_breaker', count))
            self.assertEqual(frame(selection, 0, sticks=count), [[(0, 0, 0)] * 5] * count)
            self.assertTrue(memory_effect_available('aurora', count))
        self.assertFalse(memory_effect_available('brick_breaker', 4, 2))
        self.assertTrue(memory_effect_available('brick_breaker', 4, 4))
        before = frame(selection, 0, sticks=4)
        after = frame(selection, PERIOD['medium'] * 0.86 / 1.65, sticks=4)
        self.assertEqual(before[1][3], (64, 205, 190))
        self.assertEqual(after[1][3], (4, 9, 27))
        self.assertEqual(before[0][4], after[0][4])

    def test_brick_breaker_maps_paddle_to_bottom_of_physical_pentes(self):
        selection = {'mode': 'effect', 'effect': 'brick_breaker'}
        addresses = ['a', 'b', 'c', 'd']
        sticks = {address: {'sel': selection, 'on': True, 'group': 1} for address in addresses}
        preview = stick_colours(sticks, addresses, 0)
        hardware = stick_colours(sticks, addresses, 0, led=True)
        for address in addresses:
            self.assertEqual(hardware[address][0], led_rgb(selection, preview[address][-1]))
            self.assertEqual(hardware[address][-1], led_rgb(selection, preview[address][0]))

    def test_reactive_effects_use_their_inputs(self):
        selection = {'mode': 'effect'}
        screen = frame(dict(selection, effect='screen'), 0, 2,
                       inputs={'screen': (((255, 0, 0), (0, 0, 255)),)})
        self.assertEqual(screen[0][0], (255, 0, 0))
        self.assertEqual(screen[1][0], (0, 0, 255))
        audio = frame(dict(selection, effect='audio'), 0, 2, inputs={'audio': (0.8, 0.1, 0)})
        self.assertGreater(sum(audio[0][3]), 0)
        self.assertEqual(audio[0][-1], (0, 0, 0))
        self.assertEqual(audio[1][3], (0, 0, 0))
        thermometer = dict(selection, effect='thermometer')
        self.assertEqual(single(thermometer, 1), (0, 0, 0))
        cold = frame(thermometer, 0, inputs={'thermometer': ('CPU', 32)})[0][0]
        hot = frame(thermometer, 0, inputs={'thermometer': ('GPU', 91)})[0][0]
        self.assertGreater(cold[2], cold[0])
        self.assertGreater(hot[0], hot[2])

    def test_groups_and_off(self):
        red = {'mode': 'colour', 'colour': '#ff0000'}
        sticks = {'a': {'sel': red, 'on': True, 'group': 1}, 'b': {'sel': red, 'on': False, 'group': 1},
                  'c': {'sel': {'mode': 'colour', 'colour': '#0000ff'}, 'on': True, 'group': 2}}
        out = stick_colours(sticks, ['a', 'b', 'c', 'd'], 0)
        self.assertEqual(out['a'][0], (255, 0, 0))
        self.assertEqual(out['b'], [(0, 0, 0)] * 5)
        self.assertEqual(out['c'][0], (0, 0, 255))
        self.assertNotIn('d', out)  # pente sem estado: o app não mexe


if __name__ == '__main__':
    unittest.main()
