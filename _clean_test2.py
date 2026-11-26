"""临时：删掉界面验证时建的任务（名字含「引导测试」或「冒烟测试」），走 /api/tasks/delete 进回收站。"""
import json
import urllib.request

B = "http://127.0.0.1:5190"


def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


t = call("/api/tasks")
hits = [r for r in t.get("tasks", [])
        if any(k in (r.get("name") or "") for k in ("引导测试", "冒烟测试"))]
for row in hits:
    print("删除:", row.get("id"), row.get("name"))
    call("/api/tasks/delete", {"id": row["id"]})
print("done, removed", len(hits))
