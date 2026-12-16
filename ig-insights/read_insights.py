"""Reads Instagram Insights for @mywealthmath (en) and @wealthmath.it (it) with the official Graph API
(same tokens as ig-queue) and prints one JSON object. The workflow encrypts it with pub.pem before it
leaves the runner, so the numbers are readable only by the dashboard routine that holds the private key."""
import json, os, time, urllib.request, urllib.parse

APIS = ["https://graph.facebook.com/v23.0", "https://graph.instagram.com/v23.0"]
API = APIS[0]
ACCOUNTS = {
    "en": (os.environ.get("IG_TOKEN", ""), os.environ.get("IG_USER_ID", "17841467819285817")),
    "it": (os.environ.get("IG_TOKEN_IT", ""), os.environ.get("IG_USER_ID_IT", "17841480346360482")),
}


def get(path, token, api=None, **params):
    params["access_token"] = token
    url = f"{api or API}/{path}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode()[:300]}")


def metric_values(data):
    out = {}
    for m in data.get("data", []):
        v = m.get("values", [{}])[0].get("value") if m.get("values") else m.get("total_value", {}).get("value")
        out[m["name"]] = v
    return out


def permissions(token):
    out = {}
    for api in APIS:
        try:
            d = get("me/permissions", token, api=api)
            out[api.split("/")[2]] = [p["permission"] for p in d.get("data", []) if p.get("status") == "granted"]
        except RuntimeError as e:
            out[api.split("/")[2]] = "err " + str(e)[:120]
    return out


def pick_api(token, ig):
    """Use the host where media insights work for this token (Facebook-login or Instagram-login token)."""
    global API
    for api in APIS:
        try:
            first = get(f"{ig}/media", token, api=api, fields="id", limit=1).get("data", [])
            if first:
                get(f"{first[0]['id']}/insights", token, api=api, metric="views")
            API = api
            return api
        except RuntimeError:
            continue
    API = APIS[0]
    return None


def account(token, ig):
    res = {"errors": [], "permissions": permissions(token), "api": pick_api(token, ig)}
    prof = get(ig, token, fields="username,followers_count,media_count")
    res.update(username=prof.get("username"), followers=prof.get("followers_count"), mediaCount=prof.get("media_count"))
    media, url_args = [], dict(fields="id,caption,timestamp,media_product_type,media_type,permalink", limit=50)
    page = get(f"{ig}/media", token, **url_args)
    while True:
        media += page.get("data", [])
        nxt = page.get("paging", {}).get("cursors", {}).get("after")
        if not page.get("paging", {}).get("next") or len(media) >= 300:
            break
        page = get(f"{ig}/media", token, after=nxt, **url_args)
    items = []
    for m in media:
        it = {"id": m["id"], "t": m.get("timestamp"), "type": m.get("media_product_type"),
              "cap": (m.get("caption") or "")[:60], "link": m.get("permalink")}
        try:
            it.update(metric_values(get(f"{m['id']}/insights", token, metric="views,reach,likes,comments,saved,shares")))
        except RuntimeError as e:
            it["err"] = str(e)[:160]
        items.append(it)
    res["media"] = items
    res["views"] = sum((i.get("views") or 0) for i in items)
    try:
        acc = get(f"{ig}/insights", token, metric="views,reach,profile_views,follower_count",
                  period="day", metric_type="total_value",
                  since=int(time.time()) - 28 * 86400, until=int(time.time()))
        res["account28d"] = metric_values(acc)
    except RuntimeError as e:
        res["errors"].append("account insights: " + str(e)[:200])
    return res


def main():
    out = {"readAt": int(time.time() * 1000)}
    for k, (tok, ig) in ACCOUNTS.items():
        if not tok:
            out[k] = {"errors": ["token missing"]}
            continue
        try:
            out[k] = account(tok, ig)
        except RuntimeError as e:
            out[k] = {"errors": [str(e)[:300]]}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
