# -*- coding: utf-8 -*-
"""beePic layer symbology (rules by source and color)."""
import os

from qgis.core import (QgsMarkerSymbol, QgsSvgMarkerSymbolLayer, QgsSymbolLayer,
                       QgsProperty, QgsRuleBasedRenderer)

COLORS = {"blue": "#1f6feb", "green": "#2da44e", "yellow": "#f2cc0c",
          "orange": "#fb8500", "red": "#e63946", "purple": "#8e44ad"}

EYE_SIZE = 8.0      # mm
CONE_SIZE = 26.0    # mm (the cone length is about 47% of this value)


def _angle_prop():
    try:
        return QgsSymbolLayer.Property.Angle
    except AttributeError:
        return QgsSymbolLayer.PropertyAngle


def _svg_layer(path, size):
    lyr = QgsSvgMarkerSymbolLayer(path)
    lyr.setSize(size)
    lyr.setSizeUnit(_mm())
    return lyr


def _mm():
    try:
        from qgis.core import Qgis
        return Qgis.RenderUnit.Millimeters
    except AttributeError:
        from qgis.core import QgsUnitTypes
        return QgsUnitTypes.RenderMillimeters


def _eye_symbol(path, size=EYE_SIZE):
    return QgsMarkerSymbol([_svg_layer(path, size)])


def _cone_symbol(sym_dir, color):
    cone = _svg_layer(os.path.join(sym_dir, "cone_%s.svg" % color), CONE_SIZE)
    cone.setDataDefinedProperty(_angle_prop(), QgsProperty.fromField("azimuth"))
    eye = _svg_layer(os.path.join(sym_dir, "eye_plain.svg"), EYE_SIZE * 0.85)
    return QgsMarkerSymbol([cone, eye])


def apply_style(layer, plugin_dir):
    sd = os.path.join(plugin_dir, "symbols")
    root = QgsRuleBasedRenderer.Rule(None)

    def add(symbol, expr, label):
        root.appendChild(QgsRuleBasedRenderer.Rule(symbol, 0, 0, expr, label))

    add(_eye_symbol(os.path.join(sd, "eye_map.svg"), EYE_SIZE * 1.3),
        "\"source\" = 'EXIF'", "Georeferenced photo (EXIF)")
    add(_eye_symbol(os.path.join(sd, "eye_sat.svg"), EYE_SIZE * 1.3),
        "\"source\" = 'GPX'", "Synchronized photo (GPX)")
    for name in COLORS:
        add(_cone_symbol(sd, name),
            "\"source\" = 'MANUAL' AND \"color\" = '%s'" % name,
            "Manually added photo (%s)" % name)
    add(_eye_symbol(os.path.join(sd, "eye_plain.svg")), "ELSE", "Other")
    layer.setRenderer(QgsRuleBasedRenderer(root))
    layer.triggerRepaint()
