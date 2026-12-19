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

api = f"{server}/player_api.php?username={user}&password={pw}"

def api_list(action):
    try:
        return json.loads(get(api + f"&action={action}")) or []
    except Exception as e:
        print(action, "failed:", type(e).__name__)
        return []

out = [header.rstrip("\n")]
movies_out = ["#EXTM3U"]
series_out = ["#EXTM3U"]

# ربط القنوات مع الـ EPG: نطابق بالـ id أو بالاسم
import re, xml.etree.ElementTree as ET
def cname(t):
    t = (t or "").lower()
    t = re.sub(r"^[^:|]{1,6}[:|]\s*", "", t)                    # بادئة مثل "AR: " أو "UK| "
    t = re.sub(r"\b(fhd|uhd|hd|sd|4k|hevc|h265|1080p?|720p?|backup|vip|\+1)\b", "", t)
    t = t.replace("bein sports", "bein").replace("sports", "").replace("sport", "")
    t = re.sub(r"[أإآ]", "ا", t).replace("ة", "ه")
    return re.sub(r"[^0-9a-z\u0600-\u06ff]+", "", t)
epg_ids, epg_names = set(), {}
try:
    g = ET.parse("guide.xml").getroot()
    for c in g.findall("channel"):
        cid = c.get("id"); epg_ids.add(cid)
        for key in [cname(d.text) for d in c.findall("display-name")] + [cname(cid.split(".")[0])]:
            if key: epg_names.setdefault(key, cid)
except Exception as e:
    print("guide.xml not loaded:", type(e).__name__)
def match_epg(tid, name):
    if tid in epg_ids: return tid
    if tid and tid + "@SD" in epg_ids: return tid + "@SD"
    return epg_names.get(cname(name)) or epg_names.get(cname((tid or "").split(".")[0])) or tid
matched = 0
diag_ok, diag_no = [], []

# 1) 📺 القنوات المباشرة (مع tvg-id عشان تربط مع الـ EPG)
cats = {c["category_id"]: c["category_name"] for c in api_list("get_live_categories")}
live = api_list("get_live_streams")
for s in live:
    name = (s.get("name") or "").replace(",", " ")
    tid = match_epg(s.get("epg_channel_id") or "", name)
    matched += tid in epg_ids
    if re.search(r"bein|mbc|osn|rotana|روتانا", name, re.I):
        (diag_ok if tid in epg_ids else diag_no).append(f"{name} [{s.get('epg_channel_id') or '-'}] -> {tid if tid in epg_ids else 'X'}")
    out.append(f'#EXTINF:-1 tvg-id="{tid}" tvg-name="{name}" '
               f'tvg-logo="{s.get("stream_icon") or ""}" group-title="{cats.get(s.get("category_id"), "")}",{name}')
    out.append(f"{server}/live/{user}/{pw}/{s['stream_id']}.ts")

# 2) 🎬 الأفلام
vcats = {c["category_id"]: c["category_name"] for c in api_list("get_vod_categories")}
vod = api_list("get_vod_streams")
for s in vod:
    name = (s.get("name") or "").replace(",", " ")
    movies_out.append(f'#EXTINF:-1 tvg-name="{name}" tvg-logo="{s.get("stream_icon") or ""}" '
               f'group-title="🎬 {vcats.get(s.get("category_id"), "")}",{name}')
    movies_out.append(f"{server}/movie/{user}/{pw}/{s['stream_id']}.{s.get('container_extension') or 'mp4'}")

# 3) 📚 المسلسلات (من القائمة الجاهزة get.php)
n_series = 0
try:
    raw = get(f"{server}/get.php?username={user}&password={pw}&type=m3u_plus&output=ts").decode("utf-8", "ignore")
    lines = raw.splitlines()
    for i, l in enumerate(lines):
        if l.startswith("#EXTINF") and i + 1 < len(lines) and "/series/" in lines[i + 1]:
            series_out.append(l); series_out.append(lines[i + 1]); n_series += 1
except Exception as e:
    print("get.php failed:", type(e).__name__)

if len(out) < 3 and len(movies_out) < 3 and len(series_out) < 3:
    sys.exit("ما رجع شي من الحساب - تأكد من السيرفر واليوزر والباسورد")
open("playlist.m3u", "w", encoding="utf-8").write("\n".join(out) + "\n")
open("movies.m3u", "w", encoding="utf-8").write("\n".join(movies_out) + "\n")
open("series.m3u", "w", encoding="utf-8").write("\n".join(series_out) + "\n")
mb = lambda f: round(os.path.getsize(f) / 1048576, 1)
print(f"EPG matched channels: {matched} of {len(live)}")
print("=== MATCHED sample ==="); print("\n".join(diag_ok[:40]))
print("=== NOT MATCHED sample ==="); print("\n".join(diag_no[:120]))
print(f"live: {len(live)} | movies: {len(vod)} | series episodes: {n_series}")
print(f"sizes MB -> playlist: {mb('playlist.m3u')} | movies: {mb('movies.m3u')} | series: {mb('series.m3u')}")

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
    with open("my-series.m3u", "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n" + ("\n".join(lines) + "\n" if lines else ""))
    json.dump({"updated": int(time.time()), "series": report}, open("my-series.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
