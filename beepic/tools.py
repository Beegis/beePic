# -*- coding: utf-8 -*-
"""Map tools: point insertion and freehand lasso."""
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.core import QgsGeometry, QgsPointXY, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsMapToolEmitPoint, QgsRubberBand

try:
    from qgis.core import Qgis
    _POLY = Qgis.GeometryType.Polygon
except AttributeError:
    _POLY = QgsWkbTypes.PolygonGeometry


class PointTool(QgsMapToolEmitPoint):
    """Left click = emits the point in map coordinates."""
    def __init__(self, canvas):
        super().__init__(canvas)
        self.setCursor(Qt.CrossCursor)


class LassoTool(QgsMapTool):
    """Freehand drawing of an area (hold the left button down)."""
    finished = pyqtSignal(object)   # QgsGeometry polygon, in the map CRS

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.points = []
        self.drawing = False
        self.rb = QgsRubberBand(canvas, _POLY)
        self.rb.setColor(QColor(230, 57, 70, 220))
        self.rb.setFillColor(QColor(245, 184, 0, 70))
        self.rb.setWidth(2)
        self.setCursor(Qt.CrossCursor)

    def canvasPressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.points = [self.toMapCoordinates(e.pos())]
        self.drawing = True
        self.rb.reset(_POLY)
        self.rb.addPoint(QgsPointXY(self.points[0]), True)

    def canvasMoveEvent(self, e):
        if not self.drawing:
            return
        pt = self.toMapCoordinates(e.pos())
        self.points.append(pt)
        self.rb.addPoint(QgsPointXY(pt), True)

    def canvasReleaseEvent(self, e):
        if not self.drawing or e.button() != Qt.LeftButton:
            return
        self.drawing = False
        pts = [QgsPointXY(p) for p in self.points]
        self.rb.reset(_POLY)
        if len(pts) >= 3:
            g = QgsGeometry.fromPolygonXY([pts])
            if not g.isGeosValid():
                g = g.makeValid()
            self.finished.emit(g)
        self.points = []

    def deactivate(self):
        self.drawing = False
        self.rb.reset(_POLY)
        super().deactivate()
