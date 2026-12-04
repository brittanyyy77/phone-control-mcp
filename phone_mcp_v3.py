#!/usr/bin/env python3
"""Phone Control MCP Server v3.0.0 — pymobiledevice3 NATIVE Python API.
Run: sudo python3.13 phone_mcp_v3.py
Bind in Aru: streamable-http at http://MAC_IP:8300/mcp

v3.0.0 — COMPLETE REWRITE:
- Uses pymobiledevice3 Python API directly, NO subprocess spawning
- Persistent RSD connection — connect once, reuse for all commands
- PasteboardService: write directly to iPhone clipboard (no Universal Clipboard)
- UniversalHIDService type: HID keyboard typing for ASCII (no clipboard)
- IndigoHIDService: direct tap/drag/button (no CLI overhead)
- ~10x faster than v2.x CLI-based approach
"""
import json, os, uuid, base64, time, asyncio, io
from http.server import HTTPServer, BaseHTTPRequestHandler

# pymobiledevice3 imports
from pymobiledevice3.remote.remote_service_discovery import RemoteServiceDiscoveryService
from pymobiledevice3.remote.core_device.hid_service import (
    IndigoHIDService, UniversalHIDServiceService, ASCII_TO_HID,
    KEY_LEFT_SHIFT, KEY_BACKSPACE, KEY_ENTER, KEY_ESC, KEY_TAB,
    KEY_LEFT, KEY_RIGHT, KEY_UP, KEY_DOWN,
    touch_session,
)
from pymobiledevice3.remote.core_device.screen_capture_service import ScreenCaptureService
from pymobiledevice3.remote.core_device.pasteboard_service import (
    PasteboardService, GENERAL_PASTEBOARD, text_item, snapshot_text,
)
from pymobiledevice3.remote.core_device.app_service import AppServiceService
from pymobiledevice3.remote.core_device.device_info import DeviceInfoService

RSD_ADDR = os.environ.get("RSD_ADDR", "fd64:ba1:d45c::1")
RSD_PORT = int(os.environ.get("RSD_PORT", "50045"))
PORT = int(os.environ.get("MCP_PORT", "8300"))

# Global event loop for running async from sync handlers
LOOP = asyncio.new_event_loop()

def run_async(coro):
    """Run an async coroutine from sync code."""
    return LOOP.run_until_complete(coro)

# Lazy-init RSD connection
_rsd = None
def get_rsd():
    global _rsd
    if _rsd is None:
        _rsd = RemoteServiceDiscoveryService((RSD_ADDR, RSD_PORT))
        run_async(_rsd.connect())
    return _rsd

TOOLS = [
    {"name":"phone_screenshot","description":"Screenshot iPhone. Returns base64 PNG.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_tap","description":"Tap at normalized (x,y). 0,0=top-left 1,1=bottom-right.","inputSchema":{"type":"object","properties":{"x":{"type":"number","minimum":0,"maximum":1},"y":{"type":"number","minimum":0,"maximum":1}},"required":["x","y"]}},
    {"name":"phone_double_tap","description":"Double-tap at (x,y).","inputSchema":{"type":"object","properties":{"x":{"type":"number","minimum":0,"maximum":1},"y":{"type":"number","minimum":0,"maximum":1}},"required":["x","y"]}},
    {"name":"phone_long_press","description":"Long-press at (x,y).","inputSchema":{"type":"object","properties":{"x":{"type":"number","minimum":0,"maximum":1},"y":{"type":"number","minimum":0,"maximum":1},"duration":{"type":"number","minimum":0.3,"maximum":5}},"required":["x","y"]}},
    {"name":"phone_drag","description":"Drag (x1,y1) to (x2,y2).","inputSchema":{"type":"object","properties":{"x1":{"type":"number"},"y1":{"type":"number"},"x2":{"type":"number"},"y2":{"type":"number"},"duration":{"type":"number"},"steps":{"type":"integer"}},"required":["x1","y1","x2","y2"]}},
    {"name":"phone_swipe","description":"Swipe up/down/left/right.","inputSchema":{"type":"object","properties":{"direction":{"type":"string","enum":["up","down","left","right"]}},"required":["direction"]}},
    {"name":"phone_back_swipe","description":"iOS back gesture.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_button","description":"Hardware button: home/lock/volume-up/volume-down.","inputSchema":{"type":"object","properties":{"button":{"type":"string","enum":["home","lock","volume-up","volume-down"]}},"required":["button"]}},
    {"name":"phone_go_home","description":"Go to home screen.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_wake","description":"Wake screen.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_lock_screen","description":"Lock screen.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_type","description":"Type ASCII text via HID virtual keyboard. Fast, no clipboard. For Chinese use phone_copy + phone_long_press.","inputSchema":{"type":"object","properties":{"text":{"type":"string","description":"ASCII text to type"}},"required":["text"]}},
    {"name":"phone_copy","description":"Write text directly to iPhone clipboard via RSD. No Universal Clipboard needed. Use with phone_long_press to paste.","inputSchema":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}},
    {"name":"phone_read_clipboard","description":"Read iPhone clipboard text via RSD.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_paste","description":"Copy text to iPhone clipboard + long_press to trigger paste menu. For Chinese/emoji. Faster than v2.","inputSchema":{"type":"object","properties":{"text":{"type":"string"},"x":{"type":"number"},"y":{"type":"number"}},"required":["text"]}},
    {"name":"phone_app_launch","description":"Launch app by bundle ID.","inputSchema":{"type":"object","properties":{"bundle_id":{"type":"string"}},"required":["bundle_id"]}},
    {"name":"phone_app_kill","description":"Kill app by bundle ID.","inputSchema":{"type":"object","properties":{"bundle_id":{"type":"string"}},"required":["bundle_id"]}},
    {"name":"phone_device_info","description":"Device info: battery, iOS version, etc.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_check","description":"Quick status: wake + screenshot + device info.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_notification_pull","description":"Pull notification center + screenshot.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_control_center","description":"Open Control Center + screenshot.","inputSchema":{"type":"object","properties":{}}},
    {"name":"phone_scroll","description":"Scroll at a point.","inputSchema":{"type":"object","properties":{"x":{"type":"number","minimum":0,"maximum":1},"y":{"type":"number","minimum":0,"maximum":1},"deltaY":{"type":"number"}},"required":["x","y","deltaY"]}},
    {"name":"douyin_like","description":"Double-tap to like Douyin video.","inputSchema":{"type":"object","properties":{}}},
    {"name":"douyin_next","description":"Swipe to next Douyin video.","inputSchema":{"type":"object","properties":{}}},
    {"name":"douyin_comment","description":"Comment on Douyin video.","inputSchema":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}},
    {"name":"douyin_share","description":"Tap share on Douyin.","inputSchema":{"type":"object","properties":{}}},
    {"name":"douyin_follow","description":"Tap follow on Douyin.","inputSchema":{"type":"object","properties":{}}},
    {"name":"douyin_profile","description":"Tap avatar on Douyin.","inputSchema":{"type":"object","properties":{}}},
]

# --- Core async operations using Python API ---

async def do_tap(x, y, hold=0.05):
    rsd = get_rsd()
    async with IndigoHIDService(rsd) as svc:
        await svc.tap(x, y, hold)
    return True

async def do_drag(x1, y1, x2, y2, steps=20, duration=0.3):
    rsd = get_rsd()
    async with IndigoHIDService(rsd) as svc:
        await svc.drag(x1, y1, x2, y2, steps, duration)
    return True

async def do_button(name):
    BUTTONS = {
        "home": (0x0C, 0x40, 0.05),
        "lock": (0x0C, 0x30, 0.05),
        "volume-up": (0x0C, 0xE9, 0.05),
        "volume-down": (0x0C, 0xEA, 0.05),
    }
    if name not in BUTTONS:
        return False
    page, code, hold = BUTTONS[name]
    rsd = get_rsd()
    async with IndigoHIDService(rsd) as svc:
        from pymobiledevice3.remote.core_device.hid_service import HID_BUTTON_STATE_DOWN, HID_BUTTON_STATE_UP
        await svc.send_button(page, code, HID_BUTTON_STATE_DOWN)
        await asyncio.sleep(hold)
        await svc.send_button(page, code, HID_BUTTON_STATE_UP)
    return True

async def do_screenshot():
    rsd = get_rsd()
    async with ScreenCaptureService(rsd) as svc:
        display_id = await svc.active_display_unique_id()
        response = await svc.capture_screenshot(display_unique_id=display_id)
        return base64.b64encode(response["image"]).decode()

async def do_copy(text):
    rsd = get_rsd()
    async with PasteboardService(rsd) as pb:
        await pb.set([text_item(text)], GENERAL_PASTEBOARD)
    return True

async def do_read_clipboard():
    rsd = get_rsd()
    async with PasteboardService(rsd) as pb:
        snapshot = await pb.get(GENERAL_PASTEBOARD)
    return snapshot_text(snapshot) or ""

async def do_type_ascii(text, char_delay=0.04, inter_delay=0.02):
    rsd = get_rsd()
    async with touch_session(rsd) as svc:
        kb_id = await svc.create_keyboard_service()
        for ch in text:
            mapping = ASCII_TO_HID.get(ch)
            if mapping is None:
                continue
            usage, needs_shift = mapping
            if needs_shift:
                await svc.send_keyboard(kb_id, (KEY_LEFT_SHIFT,))
                await asyncio.sleep(char_delay)
            usages = (KEY_LEFT_SHIFT, usage) if needs_shift else (usage,)
            await svc.send_keyboard(kb_id, usages)
            await asyncio.sleep(char_delay)
            await svc.send_keyboard(kb_id, ())
            await asyncio.sleep(inter_delay)
    return True

async def do_launch(bundle_id):
    rsd = get_rsd()
    async with AppServiceService(rsd) as svc:
        result = await svc.launch_application(bundle_id, [], True, False, {})
    return result

async def do_device_info():
    rsd = get_rsd()
    async with DeviceInfoService(rsd) as svc:
        return await svc.get_device_info()

async def do_kill(bundle_id):
    rsd = get_rsd()
    async with AppServiceService(rsd) as svc:
        processes = await svc.list_processes()
        for p in processes:
            if p.get("bundleIdentifier") == bundle_id:
                await svc.send_signal_to_process(p["processIdentifier"], 9)
                return True
    return False

# --- Sync wrappers ---

def ok(**kw): return [{"type":"text","text":json.dumps({"ok":True,**kw})}]
def err(e): return [{"type":"text","text":json.dumps({"ok":False,"error":str(e)})}]

def handle_tool(name, args):
    try:
        if name == "phone_screenshot":
            b = run_async(do_screenshot())
            if b:
                return [{"type":"text","text":json.dumps({"ok":True,"size":len(b)})},
                        {"type":"image","data":b,"mimeType":"image/png"}]
            return err("screenshot failed")

        elif name == "phone_tap":
            run_async(do_tap(args.get("x",.5), args.get("y",.5)))
            return ok(action="tap")

        elif name == "phone_double_tap":
            x, y = args.get("x",.5), args.get("y",.5)
            run_async(do_tap(x, y))
            time.sleep(0.08)
            run_async(do_tap(x, y))
            return ok(action="double_tap")

        elif name == "phone_long_press":
            x, y = args.get("x",.5), args.get("y",.5)
            d = args.get("duration", 1.0)
            run_async(do_tap(x, y, hold=d))
            return ok(action="long_press")

        elif name == "phone_drag":
            run_async(do_drag(
                args.get("x1",.5), args.get("y1",.5),
                args.get("x2",.5), args.get("y2",.5),
                args.get("steps", 20), args.get("duration", 0.3)
            ))
            return ok(action="drag")

        elif name == "phone_swipe":
            d = args.get("direction", "up")
            s = {"up":(.5,.75,.5,.25),"down":(.5,.25,.5,.75),
                 "left":(.75,.5,.25,.5),"right":(.25,.5,.75,.5)}
            coords = s.get(d, s["up"])
            run_async(do_drag(*coords))
            return ok(action="swipe", direction=d)

        elif name == "phone_back_swipe":
            run_async(do_drag(.02, .5, .5, .5))
            return ok(action="back")

        elif name == "phone_button":
            b = args.get("button", "home")
            run_async(do_button(b))
            return ok(action="button", button=b)

        elif name == "phone_go_home":
            run_async(do_button("home"))
            return ok(action="home")

        elif name == "phone_wake":
            run_async(do_button("lock"))
            time.sleep(0.3)
            return ok(action="wake")

        elif name == "phone_lock_screen":
            run_async(do_button("lock"))
            return ok(action="lock")

        elif name == "phone_type":
            t = args.get("text", "")
            if not t: return err("empty")
            run_async(do_type_ascii(t))
            return ok(action="type", text=t, length=len(t))

        elif name == "phone_copy":
            t = args.get("text", "")
            if not t: return err("empty")
            run_async(do_copy(t))
            return ok(action="copy", text=t)

        elif name == "phone_read_clipboard":
            text = run_async(do_read_clipboard())
            return ok(action="read_clipboard", text=text)

        elif name == "phone_paste":
            t = args.get("text", "")
            if not t: return err("empty")
            x, y = args.get("x", .4), args.get("y", .6)
            run_async(do_copy(t))
            run_async(do_tap(x, y))
            time.sleep(0.3)
            run_async(do_tap(x, y, hold=1.0))
            time.sleep(0.5)
            return ok(action="paste", text=t, note="Paste menu should appear. Tap paste button.")

        elif name == "phone_app_launch":
            bid = args.get("bundle_id", "")
            if not bid: return err("empty")
            result = run_async(do_launch(bid))
            return ok(action="launch", bundle_id=bid)

        elif name == "phone_app_kill":
            bid = args.get("bundle_id", "")
            if not bid: return err("empty")
            run_async(do_kill(bid))
            return ok(action="kill", bundle_id=bid)

        elif name == "phone_device_info":
            info = run_async(do_device_info())
            return [{"type":"text","text":json.dumps(info, default=str)[:3000]}]

        elif name == "phone_check":
            run_async(do_button("lock"))
            time.sleep(0.5)
            b = run_async(do_screenshot())
            info = run_async(do_device_info())
            res = [{"type":"text","text":json.dumps({"ok":True,"action":"check","device_info":str(info)[:2000]})}]
            if b: res.append({"type":"image","data":b,"mimeType":"image/png"})
            return res

        elif name == "phone_notification_pull":
            run_async(do_drag(.5, 0, .5, .6))
            time.sleep(1.0)
            b = run_async(do_screenshot())
            if b:
                return [{"type":"text","text":json.dumps({"ok":True,"action":"notifications"})},
                        {"type":"image","data":b,"mimeType":"image/png"}]
            return err("screenshot failed")

        elif name == "phone_control_center":
            run_async(do_drag(.95, 0, .95, .5))
            time.sleep(0.8)
            b = run_async(do_screenshot())
            if b:
                return [{"type":"text","text":json.dumps({"ok":True,"action":"control_center"})},
                        {"type":"image","data":b,"mimeType":"image/png"}]
            return err("screenshot failed")

        elif name == "phone_scroll":
            x, y = args.get("x",.5), args.get("y",.5)
            dy = args.get("deltaY", 300)
            y2 = max(0.05, min(0.95, y - (dy/2000.0)))
            run_async(do_drag(x, y, x, y2))
            return ok(action="scroll", deltaY=dy)

        elif name == "douyin_like":
            run_async(do_tap(.5, .45))
            time.sleep(0.08)
            run_async(do_tap(.5, .45))
            return ok(action="douyin_like")

        elif name == "douyin_next":
            run_async(do_drag(.5, .8, .5, .2))
            return ok(action="douyin_next")

        elif name == "douyin_comment":
            t = args.get("text", "")
            if not t: return err("empty")
            run_async(do_copy(t))
            run_async(do_tap(.92, .52))
            time.sleep(1.5)
            run_async(do_tap(.4, .95))
            time.sleep(0.8)
            run_async(do_tap(.4, .68, hold=1.0))
            time.sleep(0.6)
            run_async(do_tap(.4, .63))
            time.sleep(0.4)
            return ok(action="douyin_comment", text=t)

        elif name == "douyin_share":
            run_async(do_tap(.92, .62))
            return ok(action="douyin_share")

        elif name == "douyin_follow":
            run_async(do_tap(.92, .38))
            return ok(action="douyin_follow")

        elif name == "douyin_profile":
            run_async(do_tap(.92, .3))
            return ok(action="douyin_profile")

        return err(f"unknown: {name}")
    except Exception as e:
        global _rsd
        _rsd = None
        return err(str(e))

class MCPHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/mcp":
            self.send_response(404); self.end_headers(); return
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}
        method = body.get("method", "")
        params = body.get("params", {})
        req_id = body.get("id", str(uuid.uuid4()))
        if method == "initialize":
            resp = {"protocolVersion":"2024-11-05","capabilities":{"tools":{"listChanged":False}},
                    "serverInfo":{"name":"phone-control","version":"3.0.0"}}
        elif method == "tools/list":
            resp = {"tools": TOOLS}
        elif method == "tools/call":
            tn = params.get("name", "")
            ar = params.get("arguments", {})
            resp = {"content": handle_tool(tn, ar)}
        else:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"jsonrpc":"2.0","id":req_id,
                "error":{"code":-32601,"message":f"Unknown: {method}"}}).encode())
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"jsonrpc":"2.0","id":req_id,"result":resp}).encode())
    def log_message(self, f, *a):
        print(f"[phone-control] {a[0]}")

if __name__ == "__main__":
    print(f"Phone Control MCP v3.0.0 (Native Python API) on 0.0.0.0:{PORT}")
    print(f"RSD: {RSD_ADDR}:{RSD_PORT}")
    print(f"Tools ({len(TOOLS)}): {', '.join(t['name'] for t in TOOLS)}")
    print(f"Bind: http://YOUR_MAC_IP:{PORT}/mcp")
    print("---")
    print("NOTE: Run with sudo if tunnel requires it.")
    print("Connecting to device...")
    try:
        get_rsd()
        print("Connected!")
    except Exception as e:
        print(f"Warning: initial connection failed ({e}), will retry on first tool call.")
    print("---")
    s = HTTPServer(("0.0.0.0", PORT), MCPHandler)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        print("\nBye.")
        s.shutdown()
