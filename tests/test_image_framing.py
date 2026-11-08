import unittest
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QImage,QPainter,QColor
from image_geometry import content_image,fitted_rect


class ImageFramingTests(unittest.TestCase):
    def source(self,transparent=False):
        image=QImage(400,400,QImage.Format_ARGB32)
        image.fill(Qt.transparent if transparent else Qt.white)
        painter=QPainter(image);painter.fillRect(220,30,100,120,QColor('red'));painter.end()
        return image

    def test_blank_margins_removed_for_white_and_transparent_exports(self):
        for transparent in (False,True):
            image=self.source(transparent)
            prepared=content_image(image)
            self.assertLess(prepared.width(),220);self.assertLess(prepared.height(),240)
            self.assertEqual((image.width(),image.height()),(400,400))

    def test_explicit_target_centers_actual_image_at_windows_display_scales(self):
        for dpr in (1,1.25,1.5,2):
            source=self.source();source.setDevicePixelRatio(dpr)
            prepared=content_image(source)
            viewport=QRectF(10,49,280,190)
            target=fitted_rect(prepared.size(),viewport)
            frame=QImage(300,250,QImage.Format_ARGB32);frame.fill(Qt.white)
            painter=QPainter(frame);painter.drawImage(target,prepared,QRectF(prepared.rect()));painter.end()
            pixels=[(x,y) for y in range(250) for x in range(300)
                    if frame.pixelColor(x,y).red()>200 and frame.pixelColor(x,y).green()<50]
            left,right=min(x for x,y in pixels),max(x for x,y in pixels)
            top,bottom=min(y for x,y in pixels),max(y for x,y in pixels)
            self.assertAlmostEqual((left+right)/2,viewport.center().x(),delta=3)
            self.assertAlmostEqual((top+bottom)/2,viewport.center().y(),delta=3)
            self.assertGreater(bottom-top,160)
            self.assertGreaterEqual(top,49)

    def test_blank_and_photographic_backgrounds_remain_valid(self):
        for color in ('white','black','#2465A0'):
            image=QImage(100,80,QImage.Format_RGB32);image.fill(QColor(color))
            prepared=content_image(image)
            self.assertFalse(prepared.isNull())
            self.assertAlmostEqual(prepared.width()/prepared.height(),1.25,places=2)


if __name__=='__main__':unittest.main()
