"""Save this run's results onto the latest queue.json from main (used when main moved during the run).
Usage: keep_status.py <local_queue.json>. Remote = ig-queue/queue.json (fresh from origin/main)."""
import json, sys
Q = "ig-queue/queue.json"
local = json.load(open(sys.argv[1])); remote = json.load(open(Q)); byid = {x["id"]: x for x in remote}
RES = ("status", "media_id", "permalink", "error", "tries", "updated")
# Fields merge_inbox.py may have changed during this run on items still queued: keep them too,
# otherwise an inbox edit (new time, new video) is lost every time main moved during the run.
EDIT = ("at", "caption", "video_url", "image_url", "image_urls", "type", "account", "cover_offset_ms")
for it in local:
    cur = byid.get(it["id"])
    if cur is None:
        remote.append(it); byid[it["id"]] = it
    elif cur.get("status") == "queued" and (it.get("status") != "queued" or it.get("tries", 0) > cur.get("tries", 0)):
        for k in RES:
            if k in it: cur[k] = it[k]
    if cur is not None and cur is not it and cur.get("status") == "queued" and it.get("status") == "queued":
        for k in EDIT:
            if k in it: cur[k] = it[k]
json.dump(remote, open(Q, "w"), indent=1, ensure_ascii=False); open(Q, "a").write("\n")
