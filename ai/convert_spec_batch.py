# -*- coding: utf-8 -*-
"""ai/convert_spec_batch.py —— 规格卡批量转试验件（2026-11-27 他拍板全批转）

背景：库里 71 张规格卡只有参数说明没有可执行代码，渲染不出预览，
他要求「没有渲染的都渲染出来我选合适的留下不合适的弃用」。
单张转换逻辑与 ai/tools.py convert_spec 完全同源（reverse 岗 LLM 造码，
node 语法校验不过自动带报错重试一次，坏码绝不落盘），这里只是批量跑。

已转过的规格卡自动跳过（试验件注册表 desc 里带「规格卡 <id> 按需转换」标记）。
转换产物全部是「试验件」态——他看 GIF 动效逐个拍板：好 promote，不好 drop。

用法（cwd=dycutter 根）：
  python -m ai.convert_spec_batch            # 全部缺的
  python -m ai.convert_spec_batch --limit 5  # 试跑 5 张
"""
import re
import sys
import time


def main():
    limit = 0
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1] or 0)

    from ai import llm as L
    from ai import knowledge as _KB
    import workbench.trial_parts as TP

    S = _KB._store()
    items = S.get_parts().get("items") or []
    specs = [x for x in items
             if (x.get("code") or "").strip().startswith("{")]
    # 已转过的不重复转（注册表 desc 带来源标记）
    done_marks = {f"规格卡 {x['id']} 按需转换" for x in items}
    already = set()
    try:
        for t in TP.items():
            d = t.get("desc") or ""
            for m in done_marks:
                if m in d:
                    already.add(m.split(" ")[1])
    except Exception:
        pass
    todo = [x for x in specs if x["id"] not in already]
    if limit:
        todo = todo[:limit]
    print(f"规格卡共 {len(specs)}，已转过 {len(already)}，本次转 {len(todo)} 张", flush=True)

    llm = L.get("reverse")
    # 思考型模型（deepseek-v4.1-flash）造码必须关思考（2026-11-27 实测）：
    # budget_tokens 被渠道无视（reasoning 直接烧满 16384/32768、正文为空）；
    # type:"disabled" 才有效——6s 出码 vs 不关时 170s 烧穿。组件函数不需要长考。
    llm.cfg["thinking"] = {"type": "disabled"}
    llm.cfg["max_tokens"] = 8192
    ok_n = fail_n = 0
    failed = []
    t0 = time.time()
    for i, spec in enumerate(todo, 1):
        sid = spec["id"]
        prompt = (
            "把下面这个「组件规格卡」写成一段可执行的 JS 动效代码。\n\n"
            f"组件名：{spec.get('name')}\n"
            f"用途：{spec.get('desc')}\n"
            f"规格（params=可调参数及默认值，how=实现思路——参考即可，不必逐条照搬）：\n"
            f"{(spec.get('code') or '')[:3000]}\n\n"
            "代码契约（必须严格遵守）：\n"
            "- 只输出一个 JS 函数，签名 apply(scene, seg, lt, t)，不要解释、不要 markdown 代码块。\n"
            "  scene=本段场景容器 DOM（节点幂等自建：没有就 createElement 挂上、有就更新样式）；\n"
            "  seg=段数据（只读，可用 text/headline/bubbles/form/role 等——文案只取段数据，不编内容）；\n"
            "  lt=段内秒（0 起）；t=全片秒。\n"
            "- 确定性铁律：禁 Date.now()/Math.random()/CSS animation（离线渲染按 __seek(t) 逐帧驱动，"
            "随机性会毁掉静态帧复用）；入场动效一律用 lt 相对时间算进度。\n"
            "- 动效时长约 2.4 秒；颜色默认值取规格里的 accentColor 类参数，没有就用中性色。\n"
        )
        got_id, err = "", ""
        for attempt in (1, 2):
            _p = prompt if attempt == 1 else (
                prompt + "\n\n上次输出过不了 node 语法校验，报错：\n" + err[:400] +
                "\n修正后重新输出完整函数（只输出函数本身）。")
            _t1 = time.time()
            try:
                r = llm.chat([{"role": "user", "content": _p}])
            except Exception as e:
                err = "LLM 调用失败: %r" % e
                print(f"    attempt{attempt} LLM 异常 {time.time()-_t1:.0f}s: {e}", flush=True)
                continue
            print(f"    attempt{attempt} LLM {time.time()-_t1:.0f}s", flush=True)
            js = re.sub(r"^```(?:javascript|js)?\s*|\s*```$", "",
                        (r.get("text") or "").strip(), flags=re.S).strip()
            _t2 = time.time()
            ok, err = TP._syntax_check(js)
            print(f"    语法校验 {time.time()-_t2:.0f}s ok={ok}", flush=True)
            if not ok:
                continue
            rr = TP.design(
                name=str(spec.get("name") or sid)[-40:],
                desc=(spec.get("desc") or "") + f"（来源：规格卡 {sid} 按需转换）",
                apply_js=js, hold=2.4,
                kind={"layout": "版式"}.get(spec.get("kind"), spec.get("kind") or "效果"),
                task="", source="规格卡批量转换（全批清洗 2026-11-27）")
            if rr.get("ok"):
                got_id = rr["id"]
            else:
                err = rr.get("error") or "design 落盘失败"
            break
        if got_id:
            ok_n += 1
            print(f"[{i}/{len(todo)}] {sid} → {got_id}  ok", flush=True)
        else:
            fail_n += 1
            failed.append({"id": sid, "error": (err or "")[:300]})
            print(f"[{i}/{len(todo)}] {sid}  失败：{(err or '')[:120]}", flush=True)

    import json, os
    if failed:
        with open(os.path.join("workbench", "data", "spec_batch_failed.json"), "w", encoding="utf-8") as f:
            json.dump({"failed": failed, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, f, ensure_ascii=False, indent=1)
    print(f"\n收工：成功 {ok_n}，失败 {fail_n}，用时 {int(time.time()-t0)}s"
          + ("（失败清单 workbench/data/spec_batch_failed.json）" if failed else ""), flush=True)


if __name__ == "__main__":
    main()
