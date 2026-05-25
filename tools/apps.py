# tools/apps.py
import subprocess

class AppTools:
    def open_app(self, app_name: str) -> bool:
        try:
            result = subprocess.run(
                ["open", "-a", app_name],
                capture_output=True,
                text=True
            )
            if result.returncode != 0:
                print(f"Could not open '{app_name}': {result.stderr.strip()}")
                return False
            return True
        except Exception as e:
            print(f"Error opening app: {e}")
            return False

    def close_app(self, app_name: str) -> bool:
        try:
            result = subprocess.run(
                ["osascript", "-e", f'quit app "{app_name}"'],
                capture_output=True,
                text=True
            )
            if result.returncode != 0:
                print(f"Could not close '{app_name}': {result.stderr.strip()}")
                return False
            return True
        except Exception as e:
            print(f"Error closing app: {e}")
            return False