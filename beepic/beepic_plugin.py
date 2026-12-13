# -*- coding: utf-8 -*-
"""beePic – georeferenced photos in a point layer for QGIS 3.40."""
import hashlib
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

from qgis.PyQt.QtCore import Qt, QVariant, QFileInfo, QSettings
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QMessageBox, QInputDialog, QApplication, QDialog, QCheckBox
from qgis.core import (Qgis, QgsProject, QgsVectorLayer, QgsField, QgsFeature, QgsGeometry, QgsPointXY,
                       QgsVectorFileWriter, QgsCoordinateTransform, QgsCoordinateReferenceSystem,
                       QgsFeatureRequest, QgsRectangle, QgsLineSymbol, QgsDistanceArea)

from .dialogs import PhotoSourceDialog, WarningTableDialog, AddPhotoDialog, PhotoViewer
from .exif_utils import read_exif, photo_datetime
from .gpx_utils import load_gpx, load_lines
from .styling import apply_style
from .table_dialog import PhotoTableDialog
from .tools import PointTool, LassoTool

PROP = "beepic/layer"
FIELD_DEFS = [("photo_id", QVariant.Int), ("title", QVariant.String), ("author", QVariant.String),
              ("date_time", QVariant.String), ("elevation", QVariant.Double), ("azimuth", QVariant.Double),
              ("dip", QVariant.Double), ("color", QVariant.String), ("source", QVariant.String),
              ("file", QVariant.String), ("original", QVariant.String), ("note", QVariant.String)]
# field names / values used by beePic 1.0-1.2 (Italian) -> migrated automatically
OLD_FIELDS = {"foto_id": "photo_id", "titolo": "title", "autore": "author", "data_ora": "date_time",
              "quota": "elevation", "colore": "color", "fonte": "source", "orig": "original", "nota": "note"}
OLD_GPX_FIELDS = {"nome": "name", "n_punti": "n_points", "inizio_utc": "start_utc", "fine_utc": "end_utc",
                  "orig": "original"}
OLD_COLORS = {"blu": "blue", "verde": "green", "giallo": "yellow", "arancione": "orange",
              "rosso": "red", "viola": "purple"}
GPX_PROP = "beepic/gpxlayer"
GPX_FIELDS = [("name", QVariant.String), ("file", QVariant.String), ("original", QVariant.String),
              ("n_points", QVariant.Int), ("start_utc", QVariant.String), ("end_utc", QVariant.String),
              ("km", QVariant.Double)]
WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")


def ask_yes_no(parent, title, text):
    box = QMessageBox(QMessageBox.Question, title, text, QMessageBox.Yes | QMessageBox.No, parent)
    box.button(QMessageBox.Yes).setText("Yes")
    box.button(QMessageBox.No).setText("No")
    return box.exec_() == QMessageBox.Yes


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_file(src, dest_dir):
    """Copy the file into dest_dir avoiding name clashes. Returns the path of the copy."""
    os.makedirs(dest_dir, exist_ok=True)
    name = os.path.basename(src)
    dst = os.path.join(dest_dir, name)
    if os.path.abspath(src) == os.path.abspath(dst):
        return dst
    base, ext = os.path.splitext(name)
    n = 1
    while os.path.exists(dst):
        if os.path.getsize(dst) == os.path.getsize(src) and _md5(dst) == _md5(src):
            return dst
        dst = os.path.join(dest_dir, "%s_%d%s" % (base, n, ext))
        n += 1
    shutil.copy2(src, dst)
    return dst


copy_photo = copy_file


def play_shutter(path):
    """Camera shutter sound."""
    try:
        if sys.platform.startswith("win"):
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        if sys.platform == "darwin":
            subprocess.Popen(["afplay", path])
            return
        try:
            from qgis.PyQt.QtMultimedia import QSound
            play_shutter._s = QSound(path)
            play_shutter._s.play()
            return
        except Exception:
            pass
        for prog in ("paplay", "aplay"):
            if shutil.which(prog):
                subprocess.Popen([prog, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
    except Exception:
        pass
    QApplication.beep()


class BeePicPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.plugin_dir = os.path.dirname(__file__)
        self.actions = []
        self.toolbar = None
        self._migrated = set()
        self.point_tool = None
        self.show_tool = None
        self.erase_tool = None
        self.lasso_tool = None

    # ------------------------------------------------------------ GUI
    def _icon(self, name):
        return QIcon(os.path.join(self.plugin_dir, "icons", name))

    def _action(self, icon, text, slot, checkable=False):
        a = QAction(self._icon(icon), text, self.iface.mainWindow())
        a.setToolTip(text)
        a.setCheckable(checkable)
        a.triggered.connect(slot)
        self.toolbar.addAction(a)
        self.iface.addPluginToMenu("&beePic", a)
        self.actions.append(a)
        return a

    def initGui(self):
        self.toolbar = self.iface.addToolBar("beePic")
        self.toolbar.setObjectName("beePicToolbar")
        self._action("new_layer.svg", "Create new beePic layer", self.create_layer)
        self._action("import_exif.svg", "Import georeferenced photos (EXIF)", self.import_exif)
        self._action("sync_gpx.svg", "Synchronize photos by date/time (GPX track)", self.import_gpx)
        self.act_add = self._action("add_photo.svg", "Add photo (click on the map)", self.start_add, True)
        self.act_show = self._action("show_photo.svg", "Show photo (selected or clicked on the map)",
                                     self.start_show, True)
        self.act_table = self._action("table_lasso.svg",
                                      "Photo table (draw a freehand area)", self.start_lasso, True)
        self.act_erase = self._action("eraser.svg", "Eraser: delete a photo point (click on the map)",
                                      self.start_erase, True)
        self.erase_tool = PointTool(self.canvas)
        self.erase_tool.setAction(self.act_erase)
        self.erase_tool.canvasClicked.connect(self.on_erase_click)
        self.point_tool = PointTool(self.canvas)
        self.point_tool.setAction(self.act_add)
        self.point_tool.canvasClicked.connect(self.on_map_click)
        self.show_tool = PointTool(self.canvas)
        self.show_tool.setAction(self.act_show)
        self.show_tool.canvasClicked.connect(self.on_show_click)
        self.lasso_tool = LassoTool(self.canvas)
        self.lasso_tool.setAction(self.act_table)
        self.lasso_tool.finished.connect(self.on_lasso)
        QgsProject.instance().readProject.connect(self._migrate_all)
        self._migrate_all()

    def unload(self):
        try:
            QgsProject.instance().readProject.disconnect(self._migrate_all)
        except Exception:
            pass
        for a in self.actions:
            self.iface.removePluginMenu("&beePic", a)
        if self.toolbar:
            del self.toolbar
        self.actions = []
        for t in (self.point_tool, self.show_tool, self.erase_tool, self.lasso_tool):
            if t and self.canvas.mapTool() is t:
                self.canvas.unsetMapTool(t)

    def msg(self, text, level=Qgis.Info, secs=6):
        self.iface.messageBar().pushMessage("beePic", text, level=level, duration=secs)

    # ------------------------------------------------------------ layer
    @staticmethod
    def project_dir():
        return QgsProject.instance().homePath()

    def find_layers(self):
        return [l for l in QgsProject.instance().mapLayers().values()
                if isinstance(l, QgsVectorLayer) and l.customProperty(PROP)]

    def target_layer(self):
        layer = self._choose_layer()
        if layer is not None:
            self._migrate(layer, OLD_FIELDS, True)
        return layer

    def _choose_layer(self):
        layers = self.find_layers()
        active = self.iface.activeLayer()
        if active in layers:
            return active
        if not layers:
            QMessageBox.warning(self.iface.mainWindow(), "beePic",
                                "No beePic layer in the project.\nFirst use «Create new beePic layer».")
            return None
        if len(layers) == 1:
            return layers[0]
        names = [l.name() for l in layers]
        name, ok = QInputDialog.getItem(self.iface.mainWindow(), "beePic", "beePic layer to use:", names, 0, False)
        return layers[names.index(name)] if ok else None

    def layer_dir(self, layer):
        """The layer's «beepic» folder (the one containing the .gpkg file)."""
        src = layer.source().split("|")[0]
        return os.path.dirname(src)

    def resolve(self, layer, rel):
        """Absolute path of a photo from the value of the «file» field."""
        rel = str(rel or "")
        if os.path.isabs(rel):
            return rel
        p = os.path.normpath(os.path.join(self.project_dir(), rel))
        if os.path.exists(p):
            return p
        return os.path.join(self.layer_dir(layer), os.path.basename(rel))

    def _ensure_saved(self):
        prj = QgsProject.instance()
        if prj.fileName():
            return True
        if not ask_yes_no(self.iface.mainWindow(), "beePic",
                          "The project has not been saved yet.\n"
                          "The beePic folders are created next to the .qgz file: save it now?"):
            return False
        self.iface.actionSaveProjectAs().trigger()
        return bool(prj.fileName())

    def find_gpx_layers(self):
        return [l for l in QgsProject.instance().mapLayers().values()
                if isinstance(l, QgsVectorLayer) and l.customProperty(GPX_PROP)]

    def pick_gpx_layer(self):
        lyr = self._choose_gpx_layer()
        if lyr is not None:
            self._migrate(lyr, OLD_GPX_FIELDS, False)
        return lyr

    def _choose_gpx_layer(self):
        layers = self.find_gpx_layers()
        if not layers:
            return None
        if len(layers) == 1:
            return layers[0]
        names = [l.name() for l in layers]
        name, ok = QInputDialog.getItem(self.iface.mainWindow(), "beePic", "GPX layer to use:", names, 0, False)
        return layers[names.index(name)] if ok else None

    def create_layer(self):
        prj = QgsProject.instance()
        win = self.iface.mainWindow()
        if not self._ensure_saved():
            return
        folder = os.path.join(QFileInfo(prj.fileName()).absolutePath(), "beepic")
        os.makedirs(folder, exist_ok=True)
        gpkg = os.path.join(folder, "beepic.gpkg")
        if os.path.exists(gpkg):
            if not ask_yes_no(win, "beePic", "A beePic layer already exists in the «beepic» folder.\n"
                              "Load the existing one?"):
                return
        else:
            mem = QgsVectorLayer("Point?crs=EPSG:4326", "beePic", "memory")
            mem.dataProvider().addAttributes([QgsField(n, t) for n, t in FIELD_DEFS])
            mem.updateFields()
            opts = QgsVectorFileWriter.SaveVectorOptions()
            opts.driverName = "GPKG"
            opts.layerName = "beePic"
            opts.fileEncoding = "UTF-8"
            res = QgsVectorFileWriter.writeAsVectorFormatV3(mem, gpkg, prj.transformContext(), opts)
            if res[0] != QgsVectorFileWriter.NoError:
                QMessageBox.critical(win, "beePic", "Unable to create the layer:\n%s" % res[1])
                return
        layer = QgsVectorLayer("%s|layername=beePic" % gpkg, "beePic", "ogr")
        if not layer.isValid():
            QMessageBox.critical(win, "beePic", "The beePic layer is not valid:\n%s" % gpkg)
            return
        layer.setCustomProperty(PROP, True)
        apply_style(layer, self.plugin_dir)
        prj.addMapLayer(layer)
        self.iface.setActiveLayer(layer)
        self.msg("beePic layer ready. Photos will be copied to: %s" % folder, Qgis.Success)

    # ------------------------------------------------------------ migration of old layers
    def _migrate_all(self, *_args):
        for lyr in self.find_layers():
            self._migrate(lyr, OLD_FIELDS, True)
        for lyr in self.find_gpx_layers():
            self._migrate(lyr, OLD_GPX_FIELDS, False)

    def _migrate(self, layer, mapping, is_photo):
        """Layers made by beePic 1.0-1.2 have Italian field names/values: rename them once."""
        if layer.id() in self._migrated:
            return
        fields = layer.fields()
        todo = {fields.indexOf(o): n for o, n in mapping.items()
                if fields.indexOf(o) >= 0 and fields.indexOf(n) < 0}
        if not todo:
            self._migrated.add(layer.id())
            return
        if layer.isEditable():
            self.msg("Layer «%s» is in edit mode: save/close the edits to update it to the new field names."
                     % layer.name(), Qgis.Warning)
            return
        self._migrated.add(layer.id())
        dp = layer.dataProvider()
        try:
            ok = dp.renameAttributes(todo)
        except Exception:
            ok = False
        layer.updateFields()
        if not ok or layer.fields().indexOf(next(iter(todo.values()))) < 0:
            QMessageBox.warning(self.iface.mainWindow(), "beePic",
                                "Layer «%s» uses the old (Italian) field names and could not be updated "
                                "automatically.\nRename the fields by hand or create a new beePic layer."
                                % layer.name())
            return
        if is_photo:
            fl = layer.fields()
            i_src, i_col = fl.indexOf("source"), fl.indexOf("color")
            changes = {}
            for f in layer.getFeatures():
                ch = {}
                if f["source"] == "MANUALE":
                    ch[i_src] = "MANUAL"
                if f["color"] in OLD_COLORS:
                    ch[i_col] = OLD_COLORS[f["color"]]
                if ch:
                    changes[f.id()] = ch
            if changes:
                dp.changeAttributeValues(changes)
            apply_style(layer, self.plugin_dir)
        layer.triggerRepaint()
        self.msg("Layer «%s» updated to the English field names (save the project)." % layer.name(),
                 Qgis.Success)

    # ------------------------------------------------------------ record
    @staticmethod
    def _next_id(layer):
        ids = [f["photo_id"] for f in layer.getFeatures()
               if f["photo_id"] is not None and str(f["photo_id"]) != "NULL"]
        return (max(ids) if ids else 0) + 1

    def _existing_origs(self, layer):
        return {os.path.normcase(os.path.abspath(str(f["original"]))) for f in layer.getFeatures()
                if f["original"] is not None and str(f["original"]) != "NULL"}

    def _rel(self, path):
        try:
            return os.path.relpath(path, self.project_dir()).replace("\\", "/")
        except ValueError:
            return path

    def _add_features(self, layer, feats):
        if not feats:
            return
        if layer.isEditable():
            layer.addFeatures(feats)
        else:
            layer.dataProvider().addFeatures(feats)
        layer.updateExtents()
        layer.triggerRepaint()

    def _make_feature(self, layer, lon, lat, src, dst, fid, **kw):
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(lon, lat)))
        dt, _exif = photo_datetime(src, kw.pop("exif", None))
        vals = dict(photo_id=fid, title=kw.pop("title", os.path.splitext(os.path.basename(src))[0]),
                    date_time=dt.strftime("%Y-%m-%d %H:%M:%S") if dt else None,
                    file=self._rel(dst), original=src)
        vals.update(kw)
        for k, v in vals.items():
            if layer.fields().indexOf(k) >= 0:
                f[k] = v
        return f

    # ------------------------------------------------------------ option 1
    def import_exif(self):
        layer = self.target_layer()
        if not layer:
            return
        dlg = PhotoSourceDialog(self.iface.mainWindow(), "beePic – Import georeferenced photos")
        if dlg.exec_() != QDialog.Accepted:
            return
        dest = self.layer_dir(layer)
        done = self._existing_origs(layer)
        fid = self._next_id(layer)
        feats, missing, dups = [], [], 0
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for src in dlg.files:
                key = os.path.normcase(os.path.abspath(src))
                if key in done:
                    dups += 1
                    continue
                ex = read_exif(src)
                if ex["lat"] is None:
                    missing.append((os.path.basename(src), os.path.dirname(src),
                                    "No georeferencing in the EXIF data"))
                    continue
                dst = copy_photo(src, dest)
                feats.append(self._make_feature(layer, ex["lon"], ex["lat"], src, dst, fid, exif=ex,
                                                source="EXIF", elevation=ex["alt"], azimuth=ex["direction"]))
                done.add(key)
                fid += 1
        finally:
            QApplication.restoreOverrideCursor()
        self._add_features(layer, feats)
        self._report(layer, feats, missing, dups,
                     "The following photos contain no georeferencing data and were not added:")

    # ------------------------------------------------------------ option 2
    def import_gpx(self):
        layer = self.target_layer()
        if not layer:
            return
        off = -time.timezone / 3600.0 + (1 if time.localtime().tm_isdst > 0 else 0)
        dlg = PhotoSourceDialog(self.iface.mainWindow(), "beePic – Synchronize photos with a GPX track",
                                with_gpx=True, default_offset=off, has_gpx_layer=bool(self.find_gpx_layers()))
        if dlg.exec_() != QDialog.Accepted:
            return
        gpx_src = dlg.gpx_path()

        # --- GPX file in the project: «GPX» folder and/or GPX layer
        if dlg.copy_gpx() or dlg.want_layer():
            if not self._ensure_saved():
                return
            gdir = os.path.join(QFileInfo(QgsProject.instance().fileName()).absolutePath(), "GPX")
            try:
                os.makedirs(gdir, exist_ok=True)
                if dlg.copy_gpx():
                    dst = copy_file(gpx_src, gdir)
                    self.msg("GPX file copied to: %s" % dst, Qgis.Success)
                if dlg.want_layer():
                    self._gpx_to_layer(gpx_src, gdir, dlg.layer_append())
            except Exception as e:  # noqa
                QMessageBox.critical(self.iface.mainWindow(), "beePic", "GPX import failed:\n%s" % e)
                return
        if not dlg.files:
            return

        # --- photo synchronization
        try:
            track = load_gpx(gpx_src)
        except Exception as e:  # noqa
            QMessageBox.critical(self.iface.mainWindow(), "beePic", "Unreadable GPX file:\n%s" % e)
            return
        if len(track) == 0:
            QMessageBox.warning(self.iface.mainWindow(), "beePic",
                                "The GPX file contains no points with date/time.")
            return
        tol = dlg.sp_tol.value() * 60
        dest = self.layer_dir(layer)
        done = self._existing_origs(layer)
        fid = self._next_id(layer)
        feats, missing, dups = [], [], 0
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for src in dlg.files:
                key = os.path.normcase(os.path.abspath(src))
                if key in done:
                    dups += 1
                    continue
                ex = read_exif(src)
                if ex["datetime"] is None:
                    missing.append((os.path.basename(src), os.path.dirname(src),
                                    "No shooting date/time in the EXIF data"))
                    continue
                offset = ex["offset"] if ex["offset"] is not None else dlg.sp_off.value()
                import calendar
                epoch = calendar.timegm(ex["datetime"].timetuple()) - offset * 3600 - dlg.sp_shift.value()
                (t, lat, lon, ele), gap = track.nearest(epoch)
                if gap > tol:
                    missing.append((os.path.basename(src), os.path.dirname(src),
                                    "Nearest GPX point is %d min away (beyond the tolerance)" % round(gap / 60)))
                    continue
                dst = copy_photo(src, dest)
                feats.append(self._make_feature(layer, lon, lat, src, dst, fid, exif=ex,
                                                source="GPX", elevation=ele))
                done.add(key)
                fid += 1
        finally:
            QApplication.restoreOverrideCursor()
        self._add_features(layer, feats)
        self._report(layer, feats, missing, dups,
                     "The position could not be derived from the GPX file for the following photos:")

    # ------------------------------------------------------------ GPX layer
    def _new_gpx_layer(self, gdir):
        prj = QgsProject.instance()
        n, path = 1, os.path.join(gdir, "gpx_tracks.gpkg")
        while os.path.exists(path):
            n += 1
            path = os.path.join(gdir, "gpx_tracks_%d.gpkg" % n)
        name = "GPX" if n == 1 else "GPX %d" % n
        mem = QgsVectorLayer("MultiLineString?crs=EPSG:4326", name, "memory")
        mem.dataProvider().addAttributes([QgsField(a, t) for a, t in GPX_FIELDS])
        mem.updateFields()
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "GPKG"
        opts.layerName = "GPX"
        opts.fileEncoding = "UTF-8"
        res = QgsVectorFileWriter.writeAsVectorFormatV3(mem, path, prj.transformContext(), opts)
        if res[0] != QgsVectorFileWriter.NoError:
            raise RuntimeError("GPX layer creation failed: %s" % res[1])
        lyr = QgsVectorLayer("%s|layername=GPX" % path, name, "ogr")
        if not lyr.isValid():
            raise RuntimeError("invalid GPX layer: %s" % path)
        lyr.setCustomProperty(GPX_PROP, True)
        lyr.renderer().setSymbol(QgsLineSymbol.createSimple(
            {"color": "#d62828", "width": "0.8", "capstyle": "round", "joinstyle": "round"}))
        prj.addMapLayer(lyr, False)
        root = prj.layerTreeRoot()
        root.insertLayer(len(root.children()), lyr)       # below the photo points
        return lyr

    def _gpx_to_layer(self, src, gdir, append):
        lines = load_lines(src)
        if not lines:
            QMessageBox.warning(self.iface.mainWindow(), "beePic",
                                "The GPX file contains no tracks or routes to draw on the map.")
            return
        if append:
            lyr = self.pick_gpx_layer()
            if lyr is None:
                return
        else:
            lyr = self._new_gpx_layer(gdir)
        key = os.path.normcase(os.path.abspath(src))
        have = {os.path.normcase(os.path.abspath(str(f["original"]))) for f in lyr.getFeatures()
                if f["original"] is not None and str(f["original"]) != "NULL"}
        if key in have:
            self.msg("This GPX file is already in layer «%s»." % lyr.name(), Qgis.Warning)
            return
        da = QgsDistanceArea()
        da.setSourceCrs(WGS84, QgsProject.instance().transformContext())
        da.setEllipsoid("WGS84")

        def ts(t):
            return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if t else None

        feats = []
        base = os.path.splitext(os.path.basename(src))[0]
        for i, ln in enumerate(lines, 1):
            f = QgsFeature(lyr.fields())
            geom = QgsGeometry.fromMultiPolylineXY([[QgsPointXY(x, y) for x, y in seg] for seg in ln["segments"]])
            f.setGeometry(geom)
            f["name"] = ln["name"] or ("%s_%d" % (base, i))
            f["file"] = os.path.basename(src)
            f["original"] = src
            f["n_points"] = ln["n"]
            f["start_utc"] = ts(ln["t0"])
            f["end_utc"] = ts(ln["t1"])
            f["km"] = round(da.measureLength(geom) / 1000.0, 3)
            feats.append(f)
        self._add_features(lyr, feats)
        self.msg("%d track(s) added to layer «%s»." % (len(feats), lyr.name()), Qgis.Success)
        self._zoom(lyr)

    def _zoom(self, lyr):
        try:
            lyr.dataProvider().updateExtents()
            lyr.updateExtents()
            ext = lyr.extent()
            if ext.isEmpty():
                return
            tr = QgsCoordinateTransform(lyr.crs(), self.canvas.mapSettings().destinationCrs(), QgsProject.instance())
            box = tr.transformBoundingBox(ext)
            box.scale(1.15)
            self.canvas.setExtent(box)
            self.canvas.refresh()
        except Exception:
            pass

    def _report(self, layer, feats, missing, dups, intro):
        txt = "%d photos added" % len(feats)
        if dups:
            txt += " (%d already present, skipped)" % dups
        self.msg(txt, Qgis.Success if feats else Qgis.Warning)
        if feats:
            ext = layer.extent()
            if not ext.isEmpty() or len(feats) == 1:
                try:
                    tr = QgsCoordinateTransform(layer.crs(), self.canvas.mapSettings().destinationCrs(),
                                                QgsProject.instance())
                    box = tr.transformBoundingBox(ext)
                    self.canvas.setExtent(box.buffered(max(box.width(), box.height()) * 0.15 or 0.001))
                    self.canvas.refresh()
                except Exception:
                    pass
        if missing:
            WarningTableDialog(self.iface.mainWindow(), "beePic – Warning", intro, missing).exec_()

    # ------------------------------------------------------------ option 3
    def start_add(self):
        if not self.target_layer():
            self.act_add.setChecked(False)
            return
        self.canvas.setMapTool(self.point_tool)

    def on_map_click(self, point, _button):
        layer = self.target_layer()
        if not layer:
            return
        tr = QgsCoordinateTransform(self.canvas.mapSettings().destinationCrs(), layer.crs(), QgsProject.instance())
        p = tr.transform(point)
        dlg = AddPhotoDialog(self.iface.mainWindow(), p.x(), p.y())
        if dlg.exec_() != QDialog.Accepted:
            return
        v = dlg.values()
        try:
            dst = copy_photo(v["path"], self.layer_dir(layer))
        except OSError as e:
            QMessageBox.critical(self.iface.mainWindow(), "beePic", "Photo copy failed:\n%s" % e)
            return
        extra = {}
        if v["title"]:
            extra["title"] = v["title"]
        f = self._make_feature(layer, p.x(), p.y(), v["path"], dst, self._next_id(layer),
                               source="MANUAL", azimuth=v["azimuth"], dip=v["dip"], author=v["author"] or None,
                               color=v["color"], note=v["note"] or None, **extra)
        self._add_features(layer, [f])
        play_shutter(os.path.join(self.plugin_dir, "sounds", "shutter.wav"))

    # ------------------------------------------------------------ show photo
    def _show_feature(self, layer, f):
        path = self.resolve(layer, f["file"])
        if not os.path.exists(path):
            QMessageBox.warning(self.iface.mainWindow(), "beePic", "File not found:\n%s" % path)
            return

        def val(k):
            v = f[k]
            return "" if v is None or str(v) == "NULL" else str(v)

        title = val("title") or os.path.basename(path)
        parts = [p for p in (val("date_time"), ("Author: " + val("author")) if val("author") else "",
                             ("Azimuth %s°" % val("azimuth")) if val("azimuth") else "",
                             ("Dip %s°" % val("dip")) if val("dip") else "") if p]
        viewer = PhotoViewer(os.path.normpath(path), title, self.iface.mainWindow(), "  ·  ".join(parts))
        viewer.show()

    def start_show(self):
        layer = self.target_layer()
        if not layer:
            self.act_show.setChecked(False)
            return
        sel = layer.selectedFeatureIds()
        if sel:
            for f in layer.getFeatures(QgsFeatureRequest().setFilterFids(sel[:5])):
                self._show_feature(layer, f)
            if len(sel) > 5:
                self.msg("%d photos selected: showing the first 5." % len(sel), Qgis.Warning)
        else:
            self.msg("Click a point on the map to see its photo.")
        self.canvas.setMapTool(self.show_tool)

    def _pick_feature(self, layer, point):
        """Layer point nearest to the click (12 pixel tolerance) or None.
        The comparison is done in the map CRS, by transforming the layer points."""
        cs = self.canvas.mapSettings()
        tol2 = (12 * cs.mapUnitsPerPixel()) ** 2
        tr = QgsCoordinateTransform(layer.crs(), cs.destinationCrs(), QgsProject.instance())
        best = None
        for f in layer.getFeatures():
            if not f.hasGeometry():
                continue
            try:
                p = tr.transform(f.geometry().asPoint())
            except Exception:
                continue
            d = p.sqrDist(point)
            if d <= tol2 and (best is None or d < best[0]):
                best = (d, f)
        return best[1] if best else None

    def on_show_click(self, point, _button):
        layer = self.target_layer()
        if not layer:
            return
        f = self._pick_feature(layer, point)
        if f is None:
            self.msg("No photo at this point.", Qgis.Warning, 3)
            return
        self._show_feature(layer, f)

    # ------------------------------------------------------------ eraser
    def start_erase(self):
        if not self.target_layer():
            self.act_erase.setChecked(False)
            return
        self.msg("Eraser active: click a point to delete it.")
        self.canvas.setMapTool(self.erase_tool)

    def on_erase_click(self, point, _button):
        layer = self.target_layer()
        if not layer:
            return
        f = self._pick_feature(layer, point)
        if f is None:
            self.msg("No point to delete here.", Qgis.Warning, 3)
            return
        t = f["title"]
        name = str(t) if t is not None and str(t) != "NULL" and str(t) else os.path.basename(str(f["file"]))
        path = os.path.normcase(os.path.normpath(self.resolve(layer, f["file"])))
        box = QMessageBox(QMessageBox.Question, "beePic – Eraser", "Delete point «%s»?" % name,
                          QMessageBox.Yes | QMessageBox.No, self.iface.mainWindow())
        box.button(QMessageBox.Yes).setText("Yes")
        box.button(QMessageBox.No).setText("No")
        box.setDefaultButton(QMessageBox.No)
        cb = QCheckBox("Also delete the photo copy from the «beepic» folder")
        box.setCheckBox(cb)
        if box.exec_() != QMessageBox.Yes:
            return
        fid = f.id()
        editing = layer.isEditable()
        if editing:
            ok = layer.deleteFeature(fid)
        else:
            ok = layer.dataProvider().deleteFeatures([fid])
        if not ok:
            QMessageBox.warning(self.iface.mainWindow(), "beePic", "Unable to delete the point.")
            return
        layer.deselect(fid)
        layer.triggerRepaint()
        removed = ""
        if cb.isChecked():
            if editing:
                removed = " (photo copy not deleted: the layer is in edit mode)"
            else:
                shared = any(os.path.normcase(os.path.normpath(self.resolve(layer, g["file"]))) == path
                             for g in layer.getFeatures())
                if shared:
                    removed = " (photo copy kept: used by another point)"
                else:
                    try:
                        os.remove(self.resolve(layer, f["file"]))
                        removed = " and photo copy deleted"
                    except OSError as e:
                        removed = " (photo copy not deleted: %s)" % e
        self.msg("Point «%s» deleted%s." % (name, removed), Qgis.Success)

    # ------------------------------------------------------------ lasso + table
    def start_lasso(self):
        if not self.target_layer():
            self.act_table.setChecked(False)
            return
        self.canvas.setMapTool(self.lasso_tool)

    def on_lasso(self, poly):
        layer = self.target_layer()
        if not layer:
            return
        tr = QgsCoordinateTransform(layer.crs(), self.canvas.mapSettings().destinationCrs(), QgsProject.instance())
        box = poly.boundingBox()
        fids = []
        for f in layer.getFeatures():
            if not f.hasGeometry():
                continue
            try:
                p = tr.transform(f.geometry().asPoint())
            except Exception:
                continue
            if box.contains(p) and poly.contains(QgsGeometry.fromPointXY(p)):
                fids.append(f.id())
        if not fids:
            self.msg("No photos in the drawn area.", Qgis.Warning)
            return
        dlg = PhotoTableDialog(self.iface.mainWindow(), layer, fids, lambda rel: self.resolve(layer, rel),
                               self.iface)
        dlg.show()
