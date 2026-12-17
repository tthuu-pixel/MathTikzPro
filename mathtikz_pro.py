# -*- coding: utf-8 -*-
"""
MathTikzPro — Mr.Huu
====================
Bộ công cụ cho giáo viên Toán, gồm 4 tab (chuyển đổi, TikZ, lọc câu, code mẫu):

TAB 1 — MathConvert Pro (chuyển đổi & chuẩn hóa tài liệu):
  1. PDF  → LaTeX   (tách từng trang, chuẩn hóa theo bộ quy tắc LaTeX)
  2. Word → LaTeX   (tự chuyển MathType/OMML sang TeX rồi chuẩn hóa)
  3. PDF  → Word    (chuẩn hóa theo bộ quy tắc Word, ký hiệu ${...}$)
  4. Làm đẹp Word   (chuẩn hóa nội dung Word có sẵn)
  • Hình học/biểu đồ trong tài liệu được vẽ lại bằng TikZ theo bộ mẫu chuẩn
  • Quy tắc bổ sung dạng danh sách (thêm/sửa/xóa/bật-tắt), lưu JSON
  • API: Gemini / Claude / ChatGPT — mỗi bên tối đa 10 key, tự xoay vòng key

TAB 2 — TikZ Manager (ngân hàng hình toán thực tế):
  • Thư viện hình TikZ trong JSON, tìm kiếm/lọc, tìm theo ngữ nghĩa bằng AI
  • Soạn code TikZ, F5 render xem trước (pdflatex + poppler/ghostscript)
  • Thêm hình, tạo hình từ đề bài bằng AI, nhập macro, tạo thumbnail
  • Quét folder .tex: trích mọi khối tikzpicture, phát hiện trùng, phân loại

API dùng chung cho cả hai tab — chỉ cần nhập key một lần ở tab MathConvert Pro.

Yêu cầu:
  pip install PySide6 requests pypdf python-docx
  (Tab TikZ cần máy đã cài MiKTeX/TeX Live để render hình.)

Chạy:  python mathtikz_pro.py
"""

import base64
from app_core import (mask_tex_comments, structured_chunks, fingerprint,
                      natural_page_key, parse_boolean, protect_keys)
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import uuid
import xml.etree.ElementTree as ET


def _fatal_msgbox(title, msg):
    """Hiện hộp thoại lỗi ngay cả khi Qt chưa nạp được."""
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, title, 0x10)
            return
    except Exception:
        pass
    try:
        import tkinter
        from tkinter import messagebox
        r = tkinter.Tk(); r.withdraw()
        messagebox.showerror(title, msg)
        r.destroy()
    except Exception:
        print(f"\n=== {title} ===\n{msg}\n")


try:
    from PySide6.QtCore import (Qt, QThread, Signal, QSize, QTimer,
                                QRegularExpression, QEventLoop)
    from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QKeySequence,
                               QPalette, QPixmap, QShortcut, QSyntaxHighlighter,
                               QTextCharFormat, QGuiApplication)
    from PySide6.QtWidgets import (
        QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog,
        QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
        QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
        QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
        QProgressBar, QProgressDialog, QPushButton, QScrollArea, QSpinBox,
        QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget,
        QVBoxLayout, QWidget)
except ImportError as e:
    if getattr(sys, "frozen", False):
        _fatal_msgbox(
            "MathTikzPro — lỗi khởi động",
            "Không nạp được thư viện Qt đi kèm bộ cài. "
            "Hãy tải và chạy lại bộ cài mới nhất từ GitHub Releases.\n\n"
            f"Chi tiết lỗi: {e}",
        )
        sys.exit(1)
    _fatal_msgbox(
        "MathTikzPro — thiếu thư viện",
        "Chưa cài được PySide6 (giao diện Qt).\n\n"
        "Mở Command Prompt (cmd) và chạy:\n\n"
        "    pip install PySide6 requests pypdf python-docx\n\n"
        "Nếu máy có nhiều bản Python, dùng:\n"
        "    py -m pip install PySide6 requests pypdf python-docx\n\n"
        f"Chi tiết lỗi: {e}")
    sys.exit(1)

try:
    import requests
except ImportError:
    requests = None

try:
    import PIL
    PIL.__version__
except ImportError:
    pass
except AttributeError:
    # A stale PIL folder left by an older install is not a usable Pillow; hide it so pypdf starts.
    sys.modules["PIL"] = None

try:
    from pypdf import PdfReader, PdfWriter
except Exception:
    PdfReader = PdfWriter = None

try:
    import docx as _pydocx
except ImportError:
    _pydocx = None


# Keep workers alive through QThread.finished, including workers owned by dialogs.
_RUNNING_THREADS = set()


class ManagedThread(QThread):
    def start(self, *args, **kwargs):
        _RUNNING_THREADS.add(self)
        self.finished.connect(self._release_reference)
        try:
            super().start(*args, **kwargs)
        except BaseException:
            _RUNNING_THREADS.discard(self)
            raise

    def _release_reference(self):
        _RUNNING_THREADS.discard(self)


class BackgroundCall(ManagedThread):
    status = Signal(str)

    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.cancelled = threading.Event()
        self.value = None
        self.error = None

    def request_stop(self):
        self.cancelled.set()

    def run(self):
        try:
            self.value = self.operation(self.cancelled.is_set, self.status.emit)
        except BaseException as exc:
            self.error = exc


def gui_background_call(operation):
    """Run network work outside the GUI; retain a cancelled request until it exits."""
    dialog = QProgressDialog("Đang liên hệ AI...", "Dừng", 0, 0,
                             QApplication.activeModalWidget() or QApplication.activeWindow())
    dialog.setWindowModality(Qt.ApplicationModal)
    dialog.setMinimumDuration(0)
    worker = BackgroundCall(operation)
    loop = QEventLoop()
    worker.status.connect(dialog.setLabelText)
    worker.finished.connect(loop.quit)
    dialog.canceled.connect(worker.request_stop)
    dialog.canceled.connect(loop.quit)
    dialog.show()
    worker.start()
    if worker.isRunning():
        loop.exec()
    dialog.canceled.disconnect()
    dialog.close()
    dialog.deleteLater()
    if worker.cancelled.is_set():
        raise StopRequested("Đã dừng theo yêu cầu.")
    if worker.error is not None:
        raise worker.error
    return worker.value


from pathlib import Path
from types import SimpleNamespace
from ui_design import DesignButton, DesignOption, raster_svg, svg, icon, application_icon, polish, stylesheet, configure_fonts
import ui_layout
from skill_rules import read_rule, NORMALIZATION_POLICY, SOLUTION_POLICY, WORD_NORMALIZATION_POLICY
from figure_io import atomic_bytes, archive_bytes
from tex_dependencies import dependencies as complete_dependencies, render_dependencies
from external_library import DEFAULT_ROOT as DEFAULT_EXTERNAL_ROOT, read_folder as read_external_folder, search_text, write_figures as write_kho_figures, broken_rows as kho_broken_rows, prune_broken as prune_kho
QPushButton = DesignButton
QCheckBox = DesignOption


def ui_api():
    return SimpleNamespace(**globals())


def resource_dir():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


APP_VERSION = "0.4.5"
APP_NAME = f"MathTikzPro {APP_VERSION} — Mr.Huu"
APP_DIR = os.path.join(os.path.expanduser("~"), ".mathtikz_pro")


def program_dir():
    """Thư mục chứa chương trình (cạnh file .py, hoặc cạnh .exe nếu đóng gói)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.path.abspath(os.getcwd())


# --- dữ liệu tab MathConvert Pro ---
CFG_FILE = os.path.join(APP_DIR, "config.json")
PROGRESS_DIR = os.path.join(APP_DIR, "progress")

# --- dữ liệu tab TikZ Manager ---
LIB_FILE = os.path.join(APP_DIR, "user_library.json")
TZ_CFG_FILE = os.path.join(APP_DIR, "tikz_config.json")
THUMB_DIR = os.path.join(APP_DIR, "thumbs")

# --- thư mục của hai app cũ (để chuyển dữ liệu sang lần đầu chạy) ---
OLD_MC_DIR = os.path.join(os.path.expanduser("~"), ".mathconvert_pro")
OLD_TZ_DIR = os.path.join(os.path.expanduser("~"), ".tikz_manager")


def ensure_dirs():
    os.makedirs(APP_DIR, exist_ok=True)
    os.makedirs(PROGRESS_DIR, exist_ok=True)
    os.makedirs(THUMB_DIR, exist_ok=True)


def _copy_if_absent(src, dst):
    try:
        if os.path.exists(src) and not os.path.exists(dst):
            shutil.copy2(src, dst)
            return True
    except Exception:
        pass
    return False


def migrate_old_data():
    """Lần đầu chạy: mang cấu hình + thư viện hình từ 2 app cũ sang."""
    ensure_dirs()
    _copy_if_absent(os.path.join(OLD_MC_DIR, "config.json"), CFG_FILE)
    _copy_if_absent(os.path.join(OLD_TZ_DIR, "user_library.json"), LIB_FILE)
    old_tz_cfg = os.path.join(OLD_TZ_DIR, "config.json")
    first_tz = _copy_if_absent(old_tz_cfg, TZ_CFG_FILE)
    # thumbnail cũ
    try:
        old_thumbs = os.path.join(OLD_TZ_DIR, "thumbs")
        if os.path.isdir(old_thumbs) and not os.listdir(THUMB_DIR):
            for f in os.listdir(old_thumbs):
                _copy_if_absent(os.path.join(old_thumbs, f),
                                os.path.join(THUMB_DIR, f))
    except Exception:
        pass
    # key API cũ của TikZ Manager -> kho key dùng chung, nếu chưa có key nào
    if first_tz:
        try:
            with open(TZ_CFG_FILE, "r", encoding="utf-8") as f:
                old = json.load(f)
            key = (old.get("api_key") or "").strip()
            prov = old.get("api_provider", "anthropic")
            if key and prov in ("anthropic", "gemini"):
                cfg = load_cfg()
                if not cfg["providers"][prov]["api_keys"]:
                    cfg["providers"][prov]["api_keys"] = [key]
                    if not any(cfg["providers"][p]["api_keys"]
                               for p in cfg["providers"] if p != prov):
                        cfg["provider"] = prov
                    save_cfg(cfg)
            for k in ("api_key", "api_provider", "api_model"):
                old.pop(k, None)
            with open(TZ_CFG_FILE, "w", encoding="utf-8") as f:
                json.dump(old, f, ensure_ascii=False, indent=2)
        except Exception:
            pass


# Các nhà cung cấp API được hỗ trợ
PROVIDERS = {'gemini': {'name': 'Gemini (Google)',
            'base_url': 'https://generativelanguage.googleapis.com',
            'models': [''],
            'key_hint': 'Lấy key tại <a href="https://aistudio.google.com/apikey">Google AI '
                        'Studio</a>. Nhập key rồi tải danh sách model khả dụng. Hạn mức và chi phí '
                        'phụ thuộc tài khoản và model.'},
 'anthropic': {'name': 'Claude (Anthropic)',
               'base_url': 'https://api.anthropic.com',
               'models': [''],
               'key_hint': 'Lấy key tại: <a '
                           'href="https://console.anthropic.com/">console.anthropic.com</a> (mục '
                           'API Keys). Base URL mặc định là máy chủ chính thức của Anthropic — có '
                           'thể sửa để dùng dịch vụ tương thích Anthropic khác (ví dụ DeepSeek: '
                           'https://api.deepseek.com/anthropic).<br>Nhập key rồi bấm <b>Tải model '
                           'khả dụng</b> hoặc nhập đúng tên model của dịch vụ. Quyền truy cập và '
                           'hạn mức phụ thuộc tài khoản.'},
 'openai': {'name': 'ChatGPT (OpenAI)',
            'base_url': 'https://api.openai.com',
            'models': [''],
            'key_hint': 'Lấy key tại: <a '
                        'href="https://platform.openai.com/api-keys">platform.openai.com/api-keys</a>. '
                        'Base URL mặc định là máy chủ chính thức của OpenAI — có thể sửa để dùng '
                        'dịch vụ tương thích OpenAI khác.<br>Nhập key rồi bấm <b>Tải model khả '
                        'dụng</b> hoặc nhập đúng tên model của dịch vụ. Quyền truy cập và hạn mức '
                        'phụ thuộc tài khoản.'},
 'deepseek': {'name': 'DeepSeek',
              'base_url': 'https://api.deepseek.com',
              'models': [''],
              'key_hint': 'Lấy key tại: <a '
                          'href="https://platform.deepseek.com/">platform.deepseek.com</a>. Base '
                          'URL này dùng <b>định dạng OpenAI</b>. Nếu muốn dùng <b>định dạng '
                          'Anthropic</b>, hãy chọn nhà cung cấp "Claude (Anthropic)" và sửa Base '
                          'URL thành https://api.deepseek.com/anthropic (model vẫn là '
                          'deepseek-v4-flash / deepseek-v4-pro).<br>Nhập key rồi bấm <b>Tải model '
                          'khả dụng</b> hoặc nhập đúng tên model của dịch vụ. Quyền truy cập và '
                          'hạn mức phụ thuộc tài khoản.'}}

MAX_KEYS = 10

DEFAULT_CFG = {
    "provider": "gemini",
    "providers": {
        pid: {"api_keys": [], "base_url": p["base_url"], "model": p["models"][0]}
        for pid, p in PROVIDERS.items()
    },
    "temperature": 0.1,
    "max_output_tokens": 65536,
    "retries": 4,
    "timeout": 300,
    "wait_between_pages": 6.0,
    "chunk_chars": 9000,
    "auto_word2pdf": True,
    "word_pdf_timeout": 180,
    "custom_rules": [],   # [{"id","group":"latex"/"word","text","enabled"}]
    "beautify_latex_rules": "",   # quy tắc riêng cho trang Làm đẹp code LaTeX
    "beautify_word_rules": "",    # quy tắc riêng cho trang Làm đẹp code Word
}


def _norm_keys(value):
    """Chuẩn hóa danh sách key: bỏ rỗng, bỏ trùng, tối đa MAX_KEYS."""
    if isinstance(value, str):
        value = [value]
    out = []
    if not isinstance(value, (list, tuple)):
        return []
    for k in (value or []):
        if not isinstance(k, str):
            continue
        k = k.strip()
        if k and k not in out:
            out.append(k)
    return out[:MAX_KEYS]


def load_cfg():
    ensure_dirs()
    cfg = json.loads(json.dumps(DEFAULT_CFG))  # bản sao sâu
    try:
        with open(CFG_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"Không đọc được cấu hình {CFG_FILE}. Tệp được giữ nguyên: {exc}") from exc
    if not isinstance(saved, dict):
        raise ValueError(f"Cấu hình {CFG_FILE} phải là một đối tượng JSON.")
    if "providers" in saved and not isinstance(saved["providers"], dict):
        raise ValueError("Danh sách nhà cung cấp trong cấu hình không hợp lệ.")
    # Di trú config bản rất cũ (chỉ có api_key/model của Gemini ở gốc)
    if "providers" not in saved and saved.get("api_key"):
        cfg["providers"]["gemini"]["api_keys"] = _norm_keys(saved["api_key"])
        if saved.get("model"):
            cfg["providers"]["gemini"]["model"] = saved["model"]
    for k, v in saved.items():
        if k == "providers" and isinstance(v, dict):
            for pid, pv in v.items():
                if pid not in cfg["providers"] or not isinstance(pv, dict):
                    continue
                pv = dict(pv)
                # Di trú bản một-key sang danh sách nhiều key
                protected = pv.pop("api_keys_protected", None)
                if protected:
                    try:
                        pv["api_keys"] = protect_keys(protected, decrypt=True)
                    except Exception as exc:
                        raise ValueError("Không giải mã được API key trên tài khoản Windows này. "
                                         "Cấu hình gốc được giữ nguyên.") from exc
                keys = pv.pop("api_keys", None)
                one = pv.pop("api_key", None)
                merged = _norm_keys(keys) or _norm_keys(one)
                cfg["providers"][pid].update(pv)
                cfg["providers"][pid]["api_keys"] = merged
        elif k not in ("api_key", "model"):
            cfg[k] = v
    # Di trú: đưa base URL / model của bản cũ về mặc định chính thức
    for pid, pv in cfg["providers"].items():
        for field in ("base_url", "model"):
            if not isinstance(pv.get(field), str) or not pv[field].strip():
                pv[field] = PROVIDERS[pid][field] if field == "base_url" else PROVIDERS[pid]["models"][0]
        base = pv["base_url"].strip()
        if "nghimmo" in base:
            pv["base_url"] = PROVIDERS[pid]["base_url"]
        mdl = (pv.get("model") or "").strip()
        if mdl.startswith("nghi/"):
            plain = mdl.split("/", 1)[1]
            pv["model"] = (plain if plain in PROVIDERS[pid]["models"]
                           else PROVIDERS[pid]["models"][0])
    if cfg.get("provider") not in PROVIDERS:
        cfg["provider"] = "gemini"
    for field, lo, hi in (("temperature", 0, 2), ("max_output_tokens", 256, 131072),
                          ("timeout", 5, 600), ("retries", 1, 10),
                          ("wait_between_pages", 0, 120), ("chunk_chars", 500, 100000),
                          ("word_pdf_timeout", 10, 600)):
        try:
            number = float(cfg[field])
            if not lo <= number <= hi:
                raise ValueError()
            cfg[field] = number if field in ("temperature", "wait_between_pages") else int(number)
        except (TypeError, ValueError):
            cfg[field] = DEFAULT_CFG[field]
    if not isinstance(cfg.get("custom_rules"), list):
        cfg["custom_rules"] = []
    cfg["custom_rules"] = [rule for rule in cfg["custom_rules"] if isinstance(rule, dict)]
    return cfg


def active_provider(cfg):
    """Trả về (mã nhà cung cấp, cấu hình riêng của nhà cung cấp đó)."""
    pid = cfg.get("provider", "gemini")
    if pid not in PROVIDERS:
        pid = "gemini"
    pcfg = dict(PROVIDERS[pid])
    pcfg.update(cfg.get("providers", {}).get(pid, {}))
    pcfg["api_keys"] = _norm_keys(pcfg.get("api_keys"))
    return pid, pcfg


def provider_keys(cfg):
    """Danh sách key hợp lệ của nhà cung cấp đang chọn."""
    return active_provider(cfg)[1]["api_keys"]


def validate_api_base(base):
    from urllib.parse import urlparse
    parsed = urlparse(base)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ApiError("Địa chỉ API không hợp lệ; không đặt key hoặc tham số trong địa chỉ.")
    if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
        raise ApiError("Địa chỉ API cần dùng HTTPS; HTTP chỉ dùng cho máy cục bộ.")


def available_models(pid, provider):
    base = provider["base_url"].rstrip("/")
    validate_api_base(base)
    keys = _norm_keys(provider.get("api_keys"))
    if not keys:
        raise ApiError("Nhập API key trước khi tải danh sách model.")
    if requests is None:
        raise ApiError("Thiếu thư viện requests.")
    if pid == "gemini":
        url = base + ("/models" if base.endswith("/v1beta") else "/v1beta/models")
        headers = {"x-goog-api-key": keys[0]}
        params = {"pageSize": 1000}
    else:
        url = base + ("/models" if base.endswith("/v1") else "/v1/models")
        headers = ({"x-api-key": keys[0], "anthropic-version": "2023-06-01"}
                   if pid == "anthropic" else {"Authorization": "Bearer " + keys[0]})
        params = {"limit": 1000} if pid == "anthropic" else {}
    response = requests.get(url, headers=headers, params=params, timeout=(10, 45))
    if response.status_code != 200:
        raise ApiError(f"Không tải được danh sách model (HTTP {response.status_code}). Có thể nhập tên model trực tiếp.")
    payload = response.json()
    rows = payload.get("models" if pid == "gemini" else "data", [])
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if pid == "gemini" and "generateContent" not in row.get("supportedGenerationMethods", []):
            continue
        name = row.get("name" if pid == "gemini" else "id")
        if isinstance(name, str):
            result.append(name.removeprefix("models/"))
    if not result:
        raise ApiError("Máy chủ không trả model khả dụng. Có thể nhập tên model trực tiếp.")
    return list(dict.fromkeys(result))


def atomic_save_json(path, data, indent=2):
    """Publish a complete JSON file; leave the previous file intact on failure."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mathtikz-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def save_cfg(cfg):
    ensure_dirs()
    stored = json.loads(json.dumps(cfg))
    if os.name == "nt":
        for provider in stored.get("providers", {}).values():
            keys = _norm_keys(provider.pop("api_keys", []))
            provider.pop("api_key", None)
            provider["api_keys_protected"] = protect_keys(keys) if keys else ""
    atomic_save_json(CFG_FILE, stored)


# ============================================================================
#  BỘ QUY TẮC GỐC — CHUẨN HÓA LATEX (dùng cho PDF → LaTeX, Word → LaTeX)
# ============================================================================

LATEX_RULES = NORMALIZATION_POLICY + "\n" + read_rule("normalization.md")


# ============================================================================
#  BỘ QUY TẮC GỐC — CHUẨN HÓA WORD (dùng cho PDF → Word, Làm đẹp Word)
# ============================================================================

WORD_RULES = r"""Bạn là chuyên gia chuẩn hóa văn bản Toán THCS/THPT để dán vào Word (dạng mã có thể chuyển thành công thức MathType). Khi nhận nội dung, hãy chuyển đổi và chuẩn hóa theo toàn bộ quy tắc dưới đây.

I. NGUYÊN TẮC CHUNG
1. Không tự ý thay đổi nội dung đề. Không thêm hoặc bớt dữ kiện khi chuẩn hóa.
2. Giữ nguyên thứ tự các bài, câu hỏi, ý hỏi, phương án và lời giải.
3. Chỉ chuẩn hóa cú pháp và trình bày theo các quy tắc bên dưới.

II. CHUẨN HÓA KÝ HIỆU
1. Toàn bộ ký hiệu toán học đặt trong ${...}$
2. Không dùng $...$ đơn thuần, không dùng $$...$$, không dùng \[...\]
3. Không dùng: \mathbf , \mathrm , \text , aligned , array , cases
4. Không in đậm các chữ: Bài, Câu, Ví dụ, Bài tập,...
5. Không để dòng trắng thừa. Xuống hàng hợp lí.
6. Góc viết: ${60^\circ}$
7. Phần trăm: ${20%}$
8. Đơn vị đặt ngoài: ${12}$ cm , ${35}$ m , ${25}$ kg
9. Tam giác: ${\Delta ABC}$
10. Các điểm tách riêng từng cặp: ${A}$, ${B}$, ${C}$
11. Dấu "⇒" đổi thành chữ: Suy ra
12. Không dùng \begin{aligned}
13. Phân số dùng \frac trong ${...}$: ${\frac{a}{b}}$
14. Số lớn (từ hàng nghìn) phân cách bằng \  (gạch chéo ngược + khoảng trắng):
$12345$ → $12\ 345$
$100000$ → $100\ 000$
15. Số thập phân dùng dấu phẩy: ${2,5}$

III. THỐNG NHẤT TRÌNH BÀY LỜI GIẢI
1. Không có dòng trắng giữa các bước giải.
2. Sau mỗi câu kết luận đều ghi: Vậy...
3. Khi chứng minh:
Xét ...
Ta có:
...
Suy ra...
4. Khi dùng Thalès:
Xét ${\Delta ...}$
Ta có:
...
Theo định lí Thalès...
5. Khi dùng Thalès đảo:
Xét ${\Delta ...}$
Ta có:
...
Theo định lí Thalès đảo...
6. Khi dùng tam giác đồng dạng:
Xét ...
Ta có:
...
Suy ra ...
7. Không viết lan man. Không nhắc lại giả thiết nhiều lần.
8. Không sử dụng kí hiệu lạ. Không dùng dấu đầu dòng trong lời giải nếu không cần thiết.

IV. HÌNH ẢNH VÀ BIỂU ĐỒ
1. Nếu tài liệu có hình vẽ hình học hoặc biểu đồ, KHÔNG vẽ TikZ (Word không biên dịch TikZ).
2. Thay vào đó chèn một dòng mô tả ngắn dạng: [HÌNH: mô tả ngắn gọn hình vẽ/biểu đồ và số liệu chính]
3. Nếu biểu đồ có bảng số liệu đọc được, ghi lại đầy đủ số liệu dưới dạng bảng chữ.

V. LƯU Ý CUỐI
1. Giữ nguyên 100% nội dung toán học gốc.
2. Trình bày sạch, gọn, thống nhất từ đầu tới cuối tài liệu.
3. Toàn bộ ký hiệu toán trong ${...}$, tuyệt đối không sót ký hiệu nằm ngoài.
"""


# ============================================================================
#  QUY TẮC VẼ HÌNH HỌC TIKZ (PROMT_VẼ_HÌNH)
# ============================================================================

GEOMETRY_TIKZ_RULES = read_rule("geometry.md")


# ============================================================================
#  QUY TẮC VẼ BIỂU ĐỒ TIKZ (cột đơn / cột ghép / 1-2 đường / tròn)
# ============================================================================

CHART_TIKZ_RULES = read_rule("charts.md")

# ============================================================================
#  GHÉP PROMPT (quy tắc gốc + quy tắc bổ sung của người dùng)
# ============================================================================

def custom_rules_text(cfg, group):
    """Lấy các quy tắc bổ sung đang bật thuộc nhóm 'latex' hoặc 'word'."""
    lines = []
    for r in cfg.get("custom_rules", []):
        if r.get("group") == group and r.get("enabled", True):
            t = (r.get("text") or "").strip()
            if t:
                lines.append(t)
    if not lines:
        return ""
    out = ["", "=" * 40,
           "QUY TẮC BỔ SUNG CỦA NGƯỜI DÙNG (ƯU TIÊN CAO NHẤT — nếu mâu thuẫn "
           "với quy tắc gốc ở trên thì LÀM THEO các quy tắc bổ sung này):",
           "=" * 40]
    for i, t in enumerate(lines, 1):
        out.append(f"{i}. {t}")
    return "\n".join(out)


def build_system_prompt(cfg, task):
    """task: pdf2latex | word2latex | pdf2word | beautyword | img2latex | img2word"""
    if task in ("pdf2latex", "word2latex", "img2latex"):
        parts = [LATEX_RULES, GEOMETRY_TIKZ_RULES, CHART_TIKZ_RULES,
                 custom_rules_text(cfg, "latex")]
    else:
        parts = [WORD_NORMALIZATION_POLICY, WORD_RULES, custom_rules_text(cfg, "word")]
    # quy tắc riêng của trang Làm đẹp Word (gõ thẳng trên trang, tự lưu)
    if task == "beautyword":
        rr = (cfg.get("beautify_word_rules") or "").strip()
        if rr:
            parts.append("\n" + "=" * 40 +
                         "\nQUY TẮC BỔ SUNG CỦA NGƯỜI DÙNG (ƯU TIÊN CAO NHẤT):\n"
                         + "=" * 40 + "\n" + rr)
    parts.append(
        "\nQUY ĐỊNH ĐẦU RA: Chỉ xuất nội dung kết quả thuần túy, không lời dẫn, "
        "không giải thích, không bọc trong ``` hay ```latex. Không để dòng trống "
        "trong kết quả.")
    return "\n".join(p for p in parts if p)


PAGE_INSTRUCTION = (
    "Đây là trang {page}/{total} của một tài liệu Toán. Hãy đọc TOÀN BỘ nội dung "
    "trang này (kể cả công thức, hình vẽ, biểu đồ, bảng) và chuyển đổi + chuẩn hóa "
    "theo đúng bộ quy tắc đã cho. Chỉ chuyển nội dung CÓ TRONG TRANG NÀY.\n"
    "- Nếu trang bắt đầu giữa một câu/bài đang dở dang từ trang trước thì tiếp tục "
    "chuyển từ chỗ dở đó một cách tự nhiên, KHÔNG lặp lại phần đã chuyển ở trang "
    "trước, KHÔNG tự chế phần mở đầu.\n"
    "- Nếu cuối trang một bài đang dở dang thì cứ dừng đúng chỗ dở, trang sau sẽ nối tiếp.\n"
    "- Bỏ qua đầu trang/chân trang, số trang, watermark.\n"
    "{context}"
)


def page_instruction(page, total, prev_tail):
    ctx = ""
    if prev_tail:
        ctx = ("Ngữ cảnh: phần CUỐI kết quả của trang trước như sau (chỉ để nối "
               "mạch, tuyệt đối không lặp lại):\n<<<\n" + prev_tail + "\n>>>")
    return PAGE_INSTRUCTION.format(page=page, total=total, context=ctx)


CHUNK_INSTRUCTION = (
    "Dưới đây là phần {part}/{total} của một tài liệu Toán đã trích xuất từ file "
    "Word (các công thức MathType/Equation đã được chuyển sẵn sang mã TeX trong "
    "$...$). Hãy chuẩn hóa phần này theo đúng bộ quy tắc đã cho. Không lặp lại "
    "nội dung phần trước, không tự thêm nội dung ngoài phần này.\n"
    "{context}\n"
    "--- NỘI DUNG PHẦN {part} ---\n{content}"
)


def chunk_instruction(part, total, prev_tail, content):
    ctx = ""
    if prev_tail:
        ctx = ("Ngữ cảnh: phần cuối kết quả của phần trước (chỉ để nối mạch, "
               "không lặp lại):\n<<<\n" + prev_tail + "\n>>>")
    return CHUNK_INSTRUCTION.format(part=part, total=total, context=ctx,
                                    content=content)


IMAGE_INSTRUCTION = (
    "Đây là ảnh chụp/ảnh scan phần nội dung Toán (ảnh {idx}/{total}). Hãy đọc "
    "TOÀN BỘ nội dung trong ảnh (kể cả công thức, hình vẽ, biểu đồ, bảng) và "
    "chuyển đổi + chuẩn hóa theo đúng bộ quy tắc đã cho. Chỉ chuyển nội dung CÓ "
    "TRONG ẢNH NÀY.\n"
    "- Nếu ảnh bắt đầu giữa một câu/bài đang dở dang từ ảnh trước thì tiếp tục "
    "từ chỗ dở đó một cách tự nhiên, KHÔNG lặp lại phần đã chuyển ở ảnh trước.\n"
    "- Nếu cuối ảnh một bài đang dở dang thì cứ dừng đúng chỗ dở, ảnh sau nối tiếp.\n"
    "- Bỏ qua watermark, viền, phần bị cắt cụt không đọc được.\n"
    "{context}"
)


def image_instruction(idx, total, prev_tail):
    ctx = ""
    if prev_tail:
        ctx = ("Ngữ cảnh: phần CUỐI kết quả của ảnh trước (chỉ để nối mạch, "
               "tuyệt đối không lặp lại):\n<<<\n" + prev_tail + "\n>>>")
    return IMAGE_INSTRUCTION.format(idx=idx, total=total, context=ctx)


def guess_image_mime(path_or_bytes, default="image/png"):
    """Đoán media type ảnh từ chữ ký byte đầu file."""
    try:
        if isinstance(path_or_bytes, (bytes, bytearray)):
            head = bytes(path_or_bytes[:12])
        else:
            with open(path_or_bytes, "rb") as f:
                head = f.read(12)
    except Exception:
        return default
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:2] == b"BM":
        return "image/bmp"
    return default


def strip_code_fences(text):
    """Bỏ ```latex ... ``` nếu model lỡ bọc kết quả."""
    t = (text or "").strip()
    m = re.match(r"^```[a-zA-Z]*\s*\n(.*?)\n?```\s*$", t, re.DOTALL)
    if m:
        return m.group(1).strip()
    t = re.sub(r"^```[a-zA-Z]*\s*\n", "", t)
    t = re.sub(r"\n```\s*$", "", t)
    return t.strip()


def remove_blank_lines(text):
    return "\n".join(ln for ln in (text or "").splitlines() if ln.strip() != "")


# ============================================================================
#  GỌI API — HỖ TRỢ GEMINI / CLAUDE / CHATGPT (nhập cái nào dùng cái đó)
#  parts dạng chung: [{"kind":"pdf","b64":...}, {"kind":"text","text":...}]
# ============================================================================

class StopRequested(Exception):
    pass


class ApiError(Exception):
    pass


class TransientError(Exception):
    """Lỗi tạm thời (429/5xx/quá tải) — nên chờ rồi thử lại."""

    def __init__(self, msg, wait_hint=None):
        super().__init__(msg)
        self.wait_hint = wait_hint  # số giây API đề nghị chờ (nếu có)


class AuthError(ApiError):
    """Key sai / bị từ chối quyền (401, 403) — key này coi như hỏng."""


class ModelError(ApiError):
    """Lỗi do MODEL (tên sai / không tồn tại / key không có quyền dùng model
    này) — KEY vẫn tốt, không loại key khỏi vòng xoay. Đổi model để khắc phục."""


# Dấu hiệu trong thông báo lỗi cho biết vấn đề nằm ở MODEL chứ không phải key
_MODEL_ERR_HINTS = (
    "not found", "not supported", "does not exist", "is not found",
    "no access to model", "does not have access to model",
    "model is not available", "invalid model", "unknown model",
    "permission to access model", "billing", "free tier", "free quota",
    "not have a free quota tier", "requires billing", "no free tier",
)


def _looks_like_model_error(msg):
    m = (msg or "").lower()
    return any(h in m for h in _MODEL_ERR_HINTS)


# Trạng thái từng key trong phiên làm việc: (nhà cung cấp, key) -> trạng thái
_KEY_STATE = {}


def _key_state(pid, key):
    return _KEY_STATE.setdefault((pid, key),
                                 {"cool_until": 0.0, "dead": False, "err": ""})


def reset_key_states():
    """Xóa trạng thái key (gọi sau khi người dùng sửa cài đặt)."""
    _KEY_STATE.clear()


def _sleep_interruptible(seconds, stop_check):
    t_end = time.time() + seconds
    while time.time() < t_end:
        if stop_check and stop_check():
            raise StopRequested()
        time.sleep(0.3)


def _parse_gemini_429(resp):
    """Đọc thông điệp + thời gian chờ Google đề nghị trong lỗi 429."""
    msg, wait_hint = "", None
    try:
        err = resp.json().get("error", {})
        msg = err.get("message", "")
        for d in err.get("details", []):
            if str(d.get("@type", "")).endswith("RetryInfo"):
                rd = str(d.get("retryDelay", ""))  # ví dụ "24s"
                m = re.match(r"(\d+(?:\.\d+)?)s", rd)
                if m:
                    wait_hint = float(m.group(1))
    except Exception:
        msg = resp.text[:300]
    return msg, wait_hint


def _friendly_429(provider_name, raw_msg):
    low = (raw_msg or "").lower()
    if "quota" in low or "exceeded" in low or "limit" in low:
        kind = ("Chạm giới hạn hạn mức (quota) của gói đang dùng — có thể là "
                "giới hạn số lượt/phút hoặc số lượt/ngày.")
    else:
        kind = "Máy chủ đang quá tải."
    return (f"{provider_name} trả về 429. {kind}\n"
            f"Thông điệp gốc: {raw_msg[:400]}")


def _call_gemini(pcfg, cfg, system_prompt, parts, timeout):
    base = pcfg["base_url"].rstrip("/")
    model = pcfg['model'].removeprefix("models/")
    url = base + ("" if base.endswith("/v1beta") else "/v1beta") + f"/models/{model}:generateContent"
    g_parts = []
    for p in parts:
        if p["kind"] == "pdf":
            g_parts.append({"inline_data": {"mime_type": "application/pdf",
                                            "data": p["b64"]}})
        elif p["kind"] == "image":
            g_parts.append({"inline_data": {
                "mime_type": p.get("mime", "image/png"), "data": p["b64"]}})
        else:
            g_parts.append({"text": p["text"]})
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": g_parts}],
        "generationConfig": {
            "temperature": float(cfg.get("temperature", 0.1)),
            "maxOutputTokens": int(cfg.get("max_output_tokens", 65536)),
        },
    }
    resp = requests.post(url, json=body, timeout=timeout,
                         headers={"x-goog-api-key": pcfg["api_key"],
                                  "Content-Type": "application/json"})
    if resp.status_code == 200:
        data = resp.json()
        cands = data.get("candidates") or []
        if not cands:
            raise ApiError("API không trả kết quả. "
                           f"promptFeedback: {data.get('promptFeedback', {})}")
        cand = cands[0]
        reason = cand.get("finishReason")
        if reason and reason != "STOP":
            raise ApiError(f"Gemini chưa hoàn tất kết quả ({reason}). Hãy chia tài liệu nhỏ hơn hoặc tăng giới hạn đầu ra.")
        pp = (cand.get("content") or {}).get("parts") or []
        text = "".join(x.get("text", "") for x in pp if not x.get("thought"))
        if not text.strip():
            raise ApiError("API trả kết quả rỗng "
                           f"(finishReason={cand.get('finishReason')}).")
        return text
    if resp.status_code == 429:
        msg, wait_hint = _parse_gemini_429(resp)
        raise TransientError(_friendly_429("Gemini", msg), wait_hint)
    if resp.status_code in (500, 502, 503, 504):
        raise TransientError(f"Gemini lỗi máy chủ (HTTP {resp.status_code}).")
    try:
        msg = resp.json().get("error", {}).get("message", resp.text)
    except Exception:
        msg = resp.text
    if resp.status_code in (400, 404) and _looks_like_model_error(msg):
        raise ModelError(
            f"Model '{pcfg.get('model','?')}' không dùng được với key này "
            f"(Gemini báo: {msg[:250]}).")
    if resp.status_code in (401, 403):
        if _looks_like_model_error(msg):
            raise ModelError(
                f"Key hợp lệ nhưng KHÔNG có quyền dùng model "
                f"'{pcfg.get('model','?')}' (Gemini báo: {msg[:220]}).")
        raise AuthError(f"Lỗi Gemini (HTTP {resp.status_code}): {msg[:400]}")
    raise ApiError(f"Lỗi Gemini (HTTP {resp.status_code}): {msg[:500]}")


def _call_anthropic(pcfg, cfg, system_prompt, parts, timeout):
    base = pcfg["base_url"].rstrip("/")
    url = base + ("/messages" if base.endswith("/v1") else "/v1/messages")
    content = []
    for p in parts:
        if p["kind"] == "pdf":
            content.append({"type": "document",
                            "source": {"type": "base64",
                                       "media_type": "application/pdf",
                                       "data": p["b64"]}})
        elif p["kind"] == "image":
            content.append({"type": "image",
                            "source": {"type": "base64",
                                       "media_type": p.get("mime", "image/png"),
                                       "data": p["b64"]}})
        else:
            content.append({"type": "text", "text": p["text"]})
    body = {
        "model": pcfg["model"],
        "max_tokens": min(int(cfg.get("max_output_tokens", 65536)), 32000),
        "system": system_prompt,
        "messages": [{"role": "user", "content": content}],
    }
    resp = requests.post(url, json=body, timeout=timeout,
                         headers={"x-api-key": pcfg["api_key"],
                                  "anthropic-version": "2023-06-01",
                                  "Content-Type": "application/json"})
    if resp.status_code == 200:
        data = resp.json()
        reason = data.get("stop_reason")
        if reason and reason not in ("end_turn", "stop_sequence"):
            raise ApiError(f"Claude chưa hoàn tất kết quả ({reason}). Hãy chia tài liệu nhỏ hơn hoặc tăng giới hạn đầu ra.")
        text = "".join(b.get("text", "") for b in data.get("content", [])
                       if b.get("type") == "text")
        if not text.strip():
            raise ApiError("API trả kết quả rỗng "
                           f"(stop_reason={data.get('stop_reason')}).")
        return text
    try:
        emsg = resp.json().get("error", {}).get("message", resp.text)
    except Exception:
        emsg = resp.text
    if resp.status_code == 429:
        wait_hint = None
        ra = resp.headers.get("retry-after")
        if ra and str(ra).isdigit():
            wait_hint = float(ra)
        raise TransientError(_friendly_429("Claude", emsg), wait_hint)
    if resp.status_code in (500, 502, 503, 504, 529):
        raise TransientError(f"Claude quá tải (HTTP {resp.status_code}): "
                             f"{emsg[:200]}")
    if resp.status_code in (400, 404) and _looks_like_model_error(emsg):
        raise ModelError(
            f"Model '{pcfg.get('model','?')}' không dùng được với key này "
            f"(Claude báo: {emsg[:250]}).")
    if resp.status_code in (401, 403):
        if _looks_like_model_error(emsg):
            raise ModelError(
                f"Key hợp lệ nhưng KHÔNG có quyền dùng model "
                f"'{pcfg.get('model','?')}' (Claude báo: {emsg[:220]}).")
        raise AuthError(f"Lỗi Claude (HTTP {resp.status_code}): {emsg[:400]}")
    raise ApiError(f"Lỗi Claude (HTTP {resp.status_code}): {emsg[:500]}")


def _call_openai(pcfg, cfg, system_prompt, parts, timeout):
    # dùng chung cho OpenAI và các dịch vụ tương thích OpenAI (vd DeepSeek)
    pname = pcfg.get("name", "ChatGPT")
    base = pcfg["base_url"].rstrip("/")
    # tránh lặp /v1 nếu người dùng đã ghi base URL kèm /v1
    if base.endswith("/v1"):
        url = base + "/chat/completions"
    else:
        url = base + "/v1/chat/completions"
    content = []
    for p in parts:
        if p["kind"] == "pdf":
            content.append({"type": "file",
                            "file": {"filename": "page.pdf",
                                     "file_data": "data:application/pdf;"
                                                  "base64," + p["b64"]}})
        elif p["kind"] == "image":
            mime = p.get("mime", "image/png")
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,"
                                                 + p["b64"]}})
        else:
            content.append({"type": "text", "text": p["text"]})
    body = {
        "model": pcfg["model"],
        "temperature": float(cfg.get("temperature", 0.1)),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ],
    }
    from urllib.parse import urlparse
    host = (urlparse(base).hostname or "").lower()
    if host == "api.deepseek.com":
        if any(p["kind"] == "pdf" for p in parts):
            raise ApiError("Chế độ DeepSeek này chưa gửi PDF trực tiếp. Dùng ảnh với model hỗ trợ thị giác hoặc chọn nhà cung cấp nhận PDF.")
        if pcfg["model"] in ("deepseek-v4-flash", "deepseek-v4-pro") and any(p["kind"] == "image" for p in parts):
            raise ApiError("Model DeepSeek đang chọn chỉ nhận văn bản. Tải danh sách model và chọn model hỗ trợ ảnh.")
    budget = int(cfg.get("max_output_tokens", 65536))
    body["max_completion_tokens" if host == "api.openai.com" else "max_tokens"] = budget
    if host == "api.openai.com" and pcfg["model"].startswith(("gpt-5", "gpt-6", "o1", "o3", "o4")):
        body.pop("temperature", None)
    resp = requests.post(url, json=body, timeout=timeout,
                         headers={"Authorization": "Bearer " + pcfg["api_key"],
                                  "Content-Type": "application/json"})
    if resp.status_code == 200:
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ApiError("API không trả kết quả.")
        reason = choices[0].get("finish_reason")
        if reason and reason != "stop":
            raise ApiError(f"{pname} chưa hoàn tất kết quả ({reason}). Hãy chia tài liệu nhỏ hơn hoặc tăng giới hạn đầu ra.")
        text = (choices[0].get("message") or {}).get("content") or ""
        if not isinstance(text, str):
            raise ApiError("API trả nội dung không phải văn bản.")
        if not text.strip():
            raise ApiError("API trả kết quả rỗng "
                           f"(finish_reason={choices[0].get('finish_reason')}).")
        return text
    try:
        emsg = resp.json().get("error", {}).get("message", resp.text)
    except Exception:
        emsg = resp.text
    if resp.status_code == 429:
        wait_hint = None
        ra = resp.headers.get("retry-after")
        if ra and str(ra).isdigit():
            wait_hint = float(ra)
        raise TransientError(_friendly_429(pname, emsg), wait_hint)
    if resp.status_code in (500, 502, 503, 504):
        raise TransientError(f"{pname} lỗi máy chủ (HTTP {resp.status_code}).")
    if resp.status_code in (400, 404) and _looks_like_model_error(emsg):
        raise ModelError(
            f"Model '{pcfg.get('model','?')}' không dùng được với key này "
            f"(máy chủ báo: {emsg[:250]}).")
    if resp.status_code in (401, 403):
        if _looks_like_model_error(emsg):
            raise ModelError(
                f"Key hợp lệ nhưng KHÔNG có quyền dùng model "
                f"'{pcfg.get('model','?')}' (máy chủ báo: {emsg[:220]}).")
        raise AuthError(f"Lỗi {pname} (HTTP {resp.status_code}): {emsg[:400]}")
    raise ApiError(f"Lỗi {pname} (HTTP {resp.status_code}): {emsg[:500]}")


_PROVIDER_CALLS = {"gemini": _call_gemini, "anthropic": _call_anthropic,
                   "openai": _call_openai, "deepseek": _call_openai}


def ai_generate(cfg, system_prompt, parts, stop_check=None, status_cb=None):
    """Gọi nhà cung cấp API đang chọn.
    Nếu có nhiều key: key nào chạm giới hạn (429) thì chuyển NGAY sang key
    khác còn rảnh; key bị từ chối (401/403) thì loại khỏi phiên làm việc."""
    app = QApplication.instance()
    if app is not None and QThread.currentThread() == app.thread():
        return gui_background_call(lambda cancelled, status: ai_generate(
            cfg, system_prompt, parts,
            stop_check=lambda: cancelled() or bool(stop_check and stop_check()),
            status_cb=status))
    if requests is None:
        raise ApiError("Thiếu thư viện requests. Chạy: pip install requests")
    pid, pcfg = active_provider(cfg)
    validate_api_base(pcfg["base_url"])
    if not str(pcfg.get("model", "")).strip():
        raise ApiError("Chưa chọn model. Vào Cài đặt & API, tải danh sách model khả dụng hoặc nhập tên model.")
    pname = PROVIDERS[pid]["name"]
    scope = pid + ":" + pcfg.get("base_url", "")
    keys = pcfg["api_keys"]
    if not keys:
        raise ApiError(f"Chưa nhập API key cho {pname}. "
                       "Vào 'Cài đặt' để nhập key.")
    call = _PROVIDER_CALLS[pid]
    retries = max(1, int(cfg.get("retries", 4)))
    timeout = int(cfg.get("timeout", 300))
    nkeys = len(keys)
    max_attempts = retries * nkeys
    last_err = ""
    attempt = 0        # chỉ đếm các lượt THỰC SỰ gọi API
    wait_rounds = 0    # số vòng phải nằm chờ vì mọi key đều đang nguội

    while attempt < max_attempts:
        if stop_check and stop_check():
            raise StopRequested()
        alive = [k for k in keys if not _key_state(scope, k)["dead"]]
        if not alive:
            details = "\n".join(
                f"• Key #{keys.index(k) + 1}: {_key_state(scope, k)['err'][:150]}"
                for k in keys)
            raise ApiError(
                f"Tất cả {nkeys} key của {pname} đều bị từ chối:\n{details}\n\n"
                "Hãy kiểm tra lại key trong 'Cài đặt' (nút 🔌 Kiểm tra kết nối).")
        # ưu tiên key rảnh sớm nhất
        alive.sort(key=lambda k: _key_state(scope, k)["cool_until"])
        key = alive[0]
        st = _key_state(scope, key)
        idx = keys.index(key) + 1
        now = time.time()
        if st["cool_until"] > now:
            if wait_rounds >= max_attempts + 3:
                break
            wait_rounds += 1
            wait = min(120.0, st["cool_until"] - now)
            if status_cb:
                status_cb(f"Cả {len(alive)} key đều đang chờ hạn mức — "
                          f"chờ {int(wait) + 1}s rồi thử lại...")
            _sleep_interruptible(wait, stop_check)
            continue
        attempt += 1
        if status_cb and nkeys > 1:
            status_cb(f"Đang dùng key #{idx}/{nkeys}...")
        kcfg = dict(pcfg)
        kcfg["api_key"] = key
        try:
            result = call(kcfg, cfg, system_prompt, parts, (10, timeout))
            if stop_check and stop_check():
                raise StopRequested("Đã dừng theo yêu cầu.")
            if not isinstance(result, str) or not result.strip():
                raise ApiError("API trả kết quả rỗng.")
            return result
        except ModelError as e:
            raise ApiError(f"{e}\n\nKiểm tra model, địa chỉ API và quyền truy cập của tài khoản đang chọn.") from e
        except AuthError as e:
            st["dead"] = True
            st["err"] = str(e)
            last_err = f"Key #{idx}: {e}"
            if status_cb:
                other = len([k for k in keys if not _key_state(scope, k)["dead"]])
                status_cb(f"Key #{idx} bị từ chối quyền. "
                          + (f"Chuyển sang key khác ({other} key còn lại)..."
                             if other else "Không còn key nào khác."))
            continue
        except TransientError as e:
            wait = e.wait_hint if e.wait_hint else min(90, 15 * (wait_rounds + 1))
            wait = max(1.0, min(120.0, float(wait) + 1.0))
            st["cool_until"] = time.time() + wait
            st["err"] = str(e)
            last_err = f"Key #{idx}: {e}"
            free = [k for k in keys if not _key_state(scope, k)["dead"]
                    and _key_state(scope, k)["cool_until"] <= time.time()]
            if status_cb:
                if free:
                    status_cb(f"Key #{idx} chạm giới hạn — chuyển ngay sang "
                              f"key khác ({len(free)} key rảnh)...")
                else:
                    status_cb(f"{str(e).splitlines()[0]} "
                              f"Chờ {int(wait)}s rồi thử lại...")
            continue
        except (requests.ConnectionError, requests.Timeout) as e:
            last_err = f"Lỗi mạng: {e}"
            wait = min(45, 6 * attempt)
            if status_cb:
                status_cb(f"Lỗi mạng, chờ {wait}s rồi thử lại "
                          f"(lần {attempt}/{max_attempts})...")
            if attempt < max_attempts:
                _sleep_interruptible(wait, stop_check)
        except ValueError as e:
            raise ApiError("Máy chủ trả dữ liệu không phải JSON hợp lệ.") from e

    hint = ""
    low = last_err.lower()
    if "429" in last_err or "quota" in low or "hạn mức" in low:
        hint = ("\n\nGợi ý khắc phục:\n"
                "• Thêm nhiều API key (nút ➕ trong Cài đặt, tối đa 10 key) — "
                "key này hết lượt app sẽ tự chuyển sang key khác.\n"
                "• Với Gemini miễn phí: dùng model gemini-3.5-flash hoặc "
                "gemini-3.5-flash-lite (hạn mức cao hơn bản pro), và tăng "
                "'Nghỉ giữa các trang' trong Cài đặt lên 6–10 giây.\n"
                "• Hạn mức theo NGÀY đã hết thì phải chờ sang ngày mới hoặc "
                "đổi key/nhà cung cấp khác trong Cài đặt.")
    raise ApiError(f"Đã thử {max_attempts} lượt với {nkeys} key nhưng thất bại."
                   f"\nLỗi cuối: {last_err}{hint}")


# ============================================================================
#  CHUYỂN OMML (MathType / Equation trong Word) SANG LATEX
# ============================================================================

import xml.etree.ElementTree as ET

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _m(tag):
    return f"{{{M_NS}}}{tag}"


def _w(tag):
    return f"{{{W_NS}}}{tag}"


# Bảng ký tự unicode toán → LaTeX
UNICODE_MATH = {
    "≥": r"\geq ", "≤": r"\leq ", "≠": r"\neq ", "±": r"\pm ", "∓": r"\mp ",
    "×": r"\times ", "÷": r"\div ", "·": r"\cdot ", "∘": r"\circ ",
    "°": r"^\circ ", "∞": r"\infty ", "√": r"\sqrt ", "∆": r"\Delta ",
    "Δ": r"\Delta ", "π": r"\pi ", "α": r"\alpha ", "β": r"\beta ",
    "γ": r"\gamma ", "δ": r"\delta ", "ε": r"\varepsilon ", "θ": r"\theta ",
    "λ": r"\lambda ", "μ": r"\mu ", "ρ": r"\rho ", "σ": r"\sigma ",
    "τ": r"\tau ", "φ": r"\varphi ", " φ": r"\varphi ", "ω": r"\omega ",
    "Ω": r"\Omega ", "Σ": r"\Sigma ", "∑": r"\sum ", "∏": r"\prod ",
    "∫": r"\int ", "∈": r"\in ", "∉": r"\notin ", "⊂": r"\subset ",
    "⊃": r"\supset ", "⊆": r"\subseteq ", "⊇": r"\supseteq ",
    "∪": r"\cup ", "∩": r"\cap ", "∅": r"\varnothing ",
    "⇒": r"\Rightarrow ", "⇐": r"\Leftarrow ", "⇔": r"\Leftrightarrow ",
    "→": r"\to ", "←": r"\leftarrow ", "↔": r"\leftrightarrow ",
    "∀": r"\forall ", "∃": r"\exists ", "∥": r"\parallel ", "⊥": r"\perp ",
    "∠": r"\widehat ", "≈": r"\approx ", "≅": r"\cong ", "∼": r"\sim ",
    "−": "-", "–": "-", "‐": "-", "\u2212": "-",
    "ℝ": r"\mathbb{R} ", "ℕ": r"\mathbb{N} ", "ℤ": r"\mathbb{Z} ",
    "ℚ": r"\mathbb{Q} ", "ℂ": r"\mathbb{C} ",
    "…": r"\ldots ", "⋯": r"\cdots ",
    "\u00a0": " ", "\u2009": " ", "\u200b": "",
}

ACCENT_MAP = {
    "\u0302": r"\widehat",      # ̂
    "\u0303": r"\widetilde",    # ̃
    "\u0304": r"\overline",     # ̄
    "\u0305": r"\overline",
    "\u0307": r"\dot",
    "\u0308": r"\ddot",
    "\u20d7": r"\overrightarrow",  # ⃗
    "\u20d6": r"\overleftarrow",
    "\u2192": r"\overrightarrow",
    "^": r"\widehat",
}

NARY_MAP = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∬": r"\iint",
            "∭": r"\iiint", "∮": r"\oint", "⋃": r"\bigcup", "⋂": r"\bigcap"}


def _map_text(s):
    out = []
    for ch in s:
        out.append(UNICODE_MATH.get(ch, ch))
    return "".join(out)


def _omml_children(el):
    return "".join(omml_to_latex(c) for c in el)


def _omml_e(el, tag="e"):
    """Ghép tất cả con <m:tag> của el."""
    return "".join(omml_to_latex(c) for c in el.findall(_m(tag)))


def _brace(s):
    s = s.strip()
    return "{" + s + "}"


def omml_to_latex(el):  # noqa: C901
    """Chuyển đệ quy một nút OMML sang LaTeX."""
    tag = el.tag
    if tag == _m("oMathPara"):
        return " ".join(omml_to_latex(c) for c in el.findall(_m("oMath")))
    if tag == _m("oMath"):
        return _omml_children(el).strip()
    if tag == _m("r"):
        txt = "".join(t.text or "" for t in el.iter(_m("t")))
        return _map_text(txt)
    if tag == _m("f"):  # phân số
        num = _omml_e(el, "num")
        den = _omml_e(el, "den")
        return r"\dfrac" + _brace(num) + _brace(den)
    if tag == _m("sSup"):
        base = _omml_e(el)
        sup = _omml_e(el, "sup")
        return _brace(base) + "^" + _brace(sup)
    if tag == _m("sSub"):
        base = _omml_e(el)
        sub = _omml_e(el, "sub")
        return _brace(base) + "_" + _brace(sub)
    if tag == _m("sSubSup"):
        base = _omml_e(el)
        sub = _omml_e(el, "sub")
        sup = _omml_e(el, "sup")
        return _brace(base) + "_" + _brace(sub) + "^" + _brace(sup)
    if tag == _m("sPre"):
        base = _omml_e(el)
        sub = _omml_e(el, "sub")
        sup = _omml_e(el, "sup")
        pre = ""
        if sub or sup:
            pre = "{}"
            if sub:
                pre += "_" + _brace(sub)
            if sup:
                pre += "^" + _brace(sup)
        return pre + base
    if tag == _m("rad"):  # căn
        deg_el = el.find(_m("deg"))
        deg = "".join(omml_to_latex(c) for c in deg_el) if deg_el is not None else ""
        base = _omml_e(el)
        if deg.strip():
            return r"\sqrt[" + deg.strip() + "]" + _brace(base)
        return r"\sqrt" + _brace(base)
    if tag == _m("d"):  # ngoặc
        pr = el.find(_m("dPr"))
        beg, end, sep = "(", ")", ""
        if pr is not None:
            b = pr.find(_m("begChr")); e = pr.find(_m("endChr"))
            s = pr.find(_m("sepChr"))
            if b is not None:
                beg = b.get(_m("val"), "(")
            if e is not None:
                end = e.get(_m("val"), ")")
            if s is not None:
                sep = s.get(_m("val"), "")
        items = [omml_to_latex(c).strip()
                 for c in el.findall(_m("e"))]
        inner = (sep or ";").join(items) if len(items) > 1 else (items[0] if items else "")
        lmap = {"(": "(", "[": "[", "{": r"\{", "|": "|", "‖": r"\|", "": "."}
        rmap = {")": ")", "]": "]", "}": r"\}", "|": "|", "‖": r"\|", "": "."}
        lb = lmap.get(beg, beg)
        rb = rmap.get(end, end)
        return r"\left" + lb + " " + inner + r" \right" + rb
    if tag == _m("nary"):  # tổng, tích phân...
        pr = el.find(_m("naryPr"))
        chr_v = "∫"
        if pr is not None:
            c = pr.find(_m("chr"))
            if c is not None:
                chr_v = c.get(_m("val"), "∫")
        op = NARY_MAP.get(chr_v, _map_text(chr_v).strip())
        sub = _omml_e(el, "sub")
        sup = _omml_e(el, "sup")
        base = _omml_e(el)
        out = op
        if sub.strip():
            out += "_" + _brace(sub)
        if sup.strip():
            out += "^" + _brace(sup)
        return out + " " + base
    if tag == _m("func"):
        name = ""
        fn = el.find(_m("fName"))
        if fn is not None:
            name = "".join(omml_to_latex(c) for c in fn)
        base = _omml_e(el)
        known = {"sin", "cos", "tan", "cot", "log", "ln", "lim", "min", "max"}
        n = name.strip()
        if n in known:
            name = "\\" + n + " "
        return name + base
    if tag == _m("acc"):  # dấu mũ trên đầu
        pr = el.find(_m("accPr"))
        ch = "\u0302"
        if pr is not None:
            c = pr.find(_m("chr"))
            if c is not None:
                ch = c.get(_m("val"), "\u0302")
        cmd = ACCENT_MAP.get(ch, r"\widehat")
        base = _omml_e(el)
        return cmd + _brace(base)
    if tag == _m("bar"):
        pr = el.find(_m("barPr"))
        pos = "top"
        if pr is not None:
            p = pr.find(_m("pos"))
            if p is not None:
                pos = p.get(_m("val"), "top")
        base = _omml_e(el)
        return (r"\overline" if pos != "bot" else r"\underline") + _brace(base)
    if tag == _m("limLow"):
        base = _omml_e(el)
        lim = _omml_e(el, "lim")
        return base.strip() + "_" + _brace(lim)
    if tag == _m("limUpp"):
        base = _omml_e(el)
        lim = _omml_e(el, "lim")
        return base.strip() + "^" + _brace(lim)
    if tag == _m("groupChr"):
        base = _omml_e(el)
        return base
    if tag == _m("m"):  # ma trận / hệ
        rows = []
        for mr in el.findall(_m("mr")):
            cells = [omml_to_latex(c).strip() for c in mr.findall(_m("e"))]
            rows.append(" & ".join(cells))
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag == _m("eqArr"):  # hệ nhiều dòng
        rows = [omml_to_latex(c).strip() for c in el.findall(_m("e"))]
        return r"\begin{gathered}" + r" \\ ".join(rows) + r"\end{gathered}"
    if tag in (_m("box"), _m("borderBox"), _m("phant"), _m("e"),
               _m("num"), _m("den"), _m("sub"), _m("sup"), _m("lim"),
               _m("deg"), _m("fName")):
        return _omml_children(el)
    # Bỏ qua các nút thuộc tính (xxxPr) và nút lạ
    if tag.endswith("Pr"):
        return ""
    return _omml_children(el)


def clean_math_latex(s):
    s = re.sub(r"\s+", " ", s).strip()
    s = s.replace("{ ", "{").replace(" }", "}")
    return s


# ============================================================================
#  ĐỌC FILE WORD (.docx) → VĂN BẢN + CÔNG THỨC $...$
# ============================================================================

def count_mathtype_ole(path):
    """Đếm số công thức MathType dạng OLE cũ (chưa phải OMML) trong file .docx.
    Trả về (số_ole, số_omml)."""
    import zipfile
    n_ole = n_omml = 0
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            try:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            except KeyError:
                xml = ""
        # OMML: đếm số công thức Office Math
        n_omml = xml.count("<m:oMath>") + xml.count("<m:oMath ")
        # OLE MathType: các đối tượng nhúng Equation.DSMT / OLEObject
        n_ole = len(re.findall(r"<w:object[ >]", xml))
        # đối tượng nhúng nằm trong word/embeddings/*.bin (MathType lưu ở đây)
        n_bin = sum(1 for nm in names
                    if nm.startswith("word/embeddings/")
                    and nm.lower().endswith((".bin", ".dsmt4")))
        n_ole = max(n_ole, n_bin)
    except Exception:
        pass
    return n_ole, n_omml


class WordToPdfError(Exception):
    pass


def convert_docx_to_pdf(path, cfg, status_cb=None, stop_check=None):
    """Export a copied document in an isolated, cancellable Word process."""
    if os.name != "nt":
        raise WordToPdfError("Chuyển Word→PDF cần Windows có Microsoft Word.")
    if stop_check and stop_check():
        raise StopRequested("Đã dừng xuất Word.")
    import importlib.util
    from word_bridge import terminate_owned_word
    if importlib.util.find_spec("win32com") is None:
        raise WordToPdfError("Thiếu pywin32 để điều khiển Word.")
    ensure_dirs()
    root = os.path.join(APP_DIR, "work-temp")
    os.makedirs(root, exist_ok=True)
    folder = tempfile.mkdtemp(prefix="word2pdf_", dir=root)
    source = os.path.join(folder, "input.docx")
    output = os.path.join(folder, "output.pdf")
    job_file = os.path.join(folder, "job.json")
    pid_file = os.path.join(folder, "word.pid")
    process, success = None, False
    try:
        shutil.copy2(path, source)
        atomic_save_json(job_file, {"source": source, "destination": output, "pid_file": pid_file})
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command.append(os.path.abspath(__file__))
        command.extend(["--word-to-pdf-worker", job_file])
        if status_cb:
            status_cb("Đang xuất PDF bằng phiên Word riêng; có thể bấm Dừng...")
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + int(cfg.get("word_pdf_timeout", 180))
        while process.poll() is None:
            if stop_check and stop_check():
                raise StopRequested("Đã dừng xuất Word.")
            if time.monotonic() >= deadline:
                raise WordToPdfError("Word xuất PDF quá thời gian. Hãy mở tài liệu trong Word để kiểm tra hoặc tắt chế độ chuyển qua PDF.")
            time.sleep(0.1)
        log = process.communicate()[0].decode("utf-8", errors="replace")
        if process.returncode or not os.path.isfile(output) or not os.path.getsize(output):
            raise WordToPdfError("Không xuất được PDF bằng Word. " + log[-1500:])
        if stop_check and stop_check():
            raise StopRequested("Đã dừng xuất Word.")
        success = True
        return output
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
                process.communicate()
            if process.stdout:
                process.stdout.close()
        if not success:
            terminate_owned_word(pid_file)
            shutil.rmtree(folder, ignore_errors=True)


def word_to_pdf_for_convert(path, cfg, status_cb=None, stop_check=None):
    """Trả về đường dẫn PDF (xuất từ Word) để đưa vào luồng PDF→LaTeX/PDF→Word.
    Ném WordToPdfError nếu không xuất được."""
    return convert_docx_to_pdf(path, cfg, status_cb=status_cb,
                               stop_check=stop_check)


def extract_docx_text(path, warn_list=None):
    """Trích toàn bộ văn bản .docx theo thứ tự, công thức OMML → $latex$.
    MathType dạng OLE object (không phải OMML) sẽ được đánh dấu."""
    import zipfile
    with zipfile.ZipFile(path) as z:
        with z.open("word/document.xml") as f:
            tree = ET.parse(f)
    root = tree.getroot()
    body = root.find(_w("body"))
    if body is None:
        return ""
    lines = []
    ole_count = 0
    image_count = 0

    def walk_para_ordered(p):
        """Duyệt đúng thứ tự, không đi sâu vào trong oMath khi đã chuyển."""
        nonlocal ole_count, image_count
        out = []

        def rec(node):
            nonlocal ole_count, image_count
            for child in node:
                if child.tag in (_m("oMath"), _m("oMathPara")):
                    latex = clean_math_latex(omml_to_latex(child))
                    if latex:
                        out.append(f"${latex}$")
                elif child.tag == _w("t"):
                    out.append(child.text or "")
                elif child.tag == _w("tab"):
                    out.append("\t")
                elif child.tag == _w("br"):
                    out.append("\n")
                elif child.tag == _w("object") or child.tag.endswith("}OLEObject"):
                    ole_count += 1
                    out.append(" [CÔNG THỨC MATHTYPE-OLE KHÔNG ĐỌC ĐƯỢC] ")
                elif child.tag in (_w("drawing"), _w("pict")):
                    image_count += 1
                    out.append(" [HÌNH MINH HỌA CHƯA ĐƯỢC TRÍCH] ")
                    rec(child)
                else:
                    rec(child)
        rec(p)
        return "".join(out)

    def walk_block(el):
        if el.tag == _w("p"):
            t = walk_para_ordered(el).strip()
            lines.append(t)
        elif el.tag == _w("tbl"):
            for tr in el.findall(_w("tr")):
                cells = []
                for tc in tr.findall(_w("tc")):
                    cell_lines = []
                    for p in tc.iter(_w("p")):
                        tt = walk_para_ordered(p).strip()
                        if tt:
                            cell_lines.append(tt)
                    cells.append(" ".join(cell_lines))
                lines.append(" | ".join(cells))
        else:
            for c in el:
                walk_block(c)

    for el in body:
        walk_block(el)

    if ole_count and warn_list is not None:
        warn_list.append(
            f"Có {ole_count} công thức MathType dạng OLE cũ không đọc được "
            "(chỉ đọc được công thức OMML/Equation). Hãy mở file trong Word, "
            "dùng MathType > Convert Equations để chuyển sang OMML rồi thử lại.")
    if image_count and warn_list is not None:
        warn_list.append(f"Có {image_count} hình/đối tượng vẽ chưa được trích. "
                         "Dùng chuyển Word qua PDF hoặc gửi ảnh để giữ nội dung hình.")
    text = "\n".join(ln for ln in lines if ln != "")
    return text


# ============================================================================
#  TÁCH FILE .TEX THÀNH TỪNG CÂU (dùng cho tab Lọc câu hỏi)
# ============================================================================

# Các môi trường được coi là "một câu / một bài"
QUESTION_ENVS = ("ex", "bt", "vd", "vidu", "cau", "bai")

# Các lệnh tiêu đề dùng làm ngữ cảnh (biết câu nằm ở chương/bài/mục nào)
_HEADING_RE = re.compile(
    r"\\(chapter|section|subsection|subsubsection)\s*(?:\[[^\]]*\])?\s*\{"
    r"|\\begin\{(dang)\}\s*\{",
    re.M)


def _match_brace(text, open_pos):
    r"""Từ vị trí dấu { , trả về vị trí dấu } khớp (bỏ qua \{ \} và %comment)."""
    depth = 0
    i = open_pos
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "%":
            j = text.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _find_env_end(text, start, env):
    masked = mask_tex_comments(text)
    pattern = re.compile(r"\\(begin|end)\{" + re.escape(env) + r"\}")
    depth = 0
    for match in pattern.finditer(masked, start):
        depth += 1 if match[1] == "begin" else -1
        if depth == 0:
            return match.end()
    return -1


def _heading_text(text, cmd_start):
    """Lấy nội dung trong { } của một lệnh tiêu đề."""
    br = text.find("{", cmd_start)
    if br < 0:
        return ""
    end = _match_brace(text, br)
    if end < 0:
        return ""
    return re.sub(r"\s+", " ", text[br + 1:end]).strip()


def split_tex_questions(tex, source_name=""):
    r"""Tách nội dung .tex thành danh sách câu.

    Mỗi câu là dict:
      idx        - số thứ tự trong file (bắt đầu 1)
      env        - tên môi trường (ex / bt / vd ...)
      raw        - toàn bộ mã LaTeX của câu (gồm \begin...\end)
      body       - phần nội dung bên trong môi trường
      preview    - vài dòng đầu đã bỏ mã lệnh, để hiển thị/xem nhanh
      context    - chuỗi ngữ cảnh (chương › bài › mục › dạng) nơi câu nằm
      source     - tên file nguồn
      comment    - phần comment ngay sau \begin{env} (vd '% Bài 12'), nếu có
    """
    out = []
    if not tex:
        return out
    # Comments/verbatim must not create phantom questions/headings.
    masked = mask_tex_comments(tex)
    heads = []
    for m in _HEADING_RE.finditer(masked):
        cmd = m.group(1) or m.group(2)
        # với \begin{dang}{...} thì dấu { của tên dạng là dấu { CUỐI của match
        br = m.end() - 1
        end = _match_brace(tex, br)
        txt = ("" if end < 0
               else re.sub(r"\s+", " ", tex[br + 1:end]).strip())
        heads.append((m.start(), cmd, txt))

    def context_at(pos):
        levels = {}
        order = ["chapter", "section", "subsection", "subsubsection", "dang"]
        for hpos, cmd, txt in heads:
            if hpos > pos:
                break
            levels[cmd] = txt
            # tiêu đề cấp trên xóa cấp dưới
            if cmd in order:
                for lower in order[order.index(cmd) + 1:]:
                    levels.pop(lower, None)
        return " › ".join(levels[c] for c in order if levels.get(c))

    i = 0
    n = len(tex)
    while i < n:
        m = re.compile(r"\\begin\{(" + "|".join(QUESTION_ENVS) + r")\}").search(masked, i)
        if not m:
            break
        env = m.group(1)
        end = _find_env_end(tex, m.start(), env)
        if end < 0:
            i = m.end()
            continue
        raw = tex[m.start():end]
        body = raw[len("\\begin{" + env + "}"):-len("\\end{" + env + "}")]
        # comment ngay sau \begin{env}  (vd: \begin{bt}% Bài 12)
        cm = re.match(r"[ \t]*%([^\n]*)", body)
        comment = cm.group(1).strip() if cm else ""
        out.append({
            "idx": len(out) + 1,
            "env": env,
            "raw": raw,
            "body": body,
            "preview": tex_preview(body),
            "context": context_at(m.start()),
            "source": source_name,
            "comment": comment,
        })
        i = end
    return out


def tex_preview(body, limit=160):
    """Rút gọn nội dung câu để hiển thị: bỏ lời giải, bỏ bớt mã lệnh."""
    t = body or ""
    # bỏ phần lời giải cho gọn
    p = t.find("\\loigiai")
    if p >= 0:
        t = t[:p]
    t = re.sub(r"%[^\n]*", " ", t)                      # comment
    t = re.sub(r"\\(choiceTF|choice|shortans|True)\b", " ", t)
    t = re.sub(r"\\begin\{[^}]*\}|\\end\{[^}]*\}", " ", t)
    t = re.sub(r"\\[a-zA-Z]+\s*", " ", t)               # lệnh còn lại
    t = re.sub(r"[{}$&\\]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:limit] + "…") if len(t) > limit else t


def read_tex_file(path):
    """Đọc file .tex, thử vài bảng mã thường gặp."""
    for enc in ("utf-8", "utf-8-sig", "utf-16", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except Exception:
            continue
    raise IOError(f"Không đọc được file: {path}")


# ---------------------------------------------------------------- phân loại
# Mã loại câu và tên hiển thị
QTYPES = [
    ("mc",    "Trắc nghiệm nhiều phương án"),
    ("tf",    "Trắc nghiệm đúng/sai"),
    ("short", "Trắc nghiệm trả lời ngắn"),
    ("essay", "Tự luận"),
]
QTYPE_NAME = dict(QTYPES)


def classify_qtype(q):
    """Nhận loại câu bằng chính cấu trúc LaTeX (không cần AI).
    Trả về: 'mc' | 'tf' | 'short' | 'essay'."""
    body = q.get("body", "") or ""
    # bỏ phần lời giải để không nhầm lệnh nằm trong lời giải
    p = body.find("\\loigiai")
    head = body[:p] if p >= 0 else body
    if re.search(r"\\choiceTF\b", head):
        return "tf"
    if re.search(r"\\shortans\b", head):
        return "short"
    if re.search(r"\\choice\b", head):
        return "mc"
    return "essay"


def has_figure(q):
    """Câu có hình vẽ TikZ hay không."""
    return "tikzpicture" in (q.get("raw", "") or "")


def has_solution(q):
    return "\\loigiai" in (q.get("body", "") or "")


def enrich_questions(qs):
    """Bổ sung các nhãn nhận được bằng quy tắc cho mỗi câu."""
    for q in qs:
        q["qtype"] = classify_qtype(q)
        q["figure"] = has_figure(q)
        q["solution"] = has_solution(q)
        q.setdefault("geo", "")        # dạng hình học (AI điền)
        q.setdefault("level", 0)       # độ khó 1..4 (AI điền)
    return qs


def questions_stats(qs):
    """Thống kê nhanh để hiển thị."""
    st = {"total": len(qs), "figure": 0}
    for code, _ in QTYPES:
        st[code] = 0
    for q in qs:
        st[q.get("qtype", "essay")] = st.get(q.get("qtype", "essay"), 0) + 1
        if q.get("figure"):
            st["figure"] += 1
    return st


def build_filtered_tex(qs, title="Đề tổng hợp", group_by_type=True):
    """Ghép các câu đã lọc thành MỘT file .tex hoàn chỉnh."""
    lines = [
        "% " + title,
        "% Tạo bởi MathTikzPro — Mr.Huu",
        f"% Tổng số câu: {len(qs)}",
        "",
    ]
    if group_by_type:
        for code, name in QTYPES:
            group = [q for q in qs if q.get("qtype") == code]
            if not group:
                continue
            lines.append(f"\\subsection{{{name}}}")
            lines.append(f"\\setcounter{{ex}}{{0}}")
            lines.append(f"\\setcounter{{bt}}{{0}}")
            for q in group:
                src = q.get("source", "")
                note = f"% nguồn: {src}" if src else ""
                if q.get("comment"):
                    note += f" | {q['comment']}"
                if note:
                    lines.append(note)
                lines.append(q["raw"])
            lines.append("")
    else:
        for q in qs:
            src = q.get("source", "")
            note = f"% nguồn: {src}" if src else ""
            if q.get("comment"):
                note += f" | {q['comment']}"
            if note:
                lines.append(note)
            lines.append(q["raw"])
    return "\n".join(lines).strip() + "\n"


# ============================================================================
#  BỘ LỌC OFFLINE — nạp từ boloccauhoi.xlsx đặt cạnh chương trình
#  5 tầng, ưu tiên từ trên xuống:
#    1. Tên file đề      9D1-1 / 8CC3-2  -> lớp, phân môn, chương, bài
#    2. Tiêu đề trong file  \section, \begin{dang}  -> chương, bài, dạng
#    3. Mã %[8D1Y1-1]    -> mức độ (chính xác)
#    4. Độ dài lời giải  -> mức độ ước lượng
#    5. Từ khóa trong Excel -> khi 4 tầng trên không có dữ liệu
# ============================================================================

BOLOC_FILE = "boloccauhoi.xlsx"

MUCDO_TEN = {1: "Nhận biết", 2: "Thông hiểu",
             3: "Vận dụng", 4: "Vận dụng cao"}

# mã gắn trong câu: %[8D1Y1-1] , %[9D1H1-2] , %[7H1Y4]
_RE_QCODE = re.compile(r"%\[(\d)([A-Z])(\d+)([A-Z])(\d*)(?:-(\d+))?\]")
# tên file đề: 9D1-1 , 8CC3-2 , 8CC1-OTC , 7C4-2 , 7-BDNL-06
_RE_FNAME = re.compile(r"^(\d)\s*(CC|C|D|H|T)?\s*(\d+)?(?:[-_](\d+|OTC))?",
                       re.I)


def _bl_no_accent(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("\u0111", "d").replace("\u0110", "D")


def _bl_norm(s):
    """Chuẩn hóa để so khớp: bỏ dấu, thường hóa, gộp khoảng trắng."""
    return re.sub(r"\s+", " ", _bl_no_accent(s).lower()).strip()


def _bl_parse_pairs(text, default_w=2):
    """'tiếp tuyến:3, đường tròn' -> [('tiep tuyen',3), ('duong tron',2)]"""
    out = []
    for part in re.split(r"[,;\n]", text or ""):
        part = part.strip()
        if not part:
            continue
        w = default_w
        m = re.match(r"^(.*?):\s*([+-]?\d+)\s*$", part)
        if m:
            part, w = m.group(1).strip(), int(m.group(2))
        if part:
            out.append((part, w))
    return out


def _bl_boloc_paths():
    """Các nơi tìm file boloccauhoi.xlsx, theo thứ tự ưu tiên."""
    seen, out = set(), []
    for d in (program_dir(), APP_DIR, os.getcwd()):
        p = os.path.join(d, BOLOC_FILE)
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


class BoLoc:
    """Bộ lọc offline. Nạp một lần khi mở app, dùng lại cho mọi lần lọc."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.path = ""
        self.loaded = False
        self.error = ""
        self.topics = []          # [{lop,ma,pm,chuong,bai,ten,muc,kw,sym}]
        self.thucte = []          # [(tu_khoa, trong_so)]
        self.cue_kho = []
        self.cue_de = []
        self.thresholds = [317, 617, 873]
        self.lv_map = {}          # (lop, ky_tu) -> (ten, bac)
        self.nhan_map = {}        # (lop, ky_tu) -> nhãn riêng (vd Thực tế)
        self.pm_map = {}          # (lop, ky_tu) -> ten
        self.uu_tien_ten_file = True

    # ------------------------------------------------------------------ nạp
    def load(self, path=None):
        self.reset()
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.error = ("Chưa cài thư viện openpyxl.\n"
                          "Mở Command Prompt và chạy:\n"
                          "    pip install openpyxl")
            return False
        cands = [path] if path else _bl_boloc_paths()
        p = next((c for c in cands if c and os.path.exists(c)), None)
        if not p:
            self.error = ("Không tìm thấy %s.\nĐặt file này cạnh chương trình:\n%s"
                          % (BOLOC_FILE, program_dir()))
            return False
        try:
            wb = load_workbook(p, read_only=True, data_only=True)
        except Exception as e:
            self.error = "Không đọc được %s:\n%s" % (BOLOC_FILE, e)
            return False
        try:
            self._read_quyuoc(wb)
            self._read_topics(wb)
            self._read_thucte(wb)
            self._read_mucdo(wb)
        except Exception as e:
            self.error = "Lỗi khi đọc nội dung: %s" % e
            return False
        finally:
            try:
                wb.close()
            except Exception:
                pass
        self.path = p
        self.loaded = True
        return True

    def _rows(self, wb, name):
        if name not in wb.sheetnames:
            return []
        return list(wb[name].iter_rows(values_only=True))

    def _read_quyuoc(self, wb):
        for r in self._rows(wb, "QuyUocMa")[1:]:
            if not r or not any(r):
                continue
            lop_s = str(r[0] or "").strip()
            loai = str(r[1] or "").strip().lower()
            ky = str(r[2] or "").strip().upper()
            ten = str(r[3] or "").strip()
            if lop_s.lower().startswith("uu_tien"):
                self.uu_tien_ten_file = str(r[1] or "CO").strip().upper() != "KHONG"
                continue
            if not ky or len(ky) != 1:
                continue
            lops = ([0] if lop_s in ("*", "") else
                    [int(x) for x in re.findall(r"\d+", lop_s)])
            if "muc" in _bl_norm(loai):
                try:
                    bac = int(r[4])
                except (TypeError, ValueError):
                    bac = 0
                for L in lops:
                    self.lv_map[(L, ky)] = (ten, bac)
            elif "phan mon" in _bl_norm(loai):
                for L in lops:
                    self.pm_map[(L, ky)] = ten
                if "thuc te" in _bl_norm(ten):
                    for L in lops:
                        self.nhan_map[(L, ky)] = ten
            elif "nhan rieng" in _bl_norm(loai):
                for L in lops:
                    self.nhan_map[(L, ky)] = ten

    def _read_topics(self, wb):
        for lop in range(6, 13):
            for r in self._rows(wb, "Lop%d" % lop)[1:]:
                if not r or len(r) < 9:
                    continue
                ten = str(r[5] or "").strip()
                if not ten or ten.startswith("Tên dạng"):
                    continue
                kw = _bl_parse_pairs(str(r[7] or ""))
                extra = _bl_parse_pairs(str(r[10] or "")) if len(r) > 10 else []
                sym = _bl_parse_pairs(str(r[8] or ""))
                if not (kw or extra or sym):
                    continue
                self.topics.append({
                    "lop": lop, "ma": str(r[0] or "").strip(),
                    "nguon": str(r[1] or "").strip(),
                    "pm": str(r[2] or "").strip(),
                    "chuong": str(r[3] or "").strip(),
                    "bai": str(r[4] or "").strip(),
                    "ten": ten, "muc": str(r[6] or "").strip(),
                    "kw": [(_bl_norm(k), w) for k, w in kw + extra],
                    "sym": sym,
                })

    def _read_thucte(self, wb):
        for r in self._rows(wb, "TuKhoaThucTe")[1:]:
            if not r or len(r) < 2:
                continue
            for k, w in _bl_parse_pairs(str(r[1] or "")):
                self.thucte.append((_bl_norm(k), w, str(r[0] or "").strip()))

    # -------- danh mục chương / bài (cho tab Code mẫu) --------
    def chuong_list(self, lop):
        """Danh sách chương (không trùng, giữ thứ tự) của một khối."""
        seen = []
        for t in self.topics:
            if t.get("lop") == lop:
                c = (t.get("chuong") or "").strip()
                if c and c not in seen:
                    seen.append(c)
        return seen

    def bai_list(self, lop, chuong):
        """Danh sách bài (không trùng) của một khối + chương."""
        seen = []
        for t in self.topics:
            if t.get("lop") == lop and (t.get("chuong") or "").strip() == (chuong or "").strip():
                b = (t.get("bai") or "").strip()
                if b and b not in seen:
                    seen.append(b)
        return seen

    def mon_cua_chuong(self, lop, chuong):
        """Suy Đại số / Hình học từ pm của các topic thuộc chương đó."""
        for t in self.topics:
            if t.get("lop") == lop and (t.get("chuong") or "").strip() == (chuong or "").strip():
                pm = (t.get("pm") or "").strip()
                if pm:
                    return pm
        return ""

    def _read_mucdo(self, wb):
        th = []
        for r in self._rows(wb, "DauHieuMucDo")[1:]:
            if not r or len(r) < 3:
                continue
            loai = _bl_norm(str(r[0] or ""))
            val = str(r[1] or "").strip()
            if "nguong loi giai" in loai:
                nums = [int(x) for x in re.findall(r"\d+", val)]
                th.extend(nums)
            elif "cum chi muc kho" in loai:
                self.cue_kho = [(_bl_norm(k), w)
                                for k, w in _bl_parse_pairs(val)]
            elif "cum chi muc de" in loai:
                self.cue_de = [(_bl_norm(k), w)
                               for k, w in _bl_parse_pairs(val)]
        th = sorted(set(th))
        if len(th) >= 3:
            self.thresholds = th[:3]

    # ------------------------------------------------------- tra cứu mức độ
    def level_of_letter(self, lop, ky):
        for key in ((lop, ky), (0, ky)):
            if key in self.lv_map:
                return self.lv_map[key]
        return ("", 0)

    def subject_of_letter(self, lop, ky):
        for key in ((lop, ky), (0, ky)):
            if key in self.pm_map:
                return self.pm_map[key]
        return ""

    def label_of_letter(self, lop, ky):
        """Nhãn riêng không phải mức độ, ví dụ T = Thực tế."""
        for key in ((lop, ky), (0, ky)):
            if key in self.nhan_map:
                return self.nhan_map[key]
        return ""


# ---------------------------------------------------------------------------
#  Phân tích một câu hỏi qua 5 tầng
# ---------------------------------------------------------------------------
def parse_source_name(name):
    """Tách lớp / phân môn / chương / bài từ TÊN FILE đề. Tầng 1."""
    base = os.path.splitext(os.path.basename(name or ""))[0]
    out = {"lop": 0, "pm": "", "chuong": "", "bai": ""}
    m = _RE_FNAME.match(base)
    if not m:
        return out
    try:
        out["lop"] = int(m.group(1))
    except (TypeError, ValueError):
        return out
    tag = (m.group(2) or "").upper()
    if tag == "D":
        out["pm"] = "Đại số"
    elif tag == "H":
        out["pm"] = "Hình học"
    out["chuong"] = m.group(3) or ""
    out["bai"] = m.group(4) or ""
    return out


def analyze_question(q, bl=None, uoc_luong=False):
    """Bổ sung cho câu: lop, pm, chuong, bai, muc, muc_bac, muc_nguon.

    uoc_luong=True thì suy mức độ từ độ dài lời giải cho câu KHÔNG có mã.
    Mặc định TẮT vì độ chính xác đo được chỉ ~42%, thấp hơn đoán bừa.
    """
    raw = q.get("raw", "") or ""
    body = q.get("body", "") or ""
    info = parse_source_name(q.get("source", ""))
    q["lop"] = info["lop"]
    q["pm"] = info["pm"]
    for stale in ("nhan", "thucte", "xungdot_lop"):
        q.pop(stale, None)
    q["chuong_file"] = info["chuong"]
    q["bai_file"] = info["bai"]

    # ---- tầng 3: mã %[...] trong câu
    m = _RE_QCODE.search(raw)
    q["ma"] = m.group(0)[2:-1] if m else ""
    bac, ten_muc, nguon = 0, "", ""
    if m:
        code_lop = int(m.group(1))
        if not q["lop"]:
            q["lop"] = code_lop
        lop_tra = info["lop"] or code_lop
        if bl and bl.loaded:
            ten_muc, bac = bl.level_of_letter(lop_tra, m.group(4))
            pm = bl.subject_of_letter(lop_tra, m.group(2))
            if pm and not q.get("pm"):
                q["pm"] = pm
            # nhãn riêng (T = Thực tế) — lấy từ MÃ nên chính xác tuyệt đối
            for pos in (m.group(2), m.group(4)):
                nh = bl.label_of_letter(lop_tra, pos)
                if nh:
                    q["nhan"] = nh
                    if "thuc te" in _bl_norm(nh):
                        q["thucte"] = "mã"
        if bac:
            nguon = "mã"
        # xung đột lớp giữa tên file và mã
        if info["lop"] and code_lop != info["lop"]:
            q["xungdot_lop"] = "%d/%d" % (info["lop"], code_lop)
            if not (bl and bl.uu_tien_ten_file):
                q["lop"] = code_lop

    # ---- tầng 4: độ dài lời giải — CHỈ để hiển thị, KHÔNG suy ra mức độ
    #
    # Đã kiểm chứng trên 1.194 câu có mã: mọi cách suy mức độ từ độ dài lời
    # giải đều đạt tối đa 41,6% đúng, THẤP HƠN cả việc đoán bừa "Thông hiểu"
    # cho mọi câu (52,0%). Phân bố độ dài của 4 bậc chồng lấn quá nặng.
    # Vì vậy app KHÔNG bịa ra mức độ. Câu không có mã thì để trống, và người
    # dùng chọn: chỉ lọc câu có mã, hoặc nhờ AI chấm (có lưu cache).
    i = body.find("\\loigiai")
    q["dai_loigiai"] = len(body[i:]) if i >= 0 else 0

    if not bac and uoc_luong and q["dai_loigiai"] > 0:
        th = bl.thresholds if (bl and bl.loaded) else [317, 617, 873]
        bac = 1 + sum(1 for t in th if q["dai_loigiai"] >= t)
        nguon = "ước lượng"
        ten_muc = MUCDO_TEN.get(bac, "")

    q["muc_bac"] = bac
    q["muc"] = ten_muc or MUCDO_TEN.get(bac, "")
    q["muc_nguon"] = nguon
    return q


def score_question(q, bl, kw_extra=None, need_thucte=False):
    """Chấm điểm câu theo từ khóa + ký hiệu. Tầng 5. Trả về (điểm, [lý do])."""
    raw = q.get("raw", "") or ""
    txt = _bl_norm(q.get("preview", "") + " " + q.get("body", "")[:2500])
    ctx = _bl_norm(q.get("context", ""))
    diem, why = 0, []

    for k, w in (kw_extra or []):
        k = _bl_norm(k)
        if k and (k in txt or k in ctx):
            diem += w * 2          # từ khóa người dùng gõ: ưu tiên gấp đôi
            why.append(k)

    if need_thucte:
        if q.get("thucte") == "mã":
            diem += 10                 # mã người soạn gán -> chắc chắn nhất
            why.append("mã Thực tế")
        for k, w, nhom in (bl.thucte if bl and bl.loaded else []):
            if k and k in txt:
                diem += w
                why.append(nhom or k)

    return diem, why


def score_topic(q, topic):
    """Điểm khớp giữa một câu và một chủ đề trong bộ lọc."""
    txt = _bl_norm(q.get("preview", "") + " " + q.get("body", "")[:2500])
    ctx = _bl_norm(q.get("context", ""))
    raw = q.get("raw", "") or ""
    d = 0
    for k, w in topic["kw"]:
        if k and (k in txt or k in ctx):
            d += w
    for s, w in topic["sym"]:
        if s and s in raw:
            d += w
    return d


def filter_offline(questions, bl, lops=None, mucs=None, kw_extra=None,
                   need_thucte=False, chuong_bai=None, sort_easy_first=True,
                   uoc_luong=False, chi_cau_co_ma=False):
    """Lọc hoàn toàn trên máy. Trả về danh sách câu đã chấm điểm, đã xếp."""
    out = []
    kw_extra = _bl_parse_pairs(kw_extra) if isinstance(kw_extra, str) \
        else (kw_extra or [])
    for q in questions:
        analyze_question(q, bl, uoc_luong)
        if chi_cau_co_ma and not q.get("ma"):
            continue
        if lops and q.get("lop") not in lops:
            continue
        if mucs and q.get("muc_bac") and q["muc_bac"] not in mucs:
            continue
        if mucs and not q.get("muc_bac"):
            continue
        if chuong_bai:
            c = (q.get("context") or "") + " " + (q.get("source") or "")
            if not any(x in c for x in chuong_bai):
                continue
        d, why = score_question(q, bl, kw_extra, need_thucte)
        if (kw_extra or need_thucte) and d <= 0:
            continue
        q["diem"] = d
        q["ly_do"] = ", ".join(why[:4])
        out.append(q)
    # Câu CHƯA RÕ mức độ (bậc 0) luôn xếp CUỐI, không lẫn vào nhóm dễ.
    def _key(x):
        b = x.get("muc_bac", 0)
        if not b:
            return (2, 0, -x.get("diem", 0))
        return (1, b if sort_easy_first else -b, -x.get("diem", 0))

    if sort_easy_first:
        out.sort(key=_key)
    return out


def split_text_chunks(text, chunk_chars):
    return structured_chunks(text, chunk_chars)


# ============================================================================
#  TÁCH TRANG PDF
# ============================================================================

def split_pdf_pages(path):
    """Lazy indexed PDF pages; serialize only the page about to be sent."""
    if PdfReader is None:
        raise ApiError("Thiếu thư viện pypdf.")
    class Pages:
        def __init__(self):
            self.stream = open(path, "rb")
            try:
                self.reader = PdfReader(self.stream)
                if self.reader.is_encrypted and not self.reader.decrypt(""):
                    raise ApiError("PDF có mật khẩu. Hãy mở khóa trước khi chuyển.")
            except BaseException:
                self.stream.close()
                raise
        def __len__(self):
            return len(self.reader.pages)
        def __getitem__(self, i):
            writer = PdfWriter()
            writer.add_page(self.reader.pages[i])
            data = io.BytesIO()
            writer.write(data)
            return data.getvalue()
        def close(self):
            self.stream.close()
    return Pages()


# ============================================================================
#  LƯU / NẠP TIẾN ĐỘ (tiếp tục từ chỗ dừng)
# ============================================================================

def file_task_key(path, task, cfg=None):
    cfg = cfg if cfg is not None else load_cfg()
    with open(path, "rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return fingerprint(task, cfg, digest.digest())


def progress_path(key):
    # làm sạch ký tự không hợp lệ cho tên file (vd key "images:img2latex:5")
    safe = re.sub(r'[<>:"/\\|?*\s]+', "_", str(key))
    return os.path.join(PROGRESS_DIR, safe + ".json")


def load_progress(key):
    try:
        with open(progress_path(key), "r", encoding="utf-8") as f:
            data = json.load(f)
        total = data.get("total")
        if type(total) is not int or total < 0 or not isinstance(data.get("results"), dict):
            return None
        data["results"] = {k: v for k, v in data["results"].items()
                           if isinstance(k, str) and k.isdigit() and str(int(k)) == k
                           and int(k) < total and isinstance(v, str) and v.strip()}
        return data
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def save_progress(key, data):
    ensure_dirs()
    atomic_save_json(progress_path(key), data, indent=None)


def clear_progress(key):
    try:
        os.remove(progress_path(key))
    except OSError:
        pass


# ============================================================================
#  LUỒNG XỬ LÝ NỀN
# ============================================================================

class DocxToPdfWorker(ManagedThread):
    """Xuất .docx → PDF (qua Word COM) ở LUỒNG NỀN riêng, để không treo giao
    diện. Nếu xuất được PDF: phát pdf_ready(pdf_path). Nếu không (không phải
    Windows / thiếu Word / lỗi): phát fallback_text(text, warns) để lùi về đọc
    trực tiếp .docx."""
    progress = Signal(str)
    pdf_ready = Signal(str)                # đường dẫn PDF
    fallback_text = Signal(str, list)      # (text đọc trực tiếp, warns)
    failed = Signal(str)

    def __init__(self, cfg, path):
        super().__init__()
        self.cfg = cfg
        self.path = path
        self._stop = False

    def request_stop(self):
        self._stop = True

    def run(self):
        try:
            if self.cfg.get("auto_word2pdf", True):
                try:
                    pdf = convert_docx_to_pdf(
                        self.path, self.cfg,
                        status_cb=lambda m: self.progress.emit(m),
                        stop_check=lambda: self._stop)
                    self.pdf_ready.emit(pdf)
                    return
                except StopRequested:
                    self.fallback_text.emit("", ["__stopped__"])
                    return
                except WordToPdfError as e:
                    # lùi về đọc trực tiếp .docx (chỉ text + công thức OMML)
                    warns = [
                        "Không xuất được PDF từ Word nên không vẽ được hình.\n"
                        f"Lý do: {e}\n\n"
                        "App đã chuyển sang đọc trực tiếp .docx (chỉ lấy chữ và "
                        "công thức Equation/OMML; hình vẽ và công thức "
                        "MathType-OLE sẽ không có)."]
                    text = extract_docx_text(self.path, warn_list=warns)
                    self.fallback_text.emit(text, warns)
                    return
            # tắt Word→PDF: đọc trực tiếp
            warns = []
            text = extract_docx_text(self.path, warn_list=warns)
            self.fallback_text.emit(text, warns)
        except StopRequested:
            self.fallback_text.emit("", ["__stopped__"])
        except Exception:
            self.failed.emit("Lỗi khi xử lý file Word:\n"
                             + traceback.format_exc())



class BaseWorker(ManagedThread):
    progress = Signal(int, int, str)     # done, total, message
    partial = Signal(str)                # kết quả tạm (ghép tới hiện tại)
    finished_ok = Signal(str)            # kết quả đầy đủ
    stopped = Signal(str)                # dừng giữa chừng (kèm kết quả tạm)
    failed = Signal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = json.loads(json.dumps(cfg))
        self._stop = False

    def request_stop(self):
        self._stop = True

    def _stopped(self):
        return self._stop


class PdfWorker(BaseWorker):
    """PDF → LaTeX hoặc PDF → Word: tách từng trang, gọi API, ghép full."""

    def __init__(self, cfg, pdf_path, task, resume=True,
                 progress_key=None, cleanup_pdf=False):
        super().__init__(cfg)
        self.pdf_path = pdf_path
        self.task = task            # "pdf2latex" | "pdf2word" | "word2latex"
        self.resume = resume
        self.key = progress_key or file_task_key(pdf_path, task, cfg)
        self.cleanup_pdf = cleanup_pdf

    def _cleanup(self):
        if self.cleanup_pdf:
            folder = os.path.dirname(os.path.abspath(self.pdf_path))
            if os.path.basename(folder).startswith("word2pdf_"):
                shutil.rmtree(folder, ignore_errors=True)

    def _merge(self, results, total):
        parts = []
        for i in range(total):
            r = results.get(str(i))
            if r:
                parts.append(remove_blank_lines(strip_code_fences(r)))
        return "\n".join(parts)

    def run(self):
        pages = None
        try:
            sys_prompt = build_system_prompt(self.cfg, self.task)
            self.progress.emit(0, 0, "Đang tách trang PDF...")
            pages = split_pdf_pages(self.pdf_path)
            total = len(pages)
            if total == 0:
                self.failed.emit("File PDF không có trang nào.")
                return
            results = {}
            if self.resume:
                pg = load_progress(self.key)
                if pg and pg.get("total") == total:
                    results = pg.get("results", {})
            done0 = len(results)
            if done0:
                self.progress.emit(done0, total,
                                   f"Tiếp tục từ chỗ dừng: đã xong {done0}/{total} trang.")
            wait = float(self.cfg.get("wait_between_pages", 1.0))
            for i in range(total):
                if self._stop:
                    save_progress(self.key, {"total": total, "results": results})
                    self.stopped.emit(self._merge(results, total))
                    return
                if str(i) in results:
                    continue
                self.progress.emit(len(results), total,
                                   f"Đang xử lý trang {i + 1}/{total}...")
                prev_tail = ""
                if i > 0 and str(i - 1) in results:
                    prev_tail = strip_code_fences(results[str(i - 1)])[-600:]
                b64 = base64.b64encode(pages[i]).decode()
                user_parts = [
                    {"kind": "pdf", "b64": b64},
                    {"kind": "text",
                     "text": page_instruction(i + 1, total, prev_tail)},
                ]
                try:
                    text = ai_generate(
                        self.cfg, sys_prompt, user_parts,
                        stop_check=self._stopped,
                        status_cb=lambda m, _i=i: self.progress.emit(
                            len(results), total, f"Trang {_i + 1}/{total}: {m}"))
                except StopRequested:
                    save_progress(self.key, {"total": total, "results": results})
                    self.stopped.emit(self._merge(results, total))
                    return
                results[str(i)] = text
                save_progress(self.key, {"total": total, "results": results})
                self.partial.emit(self._merge(results, total))
                self.progress.emit(len(results), total,
                                   f"Xong trang {i + 1}/{total}.")
                if wait > 0 and i < total - 1:
                    t_end = time.time() + wait
                    while time.time() < t_end:
                        if self._stop:
                            break
                        time.sleep(0.1)
            full = self._merge(results, total)
            clear_progress(self.key)
            self.finished_ok.emit(full)
        except ApiError as e:
            self.failed.emit(str(e))
        except Exception:
            self.failed.emit("Lỗi không mong muốn:\n" + traceback.format_exc())

        finally:
            if pages is not None and hasattr(pages, "close"):
                pages.close()
            self._cleanup()


class ImageWorker(BaseWorker):
    """Ảnh → LaTeX (img2latex) hoặc Ảnh → Word (img2word): xử lý lần lượt từng
    ảnh, nối ngữ cảnh giữa các ảnh, ghép full. Lưu tiến độ để tiếp tục được."""

    def __init__(self, cfg, images, task, key=None, resume=True):
        super().__init__(cfg)
        # images: list các dict {"b64":..., "mime":...}
        self.images = images
        self.task = task            # "img2latex" | "img2word"
        self.key = fingerprint(task, cfg, json.dumps(images, sort_keys=True)) if key else None
        self.resume = resume

    def _merge(self, results, total):
        parts = []
        for i in range(total):
            r = results.get(str(i))
            if r:
                parts.append(remove_blank_lines(strip_code_fences(r)))
        return "\n".join(parts)

    def run(self):
        try:
            sys_prompt = build_system_prompt(self.cfg, self.task)
            total = len(self.images)
            if total == 0:
                self.failed.emit("Chưa có ảnh nào để chuyển.")
                return
            results = {}
            if self.resume and self.key:
                pg = load_progress(self.key)
                if pg and pg.get("total") == total:
                    results = pg.get("results", {})
            done0 = len(results)
            if done0:
                self.progress.emit(done0, total,
                                   f"Tiếp tục từ chỗ dừng: đã xong {done0}/{total} ảnh.")
            wait = float(self.cfg.get("wait_between_pages", 1.0))
            for i in range(total):
                if self._stop:
                    if self.key:
                        save_progress(self.key,
                                      {"total": total, "results": results})
                    self.stopped.emit(self._merge(results, total))
                    return
                if str(i) in results:
                    continue
                self.progress.emit(len(results), total,
                                   f"Đang xử lý ảnh {i + 1}/{total}...")
                prev_tail = ""
                if i > 0 and str(i - 1) in results:
                    prev_tail = strip_code_fences(results[str(i - 1)])[-600:]
                img = self.images[i]
                user_parts = [
                    {"kind": "image", "b64": img["b64"],
                     "mime": img.get("mime", "image/png")},
                    {"kind": "text",
                     "text": image_instruction(i + 1, total, prev_tail)},
                ]
                try:
                    text = ai_generate(
                        self.cfg, sys_prompt, user_parts,
                        stop_check=self._stopped,
                        status_cb=lambda m, _i=i: self.progress.emit(
                            len(results), total, f"Ảnh {_i + 1}/{total}: {m}"))
                except StopRequested:
                    if self.key:
                        save_progress(self.key,
                                      {"total": total, "results": results})
                    self.stopped.emit(self._merge(results, total))
                    return
                results[str(i)] = text
                if self.key:
                    save_progress(self.key,
                                  {"total": total, "results": results})
                self.partial.emit(self._merge(results, total))
                self.progress.emit(len(results), total,
                                   f"Xong ảnh {i + 1}/{total}.")
                if wait > 0 and i < total - 1:
                    t_end = time.time() + wait
                    while time.time() < t_end:
                        if self._stop:
                            break
                        time.sleep(0.1)
            full = self._merge(results, total)
            if self.key:
                clear_progress(self.key)
            self.finished_ok.emit(full)
        except ApiError as e:
            self.failed.emit(str(e))
        except Exception:
            self.failed.emit("Lỗi không mong muốn:\n" + traceback.format_exc())


# ============================================================================
#  LỌC CÂU HỎI BẰNG AI (phân dạng hình học, lọc theo yêu cầu, chấm độ khó)
# ============================================================================

LEVEL_NAMES = {1: "Nhận biết", 2: "Thông hiểu",
               3: "Vận dụng", 4: "Vận dụng cao"}


def _q_digest(q, max_len=None):
    """Rút gọn một câu để gửi cho AI (tiết kiệm token, giữ đủ ý)."""
    body = q.get("body", "") or ""
    p = body.find("\\loigiai")
    if p >= 0:                       # bỏ lời giải, chỉ giữ đề
        body = body[:p]
    body = re.sub(r"%[^\n]*", " ", body)
    body = re.sub(r"\s+", " ", body).strip()
    if max_len is not None and len(body) > max_len:
        body = body[:max_len] + "…"
    parts = [f"[{q['idx']}]"]
    if q.get("context"):
        parts.append(f"(vị trí: {q['context']})")
    if q.get("figure"):
        parts.append("(CÓ HÌNH VẼ TikZ)")
    parts.append(body)
    return " ".join(parts)


def build_filter_prompt(crit):
    """System prompt cho việc lọc. crit là dict tiêu chí (xem FilterWorker)."""
    mode = crit.get("mode", "type")
    need_level = bool(crit.get("sort"))
    lines = [
        "Bạn là trợ lý phân loại câu hỏi Toán THCS/THPT của giáo viên Việt Nam.",
        "Bạn nhận một DANH SÁCH câu hỏi, mỗi câu bắt đầu bằng số thứ tự trong "
        "ngoặc vuông, ví dụ [3].",
        "",
        "NHIỆM VỤ:",
    ]
    n = 0
    fields = ['"id": <số trong ngoặc vuông>']

    if mode == "req":
        n += 1
        lines.append(
            f'{n}. LỌC: xác định câu nào thỏa mãn yêu cầu sau của giáo viên:\n'
            f'   "{crit.get("requirement", "")}"\n'
            f'   Đặt "match": true nếu câu thỏa mãn, false nếu không. '
            f'Hiểu yêu cầu theo NGHĨA nội dung Toán, không chỉ so khớp chữ.')
        fields.append('"match": true/false')

    if need_level:
        n += 1
        lines.append(
            f'{n}. ĐỘ KHÓ: chấm mức độ của câu vào trường "level":\n'
            f'   1 = nhận biết, 2 = thông hiểu, 3 = vận dụng, 4 = vận dụng cao.\n'
            f'   Chấm theo yêu cầu tư duy thực sự của đề, không theo độ dài.')
        fields.append('"level": <1-4>')

    lines += [
        "",
        "QUY ĐỊNH ĐẦU RA — RẤT QUAN TRỌNG:",
        "- Chỉ trả về JSON thuần, KHÔNG lời dẫn, KHÔNG giải thích, "
        "KHÔNG bọc trong ``` hay ```json.",
        "- JSON là một MẢNG, mỗi phần tử ứng với MỘT câu trong danh sách, "
        "theo đúng thứ tự và ĐỦ mọi câu.",
        "- Mỗi phần tử có dạng:",
        "  {" + ", ".join(fields) + "}",
        "- Không thêm trường nào khác. Không bỏ sót câu nào.",
    ]
    return "\n".join(lines)


def parse_filter_json(text, valid_ids):
    """Đọc JSON kết quả phân loại, bỏ qua rác bao quanh nếu có."""
    t = strip_code_fences(text or "").strip()
    if not t:
        raise ApiError("AI trả kết quả lọc rỗng.")
    if not t.startswith("["):
        a, b = t.find("["), t.rfind("]")
        if a >= 0 and b > a:
            t = t[a:b + 1]
    try:
        data = json.loads(t)
    except (ValueError, TypeError) as exc:
        raise ApiError("AI trả JSON bộ lọc không hợp lệ.") from exc
    if not isinstance(data, list):
        raise ApiError("Kết quả bộ lọc phải là danh sách.")
    out = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            raw_id = item.get("id")
            if type(raw_id) is not int and not (isinstance(raw_id, str) and raw_id.isdigit()):
                raise ValueError()
            qid = int(raw_id)
        except (TypeError, ValueError):
            continue
        if qid not in valid_ids or qid in out:
            raise ApiError("AI trả mã câu không hợp lệ hoặc trùng lặp.")
        rec = {}
        if "match" in item:
            try:
                rec["match"] = parse_boolean(item["match"])
            except ValueError as exc:
                raise ApiError(str(exc)) from exc
        if "kind" in item:
            k = str(item.get("kind") or "").strip().lower()
            rec["kind"] = k if k in ("alg", "geo") else ""
        if "level" in item:
            try:
                if type(item["level"]) is not int and not (isinstance(item["level"], str) and item["level"] in ("1", "2", "3", "4")):
                    raise ValueError()
                lv = int(item["level"])
                rec["level"] = lv if 1 <= lv <= 4 else 0
            except (TypeError, ValueError):
                rec["level"] = 0
        out[qid] = rec
    if set(out) != set(valid_ids):
        raise ApiError("AI trả thiếu câu trong lô lọc; chưa áp dụng kết quả.")
    return out


class FilterWorker(ManagedThread):
    """Lọc câu hỏi theo MỘT trong ba chế độ độc lập:
      mode="type" : lọc theo loại câu (quy tắc, không cần AI)
      mode="form" : lọc theo dạng — Đại số và/hoặc Hình học, mỗi mảng có thể
                    kèm yêu cầu riêng
      mode="req"  : lọc theo một yêu cầu mô tả bằng lời
    Mọi chế độ đều có thể xếp kết quả từ dễ đến khó."""
    progress = Signal(int, int, str)
    finished_ok = Signal(list)
    stopped = Signal(list)
    failed = Signal(str)

    def __init__(self, cfg, questions, crit, batch_size=12):
        super().__init__()
        self.cfg = cfg
        self.questions = questions
        self.crit = dict(crit or {})
        self.batch_size = max(4, int(batch_size))
        self._stop = False

    def request_stop(self):
        self._stop = True

    def _needs_ai(self):
        c = self.crit
        if c.get("sort"):
            return True
        if c.get("mode") == "req" and (c.get("requirement") or "").strip():
            return True
        return False

    def run(self):
        try:
            c = self.crit
            mode = c.get("mode", "type")
            qs = [dict(q) for q in self.questions]
            for q in qs:
                q.pop("match", None)

            # ---- chế độ 1: lọc theo loại câu (quy tắc) ----
            if mode == "type":
                types = set(c.get("qtypes") or [])
                if types:
                    qs = [q for q in qs if q.get("qtype") in types]

            if not qs:
                self.finished_ok.emit([])
                return

            # ---- gọi AI khi cần ----
            if self._needs_ai():
                sysp = build_filter_prompt(c)
                batches = [qs[i:i + self.batch_size]
                           for i in range(0, len(qs), self.batch_size)]
                total = len(batches)
                for bi, batch in enumerate(batches, 1):
                    if self._stop:
                        self.stopped.emit([])
                        return
                    self.progress.emit(bi - 1, total,
                                       f"AI đang xem lô {bi}/{total} "
                                       f"({len(batch)} câu)...")
                    listing = "\n\n".join(_q_digest(q) for q in batch)
                    ids = {q["idx"] for q in batch}
                    try:
                        raw = ai_generate(
                            self.cfg, sysp,
                            [{"kind": "text",
                              "text": "DANH SÁCH CÂU HỎI:\n\n" + listing}],
                            stop_check=lambda: self._stop,
                            status_cb=lambda m, _b=bi: self.progress.emit(
                                _b - 1, total, f"Lô {_b}/{total}: {m}"))
                    except StopRequested:
                        self.stopped.emit([])
                        return
                    res = parse_filter_json(raw, ids)
                    for q in batch:
                        r = res[q["idx"]]
                        required = ({"match"} if mode == "req" else set()) | ({"level"} if c.get("sort") else set())
                        if not required.issubset(r) or (c.get("sort") and not r.get("level")):
                            raise ApiError("AI trả thiếu nhãn lọc hoặc mức độ hợp lệ.")
                        for k in ("match", "level"):
                            if k in r:
                                q[k] = r[k]
                    self.progress.emit(bi, total, f"Xong lô {bi}/{total}.")

            # ---- áp điều kiện sau khi AI đã gán nhãn ----
            if mode == "req":
                if (c.get("requirement") or "").strip():
                    qs = [q for q in qs if q.get("match", False)]

            # ---- xếp dễ → khó ----
            if c.get("sort"):
                qs.sort(key=lambda q: (q.get("level") or 5, q.get("idx", 0)))

            self.finished_ok.emit(qs)
        except ApiError as e:
            self.failed.emit(str(e))
        except Exception:
            self.failed.emit("Lỗi khi lọc câu hỏi:\n" + traceback.format_exc())


class TextChunksWorker(BaseWorker):
    """Word → LaTeX / Làm đẹp Word: chia phần văn bản, gọi API, ghép full."""

    def __init__(self, cfg, text, task, key=None, resume=True):
        super().__init__(cfg)
        self.text = text
        self.task = task           # "word2latex" | "beautyword"
        self.key = fingerprint(task, cfg, text) if key else None
        self.resume = resume

    def _merge(self, results, total):
        parts = []
        for i in range(total):
            r = results.get(str(i))
            if r:
                parts.append(remove_blank_lines(strip_code_fences(r)))
        return "\n".join(parts)

    def run(self):
        try:
            sys_prompt = build_system_prompt(self.cfg, self.task)
            chunks = split_text_chunks(
                self.text, int(self.cfg.get("chunk_chars", 9000)))
            total = len(chunks)
            results = {}
            if self.resume and self.key:
                pg = load_progress(self.key)
                if pg and pg.get("total") == total:
                    results = pg.get("results", {})
                    if results:
                        self.progress.emit(
                            len(results), total,
                            f"Tiếp tục từ chỗ dừng: đã xong {len(results)}/{total} phần.")
            wait = float(self.cfg.get("wait_between_pages", 1.0))
            for i in range(total):
                if self._stop:
                    if self.key:
                        save_progress(self.key,
                                      {"total": total, "results": results})
                    self.stopped.emit(self._merge(results, total))
                    return
                if str(i) in results:
                    continue
                self.progress.emit(len(results), total,
                                   f"Đang xử lý phần {i + 1}/{total}...")
                prev_tail = ""
                if i > 0 and str(i - 1) in results:
                    prev_tail = strip_code_fences(results[str(i - 1)])[-600:]
                user_parts = [{"kind": "text", "text": chunk_instruction(
                    i + 1, total, prev_tail, chunks[i])}]
                try:
                    text = ai_generate(
                        self.cfg, sys_prompt, user_parts,
                        stop_check=self._stopped,
                        status_cb=lambda m, _i=i: self.progress.emit(
                            len(results), total, f"Phần {_i + 1}/{total}: {m}"))
                except StopRequested:
                    if self.key:
                        save_progress(self.key,
                                      {"total": total, "results": results})
                    self.stopped.emit(self._merge(results, total))
                    return
                results[str(i)] = text
                if self.key:
                    save_progress(self.key, {"total": total, "results": results})
                self.partial.emit(self._merge(results, total))
                self.progress.emit(len(results), total,
                                   f"Xong phần {i + 1}/{total}.")
                if wait > 0 and i < total - 1:
                    _sleep_interruptible(wait, self._stopped)
            full = self._merge(results, total)
            if self.key:
                clear_progress(self.key)
            self.finished_ok.emit(full)
        except StopRequested:
            if self.key:
                save_progress(self.key, {"total": total, "results": results})
            self.stopped.emit(self._merge(results, total))
        except ApiError as e:
            self.failed.emit(str(e))
        except Exception:
            self.failed.emit("Lỗi không mong muốn:\n" + traceback.format_exc())

# ============================================================================
#  XUẤT FILE KẾT QUẢ
# ============================================================================

def export_tex(text, path):
    folder = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix=".mathtikz-export-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def export_docx(text, path):
    if _pydocx is None:
        raise ApiError("Thiếu thư viện python-docx. "
                       "Chạy: pip install python-docx")
    doc = _pydocx.Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    from docx.shared import Pt
    style.font.size = Pt(12)
    for line in text.splitlines():
        doc.add_paragraph(line)
    fd, temporary = tempfile.mkstemp(prefix=".mathtikz-export-", suffix=".docx",
                                     dir=os.path.dirname(os.path.abspath(path)))
    os.close(fd)
    try:
        doc.save(temporary)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


# ============================================================================
#  HỘP THOẠI CÀI ĐẶT
# ============================================================================

class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        # bản nháp cấu hình từng nhà cung cấp (chỉnh xong bấm Lưu mới ghi)
        self._store = json.loads(json.dumps(cfg.get("providers", {})))
        for pid, p in PROVIDERS.items():
            self._store.setdefault(pid, {"api_key": "",
                                         "base_url": p["base_url"],
                                         "model": p["models"][0]})
        self._pid = cfg.get("provider", "gemini")
        if self._pid not in PROVIDERS:
            self._pid = "gemini"

        self.setWindowTitle("Cài đặt — MathConvert Pro")
        self.setMinimumWidth(640)
        self.resize(680, 720)

        # Bố cục ngoài: vùng cuộn (form) + hàng nút Lưu/Hủy cố định bên dưới
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form_host = QWidget()
        lay = QFormLayout(form_host)
        lay.setSpacing(10)
        lay.setContentsMargins(18, 16, 18, 16)
        scroll.setWidget(form_host)
        outer.addWidget(scroll, 1)

        self.cb_provider = QComboBox()
        for pid, p in PROVIDERS.items():
            self.cb_provider.addItem(p["name"], pid)
        self.cb_provider.setCurrentIndex(
            list(PROVIDERS).index(self._pid))
        self.cb_provider.currentIndexChanged.connect(self._on_provider_changed)
        lay.addRow("Nhà cung cấp API:", self.cb_provider)

        self.ed_base = QLineEdit()
        self.ed_base.setPlaceholderText("Base URL của API...")
        lay.addRow("Base URL:", self.ed_base)

        # ----- danh sách API key (tối đa MAX_KEYS) -----
        keys_box = QWidget()
        kv = QVBoxLayout(keys_box)
        kv.setContentsMargins(0, 0, 0, 0)
        kv.setSpacing(6)
        self.keys_area = QWidget()
        self.keys_layout = QVBoxLayout(self.keys_area)
        self.keys_layout.setContentsMargins(0, 0, 0, 0)
        self.keys_layout.setSpacing(6)
        kv.addWidget(self.keys_area)
        self.key_rows = []

        krow = QHBoxLayout()
        self.b_add_key = QPushButton("➕  Thêm key")
        self.b_add_key.setToolTip(
            f"Thêm API key dự phòng (tối đa {MAX_KEYS} key). Key này hết lượt "
            "thì app tự chuyển sang key kế tiếp.")
        self.b_add_key.clicked.connect(lambda: self._add_key_row("", focus=True))
        self.chk_show = QCheckBox("Hiện key")
        self.chk_show.toggled.connect(self._toggle_echo)
        self.b_imp_key = QPushButton("📥 Nhập")
        self.b_imp_key.setProperty("secondary", True)
        self.b_imp_key.setToolTip(
            "Nhập key từ file đã lưu (.json hoặc .txt mỗi dòng một key).")
        self.b_imp_key.clicked.connect(self.import_keys)
        self.b_exp_key = QPushButton("📤 Xuất")
        self.b_exp_key.setProperty("secondary", True)
        self.b_exp_key.setToolTip(
            "Lưu toàn bộ key ra file để sao lưu hoặc dùng ở máy khác.")
        self.b_exp_key.clicked.connect(self.export_keys)
        self.lb_count = QLabel("")
        self.lb_count.setStyleSheet("color:#8b93a1;")
        krow.addWidget(self.b_add_key)
        krow.addWidget(self.chk_show)
        krow.addSpacing(10)
        krow.addWidget(self.b_imp_key)
        krow.addWidget(self.b_exp_key)
        krow.addStretch(1)
        krow.addWidget(self.lb_count)
        kv.addLayout(krow)
        lay.addRow(f"API key (tối đa {MAX_KEYS}):", keys_box)

        self.lb_hint = QLabel("")
        self.lb_hint.setOpenExternalLinks(True)
        self.lb_hint.setWordWrap(True)
        lay.addRow("", self.lb_hint)

        self.cb_model = QComboBox()
        self.cb_model.setEditable(True)
        self.cb_model.lineEdit().setPlaceholderText("Tải danh sách model hoặc nhập tên model của dịch vụ")
        lay.addRow("Model:", self.cb_model)
        b_models = QPushButton("Tải model khả dụng từ nhà cung cấp")
        b_models.clicked.connect(self.refresh_models)
        lay.addRow("", b_models)

        b_test = QPushButton("🔌 Kiểm tra kết nối")
        b_test.setToolTip("Thử lần lượt từng key và báo key nào dùng được.")
        b_test.clicked.connect(self.test_connection)
        lay.addRow("", b_test)

        self.chk_word2pdf = QCheckBox("Giữ hình khi chuyển Word qua PDF")
        self.chk_word2pdf.setChecked(bool(cfg.get("auto_word2pdf", True)))
        self.chk_word2pdf.setToolTip("Cần Microsoft Word trên máy. Tắt để đọc chữ và công thức trực tiếp từ DOCX.")
        lay.addRow("Word → LaTeX:", self.chk_word2pdf)
        compiler = QPushButton("Cài đặt biên dịch LaTeX")
        compiler.clicked.connect(lambda: self.parent().window().panel_tz.open_settings())
        lay.addRow("TikZ:", compiler)

        updates = QPushButton("Cập nhật ứng dụng")
        updates.clicked.connect(self.open_updates)
        lay.addRow("Phiên bản:", updates)

        # Hàng nút Lưu/Hủy CỐ ĐỊNH dưới cùng (ngoài vùng cuộn)
        btns = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Save).setText("Lưu")
        btns.button(QDialogButtonBox.Cancel).setText("Hủy")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        btn_bar = QWidget()
        btn_bar.setStyleSheet("background:#254CB0; border-top:1px solid #6B8BDE;")
        bh = QHBoxLayout(btn_bar)
        bh.setContentsMargins(18, 10, 18, 10)
        bh.addStretch(1)
        bh.addWidget(btns)
        outer.addWidget(btn_bar)

        self._load_provider_fields(self._pid)
        polish(self)

    # ----- quản lý các dòng nhập key -----
    def _add_key_row(self, text="", focus=False):
        if len(self.key_rows) >= MAX_KEYS:
            QMessageBox.information(
                self, "Giới hạn key",
                f"Chỉ thêm được tối đa {MAX_KEYS} key cho mỗi nhà cung cấp.")
            return
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        lb = QLabel("")
        lb.setFixedWidth(22)
        lb.setStyleSheet("color:#8b93a1;")
        ed = QLineEdit(text)
        ed.setEchoMode(QLineEdit.Normal if self.chk_show.isChecked()
                       else QLineEdit.Password)
        ed.setPlaceholderText("Dán API key vào đây...")
        b_del = QPushButton("✕")
        b_del.setFixedWidth(32)
        b_del.setToolTip("Xóa key này")
        b_del.clicked.connect(lambda: self._del_key_row(row))
        h.addWidget(lb)
        h.addWidget(ed, 1)
        h.addWidget(b_del)
        self.keys_layout.addWidget(row)
        self.key_rows.append({"w": row, "ed": ed, "lb": lb})
        self._renumber_keys()
        if focus:
            ed.setFocus()

    def _del_key_row(self, row_widget):
        for i, r in enumerate(self.key_rows):
            if r["w"] is row_widget:
                self.key_rows.pop(i)
                row_widget.setParent(None)
                row_widget.deleteLater()
                break
        if not self.key_rows:
            self._add_key_row("")
        self._renumber_keys()

    def _clear_key_rows(self):
        for r in self.key_rows:
            r["w"].setParent(None)
            r["w"].deleteLater()
        self.key_rows = []

    def _renumber_keys(self):
        for i, r in enumerate(self.key_rows, 1):
            r["lb"].setText(f"#{i}")
        n = len(self.key_rows)
        self.lb_count.setText(f"{n}/{MAX_KEYS} key")
        self.b_add_key.setEnabled(n < MAX_KEYS)

    def _toggle_echo(self, on):
        for r in self.key_rows:
            r["ed"].setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)

    def _current_keys(self):
        return _norm_keys([r["ed"].text() for r in self.key_rows])

    # ----- nhập / xuất key -----
    def export_keys(self):
        """Lưu key của TẤT CẢ nhà cung cấp ra một file .json để sao lưu."""
        self._stash_fields()
        data = {"app": APP_NAME, "kind": "api-keys", "version": 1,
                "providers": {}}
        total = 0
        for pid, s in self._store.items():
            keys = _norm_keys(s.get("api_keys"))
            if not keys:
                continue
            data["providers"][pid] = {
                "name": PROVIDERS.get(pid, {}).get("name", pid),
                "api_keys": keys,
                "base_url": s.get("base_url", ""),
                "model": s.get("model", ""),
            }
            total += len(keys)
        if total == 0:
            QMessageBox.information(self, "Chưa có key",
                                    "Chưa nhập key nào để xuất.")
            return
        if QMessageBox.warning(
                self, "Lưu ý bảo mật",
                f"File xuất ra chứa {total} API key ở dạng ĐỌC ĐƯỢC.\n"
                "Hãy giữ file này riêng tư, đừng gửi cho người khác hay "
                "tải lên mạng.\n\nTiếp tục xuất?",
                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu file key", "mathtikz-api-keys.json",
            "JSON (*.json);;Văn bản (*.txt)")
        if not path:
            return
        try:
            if path.lower().endswith(".txt"):
                lines = []
                for pid, d in data["providers"].items():
                    lines.append(f"# {d['name']} ({pid})")
                    lines.extend(d["api_keys"])
                    lines.append("")
                with open(path, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines))
            else:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.critical(self, "Lỗi ghi file", str(e))
            return
        QMessageBox.information(
            self, "Đã xuất key",
            f"Đã lưu {total} key vào:\n{path}")

    def import_keys(self):
        """Nạp key từ file .json (do app xuất) hoặc .txt (mỗi dòng một key)."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file key", "",
            "File key (*.json *.txt);;JSON (*.json);;Văn bản (*.txt)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                raw = f.read()
        except Exception as e:
            QMessageBox.critical(self, "Lỗi đọc file", str(e))
            return

        imported = {}          # pid -> list key
        is_json_file = path.lower().endswith(".json")
        try:
            data = json.loads(raw)
        except Exception:
            data = None
            if is_json_file:
                QMessageBox.warning(
                    self, "File JSON hỏng",
                    "Không đọc được nội dung file .json này (sai định dạng).\n"
                    "Hãy chọn đúng file do app xuất ra, hoặc dùng file .txt "
                    "mỗi dòng một key.")
                return

        def _looks_like_key(s):
            s = (s or "").strip()
            return (len(s) >= 8 and " " not in s and "\t" not in s
                    and not s.startswith("#"))

        if isinstance(data, dict) and isinstance(data.get("providers"), dict):
            for pid, d in data["providers"].items():
                if pid in PROVIDERS and isinstance(d, dict):
                    ks = _norm_keys(d.get("api_keys"))
                    if ks:
                        imported[pid] = ks
        elif isinstance(data, list):
            imported[self._pid] = _norm_keys(
                [k for k in data if _looks_like_key(str(k))])
        else:
            # file .txt: mỗi dòng một key, bỏ dòng chú thích và dòng rác
            ks = [ln.strip() for ln in raw.splitlines()
                  if _looks_like_key(ln)]
            if ks:
                imported[self._pid] = _norm_keys(ks)

        if not imported:
            QMessageBox.warning(
                self, "Không đọc được key",
                "File không chứa key hợp lệ.\n\nĐịnh dạng nhận được:\n"
                "• .json do chính app xuất ra\n"
                "• .txt mỗi dòng một key")
            return

        n_key = sum(len(v) for v in imported.values())
        names = ", ".join(PROVIDERS[p]["name"] for p in imported)
        ans = QMessageBox.question(
            self, "Nhập key",
            f"Tìm thấy {n_key} key cho: {names}.\n\n"
            "Chọn 'Yes' để THAY THẾ toàn bộ key hiện có,\n"
            "'No' để THÊM vào danh sách đang có.",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if ans == QMessageBox.Cancel:
            return
        replace = (ans == QMessageBox.Yes)

        self._stash_fields()
        added = 0
        for pid, ks in imported.items():
            cur = [] if replace else _norm_keys(
                self._store.get(pid, {}).get("api_keys"))
            merged = _norm_keys(cur + ks)
            before = len(cur)
            self._store.setdefault(pid, {})["api_keys"] = merged
            added += max(0, len(merged) - before)
            # nạp kèm base_url / model nếu file có và người dùng chọn thay thế
            if replace and isinstance(data, dict):
                d = (data.get("providers") or {}).get(pid) or {}
                if d.get("base_url"):
                    self._store[pid]["base_url"] = d["base_url"]
                if d.get("model"):
                    self._store[pid]["model"] = d["model"]
        self._load_provider_fields(self._pid)
        QMessageBox.information(
            self, "Đã nhập key",
            f"Đã nạp xong. Nhà cung cấp đang chọn hiện có "
            f"{len(self._current_keys())} key.\n"
            f"Nhớ bấm 'Lưu' để ghi lại cấu hình.")

    # ----- chuyển qua lại giữa các nhà cung cấp -----
    def _stash_fields(self):
        self._store[self._pid] = {
            "api_keys": self._current_keys(),
            "base_url": self.ed_base.text().strip()
                        or PROVIDERS[self._pid]["base_url"],
            "model": self.cb_model.currentText().strip()
                     or PROVIDERS[self._pid]["models"][0],
        }

    def _load_provider_fields(self, pid):
        p = PROVIDERS[pid]
        s = self._store.get(pid, {})
        self.ed_base.setText(s.get("base_url", p["base_url"]))
        self._clear_key_rows()
        keys = _norm_keys(s.get("api_keys") or s.get("api_key"))
        for k in keys:
            self._add_key_row(k)
        if not self.key_rows:
            self._add_key_row("")
        self._renumber_keys()
        self.cb_model.blockSignals(True)
        self.cb_model.clear()
        for m in p["models"]:
            self.cb_model.addItem(m)
        self.cb_model.setCurrentText(s.get("model", p["models"][0]))
        self.cb_model.blockSignals(False)
        self.lb_hint.setText(p["key_hint"])

    def _on_provider_changed(self, _idx):
        self._stash_fields()
        self._pid = self.cb_provider.currentData()
        self._load_provider_fields(self._pid)

    def refresh_models(self):
        self._stash_fields()
        pid, provider = self._pid, dict(self._store[self._pid])
        previous = self.cb_model.currentText()
        try:
            models = gui_background_call(lambda cancelled, status: available_models(pid, provider))
        except Exception as exc:
            QMessageBox.warning(self, "Danh sách model", str(exc))
            return
        self.cb_model.clear()
        self.cb_model.addItems(models)
        if previous in models:
            self.cb_model.setCurrentText(previous)
        self._stash_fields()

    def accept(self):
        try:
            validate_api_base(self.ed_base.text().strip())
        except ApiError as exc:
            QMessageBox.warning(self, "Địa chỉ API", str(exc))
            return
        super().accept()

    # ----- kiểm tra kết nối từng key -----
    def open_updates(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from app_updates import RELEASES_URL, check_update

        dialog = QDialog(self)
        dialog.setWindowTitle("Cập nhật MathTikzPro")
        dialog.setMinimumWidth(460)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Phiên bản đang dùng: {APP_VERSION}"))
        hint = QLabel(
            "Mở GitHub để xem và tải bản cài bằng tài khoản đã đăng nhập. "
            "Để so sánh phiên bản ngay trong app, dùng token GitHub có quyền Contents: Read trên repo."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        token = QLineEdit()
        token.setEchoMode(QLineEdit.Password)
        token.setPlaceholderText("Token GitHub (tùy chọn, dùng một lần)")
        layout.addWidget(token)
        status = QLabel("")
        status.setWordWrap(True)
        layout.addWidget(status)
        check = QPushButton("Kiểm tra phiên bản")
        releases = QPushButton("Mở bản phát hành trên GitHub")
        download = QPushButton("Tải bộ cài")
        download.hide()
        layout.addWidget(check)
        layout.addWidget(releases)
        layout.addWidget(download)
        download_url = ""

        def open_link(url):
            if not QDesktopServices.openUrl(QUrl(url)):
                status.setText("Không mở được trình duyệt. Hãy mở trang bản phát hành GitHub.")

        def check_now():
            nonlocal download_url
            download_url = ""
            download.hide()
            status.clear()
            credential = token.text().strip()
            token.clear()
            if not credential:
                status.setText("Repo riêng tư cần token để so sánh phiên bản trong app. Bạn có thể xem ngay trên GitHub.")
                return

            def check_in_background(cancelled, progress):
                progress("Đang kiểm tra bản phát hành trên GitHub...")
                return check_update(APP_VERSION, credential, cancelled)

            try:
                result = gui_background_call(check_in_background)
            except StopRequested:
                status.setText("Đã dừng kiểm tra.")
                return
            except ValueError as error:
                status.setText(str(error))
                return
            if result is None:
                status.setText("Phiên bản hiện tại đã là bản mới nhất có bộ cài.")
                return
            version, download_url, preview = result
            label = " (bản thử nghiệm)" if preview else ""
            status.setText(f"Có bản {version}{label}. Hãy đóng MathTikzPro trước khi chạy bộ cài.")
            download.show()

        check.clicked.connect(check_now)
        releases.clicked.connect(lambda: open_link(RELEASES_URL))
        download.clicked.connect(lambda: open_link(download_url))
        dialog.exec()

    def test_connection(self):
        self._stash_fields()
        keys = self._store[self._pid]["api_keys"]
        if not keys:
            QMessageBox.warning(self, "Kiểm tra kết nối",
                                "Hãy nhập ít nhất một API key trước.")
            return
        pname = PROVIDERS[self._pid]["name"]
        model = self._store[self._pid]["model"]
        lines, n_ok = [], 0
        QApplication.setOverrideCursor(Qt.WaitCursor)
        for i, k in enumerate(keys, 1):
            tmp = json.loads(json.dumps(self.cfg))
            tmp["provider"] = self._pid
            tmp["providers"] = json.loads(json.dumps(self._store))
            tmp["providers"][self._pid]["api_keys"] = [k]
            tmp["retries"] = 1
            tmp["timeout"] = 45
            tmp["max_output_tokens"] = 200
            reset_key_states()
            try:
                ai_generate(tmp, "Bạn là trợ lý kiểm tra kết nối.",
                            [{"kind": "text", "text": "Trả lời đúng một từ: OK"}])
                lines.append(f"✔ Key #{i} ({k[:6]}...{k[-4:]}): dùng được")
                n_ok += 1
            except Exception as e:
                msg = str(e).splitlines()[0]
                lines.append(f"✘ Key #{i} ({k[:6]}...{k[-4:]}): {msg[:110]}")
        reset_key_states()
        QApplication.restoreOverrideCursor()
        head = (f"{pname} — model {model}\n"
                f"Kết quả: {n_ok}/{len(keys)} key dùng được.\n\n")
        body = head + "\n".join(lines)
        if n_ok:
            QMessageBox.information(self, "Kiểm tra kết nối", body)
        else:
            QMessageBox.critical(
                self, "Kiểm tra kết nối thất bại",
                body + "\n\nXem lỗi ở từng dòng để kiểm tra key, model hoặc cấu hình API.")

    def apply(self):
        self._stash_fields()
        self.cfg["provider"] = self._pid
        self.cfg["providers"] = self._store
        self.cfg["auto_word2pdf"] = self.chk_word2pdf.isChecked()
        save_cfg(self.cfg)
        reset_key_states()


# ============================================================================
#  HỘP THOẠI SỬA MỘT QUY TẮC
# ============================================================================

class RuleEditDialog(QDialog):
    def __init__(self, parent=None, group="latex", text=""):
        super().__init__(parent)
        self.setWindowTitle("Quy tắc bổ sung")
        self.setMinimumSize(560, 320)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.cb_group = QComboBox()
        self.cb_group.addItem("LaTeX (PDF → LaTeX, Word → LaTeX)", "latex")
        self.cb_group.addItem("Word (PDF → Word, Làm đẹp Word)", "word")
        self.cb_group.setCurrentIndex(0 if group == "latex" else 1)
        form.addRow("Áp dụng cho nhóm:", self.cb_group)
        lay.addLayout(form)
        lay.addWidget(QLabel("Nội dung quy tắc (viết như đang dặn AI):"))
        self.ed_text = QPlainTextEdit(text)
        self.ed_text.setPlaceholderText(
            "Ví dụ: Mọi phương trình bậc hai phải viết theo dạng "
            "$ax^2+bx+c=0$ với hệ số a đứng trước.")
        lay.addWidget(self.ed_text, 1)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("Lưu")
        btns.button(QDialogButtonBox.Cancel).setText("Hủy")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        polish(self)

    def get(self):
        return self.cb_group.currentData(), self.ed_text.toPlainText().strip()


# ============================================================================
#  HỘP THOẠI QUẢN LÝ QUY TẮC BỔ SUNG
# ============================================================================

class RulesDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Quy tắc bổ sung — MathConvert Pro")
        self.setMinimumSize(760, 480)
        lay = QVBoxLayout(self)

        info = QLabel(
            "Các quy tắc dưới đây được gửi kèm mỗi lần chuyển đổi và có "
            "<b>độ ưu tiên cao hơn quy tắc gốc</b>. Tick để bật/tắt từng quy tắc.")
        info.setWordWrap(True)
        lay.addWidget(info)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Bật", "Nhóm", "Nội dung quy tắc"])
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.doubleClicked.connect(lambda _i: self.edit_rule())
        self.table.verticalHeader().setVisible(False)
        lay.addWidget(self.table, 1)

        row = QHBoxLayout()
        b_add = QPushButton("➕ Thêm")
        b_edit = QPushButton("✏️ Sửa")
        b_del = QPushButton("🗑️ Xóa")
        b_base = QPushButton("📖 Xem quy tắc gốc")
        b_close = QPushButton("Đóng")
        b_add.clicked.connect(self.add_rule)
        b_edit.clicked.connect(self.edit_rule)
        b_del.clicked.connect(self.del_rule)
        b_base.clicked.connect(self.show_base)
        b_close.clicked.connect(self.accept)
        for b in (b_add, b_edit, b_del, b_base):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(b_close)
        lay.addLayout(row)
        self.reload()
        polish(self)

    def rules(self):
        return self.cfg.setdefault("custom_rules", [])

    def reload(self):
        rules = self.rules()
        self.table.setRowCount(len(rules))
        for i, r in enumerate(rules):
            chk = QCheckBox()
            chk.setChecked(bool(r.get("enabled", True)))
            chk.toggled.connect(
                lambda on, rid=r.get("id"): self.toggle_rule(rid, on))
            cell = QWidget(); cl = QHBoxLayout(cell)
            cl.setContentsMargins(8, 0, 0, 0); cl.addWidget(chk)
            self.table.setCellWidget(i, 0, cell)
            grp = "LaTeX" if r.get("group") == "latex" else "Word"
            it_g = QTableWidgetItem(grp)
            it_g.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 1, it_g)
            txt = (r.get("text") or "").replace("\n", " ")
            self.table.setItem(i, 2, QTableWidgetItem(txt))

    def toggle_rule(self, rid, on):
        for r in self.rules():
            if r.get("id") == rid:
                r["enabled"] = bool(on)
        save_cfg(self.cfg)

    def add_rule(self):
        dlg = RuleEditDialog(self)
        if dlg.exec() == QDialog.Accepted:
            group, text = dlg.get()
            if not text:
                return
            self.rules().append({"id": uuid.uuid4().hex, "group": group,
                                 "text": text, "enabled": True})
            save_cfg(self.cfg)
            self.reload()

    def current_rule(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.rules()):
            return None
        return self.rules()[row]

    def edit_rule(self):
        r = self.current_rule()
        if not r:
            QMessageBox.information(self, "Sửa quy tắc",
                                    "Hãy chọn một quy tắc trong danh sách.")
            return
        dlg = RuleEditDialog(self, r.get("group", "latex"), r.get("text", ""))
        if dlg.exec() == QDialog.Accepted:
            group, text = dlg.get()
            if not text:
                return
            r["group"], r["text"] = group, text
            save_cfg(self.cfg)
            self.reload()

    def del_rule(self):
        r = self.current_rule()
        if not r:
            QMessageBox.information(self, "Xóa quy tắc",
                                    "Hãy chọn một quy tắc trong danh sách.")
            return
        if QMessageBox.question(
                self, "Xóa quy tắc",
                "Xóa quy tắc đã chọn?") == QMessageBox.Yes:
            self.cfg["custom_rules"] = [
                x for x in self.rules() if x.get("id") != r.get("id")]
            save_cfg(self.cfg)
            self.reload()

    def show_base(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Quy tắc gốc (chỉ xem)")
        dlg.setMinimumSize(820, 560)
        v = QVBoxLayout(dlg)
        ed = QPlainTextEdit()
        ed.setReadOnly(True)
        ed.setPlainText(
            "########## BỘ QUY TẮC CHUẨN HÓA LATEX ##########\n\n"
            + LATEX_RULES
            + "\n\n########## QUY TẮC VẼ HÌNH HỌC TIKZ ##########\n\n"
            + GEOMETRY_TIKZ_RULES
            + "\n\n########## QUY TẮC VẼ BIỂU ĐỒ TIKZ ##########\n\n"
            + CHART_TIKZ_RULES
            + "\n\n########## BỘ QUY TẮC CHUẨN HÓA WORD ##########\n\n"
            + WORD_RULES)
        v.addWidget(ed)
        b = QPushButton("Đóng"); b.clicked.connect(dlg.accept)
        v.addWidget(b, 0, Qt.AlignRight)
        dlg.exec()


# ============================================================================
#  TRANG CHUYỂN ĐỔI (dùng chung cho 4 chức năng)
# ============================================================================

TASKS = {
    "pdf2latex": {
        "title": "PDF → LaTeX",
        "desc": ("Tách PDF thành từng trang, dùng API Gemini đọc và chuẩn hóa "
                 "theo bộ quy tắc LaTeX. Hình học và biểu đồ được vẽ lại bằng "
                 "TikZ. Kết quả ghép thành file .tex hoàn chỉnh."),
        "input": "pdf", "output": "tex",
    },
    "word2latex": {
        "title": "Word → LaTeX",
        "desc": ("Chọn file .docx: app mở Word ngầm xuất ra PDF (không phải bấm "
                 "gì), rồi chuyển như PDF → LaTeX — tách trang, AI đọc cả công "
                 "thức lẫn HÌNH và vẽ lại bằng TikZ, chuẩn hóa theo bộ quy tắc "
                 "LaTeX. Kết quả là file .tex hoàn chỉnh."),
        "input": "docx", "output": "tex",
    },
    "pdf2word": {
        "title": "PDF → Word",
        "desc": ("Tách PDF thành từng trang, dùng API Gemini đọc và chuẩn hóa "
                 "theo bộ quy tắc Word (ký hiệu ${...}$). Kết quả ghép thành "
                 "file .docx hoàn chỉnh."),
        "input": "pdf", "output": "docx",
    },
    "beautyword": {
        "title": "Làm đẹp code Word",
        "desc": ("Dán nội dung hoặc mở file .docx, dùng API chuẩn hóa lại "
                 "theo bộ quy tắc Word (ký hiệu ${...}$, trình bày thống "
                 "nhất). Kết quả xuất file .docx hoặc sao chép trực tiếp."),
        "input": "text_or_docx", "output": "docx",
    },
    "beautylatex": {
        "title": "Làm đẹp code LaTeX",
        "desc": ("Dán code LaTeX chưa chuẩn hóa hoặc mở file .tex, chọn 1..3 "
                 "việc: Chuẩn hóa, Vẽ hình TikZ, Lời giải chi tiết. Chạy tuần "
                 "tự qua API, xuất .tex."),
        "input": "text", "output": "tex",
    },
    "image": {
        "title": "Ảnh → LaTeX/Word",
        "desc": ("Thêm nhiều ảnh (tối đa 50) hoặc dán ảnh chụp màn hình bằng "
                 "Ctrl+V, AI đọc nội dung Toán trong ảnh (cả công thức và hình) "
                 "rồi chuẩn hóa. Chọn xuất ra LaTeX (.tex) hoặc Word (.docx) "
                 "theo bộ quy tắc tương ứng."),
        "input": "images", "output": "tex_or_docx",
    },
}

TASKS["word2latex"]["desc"] = "Chọn tệp Word để chuyển nội dung và công thức sang LaTeX."
TASKS["beautyword"]["title"] = "Chuẩn hóa code Word"
TASKS["beautyword"]["desc"] = "Giữ nội dung, thống nhất mã công thức và cách trình bày theo quy tắc Word hiện có."
TASKS["beautylatex"]["title"] = "Chuẩn hóa code LaTeX"


class ConvertPage(QWidget):
    def __init__(self, main, task):
        super().__init__()
        self.main = main
        self.task = task
        self.meta = TASKS[task]
        self.worker = None
        self._docx_reader = None
        self.src_path = ""
        self.result_full = ""
        self._build()

    # ---------- giao diện ----------
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        title = QLabel(self.meta["title"])
        title.setStyleSheet("font-size:22px; font-weight:bold;")
        title.setObjectName("pageTitle")
        lay.addWidget(title)
        desc = QLabel(self.meta["desc"])
        desc.setWordWrap(True)
        desc.setObjectName("desc")
        lay.addWidget(desc)

        # Chọn nguồn (ẩn với chức năng ảnh)
        self. list_images = None
        self.img_items = []           # [{"b64","mime","name","thumb"}]
        if self.meta["input"] == "images":
            self._build_images_ui(lay)
        else:
            src_row = QHBoxLayout()
            self.ed_src = QLineEdit()
            self.ed_src.setReadOnly(True)
            if self.meta["input"] == "pdf":
                self.ed_src.setPlaceholderText("Chưa chọn file PDF...")
            elif self.meta["input"] == "docx":
                self.ed_src.setPlaceholderText("Chưa chọn file Word (.docx)...")
            else:
                self.ed_src.setPlaceholderText(
                    "Có thể mở file .docx hoặc dán nội dung vào ô bên dưới...")
            b_browse = QPushButton("📂 Chọn file")
            b_browse.clicked.connect(self.pick_file)
            src_row.addWidget(self.ed_src, 1)
            src_row.addWidget(b_browse)
            lay.addLayout(src_row)

        # Ô nhập cho "Làm đẹp Word"
        splitter = QSplitter(Qt.Horizontal)
        self.ed_rules = None
        if self.meta["input"] == "text_or_docx":
            in_box = QWidget(); iv = QVBoxLayout(in_box)
            iv.setContentsMargins(0, 0, 0, 0)
            iv.addWidget(QLabel("Code Word gốc"))
            self.ed_input = QPlainTextEdit()
            self.ed_input.setPlaceholderText(
                "Dán nội dung Word cần chuẩn hóa vào đây, "
                "hoặc bấm 'Chọn file' để mở file .docx...")
            iv.addWidget(self.ed_input)
            splitter.addWidget(in_box)

            # ô quy tắc bổ sung riêng cho trang Làm đẹp Word (gõ thẳng, tự lưu)
            self.chk_rule = QCheckBox(
                "Quy tắc thêm")
            lay.addWidget(self.chk_rule)
            self.ed_rules = QPlainTextEdit()
            self.ed_rules.setMaximumHeight(90)
            self.ed_rules.setPlaceholderText(
                "Ví dụ: dùng ký hiệu ${...}$; không tách đoạn; "
                "giữ nguyên cách trình bày bảng...")
            cfg0 = load_cfg()
            self.ed_rules.setPlainText(cfg0.get("beautify_word_rules", ""))
            self.ed_rules.setVisible(bool(cfg0.get("beautify_word_rules", "")))
            self.chk_rule.setChecked(bool(cfg0.get("beautify_word_rules", "")))
            self.chk_rule.toggled.connect(self.ed_rules.setVisible)
            self.ed_rules.textChanged.connect(self._save_word_rules)
            lay.addWidget(self.ed_rules)
        else:
            self.ed_input = None

        # Nút chạy / dừng + tiến trình
        run_row = QHBoxLayout()
        self.b_start = QPushButton("Bắt đầu")
        self.b_start.setObjectName("primary")
        self.b_start.clicked.connect(self.start)
        self.b_stop = QPushButton("⏹ Dừng")
        self.b_stop.setEnabled(False)
        self.b_stop.clicked.connect(self.stop)
        run_row.addWidget(self.b_start)
        run_row.addWidget(self.b_stop)
        run_row.addStretch(1)
        lay.addLayout(run_row)

        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.bar.setFormat("Chưa chạy")
        lay.addWidget(self.bar)
        self.lb_status = QLabel("")
        self.lb_status.setObjectName("status")
        self.lb_status.setWordWrap(True)
        lay.addWidget(self.lb_status)

        # Khung kết quả
        out_box = QWidget(); ov = QVBoxLayout(out_box)
        ov.setContentsMargins(0, 0, 0, 0)
        out_head = QHBoxLayout()
        out_head.addWidget(QLabel("Kết quả"))
        out_head.addStretch(1)
        self.b_copy = QPushButton("📋 Sao chép")
        self.b_copy.clicked.connect(self.copy_result)
        self.b_export = QPushButton("💾 Xuất file")
        self.b_export.setObjectName("primary")
        self.b_export.clicked.connect(self.export_result)
        out_head.addWidget(self.b_copy)
        out_head.addWidget(self.b_export)
        ov.addLayout(out_head)
        self.ed_out = QPlainTextEdit()
        self.ed_out.setReadOnly(False)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.ed_out.setFont(mono)
        if self.ed_input is not None:
            self.ed_input.setFont(mono)
        ov.addWidget(self.ed_out)
        splitter.addWidget(out_box)
        lay.addWidget(splitter, 1)

    # ---------- giao diện & xử lý ảnh (chức năng Ảnh → LaTeX/Word) ----------
    MAX_IMAGES = 50

    def _build_images_ui(self, lay):
        # hàng tùy chọn xuất + nút thêm ảnh
        opt_row = QHBoxLayout()
        opt_row.addWidget(QLabel("Xuất ra:"))
        self.cb_imgout = QComboBox()
        self.cb_imgout.addItem("LaTeX  (.tex)", "tex")
        self.cb_imgout.addItem("Word  (.docx)", "docx")
        self.cb_imgout.setToolTip(
            "LaTeX: chuẩn hóa theo bộ quy tắc LaTeX (vẽ hình bằng TikZ).\n"
            "Word: chuẩn hóa theo bộ quy tắc Word (ký hiệu ${...}$).")
        opt_row.addWidget(self.cb_imgout)
        opt_row.addSpacing(16)
        b_add = QPushButton("🖼  Thêm ảnh...")
        b_add.clicked.connect(self.add_images)
        b_paste = QPushButton("📋  Dán ảnh (Ctrl+V)")
        b_paste.setToolTip("Cắt ảnh bằng công cụ Snip (Win+Shift+S) rồi bấm "
                           "nút này hoặc Ctrl+V để dán ảnh vào.")
        b_paste.clicked.connect(self.paste_image)
        b_clear = QPushButton("🗑  Xóa hết")
        b_clear.setProperty("secondary", True)
        b_clear.clicked.connect(self.clear_images)
        opt_row.addWidget(b_add)
        opt_row.addWidget(b_paste)
        opt_row.addWidget(b_clear)
        opt_row.addStretch(1)
        self.lb_imgcount = QLabel("0/50 ảnh")
        self.lb_imgcount.setStyleSheet("color:#9aa4b2;")
        opt_row.addWidget(self.lb_imgcount)
        lay.addLayout(opt_row)

        # danh sách ảnh (thumbnail dạng lưới icon)
        self.list_images = QListWidget()
        self.list_images.setViewMode(QListWidget.IconMode)
        self.list_images.setIconSize(QSize(120, 120))
        self.list_images.setResizeMode(QListWidget.Adjust)
        self.list_images.setMovement(QListWidget.Static)
        self.list_images.setSpacing(8)
        self.list_images.setMinimumHeight(180)
        self.list_images.setSelectionMode(
            QAbstractItemView.ExtendedSelection)
        self.list_images.setToolTip(
            "Ảnh sẽ được chuyển theo đúng THỨ TỰ trong danh sách. "
            "Chọn ảnh rồi nhấn Delete để xóa. Dán thêm bằng Ctrl+V.")
        lay.addWidget(self.list_images)

        # phím tắt: Ctrl+V dán ảnh, Delete xóa ảnh đang chọn
        sc_paste = QShortcut(QKeySequence.Paste, self.list_images)
        sc_paste.setContext(Qt.WidgetShortcut)
        sc_paste.activated.connect(self.paste_image)
        sc_del = QShortcut(QKeySequence.Delete, self.list_images)
        sc_del.setContext(Qt.WidgetShortcut)
        sc_del.activated.connect(self.remove_selected_images)

        # ed_src ẩn (không dùng cho ảnh) — tạo giả để code khác không lỗi
        self.ed_src = QLineEdit()
        self.ed_src.setVisible(False)

    def _refresh_img_count(self):
        n = len(self.img_items)
        self.lb_imgcount.setText(f"{n}/{self.MAX_IMAGES} ảnh")

    def _thumb_from_bytes(self, data):
        pix = QPixmap()
        pix.loadFromData(data)
        if pix.isNull():
            return None
        return pix.scaled(120, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def _add_one_image(self, data, name, silent=False):
        if len(self.img_items) >= self.MAX_IMAGES:
            if not silent:
                QMessageBox.information(
                    self, "Đủ ảnh",
                    f"Chỉ thêm được tối đa {self.MAX_IMAGES} ảnh mỗi lần "
                    "chuyển.")
            return False
        thumb = self._thumb_from_bytes(data)
        if thumb is None:
            return False
        mime = guess_image_mime(data)
        b64 = base64.b64encode(data).decode()
        idx = len(self.img_items) + 1
        item = QListWidgetItem(QIcon(thumb), f"{idx}. {name}")
        self.list_images.addItem(item)
        self.img_items.append({"b64": b64, "mime": mime, "name": name})
        self._refresh_img_count()
        return True

    def _renumber_images(self):
        for i in range(self.list_images.count()):
            it = self.list_images.item(i)
            nm = self.img_items[i]["name"]
            it.setText(f"{i + 1}. {nm}")
        self._refresh_img_count()

    def add_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn ảnh (có thể chọn nhiều)", "",
            "Ảnh (*.png *.jpg *.jpeg *.gif *.webp *.bmp)")
        if not paths:
            return
        added = 0
        hit_limit = False
        for p in paths:
            if len(self.img_items) >= self.MAX_IMAGES:
                hit_limit = True
                break
            try:
                with open(p, "rb") as f:
                    data = f.read()
                if self._add_one_image(data, os.path.basename(p), silent=True):
                    added += 1
            except Exception:
                continue
        self._refresh_img_count()
        if hit_limit:
            QMessageBox.information(
                self, "Đủ ảnh",
                f"Đã đạt tối đa {self.MAX_IMAGES} ảnh. Một số ảnh chưa được "
                "thêm. Hãy chuyển số ảnh hiện có rồi thêm tiếp đợt sau.")
        elif added == 0:
            QMessageBox.warning(self, "Không thêm được",
                                "Không đọc được ảnh nào từ các file đã chọn.")

    def paste_image(self):
        cb = QGuiApplication.clipboard()
        img = cb.image()
        if img is None or img.isNull():
            QMessageBox.information(
                self, "Không có ảnh",
                "Clipboard chưa có ảnh. Hãy cắt ảnh bằng Snip (Win+Shift+S) "
                "hoặc copy một ảnh, rồi bấm dán lại.")
            return
        from PySide6.QtCore import QBuffer, QByteArray
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QBuffer.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        data = bytes(ba)
        if self._add_one_image(data, "Ảnh dán"):
            self._refresh_img_count()

    def remove_selected_images(self):
        rows = sorted((self.list_images.row(it)
                       for it in self.list_images.selectedItems()),
                      reverse=True)
        for r in rows:
            self.list_images.takeItem(r)
            del self.img_items[r]
        self._renumber_images()

    def clear_images(self):
        if not self.img_items:
            return
        self.list_images.clear()
        self.img_items = []
        self._refresh_img_count()

    # ---------- chọn file ----------
    def pick_file(self):
        if self.meta["input"] == "pdf":
            path, _ = QFileDialog.getOpenFileName(
                self, "Chọn file PDF", "", "PDF (*.pdf)")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "Chọn file Word", "", "Word (*.docx)")
        if not path:
            return
        self.src_path = path
        self.ed_src.setText(path)
        if self.meta["input"] == "text_or_docx" and path.lower().endswith(".docx"):
            try:
                warns = []
                text = extract_docx_text(path, warns)
                self.ed_input.setPlainText(text)
                if warns:
                    QMessageBox.warning(self, "Lưu ý khi đọc file",
                                        "\n".join(warns))
            except Exception as e:
                QMessageBox.critical(self, "Lỗi đọc file",
                                     f"Không đọc được file Word:\n{e}")

    # ---------- chạy ----------
    def _save_word_rules(self):
        if getattr(self, "ed_rules", None) is None:
            return
        txt = self.ed_rules.toPlainText()
        try:
            self.main.cfg["beautify_word_rules"] = txt   # dùng ngay lần chạy này
            cfg = load_cfg()
            cfg["beautify_word_rules"] = txt             # lưu ra đĩa cho lần sau
            save_cfg(cfg)
        except Exception:
            pass

    def start(self):
        if self.worker is not None and self.worker.isRunning():
            return
        self.main.cfg = load_cfg()
        cfg = self.main.cfg
        pid, pcfg = active_provider(cfg)
        if not pcfg["api_keys"]:
            QMessageBox.warning(
                self, "Thiếu API key",
                f"Chưa nhập API key cho {PROVIDERS[pid]['name']}.\n"
                "Vào nút '⚙ Cài đặt & API' để nhập key hoặc chọn nhà cung cấp khác.")
            return
        try:
            if self.meta["input"] == "pdf":
                if not self.src_path:
                    QMessageBox.information(self, "Chọn file",
                                            "Hãy chọn file PDF trước.")
                    return
                resume = self._ask_resume(
                    file_task_key(self.src_path, self.task, self.main.cfg))
                if resume is None:
                    return
                self.worker = PdfWorker(cfg, self.src_path, self.task,
                                        resume=resume)
            elif self.meta["input"] == "docx":
                if not self.src_path:
                    QMessageBox.information(self, "Chọn file",
                                            "Hãy chọn file Word (.docx) trước.")
                    return
                if cfg.get("auto_word2pdf", True):
                    self.lb_status.setText(
                        "Đang mở Word (ngầm) để xuất PDF rồi chuyển như "
                        "PDF → LaTeX (vẽ được cả hình)...")
                else:
                    self.lb_status.setText("Đang đọc file Word và chuyển công "
                                           "thức sang TeX...")
                # Xuất PDF ở LUỒNG NỀN riêng để không treo giao diện.
                self.b_start.setEnabled(False)
                self.b_stop.setEnabled(True)
                self.bar.setRange(0, 0)
                self.bar.setFormat("Đang chuẩn bị...")
                self.main.set_busy(True)
                self._docx_reader = DocxToPdfWorker(cfg, self.src_path)
                self._docx_reader.progress.connect(self.lb_status.setText)
                self._docx_reader.pdf_ready.connect(self._on_pdf_ready)
                self._docx_reader.fallback_text.connect(self._on_docx_fallback)
                self._docx_reader.failed.connect(self._on_docx_failed)
                self._docx_reader.start()
                return  # tiếp tục trong _on_pdf_ready / _on_docx_fallback
            elif self.meta["input"] == "images":
                if not self.img_items:
                    QMessageBox.information(
                        self, "Chưa có ảnh",
                        "Hãy thêm ảnh (nút 🖼 Thêm ảnh) hoặc dán ảnh bằng "
                        "Ctrl+V trước.")
                    return
                out = self.cb_imgout.currentData()   # "tex" | "docx"
                img_task = "img2latex" if out == "tex" else "img2word"
                self.task = img_task     # để _launch/on_done biết định dạng
                # key lưu tiến độ theo số lượng + toggle (không theo file)
                key = fingerprint(img_task, cfg, json.dumps(self.img_items, sort_keys=True))
                resume = self._ask_resume(key)
                if resume is None:
                    return
                self.worker = ImageWorker(cfg, list(self.img_items), img_task,
                                          key=key, resume=resume)
            else:  # beautyword
                text = self.ed_input.toPlainText()
                if not text.strip():
                    QMessageBox.information(
                        self, "Chưa có nội dung",
                        "Hãy dán nội dung hoặc mở file .docx trước.")
                    return
                key = fingerprint(self.task, cfg, text)
                self.worker = TextChunksWorker(cfg, text, self.task,
                                               key=key, resume=True)
        except Exception as e:
            QMessageBox.critical(self, "Lỗi", str(e))
            self.b_start.setEnabled(True)
            self.b_stop.setEnabled(False)
            self.main.set_busy(False)
            return

        self._launch_convert_worker()

    def _launch_convert_worker(self):
        self.worker.progress.connect(self.on_progress)
        self.worker.partial.connect(self.on_partial)
        self.worker.finished_ok.connect(self.on_done)
        self.worker.stopped.connect(self.on_stopped)
        self.worker.failed.connect(self.on_failed)
        self.b_start.setEnabled(False)
        self.b_stop.setEnabled(True)
        self.bar.setRange(0, 0)
        self.bar.setFormat("Đang chuẩn bị...")
        self.lb_status.setText("")
        self.worker.start()
        self.main.set_busy(True)

    def _on_pdf_ready(self, pdf_path):
        """Word đã xuất PDF xong → xử lý như PDF → LaTeX (tách trang, vẽ hình)."""
        self._docx_reader = None
        if getattr(self.window(), "_closing", False):
            folder = os.path.dirname(pdf_path)
            if os.path.basename(folder).startswith("word2pdf_"):
                shutil.rmtree(folder, ignore_errors=True)
            return
        # dùng key theo file .docx gốc để lưu tiến độ tách trang
        key = file_task_key(self.src_path, self.task, self.main.cfg)
        resume = self._ask_resume(key)
        if resume is None:
            folder = os.path.dirname(pdf_path)
            if os.path.basename(folder).startswith("word2pdf_"):
                shutil.rmtree(folder, ignore_errors=True)
            self.b_start.setEnabled(True)
            self.b_stop.setEnabled(False)
            self.main.set_busy(False)
            return
        # PdfWorker chạy trên PDF vừa xuất; task giữ nguyên (word2latex/…)
        self.worker = PdfWorker(self.main.cfg, pdf_path, self.task,
                                resume=resume, progress_key=key,
                                cleanup_pdf=True)
        self._launch_convert_worker()

    def _on_docx_fallback(self, text, warns):
        """Không xuất được PDF → đọc trực tiếp .docx (chỉ text + công thức)."""
        self._docx_reader = None
        if warns == ["__stopped__"] or getattr(self.window(), "_closing", False):
            self.bar.setRange(0, 1); self.bar.setValue(0)
            self.bar.setFormat("Đã dừng")
            self.lb_status.setText("Đã dừng khi đang xử lý file Word.")
            self.b_start.setEnabled(True)
            self.b_stop.setEnabled(False)
            self.main.set_busy(False)
            return
        if warns:
            QMessageBox.warning(self, "Lưu ý khi đọc file", "\n".join(warns))
        if not text.strip():
            QMessageBox.warning(self, "File rỗng",
                                "Không trích được nội dung nào từ file.")
            self.b_start.setEnabled(True)
            self.b_stop.setEnabled(False)
            self.main.set_busy(False)
            return
        key = fingerprint(self.task, self.main.cfg, text)
        resume = self._ask_resume(key)
        if resume is None:
            self.b_start.setEnabled(True)
            self.b_stop.setEnabled(False)
            self.main.set_busy(False)
            return
        self.worker = TextChunksWorker(self.main.cfg, text, self.task,
                                       key=key, resume=resume)
        self._launch_convert_worker()

    def _on_docx_failed(self, msg):
        self._docx_reader = None
        self.bar.setRange(0, 1); self.bar.setValue(0)
        self.bar.setFormat("Lỗi ✖")
        self.lb_status.setText("")
        self.b_start.setEnabled(True)
        self.b_stop.setEnabled(False)
        self.main.set_busy(False)
        QMessageBox.critical(self, "Lỗi khi xử lý file Word", msg)

    def _ask_resume(self, key):
        """True = tiếp tục, False = làm lại từ đầu, None = hủy."""
        pg = load_progress(key)
        if not pg or not pg.get("results"):
            return False
        done = len(pg.get("results", {}))
        total = pg.get("total", "?")
        box = QMessageBox(self)
        box.setWindowTitle("Tiếp tục từ chỗ dừng?")
        box.setText(f"File này đã xử lý dở {done}/{total} phần từ lần trước.\n"
                    "Bạn muốn tiếp tục từ chỗ dừng hay làm lại từ đầu?")
        b_cont = box.addButton("Tiếp tục", QMessageBox.AcceptRole)
        b_new = box.addButton("Làm lại từ đầu", QMessageBox.DestructiveRole)
        box.addButton("Hủy", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_cont:
            return True
        if box.clickedButton() is b_new:
            clear_progress(key)
            return False
        return None

    def stop(self):
        if getattr(self, "_docx_reader", None) is not None:
            self._docx_reader.request_stop()
            self.lb_status.setText("Đang dừng... (chờ Word/GrindEQ kết thúc)")
            self.b_stop.setEnabled(False)
            return
        if self.worker is not None:
            self.worker.request_stop()
            self.lb_status.setText("Đang dừng... (chờ trang hiện tại kết thúc)")
            self.b_stop.setEnabled(False)

    # ---------- tín hiệu từ worker ----------
    def on_progress(self, done, total, msg):
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            self.bar.setFormat(f"%v/%m — {int(done * 100 / max(total,1))}%")
        self.lb_status.setText(msg)

    def on_partial(self, merged):
        self.result_full = merged
        self.ed_out.setPlainText(merged)
        sb = self.ed_out.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _finish_ui(self):
        self.b_start.setEnabled(True)
        self.b_stop.setEnabled(False)
        self.main.set_busy(False)
        self.worker = None

    def on_done(self, full):
        self.result_full = full
        self.ed_out.setPlainText(full)
        self.bar.setValue(self.bar.maximum())
        self.bar.setFormat("Hoàn thành ✔")
        self.lb_status.setText("Đã xử lý xong toàn bộ. Bạn có thể sao chép "
                               "hoặc xuất file kết quả.")
        self._finish_ui()

    def on_stopped(self, merged):
        if merged:
            self.result_full = merged
            self.ed_out.setPlainText(merged)
        self.bar.setFormat("Đã dừng — tiến độ đã được lưu")
        self.lb_status.setText("Đã dừng theo yêu cầu. Lần sau bấm Bắt đầu sẽ "
                               "được hỏi tiếp tục từ chỗ dừng.")
        self._finish_ui()

    def on_failed(self, msg):
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.bar.setFormat("Lỗi ✖")
        self.lb_status.setText("")
        QMessageBox.critical(self, "Lỗi khi chuyển đổi", msg)
        self._finish_ui()

    # ---------- kết quả ----------
    def copy_result(self):
        text = self.ed_out.toPlainText()
        if not text.strip():
            QMessageBox.information(self, "Sao chép", "Chưa có kết quả.")
            return
        QGuiApplication.clipboard().setText(text)
        self.lb_status.setText("Đã sao chép kết quả vào clipboard.")

    def export_result(self):
        text = self.ed_out.toPlainText()
        if not text.strip():
            QMessageBox.information(self, "Xuất file", "Chưa có kết quả.")
            return
        base = "ket-qua"
        if self.src_path:
            base = os.path.splitext(os.path.basename(self.src_path))[0]
        # xác định định dạng đầu ra
        out_fmt = self.meta["output"]
        if out_fmt == "tex_or_docx":   # chức năng ảnh: theo toggle
            out_fmt = self.cb_imgout.currentData()
            base = "anh-chuyendoi"
        if out_fmt == "tex":
            path, _ = QFileDialog.getSaveFileName(
                self, "Lưu file LaTeX", base + ".tex",
                "LaTeX (*.tex);;Text (*.txt)")
            if not path:
                return
            try:
                export_tex(text, path)
            except Exception as e:
                QMessageBox.critical(self, "Lỗi ghi file", str(e))
                return
        else:
            path, _ = QFileDialog.getSaveFileName(
                self, "Lưu file Word", base + "-chuanhoa.docx",
                "Word (*.docx);;Text (*.txt)")
            if not path:
                return
            try:
                if path.lower().endswith(".txt"):
                    export_tex(text, path)
                else:
                    export_docx(text, path)
            except Exception as e:
                QMessageBox.critical(self, "Lỗi ghi file", str(e))
                return
        self.lb_status.setText(f"Đã xuất file: {path}")
        QMessageBox.information(self, "Xuất file",
                                f"Đã lưu kết quả vào:\n{path}")


# ============================================================================
#  DANH MỤC BÀI HỌC (Toán 7-8-9, Kết nối tri thức) — dùng để đặt tên hình
#  Mã hình có dạng:  K<lớp>_<mã bài>_<nội dung>     ví dụ: K9_TSLG_CayCau
# ============================================================================

CURRICULUM = [
    # ---------------- TOÁN 7 ----------------
    (7, "Chương I. Số hữu tỉ", "SHT", "Số hữu tỉ – so sánh, sắp xếp"),
    (7, "Chương II. Số thực", "STHUC", "Số thực, căn bậc hai, số vô tỉ"),
    (7, "Chương III. Góc và đường thẳng song song", "GOCSS", "Góc và hai đường thẳng song song"),
    (7, "Chương IV. Tam giác bằng nhau", "TONGGOC", "Tổng ba góc, góc ngoài tam giác"),
    (7, "Chương IV. Tam giác bằng nhau", "TGBN", "Hai tam giác bằng nhau"),
    (7, "Chương IV. Tam giác bằng nhau", "CCC", "Trường hợp bằng nhau c.c.c, c.g.c, g.c.g"),
    (7, "Chương IV. Tam giác bằng nhau", "TGVUONG", "Tam giác vuông bằng nhau (ch-gn, ch-cgv)"),
    (7, "Chương IV. Tam giác bằng nhau", "TGCAN", "Tam giác cân, tam giác đều"),
    (7, "Chương IV. Tam giác bằng nhau", "TTUYEN", "Đường trung tuyến, trọng tâm"),
    (7, "Chương V. Thu thập và biểu diễn dữ liệu", "BIEUDO", "Biểu đồ hình quạt, biểu đồ đoạn thẳng"),
    (7, "Chương VI. Tỉ lệ thức và đại lượng tỉ lệ", "TLTHUC", "Tỉ lệ thức, dãy tỉ số bằng nhau"),
    (7, "Chương VII. Biểu thức đại số và đa thức", "BTDS", "Biểu thức đại số, giá trị biểu thức"),
    (7, "Chương VII. Biểu thức đại số và đa thức", "DTHUC", "Đa thức một biến"),
    (7, "Chương VII. Biểu thức đại số và đa thức", "CTDT", "Cộng, trừ đa thức"),
    (7, "Chương VIII. Biến cố và xác suất", "XSUAT", "Biến cố – Xác suất"),
    (7, "Chương IX. Quan hệ các yếu tố trong tam giác", "BDTTG", "Quan hệ góc–cạnh, bất đẳng thức tam giác"),
    (7, "Chương X. Hình khối trong thực tiễn", "HHOP", "Hình hộp chữ nhật, hình lập phương"),

    # ---------------- TOÁN 8 ----------------
    (8, "Chương I. Đa thức", "DONTHUC", "Đơn thức"),
    (8, "Chương I. Đa thức", "DATHUC", "Đa thức"),
    (8, "Chương I. Đa thức", "CTDT", "Cộng, trừ đa thức"),
    (8, "Chương I. Đa thức", "NHANDT", "Phép nhân đa thức"),
    (8, "Chương I. Đa thức", "CHIADT", "Phép chia đa thức cho đơn thức"),
    (8, "Chương II. Hằng đẳng thức", "HDT1", "Hiệu hai bình phương, bình phương tổng/hiệu"),
    (8, "Chương II. Hằng đẳng thức", "HDT2", "Lập phương của một tổng, một hiệu"),
    (8, "Chương II. Hằng đẳng thức", "HDT3", "Tổng và hiệu hai lập phương"),
    (8, "Chương II. Hằng đẳng thức", "PTNT", "Phân tích đa thức thành nhân tử"),
    (8, "Chương III. Tứ giác", "TUGIAC", "Tứ giác"),
    (8, "Chương III. Tứ giác", "HTCAN", "Hình thang cân"),
    (8, "Chương III. Tứ giác", "HBH", "Hình bình hành"),
    (8, "Chương III. Tứ giác", "HCN", "Hình chữ nhật"),
    (8, "Chương III. Tứ giác", "HTHOI", "Hình thoi, hình vuông"),
    (8, "Chương IV. Định lí Thalès", "THALES", "Định lí Thalès trong tam giác"),
    (8, "Chương IV. Định lí Thalès", "DTBINH", "Đường trung bình của tam giác"),
    (8, "Chương IV. Định lí Thalès", "DPGIAC", "Tính chất đường phân giác"),
    (8, "Chương V. Dữ liệu và biểu đồ", "DULIEU", "Thu thập và phân loại dữ liệu"),
    (8, "Chương V. Dữ liệu và biểu đồ", "BIEUDO", "Biểu diễn dữ liệu bằng bảng, biểu đồ"),
    (8, "Chương V. Dữ liệu và biểu đồ", "PTSLIEU", "Phân tích số liệu thống kê"),
    (8, "Chương VI. Phân thức đại số", "PTHUC", "Phân thức đại số"),
    (8, "Chương VI. Phân thức đại số", "TCPT", "Tính chất cơ bản của phân thức"),
    (8, "Chương VI. Phân thức đại số", "CTPT", "Cộng, trừ phân thức"),
    (8, "Chương VI. Phân thức đại số", "NCPT", "Nhân, chia phân thức"),
    (8, "Chương VII. Phương trình bậc nhất và hàm số", "PTBN", "Phương trình bậc nhất một ẩn"),
    (8, "Chương VII. Phương trình bậc nhất và hàm số", "LAPPT", "Giải bài toán bằng cách lập phương trình"),
    (8, "Chương VII. Phương trình bậc nhất và hàm số", "HAMSO", "Khái niệm hàm số và đồ thị"),
    (8, "Chương VII. Phương trình bậc nhất và hàm số", "HSBN", "Hàm số bậc nhất và đồ thị"),
    (8, "Chương VII. Phương trình bậc nhất và hàm số", "HSGOC", "Hệ số góc của đường thẳng"),
    (8, "Chương VIII. Xác suất", "KQTL", "Kết quả có thể và kết quả thuận lợi"),
    (8, "Chương VIII. Xác suất", "XSUAT", "Cách tính xác suất của biến cố"),
    (8, "Chương VIII. Xác suất", "XSTN", "Xác suất thực nghiệm"),
    (8, "Chương IX. Tam giác đồng dạng", "TGDD", "Hai tam giác đồng dạng"),
    (8, "Chương IX. Tam giác đồng dạng", "THDD", "Ba trường hợp đồng dạng"),
    (8, "Chương IX. Tam giác đồng dạng", "PTG", "Định lí Pythagore và ứng dụng"),
    (8, "Chương IX. Tam giác đồng dạng", "DDTGV", "Đồng dạng của hai tam giác vuông"),
    (8, "Chương IX. Tam giác đồng dạng", "HDD", "Hình đồng dạng"),
    (8, "Chương X. Hình khối trong thực tiễn", "HCHOPTG", "Hình chóp tam giác đều"),
    (8, "Chương X. Hình khối trong thực tiễn", "HCHOPTU", "Hình chóp tứ giác đều"),

    # ---------------- TOÁN 9 ----------------
    (9, "Chương I. Phương trình và hệ phương trình", "PTTICH", "PT tích, PT chứa ẩn ở mẫu"),
    (9, "Chương I. Phương trình và hệ phương trình", "HEPT", "Hệ PT: thế, cộng đại số, ẩn phụ"),
    (9, "Chương I. Phương trình và hệ phương trình", "GIAIBT", "Giải bài toán bằng cách lập hệ PT"),
    (9, "Chương II. Bất đẳng thức và bất phương trình", "BPT", "Bất đẳng thức và bất phương trình"),
    (9, "Chương III. Căn bậc hai và căn bậc ba", "CANBAC2", "ĐKXĐ, rút gọn, trục căn thức"),
    (9, "Chương IV. Hệ thức lượng trong tam giác vuông", "HTL", "Hệ thức lượng trong tam giác vuông"),
    (9, "Chương IV. Hệ thức lượng trong tam giác vuông", "TSLG", "Tỉ số lượng giác của góc nhọn"),
    (9, "Chương IV. Hệ thức lượng trong tam giác vuông", "HTG", "Giải tam giác vuông và ứng dụng thực tế"),
    (9, "Chương V. Đường tròn", "DTRON", "Đường tròn, cung, dây, độ dài cung"),
    (9, "Chương VI. Hàm số y=ax² và PT bậc hai", "DOTHI", "Đồ thị hàm số y=ax²"),
    (9, "Chương VI. Hàm số y=ax² và PT bậc hai", "PTB2", "Giải phương trình bậc hai"),
    (9, "Chương VI. Hàm số y=ax² và PT bậc hai", "VIETE", "Định lí Viète và ứng dụng"),
    (9, "Chương VII. Tần số và tần số tương đối", "TANSO", "Bảng tần số, biểu đồ tần số"),
    (9, "Chương VII. Tần số và tần số tương đối", "TSTD", "Bảng tần số tương đối"),
    (9, "Chương VII. Tần số và tần số tương đối", "TSGN", "Bảng tần số ghép nhóm"),
    (9, "Chương VIII. Xác suất của biến cố", "KGMAU", "Không gian mẫu"),
    (9, "Chương VIII. Xác suất của biến cố", "XSUAT", "Tính xác suất của biến cố"),
    (9, "Chương IX. Đường tròn ngoại tiếp và nội tiếp", "GNTIEP", "Góc nội tiếp và ứng dụng"),
    (9, "Chương IX. Đường tròn ngoại tiếp và nội tiếp", "RNGOAI", "Bán kính đường tròn ngoại tiếp, nội tiếp"),
    (9, "Chương IX. Đường tròn ngoại tiếp và nội tiếp", "TGNT", "Tứ giác nội tiếp"),
    (9, "Chương IX. Đường tròn ngoại tiếp và nội tiếp", "DAGIAC", "Đa giác đều"),
    (9, "Chương X. Hình khối trong thực tiễn", "HTRU", "Hình trụ"),
    (9, "Chương X. Hình khối trong thực tiễn", "HNON", "Hình nón"),
    (9, "Chương X. Hình khối trong thực tiễn", "HCAU", "Hình cầu"),
]

# Tra nhanh: "K9_TSLG" -> (lớp, chương, mã, tên bài)
LESSON_BY_CODE = {f"K{lop}_{ma}": (lop, ch, ma, ten)
                  for lop, ch, ma, ten in CURRICULUM}


def lessons_of(lop):
    """Danh sách bài của một khối lớp."""
    return [(ma, ten) for l, ch, ma, ten in CURRICULUM if l == lop]


def lesson_name(code):
    """Từ mã 'K9_TSLG_CayCau' hoặc 'K9_TSLG' -> tên bài học."""
    if not code:
        return ""
    parts = str(code).split("_")
    if len(parts) >= 2:
        key = f"{parts[0]}_{parts[1]}"
        if key in LESSON_BY_CODE:
            return LESSON_BY_CODE[key][3]
    return ""


def lesson_lop(code):
    """Từ mã 'K9_TSLG_...' -> 9 (số khối lớp), 0 nếu không nhận ra."""
    m = re.match(r"^K(\d+)_", str(code or ""))
    return int(m.group(1)) if m else 0


def _no_accent(s):
    s = unicodedata.normalize("NFD", str(s))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def slug_words(text, max_words=3):
    """'Cây cầu bắc qua sông' -> 'CayCau' (CamelCase, bỏ dấu)."""
    words = re.findall(r"[0-9A-Za-zÀ-ỹ]+", str(text or ""))
    stop = {"cua", "va", "trong", "mot", "cac", "cho", "voi", "ve",
            "bai", "toan", "hoi", "vi", "du", "the", "la", "co", "duoc"}
    keep = []
    for w in words:
        wn = _no_accent(w).lower()
        if wn in stop and len(keep) > 0:
            continue
        keep.append(_no_accent(w).capitalize())
        if len(keep) >= max_words:
            break
    return "".join(keep) or "Hinh"


def make_figure_code(lop, ma_bai, noi_dung, stt=None):
    """Ghép mã hình chuẩn: K9_TSLG_CayCau (kèm số thứ tự nếu cần)."""
    lop = int(lop) if str(lop).isdigit() else 9
    ma = _no_accent(ma_bai or "KHAC").upper().replace(" ", "")
    slug = slug_words(noi_dung)
    code = f"K{lop}_{ma}_{slug}"
    if stt:
        code = f"{code}{int(stt):02d}"
    return code


THUMB_COL_W = 150      # bề ngang cột ảnh trong bảng
THUMB_ROW_H = 104      # chiều cao mỗi dòng để ảnh đủ rõ

LOP_LIST = ["Lớp 6", "Lớp 7", "Lớp 8", "Lớp 9", "Lớp 10", "Lớp 11", "Lớp 12", "Khác"]
LOAI_LIST = ["Đại số", "Hình học", "Thực tế", "Khác"]
SORT_MODES = ["Mới nhất", "Cũ nhất", "Tên A → Z", "Tên Z → A", "Theo chủ đề", "Theo khối lớp"]
GALLERY_COLUMNS = (6, 7, 8)
DEFAULT_SORT = "Tên A → Z"


def _figure_date(fig):
    digits = "".join(re.findall(r"\d", str(fig.get("created") or "")))[:14]
    return digits.ljust(14, "0") if len(digits) >= 8 else ""


def _figure_grade(fig):
    found = re.search(r"\d+", str(fig.get("lop") or ""))
    return int(found.group()) if found else 99


def sort_figures(figures, mode):
    """Order gallery figures; ties and missing values fall back to the name."""
    from external_library import search_text
    name = lambda f: search_text(f.get("name", ""))
    if mode in ("Mới nhất", "Cũ nhất"):
        dated = sorted((f for f in figures if _figure_date(f)), key=name)
        dated.sort(key=_figure_date, reverse=mode == "Mới nhất")
        return dated + sorted((f for f in figures if not _figure_date(f)), key=name)
    if mode == "Tên Z → A":
        return sorted(figures, key=name, reverse=True)
    if mode == "Theo chủ đề":
        topic = lambda f: search_text(f.get("chu_de") or f.get("dang") or f.get("nhom") or "")
        return sorted(figures, key=lambda f: (not topic(f), topic(f), name(f)))
    if mode == "Theo khối lớp":
        return sorted(figures, key=lambda f: (_figure_grade(f), name(f)))
    return sorted(figures, key=name)
DANG_LIST = ["Khác", "Đồ thị", "Thống kê", "Đường tròn", "Tam giác", "Hình thang",
             "Nón", "Nón-Đo chiều cao", "Cầu", "Trụ", "Đo chiều cao", "Đối xứng"]

# Preamble ĐẦY ĐỦ mặc định — giống hệt file main mà thầy vẫn dùng để biên dịch,
# nhờ vậy hình trong TikZ Manager render y như trong tài liệu thật.
DEFAULT_FULL_PREAMBLE = '\\documentclass[tikz,border=4mm]{standalone}\n\\usepackage[T5]{fontenc}\n\\usepackage[utf8]{inputenc}\n\\usepackage[vietnamese]{babel}\n\\usepackage{amsmath,amssymb}\n\\usepackage{tikz}\n\\usetikzlibrary{calc,intersections,angles,quotes,patterns,through,arrows.meta,positioning,decorations.markings}\n'


TZ_DEFAULT_CFG = {
    "external_library_dir": DEFAULT_EXTERNAL_ROOT,
    "latex_cmd": "pdflatex",
    "dpi": 200,
    "thumb_dpi": 110,
    "timeout": 60,
    "auto_render": True,     # mở app là tự render hình chưa có ảnh
    "batch_size": 50,        # số hình gộp trong MỘT lần chạy pdflatex
    "user_preamble": "",
    "full_preamble": DEFAULT_FULL_PREAMBLE,
    "extra_libraries": ("arrows.meta,calc,intersections,angles,quotes,patterns,"
                        "positioning,shapes.geometric,decorations.pathmorphing,"
                        "decorations.pathreplacing,decorations.markings,shadings"),
    "name_prefix": "T9-TSLG",
}


# ----------------------------------------------------------------------------
# Lưu trữ cấu hình & thư viện
# ----------------------------------------------------------------------------
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return json.loads(json.dumps(default))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Không đọc được dữ liệu {path}. Tệp được giữ nguyên: {exc}") from exc


def save_json(path, data):
    ensure_dirs()
    atomic_save_json(path, data, indent=1)


# ============================================================================
#  BỘ MẪU TRÌNH BÀY LỜI GIẢI — lưu JSON, dùng cho nút ③ Lời giải
#  Mỗi mẫu: {id, lop, chuong, bai, tu_khoa, code}
# ============================================================================
# -*- coding: utf-8 -*-
# Danh mục Chương/Bài chuẩn, parse từ BỘ MÃ ĐỊNH DANH (SGK KNTT).
# Cấu trúc: SGK_CATALOG[lop] = [{'so','ten','pm','bai':[{'so','ten'}]}]
SGK_CATALOG = {
    6: [
        {'so': 1, 'ten': 'Tập hợp các số tự nhiên', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Tập hợp'}, {'so': 2, 'ten': 'Cách ghi số tự nhiên'}, {'so': 3, 'ten': 'Thứ tự trong tập hợp các số tự nhiên'}, {'so': 4, 'ten': 'Phép cộng và phép trừ số tự nhiên'}, {'so': 5, 'ten': 'Phép nhân và phép chia số tự nhiên'}, {'so': 6, 'ten': 'Lũy thừa với số mũ tự nhiên'}, {'so': 7, 'ten': 'Thứ tự thực hiện các phép tính'}]},
        {'so': 2, 'ten': 'Tính chia hết trong tập hợp các số tự nhiên', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Quan hệ chia hết và tính chất'}, {'so': 2, 'ten': 'Dấu hiệu chia hết'}, {'so': 3, 'ten': 'Số nguyên tố'}, {'so': 4, 'ten': 'Ước chung. Ước chung lớn nhất'}, {'so': 5, 'ten': 'Bội chung. Bội chung nhỏ nhất'}]},
        {'so': 3, 'ten': 'Số nguyên', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Tập hợp các số nguyên'}, {'so': 2, 'ten': 'Phép cộng và phép trừ số nguyên'}, {'so': 3, 'ten': 'Quy tắc dấu ngoặc'}, {'so': 4, 'ten': 'Phép nhân số nguyên'}, {'so': 5, 'ten': 'Phép chia hết. Ước và bội của một số nguyên'}]},
        {'so': 4, 'ten': 'Phân số', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Mở rộng phân số. Phân số bằng nhau'}, {'so': 2, 'ten': 'So sánh phân số. Hỗn số dương'}, {'so': 3, 'ten': 'Phép cộng và phép trừ phân số'}, {'so': 4, 'ten': 'Phép nhân và phép chia phân số'}, {'so': 5, 'ten': 'Hai bài toán về phân số'}]},
        {'so': 5, 'ten': 'Số thập phân', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Số thập phân'}, {'so': 2, 'ten': 'Tính toán với số thập phân'}, {'so': 3, 'ten': 'Làm tròn và ước lượng'}, {'so': 4, 'ten': 'Một số bài toán về tỉ số và tỉ số phần trăm'}]},
        {'so': 6, 'ten': 'Dữ liệu và xác suất thực nghiệm', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Dữ liệu và thu thập dữ liệu'}, {'so': 2, 'ten': 'Bảng thống kê và biểu đồ tranh'}, {'so': 3, 'ten': 'Biểu đồ cột'}, {'so': 4, 'ten': 'Biểu đồ cột kép'}, {'so': 5, 'ten': 'Kết quả có thể và sự kiện trong trò chơi, thí nghiệm'}, {'so': 6, 'ten': 'Xác suất thực nghiệm'}]},
        {'so': 1, 'ten': 'Một số hình phẳng trong thực tiễn', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Hình tam giác đều. Hình vuông. Hình lục giác đều'}, {'so': 2, 'ten': 'Hình chữ nhật. Hình thoi. Hình bình hành. Hình thang cân'}, {'so': 3, 'ten': 'Chu vi và diện tích của một số tứ giác đã học'}]},
        {'so': 2, 'ten': 'Tính đối xứng của hình phẳng trong tự nhiên', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Hình có trục đối xứng'}, {'so': 2, 'ten': 'Hình có tâm đối xứng'}]},
        {'so': 3, 'ten': 'Những hình hình học cơ bản', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Điểm và đường thẳng'}, {'so': 2, 'ten': 'Điểm nằm giữa hai điểm. Tia'}, {'so': 3, 'ten': 'Đoạn thẳng. Độ dài đoạn thẳng'}, {'so': 4, 'ten': 'Trung điểm của đoạn thẳng'}, {'so': 5, 'ten': 'Góc'}, {'so': 6, 'ten': 'Số đo góc'}]},
    ],
    7: [
        {'so': 1, 'ten': 'Số hữu tỉ', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Tập hợp các số hữu tỉ'}, {'so': 2, 'ten': 'Cộng, trừ, nhân, chia số hữu tỉ'}, {'so': 3, 'ten': 'Lũy thừa với số mũ tự nhiên của một số hữu tỉ'}, {'so': 4, 'ten': 'Thứ tự thực hiện các phép tính. Quy tắc chuyển vế'}]},
        {'so': 2, 'ten': 'Số thực', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Làm quen với số thập phân vô hạn tuần hoàn'}, {'so': 2, 'ten': 'Số vô tỉ. Căn bậc hai số học'}, {'so': 3, 'ten': 'Tập hợp các số thực'}]},
        {'so': 3, 'ten': 'Thu thập và biểu diễn dữ liệu', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Thu thập và phân loại dữ liệu'}, {'so': 2, 'ten': 'Biểu đồ hình quạt tròn'}, {'so': 3, 'ten': 'Biểu đồ đoạn thẳng'}]},
        {'so': 4, 'ten': 'Tỉ lệ thức và đại lượng tỉ lệ', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Tỉ lệ thức'}, {'so': 2, 'ten': 'Tính chất của dãy tỉ số bằng nhau'}, {'so': 3, 'ten': 'Đại lượng tỉ lệ thuận'}, {'so': 4, 'ten': 'Đại lượng tỉ lệ nghịch'}]},
        {'so': 5, 'ten': 'Biểu thức đại số và đa thức một biến', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Biểu thức đại số'}, {'so': 2, 'ten': 'Đa thức một biến'}, {'so': 3, 'ten': 'Phép cộng và phép trừ đa thức một biến'}, {'so': 4, 'ten': 'Phép nhân đa thức một biến'}, {'so': 5, 'ten': 'Phép chia đa thức một biến'}]},
        {'so': 6, 'ten': 'Làm quen với biến cố và xác suất của biến cố', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Làm quen với biến cố'}, {'so': 2, 'ten': 'Làm quen với xác suất của biến cố'}]},
        {'so': 1, 'ten': 'Góc và đường thẳng song song', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Góc ở vị trí đặc biệt. Tia phân giác của một góc'}, {'so': 2, 'ten': 'Hai đường thẳng song song và dấu hiệu nhận biết'}, {'so': 3, 'ten': 'Tiên đề euclid. Tính chất của hai đường thẳng song song'}, {'so': 4, 'ten': 'Định lí và chứng minh định lí'}]},
        {'so': 2, 'ten': 'Tam giác bằng nhau', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Tổng các góc trong một tam giác'}, {'so': 2, 'ten': 'Hai tam giác bằng nhau. Trường hợp bằng nhau thứ nhất của tam giác'}, {'so': 3, 'ten': 'Trường hợp bằng nhau thứ hai và thứ ba của tam giác'}, {'so': 4, 'ten': 'Các trường hợp bằng nhau của tam giác vuông'}, {'so': 5, 'ten': 'Tam giác cân. Đường trung trực của đoạn thẳng'}]},
        {'so': 3, 'ten': 'Quan hệ giữa các yếu tố trong một tam giác', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Quan hệ giữa góc và cạnh đối diện trong một tam giác'}, {'so': 2, 'ten': 'Quan hệ giữa đường vuông góc và đường xiên'}, {'so': 3, 'ten': 'Quan hệ giữa ba cạnh của một tam giác'}, {'so': 4, 'ten': 'Sự đồng quy của ba trung tuyến, ba đường phân giác trong một tam giác'}, {'so': 5, 'ten': 'Sự đồng quy của ba đường trung trực, ba đường cao trong một tam giác'}]},
        {'so': 4, 'ten': 'Một số hình khối trong thực tiễn', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Hình hộp chữ nhật và hình lập phương'}, {'so': 2, 'ten': 'Hình lăng trụ đứng tam giác và hình lăng trụ đứng tứ giác'}]},
    ],
    8: [
        {'so': 1, 'ten': 'Đa thức', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Đơn thức'}, {'so': 2, 'ten': 'Đa thức'}, {'so': 3, 'ten': 'Phép cộng và phép trừ đa thức'}, {'so': 4, 'ten': 'Phép nhân đa thức'}, {'so': 5, 'ten': 'Phép chia đa thức cho đơn thức'}]},
        {'so': 2, 'ten': 'Hằng đẳng thức đáng nhớ và ứng dụng', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Hiệu hai bình phương. Bình phương của một tổng hay một hiệu'}, {'so': 2, 'ten': 'Lập phương của một tổng hay một hiệu'}, {'so': 3, 'ten': 'Tổng và hiệu hai lập phương'}, {'so': 4, 'ten': 'Phân tích đa thức thành nhân tử'}]},
        {'so': 3, 'ten': 'Dữ liệu và biểu đồ', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Thu thập và phân loại dữ liệu'}, {'so': 2, 'ten': 'Biểu diễn dữ liệu bằng bảng, biểu đồ'}, {'so': 3, 'ten': 'Phân tích số liệu thống kê dựa vào biểu đồ'}]},
        {'so': 4, 'ten': 'Phân thức đại số', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Phân thức đại số'}, {'so': 2, 'ten': 'Tính chất cơ bản của phân thức đại số'}, {'so': 3, 'ten': 'Phép cộng và phép trừ phân thức đại số'}, {'so': 4, 'ten': 'Phép nhân và phép chia phân thức đại số'}]},
        {'so': 5, 'ten': 'Phương trình bậc nhất và hàm số bậc nhất', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Phương trình bậc nhất một ẩn'}, {'so': 2, 'ten': 'Giải bài toán bằng cách lập phương trình'}, {'so': 3, 'ten': 'Khái niệm hàm số và đồ thị của hàm số'}, {'so': 4, 'ten': 'Hàm số bậc nhất và đồ thị của hàm số bậc nhất'}, {'so': 5, 'ten': 'Hệ số góc của đường thẳng'}]},
        {'so': 6, 'ten': 'Mở đầu về tính xác suất của biến cố', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Kết quả có thể và kết quả thuận lợi'}, {'so': 2, 'ten': 'Cách tính xác suất của biến cố bằng tỉ số'}, {'so': 3, 'ten': 'Mối liên hệ giữa xác suất thực nghiệm với xác suất và ứng dụng'}]},
        {'so': 1, 'ten': 'Tứ giác', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Tứ giác'}, {'so': 2, 'ten': 'Hình thang cân'}, {'so': 3, 'ten': 'Hình bình hành'}, {'so': 4, 'ten': 'Hình chữ nhật'}, {'so': 5, 'ten': 'Hình thoi và hình vuông'}]},
        {'so': 2, 'ten': 'Định lí thalès', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Định lí thalès trong tam giác'}, {'so': 2, 'ten': 'Đường trung bình của tam giác'}, {'so': 3, 'ten': 'Tính chất đường phân giác của tam giác'}]},
        {'so': 3, 'ten': 'Tam giác đồng dạng', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Hai tam giác đồng dạng'}, {'so': 2, 'ten': 'Ba trường hợp đồng dạng của hai tam giác'}, {'so': 3, 'ten': 'Định lí pythagore và ứng dụng'}, {'so': 4, 'ten': 'Các trường hợp đồng dạng của hai tam giác vuông'}, {'so': 5, 'ten': 'Hình đồng dạng'}]},
        {'so': 4, 'ten': 'Một số hình khối trong thực tiễn', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Hình chóp tam giác đều'}, {'so': 2, 'ten': 'Hình chóp tứ giác đều'}]},
    ],
    9: [
        {'so': 1, 'ten': 'Phương trình và hệ hai phương trình bậc nhất hai ẩn', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Khái niệm phương trình và hệ hai phương trình bậc nhất hai ẩn'}, {'so': 2, 'ten': 'Giải hệ hai phương trình bậc nhất hai ẩn'}, {'so': 3, 'ten': 'Giải bài toán bằng cách lập hệ phương trình'}]},
        {'so': 2, 'ten': 'Phương trình và bất phương trình bậc nhất một ẩn', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Phương trình quy về phương trình bậc nhất một ẩn'}, {'so': 2, 'ten': 'Bất đẳng thức và tính chất'}, {'so': 3, 'ten': 'Bất phương trình bậc nhất một ẩn'}]},
        {'so': 3, 'ten': 'Căn bậc hai và căn bậc ba', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Căn bậc hai và căn thức bậc hai'}, {'so': 2, 'ten': 'Khai căn bậc hai với phép nhân và phép chia'}, {'so': 3, 'ten': 'Biến đổi đơn giản và rút gọn biểu thức chứa căn thức bậc hai'}, {'so': 4, 'ten': 'Căn bậc ba và căn thức bậc ba'}]},
        {'so': 4, 'ten': 'Hàm số y=ax^2. Phương trình bậc hai một ẩn', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Hàm số y=ax^2'}, {'so': 2, 'ten': 'Phương trình bậc hai một ẩn'}, {'so': 3, 'ten': 'Định lí viète và ứng dụng'}, {'so': 4, 'ten': 'Giải bài toán bằng cách lập phương trình'}]},
        {'so': 5, 'ten': 'Tần số và tần số tương đối', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Bảng tần số và biểu đồ tần số'}, {'so': 2, 'ten': 'Bảng tần số tương đối và biểu đồ tần số tương đối'}, {'so': 3, 'ten': 'Bảng tần số, tần số tương đối ghép nhóm và biểu đồ'}]},
        {'so': 6, 'ten': 'Xác suất của biến cố trong một số mô hình xác suất đơn giản', 'pm': 'Đại số', 'bai': [{'so': 1, 'ten': 'Phép thử ngẫu nhiên và không gian mẫu'}, {'so': 2, 'ten': 'Xác suất của biến cố liên quan tới phép thử'}]},
        {'so': 1, 'ten': 'Hệ thức lượng trong tam giác vuông', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Tỉ số lượng giác của góc nhọn'}, {'so': 2, 'ten': 'Một số hệ thức giữa cạnh, góc trong tam giác vuông và ứng dụng'}]},
        {'so': 2, 'ten': 'Đường tròn', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Mở đầu về đường tròn'}, {'so': 2, 'ten': 'Cung và dây của một đường tròn'}, {'so': 3, 'ten': 'Độ dài của cung tròn. Diện tích hình quạt tròn và hình vành khuyên'}, {'so': 4, 'ten': 'Vị trí tương đối của đường thẳng và đường tròn'}, {'so': 5, 'ten': 'Vị trí tương đối của hai đường tròn'}]},
        {'so': 3, 'ten': 'Đường tròn ngoại tiếp và đường tròn nội tiếp', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Góc nội tiếp'}, {'so': 2, 'ten': 'Đường tròn ngoại tiếp và đường tròn nội tiếp của một tam giác'}, {'so': 3, 'ten': 'Tứ giác nội tiếp'}, {'so': 4, 'ten': 'Đa giác đều'}]},
        {'so': 4, 'ten': 'Một số hình khối trong thực tiễn', 'pm': 'Hình học', 'bai': [{'so': 1, 'ten': 'Hình trụ và hình nón'}, {'so': 2, 'ten': 'Hình cầu'}]},
    ],
}


def sgk_chuong_list(lop):
    """Danh sách chương của một khối, dạng 'Chương N. Tên'. Từ BỘ MÃ ĐỊNH DANH."""
    out = []
    for c in SGK_CATALOG.get(int(lop) if str(lop).isdigit() else lop, []):
        out.append("Chương %d. %s" % (c["so"], c["ten"]))
    return out


def sgk_bai_list(lop, chuong_label):
    """Danh sách bài 'Bài M. Tên' của khối + chương (chuong_label như 'Chương 1. Đa thức')."""
    lop = int(lop) if str(lop).isdigit() else lop
    for c in SGK_CATALOG.get(lop, []):
        if ("Chương %d. %s" % (c["so"], c["ten"])) == chuong_label:
            return ["Bài %d. %s" % (b["so"], b["ten"]) for b in c["bai"]]
    return []


def sgk_pm_cua_chuong(lop, chuong_label):
    """Suy Đại số / Hình học từ danh mục cho một chương."""
    lop = int(lop) if str(lop).isdigit() else lop
    for c in SGK_CATALOG.get(lop, []):
        if ("Chương %d. %s" % (c["so"], c["ten"])) == chuong_label:
            return c.get("pm", "")
    return ""


MAU_FILE = os.path.join(APP_DIR, "mauloigiai.json")


def mau_load():
    data = load_json(MAU_FILE, [])
    return data if isinstance(data, list) else []


def mau_save(items):
    save_json(MAU_FILE, items)


def _mau_norm(s):
    return _bl_norm(s) if "_bl_norm" in globals() else (s or "").strip().lower()


def mau_match(mau_list, lop, chuong=""):
    """Chọn mẫu khớp: cùng khối + chương; nếu không rõ/không có chương thì
    LÙI về cùng khối. Trả về danh sách mẫu (mẫu cùng chương xếp trước)."""
    if not mau_list or not lop:
        return []
    same_lop = [m for m in mau_list if str(m.get("lop", "")) == str(lop)]
    if not same_lop:
        return []
    ch = (chuong or "").strip().lower()
    if ch:
        same_ch = [m for m in same_lop
                   if (m.get("chuong") or "").strip().lower() == ch]
        if same_ch:
            return same_ch          # khớp chặt được -> chỉ dùng đúng chương
    return same_lop                 # tầng lùi: cùng khối


def mau_prompt_block(mau_list, lop, chuong=""):
    """Dựng đoạn prompt chứa các mẫu trình bày để chèn vào prompt lời giải."""
    ms = mau_match(mau_list, lop, chuong)
    if not ms:
        return ""
    out = ["\n" + "=" * 40,
           "MẪU TRÌNH BÀY CHUẨN (bắt buộc theo phong cách này khi viết lời giải):",
           "=" * 40]
    for i, m in enumerate(ms, 1):
        tag = "Khối %s" % m.get("lop", "")
        if m.get("chuong"):
            tag += " · %s" % m["chuong"]
        if m.get("bai"):
            tag += " · %s" % m["bai"]
        out.append("\n--- Mẫu %d (%s) ---" % (i, tag))
        if m.get("tu_khoa"):
            out.append("Áp dụng cho bài có từ khóa: %s" % m["tu_khoa"])
        out.append(m.get("code", "").strip())
    out.append("\n(Với mỗi bài trong đề, chọn mẫu phù hợp nhất theo từ khóa/dạng "
               "rồi trình bày lời giải THEO ĐÚNG phong cách mẫu: cách dùng "
               "\\loigiai, enumerate, xuống dòng, ký hiệu. Nếu không mẫu nào "
               "khớp thì giải theo quy tắc chung.)")
    return "\n".join(out)


def mau_prompt_block_all(mau_list):
    """Dựng đoạn prompt chứa TẤT CẢ mẫu (mọi khối), sắp theo khối rồi chương,
    để AI tự dò và chọn mẫu phù hợp cho từng bài. Trả '' nếu chưa có mẫu."""
    if not mau_list:
        return ""

    def _key(m):
        try:
            lop = int(m.get("lop", 99))
        except (TypeError, ValueError):
            lop = 99
        import re as _re
        mch = _re.search(r"Chương\s+(\d+)", m.get("chuong", "") or "")
        cso = int(mch.group(1)) if mch else 99
        mba = _re.search(r"Bài\s+(\d+)", m.get("bai", "") or "")
        bso = int(mba.group(1)) if mba else 99
        return (lop, cso, bso)

    ms = sorted(mau_list, key=_key)
    out = ["\n" + "=" * 40,
           "BỘ MẪU TRÌNH BÀY CHUẨN (dò toàn bộ — AI TỰ CHỌN mẫu phù hợp với "
           "từng bài trong đề dựa vào khối/chương/từ khóa/dạng bài):",
           "=" * 40]
    for i, m in enumerate(ms, 1):
        tag = "Khối %s" % m.get("lop", "")
        if m.get("chuong"):
            tag += " · %s" % m["chuong"]
        if m.get("bai"):
            tag += " · %s" % m["bai"]
        out.append("\n--- Mẫu %d (%s) ---" % (i, tag))
        if m.get("tu_khoa"):
            out.append("Áp dụng cho bài có từ khóa: %s" % m["tu_khoa"])
        out.append(m.get("code", "").strip())
    out.append("\n(QUY TẮC ÁP MẪU: với MỖI bài trong đề, tự xác định bài thuộc "
               "khối/dạng nào rồi chọn mẫu khớp nhất và trình bày THEO ĐÚNG "
               "phong cách mẫu đó — cách dùng \\loigiai, enumerate, xuống dòng "
               "\\\\, ký hiệu toán. Bài nào không có mẫu khớp thì làm theo quy "
               "tắc chung. KHÔNG áp nhầm mẫu của khối/dạng khác.)")
    return "\n".join(out)



def tz_load_config():
    cfg = dict(TZ_DEFAULT_CFG)
    cfg.update(load_json(TZ_CFG_FILE, {}))
    configure_tool_dirs(cfg)
    return cfg


def configure_tool_dirs(cfg):
    global _TOOL_DIRS
    _TOOL_DIRS = [p.strip().strip('"') for p in str(cfg.get("tool_dirs", "")).split(";") if p.strip()]
    latex = str(cfg.get("latex_cmd", "pdflatex")).strip().strip('"')
    if os.path.dirname(latex):
        _TOOL_DIRS.append(os.path.dirname(latex))


def load_library():
    lib = load_json(LIB_FILE, [])
    if isinstance(lib, dict):
        lib = lib.get("figures", [])
    if not isinstance(lib, list) or any(not isinstance(f, dict) for f in lib):
        raise ValueError("Thư viện hình phải là danh sách đối tượng JSON.")
    seen = set()
    for fig in lib:
        fid = fig.get("id")
        if not isinstance(fid, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", fid) or fid in seen:
            raise ValueError("Thư viện chứa mã hình trùng hoặc không hợp lệ; dữ liệu gốc được giữ nguyên.")
        seen.add(fid)
        if not isinstance(fig.get("code", ""), str):
            raise ValueError("Mã TikZ trong thư viện phải là văn bản.")
    return lib


def save_library(lib):
    save_json(LIB_FILE, [fig for fig in lib if not fig.get("_external")])


def code_hash(code: str) -> str:
    # Whitespace inside node text can be meaningful: do not collapse it.
    return hashlib.sha256(code.strip().replace("\r\n", "\n").encode("utf-8")).hexdigest()


def new_id() -> str:
    return uuid.uuid4().hex[:10]


# ----------------------------------------------------------------------------
# Trích xuất khối tikzpicture từ file .tex (cân bằng begin/end, hỗ trợ lồng nhau)
# ----------------------------------------------------------------------------
BEGIN_T = r"\begin{tikzpicture}"
END_T = r"\end{tikzpicture}"


# Các lệnh cần lấy kèm để hình vẽ ra ĐÚNG như trong tài liệu gốc
_DEP_PATTERNS = (
    r"\\definecolor\s*\{[^}]*\}\s*\{[^}]*\}\s*\{[^}]*\}",
    r"\\colorlet\s*\{[^}]*\}\s*\{[^}]*\}",
    r"\\usetikzlibrary\s*\{[^}]*\}",
    r"\\usepgfplotslibrary\s*\{[^}]*\}",
    r"\\pgfplotsset\s*\{(?:[^{}]|\{[^{}]*\})*\}",
    r"\\tikzset\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}",
    r"\\tikzstyle\s*\{[^}]*\}\s*=\s*\[[^\]]*\]",
    r"\\pgfdeclare[a-zA-Z]*\s*(?:\{[^}]*\}){1,4}",
)


def extract_tex_deps(text, max_chars=None):
    """Extract complete shared declarations; never flatten comment lines."""
    outside=[]
    last=0
    for start,end,_ in extract_tikz_blocks(text):
        outside.append(text[last:start])
        last=end
    outside.append(text[last:])
    return complete_dependencies("\n".join(outside))


def extract_tikz_blocks(text: str):
    masked = mask_tex_comments(text)
    blocks, depth, start = [], 0, None
    pattern = re.compile(r"\\(begin|end)\{tikzpicture\}")
    for match in pattern.finditer(masked):
        if match[1] == "begin":
            if depth == 0:
                start = match.start()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                blocks.append((start, match.end(), text[start:match.end()]))
    return blocks


def strip_tex(s: str) -> str:
    """Bỏ lệnh TeX để lấy chuỗi văn bản gợi ý tên."""
    s = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", s)
    s = re.sub(r"[{}$&%#_^~]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def guess_name(context_before: str, idx_in_file: int) -> str:
    """Đoán tên hình từ văn bản đứng trước khối tikz."""
    tail = context_before[-800:]
    m = list(re.finditer(r"\\(?:section|subsection|item|bai|cau)\*?\s*(\[[^\]]*\])?\s*{([^}]*)}",
                         tail, re.IGNORECASE))
    cand = ""
    if m:
        cand = strip_tex(m[-1].group(2))
    if not cand:
        m2 = list(re.finditer(r"(Bài|Câu|Ví dụ)\s*\d+[^\n]{0,80}", tail))
        if m2:
            cand = strip_tex(m2[-1].group(0))
    if not cand:
        lines = [strip_tex(x) for x in tail.splitlines() if strip_tex(x)]
        if lines:
            cand = lines[-1]
    cand = cand.strip(" .:;,-")
    if len(cand) > 60:
        cand = cand[:60].rstrip()
    if not cand:
        cand = "Hình"
    return f"{cand} - hình {idx_in_file}"


# ----------------------------------------------------------------------------
# Phân loại heuristic: Loại (Đại số / Hình học / Thực tế) và Dạng bài
# ----------------------------------------------------------------------------
KW_THUCTE = ["thang", "cây", "nhà", "hồ", "bơi", "tháp", "cột", "đèn", "thuyền",
             "máy bay", "bóng", "cầu trượt", "hải đăng", "carton", "lon", "viên",
             "mảnh đất", "khu vườn", "bàn tay", "xe", "nón lá", "chùa", "đồng hồ",
             "includegraphics", "shading", "twemoji", "kem", "ly ", "cốc"]
KW_HINHHOC = ["tam giác", "đường tròn", "tứ giác", "hình vuông", "hình chữ nhật",
              "góc", "trung điểm", "vuông góc", "song song", "nội tiếp", "ngoại tiếp",
              "tkzDrawPolygon", "tkzDrawCircle", "angle", "circle", "polygon",
              "đối xứng", "lục giác", "hình thoi", "hình thang"]
KW_DAISO = ["đồ thị", "trục", "axis", "grid", "hàm số", "parabol", "y=", "y =",
            "ymin", "ymax", "xmin", "xmax", "->", "thống kê", "biểu đồ", "tần số",
            "addplot", "pgfplot", "domain", "samples"]

DANG_KEYWORDS = [
    ("Nón-Đo chiều cao", ["nón", "chiều cao"]),
    ("Nón", ["hình nón", "nón"]),
    ("Đồ thị", ["đồ thị", "addplot", "parabol", "hàm số", "domain"]),
    ("Thống kê", ["thống kê", "biểu đồ", "tần số", "cột"]),
    ("Hình thang", ["hình thang"]),
    ("Đo chiều cao", ["đo chiều cao", "chiều cao"]),
    ("Đường tròn", ["đường tròn", "circle", "tiếp xúc", "tiếp tuyến"]),
    ("Tam giác", ["tam giác"]),
    ("Cầu", ["hình cầu", "cầu"]),
    ("Trụ", ["hình trụ"]),
    ("Đối xứng", ["đối xứng"]),
]


def _score(text, kws):
    t = text.lower()
    return sum(1 for k in kws if k.lower() in t)


def classify_loai(code: str, context: str) -> str:
    blob = (context or "") + "\n" + code
    s_tt = _score(blob, KW_THUCTE)
    s_hh = _score(blob, KW_HINHHOC)
    s_ds = _score(blob, KW_DAISO)
    best = max(s_tt, s_hh, s_ds)
    if best == 0:
        return "Đại số" if ("\\draw[->" in code or "grid" in code) else "Khác"
    if best == s_tt:
        return "Thực tế"
    if best == s_hh:
        return "Hình học"
    return "Đại số"


def classify_dang(code: str, context: str) -> str:
    blob = ((context or "") + "\n" + code).lower()
    for dang, kws in DANG_KEYWORDS:
        if all(k in blob for k in kws) if len(kws) > 1 and dang == "Nón-Đo chiều cao" \
                else any(k in blob for k in kws):
            return dang
    return "Khác"


def guess_lop(context: str, filename: str) -> str:
    blob = (context or "") + " " + (filename or "")
    m = re.search(r"[Ll][ớo]p\s*(\d{1,2})", blob)
    if m and ("Lớp " + m.group(1)) in LOP_LIST:
        return "Lớp " + m.group(1)
    m = re.search(r"(?:tuy[eể]n sinh|thi v[àa]o)\s*10", blob, re.IGNORECASE)
    if m:
        return "Lớp 9"
    return "Lớp 9"


# ----------------------------------------------------------------------------
# Biên dịch LaTeX -> PNG
# ----------------------------------------------------------------------------

TEX_TEMPLATE = r"""\documentclass[tikz,border=3pt]{standalone}
\usepackage{amsmath,amssymb}
\usepackage{tikz}
\usetikzlibrary{%LIBS%}
%PREAMBLE%
\begin{document}
%BODY%
\end{document}
"""


def find_exe(*names):
    import glob
    directories = list(globals().get("_TOOL_DIRS", []))
    if os.name == "nt":
        for pattern in (r"C:\texlive\*\bin\windows", r"C:\texlive\*\bin\win32",
                        r"C:\texlive\*\tlpkg\tlgs\bin"):
            directories.extend(sorted(glob.glob(pattern), reverse=True))
        for root in (os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
            if not root:
                continue
            for pattern in ("MiKTeX/miktex/bin/x64", "Programs/MiKTeX/miktex/bin/x64",
                            "gs/gs*/bin", "poppler*/Library/bin", "poppler*/bin"):
                directories.extend(glob.glob(os.path.join(root, pattern)))
    for n in names:
        n = str(n).strip().strip('"')
        p = shutil.which(n)
        if p:
            return p
        if os.path.isfile(n):
            return os.path.abspath(n)
        for directory in directories:
            candidate = os.path.join(directory, n if n.lower().endswith(".exe") else n + ".exe")
            if os.path.isfile(candidate):
                return candidate
    return None


def run_cmd(cmd, cwd=None, timeout=60):
    return subprocess.run(cmd, cwd=cwd, timeout=timeout,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=(subprocess.CREATE_NO_WINDOW
                                         if os.name == "nt" else 0))


def pdf_to_png(pdf_path: str, png_path: str, dpi: int, timeout=60) -> str:
    base = os.path.splitext(png_path)[0]
    jobs = []
    for name in ("pdftoppm", "pdftocairo"):
        exe = find_exe(name)
        if exe:
            jobs.append([exe, "-png", "-r", str(dpi), "-singlefile", pdf_path, base])
    gs = find_exe("gswin64c", "gswin32c", "gs", "mgs")
    if gs:
        jobs.append([gs, "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pngalpha",
                     f"-r{dpi}", f"-sOutputFile={png_path}", pdf_path])
    magick = find_exe("magick")
    if magick:
        jobs.append([magick, "-density", str(dpi), pdf_path + "[0]", png_path])
    errors = []
    for command in jobs:
        try:
            result = run_cmd(command, timeout=timeout)
            if result.returncode == 0 and os.path.isfile(png_path) and os.path.getsize(png_path):
                return ""
            errors.append(os.path.basename(command[0]) + ": " + (result.stdout or b"").decode("utf-8", errors="replace")[-600:])
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(os.path.basename(command[0]) + ": " + str(exc))
    if errors:
        return "Không chuyển được PDF thành ảnh:\n" + "\n".join(errors)
    return "Chưa tìm thấy Poppler/Ghostscript. Vào cài đặt TikZ chọn thư mục công cụ PDF → ảnh."


_RENDER_DIRS = set()


def render_temp_dir(prefix):
    root = os.path.join(APP_DIR, "render-temp")
    os.makedirs(root, exist_ok=True)
    folder = tempfile.mkdtemp(prefix=prefix, dir=root)
    _RENDER_DIRS.add(os.path.realpath(folder))
    return folder


def cleanup_render_output(path):
    if not path:
        return
    folder = os.path.realpath(os.path.dirname(path))
    if folder not in _RENDER_DIRS:
        return
    try:
        os.remove(path)
    except OSError:
        pass
    # A batch output directory can still contain PNGs needed by later callbacks.
    if not any(name.lower().endswith(".png") for name in os.listdir(folder)):
        shutil.rmtree(folder, ignore_errors=True)
        _RENDER_DIRS.discard(folder)


def cleanup_render_dirs():
    for folder in list(_RENDER_DIRS):
        shutil.rmtree(folder, ignore_errors=True)
        _RENDER_DIRS.discard(folder)


def compile_tikz(code: str, cfg: dict, dpi: int = None) -> tuple:
    tmpdir = None
    success = False
    try:
        dpi = dpi or cfg.get("dpi", 200)
        body = code.strip()
        if not cfg.get("_fragment_mode") and "\\begin{tikzpicture}" not in body:
            body = "\\begin{tikzpicture}\n" + body + "\n\\end{tikzpicture}"
        full = (cfg.get("full_preamble") or "").strip()
        extra = (cfg.get("user_preamble") or "").strip()
        deps = render_dependencies((cfg.get("_deps") or "").strip())
        if deps:
            extra = (extra + "\n" + deps).strip()
        if full:
            # Dùng nguyên preamble đầy đủ (giống file main) — mọi \usepackage và
            # \usetikzlibrary đã nằm đúng thứ tự trong đó.
            tex = (full + ("\n" + extra if extra else "")
                   + "\n\\begin{document}\n" + body + "\n\\end{document}\n")
        else:
            tex = (TEX_TEMPLATE
                   .replace("%LIBS%", cfg.get("extra_libraries", ""))
                   .replace("%PREAMBLE%", extra)
                   .replace("%BODY%", body))
        tmpdir = render_temp_dir("tikzmgr_")
        tex_path = os.path.join(tmpdir, "fig.tex")
        with open(tex_path, "w", encoding="utf-8") as f:
            f.write(tex)
        latex = find_exe(cfg.get("latex_cmd", "pdflatex")) or cfg.get("latex_cmd", "pdflatex")
        if not find_exe(latex) and not os.path.exists(latex):
            return "", (f"Không tìm thấy '{latex}'. Kiểm tra MiKTeX/TeX Live đã cài và "
                        f"có trong PATH, hoặc đặt đường dẫn đầy đủ trong Cài đặt & API.")
        try:
            r = run_cmd([latex, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error",
                         "fig.tex"], cwd=tmpdir, timeout=cfg.get("timeout", 60))
        except subprocess.TimeoutExpired:
            return "", "Biên dịch quá thời gian."
        except OSError as exc:
            return "", "Không khởi chạy được bộ LaTeX: " + str(exc)
        pdf_path = os.path.join(tmpdir, "fig.pdf")
        if r.returncode != 0 or not os.path.exists(pdf_path):
            log = r.stdout.decode("utf-8", errors="replace") if r.stdout else ""
            errs = [l for l in log.splitlines() if l.startswith("!") or "Error" in l]
            tail = "\n".join(errs[:15]) or log[-2500:]
            return "", "Lỗi biên dịch LaTeX:\n" + tail
        png_path = os.path.join(tmpdir, "fig.png")
        err = pdf_to_png(pdf_path, png_path, dpi, timeout=cfg.get("timeout", 60))
        if err:
            return "", err
        success = True
        return png_path, ""
    finally:
        if tmpdir and not success:
            shutil.rmtree(tmpdir, ignore_errors=True)
            _RENDER_DIRS.discard(os.path.realpath(tmpdir))


BADFIG_FILE = os.path.join(APP_DIR, "hinh_loi.json")


def load_bad_figures():
    """Danh sách id hình đã biên dịch lỗi — không tự render lại nữa."""
    try:
        with open(BADFIG_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()


def mark_bad_figures(ids):
    bad = load_bad_figures() | {i for i in ids if i}
    try:
        ensure_dirs()
        with open(BADFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(bad), f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def clear_bad_figures():
    try:
        os.remove(BADFIG_FILE)
    except Exception:
        pass


def pdf_pages_to_png(pdf_path: str, out_dir: str, dpi: int, timeout=180):
    """Tách MỌI trang của PDF thành PNG. Trả về danh sách file theo thứ tự trang."""
    base = os.path.join(out_dir, "p")
    for names in (("pdftoppm",), ("pdftocairo",)):
        exe = find_exe(*names)
        if not exe:
            continue
        run_cmd([exe, "-png", "-r", str(dpi), pdf_path, base], timeout=timeout)
        got = sorted(glob_png(out_dir, "p-"), key=natural_page_key)
        if got:
            return got
    gs = find_exe("gswin64c", "gswin32c", "gs", "mgs")
    if gs:
        run_cmd([gs, "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pngalpha",
                 f"-r{dpi}", f"-sOutputFile={base}-%03d.png", pdf_path],
                timeout=timeout)
        got = sorted(glob_png(out_dir, "p-"), key=natural_page_key)
        if got:
            return got
    return []


def glob_png(d, prefix):
    try:
        return [os.path.join(d, f) for f in os.listdir(d)
                if f.startswith(prefix) and f.lower().endswith(".png")]
    except Exception:
        return []


def compile_tikz_batch(codes, cfg, dpi=None, timeout=None):
    """Biên dịch NHIỀU hình trong MỘT lần chạy pdflatex.

    Lớp standalone cho mỗi tikzpicture thành một trang PDF riêng, nên nạp gói
    một lần dùng cho cả lô — nhanh hơn nhiều so với chạy từng hình.

    Trả về (danh_sách_png_theo_thứ_tự, lỗi). Nếu lỗi thì danh sách rỗng và
    người gọi nên chia đôi lô để tìm hình hỏng.
    """
    dpi = dpi or cfg.get("thumb_dpi", 110)
    timeout = timeout or max(90, 12 * len(codes))
    bodies = []
    for code in codes:
        b = (code or "").strip()
        if "\\begin{tikzpicture}" not in b:
            b = "\\begin{tikzpicture}\n" + b + "\n\\end{tikzpicture}"
        bodies.append(b)
    full = (cfg.get("full_preamble") or "").strip()
    extra = (cfg.get("user_preamble") or "").strip()
    deps = render_dependencies((cfg.get("_deps") or "").strip())
    if deps:
        extra = (extra + "\n" + deps).strip()
    doc = "\n".join(bodies)
    if full:
        tex = (full + ("\n" + extra if extra else "")
               + "\n\\begin{document}\n" + doc + "\n\\end{document}\n")
    else:
        tex = (TEX_TEMPLATE.replace("%LIBS%", cfg.get("extra_libraries", ""))
               .replace("%PREAMBLE%", extra).replace("%BODY%", doc))
    tmpdir = render_temp_dir("tikzbatch_")
    try:
        with open(os.path.join(tmpdir, "fig.tex"), "w", encoding="utf-8") as f:
            f.write(tex)
        latex = find_exe(cfg.get("latex_cmd", "pdflatex")) or cfg.get("latex_cmd", "pdflatex")
        if not find_exe(latex) and not os.path.exists(latex):
            return [], f"Không tìm thấy '{latex}'."
        try:
            r = run_cmd([latex, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error",
                         "fig.tex"], cwd=tmpdir, timeout=timeout)
        except subprocess.TimeoutExpired:
            return [], "Biên dịch lô quá thời gian."
        except OSError as exc:
            return [], "Không khởi chạy được bộ LaTeX: " + str(exc)
        pdf = os.path.join(tmpdir, "fig.pdf")
        if r.returncode != 0 or not os.path.exists(pdf):
            log = r.stdout.decode("utf-8", errors="replace") if r.stdout else ""
            errs = [l for l in log.splitlines()
                    if l.startswith("!") or "Error" in l]
            return [], "Lỗi biên dịch lô:\n" + ("\n".join(errs[:10])
                                                or log[-1200:])
        pngs = pdf_pages_to_png(pdf, tmpdir, dpi, timeout)
        if len(pngs) != len(codes):
            return [], ("Số trang (%d) không khớp số hình (%d)."
                        % (len(pngs), len(codes)))
        # copy ra thư mục tạm riêng để tmpdir xoá được
        keep = render_temp_dir("tikzout_")
        out = []
        for i, p in enumerate(pngs):
            d = os.path.join(keep, "f%04d.png" % i)
            shutil.copyfile(p, d)
            out.append(d)
        return out, ""
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        _RENDER_DIRS.discard(os.path.realpath(tmpdir))


def render_figures_batched(figs, cfg, on_png, stop_check=None, progress=None,
                           batch_size=50):
    """Render danh sách hình theo lô, lô hỏng thì tự chia đôi để cô lập.

    figs      : [{'id','name','code','_deps'}...]
    on_png    : hàm nhận (fig, png_path) khi render xong một hình
    Trả về (số_thành_công, [id hình lỗi]).
    """
    ok, bad = 0, []
    total = len(figs)
    donecnt = [0]

    def run(group):
        nonlocal ok
        if stop_check and stop_check():
            return
        if not group:
            return
        # hình có màu/style riêng thì phải render lẻ, không gộp được
        if len(group) > 1 and any((f.get("deps") or f.get("_deps") or "").strip() for f in group):
            for f in group:
                run([f])
            return
        c = dict(cfg)
        c["_deps"] = (group[0].get("deps") or group[0].get("_deps") or "") if len(group) == 1 else ""
        pngs, err = compile_tikz_batch([f.get("code", "") for f in group],
                                       c, cfg.get("thumb_dpi", 110))
        if not err and len(pngs) == len(group):
            for f, p in zip(group, pngs):
                try:
                    on_png(f, p)
                    ok += 1
                except Exception:
                    bad.append(f.get("id", ""))
                finally:
                    cleanup_render_output(p)
                donecnt[0] += 1
                if progress:
                    progress(donecnt[0], total, f.get("name", ""))
            return
        if len(group) == 1:
            bad.append(group[0].get("id", ""))
            donecnt[0] += 1
            if progress:
                progress(donecnt[0], total, group[0].get("name", ""))
            return
        mid = len(group) // 2          # lô hỏng -> chia đôi tìm hình lỗi
        run(group[:mid])
        run(group[mid:])

    for i in range(0, total, batch_size):
        if stop_check and stop_check():
            break
        run(figs[i:i + batch_size])
    return ok, bad


class RenderWorker(ManagedThread):
    """Render 1 hình trong luồng nền."""
    done = Signal(str, str)  # png_path, error

    def __init__(self, code, cfg, dpi=None, parent=None):
        super().__init__(parent)
        self.code, self.cfg, self.dpi = code, cfg, dpi

    def run(self):
        try:
            png, err = compile_tikz(self.code, self.cfg, self.dpi)
        except Exception:
            png, err = "", ("Lỗi khi biên dịch:\n"
                            + traceback.format_exc()[-600:])
        self.done.emit(png or "", err or "")


class BatchThumbWorker(ManagedThread):
    """Render thumbnail cho danh sách hình."""
    progress = Signal(int, int, str)   # i, total, name
    done = Signal(int, int)            # ok, fail

    def __init__(self, figures, cfg, parent=None):
        super().__init__(parent)
        self.figures = json.loads(json.dumps(figures))
        self.cfg = json.loads(json.dumps(cfg))
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        """Render theo LÔ: nạp gói một lần dùng cho ~50 hình, nhanh hơn nhiều.
        Lô nào hỏng thì tự chia đôi để cô lập đúng hình lỗi."""
        todo = [f for f in self.figures
                if not os.path.exists(os.path.join(THUMB_DIR,
                                                   f["id"] + ".png"))]
        sanco = len(self.figures) - len(todo)
        if not todo:
            self.done.emit(sanco, 0)
            return

        def save(fig, png):
            shutil.copyfile(png, os.path.join(THUMB_DIR, fig["id"] + ".png"))

        try:
            ok, bad = render_figures_batched(
                todo, self.cfg, save,
                stop_check=lambda: self._stop,
                progress=lambda i, n, nm: self.progress.emit(i, n, nm),
                batch_size=int(self.cfg.get("batch_size", 50)))
        except Exception:
            ok, bad = 0, [f.get("id", "") for f in todo]
        self.done.emit(ok + sanco, len(bad))


# ----------------------------------------------------------------------------
# Gọi API AI: hỗ trợ Anthropic (Claude) và Google Gemini — chọn trong Cài đặt
# ----------------------------------------------------------------------------
def ai_call(cfg: dict, system: str, user: str, max_tokens=2000, stop_check=None) -> tuple:
    """Gọi AI qua đúng hệ thống API của tab MathConvert Pro (dùng chung nhà
    cung cấp + kho key, tự xoay vòng key khi chạm giới hạn).
    Trả về (text, error)."""
    mc_cfg = cfg if isinstance(cfg, dict) and "providers" in cfg else load_cfg()
    if not provider_keys(mc_cfg):
        pid, _ = active_provider(mc_cfg)
        return "", ("Chưa có API key. Sang tab 'MathConvert Pro' → nút "
                    "'⚙ Cài đặt & API' để nhập key (dùng chung cho cả hai tab). "
                    f"Nhà cung cấp đang chọn: {PROVIDERS[pid]['name']}.")
    mc_cfg = dict(mc_cfg)
    mc_cfg["max_output_tokens"] = max(1000, int(max_tokens))
    try:
        text = ai_generate(mc_cfg, system, [{"kind": "text", "text": user}], stop_check=stop_check)
        return text.strip(), ""
    except Exception as e:
        return "", str(e)


def ai_json(cfg, system, user, max_tokens=3000):
    """Gọi AI, ép trả JSON, parse an toàn."""
    text, err = ai_call(cfg, system + "\nCHỈ trả về JSON hợp lệ, không giải thích, "
                        "không markdown.", user, max_tokens)
    if err:
        return None, err
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(text), ""
    except Exception:
        m = re.search(r"[\[{].*[\]}]", text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0)), ""
            except Exception:
                pass
        return None, "AI trả về không phải JSON hợp lệ."


# ----------------------------------------------------------------------------
# Tô màu cú pháp TikZ đơn giản
# ----------------------------------------------------------------------------
class TikzHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.rules = []

        def fmt(color, bold=False, italic=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Bold)
            if italic:
                f.setFontItalic(True)
            return f

        self.rules.append((QRegularExpression(r"\\[a-zA-Z@]+"), fmt("#244BB5", True)))
        self.rules.append((QRegularExpression(r"\\(begin|end)\{[^}]*\}"), fmt("#7943A8", True)))
        self.rules.append((QRegularExpression(r"[{}\[\]]"), fmt("#8C6515")))
        self.rules.append((QRegularExpression(r"(?<![\\a-zA-Z])-?\d+(\.\d+)?"), fmt("#B24A26")))
        self.rules.append((QRegularExpression(r"%[^\n]*"), fmt("#69766f", italic=True)))

    def highlightBlock(self, text):
        for rx, f in self.rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), f)


# ----------------------------------------------------------------------------
# Khung xem trước ảnh (tự co giãn theo chiều rộng)
# ----------------------------------------------------------------------------
class PreviewPane(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.label = QLabel("Chưa có hình xem trước.\nChọn 1 hình rồi bấm F5.")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet("background:#ffffff; color:#666;")
        self.setWidget(self.label)
        self._pix = None

    def set_image(self, path):
        pix = QPixmap(path)
        if pix.isNull():
            self.set_message("Không đọc được ảnh xem trước.")
            return
        self._pix = pix
        self._rescale()

    def set_message(self, msg):
        self._pix = None
        self.label.setPixmap(QPixmap())
        self.label.setText(msg)

    def _rescale(self):
        if not self._pix:
            return
        w = max(50, self.viewport().width() - 8)
        scaled = self._pix.scaledToWidth(min(w, self._pix.width()),
                                         Qt.SmoothTransformation)
        self.label.setPixmap(scaled)
        self.label.setText("")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()


# ----------------------------------------------------------------------------
# Hộp thoại: Cài đặt & API
# ----------------------------------------------------------------------------
class TikzSettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cài đặt & API")
        self.cfg = cfg
        self.resize(680, 720)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget()
        lay = QFormLayout(host)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

        self.ed_latex = QLineEdit(cfg.get("latex_cmd", "pdflatex"))
        lay.addRow("Lệnh/đường dẫn pdflatex:", self.ed_latex)

        self.sp_dpi = QSpinBox(); self.sp_dpi.setRange(50, 600)
        self.sp_dpi.setValue(int(cfg.get("dpi", 200)))
        lay.addRow("DPI xem trước:", self.sp_dpi)

        self.sp_tdpi = QSpinBox(); self.sp_tdpi.setRange(40, 300)
        self.sp_tdpi.setValue(int(cfg.get("thumb_dpi", 110)))
        lay.addRow("DPI thumbnail:", self.sp_tdpi)

        self.ed_libs = QLineEdit(cfg.get("extra_libraries", ""))
        lay.addRow("\\usetikzlibrary:", self.ed_libs)

        self.lbl_hint = QLabel(
            "🔗 <b>API dùng chung với tab MathConvert Pro.</b><br>"
            "Các tính năng AI ở đây (tìm theo ngữ nghĩa, tạo hình từ đề bài, "
            "gợi ý tên khi quét folder) dùng đúng nhà cung cấp và kho key đã "
            "khai trong <i>MathConvert Pro → ⚙ Cài đặt &amp; API</i>, nên chỉ cần nhập "
            "key một lần.")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setStyleSheet(
            "color:#9aa4b2; background:#1b1f28; border:1px solid #2b3140;"
            "border-radius:8px; padding:8px;")
        lay.addRow("AI:", self.lbl_hint)

        self.ed_prefix = QLineEdit(cfg.get("name_prefix", "T9-TSLG"))
        lay.addRow("Tiền tố tên thống nhất:", self.ed_prefix)
        self.ed_tools = QLineEdit(cfg.get("tool_dirs", ""))
        self.ed_tools.setPlaceholderText("Thư mục Poppler/Ghostscript; ngăn cách nhiều thư mục bằng dấu ;")
        lay.addRow("Thư mục công cụ PDF → ảnh:", self.ed_tools)

        lay.addRow(QLabel("<b>Preamble đầy đủ khi biên dịch</b> "
                          "(giống file main — mọi \\usepackage và "
                          "\\usetikzlibrary nằm đúng thứ tự ở đây):"))
        self.ed_full = QPlainTextEdit(cfg.get("full_preamble", ""))
        self.ed_full.setPlaceholderText(
            "Để trống = dùng preamble tối giản có sẵn của app.")
        self.ed_full.setMinimumHeight(150)
        lay.addRow(self.ed_full)
        rowp = QHBoxLayout()
        b_restore = QPushButton("↺ Khôi phục preamble chuẩn")
        b_restore.setToolTip("Nạp lại preamble mặc định (fouriernc, vietnam, "
                             "pgfplots + fillbetween, tkz-euclide, macro phím "
                             "Casio...).")
        b_restore.clicked.connect(
            lambda: self.ed_full.setPlainText(DEFAULT_FULL_PREAMBLE))
        b_empty = QPushButton("Dùng preamble tối giản")
        b_empty.setProperty("secondary", True)
        b_empty.clicked.connect(lambda: self.ed_full.setPlainText(""))
        rowp.addWidget(b_restore)
        rowp.addWidget(b_empty)
        rowp.addStretch(1)
        lay.addRow(rowp)
        note = QLabel(
            "Nếu ô trên có nội dung thì app dùng NGUYÊN preamble đó, bỏ qua ô "
            "\\usetikzlibrary ở trên — nhờ vậy các thư viện cần nạp sau gói "
            "(ví dụ <i>pgfplots.fillbetween</i> cần <i>pgfplots</i> trước) "
            "không còn báo lỗi.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#9aa4b2;")
        lay.addRow(note)

        lay.addRow(QLabel("Macro riêng thêm vào (tùy chọn):"))
        self.ed_pre = QPlainTextEdit(cfg.get("user_preamble", ""))
        self.ed_pre.setPlaceholderText("\\def\\mymacro{...}")
        self.ed_pre.setMinimumHeight(70)
        lay.addRow(self.ed_pre)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bar = QWidget()
        bar.setStyleSheet("background:#254CB0; border-top:1px solid #6B8BDE;")
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(18, 10, 18, 10)
        bh.addStretch(1)
        bh.addWidget(bb)
        outer.addWidget(bar)
        polish(self)

    def apply(self):
        self.cfg["latex_cmd"] = self.ed_latex.text().strip() or "pdflatex"
        self.cfg["dpi"] = self.sp_dpi.value()
        self.cfg["thumb_dpi"] = self.sp_tdpi.value()
        self.cfg["extra_libraries"] = self.ed_libs.text().strip()
        self.cfg["name_prefix"] = self.ed_prefix.text().strip() or "T9-TSLG"
        self.cfg["user_preamble"] = self.ed_pre.toPlainText()
        self.cfg["full_preamble"] = self.ed_full.toPlainText()
        self.cfg["tool_dirs"] = self.ed_tools.text().strip()
        configure_tool_dirs(self.cfg)
        save_json(TZ_CFG_FILE, self.cfg)


# ----------------------------------------------------------------------------
# Hộp thoại: Thêm hình mới / sửa thông tin
# ----------------------------------------------------------------------------
class FigureInfoDialog(QDialog):
    def __init__(self, parent=None, fig=None, title="Thêm hình mới"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(460, 220)
        fig = fig or {}
        lay = QFormLayout(self)
        self.ed_name = QLineEdit(fig.get("name", ""))
        lay.addRow("Tên hình:", self.ed_name)
        self.cb_lop = QComboBox(); self.cb_lop.addItems(LOP_LIST)
        if fig.get("lop") in LOP_LIST:
            self.cb_lop.setCurrentText(fig["lop"])
        lay.addRow("Lớp:", self.cb_lop)
        self.cb_loai = QComboBox(); self.cb_loai.addItems(LOAI_LIST)
        if fig.get("loai") in LOAI_LIST:
            self.cb_loai.setCurrentText(fig["loai"])
        lay.addRow("Loại:", self.cb_loai)
        self.cb_dang = QComboBox(); self.cb_dang.addItems(DANG_LIST)
        if fig.get("dang") in DANG_LIST:
            self.cb_dang.setCurrentText(fig["dang"])
        lay.addRow("Dạng bài:", self.cb_dang)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        polish(self)

    def values(self):
        return {"name": self.ed_name.text().strip() or "Hình mới",
                "lop": self.cb_lop.currentText(),
                "loai": self.cb_loai.currentText(),
                "dang": self.cb_dang.currentText()}


# ----------------------------------------------------------------------------
# Hộp thoại: Tạo hình từ đề bài (AI)
# ----------------------------------------------------------------------------
class ProblemDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.result_code = ""
        self.setWindowTitle("Tạo hình từ đề bài (AI)")
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Dán đề bài toán, AI sẽ sinh code TikZ minh họa:"))
        self.ed = QPlainTextEdit()
        self.ed.setPlaceholderText("Ví dụ: Một cái thang dài 5 m dựa vào tường, "
                                   "chân thang cách tường 3 m...")
        lay.addWidget(self.ed, 1)
        row = QHBoxLayout()
        self.btn_gen = QPushButton("🤖 Sinh code TikZ")
        self.btn_gen.clicked.connect(self.generate)
        row.addWidget(self.btn_gen)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        row.addWidget(bb)
        lay.addLayout(row)
        self.out = QPlainTextEdit()
        self.out.setPlaceholderText("Code TikZ sẽ hiện ở đây...")
        lay.addWidget(self.out, 2)
        TikzHighlighter(self.out.document())
        polish(self)

    def generate(self):
        prob = self.ed.toPlainText().strip()
        if not prob:
            QMessageBox.information(self, "Thiếu đề bài", "Hãy dán đề bài trước.")
            return
        self.btn_gen.setEnabled(False)
        self.btn_gen.setText("Đang sinh code...")
        QApplication.processEvents()
        sys_p = ("Bạn là chuyên gia TikZ vẽ hình minh họa toán phổ thông Việt Nam. "
                 "Sinh MỘT khối \\begin{tikzpicture}...\\end{tikzpicture} hoàn chỉnh, "
                 "biên dịch được với pdflatex + gói tikz chuẩn, đẹp, có nhãn tiếng Việt. "
                 "Chỉ trả về code, không giải thích, không markdown.")
        text, err = ai_call(self.cfg, sys_p, prob, max_tokens=3000)
        self.btn_gen.setEnabled(True)
        self.btn_gen.setText("🤖 Sinh code TikZ")
        if err:
            QMessageBox.warning(self, "Lỗi AI", err)
            return
        text = re.sub(r"^```(?:latex|tex)?|```$", "", text.strip(),
                      flags=re.MULTILINE).strip()
        self.out.setPlainText(text)

    def accept(self):
        self.result_code = self.out.toPlainText().strip()
        super().accept()


# ----------------------------------------------------------------------------
# Hộp thoại: Quét hình TikZ trong folder chứa file .tex
# ----------------------------------------------------------------------------
class ScanDialog(QDialog):
    COL_NAME, COL_SAVE, COL_DANG, COL_LOAI, COL_LOP, COL_TT, COL_FILE = range(7)

    def __init__(self, cfg, library, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.library = library
        self.lib_hashes = {code_hash(f.get("code", "")) for f in library}
        self.items = []          # danh sách dict hình quét được
        self.saved_count = 0
        self.render_worker = None
        self._old_workers = []      # giữ tham chiếu luồng render đang chạy dở
        self.setWindowTitle("Quét hình TikZ trong folder chứa file .tex")
        self.resize(1250, 720)
        self._build_ui()
        polish(self)

    # ---------------- UI ----------------
    def _build_ui(self):
        root = QVBoxLayout(self)

        # Hàng chọn folder
        row = QHBoxLayout()
        self.btn_folder = QPushButton("📁 Chọn folder...")
        self.btn_folder.clicked.connect(self.choose_folder)
        row.addWidget(self.btn_folder)
        self.lbl_folder = QLabel("(chưa chọn)")
        self.lbl_folder.setStyleSheet("color:#9db;")
        row.addWidget(self.lbl_folder, 1)
        root.addLayout(row)

        # Báo cáo
        self.lbl_report = QLabel("📋 BÁO CÁO: chưa quét. Chọn folder chứa các file .tex.")
        self.lbl_report.setWordWrap(True)
        self.lbl_report.setStyleSheet("color:#6cb1ff; font-weight:bold;")
        root.addWidget(self.lbl_report)

        # Hàng lọc
        frow = QHBoxLayout()
        frow.addWidget(QLabel("Lọc theo loại:"))
        self.cb_filter = QComboBox()
        self.cb_filter.addItems(["Tất cả"] + LOAI_LIST)
        self.cb_filter.currentIndexChanged.connect(self.refresh_table)
        frow.addWidget(self.cb_filter)
        self.chk_new = QCheckBox("Chỉ hiện hình MỚI")
        self.chk_new.setChecked(True)
        self.chk_new.stateChanged.connect(self.refresh_table)
        frow.addWidget(self.chk_new)
        b1 = QPushButton("☑ Chọn tất cả (đang hiện)")
        b1.clicked.connect(lambda: self.set_all_checked(True))
        frow.addWidget(b1)
        b2 = QPushButton("☐ Bỏ chọn tất cả (đang hiện)")
        b2.clicked.connect(lambda: self.set_all_checked(False))
        frow.addWidget(b2)
        frow.addStretch(1)
        root.addLayout(frow)

        # ----- đặt tên theo mã bài học: K<lớp>_<bài>_<nội dung> -----
        nrow = QHBoxLayout()
        nrow.addWidget(QLabel("Đặt tên theo bài:"))
        self.cb_klop = QComboBox()
        for l in (7, 8, 9):
            self.cb_klop.addItem(f"Lớp {l}", l)
        self.cb_klop.setCurrentIndex(2)
        self.cb_klop.currentIndexChanged.connect(self._reload_lessons)
        nrow.addWidget(self.cb_klop)
        self.cb_bai = QComboBox()
        self.cb_bai.setMinimumWidth(330)
        nrow.addWidget(self.cb_bai, 1)
        self.b_apply_code = QPushButton("🏷  Đặt mã cho các dòng đã tick")
        self.b_apply_code.setToolTip(
            "Đổi tên các hình đã tick thành dạng K<lớp>_<mã bài>_<nội dung>, "
            "ví dụ K9_TSLG_CayCau01.")
        self.b_apply_code.clicked.connect(self.apply_lesson_code)
        nrow.addWidget(self.b_apply_code)
        root.addLayout(nrow)
        self._reload_lessons()

        # Bảng + xem trước
        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Tên gợi ý (double-click để sửa)", "Lưu?", "Dạng bài", "Loại",
             "Lớp", "Trạng thái", "File nguồn"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 7):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self.on_row_selected)
        self.table.itemChanged.connect(self.on_item_changed)
        split.addWidget(self.table)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(4, 0, 0, 0)
        self.lbl_prev_title = QLabel("🖼 Xem hình (click 1 dòng trong bảng)")
        self.lbl_prev_title.setStyleSheet("font-weight:bold;")
        rlay.addWidget(self.lbl_prev_title)
        self.lbl_prev_info = QLabel("")
        self.lbl_prev_info.setStyleSheet("color:#6cb1ff;")
        self.lbl_prev_info.setWordWrap(True)
        rlay.addWidget(self.lbl_prev_info)
        self.preview = PreviewPane()
        rlay.addWidget(self.preview, 1)
        split.addWidget(right)
        split.setSizes([820, 430])
        root.addWidget(split, 1)

        # Hàng dưới
        brow = QHBoxLayout()
        brow.addWidget(QLabel("Lưu vào:"))
        self.cb_dest = QComboBox()
        self.cb_dest.addItem("Ngân hàng riêng (user_library.json)")
        brow.addWidget(self.cb_dest)
        self.chk_unify = QCheckBox("Tên thống nhất (%s-0001 · tên)"
                                   % self.cfg.get("name_prefix", "T9-TSLG"))
        self.chk_unify.setChecked(True)
        brow.addWidget(self.chk_unify)
        brow.addStretch(1)
        root.addLayout(brow)

        arow = QHBoxLayout()
        self.btn_ai = QPushButton("🤖 AI gợi ý tên/lớp/loại/dạng (hình đã tick)")
        self.btn_ai.clicked.connect(self.ai_suggest)
        arow.addWidget(self.btn_ai)
        self.btn_save = QPushButton("💾 Lưu các hình đã tick ☑")
        self.btn_save.clicked.connect(self.save_ticked)
        arow.addWidget(self.btn_save)
        arow.addStretch(1)
        btn_close = QPushButton("Đóng")
        btn_close.clicked.connect(self.accept)
        arow.addWidget(btn_close)
        root.addLayout(arow)

    # ---------------- Quét ----------------
    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Chọn folder chứa file .tex")
        if not folder:
            return
        self.lbl_folder.setText(folder)
        self.scan(folder)

    def scan(self, folder):
        tex_files = []
        for root, _dirs, files in os.walk(folder):
            for fn in files:
                if fn.lower().endswith(".tex"):
                    tex_files.append(os.path.join(root, fn))
        self.items.clear()
        seen_hashes = set()
        files_with_fig = 0
        n_dup = 0
        prog = QProgressDialog("Đang quét file .tex...", "Dừng", 0, len(tex_files), self)
        prog.setWindowModality(Qt.WindowModal)
        for k, path in enumerate(tex_files):
            prog.setValue(k)
            prog.setLabelText(os.path.basename(path))
            QApplication.processEvents()
            if prog.wasCanceled():
                break
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except Exception:
                continue
            blocks = extract_tikz_blocks(text)
            if not blocks:
                continue
            files_with_fig += 1
            deps = extract_tex_deps(text)      # màu / thư viện / style dùng chung
            for idx, (s, e, code) in enumerate(blocks, 1):
                h = code_hash(code)
                dup = (h in self.lib_hashes) or (h in seen_hashes)
                seen_hashes.add(h)
                if dup:
                    n_dup += 1
                ctx = text[max(0, s - 800):s]
                self.items.append({
                    "name": guess_name(ctx, idx),
                    "save": not dup,
                    "dang": classify_dang(code, ctx),
                    "loai": classify_loai(code, ctx),
                    "lop": guess_lop(ctx, os.path.basename(path)),
                    "status": "Trùng" if dup else "Mới",
                    "file": os.path.basename(path),
                    "path": path,
                    "code": code,
                    "hash": h,
                    "context": ctx,
                    "deps": deps,
                })
        prog.setValue(len(tex_files))
        total = len(self.items)
        n_new = total - n_dup
        cnt = {l: 0 for l in LOAI_LIST}
        for it in self.items:
            cnt[it["loai"]] = cnt.get(it["loai"], 0) + 1
        self.lbl_report.setText(
            f"📋 BÁO CÁO: Quét {files_with_fig} file .tex có hình • Tìm thấy {total} "
            f"hình TikZ: {n_new} MỚI (Thực tế: {cnt.get('Thực tế',0)}, "
            f"Đại số: {cnt.get('Đại số',0)}, Hình học: {cnt.get('Hình học',0)}, "
            f"Khác: {cnt.get('Khác',0)}), {n_dup} trùng (tự bỏ qua khi lưu)  →  "
            f"Tick cột 'Lưu?', sửa (double-click), AI gợi ý, lọc theo loại, "
            f"rồi bấm 'Lưu các hình đã tick ☑'.")
        self.refresh_table()

    # ---------------- Đặt tên theo bài học ----------------
    def _reload_lessons(self):
        lop = self.cb_klop.currentData() or 9
        self.cb_bai.clear()
        for ma, ten in lessons_of(lop):
            self.cb_bai.addItem(f"{ma} — {ten}", ma)

    def apply_lesson_code(self):
        """Đổi tên các hình đã tick sang mã chuẩn K<lớp>_<bài>_<nội dung>."""
        lop = self.cb_klop.currentData() or 9
        ma = self.cb_bai.currentData() or "KHAC"
        ticked = [it for it in self.visible_items() if it["save"]]
        if not ticked:
            QMessageBox.information(
                self, "Chưa tick hình nào",
                "Hãy tick cột 'Lưu?' ở những hình muốn đặt mã.")
            return
        tenbai = lesson_name(f"K{lop}_{ma}")
        for i, it in enumerate(ticked, 1):
            it["name"] = make_figure_code(lop, ma, it["name"], stt=i)
            it["lop"] = f"Lớp {lop}"
            it["tenbai"] = tenbai
        self.refresh_table()
        QMessageBox.information(
            self, "Đã đặt mã",
            f"Đã đổi tên {len(ticked)} hình theo mã K{lop}_{ma}_...\n"
            f"Bài học: {tenbai}")

    # ---------------- Bảng ----------------
    def visible_items(self):
        loai = self.cb_filter.currentText()
        only_new = self.chk_new.isChecked()
        out = []
        for it in self.items:
            if only_new and it["status"] != "Mới":
                continue
            if loai != "Tất cả" and it["loai"] != loai:
                continue
            out.append(it)
        return out

    def refresh_table(self):
        self.table.blockSignals(True)
        vis = self.visible_items()
        self.table.setRowCount(len(vis))
        for r, it in enumerate(vis):
            item_name = QTableWidgetItem(it["name"])
            item_name.setData(Qt.UserRole, it)
            self.table.setItem(r, self.COL_NAME, item_name)

            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if it["save"] else Qt.Unchecked)
            self.table.setItem(r, self.COL_SAVE, chk)

            for col, key in ((self.COL_DANG, "dang"), (self.COL_LOAI, "loai"),
                             (self.COL_LOP, "lop")):
                self.table.setItem(r, col, QTableWidgetItem(it[key]))

            st = QTableWidgetItem(it["status"])
            st.setFlags(st.flags() & ~Qt.ItemIsEditable)
            if it["status"] == "Trùng":
                st.setForeground(QColor("#ff8a80"))
            self.table.setItem(r, self.COL_TT, st)

            fi = QTableWidgetItem(it["file"])
            fi.setFlags(fi.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, self.COL_FILE, fi)
        self.table.blockSignals(False)

    def on_item_changed(self, item):
        it = self.table.item(item.row(), self.COL_NAME)
        if not it:
            return
        data = it.data(Qt.UserRole)
        if data is None:
            return
        col = item.column()
        if col == self.COL_SAVE:
            data["save"] = (item.checkState() == Qt.Checked)
        elif col == self.COL_NAME:
            data["name"] = item.text().strip()
        elif col == self.COL_DANG:
            data["dang"] = item.text().strip() or "Khác"
        elif col == self.COL_LOAI:
            v = item.text().strip()
            data["loai"] = v if v in LOAI_LIST else "Khác"
        elif col == self.COL_LOP:
            data["lop"] = item.text().strip() or "Khác"

    def set_all_checked(self, checked):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            data = self.table.item(r, self.COL_NAME).data(Qt.UserRole)
            data["save"] = checked
            self.table.item(r, self.COL_SAVE).setCheckState(
                Qt.Checked if checked else Qt.Unchecked)
        self.table.blockSignals(False)

    # ---------------- Xem trước ----------------
    def on_row_selected(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        data = self.table.item(rows[0].row(), self.COL_NAME).data(Qt.UserRole)
        if not data:
            return
        self.lbl_prev_info.setText(
            f"{data['name']}\nDạng: {data['dang']} • Loại: {data['loai']} • "
            f"{data['lop']} • {data['file']}")
        self.preview.set_message("⏳ Đang render...")
        old = self.render_worker
        if old is not None and old.isRunning():
            try:
                old.done.disconnect()
            except (TypeError, RuntimeError):
                pass
            self._old_workers.append(old)
            old.finished.connect(
                lambda o=old: (self._old_workers.remove(o)
                               if o in self._old_workers else None))
        render_cfg = dict(self.cfg, _deps=data.get("deps", ""))
        self.render_worker = RenderWorker(data["code"], render_cfg,
                                          self.cfg.get("thumb_dpi", 110) + 30)
        self.render_worker.done.connect(self._on_rendered)
        self.render_worker.start()

    def _on_rendered(self, png, err):
        if err:
            self.preview.set_message("⚠ " + err)
        else:
            self.preview.set_image(png)
        cleanup_render_output(png)

    # ---------------- AI gợi ý ----------------
    def ai_suggest(self):
        ticked = [it for it in self.visible_items() if it["save"]]
        if not ticked:
            QMessageBox.information(self, "Chưa tick hình",
                                    "Hãy tick cột 'Lưu?' cho các hình cần gợi ý.")
            return
        batch = ticked[:25]
        payload = []
        for i, it in enumerate(batch):
            payload.append({"i": i,
                            "context": strip_tex(it["context"])[-300:],
                            "code_head": it["code"][:600]})
        sys_p = ("Bạn phân loại hình TikZ trong đề toán phổ thông VN. Với mỗi hình, "
                 "đề xuất: name (tên ngắn gọn mô tả hình, tiếng Việt), "
                 f"lop (một trong {LOP_LIST}), loai (một trong {LOAI_LIST}), "
                 f"dang (một trong {DANG_LIST}). "
                 'Trả về JSON: [{"i":0,"name":"...","lop":"...","loai":"...","dang":"..."}]')
        self.btn_ai.setEnabled(False)
        self.btn_ai.setText("Đang hỏi AI...")
        QApplication.processEvents()
        data, err = ai_json(self.cfg, sys_p, json.dumps(payload, ensure_ascii=False),
                            max_tokens=4000)
        self.btn_ai.setEnabled(True)
        self.btn_ai.setText("🤖 AI gợi ý tên/lớp/loại/dạng (hình đã tick)")
        if err:
            QMessageBox.warning(self, "Lỗi AI", err)
            return
        if not isinstance(data, list):
            QMessageBox.warning(self, "Lỗi AI", "Kết quả AI không đúng định dạng.")
            return
        for row in data:
            try:
                idx = row["i"]
                if type(idx) is not int or not 0 <= idx < len(batch):
                    continue
                it = batch[idx]
            except Exception:
                continue
            if row.get("name"):
                it["name"] = str(row["name"])[:80]
            if row.get("lop") in LOP_LIST:
                it["lop"] = row["lop"]
            if row.get("loai") in LOAI_LIST:
                it["loai"] = row["loai"]
            if row.get("dang") in DANG_LIST:
                it["dang"] = row["dang"]
        self.refresh_table()
        if len(ticked) > len(batch):
            QMessageBox.information(self, "AI gợi ý",
                f"Đã gợi ý cho {len(batch)} hình đầu tiên (mỗi lượt tối đa 25). "
                f"Bấm lại để tiếp tục với các hình còn lại sau khi bỏ tick các hình đã xong.")

    # ---------------- Lưu ----------------
    def save_ticked(self):
        ticked = [it for it in self.items if it["save"] and it["status"] == "Mới"]
        if not ticked:
            QMessageBox.information(self, "Không có gì để lưu",
                                    "Không có hình MỚI nào được tick.")
            return
        prefix = self.cfg.get("name_prefix", "T9-TSLG")
        start = len(self.library) + 1
        added = 0
        for it in ticked:
            if it["hash"] in self.lib_hashes:
                continue
            name = it["name"]
            if self.chk_unify.isChecked():
                name = f"{prefix}-{start + added:04d} · {name}"
            self.library.append({
                "id": new_id(),
                "name": name,
                "lop": it["lop"],
                "loai": it["loai"],
                "dang": it["dang"],
                "code": it["code"],
                "source": it["file"],
                "deps": it.get("deps", ""),
                "tenbai": it.get("tenbai", ""),
                "created": time.strftime("%Y-%m-%d %H:%M"),
            })
            self.lib_hashes.add(it["hash"])
            it["status"] = "Đã lưu"
            it["save"] = False
            added += 1
        save_library(self.library)
        self.saved_count += added
        self.refresh_table()
        QMessageBox.information(self, "Đã lưu",
                                f"Đã lưu {added} hình vào ngân hàng riêng.")


# ----------------------------------------------------------------------------
# Thêm nhiều hình: chọn nhiều file .tex, mỗi khối tikzpicture thành một hình
# ----------------------------------------------------------------------------
USABLE_IMPORT = ("Mới", "Thay bản cũ")


def figure_hashes(figures):
    """Mã băm để nhận ra hình đã có: cả mã đầy đủ lẫn từng khối tikzpicture bên trong
    (hình trong kho Drive có thêm \\definecolor... ở đầu nên mã đầy đủ khác file gốc)."""
    out = set()
    for fig in figures:
        code = fig.get("code", "") or ""
        out.add(code_hash(code))
        out.update(code_hash(block) for _s, _e, block in extract_tikz_blocks(code))
    return out


def name_key(name):
    return re.sub(r"\s+", " ", search_text(name or "")).strip()


def read_tex_figures(paths, known_hashes=(), existing=None):
    """Đọc các file .tex, trả về danh sách hình (mỗi khối tikzpicture một hình).

    Tên hình lấy theo tên file; file có nhiều khối thì thêm số thứ tự.
    Hình trùng mã với kho (``known_hashes``) hoặc trùng nhau được đánh dấu "Trùng".
    Hình mới cùng tên với một hình đã có (``existing``: name_key → hình) được đánh dấu
    "Thay bản cũ" để cập nhật hình đó thay vì tạo thêm bản sao."""
    seen = set(known_hashes)
    existing = existing or {}
    claimed = set()
    items = []
    for path in paths:
        stem = Path(path).stem
        base = {"path": str(path), "file": Path(path).name, "code": "", "deps": "", "hash": "",
                "name": stem, "loai": "Khác", "save": False}
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            items.append(dict(base, status="Lỗi đọc file", note=str(exc)))
            continue
        blocks = extract_tikz_blocks(text)
        if not blocks:
            items.append(dict(base, status="Không có hình", note="Không thấy khối tikzpicture."))
            continue
        deps = extract_tex_deps(text)
        for index, (_start, _end, code) in enumerate(blocks, 1):
            digest = code_hash(code)
            duplicate = digest in seen
            seen.add(digest)
            name = stem if len(blocks) == 1 else f"{stem} ({index})"
            old = None if duplicate else existing.get(name_key(name))
            if old is not None and old.get("id") in claimed:
                old = None   # hai file cùng tên trong một lượt: chỉ file đầu thay bản cũ
            if old is not None:
                claimed.add(old.get("id"))
            status = "Trùng" if duplicate else ("Thay bản cũ" if old is not None else "Mới")
            items.append(dict(base, code=code, deps=deps, hash=digest, name=name, replace=old,
                              loai=classify_loai(code, stem.replace("_", " ")),
                              status=status, save=not duplicate, note=""))
    return items


class BulkTexImportDialog(QDialog):
    """Xem lại các hình đọc từ nhiều file .tex trước khi thêm vào kho."""
    COL_SAVE, COL_NAME, COL_LOAI, COL_FILE, COL_STATUS = range(5)
    AUTO_LOAI = "Tự nhận dạng"
    NO_LOP = "Chưa gắn khối"

    def __init__(self, items, known_hashes, can_push, parent=None, existing=None):
        super().__init__(parent)
        self.items = items
        self.known_hashes = set(known_hashes)
        self.existing = existing or {}
        self.setWindowTitle("Thêm nhiều hình từ file .tex")
        self.resize(1000, 640)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        self.lb_summary = QLabel()
        self.lb_summary.setWordWrap(True)
        root.addWidget(self.lb_summary)

        common = QGridLayout()
        common.setHorizontalSpacing(14)
        self.cb_loai = QComboBox(); self.cb_loai.addItems([self.AUTO_LOAI] + LOAI_LIST)
        self.cb_lop = QComboBox(); self.cb_lop.addItems([self.NO_LOP] + LOP_LIST)
        self.ed_nhom = QLineEdit(); self.ed_nhom.setPlaceholderText("Ví dụ: Đồ vật trong nhà (có thể để trống)")
        self.ed_chu_de = QLineEdit(); self.ed_chu_de.setPlaceholderText("Có thể để trống")
        for col, (label, widget) in enumerate((("Loại hình (cho tất cả)", self.cb_loai), ("Khối lớp", self.cb_lop),
                                               ("Nhóm", self.ed_nhom), ("Chủ đề", self.ed_chu_de))):
            common.addWidget(QLabel(label), 0, col)
            common.addWidget(widget, 1, col)
            common.setColumnStretch(col, 1)
        root.addLayout(common)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Thêm", "Tên hình (bấm đúp để sửa)", "Loại", "File nguồn", "Trạng thái"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(self.COL_NAME, QHeaderView.Stretch)
        for col in (self.COL_SAVE, self.COL_LOAI, self.COL_FILE, self.COL_STATUS):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._item_changed)
        root.addWidget(self.table, 1)

        tools = QHBoxLayout()
        tools.addWidget(ui_layout.button("Chọn thêm file…", self.add_files, "plus"))
        tools.addWidget(ui_layout.button("Chọn tất cả hình mới", lambda: self._check_all(True), "select"))
        tools.addWidget(ui_layout.button("Bỏ chọn tất cả", lambda: self._check_all(False), "clear"))
        tools.addStretch(1)
        root.addLayout(tools)

        bottom = QHBoxLayout()
        self.chk_push = DesignOption("Ghi luôn vào kho Drive (kho-tikz) sau khi tạo ảnh")
        self.chk_push.setChecked(can_push)
        self.chk_push.setEnabled(can_push)
        self.chk_push.setToolTip("Bỏ chọn thì hình chỉ lưu trên máy; sau này bấm 'Đồng bộ vào kho' để đưa lên." if can_push
                                 else "Chưa tìm thấy thư mục kho Drive; hình sẽ lưu trên máy.")
        bottom.addWidget(self.chk_push)
        bottom.addStretch(1)
        bottom.addWidget(ui_layout.button("Hủy", self.reject))
        self.b_ok = ui_layout.button("Thêm vào kho", self.accept, "check", True)
        bottom.addWidget(self.b_ok)
        root.addLayout(bottom)
        self.refresh()
        polish(self)

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Chọn các file .tex", "", "LaTeX (*.tex)")
        if not paths:
            return
        hashes = self.known_hashes | {it["hash"] for it in self.items if it["hash"]}
        claimed = {it["replace"].get("id") for it in self.items if it.get("replace")}
        existing = {k: f for k, f in self.existing.items() if f.get("id") not in claimed}
        self.items.extend(read_tex_figures(paths, hashes, existing))
        self.refresh()

    def _check_all(self, checked):
        for it in self.items:
            it["save"] = checked and it["status"] in USABLE_IMPORT
        self.refresh()

    def refresh(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.items))
        for row, it in enumerate(self.items):
            usable = it["status"] in USABLE_IMPORT
            check = QTableWidgetItem()
            check.setFlags((Qt.ItemIsUserCheckable | Qt.ItemIsEnabled) if usable else Qt.NoItemFlags)
            check.setCheckState(Qt.Checked if it["save"] else Qt.Unchecked)
            self.table.setItem(row, self.COL_SAVE, check)
            name = QTableWidgetItem(it["name"])
            if not usable:
                name.setFlags(name.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, self.COL_NAME, name)
            for col, text in ((self.COL_LOAI, it["loai"] if usable else ""), (self.COL_FILE, it["file"]),
                              (self.COL_STATUS, it["status"])):
                cell = QTableWidgetItem(text)
                cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
                if col == self.COL_STATUS and not usable:
                    cell.setForeground(QColor("#c62828"))
                    cell.setToolTip(it.get("note", "") or "Mã hình này đã có trong kho.")
                elif col == self.COL_STATUS and it.get("replace"):
                    cell.setForeground(QColor("#b26a00"))
                    cell.setToolTip("Kho đã có hình cùng tên; hình này sẽ thay bản cũ, không tạo thêm bản sao.")
                self.table.setItem(row, col, cell)
        self.table.blockSignals(False)
        self._update_summary()

    def _item_changed(self, cell):
        it = self.items[cell.row()]
        if cell.column() == self.COL_SAVE:
            it["save"] = cell.checkState() == Qt.Checked
        elif cell.column() == self.COL_NAME:
            it["name"] = cell.text().strip() or Path(it["file"]).stem
            if it["status"] in USABLE_IMPORT:
                claimed = {o["replace"].get("id") for o in self.items if o is not it and o.get("replace")}
                old = self.existing.get(name_key(it["name"]))
                it["replace"] = old if old is not None and old.get("id") not in claimed else None
                it["status"] = "Thay bản cũ" if it["replace"] else "Mới"
                self.refresh()
                return
        self._update_summary()

    def _update_summary(self):
        files = len({it["path"] for it in self.items})
        new = sum(1 for it in self.items if it["status"] == "Mới")
        repl = sum(1 for it in self.items if it["status"] == "Thay bản cũ")
        dup = sum(1 for it in self.items if it["status"] == "Trùng")
        bad = sum(1 for it in self.items if it["status"] not in USABLE_IMPORT + ("Trùng",))
        chosen = sum(1 for it in self.items if it["save"])
        text = f"{files} file · {new} hình mới"
        if repl:
            text += f" · {repl} hình thay bản cũ cùng tên"
        if dup:
            text += f" · {dup} hình trùng với kho (bỏ qua)"
        if bad:
            text += f" · {bad} file không đọc được hình"
        self.lb_summary.setText(text + f". Đã chọn {chosen} hình.")
        self.b_ok.setEnabled(chosen > 0)
        self.b_ok.setText(f"Thêm {chosen} hình vào kho" if chosen else "Thêm vào kho")

    def figures(self):
        """Các hình đã chọn, ở dạng lưu trong thư viện."""
        loai = self.cb_loai.currentText()
        lop = self.cb_lop.currentText()
        nhom = self.ed_nhom.text().strip()
        chu_de = self.ed_chu_de.text().strip()
        stamp = time.strftime("%Y-%m-%d %H:%M")
        out = []
        for it in self.items:
            if not it["save"] or it["status"] not in USABLE_IMPORT:
                continue
            old = it.get("replace") or {}
            fig = {"id": new_id(), "name": it["name"],
                   "lop": "" if lop == self.NO_LOP else lop,
                   "loai": it["loai"] if loai == self.AUTO_LOAI else loai,
                   "dang": chu_de, "tenbai": chu_de, "chu_de": chu_de, "nhom": nhom,
                   "tu_khoa": "", "mo_ta": "", "code": it["code"], "deps": it["deps"],
                   "source": it["file"], "created": stamp}
            if old:
                # Thay bản cũ: giữ thông tin cũ, trừ ô chung người dùng đã chọn.
                for key in ("lop", "loai", "nhom", "chu_de", "tenbai", "dang", "tu_khoa", "mo_ta"):
                    if old.get(key):
                        fig[key] = old[key]
                if lop != self.NO_LOP: fig["lop"] = lop
                if loai != self.AUTO_LOAI: fig["loai"] = loai
                if nhom: fig["nhom"] = nhom
                if chu_de: fig["chu_de"] = fig["tenbai"] = fig["dang"] = chu_de
                if old.get("_external"):
                    fig["source_id"] = old["id"]
                    fig["source_capNhat"] = old.get("created", "")
                else:
                    fig["_replaces"] = old["id"]
                    for key in ("source_id", "source_capNhat"):
                        if old.get(key):
                            fig[key] = old[key]
            out.append(fig)
        return out


# ----------------------------------------------------------------------------
# Cửa sổ chính
# ----------------------------------------------------------------------------
SAMPLE_CODE = r"""\begin{tikzpicture}[scale=1, font=\footnotesize, line join=round, line cap=round]
    \def\hoa{(0,0)..controls+(135:4) and +(180:.2)..(-.25,3.2)..controls+(0:.2) and +(45:4)..cycle}
    \foreach \i in {0,72,...,360}{
        \fill[scale=1.1,pink!50!red,rotate=\i] \hoa;
        \fill[white!60!yellow,rotate=\i] \hoa;
        \fill[draw=white,ultra thick,cyan,rotate=\i] (90:.7)--(90:1.5)circle (2pt);
    }
    \filldraw[cyan] (0,0) circle (.7);
\end{tikzpicture}"""


class ExternalLibraryWorker(ManagedThread):
    loaded = Signal(list, list)
    failed = Signal(str)

    def __init__(self, folder, parent=None):
        super().__init__(parent)
        self.folder = folder
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            figures, warnings = read_external_folder(self.folder, extract_tex_deps,
                lambda: self._stop, THUMB_DIR)
            if not self._stop:
                self.loaded.emit(figures, warnings)
        except InterruptedError:
            pass
        except Exception as exc:
            if not self._stop:
                self.failed.emit(str(exc))


class TikzManagerPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = tz_load_config()
        self.library = load_library()
        self.render_worker = None
        self._old_workers = []      # giữ tham chiếu luồng render đang chạy dở
        self.thumb_worker = None
        self.auto_worker = None
        self.current_fig = None
        self.library_worker = None
        self._build_ui()
        # tự render những hình chưa có ảnh, chạy nền sau khi giao diện đã hiện
        self.ed_search.textChanged.connect(self._clear_semantic_results)
        self.chk_ai.toggled.connect(self._clear_semantic_results)
        QTimer.singleShot(1200, self.auto_render_missing)
        QTimer.singleShot(250, self.reload_external)
        self.refresh_list()

    def choose_external_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục kho-tikz có index.json",
                                                  self.cfg.get("external_library_dir", DEFAULT_EXTERNAL_ROOT))
        if folder:
            if self.library_worker is not None and self.library_worker.isRunning():
                QMessageBox.information(self, "Đang đọc kho", "Chờ đọc xong kho hiện tại rồi chọn lại thư mục.")
                return
            self.cfg["external_library_dir"] = folder
            self.cfg["hidden_external_ids"] = []
            save_json(TZ_CFG_FILE, self.cfg)
            self.reload_external()

    def reload_external(self):
        if getattr(self.window(), "_closing", False):
            return
        if self.library_worker is not None and self.library_worker.isRunning():
            self._reload_again = True
            return
        self._reload_again = False
        folder = self.cfg.get("external_library_dir", DEFAULT_EXTERNAL_ROOT)
        if not folder:
            return
        self.lb_source.setText("Đang đọc kho Drive…")
        self.lb_source.setToolTip(folder)
        self.library_worker = ExternalLibraryWorker(folder, self)
        self.library_worker.loaded.connect(self._external_loaded)
        self.library_worker.failed.connect(self._external_failed)
        self.library_worker.start()

    def _external_loaded(self, figures, warnings):
        if getattr(self.window(), "_closing", False):
            return
        self.library = [fig for fig in self.library if not fig.get("_external")] + figures
        self._semantic_ids = None
        if self.current_fig and self.current_fig.get("_external"):
            self.current_fig = None
        self.refresh_list()
        self.lb_source.setText(f"Kho Drive · {len(figures)} hình" + (f" · {len(warnings)} lưu ý" if warnings else ""))
        self.b_clean.setVisible(bool(warnings))
        self.b_clean.setText(f"Dọn kho ({len(warnings)} mục hỏng)" if warnings else "Dọn kho")
        self.lb_source.setToolTip(self.cfg.get("external_library_dir", "") + "\n" + "\n".join(warnings[:8]))
        if getattr(self, "_reload_again", False):
            QTimer.singleShot(0, self.reload_external)
        elif getattr(self, "_pull_snapshot", None) is not None:
            before, self._pull_snapshot = self._pull_snapshot, None
            after = {f["id"]: (f.get("code"), f.get("name"), f.get("created")) for f in figures}
            added = sum(1 for fid in after if fid not in before)
            changed = sum(1 for fid in after if fid in before and before[fid] != after[fid])
            removed = sum(1 for fid in before if fid not in after)
            self.lbl_status.setText(f"Đã đồng bộ từ kho: {added} hình mới, {changed} hình cập nhật, {removed} hình đã xóa khỏi kho.")

    def _kho_folder(self):
        return self.cfg.get("external_library_dir", DEFAULT_EXTERNAL_ROOT)

    def sync_from_kho(self):
        """Kho → app: read kho-tikz again and report what changed."""
        self._pull_snapshot = {f["id"]: (f.get("code"), f.get("name"), f.get("created"))
                               for f in self.library if f.get("_external")}
        self.lbl_status.setText("Đang đồng bộ từ kho…")
        self.reload_external()

    def _kho_payload(self, local):
        """Local figures ready for write_kho_figures: a copy of a Drive figure replaces its row."""
        drive = {f["id"]: f for f in self.library if f.get("_external")}
        payload, conflicts = [], []
        for fig in local:
            item = dict(fig)
            source = drive.get(fig.get("source_id"))
            if source is not None:
                item["_row_id"] = source.get("_row_id")
                if fig.get("source_capNhat", source.get("created")) != source.get("created"):
                    conflicts.append(fig.get("name", ""))
            payload.append(item)
        return payload, conflicts

    def clean_kho(self):
        """Bỏ khỏi index.json các mục có tệp mã đã bị xóa (cùng ảnh và pic của chúng)."""
        if self.library_worker is not None and self.library_worker.isRunning():
            QMessageBox.information(self, "Đang đọc kho", "Chờ đọc xong kho rồi dọn lại.")
            return
        folder = self._kho_folder()
        try:
            broken = kho_broken_rows(folder)
        except Exception as exc:
            QMessageBox.warning(self, "Chưa đọc được kho", str(exc))
            return
        if not broken:
            QMessageBox.information(self, "Dọn kho", "Kho không có mục hỏng nào.")
            self.b_clean.hide()
            return
        names = [str(r.get("ten") or r.get("ma") or "") for r in broken]
        message = (f"Có {len(broken)} mục trong danh mục kho trỏ tới tệp mã đã bị xóa:\n• "
                   + "\n• ".join(names[:12]) + ("\n…" if len(names) > 12 else "")
                   + "\n\nDọn kho sẽ bỏ các mục này khỏi index.json và xóa tệp pic, ảnh đi kèm "
                   "(Google Drive giữ tệp đã xóa trong Thùng rác 30 ngày). Các hình khác giữ nguyên.")
        if QMessageBox.question(self, "Dọn kho", message) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            removed = prune_kho(folder, [r.get("id") or r.get("ma") for r in broken])
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Chưa dọn được kho", str(exc))
            return
        QApplication.restoreOverrideCursor()
        self.b_clean.hide()
        self.lbl_status.setText(f"Đã dọn {len(removed)} mục hỏng khỏi kho. Đang đọc lại kho…")
        self.reload_external()

    def sync_to_kho(self):
        """App → kho: move every figure saved only on this machine into kho-tikz."""
        if self.library_worker is not None and self.library_worker.isRunning():
            QMessageBox.information(self, "Đang đọc kho", "Chờ đọc xong kho rồi đồng bộ lại.")
            return
        local = [f for f in self.library if not f.get("_external")]
        if not local:
            QMessageBox.information(self, "Đồng bộ vào kho", "Không có hình mới hoặc hình đã sửa trên máy cần đưa vào kho.")
            return
        payload, conflicts = self._kho_payload(local)
        updated = sum(1 for item in payload if item.get("_row_id"))
        message = (f"Ghi {len(payload)} hình vào kho {self._kho_folder()}:\n"
                   f"• {len(payload) - updated} hình mới\n• {updated} hình cập nhật hình đã có trong kho\n\n"
                   "Sau khi ghi, các hình này nằm trong kho và được bỏ khỏi ngân hàng riêng trên máy.")
        if conflicts:
            message += ("\n\nCác hình sau đã đổi trong kho sau khi sửa trên máy, bản trên máy sẽ ghi đè:\n• "
                        + "\n• ".join(conflicts[:10]) + ("\n…" if len(conflicts) > 10 else ""))
        if QMessageBox.question(self, "Đồng bộ vào kho", message) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            written = write_kho_figures(self._kho_folder(), payload, THUMB_DIR)
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Chưa ghi được vào kho", str(exc))
            return
        QApplication.restoreOverrideCursor()
        remaining = [f for f in self.library if f.get("_external") or f.get("id") not in written]
        try:
            save_library(remaining)
        except Exception as exc:
            QMessageBox.warning(self, "Đã ghi vào kho",
                                "Hình đã nằm trong kho nhưng chưa bỏ được khỏi ngân hàng riêng: " + str(exc))
            self.reload_external()
            return
        for fid in written:
            try:
                Path(THUMB_DIR, fid + ".png").unlink(missing_ok=True)
            except OSError:
                pass
        if self.current_fig is not None and self.current_fig.get("id") in written:
            self.current_fig = None
        self.library = remaining
        self.refresh_list()
        self.lbl_status.setText(f"Đã ghi {len(written)} hình vào kho. Đang đọc lại kho…")
        self.reload_external()

    def _external_failed(self, error):
        self.lb_source.setText("Kho Drive chưa sẵn sàng")
        self.lb_source.setToolTip(error + "\nKiểm tra Google Drive và thư mục kho-tikz, rồi bấm Tải lại.")

    # ---------------- UI ----------------
    def _sidebar_button(self, text, slot, primary=True):
        b = QPushButton(text)
        b.clicked.connect(slot)
        if not primary:
            b.setProperty("secondary", True)
        return b

    def _build_ui(self):
        ui_layout.gallery(self, ui_api())

    def _figure_metadata(self):
        return {key:(widget.currentText() if isinstance(widget,QComboBox) else widget.text()).strip()
                for key,widget in self.figure_fields.items()}

    def _set_figure_fields(self,fig):
        aliases={'chu_de':'tenbai','tu_khoa':'keywords','mo_ta':'description','nhom':'group'}
        for key,widget in self.figure_fields.items():
            value=str(fig.get(key,fig.get(aliases.get(key,''),'')) or '')
            if isinstance(widget,QComboBox):
                index=widget.findText(value);widget.setCurrentIndex(max(0,index))
            else:widget.setText(value)

    def _preview_bytes(self):
        if not self.preview._pix:return None
        from PySide6.QtCore import QBuffer,QIODevice
        buffer=QBuffer();buffer.open(QIODevice.WriteOnly)
        self.preview._pix.save(buffer,'PNG')
        return bytes(buffer.data())

    def _save_figure_file(self,title,extension,data):
        name=re.sub(r'[<>:"/\\|?*]','_',self.figure_fields['name'].text().strip() or 'hinh')
        path,_=QFileDialog.getSaveFileName(self._editor_dialog,title,name+extension,'Tệp (*'+extension+')')
        if not path:return
        try:atomic_bytes(path,data)
        except Exception as exc:QMessageBox.warning(self._editor_dialog,'Chưa xuất được tệp',str(exc))

    def import_figure_code(self):
        path,_=QFileDialog.getOpenFileName(self._editor_dialog,'Nhập mã hoặc bản nháp','','LaTeX (*.tex);;Bản nháp (*.json)')
        if not path:return
        try:
            text=Path(path).read_text(encoding='utf-8-sig')
            if path.lower().endswith('.json'):
                draft=json.loads(text)
                if not isinstance(draft,dict) or not isinstance(draft.get('code'),str):raise ValueError('Bản nháp không hợp lệ.')
                self.current_fig=None;self._draft_deps=str(draft.get('deps',''));self._set_figure_fields(draft);text=draft['code']
            self.editor.setPlainText(text)
            if not self.figure_fields['name'].text():self.figure_fields['name'].setText(Path(path).stem)
            self.preview.set_message('Mã vừa nhập. Bấm F5 để dựng ảnh mới.')
        except Exception as exc:QMessageBox.warning(self._editor_dialog,'Không nhập được tệp',str(exc))

    def save_figure_draft(self):
        draft={**self._figure_metadata(),'code':self.editor.toPlainText(),'deps':(self.current_fig or {}).get('deps',getattr(self,'_draft_deps',''))}
        self._save_figure_file('Lưu nháp trên máy','.json',json.dumps(draft,ensure_ascii=False,indent=2).encode('utf-8'))

    def export_figure_tex(self):
        self._save_figure_file('Tải mã TikZ','.tex',self.editor.toPlainText().encode('utf-8'))

    def export_figure_image(self):
        data=self._preview_bytes()
        if not data:
            QMessageBox.information(self._editor_dialog,'Chưa có ảnh','Build hình trước khi tải ảnh.');return
        self._save_figure_file('Tải ảnh xem trước','.png',data)

    def export_figure_zip(self,fig):
        path,_=QFileDialog.getSaveFileName(self,'Tải hình dạng ZIP','hinh.zip','ZIP (*.zip)')
        if not path:return
        try:
            preview=Path(THUMB_DIR,fig['id']+'.png')
            atomic_bytes(path,archive_bytes(fig,preview.read_bytes() if preview.is_file() else None))
        except Exception as exc:QMessageBox.warning(self,'Chưa xuất được ZIP',str(exc))

    def delete_card(self,fig):
        if fig.get('_external'):
            QMessageBox.information(self,'Hình trong kho Drive','Hình từ kho Drive được bảo vệ, không thể xóa trong ứng dụng.')
            return
        self._delete_figures([fig])

    def _delete_figures(self,figures):
        canonical={fig['id']:fig for fig in self.library}
        selected={fig['id']:canonical.get(fig['id'],fig) for fig in figures}
        removable=[fig for fig in selected.values() if not fig.get('_external')]
        protected=len(selected)-len(removable)
        if not removable:
            QMessageBox.information(self,'Không có hình để xóa','Các hình đã chọn thuộc kho Drive và được giữ nguyên.' if protected else 'Chọn ít nhất một hình lưu riêng trên máy.')
            return
        text=f"Xóa {len(removable)} hình khỏi ngân hàng riêng trên máy?"
        if protected:text+=f"\nGiữ nguyên {protected} hình trong kho Drive."
        if QMessageBox.question(self,'Xóa các hình đã chọn',text)!=QMessageBox.Yes:return
        ids={fig['id'] for fig in removable}
        updated=[fig for fig in self.library if fig['id'] not in ids]
        try:save_library(updated)
        except Exception as exc:
            QMessageBox.warning(self,'Chưa xóa được',str(exc));return
        self.library=updated
        if (self.current_fig or {}).get('id') in ids:
            self.current_fig=None;self.editor.clear();self.preview.set_message('Chọn hình để xem.')
        self.refresh_list()
        message=f"Đã xóa {len(ids)} hình lưu riêng trên máy."
        if protected:message+=f" Giữ nguyên {protected} hình Drive."
        self.lbl_status.setText(message)
        QMessageBox.information(self,'Đã xóa hình',message)

    def open_figure_editor(self, fig):
        self._load_fig(fig)
        self.open_editor()

    def open_editor(self, *_):
        if self.current_fig is None:
            QMessageBox.information(self, "Hình TikZ", "Chọn một hình để xem hoặc chỉnh sửa.")
            return
        self._editor_dialog.setWindowTitle(self.current_fig.get("name", "Hình TikZ"))
        polish(self._editor_dialog)
        self._editor_dialog.exec()

    def save_current_code(self):
        code=self.editor.toPlainText().strip()
        metadata=self._figure_metadata()
        if not code or not metadata['name']:
            QMessageBox.warning(self._editor_dialog,'Chưa đủ thông tin','Nhập tên hình và mã TikZ trước khi lưu.')
            return
        old=self.current_fig
        source=None
        if old is not None and old.get('_external'):
            # A Drive figure is edited through one local copy; saving again updates that copy.
            source=old
            old=next((f for f in self.library if not f.get('_external') and f.get('source_id')==source.get('id')),None)
        fresh=old is None
        fig={k:v for k,v in (old or source or {}).items() if not k.startswith('_')}
        if fresh:
            fig['id']=new_id()
            fig['created']=time.strftime('%Y-%m-%d %H:%M')
            if source is not None:fig['source_id']=source['id'];fig['source_capNhat']=source.get('created','')
        fig.update(metadata);fig['deps']=fig.get('deps',getattr(self,'_draft_deps',''));fig['code']=code;fig['tenbai']=metadata['chu_de'];fig['dang']=metadata['chu_de']
        updated=[entry for entry in self.library if entry.get('id')!=fig['id']]+[fig]
        try:
            save_library(updated)
        except Exception as exc:
            QMessageBox.warning(self._editor_dialog,'Chưa lưu được',str(exc));return
        if old and not fresh and old.get('code')!=code:
            try:Path(THUMB_DIR,fig['id']+'.png').unlink(missing_ok=True)
            except OSError:pass
        if old and not fresh:
            old.clear();old.update(fig)
            updated=[old if entry.get('id')==fig['id'] else entry for entry in updated]
            fig=old
        self.library=updated;self.current_fig=fig
        if getattr(self,'_preview_code',None)==code:
            data=self._preview_bytes()
            if data:atomic_bytes(Path(THUMB_DIR)/(fig['id']+'.png'),data)
        elif fresh and source is not None and source.get('code','').strip()==code:
            try:shutil.copyfile(os.path.join(THUMB_DIR,source['id']+'.png'),os.path.join(THUMB_DIR,fig['id']+'.png'))
            except OSError:pass
        self.refresh_list();self._editor_dialog.setWindowTitle(fig['name'])
        self.lbl_status.setText('Đã lưu vào ngân hàng riêng trên máy.')

    # ---------------- Danh sách ----------------
    def _clear_semantic_results(self, *_):
        self._semantic_ids = None
        self.refresh_list()

    def filtered(self):
        q = self.ed_search.text().strip().lower()
        lop = self.cb_lop.currentText()
        loai = self.cb_loai.currentText()
        out = []
        overridden = {f.get("source_id") for f in self.library if not f.get("_external") and f.get("source_id")}
        for fig in self.library:
            if fig.get("_external") and fig.get("id") in overridden:
                continue
            if lop != "Tất cả" and fig.get("lop") != lop:
                continue
            if loai != "Tất cả chủ đề" and fig.get("loai") != loai:
                continue
            if q and not self.chk_ai.isChecked() and search_text(q) not in fig.get("_search", search_text(fig.get("name", ""))):
                continue
            out.append(fig)
        return sort_figures(out, self.cfg.get("gallery_sort", DEFAULT_SORT))

    def set_sort_mode(self, *_):
        self.cfg["gallery_sort"] = self.cb_sort.currentText()
        save_json(TZ_CFG_FILE, self.cfg)
        self.refresh_list()

    def set_gallery_columns(self, *_):
        columns = int(self.cb_cols.currentText().split()[0])
        self.cfg["gallery_columns"] = columns
        save_json(TZ_CFG_FILE, self.cfg)
        self.grid.set_columns(columns)

    def refresh_list(self):
        figs = self.filtered()
        if getattr(self, "_semantic_ids", None) is not None:
            rank = {fid: i for i, fid in enumerate(self._semantic_ids)}
            figs = sorted((f for f in figs if f["id"] in rank), key=lambda f: rank[f["id"]])
        self.b_delete_selected.setEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(len(figs))
        for r, fig in enumerate(figs):
            name = fig.get("name", "")
            # --- cột 0: tên hình ---
            it = QTableWidgetItem(name)
            it.setData(Qt.UserRole, fig)
            it.setToolTip(name)
            self.table.setItem(r, 0, it)
            # --- cột 1: ảnh thu nhỏ ---
            it_img = QTableWidgetItem()
            thumb = os.path.join(THUMB_DIR, fig["id"] + ".png")
            if os.path.exists(thumb):
                pix = QPixmap(thumb)
                if not pix.isNull():
                    pix = pix.scaled(THUMB_COL_W - 12, THUMB_ROW_H - 10,
                                     Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation)
                    it_img.setIcon(QIcon(pix))
                    it_img.setToolTip("Bấm để xem hình lớn")
            else:
                it_img.setText("—")
                it_img.setToolTip("Chưa có ảnh — chọn dòng rồi bấm F5 để render")
            it_img.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, 1, it_img)
            # --- cột 2: khối lớp ---
            lop = fig.get("lop", "") or (f"Lớp {lesson_lop(name)}"
                                         if lesson_lop(name) else "")
            it_lop = QTableWidgetItem(lop)
            it_lop.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, 2, it_lop)
            # --- cột 3: tên bài học ---
            bai = fig.get("ten_bai") or fig.get("tenbai") or lesson_name(name) or fig.get("dang", "")
            it_bai = QTableWidgetItem(bai)
            it_bai.setToolTip(bai)
            self.table.setItem(r, 3, it_bai)
        self.table.blockSignals(False)

        self.grid.clear()
        for fig in figs:
            item = QListWidgetItem(fig.get("name", "")[:44])
            item.setData(Qt.UserRole, fig)
            thumb = os.path.join(THUMB_DIR, fig["id"] + ".png")
            try:
                stat = os.stat(thumb)
            except OSError:
                stat = None
            if stat is not None:
                item.setData(Qt.UserRole+1,thumb)
                item.setData(Qt.UserRole+2,f"{stat.st_mtime_ns}:{stat.st_size}")
            item.setToolTip(fig.get("name", "") if len(fig.get("name", ""))>65 else "")
            self.grid.addItem(item)
        self.lbl_status.setText(f"• {len(figs)}/{len(self.library)} hình")

    def switch_view(self, idx):
        self.stack.setCurrentIndex(idx)
        self.btn_tab_list.setChecked(idx == 0)
        self.btn_tab_grid.setChecked(idx == 1)

    def _load_fig(self, fig):
        # Qt item data can return a copy; edits must target the saved library object.
        fig = next((entry for entry in self.library if entry.get("id") == fig.get("id")), fig)
        self.current_fig = fig
        self._draft_deps="";self._preview_code=fig.get("code","").strip()
        self.editor.setPlainText(fig.get("code", ""))
        self._set_figure_fields(fig)
        thumb = os.path.join(THUMB_DIR, fig["id"] + ".png")
        if os.path.exists(thumb):
            self.preview.set_image(thumb)
        else:
            self.preview.set_message("Bấm F5 để render hình này.")

    def on_select(self):
        rows = self.table.selectionModel().selectedRows()
        self.b_delete_selected.setEnabled(any(not (self.table.item(row.row(),0).data(Qt.UserRole) or {}).get("_external") for row in rows))
        self.lbl_status.setText(f"{len(self.filtered())} hình · Đã chọn {len(rows)} hình")
        if rows:
            fig = self.table.item(rows[0].row(), 0).data(Qt.UserRole)
            if fig:
                self._load_fig(fig)

    def on_select_grid(self):
        items = self.grid.selectedItems()
        self.b_delete_selected.setEnabled(any(not (item.data(Qt.UserRole) or {}).get("_external") for item in items))
        self.lbl_status.setText(f"{len(self.filtered())} hình · Đã chọn {len(items)} hình")
        if items:
            fig = items[0].data(Qt.UserRole)
            if fig:
                self._load_fig(fig)

    # ---------------- Hành động ----------------
    def render_current(self):
        code = self.editor.toPlainText().strip()
        if not code:
            self.preview.set_message("Chưa có code để render.")
            return
        # nạp kèm màu/thư viện riêng của hình (lấy được lúc quét file .tex)
        self.cfg["_deps"] = (self.current_fig or {}).get("deps", getattr(self,"_draft_deps",""))
        self.preview.set_message("⏳ Đang biên dịch LaTeX...")
        old = self.render_worker
        if old is not None and old.isRunning():
            # KHÔNG được để Python thu gom một QThread đang chạy (gây tắt app).
            # Ngắt tín hiệu và GIỮ tham chiếu cho tới khi luồng tự kết thúc.
            try:
                old.done.disconnect()
            except (TypeError, RuntimeError):
                pass
            self._old_workers.append(old)
            old.finished.connect(lambda o=old: self._drop_worker(o))
        self.render_worker = RenderWorker(code, dict(self.cfg))
        self.render_worker.figure_id = (self.current_fig or {}).get("id")
        self.render_worker.done.connect(self._on_rendered)
        self.render_worker.start()

    def _drop_worker(self, w):
        """Bỏ tham chiếu luồng render cũ sau khi nó đã chạy xong."""
        try:
            self._old_workers.remove(w)
        except ValueError:
            pass

    def _on_rendered(self, png, err):
        worker = self.sender()
        target_id = getattr(worker, "figure_id", None)
        target = next((f for f in self.library if f["id"] == target_id), None)
        current_id = (self.current_fig or {}).get("id")
        try:
            # Switching rows while compiling must never overwrite the new row's thumbnail.
            if target_id != current_id or (worker and worker.code != self.editor.toPlainText().strip()):
                return
            if err or not png or not os.path.isfile(png):
                self.preview.set_message("⚠ " + (err or "Không tạo được ảnh."))
                return
            self.preview.set_image(png)
            self._preview_code=worker.code.strip() if worker else None
            if target is not None and target.get("code", "").strip() == worker.code.strip():
                shutil.copyfile(png, os.path.join(THUMB_DIR, target_id + ".png"))
                bad = load_bad_figures() - {target_id}
                save_json(BADFIG_FILE, sorted(bad))
                self.refresh_list()
        except Exception as exc:
            self.preview.set_message("Không lưu được ảnh xem trước: " + str(exc))
        finally:
            cleanup_render_output(png)

    def add_figure(self):
        self.current_fig=None;self._draft_deps="";self._preview_code=None
        self.editor.clear();self._set_figure_fields({})
        self.preview.set_message('Nhập mã TikZ rồi bấm Build hình (F5).')
        self._editor_dialog.setWindowTitle('Thêm hình')
        self._editor_dialog.exec()

    def _figures_by_name(self):
        """name_key → hình đang hiện trong kho (bản sửa trên máy được ưu tiên hơn bản Drive gốc)."""
        out = {}
        for fig in self.filtered_all():
            key = name_key(fig.get("name", ""))
            if key and (key not in out or (out[key].get("_external") and not fig.get("_external"))):
                out[key] = fig
        return out

    def filtered_all(self):
        overridden = {f.get("source_id") for f in self.library if not f.get("_external") and f.get("source_id")}
        return [f for f in self.library if not (f.get("_external") and f.get("id") in overridden)]

    def add_many_figures(self, paths=None):
        """Chọn nhiều file .tex, xem lại rồi thêm tất cả vào kho cùng lúc."""
        if paths is None:
            paths, _ = QFileDialog.getOpenFileNames(self, "Chọn các file .tex cần thêm vào kho", "", "LaTeX (*.tex)")
        if not paths:
            return
        known = figure_hashes(self.library)
        existing = self._figures_by_name()
        items = read_tex_figures(paths, known, existing)
        if not any(it["status"] in USABLE_IMPORT for it in items):
            bad = [it for it in items if it["status"] not in USABLE_IMPORT + ("Trùng",)]
            QMessageBox.information(self, "Không có hình mới",
                "Các file đã chọn không có hình mới."
                + (f"\n{len(bad)} file không có khối tikzpicture hoặc không đọc được." if bad else
                   "\nMọi hình đều đã có trong kho."))
            return
        kho = self._kho_folder()
        dialog = BulkTexImportDialog(items, known, bool(kho) and os.path.isdir(kho), self, existing)
        if dialog.exec() != QDialog.Accepted:
            return
        figures = dialog.figures()
        if not figures:
            return
        replaced = {f.pop("_replaces") for f in figures if f.get("_replaces")}
        updated = [f for f in self.library if f.get("id") not in replaced] + figures
        try:
            save_library(updated)
        except Exception as exc:
            QMessageBox.warning(self, "Chưa thêm được hình", str(exc))
            return
        for fid in replaced:
            try:
                Path(THUMB_DIR, fid + ".png").unlink(missing_ok=True)
            except OSError:
                pass
        if self.current_fig is not None and self.current_fig.get("id") in replaced:
            self.current_fig = None
        self.library = updated
        self.refresh_list()
        push = dialog.chk_push.isChecked() and dialog.chk_push.isEnabled()
        self.lbl_status.setText(f"Đã thêm {len(figures)} hình. Đang tạo ảnh xem trước…")
        self._render_imported(figures, push)

    def _render_imported(self, figures, push):
        """Tạo ảnh cho các hình vừa thêm; xong thì (nếu chọn) ghi vào kho Drive."""
        self.lb_auto.setText("⏳ Đang tạo ảnh cho %d hình vừa thêm..." % len(figures))
        self.lb_auto.setVisible(True)
        worker = BatchThumbWorker(figures, dict(self.cfg))
        # Giữ tham chiếu tới khi luồng chạy xong, kể cả khi người dùng nhập tiếp lượt khác.
        self._old_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._drop_worker(w))

        def progress(i, total, name):
            self.lb_auto.setText("⏳ Đang tạo ảnh: %d/%d — %s" % (i, total, name))

        def finished(ok, fail):
            self.lb_auto.setText("✔ Đã tạo ảnh %d hình%s." % (ok, ", %d lỗi" % fail if fail else ""))
            QTimer.singleShot(6000, lambda: self.lb_auto.setVisible(False))
            self.refresh_list()
            if push:
                self._push_imported(figures)
            else:
                self.lbl_status.setText(f"Đã thêm {len(figures)} hình vào ngân hàng trên máy. "
                                        "Bấm 'Đồng bộ vào kho' khi muốn đưa lên kho Drive.")

        worker.progress.connect(progress)
        worker.done.connect(finished)
        worker.start()

    def _push_imported(self, figures):
        if self.library_worker is not None and self.library_worker.isRunning():
            QTimer.singleShot(1500, lambda: self._push_imported(figures))
            return
        ids = {f["id"] for f in figures}
        payload, _conflicts = self._kho_payload(
            [f for f in self.library if f.get("id") in ids and not f.get("_external")])
        if not payload:
            return
        try:
            written = write_kho_figures(self._kho_folder(), payload, THUMB_DIR)
        except Exception as exc:
            QMessageBox.warning(self, "Chưa ghi được vào kho Drive",
                                str(exc) + "\n\nHình vẫn được lưu trên máy; bấm 'Đồng bộ vào kho' để thử lại.")
            return
        remaining = [f for f in self.library if f.get("_external") or f.get("id") not in written]
        try:
            save_library(remaining)
        except Exception as exc:
            QMessageBox.warning(self, "Đã ghi vào kho", "Hình đã nằm trong kho nhưng chưa bỏ được khỏi ngân hàng trên máy: " + str(exc))
            self.reload_external()
            return
        for fid in written:
            try:
                Path(THUMB_DIR, fid + ".png").unlink(missing_ok=True)
            except OSError:
                pass
        if self.current_fig is not None and self.current_fig.get("id") in written:
            self.current_fig = None
        self.library = remaining
        self.refresh_list()
        replaced = sum(1 for item in payload if item.get("_row_id"))
        self.lbl_status.setText(f"Đã ghi {len(written)} hình vào kho Drive"
                                + (f" ({replaced} hình thay bản cũ)" if replaced else "") + ". Đang đọc lại kho…")
        self.reload_external()

    def edit_info(self, *_):
        if not self.current_fig:
            return
        if self.current_fig.get("_external"):
            QMessageBox.information(self._editor_dialog, "Kho chỉ đọc",
                "Bấm Lưu code để tạo bản sao riêng rồi chỉnh thông tin. Kho Drive được giữ nguyên.")
            return
        dlg = FigureInfoDialog(self, fig=self.current_fig, title="Sửa thông tin hình")
        if dlg.exec() != QDialog.Accepted:
            return
        self.current_fig.update(dlg.values())
        save_library(self.library)
        self.refresh_list()

    def figure_from_problem(self):
        dlg = ProblemDialog(self.cfg, self)
        if dlg.exec() != QDialog.Accepted or not dlg.result_code:
            return
        self.current_fig = None
        self.editor.setPlainText(dlg.result_code)
        self._editor_dialog.setWindowTitle("Hình vừa tạo")
        self.render_current()
        self._editor_dialog.exec()

    def import_macro(self):
        text, ok = QInputDialog.getMultiLineText(
            self, "Nhập macro mới",
            "Dán các \\def, \\newcommand, \\usepackage... sẽ được thêm vào preamble "
            "khi biên dịch mọi hình:", self.cfg.get("user_preamble", ""))
        if ok:
            self.cfg["user_preamble"] = text
            save_json(TZ_CFG_FILE, self.cfg)
            QMessageBox.information(self, "Đã lưu", "Preamble/macro đã được cập nhật.")

    def build_thumbs(self):
        bad = load_bad_figures()
        missing = [f for f in self.library
                   if not os.path.exists(os.path.join(THUMB_DIR, f["id"] + ".png"))]
        skip = [f for f in missing if f["id"] in bad]
        missing = [f for f in missing if f["id"] not in bad]
        if not missing:
            msg = "Tất cả hình đã có thumbnail."
            if skip:
                msg = ("Tất cả hình còn lại đều đã BIÊN DỊCH LỖI ở lần trước "
                       "(%d hình) nên app không thử lại.\n\n"
                       "Muốn thử lại thì bấm '↺ Thử lại hình lỗi'." % len(skip))
            QMessageBox.information(self, "Thumbnail", msg)
            return
        prog = QProgressDialog("Đang tạo thumbnail...", "Dừng", 0, len(missing), self)
        prog.setWindowModality(Qt.WindowModal)
        self.thumb_worker = BatchThumbWorker(missing, self.cfg)
        self.thumb_worker.progress.connect(
            lambda i, t, n: (prog.setValue(i - 1), prog.setLabelText(n)))
        prog.canceled.connect(self.thumb_worker.stop)
        self.thumb_worker.done.connect(
            lambda ok, fail: (prog.setValue(len(missing)),
                              QMessageBox.information(
                                  self, "Thumbnail",
                                  f"Xong: {ok} thành công, {fail} lỗi."),
                              self.refresh_list()))
        self.thumb_worker.start()

    def copy_code(self):
        code = self.editor.toPlainText()
        if code.strip():
            QGuiApplication.clipboard().setText(code)
            self.lbl_status.setText("• Đã copy code vào clipboard")

    def select_all_rows(self):
        """Chọn toàn bộ hình đang hiện trong bảng (sau khi đã lọc)."""
        if self.stack.currentIndex() == 0:
            self.table.selectAll()
            self.table.setFocus()
        else:
            self.grid.selectAll()
            self.grid.setFocus()

    def clear_selection(self):
        self.table.clearSelection()
        self.grid.clearSelection()

    # ------------------------------------------------ render nhiều hình (F5)
    def render_selected(self):
        """F5: chọn 1 hình thì xem trước; chọn NHIỀU thì render hết theo lô."""
        figs = self.selected_figures()
        if len(figs) <= 1:
            self.render_current()
            return
        self._run_batch_render(figs, "Render %d hình đã chọn" % len(figs),
                               force=True)

    def retry_bad(self):
        """Thử lại những hình từng biên dịch lỗi."""
        bad = load_bad_figures()
        if not bad:
            QMessageBox.information(self, "Hình lỗi",
                                    "Chưa có hình nào bị đánh dấu lỗi.")
            return
        figs = [f for f in self.library if f["id"] in bad]
        clear_bad_figures()
        if not figs:
            QMessageBox.information(self, "Hình lỗi",
                                    "Đã xoá đánh dấu lỗi.")
            return
        self._run_batch_render(figs, "Thử lại %d hình lỗi" % len(figs),
                               force=True)

    def _run_batch_render(self, figs, title, force=False):
        """Chạy render theo lô, một luồng, có thanh tiến trình và nút Dừng."""
        if getattr(self, "thumb_worker", None) is not None \
                and self.thumb_worker.isRunning():
            QMessageBox.information(self, "Đang bận",
                                    "Đang render lô khác, hãy chờ hoặc bấm Dừng.")
            return
        if force:
            for f in figs:
                p = os.path.join(THUMB_DIR, f["id"] + ".png")
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass
        prog = QProgressDialog(title + "...", "Dừng", 0, len(figs), self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        self.thumb_worker = BatchThumbWorker(figs, dict(self.cfg))
        self.thumb_worker.progress.connect(
            lambda i, t, n: (prog.setMaximum(t), prog.setValue(i),
                             prog.setLabelText("%d/%d  %s" % (i, t, n))))
        prog.canceled.connect(self.thumb_worker.stop)

        def fin(ok, fail):
            prog.close()
            self.refresh_list()
            msg = "Xong: %d hình có ảnh, %d hình lỗi." % (ok, fail)
            if fail:
                msg += ("\n\nCác hình lỗi đã được ghi nhớ nên lần sau app "
                        "không thử lại. Bấm '↺ Thử lại hình lỗi' nếu bạn "
                        "đã sửa preamble hoặc code.")
            QMessageBox.information(self, "Render", msg)

        self.thumb_worker.done.connect(fin)
        self.thumb_worker.start()

    def auto_render_missing(self):
        """Mở app xong thì tự render những hình CHƯA có ảnh, chạy nền."""
        if getattr(self.window(), "_closing", False) or not self.cfg.get("auto_render", True):
            return
        bad = load_bad_figures()
        missing = [f for f in self.library
                   if not f.get("_external")
                   if not os.path.exists(os.path.join(THUMB_DIR,
                                                   f["id"] + ".png"))]
        if not missing:
            return
        self.lb_auto.setText("⏳ Đang tự render %d hình chưa có ảnh..."
                             % len(missing))
        self.lb_auto.setVisible(True)
        self.auto_worker = BatchThumbWorker(missing, dict(self.cfg))

        def prog(i, t, n):
            self.lb_auto.setText("⏳ Đang render ảnh: %d/%d — %s" % (i, t, n))

        def fin(ok, fail):
            self.lb_auto.setText(
                "✔ Đã render xong (%d ảnh%s)."
                % (ok, ", %d lỗi" % fail if fail else ""))
            QTimer.singleShot(6000, lambda: self.lb_auto.setVisible(False))
            self.refresh_list()

        self.auto_worker.progress.connect(prog)
        self.auto_worker.done.connect(fin)
        self.auto_worker.start()

    def stop_auto_render(self):
        for name in ("auto_worker", "thumb_worker"):
            w = getattr(self, name, None)
            if w is not None and w.isRunning():
                try:
                    w.stop()
                    w.wait(4000)
                except Exception:
                    pass

    # ------------------------------------------- AI nhận dạng Khối | Bài
    def ai_nhan_dang(self):
        """Nhờ AI đoán hình thuộc KHỐI nào, BÀI nào. Kết quả có cache."""
        figs = self.selected_figures()
        if any(f.get("_external") for f in figs):
            QMessageBox.information(self, "Kho chỉ đọc", "Lưu bản sao riêng trước khi cập nhật thông tin bằng AI.")
            return
        if not figs:
            QMessageBox.information(self, "Chưa chọn hình",
                                    "Hãy chọn ít nhất một hình trong bảng.")
            return
        cfg = load_cfg()
        if not provider_keys(cfg):
            pid, _ = active_provider(cfg)
            QMessageBox.warning(
                self, "Chưa có API key",
                "Chức năng này cần AI. Vào tab MathConvert Pro → "
                "⚙ Cài đặt & API nhập key cho %s." % PROVIDERS[pid]["name"])
            return
        cache = load_json(os.path.join(APP_DIR, "nhandang_cache.json"), {})
        todo = [f for f in figs if code_hash(f.get("code", "")) not in cache]
        if not todo:
            self._apply_nhandang(figs, cache)
            QMessageBox.information(
                self, "Nhận dạng",
                "Tất cả hình đã có kết quả cũ (không tốn lượt API).")
            return
        prog = QProgressDialog("Đang hỏi AI...", "Dừng", 0, len(todo), self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)

        lessons = []
        for lop in (6, 7, 8, 9):
            for code, name in lessons_of(lop):
                lessons.append("K%d_%s = %s" % (lop, code, name))
        sys_p = (
            "Bạn phân loại hình vẽ TikZ trong tài liệu Toán THCS Việt Nam "
            "(bộ Kết nối tri thức). Với mỗi hình, hãy cho biết hình đó thuộc "
            "KHỐI LỚP nào và BÀI HỌC nào.\n\n"
            "Danh mục bài học hợp lệ (chỉ được chọn trong danh sách này):\n"
            + "\n".join(lessons) +
            "\n\nTrả về DUY NHẤT một mảng JSON, mỗi phần tử:\n"
            '{"lop": 9, "ma_bai": "TSLG", "ten_bai": "...", '
            '"do_tin": "cao|vua|thap", '
            '"phuong_an_khac": ["K8_PTG", "K9_HTL"]}\n'
            "do_tin = thap nếu bạn không chắc. Không giải thích gì thêm.")

        stopped = [False]
        prog.canceled.connect(lambda: stopped.__setitem__(0, True))
        got = 0
        for i, f in enumerate(todo, 1):
            if stopped[0]:
                break
            prog.setValue(i - 1)
            prog.setLabelText("%d/%d  %s" % (i, len(todo), f.get("name", "")))
            QApplication.processEvents()
            ctx = (f.get("context") or "")[:600]
            user = ("Tên hình hiện tại: %s\nNgữ cảnh trong file gốc: %s\n\n"
                    "Mã TikZ:\n%s" % (f.get("name", ""), ctx or "(không có)",
                                      (f.get("code", "") or "")[:2500]))
            try:
                data, err = ai_json(cfg, sys_p, user, max_tokens=800)
            except Exception as e:
                data, err = None, str(e)
            if err and "Đã dừng" in err:
                break
            if err or not data:
                continue
            if isinstance(data, dict):
                data = [data]
            if isinstance(data, list) and data:
                cache[code_hash(f.get("code", ""))] = data[0]
                got += 1
        prog.setValue(len(todo))
        prog.close()
        save_json(os.path.join(APP_DIR, "nhandang_cache.json"), cache)
        self._apply_nhandang(figs, cache)
        QMessageBox.information(
            self, "Nhận dạng xong",
            "AI đã nhận dạng %d/%d hình.\n\n"
            "Kết quả ghi vào cột Khối lớp / Tên bài học, kèm độ tin cậy. "
            "Hình có ngữ cảnh từ file .tex thường chính xác hơn hình thêm tay.\n"
            "Kết quả đã lưu nên lần sau không tốn lượt API."
            % (got, len(todo)))

    def _apply_nhandang(self, figs, cache):
        changed = False
        for f in figs:
            r = cache.get(code_hash(f.get("code", "")))
            if not isinstance(r, dict):
                continue
            try:
                lop = int(str(r.get("lop", "")).replace("Lớp", "").strip())
            except ValueError:
                continue
            ma = str(r.get("ma_bai") or "").strip()
            if f"K{lop}_{ma}" not in LESSON_BY_CODE:
                continue
            if lop:
                f["lop"] = f"Lớp {lop}"
                changed = True
            if ma:
                f["ma_bai"] = ma
                f["ten_bai"] = lesson_name("K%s_%s" % (lop, ma))
                f["do_tin"] = r.get("do_tin", "")
                f["pa_khac"] = ", ".join(r.get("phuong_an_khac") or [])
                changed = True
        if changed:
            save_library(self.library)
            self.refresh_list()

    def selected_figures(self):
        """Danh sách hình đang được chọn (bảng hoặc lưới ảnh)."""
        figs, seen = [], set()
        if self.stack.currentIndex() == 0:
            for idx in self.table.selectionModel().selectedRows():
                it = self.table.item(idx.row(), 0)
                fig = it.data(Qt.UserRole) if it else None
                if fig and fig.get("id") not in seen:
                    seen.add(fig["id"])
                    figs.append(fig)
        else:
            for it in self.grid.selectedItems():
                fig = it.data(Qt.UserRole)
                if fig and fig.get("id") not in seen:
                    seen.add(fig["id"])
                    figs.append(fig)
        if not figs and self.current_fig:
            figs = [self.current_fig]
        return figs

    def delete_figure(self):
        if self.stack.currentIndex()==1:
            figures=[item.data(Qt.UserRole) for item in self.grid.selectedItems()]
        else:
            figures=[self.table.item(row.row(),0).data(Qt.UserRole) for row in self.table.selectionModel().selectedRows()]
        self._delete_figures([fig for fig in figures if fig])

    def open_settings(self):
        dlg = TikzSettingsDialog(self.cfg, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply()

    def open_scan(self):
        dlg = ScanDialog(self.cfg, self.library, self)
        dlg.exec()
        if dlg.saved_count:
            self.refresh_list()

    # ---------------- Tìm ngữ nghĩa AI ----------------
    def semantic_search(self):
        if not self.chk_ai.isChecked():
            return
        q = self.ed_search.text().strip()
        if not q:
            return
        names = [{"i": i, "name": f.get("name", ""), "loai": f.get("loai", ""),
                  "dang": f.get("dang", "")} for i, f in enumerate(self.library)]
        sys_p = ("Người dùng tìm hình TikZ theo mô tả. Cho danh sách hình, trả về "
                 'JSON mảng chỉ số các hình phù hợp nhất, tối đa 20: [3,15,...]')
        data, err = ai_json(self.cfg, sys_p,
                            json.dumps({"query": q, "figures": names},
                                       ensure_ascii=False), max_tokens=800)
        if err:
            QMessageBox.warning(self, "Tìm ngữ nghĩa", err)
            return
        if not isinstance(data, list):
            return
        idxs = list(dict.fromkeys(i for i in data if type(i) is int and 0 <= i < len(self.library)))
        self._semantic_ids = [self.library[i]["id"] for i in idxs]
        self.refresh_list()
        self.lbl_status.setText(f"• AI tìm thấy {len(idxs)} hình phù hợp")



# ----------------------------------------------------------------------------
# Giao diện tối + khởi động
# ----------------------------------------------------------------------------


# ============================================================================
#  GIAO DIỆN — QSS CHUNG
# ============================================================================

QSS = stylesheet(resource_dir() / "assets")


# ============================================================================
#  TAB 1 — MATHCONVERT PRO
# ============================================================================

# ============================================================================
#  TRANG "LÀM ĐẸP CODE LATEX"  —  tab MathConvert Pro
#  Dán/mở code LaTeX -> chọn 1..3 việc -> chạy tuần tự 1->2->3, mỗi việc 1
#  lần gọi API riêng, kết quả việc trước là đầu vào việc sau.
# ============================================================================

SOLUTION_RULES = SOLUTION_POLICY + "\n" + read_rule("normalization.md") + "\n" + read_rule("solutions.md")

TIKZ_ONLY_HEAD = (
    "Bạn là chuyên gia vẽ hình TikZ cho tài liệu Toán THCS/THPT. "
    "Nhiệm vụ: ĐỌC đoạn LaTeX được cung cấp, tìm những chỗ có MÔ TẢ hình vẽ "
    "(hình học hoặc biểu đồ) mà CHƯA có mã TikZ, rồi VẼ LẠI bằng mã TikZ theo "
    "đúng các quy tắc bên dưới và chèn mã vào ĐÚNG vị trí của hình trong tài liệu.\n\n"
    "=== NGUYÊN TẮC BẢO TOÀN (QUAN TRỌNG NHẤT — VI PHẠM LÀ HỎNG) ===\n"
    "Bạn CHỈ ĐƯỢC THÊM mã hình. TUYỆT ĐỐI KHÔNG xóa, rút gọn hay lược bỏ bất "
    "kỳ phần nào đã có:\n"
    "- Giữ nguyên 100% mọi đề bài, câu hỏi, phương án, môi trường, bảng, công thức.\n"
    "- Giữ nguyên 100% MỌI khối \\loigiai{...} đã có — copy y nguyên, không sửa, "
    "không tóm tắt, không bỏ.\n"
    "- Giữ nguyên MỌI hình \\begin{tikzpicture} đã có sẵn — không vẽ lại chúng.\n"
    "- Số bài ra PHẢI bằng số bài vào; mọi lời giải đã có PHẢI còn nguyên.\n"
    "- Nếu tài liệu không có hình nào cần vẽ thì trả lại Y NGUYÊN tài liệu, "
    "không đổi một ký tự.\n"
    "- Trả về ĐẦY ĐỦ tài liệu từ đầu đến cuối, không cắt ngang, không ghi "
    "\"...(giữ nguyên)...\".\n"
    "- KHÔNG bọc kết quả trong ``` hay ```latex, không thêm lời dẫn.\n\n"
    "=== VỊ TRÍ ĐẶT HÌNH ===\n"
    "- Với BÀI TOÁN HÌNH HỌC: đặt hình vẽ vào TRONG phần \\loigiai{...} của "
    "bài đó, và bọc hình bằng \\begin{center}...\\end{center}. Ví dụ:\n"
    "  \\loigiai{\n"
    "  \\begin{center}\n"
    "  \\begin{tikzpicture} ... \\end{tikzpicture}\n"
    "  \\end{center}\n"
    "  ... phần lời giải ...\n"
    "  }\n"
    "  Nếu bài chưa có \\loigiai thì tạo \\loigiai{...} rồi đặt hình vào trong.\n"
    "- Với biểu đồ/đồ thị thuộc ĐỀ BÀI (không phải hình học minh họa lời "
    "giải): đặt đúng vị trí trong đề, cũng bọc \\begin{center}...\\end{center}.\n\n"
)


class LatexBeautifyWorker(ManagedThread):
    """Chạy tuần tự các bước đã chọn, mỗi bước một lần gọi API."""
    step = Signal(int, int, str)      # (bước hiện tại, tổng bước, tên bước)
    partial = Signal(str)             # kết quả tạm sau mỗi bước
    heartbeat = Signal(str)           # nhịp báo "vẫn đang chạy" (chữ trạng thái)
    warn = Signal(str)                # cảnh báo rụng nội dung qua các bước
    done = Signal(str)                # kết quả cuối
    failed = Signal(str)

    def __init__(self, text, steps, cfg, extra_rules="", mau_block=""):
        super().__init__()
        self.text = text
        self.steps = steps            # danh sách trong {"chuan_hoa","tikz","loigiai"}
        self.cfg = cfg
        self.extra_rules = (extra_rules or "").strip()
        self.mau_block = (mau_block or "").strip()
        self._stop = False

    def stop(self):
        self._stop = True

    def _extra_block(self):
        if not self.extra_rules:
            return ""
        return ("\n\n" + "=" * 40 +
                "\nQUY TẮC BỔ SUNG CỦA NGƯỜI DÙNG (ƯU TIÊN CAO NHẤT — nếu mâu "
                "thuẫn với quy tắc trên thì LÀM THEO phần này):\n" + "=" * 40 +
                "\n" + self.extra_rules)

    def _sys_prompt(self, which):
        if which == "chuan_hoa":
            base = LATEX_RULES + "\n" + GEOMETRY_TIKZ_RULES + "\n" + CHART_TIKZ_RULES + "\n" + custom_rules_text(self.cfg, "latex")
            # bộ mẫu áp cho cả CHUẨN HÓA: nếu đề có lời giải sẵn thì chuẩn theo mẫu
            return base + ("\n" + self.mau_block if self.mau_block else "") \
                + self._extra_block()
        if which == "tikz":
            extra = custom_rules_text(self.cfg, "latex")
            return (TIKZ_ONLY_HEAD + GEOMETRY_TIKZ_RULES + "\n\n" +
                    CHART_TIKZ_RULES + ("\n" + extra if extra else "") +
                    "\n\nQUY ĐỊNH ĐẦU RA: chỉ xuất đoạn LaTeX kết quả, không "
                    "lời dẫn, không ``` ." + self._extra_block())
        return SOLUTION_RULES + ("\n" + self.mau_block if self.mau_block else "") \
            + self._extra_block()

    def _user_prompt(self, which, content):
        keep = ("\n\n(Nhắc lại: giữ nguyên 100% mọi thứ đã có — mọi đề bài, mọi "
                "hình \\begin{tikzpicture}, mọi \\loigiai — chỉ THÊM phần việc "
                "của bạn, trả về ĐẦY ĐỦ tài liệu, không cắt bớt.)")
        if which == "chuan_hoa":
            return ("Hãy chuẩn hóa toàn bộ đoạn LaTeX sau theo đúng bộ quy tắc. "
                    "Riêng phần trong \\loigiai{...}: mỗi bước lời giải kết thúc "
                    "bằng \\\\ để xuống dòng cho hợp lý. Trả lại đoạn LaTeX đã "
                    "chuẩn hóa:\n\n" + content)
        if which == "tikz":
            return ("Hãy vẽ hình TikZ cho các hình còn thiếu trong đoạn LaTeX "
                    "sau và chèn vào đúng chỗ." + keep + "\n\n" + content)
        return ("Hãy viết lời giải chi tiết cho các bài trong đoạn LaTeX sau. "
                "Mỗi bước lời giải kết thúc bằng \\\\ để xuống dòng hợp lý."
                + keep + "\n\n" + content)

    def _ai_with_heartbeat(self, which, content, budget, label):
        box = {}
        def work():
            try:
                box["r"] = ai_call(self.cfg, self._sys_prompt(which),
                                   self._user_prompt(which, content), max_tokens=budget,
                                   stop_check=lambda: self._stop)
            except Exception as exc:
                box["r"] = ("", str(exc))
        th = threading.Thread(target=work, daemon=True)
        th.start()
        t0 = time.monotonic()
        while th.is_alive():
            self.heartbeat.emit("Đang dừng, chờ yêu cầu hiện tại kết thúc..." if self._stop else
                                "%s — đã chờ %ds" % (label, int(time.monotonic() - t0)))
            th.join(timeout=0.3)
        return box.get("r", ("", "AI không trả kết quả."))

    def _counts(self, text):
        """Đếm các phần cần bảo toàn: hình TikZ, lời giải, môi trường bài."""
        text = mask_tex_comments(text)
        n_hinh = len(extract_tikz_blocks(text))
        n_lg = text.count("\\loigiai")
        n_bai = sum(text.count("\\begin{%s}" % e)
                    for e in ("ex", "bt", "vd", "dang", "vidu", "cauhoi"))
        return n_hinh, n_lg, n_bai

    def run(self):
        names = {"chuan_hoa": "Chuẩn hóa LaTeX",
                 "tikz": "Vẽ hình bằng TikZ",
                 "loigiai": "Lời giải chi tiết"}
        cur = self.text
        total = len(self.steps)
        canhbao = []               # gom cảnh báo rụng nội dung qua các bước
        # token đầu ra rộng rãi vì tài liệu có thể dài
        budget = max(4000, min(16000, len(cur) // 2 + 4000))
        for i, which in enumerate(self.steps, 1):
            if self._stop:
                self.failed.emit("Đã dừng theo yêu cầu.")
                return
            self.step.emit(i, total, names[which])
            before = self._counts(cur)
            outputs = []
            chunks = split_text_chunks(cur, self.cfg.get("chunk_chars", 9000))
            err = ""
            for ci, chunk in enumerate(chunks, 1):
                budget = int(self.cfg.get("max_output_tokens", 65536))
                text, err = self._ai_with_heartbeat(which, chunk, budget,
                                                  "%s (%d/%d)" % (names[which], ci, len(chunks)))
                if err or self._stop:
                    break
                text = strip_code_fences(text)
                if any(a < b for a, b in zip(self._counts(text), self._counts(chunk))):
                    err = "AI trả thiếu khối nội dung trong một phần tài liệu."
                    break
                outputs.append(text)
            text = "\n".join(outputs)
            if self._stop:
                self.failed.emit("Đã dừng theo yêu cầu.")
                return
            if err:
                self.failed.emit("Lỗi ở bước '%s':\n%s" % (names[which], err))
                return
            if not text.strip():
                self.failed.emit("Bước '%s' trả về rỗng." % names[which])
                return
            after = self._counts(text.strip())

            # KIỂM TRA BẢO TOÀN: bước sau không được LÀM RỤNG phần đã có.
            # (Bước vẽ hình được phép TĂNG số hình; bước giải được phép tăng
            #  số \loigiai — chỉ cảnh báo khi GIẢM đi.)
            mat = []
            if after[0] < before[0]:
                mat.append("hình TikZ (%d → %d)" % (before[0], after[0]))
            if after[1] < before[1]:
                mat.append("lời giải \\loigiai (%d → %d)" % (before[1], after[1]))
            if after[2] < before[2]:
                mat.append("bài/câu (%d → %d)" % (before[2], after[2]))
            if mat:
                self.failed.emit(
                    "Bước '%s' trả về thiếu: %s. Đã giữ kết quả trước bước này; "
                    "hãy chia tài liệu nhỏ hơn rồi thử lại."
                    % (names[which], "; ".join(mat)))
                return

            cur = text.strip()
            self.partial.emit(cur)

        if canhbao:
            self.warn.emit("\n".join(canhbao))
        self.done.emit(cur)


class LatexBeautifyPage(QWidget):
    """Trang 'Làm đẹp code LaTeX' — dán code, chọn việc, chạy, copy/tải .tex."""

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.worker = None
        self._build()

    def _build(self):
        ui_layout.latex_page(self, ui_api())

    def show_comparison(self):
        import difflib
        before = self.ed_input.toPlainText().splitlines(keepends=True)
        after = self.ed_output.toPlainText().splitlines(keepends=True)
        diff = "".join(difflib.unified_diff(before, after, fromfile="Ban-goc.tex",
                                           tofile="Ket-qua.tex"))
        dialog = QDialog(self)
        dialog.setWindowTitle("So sánh nội dung trước và sau xử lý")
        dialog.resize(1000, 700)
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit(diff or "Không có thay đổi.")
        view.setReadOnly(True)
        layout.addWidget(view)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(dialog.reject)
        layout.addWidget(close)
        dialog.exec()

    # ------------------------------------------------------------------ nguồn
    def _save_rules(self):
        try:
            cfg = load_cfg()
            cfg["beautify_latex_rules"] = self.ed_rules.toPlainText()
            save_cfg(cfg)
        except Exception:
            pass

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn file .tex", "", "LaTeX (*.tex);;Tất cả (*.*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                self.ed_input.setPlainText(f.read())
            self.ed_src.setText(path)
        except Exception as e:
            QMessageBox.warning(self, "Lỗi đọc file", str(e))

    # ------------------------------------------------------------------ chạy
    def start(self):
        if self.worker is not None and self.worker.isRunning():
            return
        text = self.ed_input.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "Chưa có nội dung",
                                    "Hãy dán code LaTeX hoặc mở file .tex trước.")
            return
        steps = []
        if self.cb_chuanhoa.isChecked():
            steps.append("chuan_hoa")
        if self.cb_tikz.isChecked():
            steps.append("tikz")
        if self.cb_loigiai.isChecked():
            steps.append("loigiai")
        if not steps:
            QMessageBox.information(self, "Chưa chọn việc",
                                    "Hãy tick ít nhất một việc cần làm.")
            return
        cfg = load_cfg()
        if not provider_keys(cfg):
            pid, _ = active_provider(cfg)
            QMessageBox.warning(
                self, "Chưa có API key",
                "Chức năng này cần API. Bấm '⚙ Cài đặt & API' để nhập key cho %s."
                % PROVIDERS[pid]["name"])
            return

        self.b_start.setEnabled(False)
        self.b_stop.setEnabled(True)
        # mỗi bước dùng 2 nấc: đang chạy (lẻ) và xong (chẵn) -> thấy tiến trình rõ
        self.bar.setRange(0, len(steps) * 2)
        self.bar.setValue(0)
        self.bar.setFormat("Đang chạy... 0/%d" % len(steps))
        self.lb_status.setText("")
        self.ed_output.setPlainText(text)
        self.ed_report.setVisible(False)
        self.ed_report.setPlainText("")
        self._had_warn = False
        self._nsteps = len(steps)

        # dựng khối MẪU TRÌNH BÀY: dò FULL tất cả mẫu (mọi khối) cho AI tự chọn
        try:
            mau_block = mau_prompt_block_all(mau_load())
        except Exception:
            mau_block = ""

        self.worker = LatexBeautifyWorker(
            text, steps, cfg, extra_rules=self.ed_rules.toPlainText(),
            mau_block=mau_block)
        self.worker.step.connect(self._on_step)
        self.worker.partial.connect(self._on_partial)
        self.worker.heartbeat.connect(self._on_heartbeat)
        self.worker.warn.connect(self._on_warn)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def stop(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.lb_status.setText("Đang dừng...")

    def _on_step(self, i, total, name):
        self.bar.setValue((i - 1) * 2)      # vào bước i
        self.bar.setFormat("Bước %d/%d — %s" % (i, total, name))
        self.lb_status.setText("Bước %d/%d: %s..." % (i, total, name))
        self._cur_step = i

    def _on_heartbeat(self, msg):
        self.lb_status.setText(msg)

    def _on_warn(self, msg):
        self.ed_report.setVisible(True)
        old = self.ed_report.toPlainText()
        self.ed_report.setPlainText((old + "\n\n" if old else "") + msg)
        self._had_warn = True

    def _on_partial(self, text):
        self.ed_output.setPlainText(text)
        cur = getattr(self, "_cur_step", 1)
        self.bar.setValue(min(self.bar.maximum(), cur * 2))

    def _on_done(self, text):
        self.ed_output.setPlainText(text)
        self.bar.setValue(self.bar.maximum())
        self.bar.setFormat("Hoàn tất")
        if getattr(self, "_had_warn", False):
            self.lb_status.setText(
                "Xong (%d ký tự) — nhưng CÓ CẢNH BÁO rụng nội dung, "
                "xem khung báo cáo phía trên." % len(text))
        else:
            self.lb_status.setText("Xong. Đã xử lý %d ký tự." % len(text))
        self._finish()

    def _on_failed(self, msg):
        self.bar.setFormat("Dừng")
        self.lb_status.setText(msg)
        if "Đã dừng" not in msg:
            QMessageBox.warning(self, "Không hoàn tất", msg)
        self._finish()

    def _finish(self):
        self.b_start.setEnabled(True)
        self.b_stop.setEnabled(False)
        self.worker = None

    # ------------------------------------------------------------------ xuất
    def copy_result(self):
        text = self.ed_output.toPlainText()
        if not text.strip():
            return
        QApplication.clipboard().setText(text)
        self.lb_status.setText("Đã sao chép kết quả vào clipboard.")

    def save_result(self):
        text = self.ed_output.toPlainText()
        if not text.strip():
            QMessageBox.information(self, "Chưa có kết quả",
                                    "Chưa có nội dung để lưu.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu file .tex", "ket_qua.tex", "LaTeX (*.tex)")
        if not path:
            return
        if not path.lower().endswith(".tex"):
            path += ".tex"
        try:
            export_tex(text, path)
            self.lb_status.setText("Đã lưu: " + path)
        except Exception as e:
            QMessageBox.warning(self, "Lỗi lưu file", str(e))


def media_progress_key(items, cfg, output):
    identities = []
    for item in items:
        if item.get("kind") == "pdf":
            identities.append({"pdf": file_task_key(item["path"], "media-" + output, cfg)})
        else:
            identities.append({"image": item["b64"], "mime": item.get("mime", "image/png")})
    return fingerprint("media-" + output, cfg, json.dumps(identities, sort_keys=True))


class MediaWorker(BaseWorker):
    """Process a mixed queue of images and PDF pages in the displayed order."""
    def __init__(self, cfg, items, output, key, resume=True):
        super().__init__(cfg)
        self.items = json.loads(json.dumps(items))
        self.output, self.key, self.resume = output, key, resume

    @staticmethod
    def merge(results):
        return "\n".join(remove_blank_lines(strip_code_fences(results[k]))
                          for k in sorted(results, key=int))

    def run(self):
        readers, jobs, results = [], [], {}
        total = 0
        try:
            task = "img2latex" if self.output == "tex" else "img2word"
            prompt = build_system_prompt(self.cfg, task)
            self.progress.emit(0, 0, "Đang đọc tài liệu nguồn...")
            for item in self.items:
                if self._stop:
                    raise StopRequested()
                if item.get("kind") == "pdf":
                    pages = split_pdf_pages(item["path"])
                    readers.append(pages)
                    if not len(pages):
                        raise ApiError("PDF không có trang: " + item.get("name", ""))
                    for i in range(len(pages)):
                        jobs.append(("pdf", pages, i, item.get("name", "PDF")))
                else:
                    jobs.append(("image", item, 0, item.get("name", "Ảnh")))
            total = len(jobs)
            if not total:
                raise ApiError("Chưa có tài liệu nguồn.")
            saved = load_progress(self.key) if self.resume else None
            if saved and saved.get("total") == total:
                results = saved["results"]
            if results:
                self.partial.emit(self.merge(results))
            for index, (kind, source, page, name) in enumerate(jobs):
                if self._stop:
                    raise StopRequested()
                if str(index) in results:
                    continue
                self.progress.emit(len(results), total, f"{index + 1}/{total} · {name}")
                if kind == "pdf":
                    part = {"kind": "pdf", "b64": base64.b64encode(source[page]).decode()}
                else:
                    part = {"kind": "image", "b64": source["b64"], "mime": source.get("mime", "image/png")}
                tail = strip_code_fences(results.get(str(index - 1), ""))[-600:]
                instruction = page_instruction(index + 1, total, tail) if kind == "pdf" else image_instruction(index + 1, total, tail)
                text = ai_generate(self.cfg, prompt, [part, {"kind": "text", "text": instruction}],
                                   stop_check=self._stopped,
                                   status_cb=lambda message: self.progress.emit(len(results), total, message))
                if not isinstance(text, str) or not text.strip():
                    raise ApiError("AI trả kết quả rỗng; chưa ghi vào tiến độ.")
                results[str(index)] = text
                save_progress(self.key, {"total": total, "results": results})
                self.partial.emit(self.merge(results))
                self.progress.emit(len(results), total, f"Đã xử lý {len(results)}/{total} phần")
                if index < total - 1:
                    _sleep_interruptible(float(self.cfg.get("wait_between_pages", 6)), self._stopped)
            clear_progress(self.key)
            self.finished_ok.emit(self.merge(results))
        except StopRequested:
            if total:
                save_progress(self.key, {"total": total, "results": results})
            self.stopped.emit(self.merge(results))
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            for reader in readers:
                reader.close()


class MediaConvertPage(ConvertPage):
    def __init__(self, main, output):
        self.output_format = output
        super().__init__(main, "image")

    def _build(self):
        self.task = "img2latex" if self.output_format == "tex" else "img2word"
        self.meta = {"title": "Ảnh, PDF → " + ("LaTeX" if self.output_format == "tex" else "Word"),
                     "input": "media", "output": self.output_format}
        self.img_items = []
        ui_layout.media_page(self)

    def _refresh_img_count(self):
        count = len(self.img_items)
        self.lb_imgcount.setText(f"{count} tệp")
        self.source_stack.setCurrentIndex(1 if count else 0)

    def pick_file(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Thêm ảnh hoặc PDF", "",
            "Ảnh và PDF (*.pdf *.png *.jpg *.jpeg *.webp *.gif *.bmp)")
        self.add_paths(paths)

    def add_paths(self, paths):
        if self.worker is not None and self.worker.isRunning():
            return
        rejected = []
        for path in paths:
            if len(self.img_items) >= self.MAX_IMAGES:
                rejected.append("Danh sách đã đủ 50 tệp.")
                break
            try:
                if not os.path.isfile(path):
                    raise ValueError("Không phải tệp.")
                name = os.path.basename(path)
                if path.lower().endswith(".pdf"):
                    self.img_items.append({"kind": "pdf", "path": os.path.abspath(path), "name": name})
                    self.list_images.addItem(QListWidgetItem(QIcon(raster_svg(svg("pdf", "#3158B9"), 40)), f"{len(self.img_items)}. {name}"))
                else:
                    with open(path, "rb") as source:
                        if not self._add_one_image(source.read(), name, silent=True):
                            raise ValueError("Ảnh không đọc được.")
            except (OSError, ValueError) as exc:
                rejected.append(os.path.basename(path) + ": " + str(exc))
        self._refresh_img_count()
        if rejected:
            QMessageBox.warning(self, "Một số tệp chưa được thêm", "\n".join(rejected[:6]))

    def start(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.img_items:
            QMessageBox.information(self, "Chưa có tài liệu", "Thêm ảnh hoặc PDF trước khi chuyển đổi.")
            return
        self.main.cfg = load_cfg()
        cfg = self.main.cfg
        if not provider_keys(cfg):
            QMessageBox.warning(self, "Chưa kết nối AI", "Nhập key trong Cài đặt & API.")
            return
        try:
            key = media_progress_key(self.img_items, cfg, self.output_format)
            resume = self._ask_resume(key)
            if resume is None:
                return
            self.worker = MediaWorker(cfg, self.img_items, self.output_format, key, resume)
        except Exception as exc:
            QMessageBox.warning(self, "Không đọc được tài liệu", str(exc))
            return
        self.ed_out.clear()
        self.result_full = ""
        for button in (self.add_button, self.paste_button, self.remove_button, self.clear_button):
            button.setEnabled(False)
        self.list_images.setEnabled(False)
        self._launch_convert_worker()

    def _finish_ui(self):
        super()._finish_ui()
        self.list_images.setEnabled(True)
        for button in (self.add_button, self.paste_button, self.remove_button, self.clear_button):
            button.setEnabled(True)


class MathConvertPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = load_cfg()
        self._busy = False
        self.nav_buttons = []
        self.lb_provider = QLabel()
        self.lb_provider.setObjectName("desc")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        self.stack.addWidget(MediaConvertPage(self, "tex"))
        self.stack.addWidget(MediaConvertPage(self, "docx"))
        self.stack.addWidget(ConvertPage(self, "word2latex"))
        self.stack.addWidget(ConvertPage(self, "beautyword"))
        self.stack.addWidget(LatexBeautifyPage(self))
        root.addWidget(self.stack)
        self._refresh_provider_tag()

    def _refresh_provider_tag(self):
        pid, pcfg = active_provider(self.cfg)
        self.lb_provider.setText(PROVIDERS[pid]["name"] + (" · Đã nhập key" if pcfg["api_keys"] else " · Chưa nhập key"))

    def switch_page(self, idx):
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == idx)

    def set_busy(self, busy):
        self._busy = busy

    def open_settings(self):
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply()
            self._refresh_provider_tag()

    def open_rules(self):
        RulesDialog(self.cfg, self).exec()


# ============================================================================
#  TAB 3 — LỌC CÂU HỎI (.tex → lọc → .tex tổng hợp)
# ============================================================================

# ============================================================================
#  TAB "CODE MẪU" — nhập & quản lý mẫu trình bày lời giải
#  Mỗi mẫu: {id, lop, chuong, bai, tu_khoa, code}. Lưu mauloigiai.json.
# ============================================================================
class MauListDialog(QDialog):
    """Cửa sổ riêng: bảng các mẫu đã lưu (Khối|Chương|Bài|Code|Ngày nhập)."""
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setWindowTitle("Các mẫu đã lưu")
        self.resize(900, 480)
        v = QVBoxLayout(self)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(
            ["Khối", "Chương", "Bài", "Code", "Ngày nhập"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self._edit_selected)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.lb = QLabel("")
        row.addWidget(self.lb)
        row.addStretch(1)
        b_edit = QPushButton("✎ Sửa mẫu chọn")
        b_edit.clicked.connect(self._edit_selected)
        b_del = QPushButton("🗑 Xóa dòng đã chọn")
        b_del.clicked.connect(self._delete_selected)
        b_exp = QPushButton("📤 Xuất JSON")
        b_exp.clicked.connect(self.panel._export)
        b_imp = QPushButton("📥 Nhập JSON")
        b_imp.clicked.connect(self._import_reload)
        for b in (b_edit, b_del, b_exp, b_imp):
            row.addWidget(b)
        v.addLayout(row)
        polish(self)

    def reload(self):
        items = self.panel._sorted_items()
        self._rows = items
        self.table.setRowCount(len(items))
        for i, m in enumerate(items):
            code = (m.get("code", "") or "").strip().replace("\n", " ")
            code_short = code[:40] + ("…" if len(code) > 40 else "")
            vals = [str(m.get("lop", "")), m.get("chuong", ""),
                    m.get("bai", ""), code_short, m.get("ngay_nhap", "")]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j == 0:
                    it.setData(Qt.UserRole, m.get("id"))
                self.table.setItem(i, j, it)
        self.lb.setText("Tổng %d mẫu." % len(items))

    def _selected_ids(self):
        ids = []
        for idx in self.table.selectionModel().selectedRows():
            it = self.table.item(idx.row(), 0)
            if it is not None:
                ids.append(it.data(Qt.UserRole))
        return ids

    def _edit_selected(self):
        ids = self._selected_ids()
        if not ids:
            QMessageBox.information(self, "Chưa chọn", "Hãy chọn một mẫu để sửa.")
            return
        mid = ids[0]
        m = next((x for x in self.panel.items if x.get("id") == mid), None)
        if m:
            self.panel._load_into_form(m)
            self.close()

    def _delete_selected(self):
        ids = self._selected_ids()
        if not ids:
            QMessageBox.information(self, "Chưa chọn",
                                    "Hãy chọn một hoặc nhiều dòng để xóa.")
            return
        if QMessageBox.question(
                self, "Xóa mẫu",
                "Xóa %d mẫu đã chọn?" % len(ids)) != QMessageBox.Yes:
            return
        self.panel.delete_ids(ids)
        self.reload()

    def _import_reload(self):
        self.panel._import()
        self.reload()



class MauTrinhBayPanel(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.items = mau_load()
        self.editing_id = None
        self._build()
        self._refresh_list()

    # -------------------------------------------------------------- tiện ích
    def _bl(self):
        return getattr(self.main, "boloc", None)

    def _build(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(12)

        # ---- form nhập (một cột) ----
        right = QVBoxLayout()
        title = QLabel("Nhập / sửa mẫu trình bày")
        title.setStyleSheet("font-size:20px; font-weight:bold;")
        right.addWidget(title)
        desc = QLabel(
            "Mỗi mẫu là một lời giải LaTeX chuẩn cho một dạng bài. Khi bấm nút "
            "③ Lời giải chi tiết (trang Làm đẹp code LaTeX), app lấy mẫu cùng "
            "Khối + Chương để AI trình bày theo đúng phong cách mẫu.")
        desc.setWordWrap(True); desc.setObjectName("desc")
        right.addWidget(desc)

        form = QHBoxLayout()
        # Khối
        cbox = QVBoxLayout()
        cbox.addWidget(QLabel("Khối/Lớp:"))
        self.cb_lop = QComboBox()
        self.cb_lop.addItem("— chọn —", 0)
        for L in (6, 7, 8, 9):
            self.cb_lop.addItem(str(L), L)
        self.cb_lop.currentIndexChanged.connect(self._fill_chuong)
        cbox.addWidget(self.cb_lop)
        form.addLayout(cbox)
        # Chương
        chbox = QVBoxLayout()
        chbox.addWidget(QLabel("Chương:"))
        self.cb_chuong = QComboBox()
        self.cb_chuong.setEditable(True)
        self.cb_chuong.setMinimumWidth(240)
        self.cb_chuong.currentIndexChanged.connect(self._fill_bai)
        chbox.addWidget(self.cb_chuong)
        form.addLayout(chbox, 1)
        # Bài
        bbox = QVBoxLayout()
        bbox.addWidget(QLabel("Bài:"))
        self.cb_bai = QComboBox()
        self.cb_bai.setEditable(True)
        self.cb_bai.setMinimumWidth(240)
        bbox.addWidget(self.cb_bai)
        form.addLayout(bbox, 1)
        right.addLayout(form)

        right.addWidget(QLabel("Từ khóa (cách nhau bởi dấu phẩy, để app khớp bài):"))
        self.ed_kw = QLineEdit()
        self.ed_kw.setPlaceholderText("vd: phương trình, bậc nhất, tìm x")
        right.addWidget(self.ed_kw)

        right.addWidget(QLabel("Code mẫu (lời giải LaTeX hoàn chỉnh — AI sẽ bắt chước phong cách này):"))
        self.ed_code = QPlainTextEdit()
        self.ed_code.setPlaceholderText(
            "\\loigiai{\n\\begin{enumerate}\n\\item ...\\\\\n\\item ...\n"
            "\\end{enumerate}\n}")
        try:
            self.hl = TikzHighlighter(self.ed_code.document())
        except Exception:
            self.hl = None
        right.addWidget(self.ed_code, 1)

        row_b = QHBoxLayout()
        self.b_new = QPushButton("✚ Mẫu mới")
        self.b_new.clicked.connect(self._clear_form)
        self.b_list = QPushButton("📋 Các mẫu đã lưu")
        self.b_list.clicked.connect(self._open_list)
        self.b_save = QPushButton("💾 Lưu mẫu")
        self.b_save.setObjectName("primary")
        self.b_save.clicked.connect(self._save)
        row_b.addWidget(self.b_new)
        row_b.addWidget(self.b_list)
        row_b.addStretch(1)
        row_b.addWidget(self.b_save)
        right.addLayout(row_b)

        self.lb_msg = QLabel("")
        self.lb_msg.setObjectName("status")
        right.addWidget(self.lb_msg)

        root.addLayout(right, 1)

    # -------------------------------------------------------------- xổ chương/bài
    def _fill_chuong(self):
        self.cb_chuong.blockSignals(True)
        self.cb_chuong.clear()
        lop = self.cb_lop.currentData()
        if lop:
            for c in sgk_chuong_list(lop):
                self.cb_chuong.addItem(c)
        self.cb_chuong.setCurrentText("")
        self.cb_chuong.blockSignals(False)
        self._fill_bai()

    def _fill_bai(self):
        self.cb_bai.blockSignals(True)
        self.cb_bai.clear()
        lop = self.cb_lop.currentData()
        chuong = self.cb_chuong.currentText().strip()
        if lop and chuong:
            for b in sgk_bai_list(lop, chuong):
                self.cb_bai.addItem(b)
        self.cb_bai.setCurrentText("")
        self.cb_bai.blockSignals(False)

    # -------------------------------------------------------------- sắp xếp
    def _sorted_items(self):
        """Sắp xếp khối 6→9, trong mỗi khối theo số chương 1→cuối, rồi số bài."""
        def key(m):
            lop = m.get("lop", 0)
            try:
                lop = int(lop)
            except (TypeError, ValueError):
                lop = 99
            ch = m.get("chuong", "") or ""
            mch = re.search(r"Chương\s+(\d+)", ch)
            cso = int(mch.group(1)) if mch else 99
            ba = m.get("bai", "") or ""
            mba = re.search(r"Bài\s+(\d+)", ba)
            bso = int(mba.group(1)) if mba else 99
            # Đại số trước Hình học khi trùng số chương
            pm = sgk_pm_cua_chuong(lop, ch)
            pmk = 0 if pm == "Đại số" else (1 if pm == "Hình học" else 2)
            return (lop, pmk, cso, bso, ba)
        return sorted(self.items, key=key)

    def _refresh_list(self):
        # không còn danh sách nhỏ; chỉ cập nhật nhãn + cửa sổ nếu đang mở
        self.lb_msg.setText("Đang có %d mẫu." % len(self.items))
        dlg = getattr(self, "_list_dlg", None)
        if dlg is not None and dlg.isVisible():
            dlg.reload()

    def _load_into_form(self, m):
        self.editing_id = m.get("id")
        lop = m.get("lop", 0)
        idx = self.cb_lop.findData(lop)
        self.cb_lop.setCurrentIndex(idx if idx >= 0 else 0)
        self.cb_chuong.setCurrentText(m.get("chuong", ""))
        self._fill_bai()
        self.cb_bai.setCurrentText(m.get("bai", ""))
        self.ed_kw.setText(m.get("tu_khoa", ""))
        self.ed_code.setPlainText(m.get("code", ""))
        self.lb_msg.setText("Đang sửa mẫu đã chọn. Bấm 'Lưu mẫu' để cập nhật.")

    def _clear_form(self):
        self.editing_id = None
        self.cb_lop.setCurrentIndex(0)
        self.cb_chuong.setCurrentText("")
        self.cb_bai.setCurrentText("")
        self.ed_kw.clear()
        self.ed_code.setPlainText("")
        self.lb_msg.setText("Đang nhập mẫu mới.")

    def _open_list(self):
        dlg = getattr(self, "_list_dlg", None)
        if dlg is None:
            dlg = MauListDialog(self)
            self._list_dlg = dlg
        dlg.reload()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    # -------------------------------------------------------------- lưu / xóa
    def _save(self):
        lop = self.cb_lop.currentData()
        code = self.ed_code.toPlainText().strip()
        if not lop:
            QMessageBox.information(self, "Thiếu Khối", "Hãy chọn Khối/Lớp.")
            return
        if not code:
            QMessageBox.information(self, "Thiếu Code", "Hãy nhập Code mẫu.")
            return
        rec = {
            "lop": lop,
            "chuong": self.cb_chuong.currentText().strip(),
            "bai": self.cb_bai.currentText().strip(),
            "tu_khoa": self.ed_kw.text().strip(),
            "code": code,
        }
        if self.editing_id:
            for m in self.items:
                if m.get("id") == self.editing_id:
                    m.update(rec)
                    break
        else:
            rec["id"] = uuid.uuid4().hex
            rec["ngay_nhap"] = time.strftime("%Y-%m-%d %H:%M")
            self.items.append(rec)
            self.editing_id = rec["id"]
        mau_save(self.items)
        self._refresh_list()
        self.lb_msg.setText("Đã lưu. Tổng %d mẫu." % len(self.items))

    def delete_ids(self, ids):
        """Xóa nhiều mẫu theo danh sách id (gọi từ cửa sổ danh sách)."""
        ids = set(ids)
        self.items = [x for x in self.items if x.get("id") not in ids]
        mau_save(self.items)
        if self.editing_id in ids:
            self._clear_form()
        self._refresh_list()

    def _export(self):
        if not self.items:
            QMessageBox.information(self, "Chưa có mẫu", "Chưa có mẫu để xuất.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Xuất các mẫu", "mauloigiai.json", "JSON (*.json)")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.items, f, ensure_ascii=False, indent=1)
            self.lb_msg.setText("Đã xuất %d mẫu ra: %s" % (len(self.items), path))
        except Exception as e:
            QMessageBox.warning(self, "Lỗi xuất", str(e))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Nhập mẫu từ file", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError("File không đúng định dạng danh sách mẫu.")
        except Exception as e:
            QMessageBox.warning(self, "Lỗi nhập", str(e))
            return
        have = {m.get("id") for m in self.items}
        added = 0
        for m in data:
            if not isinstance(m, dict):
                continue
            mid = m.get("id") or uuid.uuid4().hex
            if mid in have:
                mid = uuid.uuid4().hex
            m["id"] = mid
            self.items.append(m)
            added += 1
        mau_save(self.items)
        self._refresh_list()
        self.lb_msg.setText("Đã nhập thêm %d mẫu." % added)

    def refresh_after_boloc(self):
        # danh mục chương/bài nay lấy từ SGK_CATALOG (nhúng sẵn), không cần boloc
        pass





# ============================================================================
#  CỬA SỔ CHÍNH — 3 TAB
# ============================================================================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.boloc = BoLoc()
        self.boloc.load()
        self.panel_mc = MathConvertPanel(self)
        self.panel_tz = TikzManagerPanel(self)
        self.panel_mau = MauTrinhBayPanel(self)
        ui_layout.shell(self, ui_api())

    def navigate(self, index):
        self.active_nav = index
        if index < 5:
            self.pages.setCurrentIndex(0)
            self.panel_mc.switch_page(index)
        else:
            self.pages.setCurrentIndex(index - 4)
            if index == 5:
                self.panel_tz.reload_external()
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
        sections = ["Chuyển đổi tài liệu"] * 3 + ["Chuẩn hóa tài liệu"] * 2 + ["Thư viện hình", "Mẫu trình bày"]
        self.breadcrumb.setText(sections[index])

    def _on_tab_changed(self, idx):
        # sang tab TikZ thì cập nhật lại nhãn API (key có thể vừa đổi)
        self.panel_mc.cfg = load_cfg()
        self.panel_mc._refresh_provider_tag()

    def _first_run_hint(self):
        QMessageBox.information(
            self, "Chào mừng đến MathTikzPro — Mr.Huu",
            "Lần đầu sử dụng: ở tab 'MathConvert Pro', bấm nút '⚙ Cài đặt & API' "
            "góc dưới bên trái, chọn nhà cung cấp API (Gemini / Claude / "
            "ChatGPT), dán API key (bấm ➕ để thêm key dự phòng, tối đa 10 "
            "key) rồi bấm '🔌 Kiểm tra kết nối'.\n\n"
            "Key này dùng chung cho cả tab TikZ Manager, chỉ cần nhập một lần.")

    def _active_workers(self):
        candidates = []
        for i in range(self.panel_mc.stack.count()):
            page = self.panel_mc.stack.widget(i)
            candidates.extend(getattr(page, name, None)
                              for name in ("worker", "_docx_reader"))
        tz = self.panel_tz
        candidates.extend(getattr(tz, name, None)
                          for name in ("render_worker", "thumb_worker", "auto_worker", "library_worker"))
        candidates.extend(getattr(tz, "_old_workers", []))
        candidates.extend(self.findChildren(QThread))
        candidates.extend(list(_RUNNING_THREADS))
        active = []
        for worker in candidates:
            if worker is not None and worker not in active:
                try:
                    if worker.isRunning():
                        active.append(worker)
                except RuntimeError:
                    pass  # Qt object already deleted.
        return active

    def closeEvent(self, ev):
        workers = self._active_workers()
        if not workers:
            self._closing = True
            cleanup_render_dirs()
            ev.accept()
            return
        ev.ignore()
        if getattr(self, "_closing", False):
            return
        if QMessageBox.question(
                self, "Đang xử lý",
                "Dừng các tác vụ và thoát khi xử lý nền kết thúc?") != QMessageBox.Yes:
            return
        self._closing = True
        self._closing_workers = workers
        self.setEnabled(False)
        for worker in workers:
            for method in ("request_stop", "stop"):
                callback = getattr(worker, method, None)
                if callable(callback):
                    callback()
                    break
        self._close_timer = QTimer(self)
        self._close_timer.timeout.connect(self._finish_close)
        self._close_timer.start(250)

    def _finish_close(self):
        if any(w.isRunning() for w in self._closing_workers):
            return
        if self._active_workers():
            return
        self._close_timer.stop()
        self.close()


def apply_dark_palette(app):
    """Ép bảng màu TỐI cho toàn ứng dụng, để giao diện không bị trắng khi
    Windows đang ở chế độ Sáng (Light mode)."""
    from PySide6.QtGui import QPalette, QColor
    p = QPalette()
    bg      = QColor("#14161c")   # nền cửa sổ
    base    = QColor("#1d212b")   # nền ô nhập
    alt     = QColor("#1a1e27")
    text    = QColor("#e6e9ef")
    btn     = QColor("#262c38")
    hl      = QColor("#2f3d52")
    disable = QColor("#5b6472")
    p.setColor(QPalette.Window, bg)
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, base)
    p.setColor(QPalette.AlternateBase, alt)
    p.setColor(QPalette.ToolTipBase, QColor("#232937"))
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.PlaceholderText, QColor("#8b93a1"))
    p.setColor(QPalette.Button, btn)
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.BrightText, QColor("#ff6b6b"))
    p.setColor(QPalette.Link, QColor("#5b8def"))
    p.setColor(QPalette.Highlight, hl)
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    for grp in (QPalette.Disabled,):
        p.setColor(grp, QPalette.WindowText, disable)
        p.setColor(grp, QPalette.Text, disable)
        p.setColor(grp, QPalette.ButtonText, disable)
    app.setPalette(p)


def main():
    ensure_dirs()
    migrate_old_data()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    configure_fonts(app)
    app.setWindowIcon(application_icon())
    app.setFont(QFont("Segoe UI", 10))
    apply_dark_palette(app)      # giữ giao diện tối kể cả khi Windows sáng
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


def _run_safely():
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        tb = traceback.format_exc()
        log_path = os.path.join(APP_DIR, "error.log")
        try:
            ensure_dirs()
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("\n" + "=" * 60 + "\n"
                        f"MathTikzPro crash — {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                        f"Python {sys.version}\n\n{tb}")
        except Exception:
            log_path = "(không ghi được file log)"
        _fatal_msgbox(
            "MathTikzPro — lỗi khởi động",
            "Chương trình gặp lỗi và phải dừng.\n\n"
            f"Chi tiết đã ghi vào:\n{log_path}\n\n" + tb[-800:])
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--word-to-pdf-worker":
        from word_bridge import export_job
        export_job(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from diagnostics import run
        sys.exit(run(sys.modules[__name__], sys.argv[2]))
    else:
        _run_safely()
