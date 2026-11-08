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
    m.MainWindow._first_run_hint = lambda self: None
    window = m.MainWindow()
    window.show()
    app.processEvents()
    result = {'tabs': window.tabs.count(), 'visible': window.isVisible()}
    window.grab().save(str(report.with_suffix('.png')))
    m.QTimer.singleShot(100, window.close)
    m.QTimer.singleShot(5000, app.quit)
    app.exec()
    result['closed'] = not window.isVisible()
    result['passed'] = result['tabs'] == 4 and result['visible'] and result['closed']
    report.write_text(json.dumps(result, indent=2), encoding='utf-8')
    return 0 if result['passed'] else 1
