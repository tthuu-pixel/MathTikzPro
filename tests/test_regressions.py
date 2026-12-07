import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
spec = importlib.util.spec_from_file_location('app', Path(__file__).parents[1] / 'mathtikz_pro.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class RegressionTests(unittest.TestCase):
    def test_failed_save_preserves_existing_json(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parents[1]) as folder:
            target = Path(folder) / 'config.json'
            app.atomic_save_json(str(target), {'value': 'cũ'})
            with self.assertRaises(TypeError):
                app.atomic_save_json(str(target), {'bad': object()})
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'value': 'cũ'})
            self.assertEqual(list(Path(folder).iterdir()), [target])

    def test_replace_failure_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parents[1]) as folder:
            target = Path(folder) / 'config.json'
            app.atomic_save_json(str(target), {'old': 1})
            with patch.object(app.os, 'replace', side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    app.atomic_save_json(str(target), {'new': 2})
            self.assertEqual(json.loads(target.read_text()), {'old': 1})
            self.assertEqual(list(Path(folder).iterdir()), [target])

    def test_loss_of_question_does_not_reach_next_step(self):
        original = r'\begin{ex}A\loigiai{X}\end{ex}'
        worker = app.LatexBeautifyWorker(original, ['chuan_hoa', 'loigiai'], {})
        failures, partials, done = [], [], []
        worker.failed.connect(failures.append)
        worker.partial.connect(partials.append)
        worker.done.connect(done.append)
        with patch.object(worker, '_ai_with_heartbeat', return_value=('missing content', '')) as api:
            worker.run()
        self.assertEqual(api.call_count, 1)
        self.assertTrue(failures)
        self.assertEqual(partials, [])
        self.assertEqual(done, [])

    def test_solution_step_must_keep_existing_solutions(self):
        original = r'\begin{ex}A\loigiai{X}\end{ex}'
        worker = app.LatexBeautifyWorker(original, ['loigiai'], {})
        failures = []
        worker.failed.connect(failures.append)
        with patch.object(worker, '_ai_with_heartbeat', return_value=(r'\begin{ex}A\end{ex}', '')):
            worker.run()
        self.assertTrue(failures)

    def test_valid_output_is_published(self):
        original = r'\begin{ex}A\loigiai{X}\end{ex}'
        worker = app.LatexBeautifyWorker(original, ['chuan_hoa'], {})
        done = []
        worker.done.connect(done.append)
        with patch.object(worker, '_ai_with_heartbeat', return_value=(original, '')):
            worker.run()
        self.assertEqual(done, [original])


if __name__ == '__main__':
    unittest.main()


class StalePillowFolderTests(unittest.TestCase):
    def test_startup_survives_stale_pil_namespace_from_older_install(self):
        # An old install left _internal/PIL without __init__.py: it imports as a module with no __version__.
        import subprocess, sys
        root=Path(__file__).resolve().parents[1]
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',PYTHONPATH=str(root))
        code='import sys,types;sys.modules["PIL"]=types.ModuleType("PIL");import mathtikz_pro as m;print(m.PdfReader is not None)'
        result=subprocess.run([sys.executable,'-c',code],env=env,capture_output=True,text=True,timeout=120)
        self.assertEqual(result.returncode,0,result.stderr[-800:])
        self.assertEqual(result.stdout.strip().splitlines()[-1],'True')
