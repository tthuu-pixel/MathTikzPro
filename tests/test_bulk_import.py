import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import mathtikz_pro as m

ROOT=Path(__file__).parents[1]
APP=None
WINDOWS=[]
PIC='\\begin{tikzpicture}\\draw (0,0)--(%d,1);\\end{tikzpicture}'


class BulkTexImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global APP
        APP=m.QApplication.instance() or m.QApplication([])
        cls.app=APP;cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT)
        root=self.root=Path(self.temp.name)
        values={'APP_DIR':str(root),'CFG_FILE':str(root/'config.json'),
            'PROGRESS_DIR':str(root/'progress'),'THUMB_DIR':str(root/'thumbs'),
            'LIB_FILE':str(root/'library.json'),'TZ_CFG_FILE':str(root/'tikz.json'),
            'MAU_FILE':str(root/'mau.json'),'BADFIG_FILE':str(root/'bad.json')}
        self.paths=patch.multiple(m,**values);self.paths.start();m.ensure_dirs()
        self.auto=patch.object(m.TikzManagerPanel,'auto_render_missing',lambda self:None);self.auto.start()
        self.external=patch.object(m.TikzManagerPanel,'reload_external',lambda self:None);self.external.start()
        self.window=m.MainWindow();WINDOWS.append(self.window)
        self.panel=self.window.panel_tz

    def tearDown(self):
        self.window.close();self.app.processEvents()
        self.external.stop();self.auto.stop();self.paths.stop()
        self.temp.cleanup()

    def tex(self,name,text):
        path=self.root/name;path.write_text(text,encoding='utf-8');return str(path)

    def test_read_names_by_file_and_marks_duplicates_and_empty_files(self):
        one=self.tex('ly_nuoc.tex','\\documentclass[tikz]{standalone}\n\\usetikzlibrary{calc}\n\\begin{document}\n'+PIC%1+'\n\\end{document}')
        two=self.tex('hai_hinh.tex',PIC%2+'\n'+PIC%3)
        empty=self.tex('trong.tex','Không có hình')
        again=self.tex('ban_sao.tex',PIC%1)
        items=m.read_tex_figures([one,two,empty,again],{m.code_hash(PIC%3)})
        self.assertEqual([it['name'] for it in items],['ly_nuoc','hai_hinh (1)','hai_hinh (2)','trong','ban_sao'])
        self.assertEqual([it['status'] for it in items],['Mới','Mới','Trùng','Không có hình','Trùng'])
        self.assertIn('\\usetikzlibrary{calc}',items[0]['deps'])
        self.assertEqual(items[0]['code'],PIC%1)

    def test_dialog_applies_common_fields_to_chosen_figures(self):
        items=m.read_tex_figures([self.tex('a.tex',PIC%1),self.tex('b.tex',PIC%2)])
        dialog=m.BulkTexImportDialog(items,set(),False)
        dialog.cb_lop.setCurrentText('Lớp 9');dialog.cb_loai.setCurrentText('Thực tế');dialog.ed_nhom.setText('Đồ vật')
        dialog.table.item(1,dialog.COL_SAVE).setCheckState(m.Qt.Unchecked)
        dialog.table.item(0,dialog.COL_NAME).setText('Cái ly')
        figures=dialog.figures()
        self.assertEqual(len(figures),1)
        self.assertEqual((figures[0]['name'],figures[0]['lop'],figures[0]['loai'],figures[0]['nhom']),('Cái ly','Lớp 9','Thực tế','Đồ vật'))
        self.assertIn('Thêm 1 hình',dialog.b_ok.text())

    def test_panel_adds_figures_to_local_library(self):
        paths=[self.tex('a.tex',PIC%1),self.tex('b.tex',PIC%2)]
        with patch.object(m.BulkTexImportDialog,'exec',return_value=m.QDialog.Accepted),\
             patch.object(m.TikzManagerPanel,'_render_imported') as render:
            self.panel.add_many_figures(paths)
        saved=m.load_library()
        self.assertEqual(sorted(f['name'] for f in saved),['a','b'])
        self.assertEqual(len(render.call_args.args[0]),2)
        # Nhập lại cùng file: không còn hình mới nên không mở hộp thoại.
        with patch.object(m.QMessageBox,'information') as info,patch.object(m.BulkTexImportDialog,'exec') as opened:
            self.panel.add_many_figures(paths)
        opened.assert_not_called();self.assertIn('đã có trong kho',info.call_args.args[2])

    def test_push_imported_moves_figures_into_kho(self):
        from external_library import read_folder
        kho=self.root/'kho-tikz';kho.mkdir()
        (kho/'index.json').write_text(json.dumps({'hinh':[]}),encoding='utf-8')
        self.panel.cfg['external_library_dir']=str(kho)
        with patch.object(m.BulkTexImportDialog,'exec',return_value=m.QDialog.Accepted),\
             patch.object(m.TikzManagerPanel,'_render_imported') as render:
            self.panel.add_many_figures([self.tex('xe_dap.tex',PIC%4)])
        figures,push=render.call_args.args
        self.assertTrue(push)
        self.panel._push_imported(figures)
        self.assertEqual(m.load_library(),[])
        loaded,_=read_folder(kho,m.extract_tex_deps)
        self.assertEqual([f['name'] for f in loaded],['xe_dap'])


if __name__=='__main__':
    unittest.main()
