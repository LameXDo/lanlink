"""LanLink: private Windows remote desktop over LAN or Tailscale."""

import io
import os
import queue
import secrets
import socket
import ssl
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import mss
from PIL import Image, ImageTk

from protocol import Peer, ProtocolError
from security import (auth_response, fingerprint, host_context, load_config,
                      own_fingerprint, save_config, viewer_context)
from wincontrol import InputController, virtual_bounds

PORT = 47822
CHUNK = 256 * 1024
MAX_CLIPBOARD = 1024 * 1024


def local_addresses():
    addresses = set()
    try:
        for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = entry[4][0]
            if not address.startswith("127."):
                addresses.add(address)
    except OSError:
        pass
    return ", ".join(sorted(addresses)) or "Check ipconfig or Tailscale"


def downloads_dir():
    result = Path.home() / "Downloads" / "LanLink"
    result.mkdir(parents=True, exist_ok=True)
    return result


def safe_filename(name):
    if not isinstance(name, str):
        return "file"
    name = name.replace("\\", "/").split("/")[-1]
    name = "".join(c for c in name if c not in '<>:"/\\|?*' and ord(c) >= 32).strip(" .")
    return (name[:180] or "file")


def unique_path(folder, name):
    candidate = folder / safe_filename(name)
    if not candidate.exists() and not candidate.with_name(candidate.name + ".part").exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    for i in range(1, 100000):
        item = folder / f"{stem} ({i}){suffix}"
        if not item.exists() and not item.with_name(item.name + ".part").exists():
            return item
    raise OSError("Too many files with the same name")


class FileReceiver:
    def __init__(self, status):
        self.transfers = {}
        self.status = status

    def handle(self, header, payload):
        kind = header["type"]
        transfer_id = header.get("id")
        if not isinstance(transfer_id, str) or len(transfer_id) > 80:
            raise ProtocolError("Invalid transfer ID")
        if kind == "file_start":
            name, size = header.get("name"), header.get("total")
            if not isinstance(name, str) or type(size) is not int or size < 0 or transfer_id in self.transfers:
                raise ProtocolError("Invalid transfer")
            folder = downloads_dir()
            final = unique_path(folder, name)
            partial = final.with_name(final.name + ".part")
            handle = partial.open("xb")
            self.transfers[transfer_id] = [handle, partial, final, size, 0]
            self.status(f"Receiving {final.name}…")
        elif kind == "file_chunk":
            item = self.transfers.get(transfer_id)
            if item is None or item[4] + len(payload) > item[3]:
                raise ProtocolError("Unexpected file data")
            item[0].write(payload)
            item[4] += len(payload)
        elif kind == "file_end":
            item = self.transfers.pop(transfer_id, None)
            if item is None:
                raise ProtocolError("Unexpected end of file")
            item[0].close()
            if item[4] != item[3]:
                item[1].unlink(missing_ok=True)
                raise ProtocolError("Incomplete file")
            os.replace(item[1], item[2])
            self.status(f"Saved {item[2]}")

    def close(self):
        for handle, partial, _final, _size, _received in self.transfers.values():
            handle.close()
            partial.unlink(missing_ok=True)
        self.transfers.clear()


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("LanLink")
        self.root.geometry("1100x720")
        self.root.minsize(720, 500)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.config = load_config()
        self.ui_queue = queue.Queue()
        self.frame_lock = threading.Lock()
        self.latest_frame = None
        self.frame_version = 0
        self.drawn_version = -1
        self.remote_bounds = None
        self.image_rect = None
        self.photo = None
        self.host_listener = None
        self.host_peer = None
        self.viewer_peer = None
        self.host_stop = threading.Event()
        self.viewer_stop = threading.Event()
        self.viewer_out = queue.Queue(maxsize=500)
        self.host_out = queue.Queue(maxsize=100)
        self.last_clipboard = None
        self.clipboard_enabled = tk.BooleanVar(value=True)
        self.control_enabled = tk.BooleanVar(value=True)
        self.host_status = tk.StringVar(value="Stopped")
        self.viewer_status = tk.StringVar(value="Disconnected")
        self.address = tk.StringVar()
        self.code = tk.StringVar()
        self.port = tk.StringVar(value=str(PORT))
        self._build_ui()
        self.root.after(30, self._tick)
        self.root.after(1000, self._poll_clipboard)

    def _build_ui(self):
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="LanLink", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Remote desktop for your LAN or Tailscale network").pack(anchor="w", pady=(0, 8))
        tabs = ttk.Notebook(outer)
        tabs.pack(fill="both", expand=True)
        host = ttk.Frame(tabs, padding=16)
        viewer = ttk.Frame(tabs, padding=10)
        tabs.add(host, text="Share this PC")
        tabs.add(viewer, text="Connect to a PC")

        ttk.Label(host, text="This PC's address", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(host, text=local_addresses(), wraplength=950).pack(anchor="w", pady=(3, 14))
        ttk.Label(host, text="Access code", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        code_row = ttk.Frame(host)
        code_row.pack(anchor="w", pady=(3, 12))
        self.code_label = ttk.Label(code_row, text="•" * 32, font=("Consolas", 13))
        self.code_label.pack(side="left", padx=(0, 12))
        self.code_visible = False
        ttk.Button(code_row, text="Show / Hide", command=self.toggle_code).pack(side="left")
        ttk.Button(code_row, text="Copy", command=self.copy_code).pack(side="left", padx=6)
        ttk.Label(host, text="Certificate fingerprint", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(host, text=own_fingerprint(), wraplength=950, font=("Consolas", 9)).pack(anchor="w", pady=(3, 14))
        host_actions = ttk.Frame(host)
        host_actions.pack(anchor="w")
        self.start_button = ttk.Button(host_actions, text="Start sharing", command=self.start_host)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(host_actions, text="Stop sharing", command=self.stop_host, state="disabled")
        self.stop_button.pack(side="left", padx=6)
        ttk.Button(host_actions, text="Send file to viewer", command=lambda: self.send_file(self.host_peer)).pack(side="left", padx=6)
        ttk.Label(host, textvariable=self.host_status, font=("Segoe UI", 10)).pack(anchor="w", pady=(15, 5))
        ttk.Label(host, text="Incoming files are saved in Downloads\\LanLink. Sharing stops when you close the app.",
                  wraplength=950).pack(anchor="w")

        connect = ttk.Frame(viewer)
        connect.pack(fill="x", pady=(0, 8))
        ttk.Label(connect, text="Host IP / Tailscale IP").grid(row=0, column=0, sticky="w")
        ttk.Entry(connect, textvariable=self.address, width=23).grid(row=1, column=0, sticky="ew", padx=(0, 8))
        ttk.Label(connect, text="Port").grid(row=0, column=1, sticky="w")
        ttk.Entry(connect, textvariable=self.port, width=8).grid(row=1, column=1, padx=(0, 8))
        ttk.Label(connect, text="Access code").grid(row=0, column=2, sticky="w")
        ttk.Entry(connect, textvariable=self.code, show="•", width=37).grid(row=1, column=2, sticky="ew", padx=(0, 8))
        self.connect_button = ttk.Button(connect, text="Connect", command=self.connect)
        self.connect_button.grid(row=1, column=3, padx=(0, 6))
        ttk.Button(connect, text="Disconnect", command=self.disconnect).grid(row=1, column=4)
        connect.columnconfigure(2, weight=1)
        options = ttk.Frame(viewer)
        options.pack(fill="x", pady=(0, 8))
        ttk.Checkbutton(options, text="Remote control", variable=self.control_enabled).pack(side="left")
        ttk.Checkbutton(options, text="Sync text clipboard", variable=self.clipboard_enabled).pack(side="left", padx=16)
        ttk.Button(options, text="Send file to host", command=lambda: self.send_file(self.viewer_peer)).pack(side="left")
        ttk.Label(options, textvariable=self.viewer_status).pack(side="right")
        self.canvas = tk.Canvas(viewer, bg="#18212d", highlightthickness=0, takefocus=True)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_text(20, 20, anchor="nw", fill="white", text="Connect to see the remote desktop.", tags="hint")
        self.canvas.bind("<Motion>", self._mouse_move)
        for number in (1, 2, 3):
            self.canvas.bind(f"<ButtonPress-{number}>", lambda e, n=number: self._mouse_button(e, n, True))
            self.canvas.bind(f"<ButtonRelease-{number}>", lambda e, n=number: self._mouse_button(e, n, False))
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<KeyPress>", lambda e: self._key(e, True))
        self.canvas.bind("<KeyRelease>", lambda e: self._key(e, False))
        self.canvas.bind("<FocusOut>", self._focus_out)

    def ui(self, fn):
        self.ui_queue.put(fn)

    def status(self, role, text):
        self.ui(lambda: (self.host_status if role == "host" else self.viewer_status).set(text))

    def _tick(self):
        try:
            for _ in range(100):
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        with self.frame_lock:
            if self.latest_frame is not None and self.drawn_version != self.frame_version:
                frame = self.latest_frame
                self.drawn_version = self.frame_version
            else:
                frame = None
        if frame:
            try:
                self._draw_frame(*frame)
            except Exception as exc:
                self.viewer_status.set(f"Display error: {exc}")
        self.root.after(30, self._tick)

    def _draw_frame(self, data, bounds):
        image = Image.open(io.BytesIO(data))
        image.load()
        cw, ch = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        scale = min(cw / image.width, ch / image.height)
        width, height = max(1, int(image.width * scale)), max(1, int(image.height * scale))
        image = image.resize((width, height), Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(image)
        left, top = (cw - width) // 2, (ch - height) // 2
        self.canvas.delete("all")
        self.canvas.create_image(left, top, image=self.photo, anchor="nw")
        self.image_rect = (left, top, width, height)
        self.remote_bounds = bounds

    def toggle_code(self):
        self.code_visible = not self.code_visible
        self.code_label.config(text=self.config["access_code"] if self.code_visible else "•" * 32)

    def copy_code(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.config["access_code"])
        self.host_status.set("Access code copied")

    def start_host(self):
        if self.host_listener:
            return
        try:
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("0.0.0.0", PORT))
            listener.listen(1)
            listener.settimeout(0.5)
            context = host_context()
        except Exception as exc:
            messagebox.showerror("Cannot start sharing", str(exc))
            return
        self.host_listener = listener
        self.host_stop.clear()
        self.start_button.config(state="disabled")
        self.stop_button.config(state="normal")
        self.host_status.set(f"Sharing on port {PORT}; waiting for a connection")
        threading.Thread(target=self._accept_loop, args=(listener, context), daemon=True).start()

    def _accept_loop(self, listener, context):
        while not self.host_stop.is_set():
            try:
                raw, address = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if self.host_peer:
                raw.close()
                continue
            try:
                raw.settimeout(10)
                secure = context.wrap_socket(raw, server_side=True)
                peer = Peer(secure)
                nonce = secrets.token_hex(32)
                peer.send("challenge", nonce=nonce)
                msg, _ = peer.receive()
                import hmac
                if msg["type"] != "auth" or not hmac.compare_digest(
                        str(msg.get("response", "")), auth_response(self.config["access_code"], nonce)):
                    peer.send("auth_failed")
                    peer.close()
                    self.status("host", f"Rejected connection from {address[0]}")
                    continue
                peer.send("auth_ok")
                secure.settimeout(None)
                self.host_peer = peer
                self.status("host", f"Connected to {address[0]}")
                threading.Thread(target=self._screen_loop, args=(peer,), daemon=True).start()
                threading.Thread(target=self._outgoing_loop, args=(peer, self.host_out), daemon=True).start()
                self._read_loop(peer, "host")
            except Exception as exc:
                self.status("host", f"Connection ended: {exc}")
                try:
                    raw.close()
                except OSError:
                    pass
            finally:
                if self.host_peer:
                    self.host_peer.close()
                    self.host_peer = None
                self._clear_queue(self.host_out)
                if not self.host_stop.is_set():
                    self.status("host", f"Sharing on port {PORT}; waiting for a connection")

    def stop_host(self):
        self.host_stop.set()
        if self.host_peer:
            self.host_peer.close()
            self.host_peer = None
        if self.host_listener:
            self.host_listener.close()
            self.host_listener = None
        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")
        self.host_status.set("Stopped")

    def connect(self):
        if self.viewer_peer:
            self.disconnect()
        host = self.address.get().strip()
        code = self.code.get().strip()
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535:
                raise ValueError()
        except ValueError:
            messagebox.showerror("Invalid port", "Enter a port between 1 and 65535.")
            return
        if not host or not code:
            messagebox.showerror("Missing details", "Enter the host address and access code.")
            return
        self.viewer_stop.clear()
        self.connect_button.config(state="disabled")
        self.viewer_status.set("Connecting…")
        threading.Thread(target=self._connect_worker, args=(host, port, code), daemon=True).start()

    def _connect_worker(self, host, port, code):
        peer = None
        secure = None
        try:
            raw = socket.create_connection((host, port), timeout=10)
            secure = viewer_context().wrap_socket(raw, server_hostname=host)
            secure.settimeout(10)
            fp = fingerprint(secure.getpeercert(binary_form=True))
            identity = f"{host}:{port}"
            saved = self.config["trusted_hosts"].get(identity)
            if saved != fp:
                answer = []
                ready = threading.Event()
                def ask():
                    title = "Host identity changed" if saved else "Verify this host"
                    detail = ("The certificate fingerprint changed. Check the host before trusting it again.\n\n"
                              if saved else "Compare this fingerprint with the one shown on the host PC.\n\n")
                    answer.append(messagebox.askyesno(title, detail + fp + "\n\nTrust this host?"))
                    ready.set()
                self.ui(ask)
                if not ready.wait(120) or not answer or not answer[0]:
                    raise ConnectionError("Host identity was not trusted")
            if self.viewer_stop.is_set():
                raise ConnectionError("Connection cancelled")
            peer = Peer(secure)
            msg, _ = peer.receive()
            if msg["type"] != "challenge" or not isinstance(msg.get("nonce"), str):
                raise ProtocolError("Invalid authentication challenge")
            peer.send("auth", response=auth_response(code, msg["nonce"]))
            msg, _ = peer.receive()
            if msg["type"] != "auth_ok":
                raise ConnectionError("Incorrect access code")
            if self.viewer_stop.is_set():
                raise ConnectionError("Connection cancelled")
            self.config["trusted_hosts"][identity] = fp
            save_config(self.config)
            secure.settimeout(None)
            self.viewer_peer = peer
            self.status("viewer", f"Connected to {identity}")
            threading.Thread(target=self._outgoing_loop, args=(peer, self.viewer_out), daemon=True).start()
            self._read_loop(peer, "viewer")
        except Exception as exc:
            self.status("viewer", f"Disconnected: {exc}")
        finally:
            if peer:
                peer.close()
            elif secure:
                secure.close()
            if self.viewer_peer is peer:
                self.viewer_peer = None
            self._clear_queue(self.viewer_out)
            self.ui(lambda: self.connect_button.config(state="normal"))

    def disconnect(self):
        self.viewer_stop.set()
        if self.viewer_peer:
            self.viewer_peer.close()
            self.viewer_peer = None
        self.viewer_status.set("Disconnected")
        self.connect_button.config(state="normal")

    def _screen_loop(self, peer):
        try:
            with mss.mss() as capture:
                while self.host_peer is peer and not self.host_stop.is_set():
                    started = time.monotonic()
                    bounds = capture.monitors[0]
                    shot = capture.grab(bounds)
                    image = Image.frombytes("RGB", shot.size, shot.rgb)
                    if image.width > 1920:
                        image.thumbnail((1920, 1200), Image.Resampling.BILINEAR)
                    buffer = io.BytesIO()
                    image.save(buffer, "JPEG", quality=62, optimize=False)
                    peer.send("frame", buffer.getvalue(), bounds={
                        "left": bounds["left"], "top": bounds["top"],
                        "width": bounds["width"], "height": bounds["height"]})
                    time.sleep(max(0, 0.125 - (time.monotonic() - started)))
        except Exception as exc:
            self.status("host", f"Screen sharing stopped: {exc}")
            peer.close()

    def _read_loop(self, peer, role):
        receiver = FileReceiver(lambda text: self.status(role, text))
        controller = InputController() if role == "host" else None
        try:
            while (self.host_peer if role == "host" else self.viewer_peer) is peer:
                msg, payload = peer.receive()
                kind = msg["type"]
                if kind == "frame" and role == "viewer":
                    bounds = msg.get("bounds")
                    if not isinstance(bounds, dict) or not all(type(bounds.get(k)) is int for k in ("left", "top", "width", "height")):
                        raise ProtocolError("Invalid screen bounds")
                    if bounds["width"] <= 0 or bounds["height"] <= 0:
                        raise ProtocolError("Invalid screen size")
                    with self.frame_lock:
                        self.latest_frame = (payload, bounds)
                        self.frame_version += 1
                elif kind == "input" and role == "host":
                    controller.handle(msg, virtual_bounds())
                elif kind == "clipboard":
                    content = msg.get("text")
                    if isinstance(content, str) and len(content.encode("utf-8")) <= MAX_CLIPBOARD:
                        self.ui(lambda c=content: self._set_clipboard(c))
                elif kind in ("file_start", "file_chunk", "file_end"):
                    receiver.handle(msg, payload)
                else:
                    raise ProtocolError(f"Unexpected message: {kind}")
        except (ConnectionError, OSError, ssl.SSLError, ProtocolError) as exc:
            self.status(role, f"Connection ended: {exc}")
        finally:
            receiver.close()
            if controller:
                controller.release_all()

    def _outgoing_loop(self, peer, outbox):
        try:
            while not peer.closed:
                try:
                    kind, fields = outbox.get(timeout=0.3)
                except queue.Empty:
                    continue
                peer.send(kind, **fields)
        except (ConnectionError, OSError):
            peer.close()

    @staticmethod
    def _clear_queue(outbox):
        try:
            while True:
                outbox.get_nowait()
        except queue.Empty:
            pass

    def _queue_input(self, **fields):
        if not self.viewer_peer or not self.control_enabled.get():
            return
        try:
            self.viewer_out.put_nowait(("input", fields))
        except queue.Full:
            if fields.get("event") != "move":
                self.viewer_peer.close()  # Avoid a stuck remote key or mouse button.

    def _coordinates(self, event):
        if not self.image_rect or not self.remote_bounds:
            return None
        left, top, width, height = self.image_rect
        if not left <= event.x < left + width or not top <= event.y < top + height:
            return None
        return (min(self.remote_bounds["width"] - 1, int((event.x - left) * self.remote_bounds["width"] / width)),
                min(self.remote_bounds["height"] - 1, int((event.y - top) * self.remote_bounds["height"] / height)))

    def _mouse_move(self, event):
        point = self._coordinates(event)
        if point:
            self._queue_input(event="move", x=point[0], y=point[1])

    def _mouse_button(self, event, button, down):
        point = self._coordinates(event)
        if point:
            if down:
                self.canvas.focus_set()
            self._queue_input(event="move", x=point[0], y=point[1])
            self._queue_input(event="button", button=button, down=down)

    def _wheel(self, event):
        point = self._coordinates(event)
        if point:
            self._queue_input(event="move", x=point[0], y=point[1])
            self._queue_input(event="wheel", delta=event.delta)

    def _key(self, event, down):
        if 1 <= event.keycode <= 255:
            self._queue_input(event="key", vk=event.keycode, down=down)
        return "break"

    def _focus_out(self, _event):
        # Release common modifiers if focus leaves the remote desktop.
        for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C):
            self._queue_input(event="key", vk=vk, down=False)

    def _poll_clipboard(self):
        try:
            value = self.root.clipboard_get()
            if value != self.last_clipboard:
                self.last_clipboard = value
                if self.clipboard_enabled.get() and len(value.encode("utf-8")) <= MAX_CLIPBOARD:
                    for peer, outbox in ((self.host_peer, self.host_out), (self.viewer_peer, self.viewer_out)):
                        if peer:
                            try:
                                outbox.put_nowait(("clipboard", {"text": value}))
                            except queue.Full:
                                pass
        except tk.TclError:
            pass
        self.root.after(1000, self._poll_clipboard)

    def _set_clipboard(self, value):
        self.last_clipboard = value
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
        except tk.TclError:
            pass

    def send_file(self, peer):
        if not peer:
            messagebox.showinfo("Not connected", "Connect first to send a file.")
            return
        selected = filedialog.askopenfilename(title="Choose a file to send")
        if not selected:
            return
        threading.Thread(target=self._send_file_worker, args=(peer, Path(selected)), daemon=True).start()

    def _send_file_worker(self, peer, path):
        role = "host" if peer is self.host_peer else "viewer"
        try:
            transfer_id = secrets.token_hex(8)
            size = path.stat().st_size
            self.status(role, f"Sending {path.name}…")
            peer.send("file_start", id=transfer_id, name=path.name, total=size)
            with path.open("rb") as source:
                while block := source.read(CHUNK):
                    peer.send("file_chunk", block, id=transfer_id)
            peer.send("file_end", id=transfer_id)
            self.status(role, f"Sent {path.name}")
        except Exception as exc:
            self.status(role, f"File transfer failed: {exc}")
            peer.close()

    def close(self):
        self.disconnect()
        self.stop_host()
        self.root.destroy()


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("LanLink currently supports Windows only")
    App().root.mainloop()
