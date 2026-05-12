"""
主流水线：拉订单 → 分类 → LLM解析 → 校验 → 分流 → 生成排版文件。
排版文件可直接被 laser_controller.py 消费（mock 或 usb 模式）。
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from order_source import load_orders
from classifier import classify
from layout_extractor import extract_with_fallback, validate
from layout_generator import build_layout_file, write_layout_file
from config import CONFIDENCE_AUTO, CONFIDENCE_REVIEW, OUTPUT_ROOT


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


class Pipeline:
    def __init__(self):
        self.stats = {"auto": 0, "review": 0, "manual": 0, "error": 0, "unclassified": 0}

    def run(self, orders: list[dict]) -> list[dict]:
        results = []
        for order in orders:
            try:
                result = self._process_one(order)
            except Exception as e:
                log(f"❌ ERROR {order.get('order_id', '?')}: {e}")
                self.stats["error"] += 1
                result = {"order_id": order.get("order_id"), "status": "error", "error": str(e)}
            results.append(result)
        return results

    def _process_one(self, order: dict) -> dict:
        order_id = order["order_id"]
        product_name = order.get("product_name", "")
        remark = order.get("customer_remark", "")

        # 1. 分类
        category, config = classify(product_name)
        if not config:
            log(f"❓ [{order_id}] 无法分类: {product_name}")
            self.stats["unclassified"] += 1
            return {"order_id": order_id, "status": "unclassified", "product_name": product_name}

        log(f"📋 [{order_id}] → {category} | {remark[:50]}...")

        # 2. LLM 提取
        layout = extract_with_fallback(remark, category)

        # 3. 硬校验
        layout = validate(layout, config)
        confidence = layout.get("confidence", 0)

        # 4. 组装排版文件
        engrave_area = config.get("engrave_area_mm", (60, 100))
        layout_obj = build_layout_file(
            order_id, product_name, category, layout, engrave_area
        )

        # 5. 分流
        if confidence >= CONFIDENCE_AUTO:
            filepath = write_layout_file(layout_obj)
            log(f"  ✅ AUTO (conf={confidence:.2f}) → {filepath}")
            self.stats["auto"] += 1
            return {"order_id": order_id, "status": "auto", "category": category,
                    "filepath": filepath, "layout": layout, "layout_obj": layout_obj}

        elif confidence >= CONFIDENCE_REVIEW:
            filepath = write_layout_file(layout_obj)
            log(f"  ⚠️  REVIEW (conf={confidence:.2f}) → {filepath}")
            self.stats["review"] += 1
            return {"order_id": order_id, "status": "review", "category": category,
                    "filepath": filepath, "layout": layout, "layout_obj": layout_obj}

        else:
            log(f"  🚫 MANUAL (conf={confidence:.2f}) → 转人工")
            self.stats["manual"] += 1
            return {"order_id": order_id, "status": "manual", "category": category,
                    "layout": layout, "layout_obj": layout_obj}


def main():
    os.makedirs(OUTPUT_ROOT, exist_ok=True)

    orders = load_orders()
    log(f"📦 加载 {len(orders)} 条订单")

    pipeline = Pipeline()
    results = pipeline.run(orders)

    s = pipeline.stats
    print(f"\n{'='*50}")
    print(f"  处理完成: {len(orders)} 单")
    print(f"  ✅ 自动生成: {s['auto']}   ⚠️ 待审核: {s['review']}")
    print(f"  🚫 转人工:   {s['manual']}   ❌ 异常: {s['error']}")
    print(f"  自动化率: {(s['auto']/len(orders)*100):.0f}%")
    print(f"{'='*50}")

    # 写报告
    report_path = os.path.join(OUTPUT_ROOT, "report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        serializable = []
        for r in results:
            r_copy = {k: v for k, v in r.items() if k != "layout_obj"}
            serializable.append(r_copy)
        json.dump({"stats": s, "results": serializable}, f, ensure_ascii=False, indent=2)
    print(f"\n📊 报告: {report_path}")

    return results


if __name__ == "__main__":
    main()
