"""Display-only thumbnail framing. Source images and TikZ are unchanged."""
from functools import lru_cache
from pathlib import Path
from PySide6.QtCore import Qt,QRect,QRectF
from PySide6.QtGui import QImage


def content_image(image):
    if image.isNull():return image
    # Bound work/memory even when the source export is very large.
    image=image.scaled(640,640,Qt.KeepAspectRatio,Qt.SmoothTransformation)
    sample=image.scaled(192,192,Qt.KeepAspectRatio,Qt.SmoothTransformation).convertToFormat(QImage.Format_RGBA8888)
    width,height=sample.width(),sample.height()
    data=bytes(sample.constBits());stride=sample.bytesPerLine()
    corners=[sample.pixelColor(x,y) for x,y in ((0,0),(width-1,0),(0,height-1),(width-1,height-1))]
    transparent=all(c.alpha()<16 for c in corners)
    pale=all(c.alpha()>240 and min(c.red(),c.green(),c.blue())>=230 for c in corners)
    if not transparent and not pale:return image
    background=tuple(sum(getattr(c,channel)() for c in corners)//4 for channel in ('red','green','blue'))
    left,top,right,bottom=width,height,-1,-1
    for y in range(height):
        for x in range(width):
            i=y*stride+x*4
            if data[i+3]>8 and (transparent or max(abs(data[i+j]-background[j]) for j in range(3))>14):
                left=min(left,x);right=max(right,x);top=min(top,y);bottom=max(bottom,y)
    if right<left:return image
    # Conservative padding retains thin lines, arrowheads and antialiased edges.
    sx,sy=image.width()/width,image.height()/height
    x=max(0,int((left-2)*sx));y=max(0,int((top-2)*sy))
    x2=min(image.width(),int((right+3)*sx)+1);y2=min(image.height(),int((bottom+3)*sy)+1)
    return image.copy(QRect(x,y,x2-x,y2-y))


@lru_cache(maxsize=64)
def _load(path,mtime,size):
    return content_image(QImage(path))


def thumbnail_image(path):
    try:
        stat=Path(path).stat()
        return _load(str(path),stat.st_mtime_ns,stat.st_size)
    except OSError:return QImage()


def fitted_rect(source_size,viewport):
    """All destination geometry is in logical coordinates, independent of DPR."""
    if source_size.width()<=0 or source_size.height()<=0:return QRectF()
    scale=min(viewport.width()/source_size.width(),viewport.height()/source_size.height())
    width,height=source_size.width()*scale,source_size.height()*scale
    return QRectF(viewport.center().x()-width/2,viewport.center().y()-height/2,width,height)
