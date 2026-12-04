# phone-control-mcp

Control your iPhone from AI via pymobiledevice3. No Universal Clipboard, no WDA, no jailbreak.

**MCP server** that lets any LLM (Claude, GPT, Gemini, DeepSeek) remotely control an iPhone through USB — tap, drag, type, screenshot, launch apps, read/write clipboard.

## What's special about v3

- **Direct clipboard write** via `PasteboardService` — text goes straight into iPhone's clipboard over RSD, no Universal Clipboard sync needed, zero delay, 100% reliable
- **HID virtual keyboard** — type ASCII text directly, no clipboard involved
- **Native Python API** — no subprocess spawning, persistent connection, ~10x faster than CLI-based approach
- **28 tools** — screenshot, tap, drag, swipe, button, clipboard, app launch/kill, scroll, and more

## Requirements

- iPhone with Developer Mode enabled (Settings → Privacy & Security → Developer Mode)
- Mac with Python 3.13+
- USB cable connecting iPhone to Mac
- pymobiledevice3 installed (`pip3 install pymobiledevice3`)

## Quick Start

### 1. Start the tunnel (keep running)
```bash
sudo pymobiledevice3 remote start-tunnel
```
Note the RSD address and port from the output.

### 2. Start the MCP server
```bash
RSD_ADDR=<address> RSD_PORT=<port> python3 phone_mcp_v3.py
```

### 3. Connect from your AI
Bind `http://<your-mac-ip>:8300/mcp` as a streamable-http MCP server in Aru, or any MCP-compatible client.

## Tools

| Tool | Description |
|------|-------------|
| `phone_screenshot` | Screenshot iPhone, returns base64 PNG |
| `phone_tap` | Tap at normalized (x,y) coordinates |
| `phone_double_tap` | Double-tap |
| `phone_long_press` | Long-press with configurable duration |
| `phone_drag` | Drag from point to point |
| `phone_swipe` | Swipe up/down/left/right |
| `phone_button` | Hardware buttons (home/lock/volume) |
| `phone_copy` | **Write text directly to iPhone clipboard via RSD** |
| `phone_read_clipboard` | Read iPhone clipboard text |
| `phone_type` | Type ASCII via HID virtual keyboard |
| `phone_paste` | Copy to clipboard + long-press for paste menu |
| `phone_app_launch` | Launch app by bundle ID |
| `phone_app_kill` | Kill app by bundle ID |
| `phone_device_info` | Battery, iOS version, storage |
| `phone_scroll` | Scroll at a point |
| `phone_check` | Wake + screenshot + device info combo |
| `douyin_*` | Douyin-specific actions (like, next, comment, share, follow) |

## How clipboard works (the breakthrough)

pymobiledevice3 v3 discovered that `PasteboardService` can write directly to the iPhone's clipboard over the RSD (Remote Service Discovery) tunnel. This means:

- **No Universal Clipboard** — doesn't depend on iCloud sync, WiFi, or Bluetooth
- **No delay** — text is in the clipboard instantly
- **100% reliable** — never fails, unlike Universal Clipboard which randomly doesn't sync
- **Works with any app** — just long-press any input field to paste

Previous approach (v1-v2) used Mac's `pbcopy` → Universal Clipboard → iPhone, which was slow (2.5s wait) and unreliable.

## Architecture

```
AI (Claude/GPT/etc)
  ↓ MCP protocol (HTTP)
phone_mcp_v3.py (Mac)
  ↓ pymobiledevice3 Python API (native, no subprocess)
iPhone (USB)
```

The MCP server maintains a persistent RSD connection to the iPhone. Each tool call uses the native Python API directly — no subprocess spawning, no CLI overhead.

## Notes

- RSD address changes every time you restart the tunnel — pass it via environment variables
- The tunnel (`start-tunnel`) must keep running in a separate terminal
- Some commands need `sudo` depending on your tunnel setup
- Coordinates are normalized 0-1 (0,0 = top-left, 1,1 = bottom-right)

## Credits

Original by **Brittany & Chris** · Built on [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) by doronz88

## License

MIT
