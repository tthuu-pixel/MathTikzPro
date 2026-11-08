"""Native A2Tex-Pro work area; shared API, local TeX, non-destructive exports."""
from datetime import datetime
import base64
import json
from pathlib import Path
import re
from PySide6.QtCore import Qt, QTimer, Signal, QEvent, QSize
from PySide6.QtGui import QFont, QKeySequence, QShortcut, QTextCursor, QPixmap, QImage, QIcon
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QTabWidget,
    QPlainTextEdit,QLineEdit,QComboBox,QSpinBox,QSlider,QCheckBox,QSplitter,QScrollArea,
    QListWidget,QListWidgetItem,QAbstractItemView,QFileDialog,QMessageBox,QDialog,
    QDialogButtonBox,QFormLayout,QGroupBox,QInputDialog,QApplication,QToolButton)
from ui_layout import button
from figure_io import atomic_bytes
from ui_design import DesignOption, raster_svg
import a2tex_core as core
import a2tex_tikz as tk
from a2tex_project import FIELDS,exam_document,preview_source,validate_project

A_LABELS=['Văn bản → Auto','Văn bản → TN','Văn bản → Đ/S','Văn bản → TLN','Văn bản → tự luận','Văn bản → bt','Văn bản → vd','Đổi → TN','Đổi → Đ/S','Đổi → TLN','Đổi → bt','Đổi → vd','Dấu ngoặc kép','Đổi môi trường']
B_LABELS=['Chuẩn hóa tổng hợp','Chèn công thức','Gọn khoảng trắng','Tách tên điểm','Nhân dạng chấm','Nhân dạng ×','Số thập phân','Dấu câu công thức','Dấu cuối câu','Ký hiệu độ','$$ → \\[ \\]','Ngoặc tự giãn','Phân nhóm nghìn','Hệ điều kiện','Tuyển điều kiện']
C_LABELS=['Danh sách Auto','Dấu đầu dòng','Đánh số','listEX','Đổi → itemize','Đổi → enumerate','Đổi → listEX','Đổi → itemchoice','Thêm immini','Bỏ immini']
D_LABELS=['Đổi $$ ↔ \\[ \\]','Đưa về $ $','Đưa về $$ $$','Chuỗi = → eqnarray','Chuỗi = → aligned','eqnarray → một dòng','aligned → một dòng','eqnarray → aligned','aligned → eqnarray']


def tool_svg(index):
    drawings=[
        '<path d="M3 19V4M3 19h18M6 16Q12 3 19 8"/>',
        '<path d="M3 19h18M5 21V3M5 15L16 6"/><circle cx="16" cy="6" r="2"/>',
        '<path d="M3 16L21 6"/><circle cx="12" cy="11" r="2"/>',
        '<path d="M3 19L21 5"/><circle cx="12" cy="12" r="2"/><circle cx="3" cy="19" r="1.5"/><circle cx="21" cy="5" r="1.5"/>',
        '<path stroke-dasharray="2 2" d="M12 2V22"/><path d="M4 16L20 16M4 16L7 6M20 16L17 6"/>',
        '<path d="M3 21L9 6L21 3M6 14L14 12L16 6"/>',
        '<path d="M6 17L12 12L19 13M18 6A9 9 0 0 0 4 9M4 5V9H8"/>',
        '<path d="M2 20H22M9 5V20M9 17H12V20"/><circle cx="9" cy="5" r="2"/>',
        '<path d="M3 20L10 3L21 20ZM10 3L12 20M3 20L16 11M21 20L7 11"/><circle cx="11" cy="14" r="2"/>',
        '<path d="M3 20L9 3L21 20ZM9 3V20M3 20L14 10M21 20L6 11"/>'
    ]
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="#ffffff" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'+drawings[index%10]+'</g></svg>'


def combo(values):
    widget=QComboBox();widget.addItems([str(v) for v in values]);return widget


def row(layout,*widgets):
    line=QHBoxLayout()
    for widget in widgets:line.addWidget(widget)
    layout.addLayout(line);return line


class FileQueue(QListWidget):
    """File names are labels; original contents and paths live in item data."""
    changed=Signal()
    def __init__(self,text_only=True):
        super().__init__();self.text_only=text_only
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction);self.setAcceptDrops(True)
        self.model().rowsMoved.connect(lambda *args:self.changed.emit())
        self.setToolTip('Kéo để đổi thứ tự; Delete để bỏ khỏi danh sách. File gốc được giữ nguyên.')
        QShortcut(QKeySequence.Delete,self,activated=self.remove_selected).setContext(Qt.WidgetShortcut)
    def remove_selected(self):
        for item in self.selectedItems():self.takeItem(self.row(item))
        self.changed.emit()
    def add_paths(self,paths):
        failures=[]
        for path in paths:
            try:
                p=Path(path)
                if not p.is_file():continue
                if p.stat().st_size>30_000_000:raise ValueError('Tệp lớn hơn 30 MB')
                text=p.read_text(encoding='utf-8-sig') if self.text_only else ''
                self.add_record({'name':p.name,'path':str(p),'text':text})
            except (OSError,UnicodeError,ValueError) as exc:failures.append(Path(path).name+': '+str(exc))
        self.changed.emit()
        if failures:QMessageBox.warning(self,'Không đọc được tệp','\n'.join(failures))
    def add_record(self,record):
        item=QListWidgetItem(record['name']);item.setData(Qt.UserRole,dict(record));item.setToolTip(record.get('path',''));self.addItem(item)
    def records(self):return [self.item(i).data(Qt.UserRole) for i in range(self.count())]
    def files(self):return [(r['name'],r.get('text','')) for r in self.records()]
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
        else:super().dragEnterEvent(event)
    def dragMoveEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
        else:super().dragMoveEvent(event)
    def dropEvent(self,event):
        if event.mimeData().hasUrls():
            self.add_paths([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]);event.acceptProposedAction()
        else:super().dropEvent(event)


class ZoomPreview(QScrollArea):
    def __init__(self):
        super().__init__();self.setWidgetResizable(True);self.label=QLabel('Chưa có bản xem trước');self.label.setAlignment(Qt.AlignCenter);self.setWidget(self.label);self.image=QImage();self.zoom=100
        self.setMinimumWidth(220);self.label.setObjectName('a2Preview')
    def set_image(self,path):
        self.image=QImage(str(path));self.update_image()
    def update_image(self):
        if self.image.isNull():return
        size=self.image.size()*self.zoom/100
        self.label.setPixmap(QPixmap.fromImage(self.image.scaled(size,Qt.KeepAspectRatio,Qt.SmoothTransformation)))
        self.label.setMinimumSize(size+QSize(24,24))
    def set_zoom(self,value):self.zoom=value;self.update_image()


class A2TexPanel(QWidget):
    def __init__(self,api,main):
        super().__init__(main);self.m=api;self.main=main;self.history=[];self.outputs={};self.last_png='';self.busy=False;self.workers=[];self.project_path='';self.dirty=False
        self.setStyleSheet('QLabel#a2Preview {background:#f5f8ff;color:#3158b9;padding:12px;} QToolButton {background:#3158b9;color:white;border:1px solid #829ee8;border-radius:7px;padding:3px;} QToolButton:hover {background:#557bd3;border-color:#ffe484;}')
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0);root.setSpacing(9)
        title=QLabel('A2Tex<span style="color:#ffe484">-Pro</span>');title.setObjectName('pageTitle')
        self.ui_zoom=QSpinBox();self.ui_zoom.setRange(50,300);self.ui_zoom.setSuffix('%');self.ui_zoom.setValue(100);self.ui_zoom.valueChanged.connect(self.apply_zoom)
        row(root,title,QLabel('Thu phóng'),self.ui_zoom,button('100%',lambda:self.ui_zoom.setValue(100)),button('Mở dự án',self.open_project,'folder'),button('Lưu dự án',self.save_project,'save'))
        self.tabs=QTabWidget();root.addWidget(self.tabs,1)
        self.editors=[];self.latex_tab();self.tikz_tab();self.exam_tab();self.ts_tab();self.names_tab()
        self.status=QLabel('Sẵn sàng · Xử lý trên máy; AI chỉ chạy khi bạn yêu cầu.');self.status.setWordWrap(True);self.status.setObjectName('desc')
        footer=row(root,self.status,button('Cài đặt API',main.panel_mc.open_settings,'settings'),button('Café',self.cafe));footer.setStretch(0,1)
        credit=QLabel('Prompting by Thầy Tuấn');credit.setObjectName('desc');root.addWidget(credit)
        for sequence,slot in [('Ctrl+S',self.save_project),('Ctrl+O',self.open_project),('Ctrl+B',lambda:self.transform('bold')),('Ctrl+I',lambda:self.transform('italic')),('Ctrl+E',lambda:self.transform('center')),('F5',self.compile)]:
            shortcut=QShortcut(QKeySequence(sequence),self,activated=slot);shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.auto_timer=QTimer(self);self.auto_timer.setSingleShot(True);self.auto_timer.setInterval(900);self.auto_timer.timeout.connect(self.compile)
        self.tikz.textChanged.connect(self.schedule_compile)
        for ed in self.editors:ed.textChanged.connect(self.mark_dirty);ed.installEventFilter(self)
        self.apply_zoom()
    def mark_dirty(self):self.dirty=True
    def eventFilter(self,watched,event):
        if event.type()==QEvent.Wheel and event.modifiers() & Qt.ControlModifier:
            self.ui_zoom.setValue(self.ui_zoom.value()+(10 if event.angleDelta().y()>0 else -10));return True
        return super().eventFilter(watched,event)
    def apply_zoom(self):
        for editor in getattr(self,'editors',[]):
            font=editor.font();font.setPointSizeF(self.font_size.value()*self.ui_zoom.value()/100);editor.setFont(font);editor.setStyleSheet('font-family:"'+self.font_family.currentText()+'";font-size:'+str(font.pointSizeF())+'pt;')
    def editor(self,placeholder='Dán mã LaTeX vào đây…'):
        widget=QPlainTextEdit();widget.setPlaceholderText(placeholder);widget.setFont(QFont('Consolas',12));widget.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.m.TikzHighlighter(widget.document());self.editors.append(widget);return widget
    def tab(self,title):
        page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(10,10,10,10);layout.setSpacing(9);self.tabs.addTab(page,title);return layout
    def notify(self,text):self.status.setText(str(text)[:320]);self.status.setToolTip(str(text));self.status.setMaximumHeight(48)
    def guarded(self,fn):
        try:return fn()
        except Exception as exc:QMessageBox.warning(self,'A2Tex-Pro',str(exc));return None
    def copy(self,editor):QApplication.clipboard().setText(editor.toPlainText());self.notify('Đã sao chép toàn bộ mã.')
    def export(self,files,default='A2Tex-Pro.zip'):
        if not files:self.notify('Chưa có kết quả để xuất.');return
        path,_=QFileDialog.getSaveFileName(self,'Xuất bản sao',default,'ZIP (*.zip)')
        if path:
            def write():atomic_bytes(Path(path),core.zip_files(files));self.notify('Đã xuất '+path)
            self.guarded(write)
    def load_editor(self,editor):
        path,_=QFileDialog.getOpenFileName(self,'Mở mã LaTeX','','LaTeX (*.tex);;Văn bản (*.txt)')
        if path:self.guarded(lambda:editor.setPlainText(Path(path).read_text(encoding='utf-8-sig')))
    def add_files(self,queue):
        paths,_=QFileDialog.getOpenFileNames(self,'Thêm tệp','','LaTeX (*.tex *.txt)' if queue.text_only else 'Tất cả (*)');queue.add_paths(paths)
    def queue_widget(self,queue):
        widget=QWidget();layout=QVBoxLayout(widget);layout.setContentsMargins(0,0,0,0)
        row(layout,button('Thêm tệp',lambda:self.add_files(queue),'plus'),button('Dán tệp',lambda:queue.add_paths([u.toLocalFile() for u in QApplication.clipboard().mimeData().urls() if u.isLocalFile()]),'copy'),button('Bỏ tệp chọn',queue.remove_selected,'trash'))
        layout.addWidget(queue);return widget
    def latex_tab(self):
        layout=self.tab('Biên tập LaTeX')
        self.font_family=combo(['Consolas','Segoe UI','Arial','Times New Roman','Courier New','Calibri','Cambria','Verdana']);self.font_size=QSpinBox();self.font_size.setRange(8,48);self.font_size.setValue(12)
        self.font_slide=QSlider(Qt.Horizontal);self.font_slide.setRange(8,48);self.font_slide.setValue(12);self.font_slide.setMaximumWidth(120)
        self.font_slide.valueChanged.connect(self.font_size.setValue);self.font_size.valueChanged.connect(self.font_slide.setValue);self.font_size.valueChanged.connect(self.apply_zoom)
        self.font_family.currentTextChanged.connect(self.change_font)
        self.dual=DesignOption('Cả clipboard');self.dual.setChecked(True);self.dual.setToolTip('Áp dụng độc lập cho clipboard và vùng chọn trong trình soạn thảo; không chọn thì xử lý toàn bộ mã.')
        row(layout,self.font_family,self.font_size,self.font_slide,self.dual,button('Mở .tex',lambda:self.load_editor(self.latex),'folder'),button('Sao chép',lambda:self.copy(self.latex),'copy'))
        self.latex=self.editor();self.add_break=DesignOption('Thêm \\\\');self.remove_id=DesignOption('Xóa ID');self.columns=QSpinBox();self.columns.setRange(1,6);self.list_style=combo(['a, b, c','1, 2, 3','i, ii, iii','B1, B2, B3','C1, C2, C3']);self.environment=combo(['dn','dl','hq','nx','ghinho','note','luuy','btth','hd','ex','bt','vd','dang','tomtat']);self.environment.setEditable(True)
        bar=QWidget();grid=QGridLayout(bar);grid.setContentsMargins(0,0,0,0)
        for index,(code,label) in enumerate([('format','Định dạng'),('bold','In đậm'),('italic','In nghiêng'),('center','Căn giữa'),('blank','Bỏ dòng trống'),('comments','Bỏ comment'),('metadata','Bỏ thông tin')]):
            grid.addWidget(button(label,lambda checked=False,c=code:self.transform(c)),index//5,index%5)
        grid.addWidget(button('Hoàn tác',self.latex.undo,'undo'),1,2);grid.addWidget(button('Làm lại',self.latex.redo),1,3)
        grid.addWidget(self.add_break,2,0);grid.addWidget(self.remove_id,2,1)
        layout.addWidget(bar)
        self.tool_tabs=QTabWidget();self.tool_tabs.setFixedHeight(150)
        for title,prefix,labels,start in [('A · Câu hỏi','A',A_LABELS,1),('B · Công thức','B',B_LABELS,0),('C · Danh sách','C',C_LABELS,1),('D · Đẳng thức','D',D_LABELS,1)]:
            page=QWidget();grid=QGridLayout(page);grid.setContentsMargins(5,5,5,5)
            for i,label in enumerate(labels):
                code=prefix+str(i+start);b=button(code+' · '+label,lambda checked=False,c=code:self.transform(c));b.setToolTip(label);grid.addWidget(b,i//3,i%3)
            scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page);self.tool_tabs.addTab(scroll,title)
        layout.addWidget(self.tool_tabs);row(layout,QLabel('Số cột'),self.columns,QLabel('Nhãn danh sách'),self.list_style,QLabel('Môi trường'),self.environment)
        layout.addWidget(self.latex,1)
    def change_font(self,family):
        for ed in self.editors:
            font=ed.font();font.setFamily(family);ed.setFont(font)
        self.apply_zoom()
    def transform(self,code):
        if self.tabs.currentIndex()!=0:return
        def operation():
            cursor=self.latex.textCursor();selected=cursor.selectedText().replace('\u2029','\n');source=selected if cursor.hasSelection() else self.latex.toPlainText()
            options={'add_break':self.add_break.isChecked(),'remove_id':self.remove_id.isChecked(),'columns':self.columns.value(),'style':self.list_style.currentText(),'environment':self.environment.currentText()}
            transformed=core.apply_tool(source,code,**options)
            clip=QApplication.clipboard().text();clip_result=None;clip_error=''
            if self.dual.isChecked() and clip.strip():
                try:clip_result=core.apply_tool(clip,code,**options)
                except ValueError as exc:clip_error=' Clipboard giữ nguyên: '+str(exc)
            cursor.beginEditBlock()
            if not cursor.hasSelection():cursor.select(QTextCursor.Document)
            cursor.insertText(transformed);cursor.endEditBlock()
            if clip_result is not None:QApplication.clipboard().setText(clip_result)
            self.notify('Đã áp dụng '+code+' · Có thể Hoàn tác để trở về mã trước đó.'+clip_error)
        self.guarded(operation)
    def tikz_tab(self):
        layout=self.tab('Biên tập TikZ')
        self.category=combo(tk.CATEGORIES);self.category.currentIndexChanged.connect(self.refresh_tools)
        row(layout,self.category,button('Mở .tex',lambda:self.load_editor(self.tikz),'folder'),button('Hoàn tác',lambda:self.tikz.undo(),'undo'),button('Làm lại',lambda:self.tikz.redo()),button('Sao chép',lambda:self.copy(self.tikz),'copy'))
        self.tool_scroll=QScrollArea();self.tool_scroll.setWidgetResizable(True);self.tool_scroll.setFixedHeight(180);layout.addWidget(self.tool_scroll)
        self.tikz_tools=QWidget();self.tikz_grid=QGridLayout(self.tikz_tools);self.tool_scroll.setWidget(self.tikz_tools);self.refresh_tools()
        split=QSplitter(Qt.Horizontal);left=QWidget();ll=QVBoxLayout(left);ll.setContentsMargins(0,0,0,0);self.tikz=self.editor('Chèn mẫu, khai báo các điểm rồi nhấn F5 để biên dịch trên máy.');ll.addWidget(self.tikz,1)
        self.history_list=QComboBox();self.history_list.addItem('Lịch sử biên dịch thành công');self.history_list.activated.connect(self.restore_history);ll.addWidget(self.history_list);split.addWidget(left)
        right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(0,0,0,0);self.preview=ZoomPreview();rl.addWidget(self.preview,1)
        self.preview_zoom=QSpinBox();self.preview_zoom.setRange(20,500);self.preview_zoom.setSuffix('%');self.preview_zoom.setValue(100);self.preview_zoom.valueChanged.connect(self.preview.set_zoom)
        row(rl,QLabel('Xem trước'),self.preview_zoom,button('1:1',lambda:self.preview_zoom.setValue(100)),button('Tải ảnh',self.save_png,'download'))
        split.addWidget(right);split.setSizes([520,450]);layout.addWidget(split,1)
        self.auto=DesignOption('Tự biên dịch');self.reference=QLabel('Ảnh tham chiếu');self.reference.setMaximumHeight(95);self.reference.setAlignment(Qt.AlignCenter)
        row(layout,button('Build hình · F5',self.compile,'play',True),self.auto,button('Dán ảnh',self.paste_reference,'image'),button('Mở ảnh',self.open_reference,'folder'),button('OCR → LaTeX',self.ocr_reference,'wand'))
        layout.addWidget(self.reference);self.reference_data=b''
    def refresh_tools(self):
        while self.tikz_grid.count():
            item=self.tikz_grid.takeAt(0)
            if item.widget():item.widget().deleteLater()
        category=self.category.currentIndex()
        special=['Khai báo hình','Tọa độ điểm','Trung điểm','Đối xứng tâm','Đối xứng trục','Vị tự','Phép quay','Hình chiếu','Trọng tâm','Trực tâm']
        for r in range(3):
            self.tikz_grid.addWidget(QLabel('ABC'[r]),r,0)
            for i in range(20):
                label=special[i] if category==0 and r==0 and i<10 else tk.base_recipes(category)[i][0]
                b=QToolButton();b.setText(str(category+1)+'ABC'[r]+str(i+1));b.setFixedSize(70,44);b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon);b.clicked.connect(lambda checked=False,c=category,n=i,r=r:self.tikz_tool(c,n,r));b.setToolTip(label+' · '+['Chèn đoạn mã','Tham số hóa','Ví dụ hoàn chỉnh'][r]);b.setIcon(QIcon(raster_svg(tool_svg(i if category==0 and r==0 else category),24)));b.setIconSize(QSize(20,20));self.tikz_grid.addWidget(b,r,i+1)
    def insert_tikz(self,code):
        cursor=self.tikz.textCursor();cursor.beginEditBlock();cursor.insertText(code+'\n');cursor.endEditBlock();self.tikz.setFocus()
    def tikz_tool(self,category,index,tool_row):
        if category==0 and tool_row==0 and index<10:return self.geometry_dialog(index)
        label,code=tk.recipe(category,index,tool_row)
        if tool_row==1:
            dialog=QDialog(self);dialog.setWindowTitle(label);form=QFormLayout(dialog);fields={key:QLineEdit(value) for key,value in [('scale','1'),('dx','0'),('dy','0'),('color','blue')]}
            for key,field in fields.items():form.addRow(key,field)
            buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);form.addRow(buttons)
            if dialog.exec()!=QDialog.Accepted:return
            result=self.guarded(lambda:tk.recipe(category,index,tool_row,**{k:f.text() for k,f in fields.items()}))
            if result:self.insert_tikz(result[1])
        elif category==9 and self.main.panel_tz.library:
            items=[f for f in self.main.panel_tz.library if f.get('code')]
            if items:
                names=[f.get('ten',f.get('name','Hình')) for f in items];name,ok=QInputDialog.getItem(self,'Kho hình hiện có','Chọn hình',names,0,False)
                if ok:self.insert_tikz(items[names.index(name)]['code'])
            else:self.insert_tikz(code)
        else:self.insert_tikz(code)
    def geometry_dialog(self,index):
        dialog=QDialog(self);dialog.setWindowTitle('Dựng hình TikZ');form=QFormLayout(dialog);fields={};kind=None
        if index==0:definitions=[('scale','Tỉ lệ','1'),('variables','Biến','a=3, b=2')]
        elif index==1:
            definitions=[('cartesian','x/y/A, x/y/B','0/0/A, 4/0/B'),('polar','góc/bán kính/C','60/3/C')]
        else:
            kind=['midpoint','central','axial','homothety','rotation','projection','centroid','orthocenter'][index-2];definitions=tk.POINT_FIELDS[kind]
        points=tk.point_names(self.tikz.toPlainText())
        for key,title,default in definitions:
            field=QComboBox();field.setEditable(True);field.addItems(points);field.setEditText(default);fields[key]=field;form.addRow(title,field)
        if index==1:
            operation=combo(['Tọa độ Descartes / cực']+list(tk.POINT_LABELS.values()));form.insertRow(0,'Công cụ điểm',operation)
            def more_point():
                k=list(tk.POINT_LABELS)[operation.currentIndex()-1];self.point_dialog(k)
            more=button('Mở phép dựng điểm',lambda:more_point() if operation.currentIndex()>0 else None);form.addRow(more)
        if index==2:
            quick=QLineEdit();quick.setPlaceholderText('AB/M, BC/N (tùy chọn)');form.addRow('Nhập nhanh trung điểm',quick)
        close=DesignOption('Đóng sau khi chèn');close.setChecked(True);form.addRow(close)
        def insert():
            values={k:f.currentText() for k,f in fields.items()}
            code=self.guarded(lambda:tk.drawing(**values) if index==0 else tk.coordinate_commands(**values) if index==1 else tk.midpoint_batch(quick.text()) if index==2 and quick.text().strip() else tk.point_command(kind,values))
            if code:self.insert_tikz(code)
            if code and close.isChecked():dialog.accept()
        form.addRow(button('Chèn mã',insert,'plus',True));form.addRow(button('Đóng',dialog.reject));dialog.exec()
    def point_dialog(self,kind):
        dialog=QDialog(self);dialog.setWindowTitle(tk.POINT_LABELS[kind]);form=QFormLayout(dialog);fields={}
        for key,label,default in tk.POINT_FIELDS[kind]:
            field=QComboBox();field.setEditable(True);field.addItems(tk.point_names(self.tikz.toPlainText()));field.setEditText(default);fields[key]=field;form.addRow(label,field)
        extras={}
        if kind in ('circle','ellipse'):
            for key,label in [('draw_circle','Vẽ đường tròn / elip'),('draw_segment','Vẽ đoạn nối tâm'),('draw_arc','Vẽ cung')]:extras[key]=DesignOption(label);form.addRow(extras[key])
        if index==2:
            quick=QLineEdit();quick.setPlaceholderText('AB/M, BC/N (tùy chọn)');form.addRow('Nhập nhanh trung điểm',quick)
        close=DesignOption('Đóng sau khi chèn');close.setChecked(True);form.addRow(close)
        def insert():
            values={k:f.currentText() for k,f in fields.items()};values.update({k:f.isChecked() for k,f in extras.items()});code=self.guarded(lambda:tk.point_command(kind,values))
            if code:self.insert_tikz(code)
            if code and close.isChecked():dialog.accept()
        form.addRow(button('Chèn mã',insert,'plus',True));dialog.exec()
    def schedule_compile(self):
        if self.auto.isChecked():self.auto_timer.start()
    def compile(self):
        if self.tabs.currentIndex()!=1 or self.busy:return
        code=self.tikz.toPlainText()
        if not code.strip():self.notify('Chưa có mã để biên dịch.');return
        body,cfg=preview_source(code,self.m.tz_load_config());self.busy=True;self.notify('Đang biên dịch bằng bộ LaTeX trên máy…')
        worker=self.m.RenderWorker(body,cfg,parent=self);self.workers.append(worker)
        worker.done.connect(lambda png,error:self.render_done(code,png,error));worker.finished.connect(lambda:self.release_worker(worker));worker.start()
    def release_worker(self,worker):
        if worker in self.workers:self.workers.remove(worker)
        worker.deleteLater()
    def render_done(self,code,png,error):
        self.busy=False
        if error:self.notify(error);return
        if self.last_png:self.m.cleanup_render_output(self.last_png)
        self.last_png=png;self.preview.set_image(png);self.history.append({'code':code,'time':datetime.now().strftime('%H:%M:%S')});self.history=self.history[-30:]
        self.history_list.clear();self.history_list.addItem('Lịch sử biên dịch thành công')
        for item in self.history:self.history_list.addItem(item['time']+' · '+item['code'][:55].replace('\n',' '))
        self.notify('Biên dịch thành công. Ảnh đã được tạo trên máy.')
        if self.auto.isChecked() and self.tikz.toPlainText()!=code:self.auto_timer.start()
    def restore_history(self,index):
        if index>0:self.tikz.setPlainText(self.history[index-1]['code'])
    def save_png(self):
        if not self.last_png:self.notify('Hãy biên dịch hình trước.');return
        path,_=QFileDialog.getSaveFileName(self,'Lưu ảnh','A2Tex.png','PNG (*.png)')
        if path:self.guarded(lambda:atomic_bytes(Path(path),Path(self.last_png).read_bytes()))
    def set_reference(self,image):
        if image.isNull():return
        from PySide6.QtCore import QBuffer,QIODevice
        buffer=QBuffer();buffer.open(QIODevice.WriteOnly);image.save(buffer,'PNG');self.reference_data=bytes(buffer.data());self.reference.setPixmap(QPixmap.fromImage(image).scaled(260,90,Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def paste_reference(self):self.set_reference(QApplication.clipboard().image())
    def open_reference(self):
        path,_=QFileDialog.getOpenFileName(self,'Ảnh tham chiếu','','Ảnh (*.png *.jpg *.jpeg *.webp *.bmp)')
        if path:self.set_reference(QImage(path))
    def launch_ai(self,parts,prompt,callback):
        if any(getattr(w,'a2_ai',False) for w in self.workers):self.notify('Một yêu cầu AI đang chạy.');return
        m=self.m
        class AIWorker(m.ManagedThread):
            result=Signal(str);failed=Signal(str)
            def __init__(self,parent):super().__init__(parent);self.stopped=False;self.a2_ai=True
            def request_stop(self):self.stopped=True
            def run(worker):
                try:worker.result.emit(m.ai_generate(m.load_cfg(),prompt,parts,stop_check=lambda:worker.stopped))
                except Exception as exc:worker.failed.emit(str(exc))
        worker=AIWorker(self);self.workers.append(worker);worker.result.connect(lambda value:self.guarded(lambda:callback(value)));worker.failed.connect(self.notify);worker.finished.connect(lambda:self.release_worker(worker));self.notify('Đang xử lý AI theo cấu hình API hiện tại…');worker.start()
    def ocr_reference(self):
        if not self.reference_data:self.notify('Hãy mở hoặc dán ảnh tham chiếu trước.');return
        self.launch_ai([{'kind':'image','mime':'image/png','b64':base64.b64encode(self.reference_data).decode()}], 'Chép chính xác nội dung toán trong ảnh thành LaTeX. Không giải, không thêm đáp án; đánh dấu [KHÔNG ĐỌC RÕ] tại vị trí chưa rõ. Chỉ xuất mã LaTeX.',lambda value:self.insert_tikz(self.m.strip_code_fences(value)))
    def exam_tab(self):
        layout=self.tab('Chuẩn hóa đề thi');self.preset=combo(['Auto','12,4,6,2','12,4,6,0','12,4,0,10','12,4,0,0','12,0,6,0','12,0,0,2','0,0,0,5']);self.short_option=combo(['0','oly','3']);self.essay_env=combo(['ex','bt','vd']);self.short_to_essay=DesignOption('TLN → tự luận')
        row(layout,QLabel('Cấu trúc TN, Đ/S, TLN, TL'),self.preset,QLabel('shortans'),self.short_option,QLabel('Tự luận'),self.essay_env,self.short_to_essay)
        self.counts_label=QLabel('TN: 0 · Đ/S: 0 · TLN: 0 · TL: 0');layout.addWidget(self.counts_label)
        self.exam_inputs=QTabWidget();self.exam=self.editor('Dán đề có các môi trường ex, bt hoặc vd…');self.exam.textChanged.connect(self.update_counts);self.exam_inputs.addTab(self.exam,'Soạn thảo')
        self.header=self.editor('Đầu trang LaTeX tùy chỉnh (để trống để tạo tự động).');self.exam_inputs.addTab(self.header,'Header tùy chỉnh');self.exam_files=FileQueue();self.exam_inputs.addTab(self.queue_widget(self.exam_files),'Tệp hàng loạt')
        settings=QWidget();form=QFormLayout(settings);self.template=combo(['Thầy Tuấn','TTE','T&L','SL']);form.addRow('Mẫu đầu trang',self.template);self.header_fields={}
        labels=['Tên / đơn vị','Logo','Mã lớp','Môn','Khối','Năm học','Mã đề','Tên kỳ thi','Thời gian','Cấu trúc','Hiển thị']
        for (key,default),label in zip(FIELDS.items(),labels):
            field=combo(['Chữ','Không']) if key=='logo' else combo(['Đề và lời giải','Chỉ đề']) if key=='display' else QLineEdit(default);self.header_fields[key]=field;form.addRow(label,field)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(settings);self.exam_inputs.addTab(scroll,'Mẫu main & thông tin')
        layout.addWidget(self.exam_inputs,1)
        self.exam_prefix=QLineEdit('DeThi');self.rename_mode=combo(['Đánh STT','Tên Trường','Tên Tỉnh-Trường','Tên Tỉnh']);self.with_main=DesignOption('Kèm main');self.with_main.setChecked(True)
        row(layout,QLabel('Tên đầu'),self.exam_prefix,self.rename_mode,self.with_main,button('Chuẩn hóa',self.normalize,'normalize',True),button('Xuất ZIP',lambda:self.export(self.outputs),'download'))
        self.exam_output=self.editor('Kết quả chuẩn hóa…');self.exam_output.setReadOnly(True);layout.addWidget(self.exam_output,1)
        self.output_choice=QComboBox();row(layout,button('Sao chép',lambda:self.copy(self.exam_output),'copy'),QLabel('Đầu ra'),self.output_choice);self.output_choice.currentTextChanged.connect(lambda name:self.exam_output.setPlainText(self.outputs.get(name,'')))
    def update_counts(self):
        counts=core.exam_counts(self.exam.toPlainText());self.counts_label.setText(' · '.join(k+': '+str(v) for k,v in counts.items()))
    def header_values(self):return {key:field.currentText() if isinstance(field,QComboBox) else field.text() for key,field in self.header_fields.items()}
    def normalize(self):
        def operation():
            sources=self.exam_files.files() if self.exam_inputs.currentIndex()==2 else [('DeThi.tex',self.exam.toPlainText())]
            if not sources:raise ValueError('Chưa có đề để chuẩn hóa.')
            results={};warnings=[]
            for index,(name,text) in enumerate(sources,1):
                if not core.questions(text):text=core.text_questions(text)
                counts=core.exam_counts(text)
                if self.preset.currentText()!='Auto' and list(counts.values())!=[int(v) for v in self.preset.currentText().split(',')]:warnings.append(name+': số câu khác cấu trúc đã chọn; đã giữ đủ tất cả câu.')
                body=core.normalize_exam(text,self.short_option.currentText(),self.essay_env.currentText(),self.short_to_essay.isChecked())
                if self.with_main.isChecked():body=exam_document(body,self.header_values(),self.template.currentText(),self.header.toPlainText())
                suffix=core.rename_suffix(name,text,self.rename_mode.currentText(),index);target=core.unique_name(core.safe_name(self.exam_prefix.text())+'-'+suffix+'.tex',results);results[target]=body
            self.outputs=results;self.output_choice.clear();self.output_choice.addItems(results);self.notify('Đã chuẩn hóa '+str(len(results))+' đề. '+ ' '.join(warnings))
        self.guarded(operation)
    def ts_tab(self):
        layout=self.tab('Tách đề TS10');self.ts_number=QSpinBox();self.ts_number.setRange(1,99);self.ts_environment=combo(['bt','ex','vd']);self.ts_merged=DesignOption('Gộp một tệp');self.ts_merged.setChecked(True)
        row(layout,QLabel('Lấy câu thứ'),self.ts_number,QLabel('Môi trường'),self.ts_environment,self.ts_merged,button('Tách câu',self.split_ts,'code',True))
        tabs=QTabWidget();self.ts_input=self.editor('Dán đề hoặc thêm nhiều tệp ở tab bên cạnh.');tabs.addTab(self.ts_input,'Nhập trực tiếp');self.ts_files=FileQueue();tabs.addTab(self.queue_widget(self.ts_files),'Tệp hàng loạt');self.ts_inputs=tabs;layout.addWidget(tabs,1)
        self.ts_output=self.editor('Kết quả tách…');self.ts_output.setReadOnly(True);layout.addWidget(self.ts_output,1);self.ts_results={}
        row(layout,button('Sao chép',lambda:self.copy(self.ts_output),'copy'),button('Xuất ZIP',lambda:self.export(self.ts_results,'PhatTrienCau'+str(self.ts_number.value())+'.zip'),'download'))
    def split_ts(self):
        sources=self.ts_files.files() if self.ts_inputs.currentIndex()==1 else [('DeNhap.tex',self.ts_input.toPlainText())]
        def operation():
            results,missing=core.extract_ts10(sources,self.ts_number.value(),self.ts_environment.currentText(),self.ts_merged.isChecked());self.ts_results=results;self.ts_output.setPlainText('\n\n'.join(results.values()));self.notify('Đã lấy câu từ '+str(len(sources)-len(missing))+' đề.'+(' Không có câu yêu cầu: '+', '.join(missing) if missing else ''))
        self.guarded(operation)
    def names_tab(self):
        layout=self.tab('Xử lý tên file');self.name_mode=combo(['Danh sách tên','Đọc tên từ ảnh (AI)','Đổi tên bản sao']);self.name_format=combo(['Xuống dòng','Liên tục','Bảng']);self.include_ext=DesignOption('Kèm đuôi tệp');self.include_ext.setChecked(True)
        row(layout,self.name_mode,self.name_format,self.include_ext,button('Xử lý',self.process_names,'play',True))
        split=QSplitter(Qt.Horizontal);self.name_files=FileQueue(False);split.addWidget(self.queue_widget(self.name_files));right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(0,0,0,0)
        self.name_output=self.editor('Danh sách tên file…');rl.addWidget(self.name_output);row(rl,button('Mở ảnh tên file',self.names_image,'image'),button('Dán ảnh',self.names_paste,'copy'));self.names_ref=QLabel('Ảnh dùng cho OCR tên file');self.names_ref.setMaximumHeight(100);rl.addWidget(self.names_ref);split.addWidget(right);layout.addWidget(split,1)
        self.name_prefix=QLineEdit('TaiLieu');self.name_start=QSpinBox();self.name_start.setRange(1,999999);self.name_list=[];self.name_zip={};self.names_image_data=b''
        row(layout,QLabel('Tiền tố'),self.name_prefix,QLabel('STT đầu'),self.name_start,button('Sao chép',lambda:self.copy(self.name_output),'copy'),button('Xuất CSV',self.save_csv,'download'),button('ZIP bản sao',lambda:self.export(self.name_zip,'DoiTen.zip'),'download'))
    def display_names(self,names):
        self.name_list=list(names);shown=names if self.include_ext.isChecked() else [Path(n).stem for n in names]
        mode=self.name_format.currentIndex();self.name_output.setPlainText(', '.join(shown) if mode==1 else '\n'.join(str(i)+'\t'+n for i,n in enumerate(shown,1)) if mode==2 else '\n'.join(shown));self.notify('Đã xử lý '+str(len(names))+' tên file.')
    def process_names(self):
        mode=self.name_mode.currentIndex()
        if mode==1:
            if not self.names_image_data:self.notify('Hãy mở hoặc dán ảnh tên file.');return
            def result(text):
                data=json.loads(self.m.strip_code_fences(text))
                if not isinstance(data,list) or not all(isinstance(v,str) for v in data):raise ValueError('AI chưa trả đúng danh sách JSON. Hãy kiểm tra ảnh và thử lại.')
                self.display_names(data)
            self.launch_ai([{'kind':'image','mime':'image/png','b64':base64.b64encode(self.names_image_data).decode()}], 'Chỉ đọc chính xác các tên file hiện trên ảnh, theo thứ tự. Trả JSON array các chuỗi, không giải thích, không tự thêm đuôi hay sửa chính tả. Tên không đọc rõ ghi [KHÔNG ĐỌC RÕ].',result);return
        records=self.name_files.records()
        if mode==0:self.display_names([r['name'] for r in records]);return
        def operation():
            outputs={};total=0
            for i,r in enumerate(records,self.name_start.value()):
                p=Path(r.get('path',''))
                if not p.is_file():raise ValueError('Không còn tìm thấy file gốc: '+r['name'])
                total+=p.stat().st_size
                if total>200_000_000:raise ValueError('Tổng tệp vượt 200 MB. Chia thành đợt nhỏ hơn.')
                name=core.unique_name(core.safe_name(self.name_prefix.text())+'-'+str(i).zfill(2)+p.suffix,outputs);outputs[name]=p.read_bytes()
            self.name_zip=outputs;self.display_names(list(outputs))
        self.guarded(operation)
    def names_set_image(self,image):
        if image.isNull():return
        from PySide6.QtCore import QBuffer,QIODevice
        buffer=QBuffer();buffer.open(QIODevice.WriteOnly);image.save(buffer,'PNG');self.names_image_data=bytes(buffer.data());self.names_ref.setPixmap(QPixmap.fromImage(image).scaled(260,95,Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def names_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Ảnh danh sách file','','Ảnh (*.png *.jpg *.jpeg *.webp)')
        if path:self.names_set_image(QImage(path))
    def names_paste(self):self.names_set_image(QApplication.clipboard().image())
    def save_csv(self):
        names=self.name_output.toPlainText().splitlines()
        if not names:return
        path,_=QFileDialog.getSaveFileName(self,'Lưu danh sách','TenFile.csv','CSV (*.csv)')
        if path:self.guarded(lambda:atomic_bytes(Path(path),core.filenames_csv(self.name_list or names)))
    def project_state(self):
        return {'format':'a2tex-project','version':1,'latex':self.latex.toPlainText(),'tikz':self.tikz.toPlainText(),'exam':self.exam.toPlainText(),'header':self.header.toPlainText(),'ts_input':self.ts_input.toPlainText(),'names_output':self.name_output.toPlainText(),
            'exam_files':self.exam_files.records(),'ts_files':self.ts_files.records(),'name_files':self.name_files.records(),'history':self.history,'outputs':self.outputs,'ts_results':self.ts_results,'reference':base64.b64encode(self.reference_data).decode(),'names_reference':base64.b64encode(self.names_image_data).decode(),
            'settings':{'tab':self.tabs.currentIndex(),'zoom':self.ui_zoom.value(),'font_size':self.font_size.value(),'font_family':self.font_family.currentText(),'dual':self.dual.isChecked(),'add_break':self.add_break.isChecked(),'remove_id':self.remove_id.isChecked(),'columns':self.columns.value(),'list_style':self.list_style.currentText(),'environment':self.environment.currentText(),'category':self.category.currentIndex(),'preview_zoom':self.preview_zoom.value(),'preset':self.preset.currentText(),'short_option':self.short_option.currentText(),'essay_env':self.essay_env.currentText(),'short_to_essay':self.short_to_essay.isChecked(),'template':self.template.currentText(),'header_fields':self.header_values(),'exam_prefix':self.exam_prefix.text(),'rename_mode':self.rename_mode.currentText(),'with_main':self.with_main.isChecked(),'ts_number':self.ts_number.value(),'ts_environment':self.ts_environment.currentText(),'ts_merged':self.ts_merged.isChecked(),'name_mode':self.name_mode.currentIndex(),'name_format':self.name_format.currentIndex(),'include_ext':self.include_ext.isChecked(),'name_prefix':self.name_prefix.text(),'name_start':self.name_start.value()}}
    def restore_project(self,data):
        validate_project(data);s=data.get('settings',{});self.auto.setChecked(False);self.auto_timer.stop()
        for key,editor in [('latex',self.latex),('tikz',self.tikz),('exam',self.exam),('header',self.header),('ts_input',self.ts_input),('names_output',self.name_output)]:editor.setPlainText(data.get(key,''))
        for key,queue in [('exam_files',self.exam_files),('ts_files',self.ts_files),('name_files',self.name_files)]:
            queue.clear()
            for record in data.get(key,[]):queue.add_record(record)
        for name in ('font_size','columns','preview_zoom','ts_number','name_start'):
            value=s.get(name)
            if isinstance(value,int):getattr(self,name).setValue(value)
        if isinstance(s.get('zoom'),int):self.ui_zoom.setValue(s['zoom'])
        for name in ('font_family','list_style','environment','preset','short_option','essay_env','template','rename_mode','ts_environment'):
            widget=getattr(self,name);value=s.get(name)
            if isinstance(value,str) and widget.findText(value)>=0:widget.setCurrentText(value)
        for name in ('dual','add_break','remove_id','short_to_essay','with_main','ts_merged','include_ext'):
            if isinstance(s.get(name),bool):getattr(self,name).setChecked(s[name])
        for name in ('category','name_mode','name_format'):
            value=s.get(name)
            if isinstance(value,int) and 0<=value<getattr(self,name).count():getattr(self,name).setCurrentIndex(value)
        for name in ('exam_prefix','name_prefix'):
            if isinstance(s.get(name),str):getattr(self,name).setText(s[name])
        values=s.get('header_fields',{})
        if isinstance(values,dict):
            for key,widget in self.header_fields.items():
                value=values.get(key)
                if not isinstance(value,str):continue
                if isinstance(widget,QComboBox):widget.setCurrentText(value)
                else:widget.setText(value)
        self.history=[h for h in data.get('history',[]) if isinstance(h,dict) and isinstance(h.get('code'),str) and isinstance(h.get('time'),str)][-30:] if isinstance(data.get('history'),list) else []
        self.history_list.clear();self.history_list.addItem('Lịch sử biên dịch thành công')
        for h in self.history:self.history_list.addItem(h['time']+' · '+h['code'][:55])
        if isinstance(s.get('tab'),int) and 0<=s['tab']<5:self.tabs.setCurrentIndex(s['tab'])
        self.outputs=data.get('outputs',{});self.output_choice.clear();self.output_choice.addItems(self.outputs);self.ts_results=data.get('ts_results',{});self.ts_output.setPlainText('\n\n'.join(self.ts_results.values()))
        self.reference.clear();self.reference_data=b'';self.names_ref.clear();self.names_image_data=b''
        if data.get('reference'):self.set_reference(QImage.fromData(base64.b64decode(data['reference'])))
        if data.get('names_reference'):self.names_set_image(QImage.fromData(base64.b64decode(data['names_reference'])))
        self.dirty=False
    def save_project(self):
        path,_=QFileDialog.getSaveFileName(self,'Lưu dự án',self.project_path or 'a2tex-project.json','JSON (*.json)')
        if path:
            def operation():self.m.atomic_save_json(path,self.project_state());self.project_path=path;self.dirty=False;self.notify('Đã lưu dự án; không chứa khóa API.')
            self.guarded(operation)
    def open_project(self):
        path,_=QFileDialog.getOpenFileName(self,'Mở dự án','','JSON (*.json)')
        if not path:return
        if self.dirty and QMessageBox.question(self,'Mở dự án','Thay nội dung A2Tex hiện tại bằng dự án đã chọn?')!=QMessageBox.Yes:return
        def operation():
            p=Path(path)
            if p.stat().st_size>40_000_000:raise ValueError('Dự án lớn hơn 40 MB.')
            self.restore_project(json.loads(p.read_text(encoding='utf-8-sig')));self.project_path=path;self.notify('Đã mở dự án. Các tệp gốc vẫn giữ nguyên.')
        self.guarded(operation)
    def cafe(self):
        dialog=QDialog(self);dialog.setWindowTitle('Café · Thầy Tuấn');layout=QVBoxLayout(dialog);label=QLabel('Chưa có mã QR. Bạn có thể chọn ảnh QR của tác giả.');label.setWordWrap(True);layout.addWidget(label)
        def choose():
            path,_=QFileDialog.getOpenFileName(dialog,'Chọn QR tác giả','','Ảnh (*.png *.jpg *.jpeg)')
            if path:label.setPixmap(QPixmap(path).scaled(280,280,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        layout.addWidget(button('Chọn ảnh QR',choose,'image'));dialog.exec()
