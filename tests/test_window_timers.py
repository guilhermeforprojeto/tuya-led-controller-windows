"""Janela fechada não pode deixar temporizadores para trás: o Tk reaproveita os nomes
e o temporizador órfão acaba chamando a função de outra janela."""
import sys
import tkinter as tk
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interface


class TimerTests(unittest.TestCase):
    def setUp(self):
        images = patch.object(interface, '_AA_CACHE', OrderedDict())
        images.start()
        self.addCleanup(images.stop)
        self.root = tk.Tk()
        self.root.geometry('+6000+6000')
        self.addCleanup(self.root.destroy)

    def timers(self):
        return self.root.tk.splitlist(self.root.tk.call('after', 'info'))

    def test_later_runs_once_and_dies_with_the_window(self):
        window, calls = tk.Toplevel(self.root), []
        interface.later(window, 1, lambda: calls.append(1))
        self.root.after(30, window.quit)
        self.root.mainloop()
        self.assertEqual(calls, [1])
        interface.later(window, 1000, lambda: calls.append(2))
        window.destroy()
        self.assertEqual(self.timers(), ())

    def test_scrolling_text_closed_before_drawing(self):
        text = tk.StringVar(self.root, 'um')
        frame = interface.scrolling_text(self.root, text)
        text.set('dois')
        frame.destroy()
        self.assertEqual(self.timers(), ())
        text.set('três')  # quem ficou não é mais avisado
        self.assertEqual(self.timers(), ())


if __name__ == '__main__':
    unittest.main()
