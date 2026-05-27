# brain/os_context.py
import platform

OS = platform.system()  # "Darwin", "Windows", "Linux"

def is_mac()     -> bool: return OS == "Darwin"
def is_windows() -> bool: return OS == "Windows"
def is_linux()   -> bool: return OS == "Linux"