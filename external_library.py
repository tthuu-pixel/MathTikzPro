"""Read-only adapter for MATHTIKZ's exported kho-tikz folder."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import os
import shutil
import unicodedata

DEFAULT_ROOT=r'I:\My Drive\kho-tikz'


def contained_file(root, relative):
    if not isinstance(relative,str) or not relative.strip():return None
    parts=PurePosixPath(relative.replace('\\','/'))
    if parts.is_absolute() or '..' in parts.parts or ':' in relative:
        raise ValueError('Đường dẫn trong danh mục phải nằm trong kho: '+relative)
    target=(root/Path(*parts.parts)).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError('Đường dẫn vượt ra ngoài kho: '+relative)
    return target


def search_text(text):
    value=unicodedata.normalize('NFD',str(text).lower().replace('đ','d'))
    return ''.join(c for c in value if unicodedata.category(c)!='Mn')


def read_folder(folder, extract_deps, stop_check=None, thumbnail_dir=None):
    root=Path(folder)
    raw=json.loads((root/'index.json').read_text(encoding='utf-8-sig'))
    if not isinstance(raw,(list,dict)):raise ValueError('index.json không đúng định dạng danh mục.')
    items=raw if isinstance(raw,list) else raw.get('hinh',raw.get('figures',raw.get('items')))
    if not isinstance(items,list):raise ValueError('index.json không có danh sách hình hợp lệ.')
    macro=root/'macro-chung.tex'
    common=macro.read_text(encoding='utf-8-sig') if macro.is_file() else ''
    figures=[];warnings=[];seen=set()
    for row in items:
        if stop_check and stop_check():raise InterruptedError('Đã dừng đọc kho.')
        try:
            if not isinstance(row,dict):raise ValueError('Mục danh mục không hợp lệ.')
            path=contained_file(root,row.get('ma',''))
            if path is None:raise ValueError('Thiếu đường dẫn mã hình.')
            code=path.read_text(encoding='utf-8-sig')
            if not code.strip():raise ValueError('Tệp mã hình rỗng.')
            identity=str(row.get('id') or row['ma'])
            if identity in seen:raise ValueError('Mã hình trùng trong danh mục.')
            seen.add(identity)
            fid='drive_'+hashlib.sha256((str(root.resolve())+'\0'+identity).encode()).hexdigest()[:24]
            image=contained_file(root,row.get('anh',''))
            pic=contained_file(root,row.get('pic',''))
            if image and thumbnail_dir and image.is_file():
                try:
                    target=Path(thumbnail_dir)/(fid+'.png')
                    stat=image.stat()
                    if not target.is_file() or (target.stat().st_size,target.stat().st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):
                        target.parent.mkdir(parents=True,exist_ok=True)
                        temporary=target.with_suffix('.tmp')
                        try:
                            shutil.copy2(image,temporary)
                            os.replace(temporary,target)
                        finally:
                            temporary.unlink(missing_ok=True)
                except OSError as exc:
                    warnings.append(str(row.get('ten','Hình'))+': chưa tải được ảnh xem trước: '+str(exc))
            grade=str(row.get('khoi','') or '')
            if re.fullmatch(r'\d+',grade):grade='Lớp '+grade
            metadata=' '.join(str(row.get(k,'') or '') for k in ('ten','nhom','chuDe','tuKhoa','moTa','tenPic'))
            figures.append({'id':fid,'name':str(row.get('ten') or path.stem),'lop':grade,
                'loai':'Thực tế' if row.get('loai')=='thuc-te' else 'Hình học',
                'dang':str(row.get('chuDe') or row.get('nhom') or ''),
                'tenbai':str(row.get('chuDe') or ''),'code':code,
                'deps':'\n'.join(x for x in (common,extract_deps(code)) if x.strip()),
                'source':str(path),'created':str(row.get('capNhat') or ''),
                'chu_de':str(row.get('chuDe') or ''),'tu_khoa':str(row.get('tuKhoa') or ''),'mo_ta':str(row.get('moTa') or ''),'nhom':str(row.get('nhom') or ''),
                '_external':True,'_root':str(root),'_source_image':str(image) if image else '',
                '_pic_file':str(pic) if pic else '','_pic_name':row.get('tenPic',''),
                '_bounds':row.get('khung'),'_search':search_text(metadata)})
        except (OSError,ValueError,KeyError,TypeError) as exc:
            warnings.append(str(row.get('ten','Hình'))+': '+str(exc) if isinstance(row,dict) else str(exc))
    if items and not figures:raise ValueError('Chưa đọc được mã hình trong kho. '+(warnings[0] if warnings else ''))
    return figures,warnings
