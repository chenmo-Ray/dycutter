# -*- coding: utf-8 -*-
"""历史回填：library/ 里已有的 code_*.json 组件批量登记进零件库。

2026-11-25 修「反拆 11 条但零件库 0 条」断链的历史数据补录。
零件 id 幂等（pt_<slug>_<组件名>），重跑只更新不重复。
"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ai.reverse import register_parts_from_json  # noqa: E402

total = 0
for fp in sorted(glob.glob(os.path.join(ROOT, "library", "code_*.json"))):
    slug = os.path.basename(fp)[5:-5]
    n = register_parts_from_json(fp, slug=slug)
    total += n
    print("%-42s %d" % (slug, n))

from workbench import store as S
d = S.get_parts()
print("---")
print("本次登记:", total, "| 零件库现有:", len(d.get("items") or []))
