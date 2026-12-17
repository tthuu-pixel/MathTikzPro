"""Compact application layouts. Business logic stays in the existing panels."""
from pathlib import Path
from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QFont, QKeySequence, QShortcut, QAction
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QSplitter, QLineEdit, QPlainTextEdit, QProgressBar, QCheckBox,
    QComboBox, QListWidget, QTableWidget, QHeaderView, QAbstractItemView, QDialog,
    QMenu, QDialogButtonBox, QGridLayout)
from ui_design import DesignButton as Button, DesignOption as QCheckBox, icon, application_icon, raster_svg, svg, APP_SVG, FigureGallery, MathSurface, polish


def button(text, slot=None, glyph=None, primary=False):
    result=Button(text)
    if glyph:
        result._glyph=glyph
        result.setIcon(icon(glyph))
    if primary:
        result.setObjectName('primary')
    if slot:
        result.clicked.connect(slot)
    return result


def heading(layout, title, subtitle):
    label=QLabel(title)
    label.setObjectName('pageTitle')
    layout.addWidget(label)
    description=QLabel(subtitle)
    description.setObjectName('desc')
    description.setWordWrap(True)
    layout.addWidget(description)
    layout.addSpacing(12)


def card():
    frame=QFrame()
    frame.setObjectName('card')
    layout=QVBoxLayout(frame)
    layout.setContentsMargins(18,18,18,18)
    layout.setSpacing(12)
    return frame,layout


class SourceDropFrame(QFrame):
    filesDropped=Signal(list)
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setObjectName('card')
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
    def dropEvent(self,event):
        paths=[url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.filesDropped.emit(paths)
            event.acceptProposedAction()


def media_page(page):
    root=QVBoxLayout(page)
    root.setContentsMargins(0,0,0,0)
    root.setSpacing(9)
    output='LaTeX' if page.output_format=='tex' else 'Word'
    heading(root, 'Ảnh, PDF → '+output, 'Thêm tài liệu, sắp theo thứ tự rồi chuyển đổi.')
    split=QSplitter(Qt.Horizontal)
    source=SourceDropFrame()
    source.filesDropped.connect(page.add_paths)
    layout=QVBoxLayout(source)
    layout.setContentsMargins(18,18,18,18)
    layout.setSpacing(12)
    row=QHBoxLayout()
    label=QLabel('Tài liệu nguồn');label.setObjectName('sectionTitle')
    row.addWidget(label);row.addStretch()
    page.lb_imgcount=QLabel('0 tệp');page.lb_imgcount.setObjectName('desc')
    row.addWidget(page.lb_imgcount)
    layout.addLayout(row)
    actions=QHBoxLayout()
    page.add_button=button('Thêm tệp',page.pick_file,'plus')
    page.paste_button=button('Dán ảnh',page.paste_image,'image')
    actions.addWidget(page.add_button);actions.addWidget(page.paste_button)
    layout.addLayout(actions)
    page.source_stack=QStackedWidget()
    empty=QWidget();empty.setStyleSheet('background: transparent;');empty_layout=QVBoxLayout(empty)
    page.source_stack.setStyleSheet('background: transparent;')
    empty_layout.addStretch()
    glyph=QLabel();glyph.setPixmap(raster_svg(svg('upload','#3158B9'),44));glyph.setAlignment(Qt.AlignCenter)
    empty_layout.addWidget(glyph)
    hint=QLabel('Kéo ảnh hoặc PDF vào đây');hint.setAlignment(Qt.AlignCenter)
    empty_layout.addWidget(hint)
    formats=QLabel('PNG, JPG, WebP, GIF, BMP, PDF');formats.setObjectName('desc');formats.setAlignment(Qt.AlignCenter)
    empty_layout.addWidget(formats);empty_layout.addStretch()
    page.source_stack.addWidget(empty)
    page.list_images=QListWidget()
    page.list_images.setIconSize(QSize(40,40))
    page.list_images.setSelectionMode(QAbstractItemView.ExtendedSelection)
    page.list_images.setToolTip('Thứ tự trong danh sách là thứ tự chuyển đổi. Delete để bỏ tệp đã chọn.')
    page.source_stack.addWidget(page.list_images)
    layout.addWidget(page.source_stack,1)
    row=QHBoxLayout()
    page.remove_button=button('Bỏ tệp chọn',page.remove_selected_images,'trash')
    page.clear_button=button('Xóa danh sách',page.clear_images,'clear')
    row.addWidget(page.remove_button);row.addWidget(page.clear_button);row.addStretch()
    layout.addLayout(row)
    split.addWidget(source)
    result,result_layout=card()
    top=QHBoxLayout()
    label=QLabel('Kết quả');label.setObjectName('sectionTitle')
    top.addWidget(label);top.addStretch()
    page.b_copy=button('Sao chép',page.copy_result,'copy')
    page.b_export=button('Xuất .tex' if page.output_format=='tex' else 'Xuất .docx',page.export_result,'download')
    top.addWidget(page.b_copy);top.addWidget(page.b_export)
    result_layout.addLayout(top)
    page.ed_out=QPlainTextEdit();page.ed_out.setPlaceholderText('Kết quả chuyển đổi sẽ xuất hiện ở đây.')
    result_layout.addWidget(page.ed_out,1)
    split.addWidget(result);split.setSizes([360,730]);split.setChildrenCollapsible(False)
    root.addWidget(split,1)
    bottom=QHBoxLayout()
    page.b_start=button('Chuyển sang '+output,page.start,'play',True)
    page.b_stop=button('Dừng',page.stop,'stop');page.b_stop.setEnabled(False)
    page.lb_status=QLabel('Sẵn sàng');page.lb_status.setObjectName('status');page.lb_status.setWordWrap(True)
    bottom.addWidget(page.b_start);bottom.addWidget(page.b_stop);bottom.addSpacing(10);bottom.addWidget(page.lb_status,1)
    root.addLayout(bottom)
    page.bar=QProgressBar();page.bar.setRange(0,1);page.bar.setValue(0);page.bar.setTextVisible(False)
    root.addWidget(page.bar)
    page.ed_src=QLineEdit();page.ed_src.hide()
    page.ed_input=page.ed_rules=None
    paste=QShortcut(QKeySequence.Paste,page.list_images,activated=page.paste_image)
    paste.setContext(Qt.WidgetShortcut)
    remove=QShortcut(QKeySequence.Delete,page.list_images,activated=page.remove_selected_images)
    remove.setContext(Qt.WidgetShortcut)


def latex_page(page,m):
    root=QVBoxLayout(page);root.setContentsMargins(0,0,0,0);root.setSpacing(10)
    heading(root,'Chuẩn hóa code LaTeX','Giữ nội dung toán học; chuẩn cú pháp và trình bày theo quy tắc của bạn.')
    top=QHBoxLayout()
    page.ed_src=QLineEdit();page.ed_src.setReadOnly(True);page.ed_src.setPlaceholderText('Dán code bên dưới hoặc mở tệp .tex')
    top.addWidget(page.ed_src,1);top.addWidget(button('Mở .tex',page.pick_file,'folder'))
    root.addLayout(top)
    options=QHBoxLayout()
    page.cb_chuanhoa=QCheckBox('Chuẩn hóa');page.cb_chuanhoa.setChecked(True)
    page.cb_tikz=QCheckBox('Bổ sung hình TikZ');page.cb_loigiai=QCheckBox('Bổ sung lời giải')
    page.cb_tikz.setToolTip('Chỉ dựng hình từ dữ kiện đã có, không thêm dữ kiện mới.')
    page.cb_loigiai.setToolTip('Chế độ Giải bài: tạo lời giải mới; đề gốc vẫn được bảo toàn.')
    for check in (page.cb_chuanhoa,page.cb_tikz,page.cb_loigiai):options.addWidget(check)
    options.addStretch()
    page.chk_rule=QCheckBox('Quy tắc thêm');options.addWidget(page.chk_rule)
    root.addLayout(options)
    page.ed_rules=QPlainTextEdit();page.ed_rules.setMaximumHeight(86)
    cfg=m.load_cfg();page.ed_rules.setPlainText(cfg.get('beautify_latex_rules',''))
    page.ed_rules.setVisible(bool(page.ed_rules.toPlainText()))
    page.chk_rule.setChecked(bool(page.ed_rules.toPlainText()))
    page.chk_rule.toggled.connect(page.ed_rules.setVisible);page.ed_rules.textChanged.connect(page._save_rules)
    root.addWidget(page.ed_rules)
    split=QSplitter(Qt.Horizontal)
    left,iv=card();iv.addWidget(QLabel('Code gốc'))
    page.ed_input=QPlainTextEdit();page.ed_input.setPlaceholderText('Dán toàn bộ code LaTeX tại đây.')
    iv.addWidget(page.ed_input,1);split.addWidget(left)
    right,ov=card();row=QHBoxLayout();row.addWidget(QLabel('Kết quả'));row.addStretch()
    row.addWidget(button('So sánh',page.show_comparison,'compare'))
    page.b_copy=button('Sao chép',page.copy_result,'copy');page.b_save=button('Xuất .tex',page.save_result,'download')
    row.addWidget(page.b_copy);row.addWidget(page.b_save);ov.addLayout(row)
    page.ed_output=QPlainTextEdit();page.ed_output.setReadOnly(True);page.ed_output.setPlaceholderText('Code sau chuẩn hóa.')
    ov.addWidget(page.ed_output,1);split.addWidget(right);split.setSizes([550,550]);split.setChildrenCollapsible(False)
    root.addWidget(split,1)
    page.hl_in=m.TikzHighlighter(page.ed_input.document());page.hl_out=m.TikzHighlighter(page.ed_output.document())
    page.ed_report=QPlainTextEdit();page.ed_report.setReadOnly(True);page.ed_report.setMaximumHeight(85);page.ed_report.hide();root.addWidget(page.ed_report)
    row=QHBoxLayout();page.b_start=button('Chuẩn hóa LaTeX',page.start,'play',True)
    page.b_stop=button('Dừng',page.stop,'stop');page.b_stop.setEnabled(False)
    page.lb_status=QLabel('Sẵn sàng');page.lb_status.setObjectName('status');page.lb_status.setWordWrap(True)
    row.addWidget(page.b_start);row.addWidget(page.b_stop);row.addWidget(page.lb_status,1);root.addLayout(row)
    page.bar=QProgressBar();page.bar.setRange(0,1);page.bar.setValue(0);page.bar.setTextVisible(False);root.addWidget(page.bar)


def gallery(panel,m):
    root=QVBoxLayout(panel);root.setContentsMargins(0,0,0,0);root.setSpacing(14)
    row=QHBoxLayout();titles=QVBoxLayout();heading(titles,'Dữ liệu hình TikZ','Kho hình của bạn, sắp theo chủ đề và khối lớp.')
    row.addLayout(titles,1)
    row.addWidget(button('Kho Drive',panel.choose_external_folder,'folder'))
    sync_up=button('Đồng bộ vào kho',panel.sync_to_kho,'upload');sync_up.setToolTip('Ghi các hình mới hoặc đã sửa trên máy vào thư mục kho-tikz.')
    sync_down=button('Đồng bộ từ kho',panel.sync_from_kho,'download');sync_down.setToolTip('Đọc lại kho-tikz để lấy hình mới và hình đã cập nhật.')
    row.addWidget(sync_up);row.addWidget(sync_down)
    many=button('Thêm nhiều hình',lambda:panel.add_many_figures(),'upload');many.setToolTip('Chọn nhiều file .tex cùng lúc; mỗi khối tikzpicture thành một hình trong kho.')
    row.addWidget(many)
    row.addWidget(button('Thêm hình',panel.add_figure,'plus',True))
    root.addLayout(row)
    filter_frame,filter_layout=card();filter_layout.setContentsMargins(14,12,14,12)
    filters=QHBoxLayout()
    panel.ed_search=QLineEdit();panel.ed_search.setPlaceholderText('Tìm tên hình, chủ đề, từ khóa…')
    panel.ed_search.textChanged.connect(panel.refresh_list);panel.ed_search.returnPressed.connect(panel.semantic_search)
    filters.addWidget(panel.ed_search,1)
    panel.cb_lop=QComboBox();panel.cb_lop.addItems(['Tất cả']+m.LOP_LIST);panel.cb_lop.setMinimumWidth(132)
    panel.cb_loai=QComboBox();panel.cb_loai.addItems(['Tất cả chủ đề']+m.LOAI_LIST);panel.cb_loai.setMinimumWidth(162)
    panel.cb_lop.currentIndexChanged.connect(panel.refresh_list);panel.cb_loai.currentIndexChanged.connect(panel.refresh_list)
    filters.addWidget(panel.cb_lop);filters.addWidget(panel.cb_loai)
    panel.cb_sort=QComboBox();panel.cb_sort.addItems(m.SORT_MODES);panel.cb_sort.setMinimumWidth(150);panel.cb_sort.setToolTip('Sắp xếp')
    saved_sort=panel.cfg.get('gallery_sort',m.DEFAULT_SORT)
    panel.cb_sort.setCurrentText(saved_sort if saved_sort in m.SORT_MODES else m.DEFAULT_SORT)
    panel.cb_sort.currentIndexChanged.connect(panel.set_sort_mode);filters.addWidget(panel.cb_sort)
    filters.addWidget(button('Tải lại',lambda:(panel.refresh_list(),panel.reload_external()),'refresh'))
    filter_layout.addLayout(filters)
    second=QHBoxLayout();panel.chk_ai=QCheckBox('Tìm bằng AI');panel.chk_ai.setToolTip('Nhập mô tả rồi nhấn Enter.')
    panel.chk_ai.hide();second.addStretch()
    panel.btn_tab_list=button('Danh sách',lambda:panel.switch_view(0),'list');panel.btn_tab_list.setCheckable(True)
    panel.btn_tab_grid=button('Thẻ ảnh',lambda:panel.switch_view(1),'library');panel.btn_tab_grid.setCheckable(True);panel.btn_tab_grid.setChecked(True)
    second.addWidget(QLabel('Mỗi hàng'))
    panel.cb_cols=QComboBox();panel.cb_cols.addItems([f'{n} hình' for n in m.GALLERY_COLUMNS])
    columns=panel.cfg.get('gallery_columns',7);columns=columns if columns in m.GALLERY_COLUMNS else 7
    panel.cb_cols.setCurrentText(f'{columns} hình');second.addWidget(panel.cb_cols)
    second.addWidget(panel.btn_tab_grid);second.addWidget(panel.btn_tab_list);filter_layout.addLayout(second);root.addWidget(filter_frame)
    status=QHBoxLayout();panel.lbl_status=QLabel('');panel.lbl_status.setObjectName('desc');status.addWidget(panel.lbl_status)
    panel.lb_auto=QLabel('');panel.lb_auto.setObjectName('status');panel.lb_auto.hide();status.addWidget(panel.lb_auto)
    panel.lb_source=QLabel('Kho Drive');panel.lb_source.setObjectName('desc');status.addWidget(panel.lb_source)
    panel.b_clean=button('Dọn kho',panel.clean_kho,'clear');panel.b_clean.setToolTip('Bỏ các mục có tệp mã đã bị xóa khỏi kho, cùng ảnh và pic đi kèm.');panel.b_clean.hide()
    status.addWidget(panel.b_clean);status.addStretch()
    panel.b_delete_selected=button('Xóa các hình đã chọn',panel.delete_figure,'trash');panel.b_delete_selected.setEnabled(False);panel.b_delete_selected.setToolTip('Chỉ xóa hình lưu riêng trên máy; bỏ qua hình từ kho Drive.')
    status.addWidget(panel.b_delete_selected)
    status.addWidget(button('Mở hình',panel.open_editor,'edit'));root.addLayout(status)
    panel.stack=QStackedWidget()
    panel.table=QTableWidget(0,4);panel.table.setHorizontalHeaderLabels(['Tên hình','Hình ảnh','Khối lớp','Bài học'])
    panel.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
    panel.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
    panel.table.setColumnWidth(1,150);panel.table.setColumnWidth(2,110)
    panel.table.setSelectionBehavior(QAbstractItemView.SelectRows);panel.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
    panel.table.setEditTriggers(QAbstractItemView.NoEditTriggers);panel.table.verticalHeader().setDefaultSectionSize(104)
    panel.table.verticalHeader().hide();panel.table.setIconSize(QSize(138,94))
    panel.table.itemSelectionChanged.connect(panel.on_select);panel.table.itemDoubleClicked.connect(panel.open_editor)
    panel.stack.addWidget(panel.table)
    panel.grid=FigureGallery();panel.grid.set_columns(columns);panel.cb_cols.currentIndexChanged.connect(panel.set_gallery_columns)
    panel.grid.itemSelectionChanged.connect(panel.on_select_grid)
    panel.grid.itemDoubleClicked.connect(panel.open_editor)
    panel.grid.editRequested.connect(lambda fig:panel.open_figure_editor(fig))
    panel.grid.zipRequested.connect(panel.export_figure_zip)
    panel.grid.deleteRequested.connect(panel.delete_card)
    panel.stack.addWidget(panel.grid);panel.stack.setCurrentIndex(1);root.addWidget(panel.stack,1)
    panel._editor_dialog=QDialog(panel);panel._editor_dialog.resize(1280,880);panel._editor_dialog.setMinimumSize(1050,720);panel._editor_dialog.setWindowTitle('Hình TikZ')
    dialog_layout=QVBoxLayout(panel._editor_dialog);dialog_layout.setSpacing(14)
    form,form_layout=card();grid=QGridLayout();grid.setHorizontalSpacing(16);grid.setVerticalSpacing(10)
    panel.figure_fields={}
    specs=[('name','Tên hình',0,0,2),('loai','Loại hình',0,2,1),('lop','Khối lớp',0,3,1),
           ('chu_de','Chủ đề',1,0,2),('tu_khoa','Từ khóa',1,2,1),('mo_ta','Mô tả',1,3,1),('nhom','Nhóm',2,0,2)]
    for key,label,row,col,span in specs:
        box=QVBoxLayout();box.setSpacing(6);box.addWidget(QLabel(label))
        if key in ('loai','lop'):
            edit=QComboBox();edit.addItems(['Thực tế','Hình học','Đại số','Khác'] if key=='loai' else ['Chưa gắn khối']+m.LOP_LIST)
        else:edit=QLineEdit()
        if key=='nhom':edit.setPlaceholderText('Ví dụ: Biển báo giao thông (có thể để trống)')
        panel.figure_fields[key]=edit;box.addWidget(edit);grid.addLayout(box,row,col,1,span)
    for col in range(4):grid.setColumnStretch(col,1)
    form_layout.addLayout(grid);dialog_layout.addWidget(form)
    split=QSplitter(Qt.Horizontal)
    code,cv=card();top=QHBoxLayout();top.addWidget(QLabel('Mã TikZ'));top.addStretch();top.addWidget(button('Nhập .tex',panel.import_figure_code,'upload'));cv.addLayout(top)
    panel.editor=QPlainTextEdit();panel.editor.setPlaceholderText('Code TikZ');panel.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
    panel.figure_highlighter=m.TikzHighlighter(panel.editor.document());cv.addWidget(panel.editor,1);split.addWidget(code)
    preview,pv=card();pv.addWidget(QLabel('Ảnh xem trước'));panel.preview=m.PreviewPane();pv.addWidget(panel.preview,1);split.addWidget(preview)
    split.setSizes([620,620]);split.setChildrenCollapsible(False);dialog_layout.addWidget(split,1)
    actions=QHBoxLayout()
    for text,slot,glyph,primary in [('Build hình (F5)',panel.render_current,'play',True),('Lưu nháp trên máy',panel.save_figure_draft,'file',False),
        ('Lưu vào kho',panel.save_current_code,'check',True),('Copy mã',panel.copy_code,'copy',False),('Tải .tex',panel.export_figure_tex,'download',False),('Tải ảnh',panel.export_figure_image,'image',False)]:
        actions.addWidget(button(text,slot,glyph,primary))
    dialog_layout.addLayout(actions)
    QShortcut(QKeySequence('F5'),panel._editor_dialog,activated=panel.render_current)
    QShortcut(QKeySequence.Save,panel._editor_dialog,activated=panel.save_current_code)



def shell(window,m):
    window.setWindowTitle(m.APP_NAME);window.setWindowIcon(application_icon())
    window.resize(1460,900);window.setMinimumSize(1100,720)
    container=MathSurface();outer=QHBoxLayout(container);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
    sidebar=QWidget();sidebar.setObjectName('sidebar');sidebar.setFixedWidth(238)
    nav=QVBoxLayout(sidebar);nav.setContentsMargins(17,20,17,16);nav.setSpacing(5)
    brandrow=QHBoxLayout();logo=QLabel();logo.setPixmap(raster_svg(APP_SVG,42));brandrow.addWidget(logo)
    brandtext=QVBoxLayout();brand=QLabel('Math<span style="color:#FFE484">TikZ</span>');brand.setObjectName('brand');brand.setMinimumHeight(30);brandtext.addWidget(brand)
    sub=QLabel('Không gian tài liệu Toán');sub.setObjectName('desc');sub.setMinimumHeight(20);brandtext.addWidget(sub);brandrow.addLayout(brandtext);nav.addLayout(brandrow);nav.addSpacing(5)
    window.nav_buttons=[]
    entries=[('CHUYỂN ĐỔI',[('Ảnh, PDF → LaTeX','latex'),('Ảnh, PDF → Word','word'),('Word → LaTeX','file')]),
             ('CHUẨN HÓA',[('Chuẩn hóa code Word','normalize'),('Chuẩn hóa code LaTeX','code')]),
             ('THƯ VIỆN',[('Dữ liệu hình TikZ','library'),('Code mẫu','template')])]
    index=0
    for group,items in entries:
        label=QLabel(group);label.setObjectName('navGroup');nav.addWidget(label)
        for text,key in items:
            b=button(text,glyph=key);b.setObjectName('navItem');b.setCheckable(True)
            b.clicked.connect(lambda checked=False,i=index:window.navigate(i));nav.addWidget(b);window.nav_buttons.append(b)
            index+=1
        nav.addSpacing(5)
    nav.addStretch()
    nav.addWidget(window.panel_mc.lb_provider)
    nav.addWidget(button('Quy tắc bổ sung',window.panel_mc.open_rules,'wand'))
    nav.addWidget(button('Cài đặt & API',window.panel_mc.open_settings,'settings'))
    footer=QLabel(f'Mr.Huu · {m.APP_VERSION}');footer.setObjectName('desc');nav.addWidget(footer)
    outer.addWidget(sidebar)
    right=QWidget();right_layout=QVBoxLayout(right);right_layout.setContentsMargins(0,0,0,0);right_layout.setSpacing(0)
    top=QWidget();top.setObjectName('topbar');top_layout=QHBoxLayout(top);top_layout.setContentsMargins(28,17,28,17)
    window.breadcrumb=QLabel('Chuyển đổi tài liệu');top_layout.addWidget(window.breadcrumb);top_layout.addStretch()
    badge=QLabel('Dữ liệu trên máy');badge.setObjectName('badge');top_layout.addWidget(badge);right_layout.addWidget(top)
    content=QWidget();body=QVBoxLayout(content);body.setContentsMargins(28,25,28,22)
    window.pages=QStackedWidget();window.tabs=window.pages
    for page in (window.panel_mc,window.panel_tz,window.panel_mau):window.pages.addWidget(page)
    body.addWidget(window.pages);right_layout.addWidget(content,1);outer.addWidget(right,1)
    window.setCentralWidget(container);window.navigate(0)
    for i in range(len(window.nav_buttons)):QShortcut(QKeySequence('Ctrl+'+str(i+1)),window,activated=lambda i=i:window.navigate(i))
    QShortcut(QKeySequence('Ctrl+Tab'),window,activated=lambda:window.navigate((window.active_nav+1)%len(window.nav_buttons)))
    polish(window)
