import copy
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import mathtikz_pro as m
from ui_design import PATHS, icon, clean_label
from PySide6.QtCore import QSize

ROOT=Path(__file__).parents[1]
APP = None
# Retain wrappers until QApplication destroys native widgets.
WINDOWS = []


class RedesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global APP
        APP=m.QApplication.instance() or m.QApplication([])
        cls.app=APP
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyle('Fusion');m.configure_fonts(cls.app);cls.app.setStyleSheet(m.QSS)

    @classmethod
    def tearDownClass(cls):
        global APP
        cls.app.closeAllWindows()
        cls.app.processEvents()
        import gc
        import shiboken6
        icon.cache_clear()
        shiboken6.delete(cls.app)
        WINDOWS.clear()
        cls.app = APP = None
        gc.collect()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT)
        root=Path(self.temp.name)
        values={
            'APP_DIR':str(root),'CFG_FILE':str(root/'config.json'),
            'PROGRESS_DIR':str(root/'progress'),'THUMB_DIR':str(root/'thumbs'),
            'LIB_FILE':str(root/'library.json'),'TZ_CFG_FILE':str(root/'tikz.json'),
            'MAU_FILE':str(root/'mau.json'),'BADFIG_FILE':str(root/'bad.json')}
        self.paths=patch.multiple(m,**values);self.paths.start();m.ensure_dirs()
        self.auto=patch.object(m.TikzManagerPanel,'auto_render_missing',lambda self:None)
        self.auto.start()
        self.external=patch.object(m.TikzManagerPanel,'reload_external',lambda self:None)
        self.external.start()
        self.window=m.MainWindow();self.window.show();self.app.processEvents()
        WINDOWS.append(self.window)

    def tearDown(self):
        self.window.close()
        del self.window
        import gc
        gc.collect()
        self.app.processEvents();self.auto.stop();self.external.stop();self.paths.stop();self.temp.cleanup()

    def test_navigation_is_merged_and_filter_removed(self):
        self.assertEqual(len(self.window.nav_buttons),7)
        self.assertFalse(hasattr(self.window,'panel_a2'))
        self.assertEqual(self.window.panel_mc.stack.count(),5)
        self.assertFalse(hasattr(self.window,'panel_fl'))
        self.assertEqual(self.window.nav_buttons[0].text(),'Ảnh, PDF → LaTeX')
        self.assertEqual(self.window.nav_buttons[1].text(),'Ảnh, PDF → Word')
        for index in range(7):
            self.window.navigate(index)
            self.assertTrue(self.window.nav_buttons[index].isChecked())
        self.assertEqual(self.window.pages.currentWidget(),self.window.panel_mau)

    def test_removed_settings_do_not_change_existing_values(self):
        cfg=copy.deepcopy(m.DEFAULT_CFG);cfg['temperature']=0.4;cfg['timeout']=123;cfg['retries']=2
        dialog=m.SettingsDialog(cfg,self.window)
        for field in ('sp_temp','sp_tokens','sp_timeout','sp_retry','sp_wait','sp_chunk'):
            self.assertFalse(hasattr(dialog,field))
        dialog.apply()
        reloaded=m.load_cfg()
        self.assertEqual(reloaded['temperature'],0.4)
        self.assertEqual(reloaded['timeout'],123)
        self.assertEqual(reloaded['retries'],2)

    def test_gallery_is_default_with_editor_closed_and_full_size_cards(self):
        panel=self.window.panel_tz
        panel.library=[{'id':'test','name':'Tam giác','code':r'\begin{tikzpicture}\end{tikzpicture}'}]
        panel.refresh_list();self.window.navigate(5);self.app.processEvents()
        self.assertEqual(panel.stack.currentIndex(),1)
        self.assertFalse(panel._editor_dialog.isVisible())
        rect=panel.grid.visualItemRect(panel.grid.item(0))
        self.assertGreaterEqual(rect.width(),140)
        self.assertGreaterEqual(rect.height(),240)
        self.assertIsNotNone(panel.editor)
        self.assertEqual(panel.table.columnCount(),4)

    def test_new_icon_family_renders_and_windows_icon_has_multiple_sizes(self):
        for name in PATHS:
            self.assertFalse(icon(name).pixmap(QSize(24,24)).isNull(),name)
        from PySide6.QtGui import QIcon
        sizes={(s.width(),s.height()) for s in QIcon(str(ROOT/'assets'/'app.ico')).availableSizes()}
        self.assertIn((16,16),sizes)
        self.assertIn((256,256),sizes)

    def test_editor_saves_canonical_library_object_from_qt_item_copy(self):
        panel=self.window.panel_tz
        fig={'id':'save-test','name':'Tam giác','code':'source'}
        panel.library=[fig]
        panel._load_fig(dict(fig))
        panel.editor.setPlainText('edited')
        panel.save_current_code()
        self.assertEqual(fig['code'],'edited')
        self.assertEqual(m.load_library()[0]['code'],'edited')

    def test_drive_figure_is_saved_as_local_copy_and_not_written_into_source(self):
        panel=self.window.panel_tz
        original={'id':'drive_test','name':'Xe','code':'original','_external':True}
        panel._external_loaded([original],[])
        panel._load_fig(original)
        panel.editor.setPlainText('edited copy')
        panel.save_current_code()
        self.assertEqual(original['code'],'original')
        saved=m.load_library()
        self.assertEqual(len(saved),1)
        self.assertFalse(saved[0].get('_external',False))
        self.assertEqual(saved[0]['code'],'edited copy')

    def test_saving_drive_figure_twice_keeps_a_single_card(self):
        panel=self.window.panel_tz
        original={'id':'drive_dup','name':'Xe','code':'original','_external':True}
        panel._external_loaded([original],[])
        for text in ('first edit','second edit'):
            panel._load_fig(original)
            panel.editor.setPlainText(text)
            panel.save_current_code()
        saved=m.load_library()
        self.assertEqual(len(saved),1)
        self.assertEqual(saved[0]['source_id'],'drive_dup')
        self.assertEqual(saved[0]['code'],'second edit')
        self.assertEqual(panel.grid.count(),1)
        self.assertEqual([f['id'] for f in panel.filtered()],[saved[0]['id']])

    def test_gallery_sort_modes(self):
        figs=[{'id':'a','name':'Bàn','created':'2026-01-05 10:00','chu_de':'Trụ','lop':'Lớp 9'},
              {'id':'b','name':'Áo','created':'2026-03-01T08:00:00Z','chu_de':'Cầu','lop':'Lớp 7'},
              {'id':'c','name':'Cột','created':'','chu_de':'','lop':''}]
        order=lambda mode:[f['id'] for f in m.sort_figures(figs,mode)]
        self.assertEqual(order('Mới nhất'),['b','a','c'])
        self.assertEqual(order('Cũ nhất'),['a','b','c'])
        self.assertEqual(order('Tên A → Z'),['b','a','c'])
        self.assertEqual(order('Tên Z → A'),['c','a','b'])
        self.assertEqual(order('Theo chủ đề'),['b','a','c'])
        self.assertEqual(order('Theo khối lớp'),['b','a','c'])

    def test_gallery_column_choice_sets_cards_per_row(self):
        panel=self.window.panel_tz;self.window.navigate(5);self.app.processEvents()
        grid=panel.grid;grid.resize(1400,700);self.app.processEvents()
        for columns in m.GALLERY_COLUMNS:
            panel.cb_cols.setCurrentText(f'{columns} hình');self.app.processEvents()
            self.assertEqual((grid.viewport().width()-4)//grid.gridSize().width(),columns)
        self.assertEqual(panel.cfg['gallery_columns'],8)

    def test_sync_to_kho_moves_local_figures_and_sync_from_kho_reports(self):
        import json as _json
        from external_library import read_folder
        panel=self.window.panel_tz
        kho=Path(self.temp.name)/'kho-tikz';(kho/'hinh').mkdir(parents=True)
        (kho/'hinh'/'xe.tex').write_text('\\begin{tikzpicture}\\draw (0,0)--(1,1);\\end{tikzpicture}',encoding='utf-8')
        (kho/'index.json').write_text(_json.dumps({'hinh':[{'id':'row1','ten':'Xe','ma':'hinh/xe.tex','capNhat':'a'}]}),encoding='utf-8')
        panel.cfg['external_library_dir']=str(kho)
        panel._external_loaded(*read_folder(kho,m.extract_tex_deps));drive=panel.library[0]
        panel._load_fig(drive);panel.editor.setPlainText('\\begin{tikzpicture}\\draw (0,0)--(3,3);\\end{tikzpicture}');panel.save_current_code()
        panel.add_figure=lambda:None;panel.current_fig=None
        panel.editor.setPlainText('\\begin{tikzpicture}\\draw (0,0) circle (1);\\end{tikzpicture}');panel.figure_fields['name'].setText('Bàn')
        panel.save_current_code()
        self.assertEqual(len(m.load_library()),2)
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.Yes):panel.sync_to_kho()
        self.assertEqual(m.load_library(),[])
        panel.sync_from_kho();panel._external_loaded(*read_folder(kho,m.extract_tex_deps))
        self.assertEqual(sorted(f['name'] for f in panel.filtered()),['Bàn','Xe'])
        self.assertIn('(3,3)',next(f for f in panel.library if f['name']=='Xe')['code'])
        self.assertIn('1 hình mới, 1 hình cập nhật',panel.lbl_status.text())

    def test_sync_to_kho_warns_when_kho_changed_after_local_edit(self):
        panel=self.window.panel_tz
        drive={'id':'drive_x','name':'Xe','code':'old','created':'v1','_external':True,'_row_id':'row1'}
        panel._external_loaded([drive],[]);panel._load_fig(drive);panel.editor.setPlainText('mine');panel.save_current_code()
        panel._external_loaded([dict(drive,created='v2')],[])
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.No) as ask:panel.sync_to_kho()
        self.assertIn('ghi đè',ask.call_args.args[2])
        self.assertEqual(len(m.load_library()),1)

    def test_editor_saves_all_metadata_fields(self):
        panel=self.window.panel_tz
        fig={'id':'meta','name':'Hình','code':'source'};panel.library=[fig];panel._load_fig(fig)
        for key,value in {'name':'Ống cống','chu_de':'Hình trụ','tu_khoa':'ống, cống','mo_ta':'Ống bê tông','nhom':'Công trình'}.items():
            panel.figure_fields[key].setText(value)
        panel.save_current_code()
        saved=m.load_library()[0]
        self.assertEqual(saved['name'],'Ống cống');self.assertEqual(saved['nhom'],'Công trình')
        self.assertEqual(saved['tu_khoa'],'ống, cống');self.assertEqual(saved['tenbai'],'Hình trụ')

    def test_card_delete_preserves_drive_figure_in_gallery(self):
        panel=self.window.panel_tz
        fig={'id':'drive_hide','name':'Xe','code':'source','_external':True}
        panel.library=[fig]
        with patch.object(m.QMessageBox,'information'):panel.delete_card(fig)
        self.assertEqual(panel.filtered(),[fig])
        self.assertEqual(panel.library,[fig])
        self.assertNotIn('hidden_external_ids',panel.cfg)

    def test_card_delete_removes_local_figure(self):
        panel=self.window.panel_tz
        fig={'id':'delete','name':'Xe','code':'source'};panel.library=[fig]
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.Yes),patch.object(m.QMessageBox,'information'):panel.delete_card(fig)
        self.assertEqual(panel.library,[]);self.assertEqual(m.load_library(),[])

    def test_bulk_delete_mixed_selection_only_removes_local_figures(self):
        panel=self.window.panel_tz
        drive={'id':'drive','name':'Drive','code':'source','_external':True}
        local={'id':'local','name':'Local','code':'local code'}
        panel.library=[drive,local];panel.refresh_list();panel.grid.selectAll()
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.Yes),patch.object(m.QMessageBox,'information') as report:
            panel.delete_figure()
        self.assertEqual(panel.library,[drive]);self.assertEqual(m.load_library(),[])
        self.assertIn('Giữ nguyên 1 hình Drive',report.call_args.args[2])

    def test_bulk_delete_does_not_use_previous_figure_without_selection(self):
        panel=self.window.panel_tz
        local={'id':'local','name':'Local','code':'code'}
        panel.library=[local];panel.current_fig=local
        with patch.object(m.QMessageBox,'information'),patch.object(m.QMessageBox,'question') as confirm:
            panel.delete_figure()
        confirm.assert_not_called();self.assertEqual(panel.library,[local])

    def test_bulk_delete_cancel_keeps_all_figures(self):
        panel=self.window.panel_tz
        local={'id':'local','name':'Local','code':'code'};panel.library=[local]
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.No):panel._delete_figures([local])
        self.assertEqual(panel.library,[local])

    def test_bulk_delete_failed_save_keeps_in_memory_library(self):
        panel=self.window.panel_tz
        local={'id':'local','name':'Local','code':'code'};panel.library=[local]
        with patch.object(m.QMessageBox,'question',return_value=m.QMessageBox.Yes),patch.object(m,'save_library',side_effect=OSError('locked')),patch.object(m.QMessageBox,'warning'):
            panel._delete_figures([local])
        self.assertEqual(panel.library,[local])

    def test_latex_mode_uses_skill_without_old_conflicts(self):
        prompt=m.build_system_prompt(m.DEFAULT_CFG,'pdf2latex')
        self.assertIn('CHẾ ĐỘ: CHUẨN HÓA',prompt)
        self.assertIn(r'\ind{PHẦN I.}',prompt)
        self.assertIn('Không tự thêm',prompt)
        self.assertIn('tkz-euclide',prompt)
        self.assertNotIn(r'\usepackage{tkz-euclide}',m.DEFAULT_FULL_PREAMBLE)
        self.assertNotIn(r'\usepackage{pgfplots}',m.DEFAULT_FULL_PREAMBLE)

    def test_word_rule_snapshot_unchanged(self):
        expected=(ROOT/'rules'/'word-rules.sha256').read_text().strip()
        self.assertEqual(hashlib.sha256(m.WORD_RULES.encode()).hexdigest(),expected)
        self.assertIn(m.WORD_RULES,m.build_system_prompt(m.DEFAULT_CFG,'img2word'))

    def test_mixed_image_and_pdf_queue_preserves_order(self):
        source=Path(self.temp.name)/'source.pdf'
        writer=m.PdfWriter();writer.add_blank_page(width=100,height=100);writer.add_blank_page(width=200,height=200)
        with source.open('wb') as stream:writer.write(stream)
        cfg=copy.deepcopy(m.DEFAULT_CFG);cfg['wait_between_pages']=0
        items=[{'b64':'image-a','mime':'image/png','name':'A'},
               {'kind':'pdf','path':str(source),'name':'document.pdf'},
               {'b64':'image-b','mime':'image/png','name':'B'}]
        worker=m.MediaWorker(cfg,items,'tex',m.media_progress_key(items,cfg,'tex'),False)
        seen=[];done=[];errors=[]
        worker.finished_ok.connect(done.append);worker.failed.connect(errors.append)
        def generate(cfg,prompt,parts,**kwargs):
            seen.append(parts[0]['kind'])
            return 'part-'+str(len(seen))
        with patch.object(m,'ai_generate',side_effect=generate):worker.run()
        self.assertEqual(errors,[])
        self.assertEqual(seen,['image','pdf','pdf','image'])
        self.assertEqual(done,['part-1\npart-2\npart-3\npart-4'])

    def test_media_formats_have_separate_progress_keys(self):
        items=[{'b64':'data','mime':'image/png'}]
        self.assertNotEqual(m.media_progress_key(items,m.DEFAULT_CFG,'tex'),m.media_progress_key(items,m.DEFAULT_CFG,'docx'))

    def test_code_templates_keep_save_and_reload_behavior(self):
        panel=self.window.panel_mau
        panel.cb_lop.setCurrentIndex(panel.cb_lop.findData(9))
        panel.cb_chuong.setCurrentText('Chương kiểm thử')
        panel.ed_kw.setText('tam giác')
        panel.ed_code.setPlainText(r'\loigiai{Lời giải nguồn.}')
        panel._save()
        saved=m.mau_load()
        self.assertEqual(len(saved),1)
        self.assertEqual(saved[0]['lop'],9)
        self.assertEqual(saved[0]['code'],r'\loigiai{Lời giải nguồn.}')


if __name__=='__main__':unittest.main()
