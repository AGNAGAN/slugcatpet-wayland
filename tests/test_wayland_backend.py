"""Wayland 后端与 KWin 脚本生成的纯逻辑测试（不依赖合成器/DBus）。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from PySide6.QtCore import QRect

from slugcatpet import tuning
from slugcatpet.platform.backend import DesktopBackend
from slugcatpet.platform.wayland import kwin_bridge, kwin_install
from slugcatpet.platform.wayland.kwin_bridge import WaylandKWinBackend
from slugcatpet.window import PetWindow, compute_geometry


class _CursorBackend(DesktopBackend):
    def __init__(self, pos=None, origin=(0, 0)):
        self._pos = pos
        self._origin = origin

    def cursor_global(self):
        return self._pos

    def overlay_origin(self):
        return self._origin


class _FakeWindow:
    to_logical = PetWindow.to_logical
    cursor_logical = PetWindow.cursor_logical

    def __init__(self, backend, last=None):
        self._wayland = True
        self._backend = backend
        self._last_local_pointer = last
        self._scale = 2.0
        self._WL = 720.0
        self._HL = 450.0


class ScriptRenderTests(unittest.TestCase):
    def test_runtime_and_persistent_scripts_have_distinct_ids(self):
        self.assertEqual(kwin_install.PLUGIN_ID, kwin_bridge.PERSISTENT_PLUGIN_NAME)
        self.assertNotEqual(kwin_bridge.PLUGIN_NAME, kwin_bridge.PERSISTENT_PLUGIN_NAME)
        self.assertNotEqual(kwin_bridge.HOTKEY_PLUGIN_NAME, kwin_bridge.PLUGIN_NAME)
        self.assertNotEqual(kwin_bridge.HOTKEY_PLUGIN_NAME, kwin_bridge.PERSISTENT_PLUGIN_NAME)

    def test_placeholders_are_replaced(self):
        backend = SimpleNamespace(
            _target_screen="eDP-1",
            _rect=QRect(0, 0, 1440, 932),
        )
        text = WaylandKWinBackend._render_script(backend)
        for token in (
            "@APP_ID@",
            "@CAPTURE_CAPTION@",
            "@TARGET_SCREEN@",
            "@OVERLAY_W@",
            "@SHELTER_UPDATE_MS@",
            "@DBUS_SERVICE@",
        ):
            self.assertNotIn(token, text)
        self.assertIn('var TARGET_SCREEN = "eDP-1";', text)
        self.assertIn('var CAPTURE_CAPTION = "SlugcatPet Cursor Capture";', text)
        self.assertIn("var OVERLAY_W = 1440;", text)
        self.assertIn("var OVERLAY_H = 932;", text)
        self.assertIn(f"var SHELTER_UPDATE_MS = {tuning.RAIN_SHELTER_POLL_MS};", text)
        self.assertIn('var SERVICE = "org.slugcatpet.Bridge";', text)
        self.assertIn("function applyCapture(w)", text)
        self.assertIn("var HOTKEYS = [];", text)

    def test_hotkey_script_is_rendered_separately(self):
        backend = SimpleNamespace(
            _hotkey_specs=[
                {
                    "id": 3,
                    "action": "slugcatpet_1234abcd_3",
                    "text": "SlugcatPet: HUD (Ctrl+Alt+J)",
                    "key": "Ctrl+Alt+J",
                    "code": 201326666,
                }
            ]
        )
        text = WaylandKWinBackend._render_hotkey_script(backend)
        for token in ("@HOTKEYS_JSON@", "@DBUS_SERVICE@", "@DBUS_PATH@", "@DBUS_INTERFACE@"):
            self.assertNotIn(token, text)
        self.assertIn('"action": "slugcatpet_1234abcd_3"', text)
        self.assertIn("registerShortcut", text)
        self.assertIn('var SERVICE = "org.slugcatpet.Bridge";', text)


class CursorTests(unittest.TestCase):
    def test_global_cursor_is_converted_to_overlay_then_logical(self):
        backend = _CursorBackend((500, 400), (100, 100))
        win = _FakeWindow(backend)
        self.assertEqual(win.cursor_logical(), (200.0, 150.0))

    def test_cursor_outside_overlay_is_unavailable(self):
        backend = _CursorBackend((50, 50), (100, 100))
        win = _FakeWindow(backend)
        self.assertIsNone(win.cursor_logical())

    def test_last_local_pointer_is_used_without_bridge(self):
        win = _FakeWindow(_CursorBackend(None), last=(123.0, 44.0))
        self.assertEqual(win.cursor_logical(), (123.0, 44.0))


class WorkspaceGeometryTests(unittest.TestCase):
    def test_stale_frame_does_not_replace_requested_geometry(self):
        requested = QRect(0, 35, 1755, 1062)
        reports = []
        backend = SimpleNamespace(
            _rect=requested,
            overlay_geometry_changed=SimpleNamespace(emit=lambda *rect: reports.append(rect)),
        )
        WaylandKWinBackend._on_overlay_geometry(backend, 0, 35, 1755, 1097)
        self.assertEqual(backend._rect, requested)
        self.assertEqual(backend._origin, (0, 35))
        self.assertEqual(reports, [(0, 35, 1755, 1097)])

    def test_top_panel_keeps_overlay_and_floor_inside_fractional_scale_output(self):
        screen = QRect(0, 0, 1755, 1097)
        area = QRect(0, 35, 1755, 1062)
        geom = compute_geometry(area, screen, 2, wayland=True)
        self.assertEqual(area.y() + geom["win_h"], screen.y() + screen.height())
        self.assertEqual(area.y() + geom["HL"] * 2, screen.y() + screen.height())

    def test_bottom_panel_keeps_floor_at_work_area_on_offset_output(self):
        screen = QRect(-1755, 900, 1755, 1097)
        area = QRect(-1755, 900, 1755, 1057)
        geom = compute_geometry(area, screen, 2, wayland=True)
        self.assertEqual(geom["win_h"], screen.height())
        self.assertEqual(geom["HL"] * 2, area.height())
        self.assertEqual(geom["ground_inset"], 40)


class PowerSaveTests(unittest.TestCase):
    def test_wayland_auto_limit_respects_power_save(self):
        window = SimpleNamespace(
            _wayland=True,
            cfg_power_save=True,
            _WAYLAND_POWER_SAVE_FPS=PetWindow._WAYLAND_POWER_SAVE_FPS,
        )
        self.assertEqual(PetWindow._auto_rate_limit(window, 165), 30)
        self.assertEqual(PetWindow._auto_rate_limit(window, 25), 25)
        window.cfg_power_save = False
        self.assertEqual(PetWindow._auto_rate_limit(window, 165), 165)


if __name__ == "__main__":
    unittest.main()
