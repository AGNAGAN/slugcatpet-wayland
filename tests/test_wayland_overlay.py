"""overlay 本地坐标与旧存档迁移的纯逻辑回归测试。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QFont, QImage, QRegion

from slugcatpet.platform.wayland.scene_layer import SceneLayer, scene_crop
from slugcatpet.rendering.display_list import FrameRecorder
from slugcatpet.ui.overlay import clamp_local, migrate_ui_coords


class _Host:
    def __init__(self, width, height):
        self._w = width
        self._h = height

    def width(self):
        return self._w

    def height(self):
        return self._h


class OverlayCoordTests(unittest.TestCase):
    def test_scene_crop_aligns_origin_and_stops_at_output_edges(self):
        bounds = QRect(0, 0, 1755, 1062)
        contents = QRect(253, 901, 86, 120)
        self.assertEqual(scene_crop(bounds, contents), QRect(120, 840, 360, 222))
        self.assertTrue(scene_crop(bounds, contents).contains(contents))

    def test_scene_crop_translates_without_scaling_twice(self):
        geometry = QRect(120, 840, 120, 120)
        image = QImage(210, 210, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(1.75)
        image.fill(0)
        store = Mock()
        store.paintDevice.return_value = image
        layer = SimpleNamespace(
            position=geometry.topLeft,
            geometry=lambda: geometry,
            size=geometry.size,
            width=geometry.width,
            height=geometry.height,
            devicePixelRatio=image.devicePixelRatio,
            _needs_full=True,
            _buffer_layout=None,
            _pending_damage=QRegion(),
            _store=store,
            _font=QFont(),
            _draw=lambda painter: painter.fillRect(QRect(132, 852, 8, 8), QColor("red")),
        )
        SceneLayer._flush(layer)
        self.assertEqual(image.pixelColor(21, 21), QColor("red"))
        self.assertEqual(image.pixelColor(34, 34), QColor("red"))
        self.assertEqual(image.pixelColor(35, 35).alpha(), 0)

    def test_recorded_damage_leaves_gap_between_distant_objects(self):
        painter = FrameRecorder()
        try:
            painter.fillRect(QRect(10, 20, 30, 40), QColor("red"))
            painter.finish_group()
            painter.fillRect(QRect(600, 20, 30, 40), QColor("red"))
        finally:
            painter.end()
        region = painter.device_region()
        self.assertTrue(region.contains(QPoint(10, 20)))
        self.assertTrue(region.contains(QPoint(600, 20)))
        self.assertFalse(region.contains(QPoint(300, 20)))

    def test_clamp_local_keeps_card_inside_overlay(self):
        host = _Host(1440, 900)
        self.assertEqual(clamp_local(host, QPoint(-20, -10), 300, 200), QPoint(0, 0))
        self.assertEqual(clamp_local(host, QPoint(9999, 9999), 300, 200), QPoint(1140, 700))

    def test_migrates_global_coords_on_lower_output(self):
        overlay = QRect(0, 900, 1707, 1067)  # HDMI-A-1 在 eDP 下方
        params = {
            "hud_x": 120,
            "hud_y": 1000,
            "tab_y": 1100,
            "rain_timer": {"dial_pos": [1400, 1500]},
        }
        self.assertTrue(migrate_ui_coords(params, overlay))
        self.assertEqual((params["hud_x"], params["hud_y"]), (120, 100))
        self.assertEqual(params["tab_y"], 200)
        self.assertEqual(params["rain_timer"]["dial_pos"], [1400, 600])
        self.assertEqual(params["ui_coord_space"], "overlay")

    def test_keeps_coords_already_local_for_nonzero_origin(self):
        overlay = QRect(0, 900, 1707, 1067)
        params = {
            "hud_x": 120,
            "hud_y": 100,  # 已在上次 Phase 1 保存为本地坐标
            "tab_y": 220,
            "rain_timer": {"dial_pos": [1400, 500]},
        }
        migrate_ui_coords(params, overlay)
        self.assertEqual((params["hud_x"], params["hud_y"]), (120, 100))
        self.assertEqual(params["tab_y"], 220)
        self.assertEqual(params["rain_timer"]["dial_pos"], [1400, 500])

    def test_migration_is_idempotent(self):
        overlay = QRect(0, 900, 1707, 1067)
        params = {"hud_x": 120, "hud_y": 1000, "tab_y": 1100}
        migrate_ui_coords(params, overlay)
        before = (params["hud_x"], params["hud_y"], params["tab_y"])
        self.assertFalse(migrate_ui_coords(params, overlay))
        self.assertEqual((params["hud_x"], params["hud_y"], params["tab_y"]), before)


if __name__ == "__main__":
    unittest.main()
