"""Seletor de cores numa janela real, posicionada fora da tela."""
import os
import sys
import tkinter as tk
import unittest
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interface
from colour_picker import (FIELD_H, MIN_SAT, ColourPicker, HueSatField, NamedSwatches,
                           hex_from_hs, hs_from_hex, parse_hex)
from palettes import GROUPS

KEPT = []  # raízes e imagens vivas até o fim: o Tcl não pode ser liberado por outra thread


class ColourMathTests(unittest.TestCase):
    def test_parse_hex_accepts_short_and_long_forms(self):
        self.assertEqual(parse_hex(' #FA0 '), '#ffaa00')
        self.assertEqual(parse_hex('8A2BFF'), '#8a2bff')
        for invalid in ('', None, 'roxo', '#12345', '#1234567', '#ggg'):
            self.assertIsNone(parse_hex(invalid), invalid)

    def test_hue_and_saturation_round_trip(self):
        self.assertEqual(hex_from_hs(0, 1), '#ff0000')
        self.assertEqual(hex_from_hs(0.5, 0), '#ffffff')
        hue, sat = hs_from_hex('#00ff00')
        self.assertAlmostEqual(hue, 1 / 3)
        self.assertEqual(sat, 1)


@unittest.skipUnless(os.name == 'nt', 'Abre janelas do Windows')
class PickerTests(unittest.TestCase):
    def setUp(self):
        images = OrderedDict()
        patcher = patch.object(interface, '_AA_CACHE', images)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = tk.Tk()
        KEPT.extend((self.root, images))
        self.addCleanup(self.root.destroy)
        self.root.geometry('200x100+6000+6000')
        self.root.update()
        self.picked = Mock()

    def picker(self, initial='#8a2bff', recent=()):
        picker = ColourPicker(self.root, initial, self.picked, recent)
        self.root.update()
        return picker

    def open_tab(self, picker, key):
        picker.tab.set(key)
        self.root.update()
        return picker.pages[key]

    def cell_centre(self, grid, index):
        x, y, width = grid._cell(index)
        return round(x + width / 2), round(y + grid.R + 4)

    def click(self, widget, x, y, sequence='<Button-1>'):
        widget.event_generate(sequence, x=x, y=y)
        self.root.update()

    def texts(self, canvas):
        return [canvas.itemcget(i, 'text') for i in canvas.find_all() if canvas.type(i) == 'text']

    def walk(self, widget):
        for child in widget.winfo_children():
            yield child
            yield from self.walk(child)

    def recent_row(self, picker):
        return next((w for w in self.walk(picker.win)
                     if isinstance(w, interface._Canvas) and w.find_withtag('c')), None)

    def test_opens_on_the_tab_that_holds_the_current_colour(self):
        for colour, tab in (('#8A2BFF', 'vivas'), ('#ff8c2e', 'aconchego'),
                            ('#d6ecff', 'foco'), ('#0f4c81', 'pantone')):
            picker = self.picker(colour)
            self.assertEqual(picker.tab.get(), tab, colour)
            picker.win.destroy()

    def test_custom_colour_opens_on_the_free_tab(self):
        self.assertEqual(self.picker('#123456').tab.get(), 'livre')

    def test_typed_hex_counts_even_without_enter(self):
        chosen = []
        picker = self.picker('#8a2bff')
        picker.on_pick = chosen.append
        picker.hex_text.set('#00ff00')
        picker.confirm()
        self.assertEqual(chosen, ['#00ff00'])

    def test_recent_colours_without_hash_are_accepted(self):
        self.assertEqual(self.picker(recent=['FFAA00', 'x', None]).recent, ['#ffaa00'])

    def test_title_and_hex_follow_the_colour(self):
        picker = self.picker(None)
        self.assertEqual((picker.title.cget('text'), picker.hex_text.get()), ('Violeta', '#8A2BFF'))
        picker.set('#123456')
        self.assertEqual((picker.title.cget('text'), picker.hex_text.get()),
                         ('Cor personalizada', '#123456'))

    def test_every_tab_shows_its_own_page_and_hint(self):
        picker = self.picker()
        hints = set()
        for key in [k for k, _, _ in GROUPS] + ['livre']:
            page = self.open_tab(picker, key)
            self.assertEqual([p for p in picker.pages.values() if p.winfo_manager()], [page])
            hints.add(picker.hint.cget('text'))
        self.assertEqual(len(hints), len(picker.pages))

    def test_clicking_a_swatch_chooses_it_and_double_click_confirms(self):
        picker = self.picker()
        grid = self.open_tab(picker, 'vivas')
        x, y = self.cell_centre(grid, 6)
        self.click(grid, x, y)
        self.assertEqual(picker.colour.get(), '#1f5bff')
        self.picked.assert_not_called()
        self.click(grid, x, y)  # o segundo clique seguido é o duplo clique
        self.picked.assert_called_once_with('#1f5bff')
        self.assertFalse(picker.win.winfo_exists())

    def test_clicking_an_empty_cell_changes_nothing(self):
        picker = self.picker()
        grid = self.open_tab(picker, 'aconchego')  # 8 cores: sobram duas células vazias
        self.click(grid, *self.cell_centre(grid, 9))
        self.assertEqual(picker.colour.get(), '#8a2bff')

    def test_hover_grows_only_the_swatch_under_the_pointer(self):
        picker = self.picker()
        grid = self.open_tab(picker, 'vivas')
        def widths():
            images = [i for i in grid.find_all() if grid.type(i) == 'image']
            return [grid.bbox(i)[2] - grid.bbox(i)[0] for i in images[2:4]]

        resting = widths()
        self.assertEqual(resting[0], resting[1])
        x, y = self.cell_centre(grid, 2)
        grid.event_generate('<Enter>', x=x, y=y)  # o Tk só entrega <Motion> depois da entrada
        self.root.update()
        grid.event_generate('<Motion>', x=x, y=y)
        hovered = widths()
        self.assertGreater(hovered[0], hovered[1])
        grid.event_generate('<Leave>')
        self.assertEqual(widths(), resting)

    def test_year_is_drawn_below_the_pantone_name(self):
        picker = self.picker()
        grid = self.open_tab(picker, 'pantone')
        texts = self.texts(grid)
        self.assertIn('Mocha Mousse', texts)
        self.assertIn('2025', texts)
        self.assertEqual(int(grid.cget('height')), 2 * NamedSwatches.CELL_H)

    def test_free_field_maps_position_to_hue_and_saturation(self):
        picker = self.picker()
        field = self.open_tab(picker, 'livre')
        self.assertIsInstance(field, HueSatField)
        self.click(field, 0, 0)
        self.assertEqual(picker.colour.get(), '#ff0000')
        width, height = field.winfo_width(), field.winfo_height()
        self.click(field, width // 2, height - 1)
        hue, sat = hs_from_hex(picker.colour.get())
        self.assertAlmostEqual(hue, 0.5, delta=0.05)
        self.assertAlmostEqual(sat, MIN_SAT, delta=0.02)
        self.assertEqual(height, FIELD_H)

    def test_dragging_outside_the_field_is_clamped(self):
        picker = self.picker()
        field = self.open_tab(picker, 'livre')
        field._pick(SimpleNamespace(x=-50, y=-50))
        self.assertEqual(picker.colour.get(), '#ff0000')
        field._pick(SimpleNamespace(x=5000, y=5000))
        self.assertAlmostEqual(hs_from_hex(picker.colour.get())[1], MIN_SAT, delta=0.02)

    def test_marker_follows_the_colour_and_stays_inside_the_field(self):
        picker = self.picker()
        field = self.open_tab(picker, 'livre')
        picker.set('#ffffff')  # saturação zero: abaixo do mínimo que o campo mostra
        self.root.update()
        rings = [i for i in field.find_all() if field.type(i) == 'image'][1:]
        self.assertEqual(len(rings), 2)
        for ring in rings:
            x0, y0, x1, y1 = field.bbox(ring)
            self.assertLess(abs((y0 + y1) / 2 - (field.winfo_height() - 1)), 3)

    def test_field_shows_no_marker_for_an_unreadable_colour(self):
        current = tk.StringVar(self.root, 'sem cor')
        field = HueSatField(self.root, current, Mock())
        field.pack(fill='x')
        self.root.update()
        self.assertEqual(len(field.find_all()), 1)  # só o campo

    def test_typed_hex_is_applied_or_restored(self):
        picker = self.picker()
        picker.hex_text.set('0f0')
        picker._typed()
        self.assertEqual((picker.colour.get(), picker.hex_text.get()), ('#00ff00', '#00FF00'))
        picker.hex_text.set('xyz')
        picker._typed()
        self.assertEqual((picker.colour.get(), picker.hex_text.get()), ('#00ff00', '#00FF00'))

    def test_recent_colours_are_filtered_limited_and_clickable(self):
        recent = ['#111111', 'lixo'] + ['#%06x' % n for n in range(1, 12)]
        picker = self.picker(recent=recent)
        self.assertEqual(len(picker.recent), 8)
        self.assertNotIn('lixo', picker.recent)
        row = self.recent_row(picker)
        row.event_generate('<Motion>', x=32 + 13, y=13)
        self.click(row, 32 + 13, 13)
        self.assertEqual(picker.colour.get(), '#000001')

    def test_without_recent_colours_there_is_no_recent_row(self):
        self.assertIsNone(self.recent_row(self.picker()))

    def test_confirm_returns_the_colour_and_closes(self):
        picker = self.picker()
        picker.confirm('#ABCDEF')
        self.picked.assert_called_once_with('#abcdef')
        self.assertFalse(picker.win.winfo_exists())

    def test_cancel_and_escape_close_without_picking(self):
        for close in ('button', 'escape'):
            picker = self.picker()
            if close == 'escape':
                picker.win.focus_force()
                self.root.update()
                picker.win.event_generate('<Escape>')
            else:
                next(w for w in self.walk(picker.win)
                     if isinstance(w, interface.PillButton) and w.text == 'Cancelar').command()
            self.root.update()
            self.assertFalse(picker.win.winfo_exists(), close)
        self.picked.assert_not_called()


if __name__ == '__main__':
    unittest.main()
