"""
所有可配置项集中管理。
字体库、素材库、产品路由、激光参数、输出路径。
"""
import json
from pathlib import Path

# ============================================================
# 项目路径
# ============================================================
PROJECT_ROOT = Path(__file__).parent
OUTPUT_ROOT = PROJECT_ROOT / "output"
OUTPUT_ROOT.mkdir(exist_ok=True)

# ============================================================
# 激光参数 — industry-standard 默认值（兼容 EZCAD2 LMC 协议）
# ============================================================
# 坐标系：galvo 16-bit (0x0000 - 0xFFFF)
# 场镜默认 110mm × 110mm，galvos_per_mm = 500
# 中心点 = 0x8000 (32768)
GALVO_CENTER = 0x8000
GALVO_MAX = 0xFFFF
GALVOS_PER_MM = 500          # 每毫米 galvo 单位数
FIELD_SIZE_MM = 110.0        # 场镜尺寸

# ============================================================
# 材质 → 激光参数映射（行业经验值）
# 光纤激光 20W，实际参数需在机器上微调
# ============================================================
LASER_CONFIG = "default"  # "default" | "mock" | "usb" — mock=本地模拟, usb=真实控制卡

MATERIAL_PARAMS = {
    "TPU软壳": {
        "power": 35,
        "frequency": 25,       # kHz
        "mark_speed": 800,     # mm/s
        "travel_speed": 2000,
        "pulse_width": 4,
        "passes": 1,
    },
    "PC硬壳": {
        "power": 55,
        "frequency": 30,
        "mark_speed": 600,
        "travel_speed": 2000,
        "pulse_width": 4,
        "passes": 1,
    },
    "磨砂PC": {
        "power": 50,
        "frequency": 30,
        "mark_speed": 600,
        "travel_speed": 2000,
        "pulse_width": 4,
        "passes": 1,
    },
    "木质": {
        "power": 30,
        "frequency": 20,
        "mark_speed": 400,
        "travel_speed": 1500,
        "pulse_width": 6,
        "passes": 2,
    },
    "凯夫拉/芳纶": {
        "power": 40,
        "frequency": 28,
        "mark_speed": 500,
        "travel_speed": 2000,
        "pulse_width": 5,
        "passes": 1,
    },
    "钢化玻璃": {
        "power": 20,            # UV 激光用，光纤打玻璃会裂
        "frequency": 35,
        "mark_speed": 300,
        "travel_speed": 1500,
        "pulse_width": 3,
        "passes": 2,
    },
    "默认": {
        "power": 45,
        "frequency": 25,
        "mark_speed": 600,
        "travel_speed": 2000,
        "pulse_width": 4,
        "passes": 1,
    },
}

# 产品 → 材质映射（根据产品名关键词 -> 材质类型 -> 激光参数）
PRODUCT_MATERIAL_MAP = {
    "TPU壳": "TPU软壳",
    "硅胶壳": "TPU软壳",
    "tpu壳": "TPU软壳",
    "透明软壳": "TPU软壳",
    "PC壳": "PC硬壳",
    "硬壳": "PC硬壳",
    "磨砂壳": "磨砂PC",
    "磨砂": "磨砂PC",
    "凯夫拉": "凯夫拉/芳纶",
    "芳纶": "凯夫拉/芳纶",
    "玻璃壳": "钢化玻璃",
    "钢化玻璃": "钢化玻璃",
}

# ============================================================
# 排版位置 → galvo 坐标映射
# 手机壳雕刻区域约 60mm × 100mm（iPhone 14 Pro 尺寸参考）
# ============================================================
ENGRAVE_AREA_W = 60   # mm
ENGRAVE_AREA_H = 100  # mm

def position_to_galvo(position: str) -> tuple[int, int]:
    """
    排版位置 → galvo 坐标（场镜中心为原点）。
    返回 (x, y) 在 16-bit galvo 空间。
    """
    cx, cy = GALVO_CENTER, GALVO_CENTER
    # 偏离中心的 galvo 单位数
    offset_x = int(ENGRAVE_AREA_W / 2 * GALVOS_PER_MM)
    offset_y = int(ENGRAVE_AREA_H / 2 * GALVOS_PER_MM)

    positions = {
        "top":       (cx, cy - offset_y),
        "top-left":  (cx - offset_x, cy - offset_y),
        "top-right": (cx + offset_x, cy - offset_y),
        "middle":    (cx, cy),
        "center":    (cx, cy),
        "bottom":    (cx, cy + offset_y),
        "bottom-left":  (cx - offset_x, cy + offset_y),
        "bottom-right": (cx + offset_x, cy + offset_y),
        "left":      (cx - offset_x, cy),
        "right":     (cx + offset_x, cy),
    }
    return positions.get(position, (cx, cy))


# ============================================================
# 字体 / 素材 / 位置（同之前不变）
# ============================================================
AVAILABLE_FONTS = [
    "方正喵呜体", "方正兰亭黑", "华文行楷", "思源黑体",
    "站酷快乐体", "汉仪娃娃篆", "方正正大黑", "思源宋体",
]

AVAILABLE_ICONS = [
    "卡通柴犬", "樱花", "星星", "爱心", "皇冠",
    "闪电", "猫咪", "恐龙", "独角兽", "火箭",
]

VALID_POSITIONS = [
    "top", "top-left", "top-right", "middle", "center",
    "bottom", "bottom-left", "bottom-right", "left", "right",
]

PRODUCT_ROUTING = {
    "手机壳": {
        "keywords": ["手机壳", "iphone", "保护壳", "硅胶壳", "tpu壳",
                     "手机套", "s24", "galaxy", "三星"],
        "max_text_chars": 20,
        "engrave_area_mm": (60, 100),
    },
    "耳机壳": {
        "keywords": ["airpods", "耳机壳", "耳机套"],
        "max_text_chars": 10,
        "engrave_area_mm": (25, 40),
    },
    "平板壳": {
        "keywords": ["ipad", "平板壳", "平板套", "tab case"],
        "max_text_chars": 25,
        "engrave_area_mm": (120, 180),
    },
}

# ============================================================
# 置信度阈值
# ============================================================
CONFIDENCE_AUTO = 0.8
CONFIDENCE_REVIEW = 0.5

# ============================================================
# LLM
# ============================================================
LLM_MODEL_DEFAULT = "claude-haiku-4-5-20251001"
LLM_MODEL_FALLBACK = "claude-sonnet-4-6"
LLM_TEMPERATURE = 0.1
LLM_MAX_TOKENS = 300
