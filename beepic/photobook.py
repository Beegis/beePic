# -*- coding: utf-8 -*-
"""PDF photobook generation (cover, index, pages with photos and captions)."""
import math
import os
from datetime import date

from qgis.PyQt.QtCore import Qt, QRectF, QMarginsF
from qgis.PyQt.QtGui import (QPdfWriter, QPainter, QFont, QImageReader, QPageSize, QPageLayout,
                             QPen, QColor, QFontMetricsF)

DPI = 200
FLAGS = int(Qt.AlignLeft) | int(Qt.AlignTop) | int(Qt.TextWordWrap)


def mm(x):
    return x * DPI / 25.4


def _font(pt, bold=False):
    f = QFont()
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


def _load(path, box):
    r = QImageReader(path)
    sz = r.size()
    if sz.isValid() and max(sz.width(), sz.height()) > box:
        sz.scale(int(box), int(box), Qt.KeepAspectRatio)
        r.setScaledSize(sz)
    r.setAutoTransform(True)
    return r.read()


def make_photobook(path, title, author, items, fields, per_page=1, landscape=False, progress=None):
    """items: list of dicts {'path', 'label', 'values': {field name: text}}.
    fields: names of the fields to print in the caption.
    progress(i, n) -> False to cancel. Returns (ok, [errors])."""
    errors = []
    writer = QPdfWriter(path)
    writer.setResolution(DPI)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageOrientation(QPageLayout.Landscape if landscape else QPageLayout.Portrait)
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setTitle(title or "beePic photobook")
    writer.setCreator("beePic")
    p = QPainter(writer)
    W, H = writer.width(), writer.height()
    m = mm(15)
    ink = QColor("#222222")
    n = len(items)

    # ---- cover
    p.setPen(ink)
    p.setFont(_font(34, True))
    p.drawText(QRectF(m, H * 0.28, W - 2 * m, H * 0.2),
               int(Qt.AlignHCenter | Qt.AlignVCenter | Qt.TextWordWrap), title or "Photobook")
    p.fillRect(QRectF(m * 2, H * 0.50, W - 4 * m, mm(1.6)), QColor("#f5b800"))
    if author:
        p.setFont(_font(18))
        p.drawText(QRectF(m, H * 0.53, W - 2 * m, mm(15)), int(Qt.AlignHCenter | Qt.AlignVCenter), author)
    p.setFont(_font(11))
    p.setPen(QColor("#666666"))
    p.drawText(QRectF(m, H - mm(35), W - 2 * m, mm(10)), int(Qt.AlignHCenter | Qt.AlignVCenter),
               "%d photo(s)  ·  %s  ·  created with beePic" % (n, date.today().strftime("%Y-%m-%d")))

    # ---- layout
    line_h = mm(9)
    idx_cap = max(1, int((H - 2 * m - mm(25) - mm(12)) / line_h))
    idx_pages = max(1, math.ceil(n / idx_cap))
    first_photo_page = 2 + idx_pages
    page_of = [first_photo_page + i // per_page for i in range(n)]

    # ---- index
    for ip in range(idx_pages):
        writer.newPage()
        p.setPen(ink)
        if ip == 0:
            p.setFont(_font(24, True))
            p.drawText(QRectF(m, m, W - 2 * m, mm(15)), int(Qt.AlignLeft | Qt.AlignVCenter), "Index")
            p.fillRect(QRectF(m, m + mm(16), W - 2 * m, mm(0.8)), QColor("#f5b800"))
        y = m + mm(25)
        p.setFont(_font(11))
        fm = QFontMetricsF(p.font())
        for i in range(ip * idx_cap, min(n, (ip + 1) * idx_cap)):
            txt = fm.elidedText("%d.  %s" % (i + 1, items[i]["label"]), Qt.ElideRight, W - 2 * m - mm(20))
            p.setPen(ink)
            p.drawText(QRectF(m, y, W - 2 * m - mm(20), line_h), int(Qt.AlignLeft | Qt.AlignVCenter), txt)
            p.drawText(QRectF(W - m - mm(18), y, mm(18), line_h), int(Qt.AlignRight | Qt.AlignVCenter),
                       str(page_of[i]))
            tw = fm.horizontalAdvance(txt)
            p.setPen(QPen(QColor("#bbbbbb"), 1, Qt.DotLine))
            yy = y + line_h * 0.78
            p.drawLine(int(m + tw + mm(2)), int(yy), int(W - m - mm(20)), int(yy))
            y += line_h
        p.setPen(QColor("#666666"))
        p.setFont(_font(9))
        p.drawText(QRectF(0, H - mm(12), W, mm(8)), int(Qt.AlignHCenter | Qt.AlignVCenter), str(2 + ip))

    # ---- photo pages
    if per_page == 1:
        cols, rows = 1, 1
    elif per_page == 2:
        cols, rows = (2, 1) if landscape else (1, 2)
    else:
        cols, rows = 2, 2
    gap = mm(7)
    area_w, area_h = W - 2 * m, H - 2 * m - mm(8)
    cw = (area_w - gap * (cols - 1)) / cols
    ch = (area_h - gap * (rows - 1)) / rows
    cap_pt = {1: 11, 2: 10}.get(per_page, 8.5)

    for i, it in enumerate(items):
        if progress and progress(i, n) is False:
            p.end()
            return False, errors
        slot = i % per_page
        if slot == 0:
            writer.newPage()
            p.setPen(QColor("#666666"))
            p.setFont(_font(9))
            p.drawText(QRectF(0, H - mm(12), W, mm(8)), int(Qt.AlignHCenter | Qt.AlignVCenter),
                       str(page_of[i]))
        r_i, c_i = divmod(slot, cols)
        x0 = m + c_i * (cw + gap)
        y0 = m + r_i * (ch + gap)

        lines = ["%s: %s" % (f, it["values"].get(f, "")) for f in fields if it["values"].get(f, "") != ""]
        caption = "\n".join(lines)
        p.setFont(_font(cap_pt))
        p.setPen(ink)
        cap_h = 0.0
        if caption:
            cap_h = min(p.boundingRect(QRectF(0, 0, cw, 100000), FLAGS, caption).height(), ch * 0.45)
        img_h = ch - cap_h - (mm(3) if caption else 0)

        img = _load(it["path"], max(cw, img_h) * 1.05)
        if img.isNull():
            errors.append(it["path"])
            p.setPen(QColor("#aa0000"))
            p.drawText(QRectF(x0, y0, cw, img_h), int(Qt.AlignCenter), "Image not available")
        else:
            k = min(cw / img.width(), img_h / img.height())
            tw, th = img.width() * k, img.height() * k
            target = QRectF(x0 + (cw - tw) / 2, y0 + (img_h - th) / 2, tw, th)
            p.drawImage(target, img)
            p.setPen(QPen(QColor("#bbbbbb"), 2))
            p.drawRect(target)
        if caption:
            p.setPen(ink)
            p.setFont(_font(cap_pt))
            p.drawText(QRectF(x0, y0 + img_h + mm(3), cw, cap_h), FLAGS, caption)

    p.end()
    return True, errors
