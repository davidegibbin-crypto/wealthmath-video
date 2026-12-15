"""Print seconds to sleep before the next loop pass (max 600), or nothing if no queued item is due before END (unix time)."""
import json, sys, time, datetime
end = float(sys.argv[1]); now = time.time()
due = [datetime.datetime.fromisoformat(x["at"]).timestamp() for x in json.load(open("ig-queue/queue.json")) if x.get("status") == "queued"]
nxt = [t for t in due if t <= end]
if nxt: print(int(max(30, min(600, min(nxt) - now + 5))))
