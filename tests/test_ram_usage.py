import unittest

from effects import EFFECTS, MEMORY_EFFECTS
from fx import frame, is_animated, reactive_effects, usage_mask
from pc_rgb import board_colours, stick_colours
from reactive_inputs import memory_input


class RamUsageTests(unittest.TestCase):
    def test_limits_missing_and_partial_led(self):
        rows = [[(100, 80, 60)] * 5, [(100, 80, 60)] * 10]
        self.assertEqual(usage_mask(rows, 100), rows)
        self.assertEqual(usage_mask(rows, 150), rows)
        for value in (0, -1, None, float('nan'), float('inf')):
            self.assertTrue(all(rgb == (0, 0, 0) for row in usage_mask(rows, value) for rgb in row))
        result = usage_mask(rows, 50)
        self.assertEqual(result[0], [(100, 80, 60), (100, 80, 60), (50, 40, 30), (0, 0, 0), (0, 0, 0)])
        self.assertEqual(result[1][:5], rows[1][:5])
        self.assertEqual(result[1][5:], [(0, 0, 0)] * 5)
        self.assertEqual(rows[0][2], (100, 80, 60))

    def test_all_effects_keep_their_colours_inside_usage(self):
        for effect, *_ in [*EFFECTS, *MEMORY_EFFECTS]:
            with self.subTest(effect=effect):
                sel = dict(mode='effect', effect=effect, colour='#ff0000', ram_usage=True)
                sticks = {str(i): dict(sel=sel, on=True, group=1) for i in range(4)}
                samples = dict(ram_usage=40, audio=(0.5,) * 4, thermometer=('CPU', 55))
                baseline = frame(sel, 1.3, sticks=4, inputs=samples)
                result = stick_colours(sticks, list(sticks), 1.3, inputs=samples)
                for i, row in enumerate(result.values()):
                    self.assertEqual(row[:2], baseline[i][:2])
                    self.assertEqual(row[2:], [(0, 0, 0)] * 3)

    def test_off_unselected_and_board_are_preserved(self):
        sel = dict(mode='colour', colour='#ff0000', ram_usage=True)
        sticks = {'a': dict(sel=sel, on=True, group=1),
                  'b': dict(sel=sel, on=False, group=1),
                  'c': dict(sel=dict(sel, ram_usage=False), on=True, group=2)}
        result = stick_colours(sticks, list(sticks), 0, inputs={'ram_usage': 40})
        self.assertEqual(result['a'], [(255, 0, 0)] * 2 + [(0, 0, 0)] * 3)
        self.assertEqual(result['b'], [(0, 0, 0)] * 5)
        self.assertEqual(result['c'], [(255, 0, 0)] * 5)
        physical = stick_colours(sticks, list(sticks), 0, inputs={'ram_usage': 40}, led=True)
        self.assertEqual(physical['a'], list(reversed(result['a'])))
        self.assertEqual(board_colours(sel, 0, inputs={'ram_usage': 0}), [(255, 0, 0)] * 5)

    def test_static_refresh_and_source_lifecycle(self):
        sel = dict(mode='colour', ram_usage=True)
        self.assertTrue(is_animated(sel))
        self.assertEqual(reactive_effects([dict(sel=sel, on=True)]), {'ram_usage'})
        self.assertEqual(reactive_effects([dict(sel=sel, on=False)]), set())
        self.assertEqual(reactive_effects([dict(sel=dict(sel, mode='effect', effect='audio'), on=True)]),
                         {'ram_usage', 'audio'})

    def test_windows_memory_reading(self):
        with memory_input() as read:
            self.assertGreaterEqual(read(), 0)
            self.assertLessEqual(read(), 100)
