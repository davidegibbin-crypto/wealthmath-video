"""Replies to comments under OUR Instagram posts (official Graph API, @wealthmath.it and @mywealthmath).
1) Sends the replies listed in replies.json (read from the Claude branch) that were not sent yet.
2) Saves the open comments (not written by us, with no reply from us) of the last 30 days to
   ig-comments/open-<account>.json, so Claude can write the next replies.
Log of sent replies: ig-comments/sent.json (comment_id -> {reply_id, at}). Never replies twice to the same comment.
Run by .github/workflows/ig-comments.yml."""
import json, os, sys, datetime, urllib.request, urllib.parse

API = "https://graph.facebook.com/v23.0"
ACCOUNTS = {"it": (os.environ.get("IG_TOKEN_IT", ""), "17841480346360482", "wealthmath.it"),
            "en": (os.environ.get("IG_TOKEN", ""), "17841467819285817", "mywealthmath")}
D = os.path.dirname(__file__)
SENT = os.path.join(D, "sent.json")
MAX_PER_RUN = 8  # never in bulk

def call(method, path, token, **params):
    params["access_token"] = token
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    req = urllib.request.Request(url + "?" + data.decode()) if method == "GET" else urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode()[:300]}")

def load(p, default):
    try: return json.load(open(p))
    except Exception: return default

def send(replies, sent):
    n = 0
    for r in replies if isinstance(replies, list) else []:
        cid, text, acc = str(r.get("comment_id", "")), (r.get("text") or "").strip(), r.get("account", "it")
        if not cid or not text or cid in sent or acc not in ACCOUNTS or n >= MAX_PER_RUN: continue
        tok = ACCOUNTS[acc][0]
        if not tok: continue
        try:
            rid = call("POST", f"{cid}/replies", tok, message=text[:2000])["id"]
            sent[cid] = {"reply_id": rid, "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "text": text}
            print("replied", cid, rid)
        except Exception as e:
            print("reply error", cid, str(e)[:200])
            sent[cid] = {"error": str(e)[:200]} if "does not exist" in str(e) else sent.get(cid)
            if sent[cid] is None: del sent[cid]
        n += 1

def open_comments(acc, sent):
    tok, ig, me = ACCOUNTS[acc]
    if not tok: return None
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)
    out = []
    media = call("GET", f"{ig}/media", tok, fields="id,caption,permalink,timestamp,comments_count", limit="50").get("data", [])
    for m in media:
        if datetime.datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00")) < since: continue
        if not m.get("comments_count"): continue
        cs = call("GET", f"{m['id']}/comments", tok, fields="id,text,username,timestamp,replies{id,username,text}", limit="50").get("data", [])
        for c in cs:
            if c.get("username") == me or c["id"] in sent: continue
            if any(x.get("username") == me for x in (c.get("replies") or {}).get("data", [])): continue
            out.append({"comment_id": c["id"], "account": acc, "user": c.get("username"), "text": c.get("text"),
                        "at": c.get("timestamp"), "post": m.get("permalink"), "caption": (m.get("caption") or "")[:160]})
    return out

def main():
    sent = load(SENT, {})
    send(load(sys.argv[1] if len(sys.argv) > 1 else "/tmp/replies.json", []), sent)
    json.dump(sent, open(SENT, "w"), indent=1, ensure_ascii=False)
    for acc in ACCOUNTS:
        try:
            o = open_comments(acc, sent)
        except Exception as e:
            print(acc, "read error", str(e)[:200]); continue
        if o is None: continue
        json.dump({"checked": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "open": o},
                  open(os.path.join(D, f"open-{acc}.json"), "w"), indent=1, ensure_ascii=False)
        print(acc, len(o), "open comments")

if __name__ == "__main__":
    main()
