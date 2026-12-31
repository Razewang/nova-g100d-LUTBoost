"""Windows desktop frontend. Drop files, edit per-LUT metadata, export offline."""
import sys
from pathlib import Path
import os
from copy import deepcopy

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

import nova_lut as lut
from nova_lut import gate as g

STYLE = """
QWidget {background:#171a1e; color:#ebedf1; font-size:14px}
QFrame#panel {background:#202429; border:1px solid #30353c; border-radius:12px}
QLabel, QCheckBox {background:transparent}
QLabel#brand {font-size:23px; font-weight:700; letter-spacing:1px}
QLabel#head {font-size:17px; font-weight:600}
QLabel#quiet, QLabel#count {color:#abb5c1; font-size:12px}
QLabel#info {color:#97dfc8; font-size:13px}
QScrollBar:vertical {width:7px; background:transparent}
QScrollBar::handle:vertical {background:#535e65; border-radius:3px; min-height:20px}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:transparent}
QLineEdit, QComboBox {background:#15181c; border-radius:6px; border:1px solid #3b4149;
   padding:6px 9px; min-height:22px; selection-background-color:#326958}
QLineEdit:focus, QComboBox:focus {border:1px solid #7bd6bb}
QPushButton {background:#30363d; border:1px solid #414852; border-radius:7px;
    font-weight:500; padding:7px 14px; min-height:21px}
QPushButton:hover {background:#3d4650}
QPushButton:pressed {background:#24292e}
QPushButton#primary {background:#97e6cb; border:none; color:#102b24; font-size:15px;
    padding:11px 23px; font-weight:600}
QPushButton#primary:hover {background:#b5f5df}
QPushButton#plain {color:#a9dcca; padding:4px; background:transparent; border:none}
QPushButton#plain:hover {color:white}
QPushButton:disabled, QPushButton#primary:disabled {color:#7f8994; background:#2b3036}
QListWidget {border:none; background:transparent; outline:0}
QListWidget::item {color:#ccd5df; padding:11px 10px; border-radius:6px; margin-bottom:3px}
QListWidget::item:hover {background:#30353c}
QListWidget::item:selected {background:#304941; color:#b2f1db}
QCheckBox {spacing:9px; font-weight:600}
QProgressBar {border:0; background:#3b4149; border-radius:2px; max-height:4px}
QProgressBar::chunk {background:#97e6cb; border-radius:2px}
QToolTip {color:#e4eceb; background:#283530; border:1px solid #3e574e}
"""


def logo():
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#20372f"))
    p.drawRoundedRect(0, 0, 64, 64, 14, 14)
    for i, c in enumerate(("#9ce6cb", "#cbe8a5", "#f1ad82")):
        p.setBrush(QColor(c))
        p.drawRoundedRect(12 + 15*i, 12 + 7*i, 10, 40 - 7*i, 3, 3)
    p.end()
    return pix


def label(text="", kind=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(kind)
    return w


def button(text, callback, kind=""):
    b = QPushButton(text)
    b.setObjectName(kind)
    b.clicked.connect(callback)
    b.setCursor(Qt.PointingHandCursor)
    return b


def row(*items):
    line = QHBoxLayout()
    line.setSpacing(10)
    for item in items:
        if item is None:
            line.addStretch()
        else:
            line.addWidget(item)
    return line


def panel(parent, stretch):
    box = QFrame()
    box.setObjectName("panel")
    parent.addWidget(box, stretch)
    v = QVBoxLayout(box)
    v.setContentsMargins(19, 17, 19, 17)
    v.setSpacing(12)
    return v


def ramps(job):
    cube, _, _ = lut.parse(job)
    lift = job.meta["BASE"] == "VLOG"
    f = lut.mapper(cube, lift)
    tab = g.fit(f, *lut.samples(lift, lift), vlog=lift)
    x = np.linspace(0, 1, 640)[:, None]
    values = []
    for lo, hi in (([0,0,0], [1,1,1]), ([.08,.26,.55], [.85,.94,1]), ([.25,.11,.07], [1,.83,.68])):
        pts = g.rgb2ycc((1-x)*lo + x*hi)
        for ycc in (f(pts), g.hardware(tab, pts)):
            v = np.clip(np.rint(g.ycc2rgb(ycc)*255), 0, 255).astype(np.uint8)
            values.append(np.ascontiguousarray(v))
    return values


class Worker(QThread):
    step = Signal(int, str)

    def __init__(self, jobs, folder, optimize):
        super().__init__()
        self.jobs, self.folder, self.optimize = deepcopy(jobs), folder, optimize
        self.errors, self.preview, self.done = [], None, []

    def run(self):
        for i, job in enumerate(self.jobs):
            if self.isInterruptionRequested():
                break
            self.step.emit(i, job.filename)
            try:
                if self.folder is None:
                    self.preview = ramps(job)
                else:
                    self.done.append(lut.save(job, self.folder, self.optimize))
            except Exception as exc:
                self.errors.append(f"{job.source.name} · {exc}")


class Studio(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NOVA LUT Studio  ·  G100D")
        self.setWindowIcon(QIcon(logo()))
        self.setAcceptDrops(True)
        self.resize(994, 709)
        self.jobs, self.fields, self.counts = [], {}, {}
        self.loading, self.worker, self.folder = False, None, None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(15)
        icon = label()
        icon.setPixmap(logo().scaled(37, 37, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        root.addLayout(row(icon, label("NOVA", "brand"), label("LUT Studio", "head"), None,
                           label("DC-G100D    /    MULTI M1 N9", "quiet")))
        self.content = QWidget()
        grid = QHBoxLayout(self.content)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(14)
        root.addWidget(self.content, 1)
        left, self.right = panel(grid, 31), panel(grid, 69)
        self.queue = QListWidget()
        self.queue.setTextElideMode(Qt.ElideMiddle)
        self.queue.currentRowChanged.connect(self.select)
        self.total = label("0 / 128", "quiet")
        left.addLayout(row(label("转换队列", "head"), None, self.total))
        left.addWidget(button("＋  导入 LUT", self.browse))
        left.addWidget(label("可拖入 CUBE、CUB、VLT 文件", "quiet"))
        left.addWidget(self.queue, 1)
        left.addLayout(row(button("移除选中", self.remove, "plain"), None,
                           button("清空", self.clear_all, "plain")))
        self.source = label("等待导入", "info")
        self.right.addLayout(row(label("机内信息", "head"), self.source, None,
                                 button("对比色阶", self.preview, "plain")))
        form = QGridLayout()
        form.setHorizontalSpacing(19)
        form.setVerticalSpacing(10)
        form.setColumnStretch(0, 1)
        form.setColumnStretch(1, 1)
        self.right.addLayout(form)
        for i, key in enumerate(("STEM","ID","NAME","GROUP","BASE","OPACITY","ORDER","VERSION","AUTHOR","DESC")):
            cell = QVBoxLayout()
            cell.setSpacing(4)
            title = lut.LABELS.get(key, "短文件名") + {"STEM":"  ·  .CUB", "OPACITY":"  ·  %"}.get(key, "")
            count = self.counts[key] = label("", "count")
            cell.addLayout(row(label(title), None, count))
            if key == "BASE":
                w = QComboBox()
                w.addItem("相机风格   /   CAMERA", "CAMERA")
                w.addItem("V-Log L   /   VLOG", "VLOG")
                w.currentIndexChanged.connect(self.edited)
            else:
                w = QLineEdit()
                w.setPlaceholderText(dict(ORDER="留空为 65535", OPACITY="留空沿用机内强度",
                                          DESC="单行显示，建议简短", AUTHOR="可选", VERSION="可选").get(key, "必填"))
                w.textChanged.connect(self.edited)
            w.setToolTip("只填主文件名，不含 .CUB" if key == "STEM" else f"#NOVA_{key}")
            cell.addWidget(w)
            self.fields[key] = w
            form.addLayout(cell, i//2, i%2)
        self.right.addLayout(row(label("按 UTF-8 字节计数，常用汉字占 3 字节", "quiet"), None,
                                 button("将分类和基底应用到全部", self.apply_group, "plain")))
        self.right.addStretch()
        self.fit = QCheckBox("N9 防断层拟合")
        self.fit.setChecked(True)
        self.fit.toggled.connect(self.update_status)
        self.right.addLayout(row(self.fit, None, label("9 × 9 × 9   /   6 bit   /   双表", "quiet")))
        self.hint = label("", "quiet")
        self.right.addWidget(self.hint)
        bottom = QHBoxLayout()
        foot = QVBoxLayout()
        self.destination = label("请先选择输出目录", "quiet")
        self.destination.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status = label("", "info")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        foot.addWidget(self.destination)
        foot.addWidget(self.status)
        self.choose = button("选择目录", self.pick_folder)
        self.show_folder = button("打开", self.open_folder, "plain")
        self.go = button("导出全部", self.export, "primary")
        self.stop = button("完成当前后停止", self.cancel)
        self.stop.hide()
        bottom.addLayout(foot, 1)
        for b in (self.show_folder, self.choose, self.stop, self.go):
            bottom.addWidget(b)
        root.addLayout(bottom)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        root.addWidget(self.progress)
        self.select(-1)

    def browse(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择 3D LUT", "", "3D LUT (*.cube *.cub *.vlt)")
        self.add(files)

    def add(self, files):
        if self.worker:
            return
        errors = []
        for p in files:
            try:
                job = lut.inspect(p)
                if any(job.source == x.source for x in self.jobs):
                    continue
                if len(self.jobs) >= 128:
                    errors.append("队列已达机内上限 128 张")
                    break
                self.jobs.append(job)
                item = QListWidgetItem(job.source.name)
                item.setToolTip(str(job.source))
                self.queue.addItem(item)
            except (OSError, ValueError) as err:
                errors.append(f"{Path(p).name} · {err}")
        if self.jobs and self.queue.currentRow() < 0:
            self.queue.setCurrentRow(0)
        self.update_status()
        if errors:
            QMessageBox.warning(self, "部分文件未导入", "\n".join(errors[:8]))

    def dragEnterEvent(self, event):
        if not self.worker and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.add([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])

    def remove(self):
        i = self.queue.currentRow()
        if i >= 0:
            self.queue.blockSignals(True)
            self.jobs.pop(i)
            self.queue.takeItem(i)
            self.queue.blockSignals(False)
            self.queue.setCurrentRow(min(i, len(self.jobs)-1))
            self.select(self.queue.currentRow())

    def clear_all(self):
        self.jobs.clear()
        self.queue.clear()
        self.select(-1)

    def select(self, i):
        self.loading = True
        job = self.jobs[i] if 0 <= i < len(self.jobs) else None
        kind = "N9 文件" if job and job.fitted else "NOVA" if job and job.tagged else "原表"
        self.source.setText(f"{job.size}³  ·  {kind}" if job else "等待导入")
        for k, w in self.fields.items():
            w.setEnabled(bool(job))
            text = (job.stem if k == "STEM" else job.meta[k]) if job else ""
            if k == "BASE":
                w.setCurrentIndex(w.findData(text))
            else:
                w.setText(text)
        self.loading = False
        self.update_status()

    def edited(self):
        i = self.queue.currentRow()
        if self.loading or i < 0:
            return
        job = self.jobs[i]
        job.stem = self.fields["STEM"].text()
        for k in job.meta:
            w = self.fields[k]
            job.meta[k] = (w.currentData() or "") if k == "BASE" else w.text()
        self.update_status()

    def apply_group(self):
        if not self.jobs:
            return
        current = self.jobs[self.queue.currentRow()]
        for job in self.jobs:
            for key in ("GROUP", "BASE"):
                job.meta[key] = current.meta[key]
        self.update_status()

    def message(self, text, bad=False):
        self.status.setText(text)
        self.status.setToolTip(text)
        self.status.setStyleSheet("color:#ffa995" if bad else "color:#97dfc8")

    def update_status(self):
        self.hint.setText("保留原表，写入两张优化表。旧版 NOVA 仍可读取原表。" if self.fit.isChecked()
                          else "仅导出带文字信息的普通 CUB，移除已有的 N9 优化表。")
        self.total.setText(f"{len(self.jobs)} / 128")
        self.show_folder.setEnabled(bool(self.folder and self.folder.exists()))
        for k, limit in dict(STEM=8, **lut.LIMITS).items():
            used = len(self.fields[k].text().encode())
            self.counts[k].setText(f"{used} / {limit}")
            self.counts[k].setStyleSheet("color:#ffa995" if used > limit else "")
        self.go.setEnabled(False)
        if not self.jobs:
            self.message("导入后可编辑中文名称、分类与简介")
            return
        try:
            for j in self.jobs:
                lut.validate(j)
        except ValueError as exc:
            self.message(f"{j.source.name} · {exc}", True)
            return
        self.go.setEnabled(True)
        self.message(f"将生成 {len(self.jobs)} 份 CUB，保留源文件")

    def pick_folder(self):
        base = QFileDialog.getExistingDirectory(self, "选择输出位置，自动建立 LUTS 子目录")
        if base:
            folder = Path(base)
            self.folder = folder if folder.name.upper() == "LUTS" else folder/"LUTS"
            self.destination.setText(str(self.folder))
            self.destination.setToolTip(str(self.folder))
            self.update_status()

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def export(self):
        if not self.folder:
            self.pick_folder()
        if self.folder:
            try:
                lut.prepare(self.jobs, self.folder)
            except (ValueError, OSError) as err:
                QMessageBox.warning(self, "导出前检查", str(err))
                return
            self.start(Worker(self.jobs, self.folder, self.fit.isChecked()))

    def preview(self):
        if self.jobs:
            self.start(Worker([self.jobs[self.queue.currentRow()]], None, True))

    def start(self, worker):
        self.worker = worker
        self.content.setEnabled(False)
        self.choose.setEnabled(False)
        self.go.hide()
        self.stop.setVisible(len(worker.jobs)>1)
        self.progress.setRange(0, len(worker.jobs) if len(worker.jobs)>1 else 0)
        self.progress.show()
        worker.step.connect(self.step)
        worker.finished.connect(self.finished)
        worker.start()

    def step(self, i, filename):
        self.message(f"正在处理  {i+1} / {len(self.worker.jobs)}    {filename}")
        self.progress.setValue(i)

    def cancel(self):
        self.worker.requestInterruption()
        self.stop.hide()

    def finished(self):
        w, self.worker = self.worker, None
        self.content.setEnabled(True)
        self.choose.setEnabled(True)
        self.go.show()
        self.progress.hide()
        self.stop.hide()
        self.update_status()
        if w.folder:
            self.message(f"已导出 {len(w.done)} / {len(w.jobs)} 份，写入后已核对文件", bool(w.errors))
        if w.errors:
            box = QMessageBox(QMessageBox.Warning, "处理失败", w.errors[0], parent=self)
            box.setDetailedText("\n".join(w.errors))
            box.exec()
        elif w.preview:
            self.show_preview(w.preview)
        w.deleteLater()

    def show_preview(self, values):
        dlg = QDialog(self)
        dlg.setWindowTitle("N9 色阶对比")
        v = QVBoxLayout(dlg)
        v.setContentsMargins(22, 22, 22, 22)
        job = self.jobs[self.queue.currentRow()]
        base = "模拟 V-Log L" if job.meta["BASE"] == "VLOG" else "相机风格"
        v.addWidget(label(f"{job.meta['NAME']}   /   {base}   /   100%", "head"))
        for i, ramp in enumerate(values):
            if i % 2 == 0:
                v.addSpacing(8)
                v.addWidget(label(("灰阶", "天空蓝", "肤色")[i//2], "info"))
            image = QImage(ramp.data, len(ramp), 1, len(ramp)*3, QImage.Format_RGB888)
            swatch = label()
            swatch.setPixmap(QPixmap.fromImage(image).scaled(640, 32))
            v.addLayout(row(label(("原表目标","N9 模拟")[i%2]), swatch))
        v.addSpacing(10)
        v.addWidget(label("合成渐变使用同一组输入。N9 模拟采用 6 位表插值，显示效果受屏幕限制。", "quiet"))
        dlg.exec()

    def closeEvent(self, event):
        if self.worker:
            self.cancel()
            self.message("正在完成当前文件，请稍后关闭")
            event.ignore()
        else:
            event.accept()


def self_test(app, window):
    """Run the packaged import, Qt worker, write, calibration and read-back paths."""
    import tempfile
    import time
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "旅行.cube"
        src.write_bytes(b"LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n")
        window.add([src])
        window.fields["GROUP"].setText("日常")
        window.fields["NAME"].setText("城市日落")
        window.fields["DESC"].setText("中文简介")
        window.fields["BASE"].setCurrentIndex(1)
        window.folder = Path(tmp) / "LUTS"
        window.export()
        limit = time.monotonic() + 60
        while window.worker:
            app.processEvents()
            if time.monotonic() > limit:
                raise RuntimeError("Self-test timed out")
            time.sleep(.01)
        output = next(window.folder.glob("*.CUB"))
        job = lut.inspect(output)
        assert job.meta == window.jobs[0].meta and job.meta["NAME"] == "城市日落"
        assert job.meta["BASE"] == "VLOG" and job.fitted
        raw, lift = lut.decode_tables(output.read_bytes())
        assert np.array_equal(raw, g.to6(g.GRID)) and not np.array_equal(raw, lift)
        assert len(ramps(job)) == 6
    return 0


def main():
    check = sys.argv[1:] == ["--self-test"]
    if check:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Microsoft YaHei UI"))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Studio()
    if check:
        return self_test(app, window)
    window.show()
    window.add(sys.argv[1:])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
