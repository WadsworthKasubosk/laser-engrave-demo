"""
全链路演示：订单 → LLM排版 → galvoplotter 激光控制。

运行方式:
  python full_demo.py

环境变量:
  ANTHROPIC_API_KEY=xxx

模式:
  LASER_CONFIG = "mock" → 本地模拟，所有 galvo 指令打印到控制台
  LASER_CONFIG = "usb"  → 直连 USB 控制卡（需车间环境）
"""
import os
import sys
import json

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pipeline import Pipeline, log
from order_source import load_orders
from config import OUTPUT_ROOT


def main():
    log("════════════════════════════════════")
    log("  激光雕刻自动化 — 全链路 Demo")
    log("  上游: LLM 排版   下游: galvoplotter")
    log("════════════════════════════════════")

    orders = load_orders()
    log(f"\n📦 订单源: {len(orders)} 条\n")

    # ── 上游：LLM 排版 ───────────────────────
    pipeline = Pipeline()
    results = pipeline.run(orders)

    s = pipeline.stats
    print(f"\n{'─'*50}")
    print(f"  上游完成: {len(orders)} 单")
    print(f"  ✅ 自动: {s['auto']}  ⚠️ 复核: {s['review']}  🚫 人工: {s['manual']}  ❌ 异常: {s['error']}")
    print(f"  自动化率: {s['auto']/len(orders)*100:.0f}%")
    print(f"{'─'*50}")

    # ── 下游：激光控制（只处理 auto + review） ──
    engrave_targets = [r for r in results if r.get("status") in ("auto", "review") and r.get("filepath")]

    if not engrave_targets:
        log("\n⚠️  没有可雕刻的单（全部转人工或异常）")
        return

    log(f"\n🔽 下游: {len(engrave_targets)} 单进入激光队列\n")

    # 初始化激光控制器
    from laser_controller import create_controller
    laser = create_controller("mock")

    try:
        for r in engrave_targets:
            order_id = r["order_id"]
            filepath = r["filepath"]
            product_name = r.get("layout_obj", {}).get("product_name", "")

            log(f"📂 [{order_id}] → 加载排版文件 → 激光")
            log(f"   文件: {filepath}")

            # 红光预览（自动过）
            laser.preview_redlight(filepath)

            # 雕刻
            result = laser.engrave(filepath)

            if result["success"]:
                log(f"   ✅ [{order_id}] 雕刻完成 (mode={result['mode']})")
            else:
                log(f"   ❌ [{order_id}] 雕刻失败: {result.get('error', 'unknown')}")

        log(f"\n✅ 下游完成: {len(engrave_targets)} 单全部处理")

    finally:
        laser.disconnect()

    # ── 汇总 ─────────────────────────────────
    print(f"\n{'='*50}")
    print(f"  全链路 Demo 完成")
    print(f"  排版文件目录: {OUTPUT_ROOT}")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
