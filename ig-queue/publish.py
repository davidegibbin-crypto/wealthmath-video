"""Instagram Reels queue (free, official Instagram API with Instagram Login).
Reads ig-queue/queue.json, publishes every item whose "at" time has passed and status is "queued",
then writes status/media id back. Run by .github/workflows/ig-queue.yml every 15 minutes.
Item: {"id": "...", "type": "reel"|"story"|"post"|"carousel", "video_url" (or "image_url", or "image_urls" for carousel): "https://raw.githubusercontent.com/...", "caption": "...",
       "at": "2026-12-16T01:30:00+01:00", "status": "queued"}
Secrets: IG_TOKEN (system user token, Meta app WealthMath Publisher, portfolio WealthMath)."""
import json, os, sys, time, urllib.request, urllib.parse, datetime

API = "https://graph.facebook.com/v23.0"
TOKEN = os.environ.get("IG_TOKEN", "")  # system user token of app WealthMath Publisher (never expires)
IG = os.environ.get("IG_USER_ID", "17841467819285817")  # @mywealthmath
# Second account: Italian channel @wealthmath.it (item "account": "it"), own token in secret IG_TOKEN_IT.
ACCOUNTS = {"en": (TOKEN, IG), "it": (os.environ.get("IG_TOKEN_IT", ""), os.environ.get("IG_USER_ID_IT", "17841480346360482"))}
Q = os.path.join(os.path.dirname(__file__), "queue.json")

def call(method, path, token=None, **params):
    params["access_token"] = token or TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(url + "?" + data.decode())
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode()[:400]}")

def publish(item):
    tok, ig = ACCOUNTS[item.get("account", "en")]
    if not tok: raise RuntimeError(f"no token for account {item.get('account')}")
    kind = item.get("type", "reel")
    if kind == "carousel":
        kids = []
        for u in item["image_urls"]:
            k = call("POST", f"{ig}/media", tok, image_url=u, is_carousel_item="true")["id"]
            kids.append(k)
        p = {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": item.get("caption", "")}
    elif item.get("image_url"):
        p = {"image_url": item["image_url"]}
        if kind == "story": p["media_type"] = "STORIES"
        else: p["caption"] = item.get("caption", "")
    else:
        p = {"video_url": item["video_url"]}
        if kind == "story": p["media_type"] = "STORIES"
        else: p.update(media_type="REELS", caption=item.get("caption", ""), share_to_feed="true")
        if item.get("cover_offset_ms") is not None: p["thumb_offset"] = str(item["cover_offset_ms"])
    # AI info label (Meta, from 2/12/2026 unlabeled realistic AI content is not recommended): our voices are synthetic.
    # is_ai_generated on the container (carousel: parent only; not for stories). If the API rejects it, publish without.
    if kind != "story" and item.get("ai", True): p["is_ai_generated"] = "true"
    try:
        c = call("POST", f"{ig}/media", tok, **p)["id"]
    except RuntimeError as e:
        if "is_ai_generated" not in p: raise
        print("is_ai_generated rejected, retrying without:", str(e)[:200]); p.pop("is_ai_generated")
        c = call("POST", f"{ig}/media", tok, **p)["id"]
    for _ in range(60):
        st = call("GET", c, tok, fields="status_code,status").get("status_code")
        if st == "FINISHED": break
        if st in ("ERROR", "EXPIRED"): raise RuntimeError(f"container {c} {st}")
        time.sleep(10)
    else: raise RuntimeError(f"container {c} not ready")
    m = call("POST", f"{ig}/media_publish", tok, creation_id=c)["id"]
    link = call("GET", m, tok, fields="permalink").get("permalink", "")
    return m, link

def main():
    q = json.load(open(Q))
    if not TOKEN:
        print("IG_TOKEN not set: nothing published"); return
    now = datetime.datetime.now(datetime.timezone.utc); changed = False
    for it in q:
        if it.get("status") != "queued": continue
        if datetime.datetime.fromisoformat(it["at"]) > now: continue
        try:
            it["media_id"], it["permalink"] = publish(it); it["status"] = "published"
        except Exception as e:
            it["tries"] = it.get("tries", 0) + 1; it["error"] = str(e)[:300]
            if it["tries"] >= 3: it["status"] = "error"
        it["updated"] = now.isoformat(timespec="seconds"); changed = True
        print(it["id"], it["status"], it.get("permalink") or it.get("error"))
    if changed: json.dump(q, open(Q, "w"), indent=1, ensure_ascii=False)
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        for k, (tok, ig) in ACCOUNTS.items():
            if tok: print(k, call("GET", ig, tok, fields="username,media_count"))
            else: print(k, "no token")
    if len(sys.argv) > 1 and sys.argv[1] == "accounts":  # which IG accounts this token can reach
        for path, f in (("me", "id,name"), ("me/accounts", "name,instagram_business_account{id,username}"),
                        ("me/businesses", "id,name,owned_instagram_accounts{id,username},instagram_accounts{id,username}")):
            try: print(path, json.dumps(call("GET", path, fields=f)))
            except Exception as e: print(path, "ERR", e)

if __name__ == "__main__": main()
