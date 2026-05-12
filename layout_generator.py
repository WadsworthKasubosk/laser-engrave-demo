"""
排版文件生成器。
输出行业标准 JSON 格式，包含：
  - LLM 提取的排版参数（font, icon, position, size, text）
  - 激光参数（power, frequency, speed, passes）
  - galvo 坐标映射
下游 laser_controller.py 直接消费此格式。
"""
import json
from datetime import datetime
from pathlib import Path

from config import (
    OUTPUT_ROOT,
    GALVOS_PER_MM,
    MATERIAL_PARAMS,
    PRODUCT_MATERIAL_MAP,
    position_to_galvo,
)


def _detect_material(product_name: str) -> str:
    """产品名 → 材质类型。"""
    name_lower = product_name.lower()
    for keyword, material in PRODUCT_MATERIAL_MAP.items():
        if keyword.lower() in name_lower:
            return material
    return "默认"


def _mm_to_galvo(mm_val: float) -> int:
    return int(mm_val * GALVOS_PER_MM)


def build_layout_file(
    order_id: str,
    product_name: str,
    product_category: str,
    layout: dict,
    engrave_area_mm: tuple[int, int] = (60, 100),
) -> dict:
    """
    组装完整的排版描述对象（内存）。
    返回 dict，可写入 JSON 文件。
    """
    material_key = _detect_material(product_name)
    laser_params = MATERIAL_PARAMS.get(material_key, MATERIAL_PARAMS["默认"])

    pos = layout.get("position", "middle")
    gx, gy = position_to_galvo(pos)

    return {
        "version": "1.0",
        "format": "laser-engrave-layout",
        "order_id": order_id,
        "product_name": product_name,
        "product_category": product_category,
        "material": material_key,
        "laser": {
            "power_pct": laser_params["power"],
            "frequency_khz": laser_params["frequency"],
            "mark_speed_mms": laser_params["mark_speed"],
            "travel_speed_mms": laser_params["travel_speed"],
            "pulse_width_us": laser_params["pulse_width"],
            "passes": laser_params["passes"],
        },
        "layout": {
            "text": layout.get("text", ""),
            "font": layout.get("font", ""),
            "icon": layout.get("icon"),
            "position": pos,
            "size": layout.get("size", "medium"),
            "confidence": layout.get("confidence", 1.0),
        },
        "galvo": {
            "center_x": gx,
            "center_y": gy,
            "galvos_per_mm": GALVOS_PER_MM,
            "engrave_area_mm": list(engrave_area_mm),
            "position_hex": f"({gx:#06x}, {gy:#06x})",
        },
        "generated_at": datetime.now().isoformat(),
    }


def write_layout_file(layout_obj: dict) -> str:
    """写入排版文件到磁盘，返回路径。"""
    category = layout_obj["product_category"]
    order_id = layout_obj["order_id"]
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")

    dir_path = OUTPUT_ROOT / category
    dir_path.mkdir(parents=True, exist_ok=True)

    filename = f"{order_id}_{category}_{timestamp}.json"
    filepath = dir_path / filename

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(layout_obj, f, ensure_ascii=False, indent=2)

    return str(filepath)


def generate(order_id: str, product_category: str, product_name: str,
             layout: dict, engrave_area_mm: tuple = (60, 100)) -> str:
    """一站式：组装 + 写文件，返回路径。"""
    obj = build_layout_file(order_id, product_name, product_category,
                            layout, engrave_area_mm)
    return write_layout_file(obj)
