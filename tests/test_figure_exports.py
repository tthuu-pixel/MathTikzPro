import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from figure_io import archive_bytes,atomic_bytes


class FigureExportTests(unittest.TestCase):
    def test_zip_contains_code_macros_metadata_and_image_without_machine_data(self):
        fig={'name':'Ống cống','code':'tikz code','deps':'macro','tu_khoa':'ống',
             '_external':True,'source':'private/path','api_key':'secret'}
        with zipfile.ZipFile(io.BytesIO(archive_bytes(fig,b'png'))) as archive:
            self.assertEqual(set(archive.namelist()),{'figure.tex','macro.tex','metadata.json','preview.png'})
            self.assertEqual(archive.read('figure.tex'),b'tikz code')
            metadata=json.loads(archive.read('metadata.json'))
            self.assertEqual(metadata['name'],'Ống cống')
            self.assertNotIn('source',metadata);self.assertNotIn('api_key',metadata)

    def test_failed_export_keeps_existing_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parents[1]) as folder:
            path=Path(folder)/'figure.tex';path.write_bytes(b'original')
            with patch('figure_io.os.replace',side_effect=OSError('locked')):
                with self.assertRaises(OSError):atomic_bytes(path,b'new')
            self.assertEqual(path.read_bytes(),b'original')
            self.assertEqual([p.name for p in Path(folder).iterdir()],['figure.tex'])


if __name__=='__main__':unittest.main()
