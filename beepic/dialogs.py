# -*- coding: utf-8 -*-
"""beePic dialogs."""
import math
import os

from qgis.PyQt.QtCore import Qt, QSettings, QPointF, QSize, QUrl
from qgis.PyQt.QtGui import (QColor, QPainter, QPainterPath, QLinearGradient, QPen, QBrush,
                             QImageReader, QPixmap, QDesktopServices)
from qgis.PyQt.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget,
                                 QAbstractItemView, QCheckBox, QFileDialog, QGroupBox, QLineEdit,
                                 QDoubleSpinBox, QSpinBox, QDialogButtonBox, QMessageBox, QFormLayout,
                                 QToolButton, QButtonGroup, QTableWidget, QTableWidgetItem, QWidget,
                                 QPlainTextEdit, QApplication, QHeaderView, QSizePolicy, QRadioButton)

from .exif_utils import IMAGE_EXT
from .styling import COLORS

IMG_FILTER = "Images (*.jpg *.jpeg *.jpe *.png *.tif *.tiff *.bmp *.webp)"
JPG_FILTER = "JPEG photos (*.jpg *.jpeg *.jpe)"


def _last_dir():
    return QSettings().value("beePic/lastdir", os.path.expanduser("~"))


def _set_last_dir(path):
    QSettings().setValue("beePic/lastdir", os.path.dirname(path) if os.path.isfile(path) else path)


def scan_folder(folder, recursive):
    found = []
    if recursive:
        for root, _dirs, names in os.walk(folder):
            found += [os.path.join(root, n) for n in sorted(names) if n.lower().endswith(IMAGE_EXT)]
    else:
        found = [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.lower().endswith(IMAGE_EXT)]
    return found


# ---------------------------------------------------------------------------
class PhotoSourceDialog(QDialog):
    """Choose photos/folder (option 1) and optionally a GPX file (option 2)."""

    def __init__(self, parent, title, with_gpx=False, default_offset=0.0, has_gpx_layer=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.with_gpx = with_gpx
        self.files = []
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Choose the photos (or a folder of photos) to load:"))

        row = QHBoxLayout()
        b_files = QPushButton("Add photos…")
        b_dir = QPushButton("Add folder…")
        b_files.clicked.connect(self._add_files)
        b_dir.clicked.connect(self._add_dir)
        row.addWidget(b_files)
        row.addWidget(b_dir)
        lay.addLayout(row)
        self.chk_sub = QCheckBox("Include subfolders")
        lay.addWidget(self.chk_sub)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        lay.addWidget(self.list)
        row2 = QHBoxLayout()
        self.lbl = QLabel("0 photos")
        b_rm = QPushButton("Remove selected")
        b_clr = QPushButton("Clear")
        b_rm.clicked.connect(self._remove)
        b_clr.clicked.connect(self._clear)
        row2.addWidget(self.lbl)
        row2.addStretch(1)
        row2.addWidget(b_rm)
        row2.addWidget(b_clr)
        lay.addLayout(row2)

        if with_gpx:
            box = QGroupBox("GPS track and camera clock")
            form = QFormLayout(box)
            grow = QHBoxLayout()
            self.gpx_edit = QLineEdit()
            self.gpx_edit.setPlaceholderText("Reference .gpx file")
            b_gpx = QPushButton("Browse…")
            b_gpx.clicked.connect(self._pick_gpx)
            grow.addWidget(self.gpx_edit)
            grow.addWidget(b_gpx)
            form.addRow("File GPX:", grow)
            self.sp_off = QDoubleSpinBox()
            self.sp_off.setRange(-12, 14)
            self.sp_off.setSingleStep(0.5)
            self.sp_off.setDecimals(1)
            self.sp_off.setSuffix(" h")
            self.sp_off.setValue(default_offset)
            self.sp_off.setToolTip("Time zone of the camera clock relative to UTC "
                                   "(e.g. Italy: +1 in winter, +2 in summer). Ignored if the photo already "
                                   "contains the offset (EXIF OffsetTimeOriginal).")
            form.addRow("Camera time zone (UTC±):", self.sp_off)
            self.sp_shift = QDoubleSpinBox()
            self.sp_shift.setRange(-86400, 86400)
            self.sp_shift.setDecimals(0)
            self.sp_shift.setSuffix(" s")
            self.sp_shift.setToolTip("Positive if the camera clock is ahead.")
            form.addRow("Clock offset:", self.sp_shift)
            self.sp_tol = QSpinBox()
            self.sp_tol.setRange(1, 1440)
            self.sp_tol.setValue(15)
            self.sp_tol.setSuffix(" min")
            self.sp_tol.setToolTip("Photos farther than this from the nearest GPX point are discarded.")
            form.addRow("Maximum tolerance:", self.sp_tol)
            lay.addWidget(box)

            gbox = QGroupBox("GPX file in the project")
            gl = QVBoxLayout(gbox)
            self.chk_copy = QCheckBox("Import the .gpx file into the project's «GPX» folder")
            self.chk_layer = QCheckBox("Show the track on the map (GPX layer)")
            self.rb_new = QRadioButton("Create a new GPX layer")
            self.rb_add = QRadioButton("Add to the existing GPX layer")
            if has_gpx_layer:
                self.rb_add.setChecked(True)
            else:
                self.rb_new.setChecked(True)
            self.rb_new.setEnabled(False)
            self.rb_add.setEnabled(False)
            self.chk_layer.toggled.connect(self.rb_new.setEnabled)
            self.chk_layer.toggled.connect(lambda on: self.rb_add.setEnabled(on and has_gpx_layer))
            gl.addWidget(self.chk_copy)
            gl.addWidget(self.chk_layer)
            for rb in (self.rb_new, self.rb_add):
                r = QHBoxLayout()
                r.addSpacing(24)
                r.addWidget(rb)
                gl.addLayout(r)
            note = QLabel("Photos are optional if you only want to import the GPX file.")
            note.setStyleSheet("color:#666;")
            gl.addWidget(note)
            lay.addWidget(gbox)
            self.resize(600, 680)
        else:
            self.resize(520, 360)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Import")
        bb.button(QDialogButtonBox.Cancel).setText("Cancel")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    # -- helpers
    def _add(self, paths):
        have = set(self.files)
        for p in paths:
            if p not in have:
                self.files.append(p)
                self.list.addItem(p)
                have.add(p)
        self.lbl.setText("%d photos" % len(self.files))

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose photos", _last_dir(), JPG_FILTER)
        if paths:
            _set_last_dir(paths[0])
            self._add(paths)

    def _add_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Choose the photo folder", _last_dir())
        if d:
            _set_last_dir(d)
            found = scan_folder(d, self.chk_sub.isChecked())
            if not found:
                QMessageBox.information(self, "beePic", "No JPEG photos found in the folder.")
            self._add(found)

    def _remove(self):
        for it in self.list.selectedItems():
            self.files.remove(it.text())
            self.list.takeItem(self.list.row(it))
        self.lbl.setText("%d photos" % len(self.files))

    def _clear(self):
        self.files = []
        self.list.clear()
        self.lbl.setText("0 photos")

    def _pick_gpx(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose the GPX file", _last_dir(), "GPX (*.gpx)")
        if p:
            _set_last_dir(p)
            self.gpx_edit.setText(p)

    def _ok(self):
        if not self.files and not (self.with_gpx and (self.chk_copy.isChecked() or self.chk_layer.isChecked())):
            QMessageBox.warning(self, "beePic", "Select at least one photo or folder.")
            return
        if self.with_gpx and not os.path.isfile(self.gpx_edit.text().strip()):
            QMessageBox.warning(self, "beePic", "Select a valid .gpx file.")
            return
        self.accept()

    def gpx_path(self):
        return self.gpx_edit.text().strip()

    def copy_gpx(self):
        return self.with_gpx and self.chk_copy.isChecked()

    def want_layer(self):
        return self.with_gpx and self.chk_layer.isChecked()

    def layer_append(self):
        return self.rb_add.isChecked()


# ---------------------------------------------------------------------------
class WarningTableDialog(QDialog):
    """Warning with a list of photos, path and reason."""

    def __init__(self, parent, title, intro, rows):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 360)
        lay = QVBoxLayout(self)
        lbl = QLabel(intro)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        tbl = QTableWidget(len(rows), 3)
        tbl.setHorizontalHeaderLabels(["Photo", "Path", "Reason"])
        for r, (name, path, why) in enumerate(rows):
            for c, txt in enumerate((name, path, why)):
                it = QTableWidgetItem(txt)
                it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                tbl.setItem(r, c, it)
        tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        tbl.resizeColumnToContents(0)
        tbl.resizeColumnToContents(2)
        lay.addWidget(tbl)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)


# ---------------------------------------------------------------------------
class ConePreview(QWidget):
    """Preview of the eye with the cone (azimuth + color)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.az = 0.0
        self.color = QColor(COLORS["blue"])
        self.setMinimumSize(110, 110)

    def set_state(self, az, color):
        self.az, self.color = az, QColor(color)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        L = min(self.width(), self.height()) * 0.46
        p.setPen(QPen(QColor(150, 150, 150), 1, Qt.DotLine))
        p.drawEllipse(c, L, L)
        p.drawText(int(c.x()) - 4, 12, "N")
        p.save()
        p.translate(c)
        p.rotate(self.az)
        half = L * math.tan(math.radians(22.5))
        path = QPainterPath()
        path.moveTo(0, 0)
        path.lineTo(-half, -L)
        path.lineTo(half, -L)
        path.closeSubpath()
        g = QLinearGradient(0, 0, 0, -L)
        c0, c1 = QColor(self.color), QColor(self.color)
        c0.setAlpha(230)
        c1.setAlpha(0)
        g.setColorAt(0, c0)
        g.setColorAt(1, c1)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(path)
        p.setPen(QPen(self.color, 1.5))
        p.drawLine(QPointF(0, 0), QPointF(-half, -L))
        p.drawLine(QPointF(0, 0), QPointF(half, -L))
        p.restore()
        p.setPen(QPen(QColor("#263238"), 2))
        p.setBrush(Qt.white)
        p.drawEllipse(c, 7, 7)
        p.setBrush(QColor("#263238"))
        p.drawEllipse(c, 3, 3)


class AddPhotoDialog(QDialog):
    """Manual insertion (option 3): photo, shooting direction, author, color."""

    def __init__(self, parent, lon, lat):
        super().__init__(parent)
        self.setWindowTitle("beePic – Add photo")
        self.color = "blue"
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Point: lon %.6f, lat %.6f (WGS84)" % (lon, lat)))
        form = QFormLayout()

        prow = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Photo to add")
        b = QPushButton("Browse…")
        b.clicked.connect(self._pick)
        prow.addWidget(self.path_edit)
        prow.addWidget(b)
        form.addRow("Photo:", prow)

        self.sp_az = QDoubleSpinBox()
        self.sp_az.setRange(0, 360)
        self.sp_az.setDecimals(1)
        self.sp_az.setSuffix(" °")
        self.sp_az.setToolTip("Shooting direction, from 0 to 360° clockwise from north")
        form.addRow("AZIMUTH (0–360):", self.sp_az)
        self.sp_dip = QDoubleSpinBox()
        self.sp_dip.setRange(-90, 90)
        self.sp_dip.setDecimals(1)
        self.sp_dip.setSuffix(" °")
        self.sp_dip.setToolTip("Inclination: from -90° (downwards) to +90° (upwards)")
        form.addRow("DIP (-90/+90):", self.sp_dip)
        self.ed_author = QLineEdit(QSettings().value("beePic/author", ""))
        self.ed_author.setPlaceholderText("optional")
        form.addRow("Author:", self.ed_author)
        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("optional")
        form.addRow("Title:", self.ed_title)
        self.ed_note = QLineEdit()
        self.ed_note.setPlaceholderText("optional")
        form.addRow("Note:", self.ed_note)

        crow = QHBoxLayout()
        self.grp = QButtonGroup(self)
        self.grp.setExclusive(True)
        for name, hexc in COLORS.items():
            tb = QToolButton()
            tb.setCheckable(True)
            tb.setFixedSize(30, 30)
            tb.setToolTip(name)
            tb.setStyleSheet(
                "QToolButton{background:%s;border:2px solid #777;border-radius:15px;}"
                "QToolButton:checked{border:4px solid #000;}" % hexc)
            tb.clicked.connect(lambda _c, n=name: self._set_color(n))
            if name == "blue":
                tb.setChecked(True)
            self.grp.addButton(tb)
            crow.addWidget(tb)
        crow.addStretch(1)
        form.addRow("Cone color:", crow)
        lay.addLayout(form)

        self.preview = ConePreview()
        lay.addWidget(self.preview, 0, Qt.AlignHCenter)
        self.sp_az.valueChanged.connect(self._upd)
        self._upd()

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Save")
        bb.button(QDialogButtonBox.Cancel).setText("Cancel")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _set_color(self, name):
        self.color = name
        self._upd()

    def _upd(self):
        self.preview.set_state(self.sp_az.value(), COLORS[self.color])

    def _pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose the photo", _last_dir(), IMG_FILTER)
        if p:
            _set_last_dir(p)
            self.path_edit.setText(p)

    def _ok(self):
        if not os.path.isfile(self.path_edit.text().strip()):
            QMessageBox.warning(self, "beePic", "Select a valid photo.")
            return
        QSettings().setValue("beePic/author", self.ed_author.text().strip())
        self.accept()

    def values(self):
        return dict(path=self.path_edit.text().strip(), azimuth=self.sp_az.value(),
                    dip=self.sp_dip.value(), author=self.ed_author.text().strip(),
                    color=self.color, title=self.ed_title.text().strip(),
                    note=self.ed_note.text().strip())


# ---------------------------------------------------------------------------
class PhotoViewer(QDialog):
    """Shows a photo on screen in a dedicated window."""

    def __init__(self, path, caption="", parent=None, details=""):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(caption or os.path.basename(path))
        self.path = path
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        self.image = reader.read()
        lay = QVBoxLayout(self)
        self.lbl = QLabel(alignment=Qt.AlignCenter)
        self.lbl.setMinimumSize(200, 150)
        self.lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        lay.addWidget(self.lbl, 1)
        row = QHBoxLayout()
        self.info = QLabel((details + "\n" if details else "") + path)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        b = QPushButton("Open with the default program")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        row.addWidget(self.info, 1)
        row.addWidget(b)
        lay.addLayout(row)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(int(screen.width() * 0.7), int(screen.height() * 0.75))
        self._fit()

    def _fit(self):
        if self.image.isNull():
            self.lbl.setText("Unreadable image")
            return
        pm = QPixmap.fromImage(self.image).scaled(self.lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.lbl.setPixmap(pm)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()
