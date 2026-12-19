"""Small bounded binary protocol shared by both ends of a LanLink session."""

import json
import socket
import struct
import threading

MAX_HEADER = 64 * 1024
MAX_PAYLOAD = 16 * 1024 * 1024


class ProtocolError(Exception):
    pass


def _read_exact(sock: socket.socket, length: int) -> bytes:
    parts = []
    while length:
        part = sock.recv(min(length, 1024 * 1024))
        if not part:
            raise ConnectionError("Connection closed")
        parts.append(part)
        length -= len(part)
    return b"".join(parts)


class Peer:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.send_lock = threading.Lock()
        self.closed = False

    def send(self, kind: str, payload: bytes = b"", **fields):
        if self.closed:
            raise ConnectionError("Connection closed")
        if len(payload) > MAX_PAYLOAD:
            raise ProtocolError("Payload too large")
        header = json.dumps({"type": kind, "size": len(payload), **fields},
                            separators=(",", ":")).encode("utf-8")
        if len(header) > MAX_HEADER:
            raise ProtocolError("Header too large")
        with self.send_lock:
            self.sock.sendall(struct.pack("!I", len(header)) + header + payload)

    def receive(self):
        raw_size = _read_exact(self.sock, 4)
        header_size = struct.unpack("!I", raw_size)[0]
        if not 0 < header_size <= MAX_HEADER:
            raise ProtocolError("Invalid header length")
        try:
            header = json.loads(_read_exact(self.sock, header_size))
        except (UnicodeError, ValueError) as exc:
            raise ProtocolError("Invalid header") from exc
        if not isinstance(header, dict) or not isinstance(header.get("type"), str):
            raise ProtocolError("Invalid message")
        size = header.get("size")
        if type(size) is not int or not 0 <= size <= MAX_PAYLOAD:
            raise ProtocolError("Invalid payload length")
        return header, _read_exact(self.sock, size)

    def close(self):
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
