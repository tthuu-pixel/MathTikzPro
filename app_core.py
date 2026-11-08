"""Pure helpers shared by conversion, filtering and rendering."""
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import re


def mask_tex_comments(text):
    """Keep offsets/newlines stable while hiding TeX comments and verbatim."""
    chars = list(text)
    i = 0
    while i < len(text):
        if text.startswith(r'\verb', i):
            j = i + 5
            if j < len(text) and text[j] == '*':
                j += 1
            if j < len(text) and not text[j].isalpha() and not text[j].isspace():
                end = text.find(text[j], j + 1)
                if end >= 0:
                    chars[i:end + 1] = ' ' * (end + 1 - i)
                    i = end + 1
                    continue
        if text.startswith('\\', i):
            i += 2
            continue
        if text[i] == '%':
            end = text.find('\n', i)
            end = len(text) if end < 0 else end
            chars[i:end] = ' ' * (end - i)
            i = end
            continue
        i += 1
    masked = ''.join(chars)
    pattern = re.compile(r'\\begin\{(verbatim\*?|lstlisting|minted|comment)\}.*?\\end\{\1\}', re.S)
    return pattern.sub(lambda m: ''.join('\n' if c == '\n' else ' ' for c in m[0]), masked)


def structured_chunks(text, limit):
    """Split at safe line boundaries; never split an open group/environment/math."""
    limit = max(1, int(limit))
    masked = mask_tex_comments(text)
    envs, braces, math = [], 0, ''
    safe, pos = [0], 0
    token = re.compile(r'\\(?:begin|end)\{([^}]+)\}|\\\[|\\\]|\\\(|\\\)|\\.|\$\$|\$|[{}]')
    for line in masked.splitlines(keepends=True):
        for m in token.finditer(line):
            value = m[0]
            if value.startswith(r'\begin{'):
                if m[1] != 'document':
                    envs.append(m[1])
            elif value.startswith(r'\end{'):
                if envs and envs[-1] == m[1]:
                    envs.pop()
            elif value == '{':
                braces += 1
            elif value == '}':
                braces = max(0, braces - 1)
            elif value in ('$', '$$'):
                math = '' if math == value else (value if not math else math)
            elif value in (r'\[', r'\('):
                math = value
            elif value in (r'\]', r'\)'):
                if math == (r'\[' if value == r'\]' else r'\('):
                    math = ''
        pos += len(line)
        if not envs and not braces and not math:
            safe.append(pos)
    if safe[-1] != len(text):
        safe.append(len(text))
    chunks, start, last = [], 0, 0
    for end in safe[1:]:
        if end - start > limit and last > start:
            chunks.append(text[start:last])
            start = last
        last = end
    if start < len(text):
        chunks.append(text[start:])
    return chunks or ['']


def fingerprint(task, cfg, content):
    clean = {k: v for k, v in cfg.items() if k != 'providers'}
    pid = cfg.get('provider', 'gemini')
    provider = cfg.get('providers', {}).get(pid, {})
    clean['active_provider'] = {k: v for k, v in provider.items()
                                if 'key' not in k.lower()}
    h = hashlib.sha256(json.dumps([2, task, clean], sort_keys=True,
                                  ensure_ascii=False).encode('utf-8'))
    h.update(content if isinstance(content, bytes) else content.encode('utf-8'))
    return h.hexdigest()[:40]


def natural_page_key(path):
    return [int(x) if x.isdigit() else x.lower()
            for x in re.split(r'(\d+)', os.path.basename(path))]


def parse_boolean(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ('true', 'false'):
        return value.strip().lower() == 'true'
    raise ValueError('match phải là true hoặc false')


class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]


def protect_keys(keys, decrypt=False):
    """DPAPI encrypts keys for this Windows user; never silently fall back to clear text."""
    if os.name != 'nt':
        raise OSError('Kho khóa mã hóa này yêu cầu Windows.')
    raw = base64.b64decode(keys, validate=True) if decrypt else json.dumps(keys).encode()
    buffer = ctypes.create_string_buffer(raw)
    source = _Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = _Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    func.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    func.restype = wintypes.BOOL
    if not func(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        result = ctypes.string_at(target.pbData, target.cbData)
        return json.loads(result) if decrypt else base64.b64encode(result).decode('ascii')
    finally:
        kernel.LocalFree(target.pbData)
