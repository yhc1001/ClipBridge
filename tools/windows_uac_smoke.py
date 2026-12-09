"""Install and exercise the service ONLY on a disposable GitHub Windows runner."""
import os
import sys
if sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8")
if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("This installer/input test is restricted to disposable Windows CI runners")

import json
import queue
from pathlib import Path
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import win32api
import win32con
import win32security
import win32service
import win32ts
import win32evtlog
import win32process
import win32event

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from clipbridge import __version__
from clipbridge.config import ConfigStore
from clipbridge.input_engine import defaults
from clipbridge.security import fingerprint, unprotect
from clipbridge import windows_service_client as service


def wait(predicate, seconds=30):
    end = time.monotonic() + seconds
    error = None
    while time.monotonic() < end:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exception:
            error = exception
        time.sleep(.15)
    raise RuntimeError("UAC service test timed out: " + repr(error))


def packet(connection, data):
    connection.sendall(struct.pack("!I", len(data)) + data)


def receive(connection):
    def exact(size):
        result = bytearray()
        while len(result) < size:
            value = connection.recv(size - len(result))
            if not value:
                raise EOFError()
            result.extend(value)
        return bytes(result)
    size = struct.unpack("!I", exact(4))[0]
    assert size <= 4 * 1024**2
    return exact(size)


class NativeTestPeer:
    def __init__(self, directory, server, client):
        cert, key = directory / "server.pem", directory / "server.key"
        cert.write_text(server.cert_pem)
        key.write_bytes(unprotect(server.protected_key))
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(cert, key)
        self.context.verify_mode = ssl.CERT_REQUIRED
        self.context.load_verify_locations(cadata=client.cert_pem)
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(4)
        self.listener.settimeout(.5)
        self.port = self.listener.getsockname()[1]
        self.stop = threading.Event()
        self.count = 0
        self.connection = None
        self.error = None
        self.outgoing = queue.Queue()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while not self.stop.is_set():
            connection = None
            try:
                raw, _ = self.listener.accept()
                raw.settimeout(3)
                connection = self.context.wrap_socket(raw, server_side=True)
                packet(connection, b"Barrier" + struct.pack("!HH", 1, 8))
                assert receive(connection).startswith(b"Barrier")
                packet(connection, b"QINF")
                while not receive(connection).startswith(b"DINF"):
                    pass
                packet(connection, b"CIAK")
                packet(connection, b"DSOP" + struct.pack("!I", 4) + b"CLPS" + struct.pack("!I", 0) + b"CLSZ" + struct.pack("!I", 0))
                self.connection = connection
                self.count += 1
                last = time.monotonic()
                connection.settimeout(.2)
                while not self.stop.is_set():
                    while not self.outgoing.empty():
                        packet(connection, self.outgoing.get_nowait())
                    if time.monotonic() - last >= 1:
                        packet(connection, b"CALV")
                        last = time.monotonic()
                    try:
                        receive(connection)
                    except socket.timeout:
                        continue
            except socket.timeout:
                continue
            except (OSError, EOFError):
                pass
            except Exception as error:
                self.error = repr(error)
            finally:
                self.connection = None
                if connection:
                    connection.close()

    def send(self, data):
        self.outgoing.put(data)

    def close(self):
        self.stop.set()
        if self.connection:
            self.connection.close()
        self.listener.close()


def check_primary_caps_lock(directory, primary, secondary, port):
    """Capture the real primary's screen-entry mask on the disposable desktop."""
    from windows_secure_desktop_probe import CAPS_LOCK, Probe
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.load_verify_locations(cadata=primary.cert_pem)
    cert, key = directory / "probe.pem", directory / "probe.key"
    cert.write_text(secondary.cert_pem)
    key.write_bytes(unprotect(secondary.protected_key))
    context.load_cert_chain(cert, key)
    name = b"CIClient"
    screen_width = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
    y = win32api.GetSystemMetrics(win32con.SM_CYSCREEN) // 2
    probe = Probe(private=False)

    def receive_until(connection, code):
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            message = receive(connection)
            if message.startswith(code):
                return message
        raise AssertionError(f"Missing primary transition message: {code!r}")

    with socket.create_connection(("127.0.0.1", port), timeout=8) as raw:
        with context.wrap_socket(raw) as connection:
            hello = receive(connection)
            assert len(hello) == 11, hello
            packet(connection, hello + struct.pack("!I", len(name)) + name)
            receive_until(connection, b"QINF")
            packet(connection, b"DINF" + struct.pack("!7h", 0, 0, 640, 480, 0, 320, 240))
            receive_until(connection, b"DSOP")
            probe.thread.start()
            initial = None
            try:
                assert probe.ready.wait(8) and probe.error is None, probe.error
                initial = probe.caps
                # Toggle while a normal application owns keyboard focus, then
                # move to the screen edge before sending any other keyboard input.
                for target in (not initial, initial):
                    since = len(probe.keys)
                    probe.tap_caps()
                    wait(lambda: len(probe.keys) >= since + 2 and probe.caps is target, 5)
                    assert not probe.error, probe.error
                    win32api.SetCursorPos((screen_width // 2, y))
                    time.sleep(.1)
                    # Absolute injected mouse motion enters through the real
                    # Windows low-level input hook; SetCursorPos alone can skip it.
                    win32api.mouse_event(win32con.MOUSEEVENTF_MOVE | win32con.MOUSEEVENTF_ABSOLUTE, 65535, 32768)
                    message = receive_until(connection, b"CINN")
                    assert bool(struct.unpack("!HHIH", message[4:])[3] & CAPS_LOCK) is target, (target, message.hex())
                    win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, -100, 0)
                    receive_until(connection, b"COUT")
                print("Windows primary screen edge: outgoing Caps Lock matches local ON and OFF: PASS", flush=True)
            finally:
                if initial is not None and probe.caps != initial:
                    probe.tap_caps()
                    time.sleep(.15)
                probe.done.set()
                probe.thread.join(timeout=8)
                assert not probe.thread.is_alive()


def scm_status():
    manager = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_CONNECT)
    handle = win32service.OpenService(manager, service.SERVICE_NAME, win32service.SERVICE_QUERY_STATUS)
    try:
        return win32service.QueryServiceStatusEx(handle)
    finally:
        win32service.CloseServiceHandle(handle)
        win32service.CloseServiceHandle(manager)


def terminate(pid):
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_ADJUST_PRIVILEGES | win32con.TOKEN_QUERY)
    try:
        win32security.AdjustTokenPrivileges(token, False, [(win32security.LookupPrivilegeValue(None, win32security.SE_DEBUG_NAME), win32con.SE_PRIVILEGE_ENABLED)])
    finally:
        token.Close()
    process = win32api.OpenProcess(win32con.PROCESS_TERMINATE, False, pid)
    try:
        win32api.TerminateProcess(process, 123)
    finally:
        process.Close()


def diagnostics():
    for name in ("Application", "System"):
        handle = win32evtlog.OpenEventLog(None, name)
        try:
            kept = 0
            for _ in range(8):
                records = win32evtlog.ReadEventLog(handle, win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ, 0)
                for record in records:
                    message = " ".join(record.StringInserts or [])
                    if any(word in message for word in ("ClipBridgeInput", "windows_input_service", "service_bootstrap")):
                        print("Own service event: " + message[-4000:], flush=True)
                        kept += 1
                        if kept >= 8:
                            break
                if not records or kept >= 8:
                    break
        finally:
            win32evtlog.CloseEventLog(handle)


def check_restricted_owner(directory):
    """Exercise actual access checks using a Medium-IL, non-admin thread token.

    GitHub's runner window station can reject startup of an otherwise valid
    filtered child (STATUS_DLL_INIT_FAILED). Impersonation avoids that unrelated
    desktop bootstrap and leaves every service/pipe/process access check under
    the same restricted token. This never relaxes runner desktop permissions.
    """
    import ctypes
    import pywintypes
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_ALL_ACCESS)
    restricted = thread_token = None
    try:
        admins = win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid)
        restricted = win32security.CreateRestrictedToken(token, 1, [(admins, 0)], None, None)
        win32security.SetTokenInformation(restricted, win32security.TokenIntegrityLevel,
            (win32security.ConvertStringSidToSid("S-1-16-8192"), 0x20))
        win32security.ImpersonateLoggedOnUser(restricted)
        try:
            thread_token = win32security.OpenThreadToken(win32api.GetCurrentThread(), win32con.TOKEN_QUERY, True)
            assert not win32security.CheckTokenMembership(thread_token, admins)
            integrity = win32security.GetTokenInformation(thread_token, win32security.TokenIntegrityLevel)
            assert win32security.ConvertSidToStringSid(integrity[0]) == "S-1-16-8192"
            assert service.request({"operation": "status"})["ok"]
            for access in (win32con.PROCESS_VM_WRITE, win32con.PROCESS_TERMINATE):
                try:
                    process = win32api.OpenProcess(access, False, scm_status()["ProcessId"])
                except pywintypes.error as error:
                    assert error.winerror == 5
                else:
                    process.Close()
                    raise AssertionError("Unnecessary SYSTEM process rights granted")
        finally:
            win32security.RevertToSelf()
        print("Medium-integrity non-admin owner: authenticated service query; process injection/termination denied: PASS", flush=True)
    finally:
        if thread_token:
            thread_token.Close()
        if restricted:
            restricted.Close()
        token.Close()


def check():
    installer = ROOT / "dist" / ("v" + __version__) / "ClipBridge-UAC-setup-x64.msi"
    with tempfile.TemporaryDirectory(prefix="ClipBridge-service-CI-") as temporary:
        directory = Path(temporary)
        log = directory / "install.log"
        peer = None
        try:
            result = subprocess.run(["msiexec", "/i", str(installer), "/qn", "/norestart", "/l*v", str(log)], timeout=300)
            if result.returncode not in (0, 3010):
                print(log.read_text(encoding="utf-16", errors="replace")[-18000:])
                raise RuntimeError("MSI installation failed: " + str(result.returncode))
            wait(lambda: service.installation())
            wait(lambda: service.request({"operation": "status"}))
            print("MSI installation, enrolled owner, authenticated local SYSTEM service: PASS", flush=True)
            check_restricted_owner(directory)
            from win32com.client.dynamic import Dispatch
            from clipbridge.windows_input_firewall import SETUP_RULE
            setup_rule = Dispatch("HNetCfg.FwPolicy2").Rules.Item(SETUP_RULE)
            assert setup_rule.Profiles == 2 and set(setup_rule.LocalPorts.split(",")) == {"24802", "45832"}
            assert Path(setup_rule.ApplicationName).name == "ClipBridge.exe"
            print("Unified approval/clipboard listener firewall: fixed GUI, Private LAN/Tailscale ports: PASS", flush=True)
            config = ConfigStore(directory / "client").load()
            server = ConfigStore(directory / "server").load()
            peer = NativeTestPeer(directory, server, config)
            settings = defaults()
            settings.update(enabled=True, mode="client", name="CIClient", server_ip="127.0.0.1", port=peer.port,
                trusted_servers=[fingerprint(server.cert_pem)], screens=[{"name": "CIClient", "x": 0, "y": 0}])
            service.configure(config, settings)
            wait(lambda: peer.count >= 1)
            def connected_status():
                value = service.request({"operation": "status"})
                return value if value.get("native_ipc_secured") and value.get("connected") else None
            status = wait(connected_status)
            assert status["pid"] and status["identity"]["sid"] == "S-1-5-18", status
            assert status["identity"]["ui_access"] and status["identity"]["session"] == win32ts.WTSGetActiveConsoleSessionId(), status
            print("Installed native core: mutual TLS, SYSTEM, active console session, UIAccess token: PASS", flush=True)
            from windows_secure_desktop_probe import verify
            verify(peer)
            try:
                service.request({"operation": "execute", "command": "not-allowed"})
                raise AssertionError("Service accepted arbitrary command")
            except RuntimeError:
                pass
            print("Service rejects arbitrary execution operation: PASS", flush=True)
            first = status["pid"]
            terminate(first)
            wait(lambda: peer.count >= 2)
            assert service.request({"operation": "status"})["pid"] != first
            print("Native input child crash automatic recovery: PASS", flush=True)
            daemon = scm_status()["ProcessId"]
            terminate(daemon)
            wait(lambda: peer.count >= 3, 45)
            assert scm_status()["ProcessId"] != daemon
            print("SCM service failure restart and persisted identity reconnect: PASS", flush=True)
            service.request({"operation": "suspend"})
            assert service.request({"operation": "status"})["pid"] == 0
            service.control(False)
            wait(lambda: scm_status()["CurrentState"] == win32service.SERVICE_STOPPED)
            service.control(True)
            wait(lambda: peer.count >= 4)
            print("OS shutdown suspend retains enabled input for next service start: PASS", flush=True)
            service.request({"operation": "stop"})
            assert service.request({"operation": "status"})["pid"] == 0
            print("Explicit stop closes input child: PASS", flush=True)
            service.control(False)
            wait(lambda: scm_status()["CurrentState"] == win32service.SERVICE_STOPPED)
            service.control(True)
            time.sleep(1)
            assert service.request({"operation": "status"})["pid"] == 0
            print("Explicit stop remains disabled after service restart: PASS", flush=True)
            # Exercise actual firewall COM registration only on the disposable
            # runner. Bind an available port; only our fixed installed core can
            # use this private-network inbound rule.
            from win32com.client.dynamic import Dispatch
            from clipbridge.windows_input_firewall import RULE
            with socket.socket() as free:
                free.bind(("127.0.0.1", 0))
                port = free.getsockname()[1]
            server_settings = dict(settings, mode="server", name="CIMain", port=port, trusted_clients=[fingerprint(server.cert_pem)],
                                   screens=[{"name": "CIMain", "x": 0, "y": 0}, {"name": "CIClient", "x": 1, "y": 0}])
            service.configure(config, server_settings)
            policy = Dispatch("HNetCfg.FwPolicy2")
            rule = wait(lambda: policy.Rules.Item(RULE))
            assert rule.LocalPorts == str(port) and rule.Protocol == 6 and rule.Profiles == 2
            assert rule.Direction == 1 and rule.Action == 1 and rule.Enabled and not rule.EdgeTraversal
            assert "LocalSubnet" in rule.RemoteAddresses and "100.64.0.0" in rule.RemoteAddresses
            expected = Path(service.installation()["executable"]).parent / "_internal/input-engine/deskflow-core.exe"
            assert Path(rule.ApplicationName).resolve() == expected.resolve(), rule.ApplicationName
            check_primary_caps_lock(directory, config, server, port)
            service.request({"operation": "stop"})
            assert not any(item.Name == RULE for item in policy.Rules)
            print("Private-only fixed-application/port LAN/Tailscale firewall registration and cleanup: PASS", flush=True)
        except Exception:
            diagnostics()
            try:
                print("Service diagnostic: " + json.dumps(service.request({"operation": "status"})), flush=True)
            except Exception as error:
                print("Service diagnostic unavailable: " + repr(error), flush=True)
            if log.exists():
                print(log.read_text(encoding="utf-16", errors="replace")[-18000:], flush=True)
            raise
        finally:
            if peer:
                peer.close()
            removal = subprocess.run(["msiexec", "/x", str(installer), "/qn", "/norestart"], timeout=180)
            assert removal.returncode in (0, 1605, 3010), removal.returncode
            assert service.installation() is None
            print("MSI service and registration removal: PASS", flush=True)


if __name__ == "__main__":
    check()
