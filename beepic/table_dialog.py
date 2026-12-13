# -*- coding: utf-8 -*-
"""Editable table of the photos selected with the lasso + photobook creation."""
import os

from qgis.PyQt.QtCore import Qt, QSize
from qgis.PyQt.QtGui import QIcon, QPixmap, QImageReader
from qgis.PyQt.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget,
                                 QTableWidgetItem, QLabel, QMessageBox, QFileDialog, QFormLayout,
                                 QLineEdit, QComboBox, QCheckBox, QGroupBox, QDialogButtonBox,
                                 QProgressDialog, QApplication, QHeaderView)
from qgis.core import QgsFeatureRequest, QgsProject

from .dialogs import PhotoViewer
from .photobook import make_photobook

COLS = [("sel", "Sel."), ("thumb", "Thumbnail"), ("photo_id", "ID"), ("title", "Title"),
        ("author", "Author"), ("date_time", "Date/time"), ("lat", "Latitude"), ("lon", "Longitude"),
        ("elevation", "Elevation (m)"), ("azimuth", "Azimuth (°)"), ("dip", "Dip (°)"), ("source", "Source"),
        ("filename", "File"), ("path", "Path"), ("note", "Note")]
EDITABLE = {"title", "author", "date_time", "azimuth", "dip", "note"}
BOOK_DEFAULT = {"Title", "Author", "Date/time", "Latitude", "Longitude", "Azimuth (°)", "Note"}
THUMB = 96


def _txt(v, nd=None):
    if v is None or str(v) in ("NULL", ""):
        return ""
    if nd is not None:
        try:
            return ("%." + str(nd) + "f") % float(v)
        except (TypeError, ValueError):
            return ""
    return str(v)


def load_thumb(path, box=THUMB):
    r = QImageReader(path)
    sz = r.size()
    if sz.isValid():
        sz.scale(box, box, Qt.KeepAspectRatio)
        r.setScaledSize(sz)
    r.setAutoTransform(True)
    img = r.read()
    return QPixmap.fromImage(img) if not img.isNull() else QPixmap()


# ---------------------------------------------------------------------------
class BookDialog(QDialog):
    def __init__(self, parent, field_labels, default_path):
        super().__init__(parent)
        self.setWindowTitle("beePic – Create PDF photobook")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.ed_title = QLineEdit("Photobook")
        self.ed_author = QLineEdit()
        self.ed_author.setPlaceholderText("optional")
        form.addRow("Title:", self.ed_title)
        form.addRow("Author:", self.ed_author)
        self.cb_per = QComboBox()
        for n, t in ((1, "1 photo per page"), (2, "2 photos per page"), (4, "4 photos per page")):
            self.cb_per.addItem(t, n)
        form.addRow("Layout:", self.cb_per)
        self.cb_or = QComboBox()
        self.cb_or.addItem("Portrait", False)
        self.cb_or.addItem("Landscape", True)
        form.addRow("Orientation:", self.cb_or)
        lay.addLayout(form)

        box = QGroupBox("Information to print next to each photo (table fields)")
        bl = QVBoxLayout(box)
        self.checks = []
        for lab in field_labels:
            cb = QCheckBox(lab)
            cb.setChecked(lab in BOOK_DEFAULT)
            bl.addWidget(cb)
            self.checks.append(cb)
        lay.addWidget(box)

        prow = QHBoxLayout()
        self.ed_path = QLineEdit(default_path)
        b = QPushButton("Save as…")
        b.clicked.connect(self._pick)
        prow.addWidget(self.ed_path)
        prow.addWidget(b)
        lay.addLayout(prow)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Create PDF")
        bb.button(QDialogButtonBox.Cancel).setText("Cancel")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _pick(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save photobook", self.ed_path.text(), "PDF (*.pdf)")
        if p:
            self.ed_path.setText(p if p.lower().endswith(".pdf") else p + ".pdf")

    def _ok(self):
        if not self.ed_path.text().strip():
            QMessageBox.warning(self, "beePic", "Choose where to save the PDF.")
            return
        self.accept()

    def result_values(self):
        return dict(title=self.ed_title.text().strip(), author=self.ed_author.text().strip(),
                    per_page=self.cb_per.currentData(), landscape=self.cb_or.currentData(),
                    fields=[c.text() for c in self.checks if c.isChecked()],
                    path=self.ed_path.text().strip())


# ---------------------------------------------------------------------------
class PhotoTableDialog(QDialog):
    def __init__(self, parent, layer, fids, resolver, iface):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("beePic – Photo table (%d)" % len(fids))
        self.layer, self.resolver, self.iface = layer, resolver, iface
        self._viewers = []
        self.resize(1250, 620)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("The Title, Author, Date/time, Azimuth, Dip and Note cells are editable. "
                             "Click a thumbnail to open the photo."))
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([c[1] for c in COLS])
        self.table.verticalHeader().setDefaultSectionSize(THUMB + 8)
        lay.addWidget(self.table)

        row = QHBoxLayout()
        for text, fn in (("Select all", lambda: self._check_all(True)),
                         ("Deselect all", lambda: self._check_all(False)),
                         ("Highlight on map", self._highlight)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        self.b_book = QPushButton("Create PDF photobook…")
        self.b_book.clicked.connect(self._book)
        row.addWidget(self.b_book)
        bc = QPushButton("Close")
        bc.clicked.connect(self.close)
        row.addWidget(bc)
        lay.addLayout(row)
        self._fill(fids)

    # -- population
    def _fill(self, fids):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            feats = sorted(self.layer.getFeatures(QgsFeatureRequest().setFilterFids(fids)),
                           key=lambda f: (f["photo_id"] if f["photo_id"] not in (None,) and str(f["photo_id"]) != "NULL" else 0))
            self.table.blockSignals(True)
            self.table.setRowCount(len(feats))
            for r, f in enumerate(feats):
                pt = f.geometry().asPoint()
                path = os.path.normpath(self.resolver(f["file"]))
                vals = {"photo_id": _txt(f["photo_id"]), "title": _txt(f["title"]), "author": _txt(f["author"]),
                        "date_time": _txt(f["date_time"]), "lat": "%.6f" % pt.y(), "lon": "%.6f" % pt.x(),
                        "elevation": _txt(f["elevation"], 1), "azimuth": _txt(f["azimuth"], 1),
                        "dip": _txt(f["dip"], 1), "source": _txt(f["source"]), "filename": os.path.basename(path),
                        "path": path, "note": _txt(f["note"])}
                for c, (key, _lab) in enumerate(COLS):
                    if key == "sel":
                        it = QTableWidgetItem()
                        it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                        it.setCheckState(Qt.Checked)
                        it.setData(Qt.UserRole, f.id())
                        self.table.setItem(r, c, it)
                    elif key == "thumb":
                        btn = QPushButton()
                        btn.setFlat(True)
                        btn.setToolTip("Open the photo")
                        pm = load_thumb(path)
                        if pm.isNull():
                            btn.setText("n/a")
                        else:
                            btn.setIcon(QIcon(pm))
                            btn.setIconSize(pm.size())
                        btn.clicked.connect(lambda _c, p=path, t=vals["title"]: self._open(p, t))
                        self.table.setCellWidget(r, c, btn)
                    else:
                        it = QTableWidgetItem(vals[key])
                        if key not in EDITABLE:
                            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                        self.table.setItem(r, c, it)
            self.table.setColumnWidth(0, 45)
            self.table.setColumnWidth(1, THUMB + 12)
            for c in (2, 6, 7, 8, 9, 10, 11):
                self.table.resizeColumnToContents(c)
            self.table.setColumnWidth(3, 150)
            self.table.setColumnWidth(5, 135)
            self.table.setColumnWidth(12, 150)
            self.table.setColumnWidth(13, 260)
            self.table.setColumnWidth(14, 220)
        finally:
            self.table.blockSignals(False)
            self.table.itemChanged.connect(self._edited)
            QApplication.restoreOverrideCursor()

    def _fid(self, row):
        return self.table.item(row, 0).data(Qt.UserRole)

    # -- actions
    def _open(self, path, title):
        v = PhotoViewer(path, title or os.path.basename(path), self)
        self._viewers.append(v)
        v.show()

    def _check_all(self, state):
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.Checked if state else Qt.Unchecked)

    def _checked_rows(self):
        rows = [r for r in range(self.table.rowCount()) if self.table.item(r, 0).checkState() == Qt.Checked]
        return rows

    def _highlight(self):
        rows = self._checked_rows()
        self.layer.selectByIds([self._fid(r) for r in rows])
        if rows:
            self.iface.mapCanvas().zoomToSelected(self.layer)

    def _edited(self, item):
        key = COLS[item.column()][0]
        if key not in EDITABLE:
            return
        fid = self._fid(item.row())
        text = item.text().strip()
        idx = self.layer.fields().indexOf(key)
        try:
            if key in ("azimuth", "dip"):
                if text == "":
                    val = None
                else:
                    val = float(text.replace(",", "."))
                    lo, hi = (0, 360) if key == "azimuth" else (-90, 90)
                    if not lo <= val <= hi:
                        raise ValueError("%s must be between %d and %d" % (key.upper(), lo, hi))
            else:
                val = text
        except ValueError as e:
            QMessageBox.warning(self, "beePic", "Invalid value: %s" % e)
            f = next(self.layer.getFeatures(QgsFeatureRequest(fid)))
            self.table.blockSignals(True)
            item.setText(_txt(f[key], 1 if key in ("azimuth", "dip") else None))
            self.table.blockSignals(False)
            return
        if self.layer.isEditable():
            self.layer.changeAttributeValue(fid, idx, val)
        else:
            self.layer.dataProvider().changeAttributeValues({fid: {idx: val}})
        self.layer.triggerRepaint()

    def _book(self):
        rows = self._checked_rows()
        if not rows:
            QMessageBox.warning(self, "beePic", "Select at least one photo in the «Sel.» column.")
            return
        labels = [lab for key, lab in COLS if key not in ("sel", "thumb")]
        proj = QgsProject.instance().homePath() or os.path.expanduser("~")
        default = os.path.join(proj, "beepic", "photobook_beePic.pdf")
        dlg = BookDialog(self, labels, default)
        if dlg.exec_() != QDialog.Accepted:
            return
        o = dlg.result_values()
        items = []
        for r in rows:
            vals = {}
            for c, (key, lab) in enumerate(COLS):
                if key not in ("sel", "thumb"):
                    vals[lab] = self.table.item(r, c).text()
            label = vals["Title"] or vals["File"]
            items.append(dict(path=vals["Path"], label=label, values=vals))
        os.makedirs(os.path.dirname(o["path"]) or ".", exist_ok=True)
        pd = QProgressDialog("Creating the photobook…", "Cancel", 0, len(items), self)
        pd.setWindowModality(Qt.WindowModal)
        pd.setMinimumDuration(0)

        def prog(i, n):
            pd.setValue(i)
            QApplication.processEvents()
            return not pd.wasCanceled()

        try:
            ok, errs = make_photobook(o["path"], o["title"], o["author"], items, o["fields"],
                                      o["per_page"], o["landscape"], prog)
        except Exception as e:  # noqa
            pd.close()
            QMessageBox.critical(self, "beePic", "Error creating the PDF:\n%s" % e)
            return
        pd.close()
        if not ok:
            QMessageBox.information(self, "beePic", "Creation cancelled.")
            return
        msg = "Photobook created:\n%s" % o["path"]
        if errs:
            msg += "\n\nUnreadable photos:\n" + "\n".join(errs)
        QMessageBox.information(self, "beePic", msg)
