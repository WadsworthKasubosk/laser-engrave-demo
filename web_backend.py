"""
FastAPI 后端：顾客定制网站 API。
提供产品列表、字体/icon 列表、预览生成、订单提交。
跟现有 pipeline 共用 layout_generator + laser_controller。
"""
from __future__ import annotations

import json
import io
import base64
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

# 复用现有模块
from classifier import classify
from layout_extractor import extract_with_fallback, validate
from layout_generator import build_layout_file, write_layout_file
from config import (
    AVAILABLE_FONTS, AVAILABLE_ICONS, VALID_POSITIONS,
    OUTPUT_ROOT, MATERIAL_PARAMS, position_to_galvo,
    GALVOS_PER_MM, GALVO_CENTER,
)

app = FastAPI(title="激光雕刻定制网站 API")


# ============================================================
# 产品目录（后续可移到 config.py）
# ============================================================
PRODUCTS = [
    {"id": "ip15pro", "name": "iPhone 15 Pro", "category": "手机壳",
     "materials": ["磨砂黑 TPU", "透明 TPU", "磨砂 PC", "凯夫拉"]},
    {"id": "ip15promax", "name": "iPhone 15 Pro Max", "category": "手机壳",
     "materials": ["磨砂黑 TPU", "透明 TPU", "磨砂 PC", "凯夫拉"]},
    {"id": "ip14", "name": "iPhone 14", "category": "手机壳",
     "materials": ["磨砂黑 TPU", "透明 TPU", "磨砂 PC"]},
    {"id": "s24", "name": "三星 Galaxy S24", "category": "手机壳",
     "materials": ["磨砂黑 TPU", "透明 TPU"]},
    {"id": "airpodspro2", "name": "AirPods Pro 2", "category": "耳机壳",
     "materials": ["白色 TPU", "透明 TPU"]},
    {"id": "airpods3", "name": "AirPods 3", "category": "耳机壳",
     "materials": ["白色 TPU", "透明 TPU"]},
    {"id": "ipadair", "name": "iPad Air", "category": "平板壳",
     "materials": ["磨砂 PC", "透明 TPU"]},
]

ENGRAVE_AREA = {
    "手机壳": (60, 100),
    "耳机壳": (25, 40),
    "平板壳": (120, 180),
}


# ============================================================
# 请求/响应模型
# ============================================================
class OrderRequest(BaseModel):
    product_id: str
    material: str
    text: str = ""
    font: str = ""
    icon: Optional[str] = None
    position: str = "bottom"
    size: str = "medium"
    customer_name: str = ""
    customer_email: str = ""


class PreviewRequest(BaseModel):
    product_id: str
    material: str
    text: str = ""
    font: str = ""
    icon: Optional[str] = None
    position: str = "bottom"
    size: str = "medium"


# ============================================================
# API 端点
# ============================================================

@app.get("/api/products")
def list_products():
    """返回产品列表。"""
    return PRODUCTS


@app.get("/api/fonts")
def list_fonts():
    return [{"name": f} for f in AVAILABLE_FONTS]


@app.get("/api/icons")
def list_icons():
    return [{"name": i} for i in AVAILABLE_ICONS]


@app.get("/api/positions")
def list_positions():
    return [{"name": p} for p in VALID_POSITIONS]


@app.post("/api/preview")
def generate_preview(req: PreviewRequest):
    """
    生成预览图（SVG 格式，前端 Canvas 渲染）。
    返回 SVG 字符串和排版参数 JSON。
    """
    product = _find_product(req.product_id)
    if not product:
        raise HTTPException(404, "产品不存在")

    category = product["category"]
    area = ENGRAVE_AREA.get(category, (60, 100))

    layout = _build_layout_obj(req.product_id, product["name"], category,
                                dict(req), area)
    svg = _render_svg_preview(layout)

    return {
        "svg": svg,
        "layout": {
            "text": req.text,
            "font": req.font,
            "icon": req.icon,
            "position": req.position,
            "size": req.size,
        },
        "galvo": layout["galvo"],
    }


@app.post("/api/submit")
def submit_order(req: OrderRequest):
    """提交订单：生成排版文件，返回文件路径和编号。"""
    product = _find_product(req.product_id)
    if not product:
        raise HTTPException(404, "产品不存在")

    if req.font not in AVAILABLE_FONTS:
        raise HTTPException(400, f"字体 '{req.font}' 不在可用列表中")
    if req.icon and req.icon not in AVAILABLE_ICONS:
        raise HTTPException(400, f"素材 '{req.icon}' 不在可用列表中")
    if req.position not in VALID_POSITIONS:
        raise HTTPException(400, f"位置 '{req.position}' 不合法")

    category = product["category"]
    area = ENGRAVE_AREA.get(category, (60, 100))

    layout_data = {
        "text": req.text,
        "font": req.font,
        "icon": req.icon,
        "position": req.position,
        "size": req.size,
        "confidence": 1.0,  # 顾客自己选的，100% 置信度
    }

    layout_obj = _build_layout_obj(req.product_id, product["name"], category,
                                   layout_data, area)

    # 覆盖材质为用户选择的
    layout_obj["material"] = req.material
    # 重新匹配材质参数
    from config import PRODUCT_MATERIAL_MAP, MATERIAL_PARAMS
    material_key = PRODUCT_MATERIAL_MAP.get(req.material, "默认")
    params = MATERIAL_PARAMS.get(material_key, MATERIAL_PARAMS["默认"])
    layout_obj["laser"] = {
        "power_pct": params["power"],
        "frequency_khz": params["frequency"],
        "mark_speed_mms": params["mark_speed"],
        "travel_speed_mms": params["travel_speed"],
        "pulse_width_us": params["pulse_width"],
        "passes": params["passes"],
    }

    # 用 order_id 前缀 WEBCUST（区别于 API 拉取的订单）
    order_id = f"WEBCUST_{datetime.now().strftime('%Y%m%d%H%M%S')}"
    layout_obj["order_id"] = order_id
    layout_obj["customer_name"] = req.customer_name
    layout_obj["customer_email"] = req.customer_email

    filepath = write_layout_file(layout_obj)

    return {
        "order_id": order_id,
        "filepath": filepath,
        "category": category,
        "material": req.material,
        "laser_params": layout_obj["laser"],
        "message": "订单已提交，排版文件已生成",
    }


# ============================================================
# 辅助方法
# ============================================================

def _find_product(product_id: str) -> dict | None:
    for p in PRODUCTS:
        if p["id"] == product_id:
            return p
    return None


def _build_layout_obj(product_id: str, product_name: str, category: str,
                      layout: dict, area: tuple) -> dict:
    """复用 layout_generator 的组装逻辑。"""
    return build_layout_file(
        order_id="PREVIEW",
        product_name=product_name,
        product_category=category,
        layout=layout,
        engrave_area_mm=area,
    )


def _render_svg_preview(layout_obj: dict) -> str:
    """
    生成 SVG 预览图。
    简化渲染：文字 + icon 占位符 + 位置标记。
    """
    l = layout_obj["layout"]
    g = layout_obj["galvo"]
    area = layout_obj.get("galvo", {}).get("engrave_area_mm", [60, 100])

    w, h = 300, 500  # SVG 画布
    text = l.get("text", "")
    icon = l.get("icon")
    pos = l.get("position", "middle")

    # 位置 → SVG 坐标
    pos_map = {
        "top": (w/2, h*0.15),
        "top-left": (w*0.2, h*0.15),
        "top-right": (w*0.8, h*0.15),
        "middle": (w/2, h*0.45),
        "center": (w/2, h*0.45),
        "bottom": (w/2, h*0.75),
        "bottom-left": (w*0.2, h*0.75),
        "bottom-right": (w*0.8, h*0.75),
        "left": (w*0.2, h*0.45),
        "right": (w*0.8, h*0.45),
    }
    px, py = pos_map.get(pos, (w/2, h/2))

    font_size = {"small": 14, "medium": 18, "large": 24}.get(l.get("size", "medium"), 18)

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" style="background:#f0f0f0;border-radius:12px">']

    # 手机壳轮廓
    parts.append(f'<rect x="35" y="20" width="230" height="460" rx="35" fill="#fff" stroke="#ccc" stroke-width="2"/>')
    parts.append(f'<rect x="65" y="8" width="170" height="12" rx="4" fill="#333"/>')

    # 雕刻区域虚线
    parts.append(f'<rect x="50" y="60" width="200" height="380" rx="5" fill="none" stroke="#ff6b6b" stroke-dasharray="6,4" opacity="0.5"/>')

    # 文字
    if text:
        display_text = text[:10] + ("..." if len(text) > 10 else "")
        parts.append(f'<text x="{px}" y="{py}" text-anchor="middle" '
                     f'font-size="{font_size}" fill="#333" font-family="sans-serif">{display_text}</text>')

    # Icon 占位
    if icon:
        icon_y = py - 45
        parts.append(f'<circle cx="{px}" cy="{icon_y}" r="18" fill="#ffe0e0" stroke="#ff6b6b" stroke-width="1.5"/>')
        parts.append(f'<text x="{px}" y="{icon_y+5}" text-anchor="middle" font-size="16">⭐</text>')

    # 位置标记
    parts.append(f'<circle cx="{px}" cy="{py}" r="4" fill="#ff6b6b" opacity="0.7"/>')

    # 信息栏
    parts.append(f'<text x="{w/2}" y="{h-15}" text-anchor="middle" font-size="10" fill="#999">'
                 f'字体: {l.get("font","")} | 位置: {pos} | icon: {icon or "无"}</text>')

    parts.append('</svg>')
    return "\n".join(parts)


# ============================================================
# 前端页面
# ============================================================
@app.get("/")
def index():
    return FileResponse("web_frontend.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080, log_level="info")
