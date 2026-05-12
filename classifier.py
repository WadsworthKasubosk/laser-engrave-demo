"""
订单分类路由：根据产品名称匹配到对应的产品类型。
"""
from config import PRODUCT_ROUTING


def classify(product_name: str) -> tuple[str | None, dict | None]:
    """
    输入: 产品名称（如 "iPhone 15 Pro 磨砂黑 TPU手机壳"）
    输出: (产品类型, 路由配置) 或 (None, None) 表示无法分类
    """
    name_lower = product_name.lower()
    for category, config in PRODUCT_ROUTING.items():
        if any(kw in name_lower for kw in config["keywords"]):
            return category, config
    return None, None
