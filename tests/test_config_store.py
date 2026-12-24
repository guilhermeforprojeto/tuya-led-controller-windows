import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config_store


class ConfigStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'config.json'

    def test_round_trip_and_missing_file(self):
        self.assertEqual(config_store.load(self.path, Mock()), {})
        config_store.save(self.path, {'nome': 'memórias'})
        self.assertEqual(config_store.load(self.path, Mock()), {'nome': 'memórias'})

    def test_a_second_damaged_file_does_not_replace_the_first_copy(self):
        for text in ('{"secret": "chave"', '{'):
            self.path.write_text(text, encoding='utf-8')
            self.assertEqual(config_store.load(self.path, Mock()), {})
        copies = sorted(f.read_text(encoding='utf-8') for f in self.path.parent.glob('config-danificada*'))
        self.assertEqual(copies, ['{', '{"secret": "chave"'])

    def test_waits_for_a_program_reading_the_file(self):
        # No Windows, um antivírus ou backup com o arquivo aberto impede a troca.
        config_store.save(self.path, {'versao': 1})
        reader = self.path.open(encoding='utf-8')
        timer = threading.Timer(0.03, reader.close)
        timer.start()
        self.addCleanup(timer.join)
        config_store.save(self.path, {'versao': 2})
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')), {'versao': 2})

    def test_gives_up_and_keeps_the_previous_file(self):
        config_store.save(self.path, {'versao': 1})
        with patch.object(Path, 'replace', side_effect=PermissionError), patch('config_store.time.sleep'):
            with self.assertRaises(PermissionError):
                config_store.save(self.path, {'versao': 2})
        self.assertEqual(config_store.load(self.path, Mock()), {'versao': 1})


if __name__ == '__main__':
    unittest.main()
