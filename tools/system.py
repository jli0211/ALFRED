# tools/system.py
import subprocess
import shutil
from brain.registry import register, register_category

register_category("system", 'Computer settings and status: volume, mute, brightness, lock screen, save a screenshot file, battery, wifi, disk space, running processes, do not disturb.')
from brain import os_context

# ── Volume ────────────────────────────────────────────────────────────────────

def _volume(level: str) -> str:
    try:
        if os_context.is_mac():
            if level == "mute":
                subprocess.run(["osascript", "-e", "set volume output muted true"])
                return "Muted."
            elif level == "unmute":
                subprocess.run(["osascript", "-e", "set volume output muted false"])
                return "Unmuted."
            else:
                val = int(level)
                if not 0 <= val <= 100:
                    return "Volume must be between 0 and 100."
                # macOS volume is 0-7
                mac_vol = round(val / 100 * 7)
                subprocess.run(["osascript", "-e", f"set volume output volume {val}"])
                return f"Volume set to {val}%."

        elif os_context.is_windows():
            if level == "mute":
                subprocess.run(["nircmd.exe", "mutesysvolume", "1"])
                return "Muted."
            elif level == "unmute":
                subprocess.run(["nircmd.exe", "mutesysvolume", "0"])
                return "Unmuted."
            else:
                val = int(level)
                subprocess.run(["nircmd.exe", "setsysvolume", str(int(val / 100 * 65535))])
                return f"Volume set to {val}%."

        elif os_context.is_linux():
            if level == "mute":
                subprocess.run(["amixer", "-q", "set", "Master", "mute"])
                return "Muted."
            elif level == "unmute":
                subprocess.run(["amixer", "-q", "set", "Master", "unmute"])
                return "Unmuted."
            else:
                subprocess.run(["amixer", "-q", "set", "Master", f"{level}%"])
                return f"Volume set to {level}%."

    except Exception as e:
        return f"Volume failed: {e}"

# ── Brightness ────────────────────────────────────────────────────────────────

def _brightness(level: str) -> str:
    try:
        val = float(level)
        if val <= 1.0:
            val = val * 100
        val = int(val)  # ← missing this line
        if not 0 <= val <= 100:
            return "Brightness must be between 0 and 100."

        if os_context.is_mac():
            try:
                import ctypes
                framework = ctypes.cdll.LoadLibrary(
                    "/System/Library/PrivateFrameworks/CoreBrightness.framework/CoreBrightness"
                )
                # try different symbol names across macOS versions
                for symbol in ["CBDisplaySetBrightness", "DisplayServicesSetBrightness", "CoreDisplay_Display_SetUserBrightness"]:
                    try:
                        fn = getattr(framework, symbol)
                        fn(0, ctypes.c_float(val / 100))
                        return f"Brightness set to {val}%."
                    except AttributeError:
                        continue
                return "Brightness not supported on this Mac model."
            except Exception as e:
                return f"Brightness failed: {e}"

        elif os_context.is_windows():
            script = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{val})"
            subprocess.run(["powershell", "-Command", script])
            return f"Brightness set to {val}%."

        elif os_context.is_linux():
            path = "/sys/class/backlight/rpi_backlight/brightness"
            max_brightness = 255
            val_mapped = int(val / 100 * max_brightness)
            with open(path, "w") as f:
                f.write(str(val_mapped))
            return f"Brightness set to {val}%."

    except Exception as e:
        return f"Brightness failed: {e}"

# ── Lock screen ───────────────────────────────────────────────────────────────

def _lock() -> str:
    try:
        if os_context.is_mac():
            subprocess.run(["osascript", "-e", 'tell application "System Events" to keystroke "q" using {control down, command down}'])
        elif os_context.is_windows():
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])
        elif os_context.is_linux():
            subprocess.run(["loginctl", "lock-session"])
        return "Screen locked."
    except Exception as e:
        return f"Lock failed: {e}"

# ── Screenshot ────────────────────────────────────────────────────────────────

def _screenshot(path: str = "~/Desktop/screenshot.png") -> str:
    try:
        from pathlib import Path
        save_path = str(Path(path).expanduser())

        if os_context.is_mac():
            subprocess.run(["screencapture", "-x", save_path])
        elif os_context.is_windows():
            script = f"""
                        Add-Type -AssemblyName System.Windows.Forms
                        [System.Windows.Forms.Screen]::PrimaryScreen | Out-Null
                        $bitmap = New-Object System.Drawing.Bitmap([System.Windows.Forms.Screen]::PrimaryScreen.Bounds.Width, [System.Windows.Forms.Screen]::PrimaryScreen.Bounds.Height)
                        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
                        $graphics.CopyFromScreen(0, 0, 0, 0, $bitmap.Size)
                        $bitmap.Save('{save_path}')
                    """
            subprocess.run(["powershell", "-Command", script])
        elif os_context.is_linux():
            subprocess.run(["scrot", save_path])

        return f"Screenshot saved to {path}."
    except Exception as e:
        return f"Screenshot failed: {e}"

# ── Battery ───────────────────────────────────────────────────────────────────

def _battery() -> str:
    try:
        if os_context.is_mac():
            result = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True)
            return result.stdout.strip()

        elif os_context.is_windows():
            import psutil
            b = psutil.sensors_battery()
            status = "charging" if b.power_plugged else "discharging"
            return f"Battery: {b.percent:.0f}% ({status})"

        elif os_context.is_linux():
            import psutil
            b = psutil.sensors_battery()
            status = "charging" if b.power_plugged else "discharging"
            return f"Battery: {b.percent:.0f}% ({status})"

    except Exception as e:
        return f"Battery failed: {e}"

# ── Wifi ──────────────────────────────────────────────────────────────────────

def _wifi() -> str:
    try:
        if os_context.is_mac():
            result = subprocess.run(
                ["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-I"],
                capture_output=True, text=True
            )
            for line in result.stdout.splitlines():
                if "SSID" in line and "BSSID" not in line:
                    return f"WiFi: {line.split(':')[1].strip()}"
            return "Not connected to WiFi."

        elif os_context.is_windows():
            result = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True)
            for line in result.stdout.splitlines():
                if "SSID" in line and "BSSID" not in line:
                    return f"WiFi: {line.split(':')[1].strip()}"
            return "Not connected to WiFi."

        elif os_context.is_linux():
            result = subprocess.run(["iwgetid", "-r"], capture_output=True, text=True)
            ssid = result.stdout.strip()
            return f"WiFi: {ssid}" if ssid else "Not connected to WiFi."

    except Exception as e:
        return f"WiFi failed: {e}"

# ── Disk space ────────────────────────────────────────────────────────────────

def _disk() -> str:
    try:
        total, used, free = shutil.disk_usage("/")
        gb = 1024 ** 3
        return (
            f"Disk: {used/gb:.1f}GB used / {total/gb:.1f}GB total "
            f"({free/gb:.1f}GB free)"
        )
    except Exception as e:
        return f"Disk failed: {e}"

# ── Running processes ─────────────────────────────────────────────────────────

def _processes() -> str:
    try:
        import psutil
        procs = sorted(psutil.process_iter(["name", "cpu_percent", "memory_percent"]),
                       key=lambda p: p.info["memory_percent"] or 0, reverse=True)
        lines = []
        for p in procs[:10]:
            name = p.info["name"] or "?"
            cpu  = p.info["cpu_percent"] or 0
            mem  = p.info["memory_percent"] or 0
            lines.append(f"{name:<30} CPU: {cpu:>5.1f}%  MEM: {mem:>4.1f}%")
        return "\n".join(lines)
    except Exception as e:
        return f"Processes failed: {e}"

# ── Do not disturb ────────────────────────────────────────────────────────────

def _dnd(state: str) -> str:
    try:
        on = state.lower() in ("on", "true", "enable", "1")

        if os_context.is_mac():
            val = "true" if on else "false"
            script = f"""
tell application "System Events"
    tell process "Control Center"
        set doNotDisturb to {val}
    end tell
end tell
"""
            subprocess.run(["osascript", "-e", script])
            return f"Do Not Disturb {'enabled' if on else 'disabled'}."

        elif os_context.is_windows():
            # Windows Focus Assist via registry
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store\DefaultAccount\Current\default$windows.data.notifications.quiethourssettings\windows.data.notifications.quiethourssettings",
                                 0, winreg.KEY_SET_VALUE)
            winreg.SetValueEx(key, "Data", 0, winreg.REG_BINARY, b'\x02' if on else b'\x00')
            return f"Focus Assist {'enabled' if on else 'disabled'}."

        elif os_context.is_linux():
            # Works with GNOME
            val = "true" if on else "false"
            subprocess.run(["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", str(not on).lower()])
            return f"Do Not Disturb {'enabled' if on else 'disabled'}."

    except Exception as e:
        return f"DND failed: {e}"

# ── Register ──────────────────────────────────────────────────────────────────

register(
    "volume",
    'Set system volume. Needs: level (str) — a number 0-100, "mute", or "unmute". Example: "set volume to 50" → {"action": "volume", "level": "50"}, "mute" → {"action": "volume", "level": "mute"}',
    _volume
)
register(
    "brightness",
    'Set screen brightness. Needs: level (str) — a number 0-100. Example: "set brightness to 80" → {"action": "brightness", "level": "80"}',
    _brightness
)
register(
    "lock",
    'Lock the screen. No extra fields. Example: "lock my screen" → {"action": "lock"}',
    _lock
)
register(
    "screenshot",
    'Take a screenshot. Optional: path (str). Example: "take a screenshot" → {"action": "screenshot"}, "screenshot to ~/Desktop/pic.png" → {"action": "screenshot", "path": "~/Desktop/pic.png"}',
    _screenshot
)
register(
    "battery",
    'Get battery status. No extra fields. Example: "how is my battery" → {"action": "battery"}',
    _battery
)
register(
    "wifi",
    'Get current WiFi network info. No extra fields. Example: "what wifi am i on" → {"action": "wifi"}',
    _wifi
)
register(
    "disk",
    'Get disk space usage. No extra fields. Example: "how much disk space do i have" → {"action": "disk"}',
    _disk
)
register(
    "processes",
    'List top running processes by memory usage. No extra fields. Example: "what is running" → {"action": "processes"}',
    _processes
)
register(
    "dnd",
    'Toggle Do Not Disturb. Needs: state (str) — "on" or "off". Example: "turn on do not disturb" → {"action": "dnd", "state": "on"}',
    _dnd
)