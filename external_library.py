"""Read and write the kho-tikz folder (format first exported by the MATHTIKZ web app)."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import os
import shutil
import unicodedata
import uuid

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
                '_external':True,'_root':str(root),'_row_id':identity,'_source_image':str(image) if image else '',
                '_pic_file':str(pic) if pic else '','_pic_name':row.get('tenPic',''),
                '_bounds':row.get('khung'),'_search':search_text(metadata)})
        except (OSError,ValueError,KeyError,TypeError) as exc:
            warnings.append(str(row.get('ten','Hình'))+': '+str(exc) if isinstance(row,dict) else str(exc))
    if items and not figures:raise ValueError('Chưa đọc được mã hình trong kho. '+(warnings[0] if warnings else ''))
    return figures,warnings


# ---------------------------------------------------------------------------
# Writing back into kho-tikz. Paths, pic definitions and bounds follow the
# rules the MATHTIKZ web export used, so the folder keeps one format.
# ---------------------------------------------------------------------------
INDEX_VERSION=1
_RESERVED_PICS={'angle','code','pic','pics','scope','node','coordinate'}


def slug(text,limit=50):
    return re.sub(r'[^a-z0-9]+','-',search_text(text)).strip('-')[:limit]


def tikz_block(source):
    """The single tikzpicture block of a figure, ignoring commented-out text."""
    clean=re.sub(r'(^|[^\\])%[^\r\n]*',lambda m:m.group(1)+' '*(len(m.group(0))-len(m.group(1))),source,flags=re.M)
    found=list(re.finditer(r'\\begin\{tikzpicture\}[\s\S]*?\\end\{tikzpicture\}',clean))
    if len(found)!=1:raise ValueError('Mỗi hình cần đúng một khối tikzpicture.')
    return source[found[0].start():found[0].end()]


def split_picture(source):
    pure=tikz_block(source);i=re.match(r'\\begin\{tikzpicture\}\s*',pure).end();opts=''
    if pure[i:i+1]=='[':
        depth,j=1,i+1
        while j<len(pure) and depth:
            depth+={'[':1,']':-1}.get(pure[j],0);j+=1
        opts=pure[i+1:j-1].strip();i=j
    end=pure.rfind('\\end{tikzpicture}')
    return opts,re.sub(r'^\s*\n','',pure[i:end],count=1).rstrip()


def pic_name(title,used):
    base=re.sub(r'[^a-z0-9]+','',search_text(title))[:24] or 'hinh'
    if base[0].isdigit():base='h'+base
    if base in _RESERVED_PICS:base='mau'+base
    name,n=base,2
    while name in used:name=base+str(n);n+=1
    used.add(name);return name


def pic_definition(name,source):
    opts,body=split_picture(source)
    options='name prefix='+name+'-'+(','+opts.replace('#','##') if opts else '')
    return '\\tikzset{'+name+'/.pic={\\begin{scope}['+options+']\n'+body.replace('#','##')+'\n\\end{scope}}}'


def picture_bounds(source):
    opts,body=split_picture(source)
    scale=re.search(r'(?:^|,)\s*scale\s*=\s*([0-9.]+)',opts)
    k=float(scale.group(1)) if scale else 1.0
    points=re.findall(r'\(\s*(-?\d*\.?\d+)\s*(?:cm)?\s*,\s*(-?\d*\.?\d+)\s*(?:cm)?\s*\)',body)
    if not points:return None
    xs=[float(x)*k for x,_ in points];ys=[float(y)*k for _,y in points]
    r=lambda v:round(v,1)
    return {'xmin':r(min(xs)),'xmax':r(max(xs)),'ymin':r(min(ys)),'ymax':r(max(ys))}


def _atomic_write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.tmp')
    try:
        temporary.write_bytes(data if isinstance(data,bytes) else data.encode('utf-8'))
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def now_stamp():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')


def read_index(folder):
    """(raw index, list of rows); a missing index starts an empty kho."""
    path=Path(folder)/'index.json'
    if not path.is_file():return {'phienBan':INDEX_VERSION,'hinh':[]},[]
    raw=json.loads(path.read_text(encoding='utf-8-sig'))
    rows=raw if isinstance(raw,list) else raw.get('hinh',raw.get('figures',raw.get('items')))
    if not isinstance(rows,list):raise ValueError('index.json không có danh sách hình hợp lệ.')
    return raw,rows


def write_figures(folder,figures,thumbnail_dir=None):
    """Write local figures into kho-tikz and return {local id: row id}.

    Each figure is a dict as the app stores it; ``_row_id`` names the kho row it
    replaces (a Drive figure edited in the app), otherwise a new row is added.
    Files of other rows and unknown fields are kept; index.json is replaced last.
    """
    root=Path(folder)
    if not root.is_dir():raise ValueError('Không tìm thấy thư mục kho: '+str(root))
    raw,rows=read_index(root)
    by_id={str(r.get('id') or r.get('ma')):r for r in rows if isinstance(r,dict)}
    used_pics={r.get('tenPic') for r in rows if isinstance(r,dict) and r.get('tenPic')}
    if (root/'pic').is_dir():used_pics|={p.stem for p in (root/'pic').glob('*.tex')}  # never overwrite a file on disk
    used_paths={str(r.get('ma','')).lower() for r in rows if isinstance(r,dict)}
    common=(root/'macro-chung.tex').read_text(encoding='utf-8-sig') if (root/'macro-chung.tex').is_file() else ''
    written={}
    for fig in figures:
        code=str(fig.get('code','')).replace('\r','').strip()
        if not code:continue
        row_id=fig.get('_row_id') or uuid.uuid4().hex[:20]
        old=by_id.get(row_id)
        row=dict(old) if old else {'id':row_id}
        name=str(fig.get('name') or 'Hình')
        group=str(fig.get('nhom') or '')
        if old and old.get('ma'):
            ma=old['ma']
        else:
            folder_name=slug(group) or 'nhom' if group else 'chua-nhom'
            stem=(slug(name) or 'hinh')+'-'+row_id[:8]
            while ('hinh/'+folder_name+'/'+stem+'.tex').lower() in used_paths:stem+='x'
            ma='hinh/'+folder_name+'/'+stem+'.tex';used_paths.add(ma.lower())
        anh='anh/'+ma[len('hinh/'):-len('.tex')]+'.png' if ma.startswith('hinh/') else ma[:-4]+'.png'
        extra='\n'.join(line for line in str(fig.get('deps') or '').replace('\r','').splitlines()
                       if line.strip() and line.strip() not in code and line.strip() not in common)
        source=(extra+'\n' if extra else '')+code
        try:
            name_pic=old.get('tenPic') if old and old.get('tenPic') else pic_name(name,used_pics)
            definition=pic_definition(name_pic,source);bounds=picture_bounds(source)
        except (ValueError,AttributeError):
            name_pic,definition,bounds='','',None
        grade=re.search(r'\d+',str(fig.get('lop') or ''))
        row.update({'id':row_id,'ten':name,'nhom':group,
            'loai':'thuc-te' if fig.get('loai')=='Thực tế' else 'toan-co-ban',
            'khoi':grade.group() if grade else '','chuDe':str(fig.get('chu_de') or fig.get('tenbai') or ''),
            'tuKhoa':str(fig.get('tu_khoa') or ''),'moTa':str(fig.get('mo_ta') or ''),
            'tenPic':name_pic if definition else '','khung':bounds,'ma':ma,
            'pic':'pic/'+name_pic+'.tex' if definition else '','capNhat':now_stamp()})
        old_file=contained_file(root,ma)
        old_code=old_file.read_text(encoding='utf-8-sig').strip() if old and old_file.is_file() else None
        _atomic_write(old_file,source+'\n')
        if definition:_atomic_write(contained_file(root,row['pic']),definition+'\n')
        thumb=Path(thumbnail_dir)/(str(fig.get('id'))+'.png') if thumbnail_dir else None
        if thumb is not None and thumb.is_file():
            _atomic_write(contained_file(root,anh),thumb.read_bytes());row['anh']=anh
        elif old_code!=source.strip():
            row['anh']=''  # the old picture no longer matches the code
        if old:rows[rows.index(old)]=row
        else:rows.append(row)
        by_id[row_id]=row;written[fig.get('id')]=row_id
    if isinstance(raw,dict):
        raw=dict(raw);raw['hinh']=rows;raw['soHinh']=len(rows);raw['xuatLuc']=now_stamp();raw.setdefault('phienBan',INDEX_VERSION)
    else:raw=rows
    _atomic_write(root/'index.json',json.dumps(raw,ensure_ascii=False,indent=1))
    return written


def broken_rows(folder):
    """Rows of index.json whose code file (``ma``) no longer exists, e.g. deleted by hand in Drive."""
    root=Path(folder)
    _raw,rows=read_index(root)
    broken=[]
    for row in rows:
        if not isinstance(row,dict):continue
        try:
            path=contained_file(root,row.get('ma',''))
        except ValueError:
            continue
        if path is None or not path.is_file():broken.append(row)
    return broken


def prune_broken(folder,remove_ids=None):
    """Drop rows whose code file is gone, with their pic/anh files; return the removed rows.

    Only rows that are still broken now are touched; ``remove_ids`` limits it to rows the
    user confirmed. A file still used by another row is kept. index.json is replaced last."""
    root=Path(folder)
    if not (root/'hinh').is_dir():raise ValueError('Không thấy thư mục hinh trong kho, chưa dọn để tránh xóa nhầm: '+str(root))
    raw,rows=read_index(root)
    current=broken_rows(root);keys={str(r.get('id') or r.get('ma')) for r in current}
    if remove_ids is not None:keys&={str(k) for k in remove_ids}
    removed=[r for r in rows if isinstance(r,dict) and str(r.get('id') or r.get('ma')) in keys]
    kept=[r for r in rows if not (isinstance(r,dict) and str(r.get('id') or r.get('ma')) in keys)]
    if not removed:return []
    if not kept and rows:raise ValueError('Mọi mục trong kho đều thiếu tệp mã. Kiểm tra Google Drive đã đồng bộ chưa; chưa dọn gì.')
    still_used={str(r.get(k,'')).lower() for r in kept if isinstance(r,dict) for k in ('pic','anh','ma')}
    if isinstance(raw,dict):
        raw=dict(raw);raw['hinh']=kept;raw['soHinh']=len(kept);raw['xuatLuc']=now_stamp()
    else:raw=kept
    _atomic_write(root/'index.json',json.dumps(raw,ensure_ascii=False,indent=1))
    for row in removed:
        for key in ('pic','anh'):
            relative=str(row.get(key) or '')
            if not relative or relative.lower() in still_used:continue
            try:
                target=contained_file(root,relative)
                if target is not None and target.is_file():target.unlink()
            except (OSError,ValueError):
                pass
    return removed
