from __future__ import annotations

import html
import json
import os
from pathlib import Path
import threading
import uuid
import webbrowser

from PyQt5.QtCore import Qt, QObject, QThread, pyqtSignal, QTimer, QPoint, QRectF, QUrl
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF, QFont, QIcon, QPixmap, QDesktopServices
from PyQt5.QtWidgets import (QApplication, QWidget, QFrame, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QPlainTextEdit, QLineEdit, QComboBox, QScrollArea, QStackedWidget,
    QTextBrowser, QFileDialog, QMessageBox, QSystemTrayIcon, QMenu, QSizeGrip)

from .storage import Store, now, atomic_write, note_markdown
from .auth import Auth
from .network import stream_response
from .bridge import Bridge, export_extension

STYLE = """
QWidget {font-family:'Microsoft YaHei UI','Segoe UI'; font-size:13px; color:#564c56;}
QWidget#window {background:#fffaf6; border:1px solid #eedfe4; border-radius:19px;}
QFrame#header {background:#fff3f1; border-top-left-radius:19px; border-top-right-radius:19px;}
QLabel#brand {font-size:18px; font-weight:700; color:#534450;}
QLabel#sub {font-size:11px; color:#a08693;}
QLabel#eyebrow {font-size:10px; font-weight:600; letter-spacing:2px; color:#bd849a;}
QLabel#hero {font-size:21px; font-weight:700; color:#5a4657;}
QLabel#muted {color:#a08d98; font-size:11px;}
QLabel#section {font-size:15px; font-weight:700; color:#65505d;}
QPushButton {background:#fff; border:1px solid #eddee4; border-radius:11px; padding:8px 13px;}
QPushButton:hover {background:#fff0f4; border-color:#e7b5c8;}
QPushButton:pressed {background:#f6dce6;}
QPushButton:disabled {color:#b9acb3; background:#f7f2f3; border-color:#eee5e8;}
QPushButton#primary {background:#d9809f; border-color:#d9809f; color:white; font-weight:600;}
QPushButton#primary:hover {background:#c96e90;}
QPushButton#primary:disabled {background:#dfc4cf; border-color:#dfc4cf;}
QPushButton#signin {background:#333138; border-color:#333138; color:white; font-weight:600; padding:12px;}
QPushButton#signin:hover {background:#514b55;}
QPushButton#tool {background:transparent; border:none; padding:5px; border-radius:9px; font-size:16px;}
QPushButton#tool:checked {background:#f2d8e3; color:#aa557c;}
QPushButton#nav {background:transparent; border:none; color:#9f8d98; padding:8px 14px;}
QPushButton#nav:checked {background:white; color:#af5d81; font-weight:700; border:1px solid #eedde5;}
QPushButton#chip {background:#fff9fb; border:1px solid #efdce4; color:#ac718b; border-radius:12px; font-size:11px; padding:5px 9px;}
QFrame#card {background:#fff; border:1px solid #eee0e6; border-radius:15px;}
QFrame#mint {background:#edf7f2; border:1px solid #d9ebe2; border-radius:13px;}
QFrame#quote {background:#f7f1fa; border:1px solid #e8deee; border-radius:13px;}
QFrame#compose {background:#fff; border:1px solid #e5cfda; border-radius:15px;}
QLineEdit,QComboBox {background:#fff; border:1px solid #e7d9e2; border-radius:9px; padding:8px; selection-background-color:#eab9cd;}
QLineEdit:focus,QComboBox:focus {border-color:#d995af;}
QComboBox::drop-down {border:0; width:22px;}
QPlainTextEdit {background:transparent; border:none; padding:1px; selection-background-color:#eab9cd;}
QTextBrowser {background:transparent; border:none; selection-background-color:#eab9cd;}
QScrollArea {background:transparent; border:0;}
QScrollArea > QWidget > QWidget {background:transparent;}
QScrollBar:vertical {background:transparent; width:6px; margin:2px;}
QScrollBar::handle:vertical {background:#e3cbd5; border-radius:3px; min-height:24px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QLabel#toast {background:#655563; color:#fff; padding:9px 13px; border-radius:11px; font-size:12px;}
QSizeGrip {background:transparent; width:14px; height:14px;}
"""


def label(text, name="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(text, callback=None, name="", tip=""):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setCursor(Qt.PointingHandCursor)
    if callback:
        widget.clicked.connect(callback)
    if tip:
        widget.setToolTip(tip)
    return widget


def box(name="card", margins=16):
    frame = QFrame()
    frame.setObjectName(name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(margins, margins, margins, margins)
    layout.setSpacing(9)
    return frame, layout


def row(*widgets):
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


class Cat(QWidget):
    def __init__(self, size=92):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.width()/100, self.height()/100)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#fae9e7"))
        p.drawEllipse(QRectF(5, 7, 90, 90))
        p.setPen(QPen(QColor("#9a7481"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor("#fffdf5"))
        from PyQt5.QtCore import QPointF
        p.drawPolygon(QPolygonF([QPointF(24, 43), QPointF(23, 19), QPointF(43, 32)]))
        p.drawPolygon(QPolygonF([QPointF(59, 31), QPointF(78, 19), QPointF(78, 44)]))
        p.drawRoundedRect(QRectF(20, 31, 62, 49), 24, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#efb6c5"))
        p.drawEllipse(QRectF(27, 55, 12, 7))
        p.drawEllipse(QRectF(64, 55, 12, 7))
        p.setPen(QPen(QColor("#6d555f"), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(38, 48, 38, 52)
        p.drawLine(64, 48, 64, 52)
        p.setPen(QPen(QColor("#9e6e80"), 1.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(49, 56, 53, 56)
        p.drawLine(51, 56, 51, 60)
        p.drawArc(QRectF(43, 56, 8, 9), 180*16, 160*16)
        p.drawArc(QRectF(51, 56, 8, 9), 200*16, 160*16)
        p.setPen(QPen(QColor("#a4c2b2"), 2))
        p.setBrush(QColor("#d3e8dd"))
        p.drawRoundedRect(QRectF(34, 73, 37, 17), 4, 4)
        p.drawLine(52, 76, 52, 88)
        p.end()


class Worker(QThread):
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)
    delta = pyqtSignal(str)
    browser = pyqtSignal(str)

    def __init__(self, task):
        super().__init__()
        self.task = task
        self.cancel = threading.Event()

    def run(self):
        try:
            result = self.task(self)
            self.succeeded.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc) if isinstance(exc, RuntimeError) else "操作没有完成，请检查网络或稍后重试。")


class Signals(QObject):
    selection = pyqtSignal(object)


class Header(QFrame):
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.offset = event.globalPos() - self.window().frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and hasattr(self, "offset"):
            self.window().move(event.globalPos() - self.offset)

    def mouseDoubleClickEvent(self, event):
        pass


class MessageCard(QFrame):
    def __init__(self, text, assistant=False):
        super().__init__()
        self.setObjectName("card" if assistant else "mint")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 11, 13, 12)
        layout.addWidget(label("小爪的解释" if assistant else "我的问题", "muted"))
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(self.open_link)
        self.browser.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.browser.document().setDefaultStyleSheet("pre {background:#f5eef3; padding:8px; white-space:pre-wrap;} code {font-family:Consolas;} p {line-height:1.6;}")
        layout.addWidget(self.browser)
        self.set_text(text)

    def set_text(self, text):
        self.browser.setMarkdown(text)
        QTimer.singleShot(0, self.fit)

    def fit(self):
        self.browser.document().setTextWidth(max(200, self.browser.viewport().width()-8))
        self.browser.setFixedHeight(max(30, int(self.browser.document().size().height())+12))

    def resizeEvent(self, event):
        QTimer.singleShot(0, self.fit)
        super().resizeEvent(event)

    @staticmethod
    def open_link(url):
        if url.scheme() in {"http", "https"}:
            QDesktopServices.openUrl(url)


class Window(QWidget):
    def __init__(self, store, smoke=False):
        super().__init__()
        self.store = store
        self.auth = Auth(store)
        self.smoke = smoke
        self.setObjectName("window")
        self.setWindowTitle("AskPaw · 学习小爪")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setMinimumSize(410, 640)
        self.resize(480, 780)
        self.setStyleSheet(STYLE)
        self.jobs = set()
        self.chat_worker = None
        self.auth_worker = None
        self.quitting = False
        self.cards = []
        self.model_catalog = []
        threads = store.data["threads"]
        self.thread = threads[-1] if threads else self.fresh_thread()
        self.pending_quote = ""
        self.partial = ""
        self.bridge = None
        self.signals = Signals()
        self.signals.selection.connect(self.take_selection)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = Header()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(15, 10, 12, 10)
        hl.addWidget(Cat(44))
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(label("学习小爪", "brand"))
        names.addWidget(label("AskPaw · 陪你把知识弄明白", "sub"))
        hl.addLayout(names)
        hl.addStretch()
        self.pin = button("⌖", self.toggle_pin, "tool", "置顶 / 取消置顶")
        self.pin.setCheckable(True)
        self.pin.setChecked(store.data["settings"].get("pinned", True))
        hl.addWidget(self.pin)
        hl.addWidget(button("—", self.hide, "tool", "收起到托盘"))
        hl.addWidget(button("×", self.close, "tool", "关闭到托盘"))
        root.addWidget(header)

        nav = QHBoxLayout()
        nav.setContentsMargins(18, 12, 18, 6)
        self.nav_buttons = []
        for i, text in enumerate(["聊一聊", "小笔记", "设置"]):
            b = button(text, lambda checked=False, index=i: self.show_tab(index), "nav")
            b.setCheckable(True)
            b.setChecked(i == 0)
            self.nav_buttons.append(b)
            nav.addWidget(b)
        nav.addStretch()
        root.addLayout(nav)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.make_chat()
        self.make_notes()
        self.make_settings()
        bottom = QHBoxLayout()
        bottom.setContentsMargins(19, 2, 4, 3)
        self.footer = label("本地保存 · 只在发送时请求模型", "muted")
        bottom.addWidget(self.footer)
        bottom.addStretch()
        bottom.addWidget(QSizeGrip(self))
        root.addLayout(bottom)
        self.toast_label = label("", "toast")
        self.toast_label.setParent(self)
        self.toast_label.hide()
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.toast_label.hide)

        self.tray = QSystemTrayIcon(self)
        icon = QPixmap(64, 64)
        icon.fill(QColor("#fff3f1"))
        cat = Cat(64)
        cat.render(icon)
        self.setWindowIcon(QIcon(icon))
        self.tray.setIcon(QIcon(icon))
        self.tray.setToolTip("AskPaw · Ctrl+Alt+Space 呼出并带入剪贴板")
        menu = QMenu()
        menu.addAction("打开学习小爪", self.reveal)
        menu.addAction("带入复制的文字", self.clipboard_quote)
        menu.addSeparator()
        menu.addAction("退出", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.reveal() if reason in {QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick} else None)
        if not smoke:
            self.tray.show()
        self.toggle_pin()
        self.render_thread()
        self.refresh_notes()
        self.update_account()
        if not smoke:
            try:
                self.bridge = Bridge(store.data["bridge_token"], self.signals.selection.emit)
            except OSError:
                self.bridge_label.setText("右键连接端口被占用；快捷键仍可使用。请检查是否已启动另一份小爪。")
            self.register_hotkey()
        geometry = store.data["settings"].get("geometry")
        screen = QApplication.primaryScreen().availableGeometry()
        if geometry and len(geometry) == 4 and screen.intersects(QRectF(*geometry).toRect()):
            self.setGeometry(*geometry)
        else:
            self.move(screen.right()-self.width()-28, screen.top()+max(20, (screen.height()-self.height())//2))

    @staticmethod
    def fresh_thread():
        return {"id": str(uuid.uuid4()), "created": now(), "quote": "", "source": "", "messages": [], "demo": False}

    def make_chat(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 4, 18, 10)
        layout.setSpacing(10)
        bar = row(label("一点点，弄明白", "eyebrow"), None,
                  button("＋ 新话题", self.new_thread, "chip"))
        layout.addLayout(bar)
        self.history = QComboBox()
        self.history.setToolTip("打开之前保存在本机的话题")
        self.history.activated.connect(self.open_thread)
        self.refresh_history()
        layout.addWidget(self.history)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        content = QWidget()
        self.messages_layout = QVBoxLayout(content)
        self.messages_layout.setContentsMargins(0, 3, 2, 3)
        self.messages_layout.setSpacing(12)
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll, 1)
        quote, ql = box("quote", 11)
        ql.addLayout(row(label("正在读的片段", "muted"), None, button("清除", self.clear_quote, "chip")))
        self.quote_view = label("先复制一句不懂的话，再按 Ctrl + Alt + Space。", wrap=True)
        self.quote_view.setMaximumHeight(64)
        ql.addWidget(self.quote_view)
        layout.addWidget(quote)
        self.source = QLineEdit()
        self.source.setPlaceholderText("来源链接 / 章节（可选，右键插件可自动带入）")
        self.source.setMaxLength(8000)
        layout.addWidget(self.source)
        chips = QHBoxLayout()
        for title, text in [("解释一下", "请结合原文解释这个概念，先直观说明，再举一个例子。"),
                            ("举个例子", "请用一个具体的小例子解释原文，并说明容易混淆的地方。"),
                            ("看看代码", "请逐行解释这段代码，说明输入输出；如果涉及张量，请标出形状变化。")]:
            chips.addWidget(button(title, lambda checked=False, t=text: self.fill_prompt(t), "chip"))
        chips.addStretch()
        layout.addLayout(chips)
        compose, cl = box("compose", 10)
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("哪里还没懂？在这里接着问…")
        self.prompt.setFixedHeight(66)
        self.prompt.installEventFilter(self)
        cl.addWidget(self.prompt)
        self.send = button("发送  ↗", self.send_message, "primary")
        self.copy = button("带入原文", self.clipboard_quote, "chip", "只读取一次剪贴板，不自动发送")
        cl.addLayout(row(self.copy, None, label("Ctrl + Enter 发送", "muted"), self.send))
        layout.addWidget(compose)
        self.stack.addWidget(page)

    def make_notes(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 8, 18, 14)
        layout.addLayout(row(label("把弄懂的，留在这里", "section"), None, button("导出全部", self.export_all, "chip")))
        self.note_search = QLineEdit()
        self.note_search.setPlaceholderText("搜索问题、原文或我的理解…")
        self.note_search.textChanged.connect(self.refresh_notes)
        layout.addWidget(self.note_search)
        area = QScrollArea()
        area.setWidgetResizable(True)
        content = QWidget()
        self.notes_layout = QVBoxLayout(content)
        self.notes_layout.setContentsMargins(0, 6, 2, 5)
        self.notes_layout.setSpacing(12)
        area.setWidget(content)
        layout.addWidget(area)
        self.stack.addWidget(page)

    def make_settings(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(18, 8, 18, 14)
        area = QScrollArea()
        area.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 3, 8)
        layout.setSpacing(13)
        account, al = box()
        al.addWidget(label("连接你的 ChatGPT", "section"))
        self.account_label = label("尚未连接", wrap=True)
        al.addWidget(self.account_label)
        self.signin = button("Continue with ChatGPT", self.connect_account, "signin")
        al.addWidget(self.signin)
        self.cancel_auth = button("取消等待授权", self.cancel_login, "chip")
        self.cancel_auth.hide()
        al.addWidget(self.cancel_auth)
        al.addLayout(row(button("管理用量 ↗", self.open_usage, "chip"), None, button("断开连接", self.disconnect, "chip")))
        al.addWidget(label("登录后还需在官方页面同意使用套餐。此版本没有付费 API 回退；授权接入等待你的账号实测。", "muted", True))
        layout.addWidget(account)
        models, ml = box()
        ml.addLayout(row(label("回答用的模型", "section"), None, button("刷新", self.load_models, "chip")))
        self.models = QComboBox()
        self.models.addItem("连接后，从账号读取可用模型", "")
        self.models.currentIndexChanged.connect(self.model_changed)
        ml.addWidget(self.models)
        layout.addWidget(models)
        usage, ul = box("mint")
        ul.addWidget(label("把小爪放在手边", "section"))
        self.hotkey_label = label("复制原文 → Ctrl + Alt + Space 呼出\nCtrl + Enter 发送 · Esc 收起\n标题栏拖动 · 右下角拖动调整大小", wrap=True)
        ul.addWidget(self.hotkey_label)
        self.bridge_label = label("需要右键 AskGPT？导出配套浏览器扩展即可。", "muted", True)
        ul.addWidget(self.bridge_label)
        ul.addWidget(button("导出浏览器右键插件", self.export_browser, "chip"))
        layout.addWidget(usage)
        network, nl = box()
        nl.addWidget(label("网络与数据", "section"))
        self.proxy = QLineEdit(self.store.data["settings"].get("proxy", ""))
        self.proxy.setPlaceholderText("HTTP 代理（可选），如 http://127.0.0.1:7890")
        nl.addWidget(self.proxy)
        nl.addWidget(button("保存网络设置", self.save_proxy, "chip"))
        nl.addWidget(label("不确定端口时先留空。登录使用系统浏览器，模型请求使用这里的代理或系统代理。", "muted", True))
        nl.addWidget(button("打开本地数据文件夹", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.root))), "chip"))
        layout.addWidget(network)
        about, bl = box()
        bl.addWidget(label("AskPaw · 学习小爪 0.1", "section"))
        bl.addWidget(label("一小步，也是在进步。\n笔记与对话保存在本机。只有点击发送时，原文和当前话题的完整问答才会发给模型。", wrap=True))
        bl.addWidget(button("体验离线示例", self.demo, "chip"))
        bl.addWidget(label("本版公式显示为 LaTeX 文本；还不是动态桌宠。浏览器右键只传入材料，不自动询问。", "muted", True))
        bl.addWidget(button("退出小爪", self.quit_app, "chip"))
        layout.addWidget(about)
        layout.addStretch()
        area.setWidget(content)
        outer.addWidget(area)
        self.stack.addWidget(page)

    def show_tab(self, index):
        self.stack.setCurrentIndex(index)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)
        if index == 1:
            self.refresh_notes()

    def toggle_pin(self):
        enabled = self.pin.isChecked()
        was_visible = self.isVisible()
        if os.name == "nt" and hasattr(self, "hotkey_ok") and self.hotkey_ok:
            import ctypes
            ctypes.windll.user32.UnregisterHotKey(int(self.winId()), 1)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, enabled)
        self.store.data["settings"]["pinned"] = enabled
        self.store.flush()
        if was_visible:
            self.show()
        if hasattr(self, "hotkey_ok"):
            self.register_hotkey()

    def register_hotkey(self):
        if os.name != "nt":
            return
        import ctypes
        self.hotkey_ok = bool(ctypes.windll.user32.RegisterHotKey(int(self.winId()), 1, 0x4000 | 0x0002 | 0x0001, 0x20))
        if not self.hotkey_ok:
            self.hotkey_label.setText("Ctrl + Alt + Space 被其他程序占用。可点击托盘图标呼出，再点“带入原文”。\nCtrl + Enter 发送 · Esc 收起")

    def nativeEvent(self, event_type, message):
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == 1:
                self.clipboard_quote()
                return True, 0
        return super().nativeEvent(event_type, message)

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def clipboard_quote(self):
        text = QApplication.clipboard().text().strip()
        if not text:
            self.reveal()
            self.toast("剪贴板没有文字，先选中原文并复制吧。")
            return
        if len(text) > 40000:
            self.reveal()
            self.toast("原文太长，请选取四万字以内的片段。")
            return
        self.take_selection({"text": text, "source": ""})

    def take_selection(self, value):
        if self.chat_worker:
            self.toast("正在回答中，先停止生成再带入新原文。")
            self.reveal()
            return
        if self.thread.get("demo"):
            self.new_thread()
        self.pending_quote = value["text"]
        self.quote_view.setText(self.pending_quote[:170] + ("…" if len(self.pending_quote)>170 else ""))
        self.source.setText(value.get("source", ""))
        self.show_tab(0)
        self.reveal()
        self.prompt.setFocus()
        self.toast("原文已带入，补充问题后再发送。")

    def clear_quote(self):
        if self.chat_worker:
            return
        self.pending_quote = ""
        self.quote_view.setText("原文已清除。你也可以直接问一个小问题。")
        self.source.clear()

    def fill_prompt(self, text):
        self.prompt.setPlainText(text)
        self.prompt.setFocus()

    @staticmethod
    def clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                Window.clear_layout(item.layout())

    def render_thread(self):
        self.clear_layout(self.messages_layout)
        self.cards = []
        self.pending_quote = self.thread.get("quote", "")
        self.source.setText(self.thread.get("source", ""))
        self.quote_view.setText(self.pending_quote[:170] or "先复制一句不懂的话，再按 Ctrl + Alt + Space。")
        if not self.thread["messages"]:
            welcome, wl = box()
            catrow = QHBoxLayout()
            catrow.addWidget(Cat(78))
            title = label("不懂的地方，\n一起拆开看。", "hero", True)
            catrow.addWidget(title, 1)
            wl.addLayout(catrow)
            subtitle = label("一个词、一段代码，或一个小问题。\n把它交给小爪，慢慢弄明白。", "muted", True)
            wl.addWidget(subtitle)
            wl.addLayout(row(button("连接 ChatGPT", lambda: self.show_tab(2), "primary"),
                             button("先看个示例", self.demo, "chip")))
            self.messages_layout.addWidget(welcome)
        else:
            if self.thread.get("demo"):
                self.messages_layout.addWidget(label("离线示例 · 以下内容预先编写，不是模型实时回答", "muted", True))
            for message in self.thread["messages"]:
                self.add_card(message["text"], message["role"] == "assistant")
            actions = QWidget()
            actions.setLayout(row(button("♡ 保存这段问答", self.save_note, "chip"), button("复制回答", self.copy_answer, "chip"), None))
            self.messages_layout.addWidget(actions)
        self.messages_layout.addStretch()
        if self.thread["messages"]:
            QTimer.singleShot(50, self.scroll_bottom)
        else:
            QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(0))

    def add_card(self, text, assistant=False):
        card = MessageCard(text, assistant)
        self.messages_layout.addWidget(card)
        self.cards.append(card)
        return card

    def scroll_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def new_thread(self):
        if self.chat_worker:
            self.toast("先停止当前生成，再开始新话题。")
            return
        if self.thread["messages"]:
            self.persist()
        self.thread = self.fresh_thread()
        self.refresh_history()
        self.prompt.clear()
        self.render_thread()
        self.show_tab(0)

    def persist(self):
        self.thread["source"] = self.source.text().strip()
        self.thread["quote"] = self.pending_quote
        self.store.save_thread(self.thread)
        self.refresh_history()

    def refresh_history(self):
        if not hasattr(self, "history"):
            return
        self.history.blockSignals(True)
        self.history.clear()
        self.history.addItem("当前话题 · 随手问一个小问题", self.thread["id"])
        for thread in reversed(self.store.data["threads"]):
            if thread["id"] == self.thread["id"] or not thread["messages"]:
                continue
            title = thread["messages"][0]["text"].replace("\n", " ")[:30]
            self.history.addItem(("[示例] " if thread.get("demo") else "") + title, thread["id"])
        self.history.blockSignals(False)

    def open_thread(self, index):
        if self.chat_worker:
            self.toast("请先停止当前生成。")
            self.history.setCurrentIndex(0)
            return
        selected = self.history.itemData(index)
        if selected == self.thread["id"]:
            return
        if self.thread["messages"]:
            self.persist()
        target = next((t for t in self.store.data["threads"] if t["id"] == selected), None)
        if target:
            self.thread = target
            self.refresh_history()
            self.render_thread()

    def launch(self, task, done, failed=None):
        worker = Worker(task)
        self.jobs.add(worker)
        worker.succeeded.connect(done)
        worker.failed.connect(failed or self.toast)
        worker.finished.connect(lambda w=worker: self.jobs.discard(w))
        worker.browser.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        worker.start()
        return worker

    def send_message(self):
        if self.chat_worker:
            self.chat_worker.cancel.set()
            self.send.setText("正在停止…")
            self.send.setEnabled(False)
            return
        question = self.prompt.toPlainText().strip()
        if not question:
            self.toast("先写下你想问的问题吧。")
            return
        if len(question) > 16000:
            self.toast("问题太长，请缩短到一万六千字以内。")
            return
        if self.thread.get("demo"):
            self.toast("这是离线示例。点“新话题”后可连接账号真实提问。")
            return
        try:
            status = self.auth.status()
        except RuntimeError as exc:
            self.toast(str(exc))
            return
        if not status["sharing"]:
            self.show_tab(2)
            self.toast("先连接 ChatGPT，并授权使用套餐。")
            return
        model = self.store.data["settings"].get("model", "")
        if model not in {m["slug"] for m in self.model_catalog}:
            self.show_tab(2)
            self.toast("请先刷新并选择账号提供的模型。")
            return
        self.thread["quote"] = self.pending_quote
        self.thread["source"] = self.source.text().strip()
        pending = {"role": "user", "text": question, "created": now(), "quote": self.pending_quote,
                   "source": self.thread["source"]}
        messages = []
        for message in [*self.thread["messages"], pending]:
            content = message["text"]
            if message["role"] == "user" and message.get("quote"):
                content = "待解释的引用材料：\n<quote>\n" + message["quote"] + "\n</quote>\n\n" + ("来源（仅作标注，未读取网页）：" + message.get("source", "") + "\n\n" if message.get("source") else "") + "我的问题：\n" + content
            messages.append({"role": message["role"], "content": content})
        if sum(len(m["content"]) for m in messages) > 140000:
            self.toast("当前话题太长，请新建话题后再问。原对话仍保存在本地。")
            return
        self.clear_layout(self.messages_layout)
        self.cards = []
        for message in [*self.thread["messages"], pending]:
            self.add_card(message["text"], message["role"] == "assistant")
        self.active_card = self.add_card("小爪正在想…", True)
        self.messages_layout.addStretch()
        self.partial = ""
        self.prompt.clear()
        self.send.setText("停止生成")
        self.copy.setEnabled(False)
        self.source.setEnabled(False)
        self.footer.setText("使用 ChatGPT 套餐 · 正在请求")

        def task(worker):
            return stream_response(self.auth.http(), self.auth.access_token(), model, messages,
                                   worker.delta.emit, worker.cancel)

        def done(answer):
            self.thread["messages"].extend([pending, {"role": "assistant", "text": answer, "created": now()}])
            self.persist()
            self.end_chat()
            self.render_thread()
            self.toast("弄懂一点啦，可以继续追问或存成笔记。")

        def failed(error):
            self.active_card.set_text((self.partial + "\n\n---\n\n" if self.partial else "") + "**本次回答未完成**\n\n" + error)
            self.prompt.setPlainText(question)
            self.end_chat()
            self.toast("未完成的回答没有写入对话。问题已放回输入框。", 6500)

        self.chat_worker = self.launch(task, done, failed)
        self.chat_worker.delta.connect(self.on_delta)

    def on_delta(self, text):
        self.partial += text
        self.active_card.set_text(self.partial)
        QTimer.singleShot(20, self.scroll_bottom)

    def end_chat(self):
        self.chat_worker = None
        self.send.setText("发送  ↗")
        self.send.setEnabled(True)
        self.copy.setEnabled(True)
        self.source.setEnabled(True)
        self.footer.setText("本地保存 · 只在发送时请求模型")

    def demo(self):
        if self.chat_worker:
            return
        self.new_thread()
        self.thread.update({"demo": True, "quote": "通过 Embedding 模型将文本映射到向量空间。",
                            "source": "Happy-LLM · 学习示例",
                            "messages": [
                                {"role": "user", "text": "这里的向量是什么？可以举个例子吗？"},
                                {"role": "assistant", "text": "可以先把向量理解成一组**有顺序的数字**。Embedding 模型把一段文字变成这样的数字表示。\n\n例如，模型可能把“猫”和“小猫”映射到方向比较接近的向量；“数据库”的向量可能与它们差得更远。这里描述的是直观关系，实际数值由模型决定。\n\n在 RAG 中，我们把**问题和资料片段**转成向量，再按相似度找到可能相关的片段。\n\n**记住一句话：Embedding 让我们能用数字比较文本之间的语义关系。**"}]})
        self.render_thread()
        self.show_tab(0)

    def copy_answer(self):
        answers = [m["text"] for m in self.thread["messages"] if m["role"] == "assistant"]
        if answers:
            QApplication.clipboard().setText(answers[-1])
            self.toast("回答已复制。")

    def save_note(self):
        if not self.thread["messages"]:
            return
        self.persist()
        title = next((m["text"] for m in self.thread["messages"] if m["role"] == "user"), "学习笔记")[:60]
        note = {"title": title, "quote": self.thread.get("quote", ""), "source": self.thread.get("source", ""),
                "messages": json.loads(json.dumps(self.thread["messages"])), "memo": "", "demo": self.thread.get("demo", False)}
        self.store.save_note(note)
        self.refresh_notes()
        self.toast("已收进小笔记，可以补一句自己的理解。")

    def refresh_notes(self):
        if not hasattr(self, "notes_layout"):
            return
        self.clear_layout(self.notes_layout)
        search = self.note_search.text().strip().lower()
        notes = [n for n in self.store.data["notes"] if search in json.dumps(n, ensure_ascii=False).lower()]
        if not notes:
            frame, layout = box()
            layout.addWidget(Cat(76), alignment=Qt.AlignCenter)
            layout.addWidget(label("还没有小笔记" if not search else "没有找到匹配的笔记", "section"))
            layout.addWidget(label("问答结束后，点“保存这段问答”。\n把自己的理解也写下来，会记得更牢。", "muted", True))
            self.notes_layout.addWidget(frame)
        for note in notes:
            frame, layout = box()
            layout.addWidget(label(("[离线示例] " if note.get("demo") else "") + note["title"], "section", True))
            layout.addWidget(label(note["created"][:10] + "  ·  " + (note.get("source", "") or "未标注来源"), "muted", True))
            excerpt = next((m["text"] for m in reversed(note.get("messages", [])) if m["role"] == "assistant"), "")
            import re
            excerpt = re.sub(r"\*\*|`|^#{1,6} ", "", excerpt, flags=re.MULTILINE)
            layout.addWidget(label(excerpt[:150] + ("…" if len(excerpt)>150 else ""), wrap=True))
            memo = QPlainTextEdit(note.get("memo", ""))
            memo.setPlaceholderText("用自己的话，补一句理解…")
            memo.setFixedHeight(68)
            layout.addWidget(memo)
            layout.addLayout(row(button("保存理解", lambda checked=False, n=note, m=memo: self.save_memo(n, m), "chip"),
                                 button("导出全文", lambda checked=False, n=note: self.export_note(n), "chip"),
                                 None, button("删除", lambda checked=False, n=note: self.delete_note(n), "chip")))
            self.notes_layout.addWidget(frame)
        self.notes_layout.addStretch()

    def save_memo(self, note, editor):
        note["memo"] = editor.toPlainText()
        self.store.flush()
        self.toast("自己的理解也记下啦。")

    def delete_note(self, note):
        if QMessageBox.question(self, "删除笔记", "确定删除这条笔记？原问答仍保留在本地对话记录中。", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.store.data["notes"] = [n for n in self.store.data["notes"] if n["id"] != note["id"]]
            self.store.flush()
            self.refresh_notes()

    def export_note(self, note):
        path, _ = QFileDialog.getSaveFileName(self, "导出 Markdown 笔记", "AskPaw-note.md", "Markdown (*.md)")
        if path:
            try:
                atomic_write(Path(path), note_markdown(note).encode("utf-8"))
                self.toast("完整笔记已导出。")
            except OSError:
                self.toast("导出失败，请选择可写入的文件夹。")

    def export_all(self):
        notes = self.store.data["notes"]
        if not notes:
            self.toast("先保存一条笔记吧。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出全部笔记", "AskPaw-notes.md", "Markdown (*.md)")
        if path:
            try:
                atomic_write(Path(path), "\n\n---\n\n".join(note_markdown(n) for n in notes).encode("utf-8"))
                self.toast("全部笔记已导出。")
            except OSError:
                self.toast("导出失败，请选择可写入的文件夹。")

    def update_account(self):
        try:
            status = self.auth.status()
            if status["sharing"]:
                self.account_label.setText("已连接 · " + status["email"] + "\n套餐授权已授予；模型可用性请点“刷新”验证。")
            elif status["connected"]:
                self.account_label.setText("已登录，但没有套餐使用权限。请重新连接并检查官方授权选项。")
            else:
                self.account_label.setText("尚未连接 · 先在官方页面登录并授权")
        except RuntimeError as exc:
            self.account_label.setText(str(exc))

    def connect_account(self):
        if self.auth_worker or self.chat_worker:
            self.toast("请先结束当前操作。")
            return
        if not self.save_proxy(show=False):
            return
        self.signin.setEnabled(False)
        self.cancel_auth.show()
        self.account_label.setText("请在系统浏览器中完成官方授权，三分钟内返回。")

        def finish(status):
            self.auth_worker = None
            self.signin.setEnabled(True)
            self.cancel_auth.hide()
            self.update_account()
            if status.get("sharing"):
                QMessageBox.information(self, "已授权使用 ChatGPT 套餐", "此应用的适用请求将使用你的 ChatGPT 套餐额度。你可以在“管理用量”中查看限制并管理授权。")
                self.load_models()

        def failed(error):
            self.auth_worker = None
            self.signin.setEnabled(True)
            self.cancel_auth.hide()
            self.account_label.setText(error)
            self.toast("连接尚未完成，请查看上方说明。", 6000)

        self.auth_worker = self.launch(lambda w: self.auth.sign_in(w.browser.emit), finish, failed)

    def cancel_login(self):
        self.auth.cancel.set()

    def disconnect(self):
        if self.auth_worker or self.chat_worker:
            self.toast("先取消当前连接或生成，再断开账号。")
            return
        self.store.disconnect()
        self.store.data.pop("registration", None)
        self.store.data["settings"]["model"] = ""
        self.store.flush()
        self.model_catalog = []
        self.models.clear()
        self.models.addItem("连接后，从账号读取可用模型", "")
        self.update_account()
        self.toast("本机凭据已清除。需要撤销官方授权时，请进入管理用量。")

    def load_models(self):
        if self.chat_worker:
            return
        def done(models):
            self.model_catalog = models
            selected = self.store.data["settings"].get("model", "")
            self.models.blockSignals(True)
            self.models.clear()
            for model in models:
                self.models.addItem(model["name"], model["slug"])
            if not models:
                self.models.addItem("账号没有返回可用模型", "")
            index = self.models.findData(selected)
            self.models.setCurrentIndex(max(index, 0))
            self.models.blockSignals(False)
            self.model_changed()
            self.toast("已读取账号可用模型。" if models else "当前连接没有可用模型，套餐接入尚未验证成功。", 6000)
        self.launch(lambda w: self.auth.models(), done)

    def model_changed(self):
        value = self.models.currentData() or ""
        self.store.data["settings"]["model"] = value
        self.store.flush()

    def save_proxy(self, show=True):
        from .network import HTTP
        value = self.proxy.text().strip()
        try:
            HTTP(value)
            self.store.data["settings"]["proxy"] = value
            self.store.flush()
            if show:
                self.toast("网络设置已保存。")
            return True
        except ValueError as exc:
            self.toast(str(exc), 6500)
            return False

    def open_usage(self):
        QDesktopServices.openUrl(QUrl("https://chatgpt.com/settings/usage"))

    def export_browser(self):
        path = QFileDialog.getExistingDirectory(self, "选择保存右键插件的文件夹")
        if path:
            folder = Path(path) / "AskPaw-browser-extension"
            try:
                export_extension(folder, self.store.data["bridge_token"])
                self.windowIcon().pixmap(128, 128).save(str(folder / "icon.png"))
                QMessageBox.information(self, "插件已导出", "在 Chrome 打开 chrome://extensions，开启开发者模式，点“加载已解压的扩展程序”，选择：\n\n" + str(folder) + "\n\nEdge 使用 edge://extensions。保持学习小爪运行，再在教材中选中文字并右键 AskGPT。")
            except OSError:
                self.toast("无法写入这个文件夹，请换一个位置。")

    def toast(self, text, duration=4200):
        self.toast_label.setText(text)
        self.toast_label.setWordWrap(True)
        self.toast_label.setFixedWidth(min(self.width()-40, 410))
        self.toast_label.adjustSize()
        self.toast_label.move((self.width()-self.toast_label.width())//2, self.height()-self.toast_label.height()-24)
        self.toast_label.show()
        self.toast_label.raise_()
        self.toast_timer.start(duration)

    def eventFilter(self, obj, event):
        from PyQt5.QtCore import QEvent
        if obj is self.prompt and event.type() == QEvent.KeyPress and event.key() in {Qt.Key_Return, Qt.Key_Enter} and event.modifiers() & Qt.ControlModifier:
            self.send_message()
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if not self.chat_worker and self.thread["messages"]:
            self.persist()
        self.store.data["settings"]["geometry"] = [self.x(), self.y(), self.width(), self.height()]
        self.store.flush()
        if not self.quitting and QSystemTrayIcon.isSystemTrayAvailable() and not self.smoke:
            self.hide()
            event.ignore()
            return
        event.accept()

    def quit_app(self):
        if self.chat_worker or self.auth_worker:
            self.auth.cancel.set()
            if self.chat_worker:
                self.chat_worker.cancel.set()
            self.toast("已请求停止。请稍候再退出。")
            return
        self.quitting = True
        if os.name == "nt" and not self.smoke:
            import ctypes
            ctypes.windll.user32.UnregisterHotKey(int(self.winId()), 1)
        if self.bridge:
            self.bridge.close()
        self.tray.hide()
        self.close()
        QApplication.quit()


def run(base):
    import sys
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    if os.name == "nt":
        # The offscreen platform does not enumerate Windows fonts in some hosts.
        # Explicitly load installed system fonts; no fonts are redistributed.
        from PyQt5.QtGui import QFontDatabase
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisym.ttf", "consola.ttf"):
            font = fonts / name
            if font.exists():
                QFontDatabase.addApplicationFont(str(font))
    app.setApplicationName("AskPaw")
    app.setQuitOnLastWindowClosed(False)
    smoke = "--smoke-test" in sys.argv
    mutex = None
    if os.name == "nt" and not smoke:
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        mutex = kernel.CreateMutexW(None, False, "Local\\AskPaw-Study-Companion-v01")
        if ctypes.get_last_error() == 183:
            QMessageBox.information(None, "AskPaw 已在运行", "小爪已经在托盘里啦。点击托盘图标，或按 Ctrl + Alt + Space 呼出。")
            return 0
    root = Path(os.environ.get("ASKPAW_DATA_DIR", str(base / "data")))
    try:
        store = Store(root)
    except RuntimeError as exc:
        QMessageBox.critical(None, "AskPaw", str(exc))
        return 1
    window = Window(store, smoke)
    window.show()
    if smoke:
        from PyQt5.QtTest import QTest
        out = Path(os.environ.get("ASKPAW_QA_DIR", str(base / "qa")))
        out.mkdir(parents=True, exist_ok=True)
        window.thread = window.fresh_thread()
        window.render_thread()
        window.pin.setChecked(False)
        window.toggle_pin()
        assert not (window.windowFlags() & Qt.WindowStaysOnTopHint)
        window.pin.setChecked(True)
        window.toggle_pin()
        window.take_selection({"text": "离线测试原文", "source": "https://example.com/#/test"})
        assert window.pending_quote == "离线测试原文"
        assert window.source.text().endswith("#/test")
        window.prompt.setPlainText("测试提问")
        QTest.keyClick(window.prompt, Qt.Key_Return, Qt.ControlModifier)
        assert window.stack.currentIndex() == 2  # No account: no network request.
        window.prompt.clear()
        window.clear_quote()
        window.render_thread()
        window.show_tab(0)
        window.toast_label.hide()
        QTest.qWait(150)
        window.grab().save(str(out / "01-welcome.png"))
        window.demo()
        QTest.qWait(150)
        window.grab().save(str(out / "02-chat.png"))
        window.save_note()
        window.show_tab(1)
        window.toast_label.hide()
        QTest.qWait(150)
        window.grab().save(str(out / "03-notes.png"))
        assert len(store.data["notes"]) > 0
        assert window.windowFlags() & Qt.WindowStaysOnTopHint
        window.show_tab(2)
        window.toast_label.hide()
        QTest.qWait(150)
        window.grab().save(str(out / "04-settings.png"))
        if window.jobs:
            raise AssertionError("Offline smoke test unexpectedly started a network worker")
        print(json.dumps({"ui": "passed", "notes": len(store.data["notes"]), "screenshots": str(out)}, ensure_ascii=False))
        (out / "smoke-result.json").write_text(json.dumps({"ui": "passed", "notes": len(store.data["notes"]), "executable": sys.executable}, ensure_ascii=False), encoding="utf-8")
        window.quitting = True
        window.close()
        return 0
    return app.exec_()
