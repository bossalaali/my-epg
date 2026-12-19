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

# 1) الطريقة الأولى: قائمة M3U الجاهزة من السيرفر
try:
    raw = get(f"{server}/get.php?username={user}&password={pw}&type=m3u_plus&output=ts").decode("utf-8", "ignore")
    if "#EXTINF" in raw:
        body = "\n".join(l for l in raw.splitlines() if not l.startswith("#EXTM3U"))
        open("playlist.m3u", "w", encoding="utf-8").write(header + body + "\n")
        print("OK (get.php)")
        sys.exit(0)
except Exception as e:
    print("get.php failed:", type(e).__name__)

# 2) الطريقة الثانية: نبنيها من Xtream API (القنوات المباشرة)
api = f"{server}/player_api.php?username={user}&password={pw}"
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
