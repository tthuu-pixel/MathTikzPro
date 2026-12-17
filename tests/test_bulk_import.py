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


class PanelCase(unittest.TestCase):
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


class BulkTexImportTests(PanelCase):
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


class KhoMaintenanceTests(PanelCase):
    def make_kho(self):
        kho=self.root/'kho-tikz';kho.mkdir()
        (kho/'index.json').write_text(json.dumps({'hinh':[]}),encoding='utf-8')
        self.panel.cfg['external_library_dir']=str(kho)
        return kho

    def push(self,paths):
        with patch.object(m.BulkTexImportDialog,'exec',return_value=m.QDialog.Accepted),\
             patch.object(m.TikzManagerPanel,'_render_imported') as render:
            self.panel.add_many_figures(paths)
        self.panel._push_imported(render.call_args.args[0])
        from external_library import read_folder
        self.panel._external_loaded(*read_folder(self.panel._kho_folder(),m.extract_tex_deps))

    def rows(self,kho):
        return json.loads((kho/'index.json').read_text(encoding='utf-8'))['hinh']

    def test_reimport_same_name_replaces_kho_row_instead_of_adding_copy(self):
        kho=self.make_kho()
        self.push([self.tex('ban_co.tex','\\definecolor{nau}{RGB}{1,2,3}\n'+PIC%1)])
        first=self.rows(kho)[0]
        newer=self.root/'v2';newer.mkdir()
        path=str(newer/'ban_co.tex');Path(path).write_text(PIC%9,encoding='utf-8')
        items=m.read_tex_figures([path],m.figure_hashes(self.panel.library),self.panel._figures_by_name())
        self.assertEqual(items[0]['status'],'Thay bản cũ')
        self.push([path])
        rows=self.rows(kho)
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['id'],rows[0]['ma'],rows[0]['tenPic']),(first['id'],first['ma'],first['tenPic']))
        self.assertIn('(9,1)',(kho/rows[0]['ma']).read_text(encoding='utf-8'))
        self.assertEqual(len(list((kho/'pic').glob('*.tex'))),1)

    def test_same_code_already_in_kho_with_dependencies_is_duplicate(self):
        self.make_kho()
        text='\\definecolor{nau}{RGB}{1,2,3}\n'+PIC%2
        self.push([self.tex('xe.tex',text)])
        items=m.read_tex_figures([self.tex('xe_khac.tex',text)],m.figure_hashes(self.panel.library))
        self.assertEqual(items[0]['status'],'Trùng')

    def test_clean_kho_drops_rows_whose_code_file_was_deleted(self):
        from external_library import broken_rows
        kho=self.make_kho()
        self.push([self.tex('mot.tex',PIC%1),self.tex('hai.tex',PIC%2)])
        rows=self.rows(kho);gone=next(r for r in rows if r['ten']=='mot');kept=next(r for r in rows if r['ten']=='hai')
        (kho/gone['ma']).unlink()
        self.assertEqual([r['ten'] for r in broken_rows(kho)],['mot'])
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.Yes):self.panel.clean_kho()
        self.assertEqual([r['ten'] for r in self.rows(kho)],['hai'])
        self.assertFalse((kho/gone['pic']).exists())
        self.assertTrue((kho/kept['pic']).exists())
        # Lần nhập sau dùng lại tên pic đã trống, không sinh hậu tố 2, 3.
        self.push([self.tex('mot.tex',PIC%5)])
        self.assertIn('mot',{r['tenPic'] for r in self.rows(kho)})

    def test_clean_kho_refuses_when_every_file_is_missing(self):
        from external_library import prune_broken
        kho=self.make_kho()
        self.push([self.tex('mot.tex',PIC%1)])
        for f in (kho/'hinh').rglob('*.tex'):f.unlink()
        with self.assertRaises(ValueError):prune_broken(kho)
        self.assertEqual(len(self.rows(kho)),1)


if __name__=='__main__':
    unittest.main()
