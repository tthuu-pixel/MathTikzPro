import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import mathtikz_pro as m
from app_core import structured_chunks, fingerprint, protect_keys


ROOT = Path(__file__).parents[1]


class FullReviewTests(unittest.TestCase):
    def config(self, provider='openai'):
        cfg = copy.deepcopy(m.DEFAULT_CFG)
        cfg['provider'] = provider
        cfg['providers'][provider]['api_keys'] = ['test-secret-key']
        cfg['providers'][provider]['model'] = 'test-model'
        cfg['wait_between_pages'] = 0
        return cfg

    def test_chunks_keep_questions_and_roundtrip(self):
        text = ''.join('\\begin{ex}\nQuestion %d\n\\loigiai{\nA\nB\n}\n\\end{ex}\n' % i for i in range(6))
        chunks = structured_chunks(text, 70)
        self.assertEqual(''.join(chunks), text)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertEqual(chunk.count(r'\begin{ex}'), chunk.count(r'\end{ex}'))

    def test_chunks_preserve_display_math_and_groups(self):
        text = 'head\n\\[\nx=1\n+2\n\\]\n\\loigiai{\nA\nB\n}\nend\n'
        chunks = structured_chunks(text, 10)
        self.assertEqual(''.join(chunks), text)
        self.assertTrue(any('\\[\nx=1\n+2\n\\]' in c for c in chunks))
        self.assertTrue(any('\\loigiai{\nA\nB\n}' in c for c in chunks))

    def test_commented_or_verbatim_questions_not_loaded(self):
        text = '% \\begin{ex}fake\\end{ex}\n\\begin{verbatim}\n\\begin{ex}fake\\end{ex}\n\\end{verbatim}\n\\begin{ex}real\n% \\end{ex}\nstill real\\end{ex}'
        qs = m.split_tex_questions(text)
        self.assertEqual(len(qs), 1)
        self.assertIn('still real', qs[0]['raw'])

    def test_tikz_comments_and_incomplete_block(self):
        text = '% \\begin{tikzpicture}fake\\end{tikzpicture}\n\\begin{tikzpicture}real\\end{tikzpicture}\n\\begin{tikzpicture}incomplete'
        blocks = m.extract_tikz_blocks(text)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][2], r'\begin{tikzpicture}real\end{tikzpicture}')

    def test_image_cache_depends_on_content_and_order(self):
        cfg = self.config()
        a = [{'b64': 'a'}, {'b64': 'b'}]
        first = m.ImageWorker(cfg, a, 'img2latex', key='same').key
        second = m.ImageWorker(cfg, list(reversed(a)), 'img2latex', key='same').key
        third = m.ImageWorker(cfg, [{'b64': 'c'}, {'b64': 'd'}], 'img2latex', key='same').key
        self.assertEqual(len({first, second, third}), 3)

    def test_cache_changes_with_rules_but_not_key_rotation(self):
        cfg = self.config()
        a = fingerprint('task', cfg, 'text')
        cfg['providers']['openai']['api_keys'] = ['another-key']
        self.assertEqual(a, fingerprint('task', cfg, 'text'))
        cfg['custom_rules'] = [{'text': 'different'}]
        self.assertNotEqual(a, fingerprint('task', cfg, 'text'))

    def test_same_size_file_change_invalidates_cache(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder) / 'x.tex'
            path.write_text('aaa')
            stamp = path.stat().st_mtime
            a = m.file_task_key(path, 'task', self.config())
            path.write_text('bbb')
            os.utime(path, (stamp, stamp))
            self.assertNotEqual(a, m.file_task_key(path, 'task', self.config()))

    def test_filter_false_string_is_false(self):
        result = m.parse_filter_json('[{"id":1,"match":"false"}]', {1})
        self.assertFalse(result[1]['match'])

    def test_filter_invalid_missing_duplicate_results_raise(self):
        for value in ('not json', '[]', '[{"id":1},{"id":1}]', '[{"id":1,"match":42}]'):
            with self.subTest(value=value), self.assertRaises(m.ApiError):
                m.parse_filter_json(value, {1})

    def test_filter_does_not_mutate_loaded_questions(self):
        original = [{'idx': 1, 'qtype': 'mc', 'body': 'A', 'match': True}]
        worker = m.FilterWorker(self.config(), original, {'mode': 'req', 'requirement': 'B'})
        done = []
        worker.finished_ok.connect(done.append)
        with patch.object(m, 'ai_generate', return_value='[{"id":1,"match":false}]'):
            worker.run()
        self.assertEqual(done, [[]])
        self.assertTrue(original[0]['match'])

    def test_truncated_api_responses_are_rejected(self):
        cases = [('openai', {'choices':[{'finish_reason':'length','message':{'content':'partial'}}]}, m._call_openai),
                 ('anthropic', {'stop_reason':'max_tokens','content':[{'type':'text','text':'partial'}]}, m._call_anthropic),
                 ('gemini', {'candidates':[{'finishReason':'MAX_TOKENS','content':{'parts':[{'text':'partial'}]}}]}, m._call_gemini)]
        for pid, payload, call in cases:
            cfg = self.config(pid)
            _, pcfg = m.active_provider(cfg)
            pcfg['api_key'] = 'test'
            with self.subTest(pid=pid), patch.object(m.requests, 'post', return_value=Mock(status_code=200, json=lambda:payload)):
                with self.assertRaises(m.ApiError):
                    call(pcfg, cfg, 'system', [{'kind':'text','text':'input'}], 10)

    def test_anthropic_omits_deprecated_temperature(self):
        cfg = self.config('anthropic')
        cfg['providers']['anthropic']['model'] = 'claude-sonnet-5-5'
        response = Mock(status_code=200, json=lambda: {
            'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'OK'}],
        })
        with patch.object(m.requests, 'post', return_value=response) as post:
            result = m.ai_generate(cfg, 'system', [{'kind': 'text', 'text': 'input'}])
        self.assertEqual(result, 'OK')
        self.assertNotIn('temperature', post.call_args.kwargs['json'])

    def test_openai_output_budget_is_sent(self):
        cfg = self.config()
        cfg['max_output_tokens'] = 1234
        _, pcfg = m.active_provider(cfg)
        pcfg['api_key'] = 'test'
        response = Mock(status_code=200, json=lambda:{'choices':[{'finish_reason':'stop','message':{'content':'OK'}}]})
        with patch.object(m.requests, 'post', return_value=response) as call:
            self.assertEqual(m._call_openai(pcfg, cfg, '', [], 10), 'OK')
        self.assertEqual(call.call_args.kwargs['json']['max_completion_tokens'], 1234)

    def test_gemini_thoughts_are_not_output(self):
        cfg = self.config('gemini')
        _, pcfg = m.active_provider(cfg)
        pcfg['api_key'] = 'test'
        payload = {'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'private reasoning','thought':True},{'text':'answer'}]}}]}
        with patch.object(m.requests, 'post', return_value=Mock(status_code=200,json=lambda:payload)):
            self.assertEqual(m._call_gemini(pcfg,cfg,'',[],10), 'answer')

    def test_numbered_pdf_pages_are_sorted_numerically(self):
        with patch.object(m, 'find_exe', return_value='pdftoppm'), patch.object(m, 'run_cmd'), patch.object(m, 'glob_png', return_value=['p-1.png','p-10.png','p-2.png']):
            self.assertEqual(m.pdf_pages_to_png('x.pdf','folder',100), ['p-1.png','p-2.png','p-10.png'])

    def test_render_failure_removes_temp_folder(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch.object(m, 'APP_DIR', folder), patch.object(m, 'find_exe', return_value=None):
            png, err = m.compile_tikz(r'\draw (0,0)--(1,1);', {'latex_cmd':'missing-latex-tool'})
            self.assertFalse(png)
            self.assertTrue(err)
            self.assertEqual(list((Path(folder)/'render-temp').iterdir()), [])

    def test_batch_uses_figure_dependencies_and_cleans_output(self):
        figures = [{'id':'a', 'code':'one', 'deps':r'\colorlet{a}{red}'}, {'id':'b','code':'two'}]
        calls = []
        def compile(codes, cfg, dpi):
            calls.append((codes, cfg.get('_deps')))
            return ['some.png'], ''
        with patch.object(m, 'compile_tikz_batch', side_effect=compile), patch.object(m, 'cleanup_render_output') as cleanup:
            ok, bad = m.render_figures_batched(figures, {}, lambda *_:None)
        self.assertEqual(ok, 2)
        self.assertEqual(bad, [])
        self.assertEqual(calls[0][1], figures[0]['deps'])
        self.assertEqual(cleanup.call_count, 2)

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
    def test_key_encryption_roundtrip(self):
        encrypted = protect_keys(['test-secret-key'])
        self.assertNotIn('test-secret-key', encrypted)
        self.assertEqual(protect_keys(encrypted, decrypt=True), ['test-secret-key'])

    def test_corrupt_library_is_not_silently_replaced(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder)/'library.json'
            path.write_text('broken')
            with patch.object(m,'LIB_FILE',str(path)), self.assertRaises(ValueError):
                m.load_library()
            self.assertEqual(path.read_text(),'broken')

    def test_lazy_pdf_pages_can_be_read_and_closed(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder)/'test.pdf'
            writer=m.PdfWriter()
            writer.add_blank_page(width=100,height=100)
            writer.add_blank_page(width=200,height=200)
            with path.open('wb') as stream:
                writer.write(stream)
            pages=m.split_pdf_pages(str(path))
            try:
                self.assertEqual(len(pages),2)
                self.assertEqual(len(m.PdfReader(io.BytesIO(pages[1])).pages),1)
            finally:
                pages.close()
            self.assertTrue(pages.stream.closed)

    def test_missing_workbook_still_allows_keywords(self):
        q={'raw':'tree', 'body':'tree', 'source':'unknown', 'preview':'tree'}
        result=m.filter_offline([q],m.BoLoc(),kw_extra='tree')
        self.assertEqual(len(result),1)
        self.assertEqual(m.filter_offline([q],m.BoLoc(),lops=[9]),[])

    def test_config_key_storage_is_encrypted_and_legacy_loads(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch.object(m,'APP_DIR',folder), patch.object(m,'PROGRESS_DIR',str(Path(folder)/'progress')), patch.object(m,'THUMB_DIR',str(Path(folder)/'thumbs')), patch.object(m,'CFG_FILE',str(Path(folder)/'config.json')):
            cfg=self.config()
            m.atomic_save_json(m.CFG_FILE,cfg)
            self.assertEqual(m.provider_keys(m.load_cfg()),['test-secret-key'])
            m.save_cfg(cfg)
            self.assertNotIn('test-secret-key',Path(m.CFG_FILE).read_text())
            self.assertEqual(m.provider_keys(m.load_cfg()),['test-secret-key'])

    def test_invalid_provider_config_is_preserved(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch.object(m,'ensure_dirs'), patch.object(m,'CFG_FILE',str(Path(folder)/'config.json')):
            Path(m.CFG_FILE).write_text('{"providers":null}')
            with self.assertRaises(ValueError):
                m.load_cfg()
            self.assertEqual(Path(m.CFG_FILE).read_text(),'{"providers":null}')

    def test_export_failure_preserves_previous_document(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            path=Path(folder)/'old.docx'
            path.write_bytes(b'old')
            with patch.object(m.os,'replace',side_effect=PermissionError), self.assertRaises(PermissionError):
                m.export_docx('new',str(path))
            self.assertEqual(path.read_bytes(),b'old')
            self.assertEqual(list(Path(folder).iterdir()),[path])

    def test_omml_superscript_keeps_compound_base(self):
        element=m.ET.fromstring('<m:sSup xmlns:m="'+m.M_NS+'"><m:e><m:r><m:t>a+b</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup>')
        self.assertEqual(m.omml_to_latex(element),'{a+b}^{2}')

    def test_word_timeout_terminates_only_helper_and_owned_word(self):
        import word_bridge
        with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch.object(m,'APP_DIR',folder), patch.object(m,'ensure_dirs'):
            source=Path(folder)/'original.docx'
            source.write_bytes(b'untouched')
            process=Mock()
            process.poll.return_value=None
            process.communicate.return_value=(b'',None)
            with patch.object(m.subprocess,'Popen',return_value=process), patch.object(m.time,'monotonic',side_effect=[0,2]), patch.object(word_bridge,'terminate_owned_word') as terminate:
                with self.assertRaises(m.WordToPdfError):
                    m.convert_docx_to_pdf(str(source),{'word_pdf_timeout':1})
            process.kill.assert_called_once()
            terminate.assert_called_once()
            self.assertEqual(source.read_bytes(),b'untouched')
            self.assertEqual(list((Path(folder)/'work-temp').iterdir()),[])

    def test_word_bridge_refuses_to_modify_an_existing_process(self):
        import word_bridge, win32com.client, win32process, pythoncom
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            job=Path(folder)/'job.json'
            job.write_text(json.dumps({'source':'unused','destination':'unused','pid_file':str(Path(folder)/'word.pid')}))
            word=Mock(Hwnd=123)
            with patch.object(win32com.client,'DispatchEx',return_value=word), patch.object(win32process,'EnumProcesses',return_value=[111]), patch.object(win32process,'GetWindowThreadProcessId',return_value=(1,111)):
                with self.assertRaises(RuntimeError):
                    word_bridge.export_job(str(job))
            word.Quit.assert_not_called()
            word.Documents.Open.assert_not_called()

    def test_external_latex_launch_error_is_reported_and_cleaned(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch.object(m,'APP_DIR',folder), patch.object(m,'find_exe',return_value='pdflatex'), patch.object(m,'run_cmd',side_effect=OSError('system error')):
            png,err=m.compile_tikz(r'\draw (0,0)--(1,1);',{})
            self.assertFalse(png)
            self.assertIn('system error',err)
            self.assertEqual(list((Path(folder)/'render-temp').iterdir()),[])

    def test_api_model_list_uses_selected_service(self):
        provider={'base_url':'https://api.openai.com/v1','api_keys':['test']}
        response=Mock(status_code=200,json=lambda:{'data':[{'id':'model-a'},{'id':'model-b'}]})
        with patch.object(m.requests,'get',return_value=response) as get:
            self.assertEqual(m.available_models('openai',provider),['model-a','model-b'])
        self.assertEqual(get.call_args.args[0],'https://api.openai.com/v1/models')

    def test_unencrypted_remote_api_address_is_rejected(self):
        with self.assertRaises(m.ApiError):
            m.validate_api_base('http://remote.example.com')
        m.validate_api_base('http://127.0.0.1:1234/v1')

    def test_bool_or_fractional_filter_ids_are_rejected(self):
        for raw in ('true','1.5'):
            with self.assertRaises(m.ApiError):
                m.parse_filter_json('[{"id":'+raw+',"match":true}]',{1})


if __name__ == '__main__':
    unittest.main()
