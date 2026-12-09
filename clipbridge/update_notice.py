"""Check for releases asynchronously and open only the official release page."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__
from .release_check import MAX_RESPONSE, RELEASES, edition_asset, select_release


class UpdateNotice(QObject):
    # tag, manual check, error
    completed = Signal(object, bool, bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.timer = QTimer(self, interval=6 * 60 * 60 * 1000)
        self.timer.timeout.connect(self.check)
        self.initial = QTimer(self, interval=10000, singleShot=True)
        self.initial.timeout.connect(self.check)
        self.deadline = QTimer(self, interval=15000, singleShot=True)
        self.deadline.timeout.connect(self.cancel_reply)
        installed = sys.platform == "win32" and (Path(sys.executable).parent / "InputService" / "ClipBridgeInputService.exe").is_file()
        self.asset = edition_asset(installed=installed)
        self.reply = None
        self.manual = False
        self.body = bytearray()

    def schedule(self, enabled):
        if enabled and self.asset:
            if not self.timer.isActive():
                self.initial.start()
                self.timer.start()
        else:
            self.initial.stop()
            self.timer.stop()
            if not self.manual:
                self.stop_request()

    def check(self, manual=False):
        if not self.asset:
            self.completed.emit(None, manual, True)
            return
        if self.reply is not None:
            self.manual = self.manual or manual
            return
        self.initial.stop()
        self.manual = manual
        self.body.clear()
        request = QNetworkRequest(QUrl(RELEASES))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", b"ClipBridge")
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        self.reply = self.network.get(request)
        self.reply.setReadBufferSize(64 * 1024)
        self.reply.readyRead.connect(self.read_reply)
        self.reply.finished.connect(self.finish)
        self.deadline.start()

    def read_reply(self):
        if self.reply is None:
            return
        self.body.extend(bytes(self.reply.read(MAX_RESPONSE - len(self.body) + 1)))
        if len(self.body) > MAX_RESPONSE:
            self.cancel_reply()

    def finish(self):
        reply, manual = self.reply, self.manual
        self.reply = None
        self.manual = False
        self.deadline.stop()
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = reply.error() != QNetworkReply.NetworkError.NoError or code != 200
        tag = None
        if not error:
            self.body.extend(bytes(reply.read(MAX_RESPONSE - len(self.body) + 1)))
            try:
                if len(self.body) > MAX_RESPONSE:
                    raise ValueError("Release response too large")
                tag = select_release(json.loads(self.body), __version__, self.asset)
            except (ValueError, RecursionError):
                error = True
        self.body.clear()
        reply.deleteLater()
        self.completed.emit(tag, manual, error)

    def cancel_reply(self):
        if self.reply is not None:
            self.reply.abort()

    def stop_request(self):
        if self.reply is not None:
            self.reply.finished.disconnect(self.finish)
            self.reply.readyRead.disconnect(self.read_reply)
            self.reply.abort()
            self.reply.deleteLater()
            self.reply = None
        self.manual = False
        self.body.clear()
        self.deadline.stop()

    def close(self):
        self.initial.stop()
        self.timer.stop()
        self.stop_request()
