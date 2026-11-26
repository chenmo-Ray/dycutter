"""gitlog —— 落库即 commit（vibe+git 记忆层，2026-11-26 他拍板）

为什么有这个文件：
  上午定的「每个零件/规则落库即 commit」此前靠外部会话手动跑 git——
  总调度自己落库时 git 历史是空的，想回退才发现没存过（断链）。
  本模块把 commit 变成写库动作的**自动副作用**，闭合断链。

设计三条（对话定稿，别改方向）：
  写 = 写库动作内部调用 autocommit()，总调度调 manage_library /
       organize_library / confirm_rule / spec_refine 落库时间接触发，无感知
  读 = last_commit() 给库 list / 进化学取证用（这条规则什么时候进库的）
  外 = git 本身不做成总调度可调的独立工具，不进 MCP——
       不给 LLM 任意 git 权限（reset --hard / add -A 都是事故源）

硬闸三条：
  ① add 只吃调用方给的路径（白名单，本次动作刚写的文件），绝不 add -A；
  ② .gitignore 是第一道防线（密钥/素材/产物已排除），这里第二道是只加显式路径；
  ③ commit 失败只返回 ok:False 让调用方 warn 进日志，**绝不阻断主流程**——
     备份（_backup）和流水（organize_log/evolve changelog）在 commit 之前就已完成，
     git 只是第三重保险，不是唯一保险。
"""

import os
import subprocess

# 仓库根 = dycutter（workbench/ 的上一级）
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(args, timeout=30):
    return subprocess.run(["git"] + args, cwd=REPO, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


def _rel(p):
    """abs / 仓库相对路径统一成仓库相对的 posix 路径；出界返回 None。"""
    ap = p if os.path.isabs(p) else os.path.join(REPO, p)
    ap = os.path.normpath(ap)
    if not ap.lower().startswith(REPO.lower() + os.sep):
        return None                      # 路径在仓库外：硬闸②拒绝
    if not os.path.exists(ap):
        return None
    return os.path.relpath(ap, REPO).replace("\\", "/")


def autocommit(paths, action: str, detail: str = "") -> dict:
    """写库动作末尾调用：把本次刚写的文件 commit 进仓库。

    paths: 本次动作实际写过的文件/目录（可 abs 可仓库相对，目录会整个 add）。
    返回 {"ok": True, "commit": hash} / {"ok": True, "skipped": 原因}
         / {"ok": False, "error": ...}——False 时调用方 warn，不许抛。
    """
    try:
        rels = []
        for p in (paths or []):
            if not p:
                continue
            r = _rel(p)
            if r and r not in rels:
                rels.append(r)
        if not rels:
            return {"ok": True, "skipped": "no files in repo"}
        for r in rels:
            a = _run(["add", "--", r])
            if a.returncode != 0:
                # 被忽略的路径（.gitignore）会报错：单路径容忍，别为一帧图炸整个动作
                if "ignored" not in (a.stderr or "").lower():
                    return {"ok": False, "error": "git add %s: %s"
                            % (r, (a.stderr or a.stdout)[-200:])}
        msg = ("落库: %s %s" % (action, (detail or "").strip())).strip()
        msg = msg[:120]                      # 规范化：粒度和文案由代码定，不给模型发挥
        c = _run(["commit", "-m", msg], timeout=60)
        out = c.stdout or ""
        if c.returncode != 0:
            if "nothing to commit" in out + (c.stderr or ""):
                return {"ok": True, "skipped": "no change"}
            return {"ok": False, "error": (c.stderr or out)[-200:]}
        h = _run(["rev-parse", "--short", "HEAD"]).stdout.strip()
        return {"ok": True, "commit": h, "files": len(rels), "msg": msg}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def last_commit(path) -> dict:
    """文件/目录最近一次入库记录：{hash,date,subject}；没进过库返回 None。"""
    try:
        r = _run(["log", "-1", "--format=%h%x01%ad%x01%s", "--date=short", "--", path])
        line = (r.stdout or "").strip().splitlines()
        if not line or not line[0]:
            return None
        h, d, s = line[0].split("\x01", 2)
        return {"hash": h, "date": d, "subject": s}
    except Exception:
        return None
