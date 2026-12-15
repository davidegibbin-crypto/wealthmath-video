"""Merge ig-queue/inbox.json (read from the Claude branch) into queue.json.
New ids are appended; an id still 'queued' here gets its at/caption/video_url/image_url(s)/type updated.
Published or errored items are never touched."""
import json, sys
Q = "ig-queue/queue.json"
try:
    inbox = json.load(open(sys.argv[1]))
except Exception as e:
    print("inbox unreadable:", e); sys.exit(0)
q = json.load(open(Q)); byid = {x["id"]: x for x in q}; n_new = n_upd = 0
for it in inbox if isinstance(inbox, list) else []:
    if not isinstance(it, dict) or "id" not in it or "at" not in it: continue
    cur = byid.get(it["id"])
    if cur is None:
        it = dict(it); it["status"] = "queued"; q.append(it); byid[it["id"]] = it; n_new += 1
    elif cur.get("status") == "queued":
        ch = False
        for k in ("at", "caption", "video_url", "image_url", "image_urls", "type", "account", "cover_offset_ms"):
            if k in it and cur.get(k) != it[k]: cur[k] = it[k]; ch = True
        n_upd += ch
if n_new or n_upd:
    json.dump(q, open(Q, "w"), indent=1, ensure_ascii=False); open(Q, "a").write("\n")
print(f"inbox: {n_new} new, {n_upd} updated")
