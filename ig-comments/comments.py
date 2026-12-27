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
# Keyword comments (Davide/riunione italiana 20/12): who comments the word gets the link in a private reply
# (Instagram "private reply" to a comment, 1 per comment, within 7 days) + a short public reply.
# If the private reply is not allowed, the public reply carries the short link instead.
KEYWORDS = {
    "it": {
        # Davide 27/12: the link goes ONLY in a DM (not clickable in a comment). The public reply never has a link.
        # If the API private reply fails, Claude sends the DM by hand from Instagram Direct in the hourly round
        # (entries in sent.json with "dm_error" + "user").
        "BUDGET": {
            "dm": "Eccolo 🎁 Il foglio gratis della regola 50/30/20: metti lo stipendio e vedi quanto spendere e quanto mettere da parte 👉 mywealthmath.com/it/dm-budget Se ti va, dimmi come ti trovi!",
            "public_ok": "Ti ho scritto in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
            "public_fallback": "Ti scrivo in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
        },
        "PENSIONE": {
            "dm": "Eccolo 🎁 Il calcolo gratis della tua pensione: muovi 4 cursori e vedi subito quanto prenderai al mese 👉 mywealthmath.com/it/dm-pensione Se ti va, scrivimi che numero ti esce!",
            "public_ok": "Ti ho scritto in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
            "public_fallback": "Ti scrivo in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
        },
        "PENSIONI": "PENSIONE",
        "PAC": {
            "dm": "Eccolo 🎁 Il calcolo gratis: scegli quanto metti da parte al mese e vedi quando arrivi a 100.000 € 👉 mywealthmath.com/it/dm-pac Se ti va, scrivimi in quanti anni ci arrivi!",
            "public_ok": "Ti ho scritto in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
            "public_fallback": "Ti scrivo in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
        },
        # Reel ISEE it95 (2/1). Text approved by Davide 27/12. Free calculator only, no product.
        "ISEE": {
            "dm": "Eccolo 🎁 Il calcolo gratis del tuo ISEE, senza email: inserisci redditi e patrimonio della famiglia e vedi subito una stima 👉 mywealthmath.com/it/dm-isee\nÈ una stima: l'ISEE ufficiale lo fai gratis con l'INPS o al CAF.",
            "public_ok": "Ti ho scritto in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
            "public_fallback": "Ti scrivo in DM 🎁 Se non lo vedi, guarda tra le richieste di messaggi.",
        },
    },
}
_PAGE = {}

def page_token(acc):
    """Page id + page token of the Facebook Page linked to the IG account (needed for private replies)."""
    if acc in _PAGE: return _PAGE[acc]
    tok, ig, _ = ACCOUNTS[acc]
    _PAGE[acc] = None
    try:
        for pg in call("GET", "me/accounts", tok, fields="id,access_token,instagram_business_account", limit="50").get("data", []):
            if (pg.get("instagram_business_account") or {}).get("id") == ig:
                _PAGE[acc] = (pg["id"], pg["access_token"]); break
    except Exception as e:
        print(acc, "page token error", str(e)[:200])
    return _PAGE[acc]

def private_reply(acc, cid, text):
    pt = page_token(acc)
    if not pt: raise RuntimeError("no page token")
    pid, ptok = pt
    return call("POST", f"{pid}/messages", ptok, recipient=json.dumps({"comment_id": cid}),
                message=json.dumps({"text": text}))

def keyword_of(acc, text):
    words = "".join(ch if ch.isalnum() else " " for ch in (text or "").upper()).split()
    if not words or len(words) > 4: return None  # only short "BUDGET" style comments, not discussions
    kw = KEYWORDS.get(acc, {})
    for k in kw:
        if k in words: return kw[k] if isinstance(kw[k], str) else k
    return None

def handle_keywords(acc, comments, sent):
    """Auto-answers open comments that contain a keyword. Returns the ids handled."""
    done, n = set(), 0
    tok = ACCOUNTS[acc][0]
    for c in comments:
        k = keyword_of(acc, c.get("text"))
        if not k or n >= MAX_PER_RUN: continue
        cfg, cid = KEYWORDS[acc][k], c["comment_id"]
        rec = {"at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "keyword": k, "user": c.get("user")}
        try:
            r = private_reply(acc, cid, cfg["dm"]); rec["dm"] = r.get("message_id") or r.get("id") or "ok"
            pub = cfg["public_ok"]
        except Exception as e:
            print(acc, "private reply error", cid, str(e)[:200]); rec["dm_error"] = str(e)[:200]
            pub = cfg["public_fallback"]
        try:
            rec["reply_id"] = call("POST", f"{cid}/replies", tok, message=pub)["id"]; rec["text"] = pub
        except Exception as e:
            print(acc, "keyword public reply error", cid, str(e)[:200]); rec["error"] = str(e)[:200]
        sent[cid] = rec; done.add(cid); n += 1
        print(acc, "keyword", k, cid, "dm" if "dm" in rec else "public only")
    return done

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
        key = str(r.get("key") or cid)  # "key" lets Claude send a NEW reply to an already answered comment (e.g. after deleting a wrong one)
        if not cid or not text or key in sent or acc not in ACCOUNTS or n >= MAX_PER_RUN: continue
        tok = ACCOUNTS[acc][0]
        if not tok: continue
        try:
            rid = call("POST", f"{cid}/replies", tok, message=text[:2000])["id"]
            sent[key] = {"reply_id": rid, "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "text": text}
            print("replied", cid, rid)
        except Exception as e:
            print("reply error", cid, str(e)[:200])
            sent[key] = {"error": str(e)[:200]} if "does not exist" in str(e) else sent.get(key)
            if sent[key] is None: del sent[key]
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
        if os.environ.get("IG_DEBUG"): print(acc, m.get("permalink"), m.get("comments_count"), [(c.get("username"), (c.get("text") or "")[:20]) for c in cs])
        for c in cs:
            if c.get("username") == me or c["id"] in sent: continue
            if any(x.get("username") == me for x in (c.get("replies") or {}).get("data", [])): continue
            out.append({"comment_id": c["id"], "account": acc, "user": c.get("username"), "text": c.get("text"),
                        "at": c.get("timestamp"), "post": m.get("permalink"), "caption": (m.get("caption") or "")[:160]})
    return out

def main():
    sent = load(SENT, {})
    if os.environ.get("IG_DEBUG"):
        for acc in KEYWORDS:
            pt = page_token(acc)
            print(acc, "page token:", "ok page " + pt[0] if pt else "missing")
            try:
                print(acc, "token perms:", [p["permission"] for p in call("GET", "me/permissions", ACCOUNTS[acc][0]).get("data", []) if p.get("status") == "granted"])
            except Exception as e:
                print(acc, "perms error", str(e)[:200])
    send(load(sys.argv[1] if len(sys.argv) > 1 else "/tmp/replies.json", []), sent)
    json.dump(sent, open(SENT, "w"), indent=1, ensure_ascii=False)
    for acc in ACCOUNTS:
        try:
            o = open_comments(acc, sent)
        except Exception as e:
            print(acc, "read error", str(e)[:200]); continue
        if o is None: continue
        if KEYWORDS.get(acc):
            done = handle_keywords(acc, o, sent)
            if done:
                o = [c for c in o if c["comment_id"] not in done]
                json.dump(sent, open(SENT, "w"), indent=1, ensure_ascii=False)
        json.dump({"checked": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "open": o},
                  open(os.path.join(D, f"open-{acc}.json"), "w"), indent=1, ensure_ascii=False)
        print(acc, len(o), "open comments")

if __name__ == "__main__":
    main()
