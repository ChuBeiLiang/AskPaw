"""Compact responsive desktop UI. Examples and live chat share the same composer."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import html
import json
import os
from pathlib import Path
import re
import threading
import uuid

from PyQt5.QtCore import Qt, QTimer, QEvent, QObject, pyqtSignal, QUrl
from PyQt5.QtGui import QPixmap, QIcon, QTextDocument, QDesktopServices, QFontDatabase, QCursor
from PyQt5.QtWidgets import (QApplication, QWidget, QFrame, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QStackedWidget, QComboBox, QTextBrowser, QPlainTextEdit,
    QLineEdit, QScrollArea, QSystemTrayIcon, QMenu, QSizeGrip, QSizePolicy,
    QFileDialog, QMessageBox, QSpinBox)

from .ui import Cat, Worker, Header, label, button, row, box, STYLE
from .storage import Store, now, atomic_write, note_markdown
from .auth import Auth
from .network import stream_response
from .bridge import Bridge, export_extension
from .presentation import fit_geometry, live_thread
from .selection import SelectionCapture

CSS = STYLE + """
QWidget {font-size:12px;}
QLabel#brand {font-size:15px;}
QLabel#hero {font-size:17px;}
QLabel#section {font-size:13px;}
QLabel#muted {font-size:10px;}
QPushButton {padding:5px 9px; border-radius:8px;}
QPushButton#nav {padding:5px 12px;}
QPushButton#chip {padding:4px 8px; font-size:11px;}
QPushButton#connection {text-align:left; background:#edf7f2; border:1px solid #d9ebe2; color:#648674; font-size:11px; padding:6px 10px;}
QPushButton#connection[problem="true"] {background:#fff0eb; border-color:#f1d8cc; color:#ab7563;}
QPlainTextEdit#prompt {font-size:13px;}
QTextBrowser#transcript {font-size:13px; padding:5px;}
QLineEdit,QComboBox,QSpinBox {padding:5px; font-size:11px;}
QSpinBox {background:white; border:1px solid #e7d9e2; border-radius:7px;}
QFrame#header {border-radius:12px;}
QFrame#compose {border-radius:12px;}
QFrame#card {border-radius:12px;}
QFrame#quote {border-radius:10px;}
"""


class Signals(QObject):
    selection = pyqtSignal(object)


def markdown_fragment(text):
    document = QTextDocument()
    document.setMarkdown(text)
    value = document.toHtml()
    match = re.search(r"<body[^>]*>(.*)</body>", value, re.S)
    return match.group(1) if match else html.escape(text)


def fresh_thread():
    return {"id": str(uuid.uuid4()), "created": now(), "quote": "", "source": "", "messages": [], "demo": False}


class Window(QWidget):
    def __init__(self, store, smoke=False):
        super().__init__()
        self.store, self.smoke = store, smoke
        self.auth = Auth(store)
        self.setObjectName("window")
        self.setWindowTitle("AskPaw · 学习小爪 0.2")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setMinimumSize(320, 430)
        self.setMouseTracking(True)
        self.setStyleSheet(CSS)
        self.jobs = set()
        self.chat_worker = self.auth_worker = self.model_worker = None
        self.quitting = False
        self.models_catalog = []
        self.last_error = ""
        self.connection_state = "尚未连接 ChatGPT · 点这里设置"
        self.verified = False
        self.quote = ""
        self.partial = ""
        self.pending_message = None
        self.signals = Signals()
        self.signals.selection.connect(self.take_selection)
        self.capture = SelectionCapture(self.take_selection, self.capture_error, self)
        self.thread = store.data["threads"][-1] if store.data["threads"] else fresh_thread()
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(6, 6, 6, 3)
        self.root_layout.setSpacing(5)
        self.make_header()
        nav = QHBoxLayout()
        nav.setContentsMargins(6, 0, 6, 0)
        self.nav = []
        for i, text in enumerate(["提问", "笔记", "设置"]):
            b = button(text, lambda checked=False, n=i: self.show_tab(n), "nav")
            b.setCheckable(True)
            self.nav.append(b)
            nav.addWidget(b)
        nav.addStretch()
        self.root_layout.addLayout(nav)
        self.connection = button(self.connection_state, lambda: self.show_tab(2), "connection")
        self.root_layout.addWidget(self.connection)
        self.stack = QStackedWidget()
        self.root_layout.addWidget(self.stack, 1)
        self.make_chat()
        self.make_notes()
        self.make_settings()
        footer = row(label("选中文字  Ctrl+Alt+Q", "muted"), None,
                     label("拖动边缘缩放", "muted"), QSizeGrip(self))
        self.root_layout.addLayout(footer)
        self.notice = label("", "toast", True)
        self.notice.setParent(self)
        self.notice.hide()
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.timeout.connect(self.notice.hide)
        self.save_geometry_timer = QTimer(self)
        self.save_geometry_timer.setSingleShot(True)
        self.save_geometry_timer.timeout.connect(self.save_geometry)
        self.make_tray()
        self.apply_initial_geometry()
        self.show_tab(0)
        self.render_thread()
        self.pin.setChecked(store.data["settings"].get("pinned", True))
        self.toggle_pin()
        self.refresh_account()
        self.refresh_notes()
        self.bridge = None
        if not smoke:
            try:
                self.bridge = Bridge(store.data["bridge_token"], self.signals.selection.emit)
                self.bridge_status.setText("本机右键连接已启动。首次使用仍需在浏览器安装配套扩展。")
            except OSError:
                self.bridge_status.setText("右键连接端口被占用。请退出旧版／另一份小爪后重启。快捷键不受此端口影响。")
            self.register_hotkeys()
            QTimer.singleShot(0, self.restore_connection)
        QApplication.instance().installEventFilter(self)

    def make_header(self):
        header = Header()
        header.setObjectName("header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(7, 4, 5, 4)
        layout.setSpacing(6)
        layout.addWidget(Cat(34))
        title = QVBoxLayout()
        title.setSpacing(0)
        title.addWidget(label("学习小爪", "brand"))
        title.addWidget(label("AskPaw 0.2 · 一点点，弄明白", "muted"))
        layout.addLayout(title)
        layout.addStretch()
        self.pin = button("钉", self.toggle_pin, "tool", "置顶／取消置顶")
        self.pin.setCheckable(True)
        layout.addWidget(self.pin)
        layout.addWidget(button("−", self.hide, "tool", "收起到托盘"))
        layout.addWidget(button("×", self.close, "tool", "关闭到托盘"))
        self.root_layout.addWidget(header)

    def make_chat(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(5, 0, 5, 0)
        layout.setSpacing(6)
        self.history = QComboBox()
        self.history.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.history.setMinimumWidth(60)
        self.history.activated.connect(self.open_thread)
        self.save_note_button = button("存笔记", self.save_note, "chip")
        self.save_note_button.setEnabled(False)
        layout.addLayout(row(self.history, self.save_note_button, button("＋", self.new_thread, "chip", "新话题")))
        self.demo_bar = QFrame()
        self.demo_bar.setObjectName("quote")
        dl = QHBoxLayout(self.demo_bar)
        dl.setContentsMargins(7, 3, 5, 3)
        dl.addWidget(label("示例内容，不是实时回答", "muted"))
        dl.addStretch()
        dl.addWidget(button("退出示例", self.leave_demo, "chip"))
        layout.addWidget(self.demo_bar)
        self.conversation = QStackedWidget()
        self.welcome, wl = box("card", 10)
        self.welcome_cat = Cat(48)
        self.welcome_title = label("不懂的地方，\n一起拆开看。", "hero", True)
        title_row = row(self.welcome_cat, self.welcome_title, None)
        wl.addLayout(title_row)
        self.welcome_hint = label("选中文字后按 Ctrl+Alt+Q，或直接在下面提问。", "muted", True)
        wl.addWidget(self.welcome_hint)
        self.welcome_action = button("连接 ChatGPT", lambda: self.welcome_click(), "primary")
        wl.addLayout(row(self.welcome_action, button("看示例", self.demo, "chip")))
        wl.addStretch()
        self.transcript = QTextBrowser()
        self.transcript.setObjectName("transcript")
        self.transcript.setOpenLinks(False)
        self.transcript.anchorClicked.connect(self.open_link)
        self.conversation.addWidget(self.welcome)
        self.conversation.addWidget(self.transcript)
        self.conversation.setMinimumHeight(65)
        layout.addWidget(self.conversation, 1)
        self.quote_box, ql = box("quote", 6)
        self.quote_summary = label("原文：尚未带入", "muted")
        self.quote_summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.quote_expand = button("展开", self.toggle_quote, "chip")
        self.quote_expand.setCheckable(True)
        self.quote_expand.setFixedWidth(44)
        paste = button("粘贴", self.clipboard_quote, "chip", "读取已复制的文字")
        paste.setFixedWidth(44)
        ql.addLayout(row(self.quote_summary, paste, self.quote_expand))
        self.quote_details = QWidget()
        qd = QVBoxLayout(self.quote_details)
        qd.setContentsMargins(0, 0, 0, 0)
        qd.setSpacing(4)
        self.quote_editor = QPlainTextEdit()
        self.quote_editor.setPlaceholderText("原文会显示在这里，也可以手动修改。")
        self.quote_editor.setMaximumHeight(62)
        self.quote_editor.setMinimumHeight(35)
        self.quote_editor.textChanged.connect(self.quote_changed)
        qd.addWidget(self.quote_editor)
        self.source = QLineEdit()
        self.source.setPlaceholderText("来源链接／章节（浏览器右键自动带入）")
        qd.addWidget(self.source)
        qd.addWidget(button("清除原文", self.clear_quote, "chip"))
        ql.addWidget(self.quote_details)
        self.quote_details.hide()
        layout.addWidget(self.quote_box)
        self.compose, cl = box("compose", 6)
        cl.setSpacing(4)
        self.prompt = QPlainTextEdit()
        self.prompt.setObjectName("prompt")
        self.prompt.setPlaceholderText("写下你的小问题…")
        self.prompt.setFixedHeight(48)
        self.prompt.setTabChangesFocus(True)
        cl.addWidget(self.prompt)
        quick = button("快捷问法 ▾", None, "chip")
        quick_menu = QMenu(quick)
        for title, text in [("解释概念", "请解释这段原文，先直观说明，再举一个小例子。"), ("举个例子", "请用一个具体的小例子解释原文，并说明容易混淆的地方。"), ("解释代码", "请逐行解释代码，说明输入输出和张量形状变化。")]:
            action = quick_menu.addAction(title)
            action.triggered.connect(lambda checked=False, t=text: self.fill_prompt(t))
        quick.setMenu(quick_menu)
        self.send = button("发送 ↗", self.send_message, "primary")
        cl.addLayout(row(quick, None, label("Ctrl+Enter", "muted"), self.send))
        layout.addWidget(self.compose)
        self.stack.addWidget(page)
        self.refresh_history()

    def make_notes(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(5, 2, 5, 0)
        layout.addLayout(row(label("把弄懂的，留在这里", "section"), None, button("导出", self.export_all, "chip")))
        self.note_search = QLineEdit()
        self.note_search.setPlaceholderText("搜索原文、问答或自己的理解…")
        self.note_search.textChanged.connect(self.refresh_notes)
        layout.addWidget(self.note_search)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        self.notes_layout = QVBoxLayout(content)
        self.notes_layout.setContentsMargins(0, 3, 2, 0)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        self.stack.addWidget(page)

    def make_settings(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(5, 2, 5, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 3, 4)
        layout.setSpacing(9)
        account, al = box("card", 10)
        al.addWidget(label("ChatGPT 连接", "section"))
        self.account_detail = label("尚未连接", wrap=True)
        al.addWidget(self.account_detail)
        self.signin = button("Continue with ChatGPT", self.connect_account, "signin")
        al.addWidget(self.signin)
        self.cancel_auth = button("取消等待授权", lambda: self.auth.cancel.set(), "chip")
        self.cancel_auth.hide()
        al.addWidget(self.cancel_auth)
        self.model_combo = QComboBox()
        self.model_combo.addItem("连接后自动读取可用模型", "")
        self.model_combo.currentIndexChanged.connect(self.model_changed)
        al.addWidget(self.model_combo)
        self.model_refresh = button("重试读取模型", self.load_models, "chip")
        al.addLayout(row(self.model_refresh, button("检测问答", self.test_connection, "chip")))
        al.addLayout(row(button("复制诊断", self.copy_diagnostics, "chip"), button("用量 ↗", self.open_usage, "chip"), button("断开", self.disconnect, "chip")))
        al.addWidget(label("登录、套餐授权、可用模型是三个步骤。顶部状态条会说明目前走到哪一步；不会切换到付费 API。", "muted", True))
        layout.addWidget(account)
        appearance, ap = box("mint", 10)
        ap.addWidget(label("窗口大小", "section"))
        ap.addLayout(row(button("紧凑", lambda: self.resize_preset(340, 470), "chip"), button("舒适", lambda: self.resize_preset(380, 570), "chip"), button("阅读", lambda: self.resize_preset(460, 700), "chip")))
        self.width_input, self.height_input = QSpinBox(), QSpinBox()
        self.width_input.setRange(320, 1600)
        self.height_input.setRange(430, 1600)
        self.width_input.setSuffix(" 宽")
        self.height_input.setSuffix(" 高")
        ap.addLayout(row(self.width_input, self.height_input, button("应用", self.apply_size, "chip")))
        ap.addWidget(label("也可拖动四边／四角缩放。尺寸按可用屏幕范围限制，避免超出任务栏。", "muted", True))
        layout.addWidget(appearance)
        entry, el = box("card", 10)
        el.addWidget(label("选中文字后提问", "section"))
        self.shortcut_detail = label("Ctrl+Alt+Q：提取当前软件选中文字\nCtrl+Alt+Space：带入已复制文字\nEsc：收起 · Ctrl+Enter：发送", wrap=True)
        el.addWidget(self.shortcut_detail)
        self.bridge_status = label("浏览器右键需要安装配套扩展。", "muted", True)
        el.addWidget(self.bridge_status)
        el.addWidget(button("安装浏览器右键 AskGPT…", self.export_browser, "chip"))
        el.addWidget(label("跨软件快捷键适用于支持复制文字的软件；不能给所有软件原有右键菜单统一添加项目。", "muted", True))
        layout.addWidget(entry)
        network, nl = box("card", 10)
        nl.addWidget(label("网络与数据", "section"))
        self.proxy = QLineEdit(store_value(self.store, "proxy", ""))
        self.proxy.setPlaceholderText("HTTP 代理（可选），例如 http://127.0.0.1:7890")
        nl.addWidget(self.proxy)
        nl.addWidget(button("保存网络设置", lambda: self.save_proxy(), "chip"))
        nl.addWidget(button("打开本地数据", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.root))), "chip"))
        nl.addWidget(label("笔记、历史问答和连接保存在本机。只有发送问题时才请求模型。", "muted", True))
        layout.addWidget(network)
        layout.addWidget(button("退出小爪", self.quit_app, "chip"))
        layout.addStretch()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.stack.addWidget(page)

    def make_tray(self):
        self.tray = QSystemTrayIcon(self)
        pix = QPixmap(64, 64)
        pix.fill(Qt.transparent)
        Cat(64).render(pix)
        self.setWindowIcon(QIcon(pix))
        self.tray.setIcon(self.windowIcon())
        self.tray.setToolTip("AskPaw 0.2 · 选中文字后 Ctrl+Alt+Q")
        menu = QMenu()
        menu.addAction("打开小爪", self.reveal)
        menu.addAction("带入已复制文字", self.clipboard_quote)
        menu.addSeparator()
        menu.addAction("退出", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.reveal() if reason in {QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick} else None)
        if not self.smoke:
            self.tray.show()

    def apply_initial_geometry(self):
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        r = screen.availableGeometry()
        settings = self.store.data["settings"]
        requested = settings.get("geometry") if settings.get("layout_version") == 2 else None
        self.setGeometry(*fit_geometry([r.x(), r.y(), r.width(), r.height()], requested))
        settings["layout_version"] = 2
        self.save_geometry()

    def resize_preset(self, width, height):
        r = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        self.setGeometry(*fit_geometry([r.x(), r.y(), r.width(), r.height()], [self.x(), self.y(), width, height]))
        self.save_geometry()

    def apply_size(self):
        self.resize_preset(self.width_input.value(), self.height_input.value())

    def save_geometry(self):
        if not hasattr(self, "width_input"):
            return
        self.store.data["settings"]["geometry"] = [self.x(), self.y(), self.width(), self.height()]
        self.store.flush()
        self.width_input.setValue(self.width())
        self.height_input.setValue(self.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "welcome_hint"):
            compact = self.height() < 500
            self.welcome_hint.setVisible(not compact)
            self.welcome_cat.setFixedSize(30 if compact else 48, 30 if compact else 48)
            self.welcome_title.setText("随手问一个小问题" if compact else "不懂的地方，\n一起拆开看。")
            self.welcome_title.setStyleSheet("font-size:14px;" if compact else "")
        if hasattr(self, "save_geometry_timer"):
            self.save_geometry_timer.start(400)
        if hasattr(self, "notice") and self.notice.isVisible():
            self.place_notice()

    def show_tab(self, index):
        self.stack.setCurrentIndex(index)
        for i, item in enumerate(self.nav):
            item.setChecked(i == index)
        if index == 1:
            self.refresh_notes()

    def toggle_pin(self):
        if not hasattr(self, "pin"):
            return
        if hasattr(self, "hotkeys"):
            self.unregister_hotkeys()
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.pin.isChecked())
        self.store.data["settings"]["pinned"] = self.pin.isChecked()
        self.store.flush()
        if visible:
            self.show()
        if hasattr(self, "hotkeys"):
            self.register_hotkeys()

    def register_hotkeys(self):
        self.hotkeys = []
        if os.name == "nt" and not self.smoke:
            user = ctypes.WinDLL("user32", use_last_error=True)
            user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            failures = []
            for ident, key, name in [(1, 0x20, "Ctrl+Alt+Space"), (2, 0x51, "Ctrl+Alt+Q")]:
                if user.RegisterHotKey(int(self.winId()), ident, 0x4000 | 0x0002 | 0x0001, key):
                    self.hotkeys.append(ident)
                else:
                    failures.append(name)
            if failures:
                self.shortcut_detail.setText("快捷键被其他软件占用：" + "、".join(failures) + "\n可用托盘图标呼出，点原文栏的“粘贴”。")

    def unregister_hotkeys(self):
        if os.name == "nt" and not self.smoke:
            user = ctypes.WinDLL("user32", use_last_error=True)
            user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            for ident in self.hotkeys:
                user.UnregisterHotKey(int(self.winId()), ident)

    def nativeEvent(self, event_type, message):
        if os.name == "nt" and not self.smoke:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312:
                if msg.wParam == 1:
                    self.clipboard_quote()
                elif msg.wParam == 2:
                    self.capture.start()
                return True, 0
        return super().nativeEvent(event_type, message)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress:
            if obj is self.prompt and event.key() in {Qt.Key_Return, Qt.Key_Enter} and event.modifiers() & Qt.ControlModifier:
                self.send_message()
                return True
            if isinstance(obj, QWidget) and obj.window() is self and event.key() == Qt.Key_Escape:
                self.hide()
                return True
        if isinstance(obj, QWidget) and obj.window() is self and event.type() in {QEvent.MouseMove, QEvent.MouseButtonPress}:
            point = self.mapFromGlobal(event.globalPos())
            edges = Qt.Edges()
            if point.x() < 7:
                edges |= Qt.LeftEdge
            elif point.x() >= self.width()-7:
                edges |= Qt.RightEdge
            if point.y() < 7:
                edges |= Qt.TopEdge
            elif point.y() >= self.height()-7:
                edges |= Qt.BottomEdge
            if edges and event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                handle = self.windowHandle()
                if handle and handle.startSystemResize(edges):
                    return True
        return super().eventFilter(obj, event)

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def capture_error(self, message):
        self.reveal()
        self.toast(message, 7000)

    def clipboard_quote(self):
        text = QApplication.clipboard().text().strip()
        if not text:
            self.capture_error("剪贴板没有文字。先复制，或在原软件选中文字后按 Ctrl+Alt+Q。")
        elif len(text) > 40000:
            self.capture_error("原文太长，请选取四万字以内的片段。")
        else:
            self.take_selection({"text": text, "source": ""})

    def take_selection(self, selection):
        if self.chat_worker:
            self.capture_error("正在回答中，先停止生成再带入新原文。")
            return
        self.thread = live_thread(self.thread)
        self.quote_editor.setPlainText(selection["text"])
        self.source.setText(selection.get("source", ""))
        if not self.prompt.toPlainText().strip():
            self.prompt.setPlainText("请解释这段内容：")
        self.show_tab(0)
        self.render_thread()
        # render_thread does not alter the currently imported quote.
        self.reveal()
        self.prompt.setFocus()
        cursor = self.prompt.textCursor()
        cursor.movePosition(cursor.End)
        self.prompt.setTextCursor(cursor)
        self.toast("选区已带入，补充问题后发送。")

    def quote_changed(self):
        self.quote = self.quote_editor.toPlainText()
        value = self.quote.replace("\n", " ")
        self.quote_summary.setText((f"原文 {len(value)}字：" + value[:32]) if value else "原文：尚未带入")
        self.quote_summary.setToolTip(self.quote[:1000])

    def toggle_quote(self):
        self.quote_details.setVisible(self.quote_expand.isChecked())
        self.quote_expand.setText("折叠" if self.quote_expand.isChecked() else "展开")

    def clear_quote(self):
        self.quote_editor.clear()
        self.source.clear()

    def fill_prompt(self, text):
        self.prompt.setPlainText(text)
        self.prompt.setFocus()

    def refresh_history(self):
        self.history.blockSignals(True)
        self.history.clear()
        self.history.addItem("当前话题", self.thread["id"])
        for thread in reversed(self.store.data["threads"]):
            if thread["id"] != self.thread["id"] and thread.get("messages"):
                self.history.addItem(("[示例] " if thread.get("demo") else "") + thread["messages"][0]["text"][:25].replace("\n", " "), thread["id"])
        self.history.blockSignals(False)

    def open_thread(self, index):
        if self.chat_worker:
            self.history.setCurrentIndex(0)
            return
        ident = self.history.itemData(index)
        target = next((t for t in self.store.data["threads"] if t["id"] == ident), None)
        if target and target is not self.thread:
            self.persist()
            self.thread = target
            self.restore_material()
            self.refresh_history()
            self.render_thread()

    def restore_material(self):
        self.quote_editor.setPlainText(self.thread.get("quote", ""))
        self.source.setText(self.thread.get("source", ""))

    def persist(self):
        self.thread["quote"] = self.quote
        self.thread["source"] = self.source.text().strip()
        if self.thread.get("messages") and not self.thread.get("demo"):
            self.store.save_thread(self.thread)
        self.refresh_history()

    def new_thread(self):
        if self.chat_worker:
            self.toast("先停止当前回答，再新建话题。")
            return
        self.persist()
        self.thread = fresh_thread()
        self.clear_quote()
        self.prompt.clear()
        self.refresh_history()
        self.render_thread()
        self.show_tab(0)

    def leave_demo(self):
        if self.thread.get("demo"):
            if self.quote == self.thread.get("quote", ""):
                self.clear_quote()
            self.thread = live_thread(self.thread)
            self.render_thread()
            self.refresh_history()
            self.prompt.setFocus()

    def render_thread(self, extra=None):
        messages = list(self.thread.get("messages", [])) + (extra or [])
        self.demo_bar.setVisible(bool(self.thread.get("demo")))
        self.save_note_button.setEnabled(bool(self.thread.get("messages")))
        self.conversation.setCurrentIndex(1 if messages else 0)
        if not messages:
            return
        value = '<html><head><style>body {font-family:"Microsoft YaHei UI";font-size:12px;color:#554a55;} p{margin-top:5px;margin-bottom:8px;} pre{white-space:pre-wrap;background:#f4eef5;} code{font-family:Consolas;} table{margin-bottom:10px;}</style></head><body>'
        for message in messages:
            assistant = message["role"] == "assistant"
            color = "#fffdfb" if assistant else "#edf7f2"
            name = "小爪" if assistant else "我"
            value += '<table width="100%" cellpadding="8" cellspacing="0" bgcolor="' + color + '"><tr><td><p style="color:#ab8194;font-size:10px;">' + name + '</p>' + markdown_fragment(message["text"]) + '</td></tr></table>'
        value += '</body></html>'
        bar = self.transcript.verticalScrollBar()
        near_bottom = bar.maximum()-bar.value() < 60
        old = bar.value()
        self.transcript.setHtml(value)
        if near_bottom:
            bar.setValue(bar.maximum())
        else:
            bar.setValue(old)

    def demo(self):
        if self.chat_worker:
            return
        self.persist()
        self.thread = fresh_thread()
        self.thread.update({"demo": True, "quote": "通过 Embedding 模型将文本映射到向量空间。", "source": "Happy-LLM · 示例", "messages": [{"role": "user", "text": "Embedding 的向量是什么意思？"}, {"role": "assistant", "text": "向量可以先理解成**一组有顺序的数字**。Embedding 模型把文字变成数字表示，让我们能比较文本之间的语义关系。\n\n在 RAG 中，问题与资料片段都会转成向量，用相似度寻找可能相关的片段。\n\n这是预先写好的示例。你可以直接在下方输入新问题并发送，小爪会自动退出示例。"}]})
        self.quote_editor.setPlainText("通过 Embedding 模型将文本映射到向量空间。")
        self.source.setText("Happy-LLM · 示例")
        self.render_thread()
        self.show_tab(0)

    def launch(self, task, done, failed=None):
        worker = Worker(task)
        self.jobs.add(worker)
        worker.succeeded.connect(done)
        worker.failed.connect(failed or self.report_error)
        worker.finished.connect(lambda w=worker: self.jobs.discard(w))
        worker.browser.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        worker.start()
        return worker

    def report_error(self, message):
        self.last_error = message
        self.toast(message, 7000)

    def send_message(self):
        if self.chat_worker:
            self.chat_worker.cancel.set()
            self.send.setText("停止中")
            self.send.setEnabled(False)
            return
        question = self.prompt.toPlainText().strip()
        if not question or len(question) > 16000:
            self.toast("先写一个问题（最多一万六千字）。")
            return
        # A demo is presentation only. Never block sending or send the canned answer.
        self.leave_demo()
        self.render_thread()
        try:
            status = self.auth.status()
        except RuntimeError as exc:
            self.report_error(str(exc))
            return
        if not status["sharing"]:
            self.show_tab(2)
            self.refresh_account()
            self.toast("问题已保留。先完成登录并授权使用套餐。")
            return
        model = store_value(self.store, "model", "")
        if model not in {m["slug"] for m in self.models_catalog}:
            self.load_models()
            self.toast("正在读取可用模型，完成后再点发送；问题会保留。")
            return
        if len(self.quote) > 40000:
            self.toast("原文超过四万字，请缩短选区。")
            return
        pending = {"role": "user", "text": question, "created": now(), "quote": self.quote, "source": self.source.text().strip()}
        request = []
        for message in self.thread["messages"]+[pending]:
            content = message["text"]
            if message["role"] == "user" and message.get("quote"):
                content = "待解释的引用材料：\n<quote>\n"+message["quote"]+"\n</quote>\n\n来源（只作标注，未读取网页）："+message.get("source", "")+"\n\n我的问题：\n"+content
            request.append({"role": message["role"], "content": content})
        if sum(len(m["content"]) for m in request) > 140000:
            self.toast("当前话题较长，请新建话题。原对话会保留。")
            return
        self.pending_message = pending
        self.partial = ""
        self.prompt.clear()
        self.quote_box.setEnabled(False)
        self.send.setText("停止")
        self.set_connection("正在回答 · 使用 ChatGPT 套餐")
        self.render_thread([pending, {"role": "assistant", "text": "正在想…"}])

        def task(worker):
            return stream_response(self.auth.http(), self.auth.access_token(), model, request, worker.delta.emit, worker.cancel)

        def done(answer):
            self.thread["messages"].extend([pending, {"role": "assistant", "text": answer, "created": now()}])
            self.persist()
            self.verified = True
            self.end_chat()
            self.render_thread()
            self.set_ready()

        def failed(message):
            self.last_error = message
            self.end_chat()
            self.prompt.setPlainText(question)
            self.render_thread([pending, {"role": "assistant", "text": (self.partial+"\n\n" if self.partial else "")+"**本次未完成**\n\n"+message}])
            self.set_connection("问答未完成 · 点这里查看连接", True)
            self.account_detail.setText(message+"\n问题已放回输入框；未完成内容没有加入后续上下文。")

        self.chat_worker = self.launch(task, done, failed)
        self.chat_worker.delta.connect(self.on_delta)

    def on_delta(self, delta):
        self.partial += delta
        self.render_thread([self.pending_message, {"role": "assistant", "text": self.partial}])

    def end_chat(self):
        self.chat_worker = None
        self.pending_message = None
        self.quote_box.setEnabled(True)
        self.send.setText("发送 ↗")
        self.send.setEnabled(True)

    def set_connection(self, text, problem=False):
        self.connection_state = text
        self.connection.setText(text)
        self.connection.setToolTip(text)
        self.connection.setProperty("problem", problem)
        self.connection.style().unpolish(self.connection)
        self.connection.style().polish(self.connection)

    def refresh_account(self):
        try:
            status = self.auth.status()
        except RuntimeError as exc:
            self.account_detail.setText(str(exc))
            self.set_connection("连接需要重新登录 · 点这里", True)
            return {"connected": False, "sharing": False}
        if status["sharing"]:
            self.account_detail.setText("已登录并取得套餐授权。下一步：自动读取可用模型。")
            if not self.models_catalog:
                self.set_connection("套餐已授权 · 等待读取模型")
            self.welcome_action.setText("开始提问")
        elif status["connected"]:
            self.account_detail.setText("已登录，但没有套餐使用权限。请重新连接，并检查官方授权页面。")
            self.set_connection("已登录，尚未授权套餐 · 点这里", True)
        else:
            self.account_detail.setText("尚未连接。请在系统浏览器中完成官方登录及套餐授权。")
            self.set_connection("尚未连接 ChatGPT · 点这里设置", True)
        return status

    def restore_connection(self):
        self.restore_material()
        status = self.refresh_account()
        if status["sharing"]:
            self.leave_demo()
            self.load_models()

    def welcome_click(self):
        if self.refresh_account().get("sharing"):
            self.prompt.setFocus()
            self.show_tab(0)
        else:
            self.show_tab(2)

    def connect_account(self):
        if self.auth_worker or self.chat_worker or self.model_worker:
            self.toast("先等待当前连接检查完成。")
            return
        if not self.save_proxy(False):
            return
        self.signin.setEnabled(False)
        self.cancel_auth.show()
        self.set_connection("请在系统浏览器完成官方授权")
        self.account_detail.setText("请在三分钟内完成官方网页操作。登录成功不等于已取得模型使用权限。")

        def done(status):
            self.auth_worker = None
            self.signin.setEnabled(True)
            self.cancel_auth.hide()
            self.refresh_account()
            if status.get("sharing"):
                self.leave_demo()
                self.load_models()

        def failed(message):
            self.auth_worker = None
            self.signin.setEnabled(True)
            self.cancel_auth.hide()
            self.last_error = message
            self.account_detail.setText(message)
            self.set_connection("登录尚未完成 · 点这里查看", True)

        self.auth_worker = self.launch(lambda worker: self.auth.sign_in(worker.browser.emit), done, failed)

    def load_models(self):
        if self.model_worker or self.chat_worker or self.auth_worker:
            return
        if not self.refresh_account().get("sharing"):
            return
        self.set_connection("已授权 · 正在读取可用模型…")
        self.model_refresh.setEnabled(False)

        def done(models):
            self.model_worker = None
            self.model_refresh.setEnabled(True)
            self.models_catalog = models
            selected = store_value(self.store, "model", "")
            self.model_combo.blockSignals(True)
            self.model_combo.clear()
            for model in models:
                self.model_combo.addItem(model["name"], model["slug"])
            self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(selected)))
            if not models:
                self.model_combo.addItem("服务没有返回可用模型", "")
            self.model_combo.blockSignals(False)
            self.model_changed()
            if models:
                self.last_error = ""
                self.leave_demo()
                self.set_ready()
                self.account_detail.setText("套餐授权和模型列表已确认。可在提问页发送问题；“检测问答”会进行一次真实的简短请求。")
                self.show_tab(0)
            else:
                self.last_error = "登录已完成，但服务没有返回可用模型。"
                self.account_detail.setText(self.last_error+"请检查套餐资格、工作区及网络。")
                self.set_connection("已授权，但没有可用模型 · 点这里", True)

        def failed(message):
            self.model_worker = None
            self.model_refresh.setEnabled(True)
            self.last_error = message
            self.models_catalog = []
            self.account_detail.setText("登录／套餐授权已完成，但读取模型失败：\n"+message+"\n请检查代理设置后，点“重试读取模型”。")
            self.set_connection("读取模型失败 · 点这里查看原因", True)

        self.model_worker = self.launch(lambda worker: self.auth.models(), done, failed)

    def set_ready(self):
        model = self.model_combo.currentText()
        self.set_connection(("问答已验证" if self.verified else "可以提问")+" · "+model)

    def model_changed(self):
        self.store.data["settings"]["model"] = self.model_combo.currentData() or ""
        self.store.flush()

    def test_connection(self):
        if self.chat_worker or self.auth_worker or self.model_worker:
            self.toast("先等待当前请求完成。")
            return
        if not self.models_catalog:
            self.load_models()
            self.toast("先读取可用模型，完成后再检测问答。")
            return
        self.new_thread()
        self.prompt.setPlainText("这是学习小爪的连接检测，请只回复：连接正常。")
        self.send_message()

    def disconnect(self):
        if self.chat_worker or self.auth_worker or self.model_worker:
            self.toast("请先结束当前操作。")
            return
        self.store.disconnect()
        self.store.data.pop("registration", None)
        self.models_catalog = []
        self.model_combo.clear()
        self.model_combo.addItem("连接后自动读取可用模型", "")
        self.welcome_action.setText("连接 ChatGPT")
        self.verified = False
        self.refresh_account()

    def save_proxy(self, notify=True):
        from .network import HTTP
        try:
            value = self.proxy.text().strip()
            HTTP(value)
            self.store.data["settings"]["proxy"] = value
            self.store.flush()
            if notify:
                self.toast("网络设置已保存；可点重试读取模型。")
            return True
        except ValueError as exc:
            self.toast(str(exc))
            return False

    def copy_diagnostics(self):
        try:
            status = self.auth.status()
        except RuntimeError:
            status = {"connected": False, "sharing": False}
        diagnostic = {"version": "0.2.0", "connected": status.get("connected"), "plan_authorized": status.get("sharing"),
                      "models_count": len(self.models_catalog), "selected_model": store_value(self.store, "model", ""),
                      "model_response_verified": self.verified, "state": self.connection_state, "last_error": self.last_error,
                      "proxy_configured": bool(store_value(self.store, "proxy", "")), "window": [self.width(), self.height()]}
        QApplication.clipboard().setText(json.dumps(diagnostic, ensure_ascii=False, indent=2))
        self.toast("诊断已复制，不包含账号令牌。")

    def export_browser(self):
        directory = QFileDialog.getExistingDirectory(self, "选择保存配套扩展的位置")
        if not directory:
            return
        folder = Path(directory)/"AskPaw-browser-extension"
        try:
            export_extension(folder, self.store.data["bridge_token"])
            self.windowIcon().pixmap(128, 128).save(str(folder/"icon.png"))
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            QMessageBox.information(self, "安装右键 AskGPT", "1. Chrome 打开 chrome://extensions（Edge 为 edge://extensions）。\n2. 打开开发者模式，选择“加载已解压的扩展程序”。\n3. 选择刚打开的 AskPaw-browser-extension 文件夹。\n4. 回到教材网页，选中文字后右键 AskGPT。\n\n桌面小爪需保持运行。这一步只安装浏览器右键；其他软件用 Ctrl+Alt+Q。")
        except OSError:
            self.toast("导出失败，请选择可写入的文件夹。")

    @staticmethod
    def clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def save_note(self):
        if not self.thread.get("messages"):
            return
        self.persist()
        self.store.save_note({"title": self.thread["messages"][0]["text"][:60], "quote": self.quote,
                              "source": self.source.text().strip(), "messages": json.loads(json.dumps(self.thread["messages"])),
                              "memo": "", "demo": self.thread.get("demo", False)})
        self.toast("已保存到笔记。")

    def refresh_notes(self):
        self.clear_layout(self.notes_layout)
        needle = self.note_search.text().strip().lower()
        notes = [n for n in self.store.data["notes"] if needle in json.dumps(n, ensure_ascii=False).lower()]
        if not notes:
            self.notes_layout.addWidget(label("还没有笔记。问答后点“存笔记”，留下一句自己的理解。", "muted", True))
        for note in notes:
            card, layout = box("card", 9)
            layout.addWidget(label(("[示例] " if note.get("demo") else "")+note["title"], "section", True))
            answer = next((m["text"] for m in reversed(note.get("messages", [])) if m["role"] == "assistant"), "")
            answer = re.sub(r"\*\*|`", "", answer)
            layout.addWidget(label(answer[:120]+("…" if len(answer)>120 else ""), wrap=True))
            memo = QPlainTextEdit(note.get("memo", ""))
            memo.setFixedHeight(50)
            memo.setPlaceholderText("补一句自己的理解…")
            layout.addWidget(memo)
            layout.addLayout(row(button("保存理解", lambda checked=False, n=note, m=memo: self.save_memo(n, m), "chip"), button("全文导出", lambda checked=False, n=note: self.export_note(n), "chip"), None, button("删除", lambda checked=False, n=note: self.delete_note(n), "chip")))
            self.notes_layout.addWidget(card)
        self.notes_layout.addStretch()

    def save_memo(self, note, editor):
        note["memo"] = editor.toPlainText()
        self.store.flush()
        self.toast("自己的理解也保存啦。")

    def delete_note(self, note):
        if QMessageBox.question(self, "删除笔记", "确定删除这条笔记？", QMessageBox.Yes|QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.store.data["notes"] = [n for n in self.store.data["notes"] if n["id"] != note["id"]]
            self.store.flush()
            self.refresh_notes()

    def export_note(self, note):
        target, _ = QFileDialog.getSaveFileName(self, "导出笔记", "AskPaw-note.md", "Markdown (*.md)")
        if target:
            try:
                atomic_write(Path(target), note_markdown(note).encode("utf-8"))
                self.toast("笔记已导出。")
            except OSError:
                self.toast("导出失败，请更换保存位置。")

    def export_all(self):
        target, _ = QFileDialog.getSaveFileName(self, "导出全部笔记", "AskPaw-notes.md", "Markdown (*.md)")
        if target:
            try:
                atomic_write(Path(target), "\n\n---\n\n".join(note_markdown(n) for n in self.store.data["notes"]).encode("utf-8"))
                self.toast("全部笔记已导出。")
            except OSError:
                self.toast("导出失败，请更换保存位置。")

    @staticmethod
    def open_link(url):
        if url.scheme() in {"https", "http"}:
            QDesktopServices.openUrl(url)

    @staticmethod
    def open_usage():
        QDesktopServices.openUrl(QUrl("https://chatgpt.com/settings/usage"))

    def toast(self, message, duration=4500):
        self.notice.setText(message)
        self.place_notice()
        self.notice.show()
        self.notice.raise_()
        self.notice_timer.start(duration)

    def place_notice(self):
        self.notice.setFixedWidth(max(240, self.width()-28))
        self.notice.adjustSize()
        self.notice.move(14, max(8, self.height()-self.notice.height()-20))

    def closeEvent(self, event):
        self.persist()
        self.save_geometry()
        if not self.quitting and not self.smoke and QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            event.ignore()
        else:
            event.accept()

    def quit_app(self):
        if self.jobs:
            self.auth.cancel.set()
            if self.chat_worker:
                self.chat_worker.cancel.set()
            self.toast("已请求停止，等当前操作结束后再退出。")
            return
        self.quitting = True
        self.capture.stop()
        self.unregister_hotkeys()
        if self.bridge:
            self.bridge.close()
        self.tray.hide()
        self.close()
        QApplication.quit()


def store_value(store, key, default=None):
    return store.data["settings"].get(key, default)


def run(base):
    import sys
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setApplicationName("AskPaw")
    app.setQuitOnLastWindowClosed(False)
    if os.name == "nt":
        fonts = Path(os.environ.get("WINDIR", "C:/Windows"))/"Fonts"
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisym.ttf", "consola.ttf"):
            if (fonts/name).exists():
                QFontDatabase.addApplicationFont(str(fonts/name))
    smoke = "--smoke-test" in sys.argv
    mutex = None
    if os.name == "nt" and not smoke:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        mutex = kernel.CreateMutexW(None, False, "Local\\AskPaw-Study-Companion-v01")
        if ctypes.get_last_error() == 183:
            QMessageBox.information(None, "小爪已在运行", "请先从托盘退出旧版／另一份小爪，再打开本版。直接关闭窗口只是收起到托盘。")
            return 0
    root = Path(os.environ.get("ASKPAW_DATA_DIR", str(base/"data")))
    try:
        store = Store(root)
    except RuntimeError as exc:
        QMessageBox.critical(None, "AskPaw", str(exc))
        return 1
    window = Window(store, smoke)
    window.restore_material()
    window.show()
    if smoke:
        return smoke_test(window, base)
    return app.exec_()


def smoke_test(window, base):
    from PyQt5.QtTest import QTest
    out = Path(os.environ.get("ASKPAW_QA_DIR", str(base/"qa-v02")))
    out.mkdir(parents=True, exist_ok=True)
    window.thread = fresh_thread()
    window.clear_quote()
    window.resize_preset(360, 540)
    window.render_thread()
    QTest.qWait(100)
    window.grab().save(str(out/"01-compact.png"))
    assert window.width() == 360 and window.height() == 540, (window.width(), window.height())
    window.demo()
    window.prompt.setPlainText("我的真实问题")
    window.send_message()
    assert not window.thread.get("demo")
    assert not window.thread["messages"]  # Canned answers are never sent as context.
    assert window.prompt.toPlainText() == "我的真实问题"
    assert window.stack.currentIndex() == 2
    window.take_selection({"text": "这是刚选中的原文", "source": "https://example.com/#/chapter7"})
    assert window.quote == "这是刚选中的原文"
    assert window.source.text().endswith("#/chapter7")
    window.resize_preset(320, 430)
    window.notice.hide()
    QTest.qWait(100)
    window.grab().save(str(out/"02-small.png"))
    assert window.width() == 320 and window.height() == 430, (window.width(), window.height())
    window.resize_preset(380, 570)
    window.demo()
    window.notice.hide()
    QTest.qWait(100)
    window.grab().save(str(out/"03-chat.png"))
    window.save_note()
    window.show_tab(1)
    window.notice.hide()
    QTest.qWait(100)
    window.grab().save(str(out/"04-notes.png"))
    window.show_tab(2)
    QTest.qWait(100)
    window.grab().save(str(out/"05-settings.png"))
    assert not window.jobs
    result = {"ui": "passed", "version": "0.2.0", "demo_exit": True, "small_window": [320,430]}
    (out/"smoke-result.json").write_text(json.dumps(result), encoding="utf-8")
    print(json.dumps(result))
    window.quitting = True
    window.close()
    return 0
