"""Original vector icon family and shared desktop visual system."""
import re
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from image_geometry import thumbnail_image,content_image,fitted_rect
import os
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, Signal
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QPainterPath, QFont, QFontDatabase, QLinearGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QPushButton, QLabel, QWidget, QCheckBox,
                               QStyledItemDelegate, QListWidget, QAbstractItemView, QStyle)

PATHS = {
    'latex': '<path d="M7 3H15L20 8V21H4V3Z M14 3V9H20 M9 12L6 15L9 18 M15 12L18 15L15 18"/>',
    'word': '<path d="M7 3H15L20 8V21H4V3Z M14 3V9H20 M7 12L9 18L12 13L15 18L17 12"/>',
    'normalize': '<path d="M8 5H6L4 7V10L2 12L4 14V17L6 19H8 M16 5H18L20 7V10L22 12L20 14V17L18 19H16 M10 14L12 8L14 14 M10.5 12H13.5"/>',
    'library': '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><path d="M14 21V14H21V21Z"/>',
    'template': '<path d="M12 5C9 3 5 3 3 4V19C5 18 9 18 12 20C15 18 19 18 21 19V4C19 3 15 3 12 5V20 M6 8H9 M6 12H9 M15 8H18 M15 12H18"/>',
    'folder': '<path d="M3 7V5H9L12 8H21V20H3Z M3 9H21"/>',
    'image': '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8" cy="8" r="1.5"/><path d="M4 17L10 11L14 15L17 12L21 16"/>',
    'file': '<path d="M5 3H14L19 8V21H5Z M14 3V8H19 M8 12H16 M8 16H14"/>',
    'pdf': '<path d="M5 3H14L19 8V21H5Z M14 3V8H19 M8 17L12 10L16 17 M10 14H14"/>',
    'copy': '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V3H3V16H8"/>',
    'download': '<path d="M12 3V15 M7 10L12 15L17 10 M4 16V21H20V16"/>',
    'upload': '<path d="M12 17V5 M7 10L12 5L17 10 M4 16V21H20V16"/>',
    'plus': '<path d="M12 5V19 M5 12H19"/>',
    'close': '<path d="M6 6L18 18 M18 6L6 18"/>',
    'trash': '<path d="M3 6H21 M9 6V3H15V6 M6 6L7 21H17L18 6 M10 10V17 M14 10V17"/>',
    'search': '<circle cx="10" cy="10" r="6.5"/><path d="M15 15L21 21"/>',
    'refresh': '<path d="M20 9A8 8 0 1 0 20 15 M20 3V9H14"/>',
    'more': '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    'play': '<path d="M7 4L20 12L7 20Z"/>',
    'stop': '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    'check': '<path d="M4 12L9 17L20 6"/>',
    'settings': '<path d="M9 3H15L16 6L19 7L22 11L20 14V17L16 21H12L9 19H6L2 15V11L5 8V5Z"/><circle cx="12" cy="12" r="3"/>',
    'edit': '<path d="M14 5L19 10 M4 20L5 15L16 4A2 2 0 0 1 20 8L9 19Z"/>',
    'code': '<path d="M7 6L2 12L7 18 M17 6L22 12L17 18 M14 3L10 21"/>',
    'wand': '<path d="M4 20L17 7L20 10L7 23 M12 12L15 15 M7 3V7 M5 5H9 M18 1V5 M16 3H20 M20 16V20 M18 18H22"/>',
    'select': '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7 12L10 15L17 8"/>',
    'clear': '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 12H16"/>',
    'list': '<path d="M8 5H21 M8 12H21 M8 19H21 M3 5H4 M3 12H4 M3 19H4"/>',
    'compare': '<path d="M8 3V21 M16 3V21 M3 7L8 3L12 7 M12 17L16 21L21 17"/>',
    'geometry': '<path d="M12 3L3 20H21Z M6 15H10V20"/><circle cx="12" cy="3" r="1"/>',
}

APP_SVG = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs><linearGradient id="b" x2="1" y2="1"><stop stop-color="#204EAB"/><stop offset="1" stop-color="#122A60"/></linearGradient></defs><rect x="2" y="2" width="124" height="124" rx="29" fill="url(#b)"/><path d="M30 94V29M30 94H99" fill="none" stroke="#82B9F4" stroke-width="6" stroke-linecap="round"/><path d="M35 83C54 80 47 43 83 38" fill="none" stroke="#FFFFFF" stroke-width="10" stroke-linecap="round"/><path d="M78 32L90 44L105 23Q109 17 103 13Q97 10 94 15Z" fill="#FFE28B"/><circle cx="35" cy="83" r="6" fill="#FFE28B"/></svg>'''


def svg(name, color='#F0F5FF'):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            + PATHS.get(name, PATHS['file']) + '</svg>')


def raster_svg(source, size):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(source.encode()).render(painter)
    painter.end()
    return pix


@lru_cache(maxsize=192)
def icon(name, size=20):
    result = QIcon()
    for mode, color in ((QIcon.Normal, '#F0F5FF'), (QIcon.Active, '#FFE484'),
                        (QIcon.Selected, '#FFE484'), (QIcon.Disabled, '#92A7D9')):
        result.addPixmap(raster_svg(svg(name, color), size * 2), mode)
    return result


def application_icon():
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(raster_svg(APP_SVG, size))
    return result


def clean_label(text):
    text = re.sub('[\U0001F000-\U0001FAFF\u2600-\u27FF\uFE0F\u200D]', '', text)
    text = re.sub(r'^[\s◯↺①②③④⑤⑥■▶⏹☑☐]+', '', text).strip()
    return {'Save':'Lưu', 'Cancel':'Hủy', 'Close':'Đóng', 'Open':'Mở', 'OK':'Xong'}.get(text,text)


def configure_fonts(app):
    root=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for filename in ('segoeui.ttf','segoeuib.ttf','consola.ttf'):
        path=root/filename
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))
    app.setFont(QFont('Segoe UI',10))


def icon_for(text):
    text = text.lower()
    for words, name in (
        (('xóa', 'xoá'), 'trash'), (('bỏ chọn',), 'clear'), (('chọn tất', 'chọn nhiều'), 'select'),
        (('so sánh',), 'compare'), (('dừng',), 'stop'), (('bắt đầu', 'chuẩn hóa'), 'play'),
        (('cài đặt',), 'settings'), (('sao chép', 'copy'), 'copy'), (('mở file', 'chọn file', 'thư mục', 'folder'), 'folder'),
        (('tải', 'xuất', 'zip'), 'download'), (('nhập', 'macro'), 'upload'), (('lưu',), 'check'),
        (('thêm', 'mới'), 'plus'), (('thử lại', 'làm mới', 'tải lại'), 'refresh'),
        (('tìm',), 'search'), (('đóng', 'hủy'), 'close'), (('sửa', 'edit'), 'edit'),
        (('hình', 'ảnh'), 'image'), (('ai', 'quy tắc'), 'wand'), (('mẫu',), 'template')):
        if any(word in text for word in words):
            return name
    return 'file'


class DesignButton(QPushButton):
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.PointingHandCursor)
        self.toggled.connect(lambda _: self._update_icon(icon_for(self.text())))

    def setText(self, text):
        symbol=str(text).strip()
        if symbol in ('✕','×','✖'):
            self._glyph='close'
            text=''
        elif symbol=='+':
            self._glyph='plus'
            text=''
        text = clean_label(str(text))
        text = re.sub(r'(?<!&)&(?!&)', '&&', text)
        super().setText(text)
        self._update_icon(icon_for(text))

    def setObjectName(self, name):
        super().setObjectName(name)
        self._update_icon(icon_for(self.text()))

    def _update_icon(self, inferred):
        name=getattr(self,'_glyph',None) or inferred
        if self.objectName()=='primary' or (self.isCheckable() and self.isChecked() and self.objectName()!='navItem'):
            self.setIcon(QIcon(raster_svg(svg(name,'#092B40'),36)))
        else:
            self.setIcon(icon(name))


class DesignOption(QCheckBox):
    """Native checkbox behavior presented as a labeled, color-changing button."""
    def __init__(self, text='', parent=None):
        super().__init__(clean_label(text), parent)
        self.setObjectName('option')
        self.setCursor(Qt.PointingHandCursor)
        self.setIconSize(QSize(18,18))
        self.toggled.connect(self._update_icon)
        self._update_icon(self.isChecked())

    def _update_icon(self, checked):
        name=icon_for(self.text()) if self.text() else 'check'
        color='#1D3D8B' if checked else '#F0F5FF'
        self.setIcon(QIcon(raster_svg(svg(name,color),36)))


def polish(root):
    for widget in [root] + root.findChildren(QWidget):
        if isinstance(widget, QLabel):
            old = widget.styleSheet()
            if 'font-size:2' in old or 'font-size: 2' in old:
                widget.setObjectName('pageTitle')
            if 'background:#ffffff' not in old:
                widget.setStyleSheet('')
            if '<' not in widget.text():
                widget.setText(clean_label(widget.text()))
        elif isinstance(widget, QCheckBox):
            widget.setText(clean_label(widget.text()))
        elif isinstance(widget, QPushButton):
            if not isinstance(widget, DesignButton):
                widget.setText(clean_label(widget.text()))
                widget.setIcon(icon(icon_for(widget.text())))
                widget.setIconSize(QSize(18, 18))


COMPACT_CARD = 230


def card_actions(rect):
    if rect.width() < COMPACT_CARD:
        return [('delete',QRectF(rect.left()+7,rect.top()+7,38,25),'Xóa'),
                ('zip',QRectF(rect.right()-82,rect.top()+7,36,25),'ZIP'),
                ('edit',QRectF(rect.right()-43,rect.top()+7,36,25),'Edit')]
    return [('delete',QRectF(rect.left()+10,rect.top()+10,50,31),'Xóa'),
            ('zip',QRectF(rect.right()-112,rect.top()+10,46,31),'ZIP'),
            ('edit',QRectF(rect.right()-60,rect.top()+10,50,31),'Edit')]


def card_height(width):
    """Card height for a grid cell of the given width."""
    return 360 if width-12 >= COMPACT_CARD else int(width*0.8)+120


class FigureCardDelegate(QStyledItemDelegate):
    _CACHE_LIMIT = 600

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache = OrderedDict()

    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def _thumbnail(self, index, viewport, ratio):
        """Scaled preview pixmap, cached so scrolling does not reload or rescale images."""
        source_path=index.data(Qt.UserRole+1)
        stamp=index.data(Qt.UserRole+2)
        picture=index.data(Qt.DecorationRole)
        key=(source_path or id(picture), stamp, int(viewport.width()), int(viewport.height()), ratio)
        cached=self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key);return cached
        prepared=thumbnail_image(source_path) if source_path else None
        if (prepared is None or prepared.isNull()) and isinstance(picture, QIcon) and not picture.isNull():
            prepared=content_image(picture.pixmap(QSize(640,640)).toImage())
        if prepared is None or prepared.isNull():
            return None
        target=fitted_rect(prepared.size(),viewport)
        pixmap=QPixmap.fromImage(prepared.scaled(max(1,round(target.width()*ratio)),max(1,round(target.height()*ratio)),
                                                 Qt.KeepAspectRatio,Qt.SmoothTransformation))
        pixmap.setDevicePixelRatio(ratio)
        self._cache[key]=pixmap
        while len(self._cache)>self._CACHE_LIMIT:self._cache.popitem(last=False)
        return pixmap

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(6, 6, -6, -6)
        compact = rect.width() < COMPACT_CARD
        fig = index.data(Qt.UserRole) or {}
        selected = bool(option.state & QStyle.State_Selected)
        path = QPainterPath()
        path.addRoundedRect(rect, 13, 13)
        painter.fillPath(path, QColor('#DCE8FF' if selected else '#F8FAFF'))
        painter.setClipPath(path)
        text_height = 84 if compact else 115
        image_rect = QRectF(rect.x(), rect.y(), rect.width(), rect.height() - text_height)
        painter.fillRect(image_rect, QColor('#FFFFFF'))
        viewport=image_rect.adjusted(8,38,-8,-6) if compact else image_rect.adjusted(10,49,-10,-9)
        ratio=painter.device().devicePixelRatioF() if painter.device() else 1.0
        pixmap=self._thumbnail(index, viewport, ratio)
        if pixmap is not None:
            size=pixmap.deviceIndependentSize()
            painter.drawPixmap(QPointF(viewport.center().x()-size.width()/2, viewport.center().y()-size.height()/2), pixmap)
        else:
            pix = raster_svg(svg('geometry', '#7E95AA'), 42)
            painter.drawPixmap(int(viewport.center().x()-21), int(viewport.center().y()-30), pix)
            painter.setPen(QColor('#7B8EA0'))
            painter.setFont(QFont('Segoe UI', 8 if compact else 9))
            painter.drawText(QRectF(viewport.x(), viewport.center().y()+16, viewport.width(), 20), Qt.AlignCenter, 'Chưa có ảnh xem trước')
        painter.setClipping(False)
        for key,button_rect,label in card_actions(rect):
            protected=key=='delete' and bool(fig.get('_external'))
            painter.setPen(Qt.NoPen);painter.setBrush(QColor('#D6DDEA' if protected else '#3158B9'))
            painter.drawRoundedRect(button_rect,7,7)
            painter.setPen(QColor('#7B879C' if protected else ('#FFCDCD' if key=='delete' else '#FFFFFF')))
            painter.setFont(QFont('Segoe UI',8 if compact else 10,QFont.DemiBold))
            painter.drawText(button_rect,Qt.AlignCenter,label)
        name=str(fig.get('name','Hình chưa đặt tên'))
        description=str(fig.get('mo_ta') or fig.get('tu_khoa') or '')
        tag=str(fig.get('loai') or 'TikZ')
        left=rect.x()+(10 if compact else 14);inner=rect.width()-(20 if compact else 28)
        painter.setFont(QFont('Segoe UI', 9 if compact else 10, QFont.DemiBold))
        painter.setPen(QColor('#1F3570'))
        if compact:
            painter.drawText(QRectF(left, image_rect.bottom()+8, inner, 22), Qt.AlignLeft|Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(name, Qt.ElideRight, int(inner)))
        else:
            painter.drawText(QRectF(left, image_rect.bottom()+10, inner, 36), Qt.TextWordWrap, name[:65])
        painter.setFont(QFont('Segoe UI', 8))
        tag_width=min(inner, max(48, painter.fontMetrics().horizontalAdvance(tag)+18))
        badge=QRectF(left, image_rect.bottom()+(34 if compact else 51), tag_width, 21 if compact else 23)
        painter.setBrush(QColor('#E5EDFF'))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(badge, 5, 5)
        painter.setPen(QColor('#3158B9'))
        painter.drawText(badge, Qt.AlignCenter, tag)
        painter.setPen(QColor('#6377A1'))
        if compact:
            painter.drawText(QRectF(left,image_rect.bottom()+58,inner,20),Qt.AlignLeft|Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(description, Qt.ElideRight, int(inner)))
        else:
            painter.drawText(QRectF(left,image_rect.bottom()+82,inner,25),Qt.TextWordWrap,description[:85])
        if selected:
            painter.setBrush(QColor('#173E98'));painter.setPen(Qt.NoPen)
            if compact:
                badge=QRectF(rect.right()-34,image_rect.bottom()+33,24,23);painter.drawRoundedRect(badge,6,6)
                painter.drawPixmap(int(badge.left()+5),int(badge.top()+4),raster_svg(svg('check','#FFFFFF'),15))
            else:
                badge=QRectF(rect.right()-114,image_rect.bottom()+49,104,27)
                painter.drawRoundedRect(badge,7,7)
                painter.setPen(QColor('#FFFFFF'));painter.setFont(QFont('Segoe UI',10,QFont.Bold))
                painter.drawPixmap(int(badge.left()+8),int(badge.top()+6),raster_svg(svg('check','#FFFFFF'),15))
                painter.drawText(badge.adjusted(17,0,0,0),Qt.AlignCenter,'Đã chọn')
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor('#123B95' if selected else '#C9D9FF'), 4 if selected else 1))
        painter.drawRoundedRect(rect, 13, 13)
        painter.restore()


class FigureGallery(QListWidget):
    editRequested = Signal(dict)
    copyRequested = Signal(dict)
    zipRequested = Signal(dict)
    deleteRequested = Signal(dict)
    MIN_CARD = 150

    def __init__(self, parent=None):
        super().__init__(parent)
        self.columns = 7
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(190,154))
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSpacing(0)
        self.setItemDelegate(FigureCardDelegate(self))
        self.setGridSize(QSize(280, 360))
        self.setObjectName('figureGallery')
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.verticalScrollBar().setSingleStep(48)

    def set_columns(self, columns):
        self.columns = max(1, int(columns))
        self._layout_cards()

    def _layout_cards(self):
        width=max(self.MIN_CARD, self.viewport().width()-4)
        columns=max(1, min(self.columns, width//self.MIN_CARD))
        cell=width//columns
        size=QSize(cell, card_height(cell))
        if size!=self.gridSize():self.setGridSize(size)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_cards()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        item=self.itemAt(event.position().toPoint())
        if item is None or event.button() != Qt.LeftButton:
            return
        rect=self.visualItemRect(item).adjusted(6,6,-6,-6)
        pos=event.position().toPoint()
        for key,button_rect,_ in card_actions(QRectF(rect)):
            if button_rect.contains(pos):
                if key=='delete' and (item.data(Qt.UserRole) or {}).get('_external'):return
                signal={'edit':self.editRequested,'zip':self.zipRequested,'delete':self.deleteRequested}[key]
                signal.emit(item.data(Qt.UserRole));return



class MathSurface(QWidget):
    """Quiet, code-native geometry motifs over a royal blue canvas."""
    def paintEvent(self, event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        gradient=QLinearGradient(0,0,self.width(),self.height())
        gradient.setColorAt(0,QColor('#2043AE'))
        gradient.setColorAt(1,QColor('#3266DB'))
        painter.fillRect(self.rect(),gradient)
        painter.setPen(QPen(QColor(255,255,255,24),1.8))
        painter.setBrush(Qt.NoBrush)
        for x,y,size in ((.94,.14,105),(.77,.94,95),(.30,.05,70)):
            cx,cy=self.width()*x,self.height()*y
            path=QPainterPath();path.moveTo(cx-size*.6,cy+size*.4)
            path.lineTo(cx,cy-size*.65);path.lineTo(cx+size*.6,cy+size*.4);path.closeSubpath()
            path.moveTo(cx,cy-size*.65);path.lineTo(cx,cy+size*.4)
            painter.drawPath(path)
        painter.drawEllipse(QRectF(self.width()-170,self.height()-185,190,190))
        painter.drawLine(self.width()-165,self.height()-105,self.width()-20,self.height()-30)
        painter.end()


THEME = '''
QWidget { background: transparent; color: #F6F8FF; font-family: "Segoe UI"; font-size: 14px; }
QMainWindow { background: #2452C5; }
QDialog, QMessageBox { background: #234BBC; }
QWidget#sidebar { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1C3FA6,stop:1 #254EC0); border-right: 1px solid #5374CF; }
QWidget#topbar { background: rgba(20,52,151,75); border-bottom: 1px solid rgba(255,255,255,35); }
QFrame#card, QWidget#card { background: #F4F7FF; border: 1px solid #C8D7F8; border-radius: 13px; }
QWidget#card QLabel, QFrame#card QLabel { color: #243D78; }
QWidget#card QCheckBox, QFrame#card QCheckBox { color: #243D78; }
QLabel { background: transparent; border: none; }
QLabel#brand { font-size: 22px; font-weight: 800; letter-spacing: 1px; }
QLabel#pageTitle { font-size: 26px; font-weight: 700; color: #FFFFFF; }
QLabel#sectionTitle { font-size: 15px; font-weight: 650; }
QLabel#desc, QLabel#status { color: #D0DDFF; }
QWidget#card QLabel#desc { color: #6377A1; }
QLabel#navGroup { font-size: 11px; font-weight: 700; color: #BACFFB; letter-spacing: 1px; }
QLabel#badge { background: #436BCC; color: #FFFFFF; border: 1px solid #6688DD; border-radius: 10px; padding: 4px 10px; }
QPushButton { background: #315ABD; color: #FFFFFF; border: 1px solid #6B8BDE; border-radius: 8px; padding: 9px 13px; min-height: 19px; }
QPushButton:hover { background: #416ED3; border-color: #BDD1FF; }
QPushButton:pressed { background: #20469E; }
QPushButton:checked { background: #FFE484; color: #1D3D8B; border-color: #FFE484; }
QPushButton:disabled { color: #CAD4EA; background: #6F88BD; border-color: #8299C8; }
QPushButton#primary { background: #FFE484; color: #1D3D8B; font-weight: 700; border-color: #FFE484; }
QPushButton#primary:hover { background: #FFEDAD; border-color: #FFEDAD; }
QPushButton#primary:disabled { background: #C3BC94; color: #53668F; border-color: #C3BC94; }
QPushButton#navItem { text-align: left; background: transparent; border: 1px solid transparent; padding: 12px 13px; font-weight: 550; }
QPushButton#navItem:hover { background: #345CC2; }
QPushButton#navItem:checked { background: #426BCD; color: #FFFFFF; border: 1px solid #6D8FE2; }
QPushButton#iconButton { padding: 7px; min-width: 22px; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #FFFFFF; color: #233A6D; border: 1px solid #BCCDEF; border-radius: 8px; padding: 9px; selection-background-color: #C4D8FF; selection-color: #142E64; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: #E9BD42; }
QLineEdit:read-only { color: #6377A1; }
QPlainTextEdit { font-family: "Consolas"; font-size: 14px; padding: 12px; }
QComboBox { padding-right: 25px; min-height: 20px; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url(__CHEVRON__); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: #FFFFFF; color: #233A6D; border: 1px solid #BCCDEF; selection-background-color: #D7E4FF; selection-color: #1F3F88; }
QCheckBox { spacing: 8px; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; background: #EFF4FF; border: 1px solid #A6BCEB; }
QCheckBox::indicator:checked { background: #FFE484; border-color: #FFE484; image: url(__CHECK__); }
QCheckBox#option { background: #315ABD; color: #FFFFFF; border: 1px solid #6B8BDE; border-radius: 8px; padding: 9px 13px; min-height: 19px; spacing: 6px; }
QCheckBox#option:hover { background: #416ED3; border-color: #BDD1FF; }
QCheckBox#option:checked { background: #FFE484; color: #1D3D8B; border-color: #FFE484; }
QCheckBox#option:disabled { background: #6F88BD; color: #CAD4EA; }
QCheckBox#option::indicator { width: 0px; height: 0px; border: none; background: transparent; image: none; }
QProgressBar { background: #6484D3; border: none; border-radius: 3px; height: 6px; max-height: 6px; color: transparent; }
QProgressBar::chunk { background: #FFE484; border-radius: 3px; }
QListWidget, QTableWidget { background: #F8FAFF; color: #233A6D; border: 1px solid #C8D7F8; border-radius: 10px; outline: none; }
QListWidget#figureGallery { background: transparent; border: none; }
QListWidget::item { padding: 7px; border-radius: 6px; }
QListWidget#figureGallery::item { padding: 0px; }
QListWidget::item:selected, QTableWidget::item:selected { background: #CDDEFF; color: #1E3D83; }
QListWidget#figureGallery::item:selected { background: transparent; }
QHeaderView::section { background: #E1EBFF; color: #2A4788; border: none; padding: 11px; font-weight: 600; }
QTableWidget { gridline-color: #DAE4F8; }
QTabWidget::pane { border: 1px solid #6B8BDE; border-radius: 9px; }
QTabBar::tab { background: #315ABD; padding: 10px 16px; color: #D0DDFF; border: none; }
QTabBar::tab:selected { background: #426BCD; color: #FFE484; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #91A9E3; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: #91A9E3; border-radius: 4px; }
QMenu { background: #254CB0; border: 1px solid #8CA8ED; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 9px 20px 9px 10px; border-radius: 5px; }
QMenu::item:selected { background: #466FD0; }
QToolTip { background: #FFFFFF; color: #243D78; border: 1px solid #A6BCEB; padding: 7px; }
QSplitter::handle { background: transparent; }
'''



def stylesheet(asset_dir):
    return THEME.replace('__CHEVRON__', (asset_dir/'chevron.svg').as_posix()).replace('__CHECK__', (asset_dir/'check.svg').as_posix())
