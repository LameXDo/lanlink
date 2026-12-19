"""Windows input injection for the remote desktop."""

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()

MOUSE_FLAGS = {
    (1, True): 0x0002, (1, False): 0x0004,
    (2, True): 0x0020, (2, False): 0x0040,
    (3, True): 0x0008, (3, False): 0x0010,
}
KEYUP = 0x0002
EXTENDED = 0x0001
EXTENDED_KEYS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
                 0x2D, 0x2E, 0x6F, 0x90, 0x91, 0xA3, 0xA5}


def virtual_bounds():
    return {"left": user32.GetSystemMetrics(76), "top": user32.GetSystemMetrics(77),
            "width": user32.GetSystemMetrics(78), "height": user32.GetSystemMetrics(79)}


class InputController:
    def __init__(self):
        self.keys_down = set()
        self.buttons_down = set()

    def handle(self, msg, bounds):
        kind = msg.get("event")
        if kind == "move":
            x, y = msg.get("x"), msg.get("y")
            if type(x) is int and type(y) is int and 0 <= x < bounds["width"] and 0 <= y < bounds["height"]:
                user32.SetCursorPos(bounds["left"] + x, bounds["top"] + y)
        elif kind == "button":
            button, down = msg.get("button"), msg.get("down")
            if type(button) is int and type(down) is bool and (button, down) in MOUSE_FLAGS:
                user32.mouse_event(MOUSE_FLAGS[(button, down)], 0, 0, 0, 0)
                (self.buttons_down.add if down else self.buttons_down.discard)(button)
        elif kind == "wheel":
            delta = msg.get("delta")
            if type(delta) is int and -1200 <= delta <= 1200:
                user32.mouse_event(0x0800, 0, 0, delta & 0xFFFFFFFF, 0)
        elif kind == "key":
            vk, down = msg.get("vk"), msg.get("down")
            if type(vk) is int and 1 <= vk <= 255 and type(down) is bool:
                flags = (0 if down else KEYUP) | (EXTENDED if vk in EXTENDED_KEYS else 0)
                scan = user32.MapVirtualKeyW(vk, 0)
                user32.keybd_event(vk, scan, flags, 0)
                (self.keys_down.add if down else self.keys_down.discard)(vk)

    def release_all(self):
        for vk in list(self.keys_down):
            scan = user32.MapVirtualKeyW(vk, 0)
            user32.keybd_event(vk, scan, KEYUP | (EXTENDED if vk in EXTENDED_KEYS else 0), 0)
        for button in list(self.buttons_down):
            user32.mouse_event(MOUSE_FLAGS[(button, False)], 0, 0, 0, 0)
        self.keys_down.clear()
        self.buttons_down.clear()
