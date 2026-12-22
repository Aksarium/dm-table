"""
Native desktop window for the Aksarium DND Master App.
Uses pywebview to wrap the web dashboard in a native OS window
instead of opening it in a browser.
"""
import sys
import threading
import time

import uvicorn

from config.settings import DASHBOARD_HOST, DASHBOARD_PORT


class NativeWindow:
    """
    Opens the dashboard in a native desktop window via pywebview.
    The FastAPI server runs in a background thread, and pywebview
    creates a native window pointing to localhost.
    """

    def __init__(self, app, title="Aksarium DM Table", width=1400, height=900):
        self.app = app
        self.title = title
        self.width = width
        self.height = height

    def _run_server(self):
        """Run uvicorn in a background thread."""
        config = uvicorn.Config(
            self.app,
            host=DASHBOARD_HOST,
            port=DASHBOARD_PORT,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        server.run()

    def run(self):
        """Start the server and open the native window."""
        server_thread = threading.Thread(target=self._run_server, daemon=True)
        server_thread.start()

        time.sleep(1)

        try:
            import webview
            print(f"[NativeWindow] pywebview {getattr(webview, '__version__', '?')} loaded")
            print("[NativeWindow] Creating window...")

            webview.create_window(
                self.title,
                f"http://localhost:{DASHBOARD_PORT}",
                width=self.width,
                height=self.height,
                min_size=(800, 600),
                text_select=False,
            )
            print("[NativeWindow] Starting event loop...")
            webview.start(debug=False)

            print("[NativeWindow] Window closed, shutting down...")
            sys.exit(0)
        except ImportError as e:
            print(f"[NativeWindow] pywebview not installed: {e}")
            print("[NativeWindow] Falling back to browser...")
            import webbrowser
            webbrowser.open(f"http://localhost:{DASHBOARD_PORT}")
        except Exception as e:
            print(f"[NativeWindow] Window failed to open: {e}")
            print(f"[NativeWindow] Exception type: {type(e).__name__}")
            print("[NativeWindow] Falling back to browser...")
            import webbrowser
            webbrowser.open(f"http://localhost:{DASHBOARD_PORT}")