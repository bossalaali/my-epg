"""يبني playlist.m3u من حساب Xtream (سيرفر + يوزر + باسورد) ويضيف رابط الـ EPG في أوله."""
import json, os, sys, urllib.request, urllib.parse

server = os.environ["XTREAM_SERVER"].strip().rstrip("/")
if not server.startswith("http"):
    server = "http://" + server
user = urllib.parse.quote(os.environ["XTREAM_USER"].strip(), safe="")
pw = urllib.parse.quote(os.environ["XTREAM_PASS"].strip(), safe="")
epg = os.environ["EPG_URL"]
UA = {"User-Agent": "VLC/3.0.20 LibVLC/3.0.20"}

def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()

header = f'#EXTM3U url-tvg="{epg}" x-tvg-url="{epg}"\n'

DONE = False
# 1) الطريقة الأولى: قائمة M3U الجاهزة من السيرفر
try:
    raw = get(f"{server}/get.php?username={user}&password={pw}&type=m3u_plus&output=ts").decode("utf-8", "ignore")
    if "#EXTINF" in raw:
        body = "\n".join(l for l in raw.splitlines() if not l.startswith("#EXTM3U"))
        open("playlist.m3u", "w", encoding="utf-8").write(header + body + "\n")
        print("OK (get.php)")
        print("live:", body.count("/live/"), "| movies:", body.count("/movie/"), "| series:", body.count("/series/"),
              "| other:", sum(1 for l in body.splitlines() if l.startswith("http") and not any(k in l for k in ("/live/","/movie/","/series/"))))
        DONE = True
except Exception as e:
    print("get.php failed:", type(e).__name__)

# 2) الطريقة الثانية: نبنيها من Xtream API (القنوات المباشرة)
api = f"{server}/player_api.php?username={user}&password={pw}"
if not DONE:
    cats = {c["category_id"]: c["category_name"] for c in json.loads(get(api + "&action=get_live_categories"))}
    streams = json.loads(get(api + "&action=get_live_streams"))
    out = [header.rstrip("\n")]
    for s in streams:
        name = (s.get("name") or "").replace(",", " ")
        tid = s.get("epg_channel_id") or ""
        logo = s.get("stream_icon") or ""
        grp = cats.get(s.get("category_id"), "")
        out.append(f'#EXTINF:-1 tvg-id="{tid}" tvg-name="{name}" tvg-logo="{logo}" group-title="{grp}",{name}')
        out.append(f"{server}/live/{user}/{pw}/{s['stream_id']}.ts")
    if len(out) < 3:
        sys.exit("ما رجعت قنوات من الحساب - تأكد من السيرفر واليوزر والباسورد")
    open("playlist.m3u", "w", encoding="utf-8").write("\n".join(out) + "\n")
    print(f"OK (player_api) {len(streams)} channels")


# 3) ⭐ مسلسلاتي: آخر حلقات المسلسلات المفضّلة (من favorites.txt)
import re, time
def norm(t):
    t = re.sub(r"^[A-Z]{2,4}\s*[-|:]\s*", "", t or "")      # يشيل بادئة مثل "AR - "
    t = re.sub(r"[\(\[].*?[\)\]]", "", t)                   # يشيل السنة وما بين الأقواس
    t = re.sub(r"[أإآ]", "ا", t).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", t).strip().lower()

favs = []
if os.path.exists("favorites.txt"):
    favs = [l.strip() for l in open("favorites.txt", encoding="utf-8")
            if l.strip() and not l.strip().startswith("#")]
if favs:
    api = f"{server}/player_api.php?username={user}&password={pw}"
    all_series = json.loads(get(api + "&action=get_series"))
    keep = int(os.environ.get("FAV_EPISODES", "5"))
    lines, report = [], []
    for fav in favs:
        nf = norm(fav)
        match = [x for x in all_series if norm(x.get("name")) == nf] or \
                [x for x in all_series if nf in norm(x.get("name"))]
        if not match:
            print(f"⚠️ ما لقيت: {fav}")
            report.append({"favorite": fav, "found": False})
            continue
        ser = max(match, key=lambda x: int(x.get("last_modified") or 0))
        info = json.loads(get(api + f"&action=get_series_info&series_id={ser['series_id']}"))
        eps = [e for season in (info.get("episodes") or {}).values() for e in season]
        eps.sort(key=lambda e: int(e.get("added") or 0), reverse=True)
        cover = (info.get("info") or {}).get("cover") or ser.get("cover") or ""
        latest = eps[:keep]
        for e in latest:
            added = int(e.get("added") or 0)
            day = time.strftime("%d/%m", time.gmtime(added + 3*3600)) if added else ""
            title = f'{ser["name"]} - S{e.get("season","")}E{e.get("episode_num","")} ({day})'.replace(",", " ")
            lines.append(f'#EXTINF:-1 tvg-logo="{cover}" group-title="⭐ مسلسلاتي - جديد",{title}')
            lines.append(f'{server}/series/{user}/{pw}/{e["id"]}.{e.get("container_extension","mp4")}')
        report.append({"favorite": fav, "found": True, "series": ser["name"], "cover": cover,
                       "latest": [{"season": e.get("season"), "episode": e.get("episode_num"),
                                   "title": e.get("title"), "added": int(e.get("added") or 0)} for e in latest]})
        print(f"✅ {fav} → {ser['name']} ({len(eps)} حلقة)")
    if lines:
        with open("playlist.m3u", "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    json.dump({"updated": int(time.time()), "series": report}, open("my-series.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
