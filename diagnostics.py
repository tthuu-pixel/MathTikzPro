"""Isolated packaged-build smoke check; never reads the user's saved data."""
import json
import os
from pathlib import Path


def run(app_module, report_file):
    m = app_module
    report = Path(report_file).resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    data = report.parent / 'diagnostics-data'
    replacements = {
        'APP_DIR': data, 'PROGRESS_DIR': data/'progress', 'THUMB_DIR': data/'thumbs',
        'CFG_FILE': data/'config.json', 'LIB_FILE': data/'user_library.json',
        'TZ_CFG_FILE': data/'tikz_config.json', 'MAU_FILE': data/'mauloigiai.json',
        'BADFIG_FILE': data/'hinh_loi.json',
    }
    for name, path in replacements.items():
        setattr(m, name, str(path))
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    m.ensure_dirs()
    app = m.QApplication([])
    from PySide6.QtGui import QFontDatabase
    font_root = Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'
    for filename in ('segoeui.ttf', 'segoeuib.ttf', 'consola.ttf'):
        font_file = font_root/filename
        if font_file.exists():
            QFontDatabase.addApplicationFont(str(font_file))
    app.setStyle('Fusion')
    app.setFont(m.QFont('Segoe UI', 10))
    m.apply_dark_palette(app)
    app.setStyleSheet(m.QSS)
    app.setWindowIcon(m.application_icon())
    m.MainWindow._first_run_hint = lambda self: None
    window = m.MainWindow()
    window.show()
    app.processEvents()
    window.navigate(7)
    window.panel_a2.tabs.setCurrentIndex(1)
    app.processEvents()
    result = {'a2tex_tabs':window.panel_a2.tabs.count(),'a2tex_tools':window.panel_a2.tikz_grid.count(),'sections': window.pages.count(), 'navigation_items': len(window.nav_buttons),
              'filter_removed': not hasattr(window, 'panel_fl'), 'visible': window.isVisible()}
    window.grab().save(str(report.with_suffix('.png')))
    m.QTimer.singleShot(100, window.close)
    m.QTimer.singleShot(5000, app.quit)
    app.exec()
    result['closed'] = not window.isVisible()
    result['passed'] = (result['sections'] == 4 and result['navigation_items'] == 8
                        and result['a2tex_tabs']==5 and result['a2tex_tools']==63
                        and result['filter_removed'] and result['visible'] and result['closed'])
    report.write_text(json.dumps(result, indent=2), encoding='utf-8')
    return 0 if result['passed'] else 1
