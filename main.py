"""
Aksarium DND Master App — Main Entry Point
Starts the dashboard always. Hardware modules (CNC, Vision, Projector)
start only if available and connected. App runs with zero hardware for session prep.
"""
import os
import sys
import time
import signal

from config.settings import CALIBRATION_FILE
from core.state_bus import StateBus
from core.coordinates import CoordinateTransformer
from dashboard.master_dashboard import DashboardServer


def safe_import(module_path, class_name):
    """Try to import a class, return None if it fails."""
    try:
        mod = __import__(module_path, fromlist=[class_name])
        return getattr(mod, class_name)
    except Exception:
        return None


def main():
    print("=" * 50)
    print("  AKSARIUM DND MASTER APP")
    print("  Cyber-Physical Table Control System")
    print("=" * 50)

    state_bus = StateBus()
    state_bus.device_status = {
        "cnc": {"connected": False, "name": "CNC / Arduino GRBL"},
        "camera": {"connected": False, "name": "Webcam (ArUco Vision)"},
        "projector": {"connected": False, "name": "Projector Display"},
        "dashboard": {"connected": True, "name": "DM Dashboard"},
    }

    transformer = CoordinateTransformer()

    if transformer.load(CALIBRATION_FILE):
        print("[Main] Loaded calibration from disk")
    else:
        print("[Main] No calibration found — will need calibration before tracking works")
        print("[Main] App will still start for session prep (characters, terrain, etc.)")

    # ---- CNC ----
    cnc_driver = None
    CNCDriver = safe_import("cnc.cnc_driver", "CNCDriver")
    if CNCDriver is not None:
        cnc_driver = CNCDriver(state_bus)
        if "--sim-cnc" in sys.argv:
            cnc_driver.connect_simulator()
            cnc_driver.start()
            state_bus.device_status["cnc"]["connected"] = True
            print("[Main] CNC: SIMULATED (--sim-cnc: no Arduino, tokens move on the map only)")
        elif "--no-cnc" not in sys.argv:
            if cnc_driver.connect():
                cnc_driver.start()
                state_bus.device_status["cnc"]["connected"] = True
                print("[Main] CNC: CONNECTED")
            else:
                print("[Main] CNC: NOT CONNECTED (no Arduino found — app continues)")
        else:
            print("[Main] CNC: SKIPPED (--no-cnc flag)")
    else:
        print("[Main] CNC: module not available (pyserial not installed)")

    # ---- VISION ----
    vision = None
    VisionTracker = safe_import("vision.vision_tracker", "VisionTracker")
    if VisionTracker is not None and np_cv2_available():
        vision = VisionTracker(state_bus, transformer)
        if "--no-vision" not in sys.argv:
            if vision.connect():
                vision.start()
                state_bus.device_status["camera"]["connected"] = True
                print("[Main] Camera: CONNECTED")
            else:
                print("[Main] Camera: NOT CONNECTED (no webcam found — app continues)")
        else:
            print("[Main] Camera: SKIPPED (--no-vision flag)")
    else:
        print("[Main] Camera: module not available (opencv not installed)")

    # ---- PROJECTOR ----
    renderer = None
    ProjectorRenderer = safe_import("renderer.renderer", "ProjectorRenderer")
    if ProjectorRenderer is not None and pygame_available():
        renderer = ProjectorRenderer(state_bus, transformer)
        if "--no-renderer" not in sys.argv:
            try:
                renderer.start()
                state_bus.device_status["projector"]["connected"] = True
                print("[Main] Projector: CONNECTED")
            except Exception as e:
                print(f"[Main] Projector: NOT CONNECTED ({e})")
        else:
            print("[Main] Projector: SKIPPED (--no-renderer flag)")
    else:
        print("[Main] Projector: module not available (pygame not installed)")

    # ---- DASHBOARD (always starts) ----
    dashboard = DashboardServer(state_bus, transformer, cnc_driver)
    dashboard.vision = vision
    print("[Main] Dashboard: CONNECTED (http://localhost:8000)")

    use_native = "--browser" not in sys.argv

    if use_native:
        try:
            import webview
            has_webview = True
        except ImportError:
            has_webview = False

        if has_webview:
            from window import NativeWindow
            print("[Main] Opening native desktop window...")
            nw = NativeWindow(dashboard.app, title="Aksarium DM Table", width=1400, height=900)
            nw.run()
            # When the window closes, nw.run() calls sys.exit, so we never get here
        else:
            print("[Main] pywebview not installed, opening in browser...")
            dashboard.start()
            import webbrowser
            webbrowser.open("http://localhost:8000")
    else:
        dashboard.start()
        import webbrowser
        webbrowser.open("http://localhost:8000")

    # ---- Calibrate mode ----
    if "--calibrate" in sys.argv and vision is not None:
        CalibrationWizard = safe_import("calibration.calibration_tool", "CalibrationWizard")
        if CalibrationWizard:
            print("[Main] Entering calibration mode...")
            time.sleep(2)
            wizard = CalibrationWizard(state_bus, transformer)
            wizard.run_interactive()

    print()
    print("[Main] ============================================")
    print("[Main]  APP IS RUNNING")
    print("[Main]  Dashboard: http://localhost:8000")
    print("[Main]  Press Ctrl+C to exit.")
    print("[Main] ============================================")

    def shutdown(sig, frame):
        print("\n[Main] Shutting down...")
        state_bus.running = False
        if vision: vision.stop()
        if cnc_driver:
            cnc_driver.stop()
            cnc_driver.disconnect()
        if renderer:
            try: renderer.stop()
            except: pass
        dashboard.stop()
        print("[Main] Goodbye!")
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)

    try:
        while state_bus.running:
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown(None, None)


def np_cv2_available():
    try:
        import cv2, numpy
        return True
    except ImportError:
        return False


def pygame_available():
    try:
        import pygame
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    main()