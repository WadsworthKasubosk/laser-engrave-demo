"""
激光控制层 — 基于 galvoplotter 直连 EZCAD2 LMC 控制卡。
绕开金橙子 GUI 软件，通过 USB 协议直接发命令。

连接模式:
  LASER_CONFIG = "mock"  → 本地模拟，打印所有数据包
  LASER_CONFIG = "usb"   → 真实 USB 控制卡（需车间环境）
  LASER_CONFIG = "default" → 读 settings.json 决定

依赖: pip install galvoplotter
"""
from __future__ import annotations

import json
import time
import logging
from pathlib import Path
from typing import Optional

from galvo import GalvoController
from config import (
    GALVO_CENTER, GALVOS_PER_MM,
    MATERIAL_PARAMS, PRODUCT_MATERIAL_MAP,
    LASER_CONFIG,
)

logger = logging.getLogger(__name__)


def _detect_material(product_name: str) -> dict:
    """根据产品名匹配材质参数。"""
    name_lower = product_name.lower()
    for keyword, material in PRODUCT_MATERIAL_MAP.items():
        if keyword.lower() in name_lower:
            return MATERIAL_PARAMS.get(material, MATERIAL_PARAMS["默认"])
    return MATERIAL_PARAMS["默认"]


def _mm_to_galvo(mm: float) -> int:
    """毫米 → galvo 坐标单位。"""
    return int(mm * GALVOS_PER_MM)


class LaserController:
    """
    封装 galvoplotter，提供面向雕刻任务的 API。
    mock 模式下所有命令打印到 stdout，不连接硬件。
    """

    def __init__(self, mock: bool = True, settings_file: str | None = None):
        self.mock = mock
        self.settings_file = settings_file
        self._controller: Optional[GalvoController] = None

    # ── 生命周期 ──────────────────────────────────────────
    def connect(self) -> None:
        kwargs = dict(
            x=GALVO_CENTER,
            y=GALVO_CENTER,
            mock=self.mock,
        )
        if self.settings_file:
            kwargs["settings_file"] = self.settings_file

        self._controller = GalvoController(**kwargs)

        if self.mock:
            logger.info("🔌 Mock 连接成功（本地模拟模式）")
        else:
            logger.info("🔌 USB 连接成功 → EZCAD2 LMC 控制卡")

    def disconnect(self) -> None:
        if self._controller:
            self._controller.shutdown()
            self._controller = None
            logger.info("🔌 已断开")

    @property
    def ctrl(self) -> GalvoController:
        if self._controller is None:
            raise RuntimeError("LaserController 未连接，先调用 connect()")
        return self._controller

    # ── 核心：执行排版文件 ─────────────────────────────────
    def engrave(self, layout_file: str | Path, material: str = "默认",
                auto_confirm: bool = False) -> dict:
        """
        读取排版描述文件，执行雕刻。

        layout_file: 排版 JSON 文件路径
        material: 材质名（用于查找激光参数）
        auto_confirm: True = 跳过确认步骤（生产环境给扫码模块调用）
        """
        with open(layout_file, "r", encoding="utf-8") as f:
            layout_data = json.load(f)

        layout = layout_data.get("layout", layout_data)
        product_name = layout_data.get("product_name", "")

        # 自动检测材质
        detected = _detect_material(product_name)
        if material == "默认":
            material_params = detected
        else:
            material_params = MATERIAL_PARAMS.get(material, MATERIAL_PARAMS["默认"])

        logger.info(f"📂 加载排版: {layout_file}")
        logger.info(f"   材质: {material} | 功率={material_params['power']}% "
                    f"频率={material_params['frequency']}kHz "
                    f"速度={material_params['mark_speed']}mm/s")

        if self.mock:
            return self._engrave_mock(layout, material_params, layout_data)

        return self._engrave_real(layout, material_params, layout_data)

    # ── 真实雕刻 ─────────────────────────────────────────
    def _engrave_real(self, layout: dict, params: dict, meta: dict) -> dict:
        ctrl = self.ctrl

        # 设置激光参数
        ctrl.set(power=params["power"], frequency=params["frequency"])

        # 进入打标模式
        with ctrl.marking() as c:
            self._draw_layout(c, layout, meta, params)

        ctrl.wait_for_machine_idle()
        return {"success": True, "filepath": meta.get("order_id", ""),
                "material": params, "mode": "usb"}

    # ── 模拟雕刻 ─────────────────────────────────────────
    def _engrave_mock(self, layout: dict, params: dict, meta: dict) -> dict:
        ctrl = self.ctrl

        logger.info("🖨️  [Mock] 设置激光参数:")
        logger.info(f"      power={params['power']}%  frequency={params['frequency']}kHz")
        logger.info(f"      mark_speed={params['mark_speed']}mm/s")
        logger.info(f"      passes={params['passes']}")

        ctrl.set(power=params["power"], frequency=params["frequency"])

        # mock 也会生成真实的 galvo 命令流（打印到控制台）
        with ctrl.marking() as c:
            self._draw_layout(c, layout, meta, params)

        ctrl.wait_for_machine_idle()

        logger.info("✅ [Mock] 雕刻完成（模拟）")
        return {"success": True, "filepath": meta.get("order_id", ""),
                "material": params, "mode": "mock"}

    # ── 排版 → galvo 指令 ───────────────────────────────
    def _draw_layout(self, c, layout: dict, meta: dict, params: dict) -> None:
        """
        将排版描述转换为 galvoplotter 指令序列。
        核心：文字和 icon 都抽象为"在指定起点开始的一系列 mark 路径"。
        这里使用简化版：在目标位置画一个矩形框代表文字/icon 区域。
        生产环境替换为真实字体的矢量轮廓数据。
        """
        position = layout.get("position", "middle")
        text = layout.get("text", "")
        icon = layout.get("icon")
        size = layout.get("size", "medium")

        # 从 config 导入位置映射
        from config import position_to_galvo
        px, py = position_to_galvo(position)

        # 字号 → 矩形尺寸（galvo 单位）
        size_map = {
            "small":  (_mm_to_galvo(3), _mm_to_galvo(10)),
            "medium": (_mm_to_galvo(5), _mm_to_galvo(20)),
            "large":  (_mm_to_galvo(8), _mm_to_galvo(35)),
        }
        char_w, char_h = size_map.get(size, size_map["medium"])

        # 如果有 icon，先画 icon 占位区（上方）
        if icon:
            icon_cy = py - _mm_to_galvo(5)
            self._draw_rect(c, px, icon_cy, _mm_to_galvo(10), _mm_to_galvo(10))
            logger.info(f"  🎨 icon '{icon}' @ ({px:#06x}, {icon_cy:#06x})")

        # 画文字区域
        text_len = len(text) if text else 0
        if text_len > 0:
            # 文字渲染为一行居中对齐的 galvo 线
            text_area_w = text_len * char_w
            text_start_x = px - text_area_w // 2
            text_y = py

            # 简化：画一行分割线代表文字行位置
            for i in range(text_len):
                char_x = text_start_x + i * char_w
                # 每个字符画一个简单的标记点（短线）
                c.goto(char_x, text_y)
                c.mark(char_x, text_y - char_h)

            logger.info(f"  📝 text '{text[:15]}{'...' if len(text)>15 else ''}' "
                        f"({text_len} chars) @ ({text_start_x:#06x}, {text_y:#06x})")

        # 没有文字也没有 icon → 画一个十字标记
        if not text and not icon:
            cross = _mm_to_galvo(5)
            c.goto(px - cross, py)
            c.mark(px + cross, py)
            c.goto(px, py - cross)
            c.mark(px, py + cross)
            logger.info(f"  ✖ marker @ ({px:#06x}, {py:#06x})")

    def _draw_rect(self, c, cx: int, cy: int, w: int, h: int) -> None:
        """以中心 (cx, cy) 画矩形路径。"""
        hw, hh = w // 2, h // 2
        c.goto(cx - hw, cy - hh)
        c.mark(cx + hw, cy - hh)
        c.mark(cx + hw, cy + hh)
        c.mark(cx - hw, cy + hh)
        c.mark(cx - hw, cy - hh)

    # ── 辅助：红光预览 ─────────────────────────────────────
    def preview_redlight(self, layout_file: str | Path) -> None:
        """红光预览：只走轮廓，不出激光。"""
        with open(layout_file, "r", encoding="utf-8") as f:
            layout_data = json.load(f)
        layout = layout_data.get("layout", layout_data)
        meta = layout_data

        from config import position_to_galvo
        px, py = position_to_galvo(layout.get("position", "middle"))

        ctrl = self.ctrl
        with ctrl.lighting() as c:
            cross = _mm_to_galvo(8)
            c.goto(px - cross, py)
            c.mark(px + cross, py)
            c.goto(px, py - cross)
            c.mark(px, py + cross)

        logger.info(f"🔴 红光预览 → 位置 ({px:#06x}, {py:#06x})")


# ============================================================
# 便捷工厂
# ============================================================
def create_controller(config: str = LASER_CONFIG) -> LaserController:
    """根据配置字符串创建控制器。"""
    if config == "mock":
        lc = LaserController(mock=True)
    elif config == "usb":
        lc = LaserController(mock=False)
    else:
        # "default" or settings file path
        settings_path = config if config != "default" else None
        lc = LaserController(mock=True, settings_file=settings_path)

    lc.connect()
    return lc
