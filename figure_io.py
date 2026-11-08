"""Portable figure exports; no credentials or machine paths in archives."""
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

FIELDS=('name','loai','lop','chu_de','tu_khoa','mo_ta','nhom')


def atomic_bytes(path,data):
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    handle,name=tempfile.mkstemp(prefix='.figure-',dir=target.parent)
    try:
        with os.fdopen(handle,'wb') as stream:stream.write(data)
        os.replace(name,target)
    finally:
        if os.path.exists(name):os.unlink(name)


def archive_bytes(fig,preview=None):
    output=io.BytesIO()
    metadata={key:fig.get(key,'') for key in FIELDS}
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('figure.tex',fig.get('code',''))
        archive.writestr('macro.tex',fig.get('deps',''))
        archive.writestr('metadata.json',json.dumps(metadata,ensure_ascii=False,indent=2))
        if preview:archive.writestr('preview.png',preview)
    return output.getvalue()
