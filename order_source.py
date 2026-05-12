"""
模拟订单来源。生产环境换成店小秘 API / WooCommerce API / Playwright 爬虫。
这里从本地 JSON 文件读，方便办公室 Demo 和 LLM 效果验证。
"""
import json
from pathlib import Path


def load_orders(source_path: str = "./sample_orders.json") -> list[dict]:
    """从本地 JSON 加载订单列表。生产环境换成 API 调用。"""
    with open(source_path, "r", encoding="utf-8") as f:
        return json.load(f)
