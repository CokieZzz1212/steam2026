# -*- coding: utf-8 -*-
"""
Steam 年度回顾数据解析器
输入：Steam Replay 分享链接（短链 s.team/y26/xxx）
输出：标准化后的可视化数据 JSON
【修改】移除curl依赖，全部使用requests
"""
import re
import json
import html
import time
from datetime import datetime, timezone
import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "schinese,zh-CN;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
}
CDN = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps"
MONTHS_CN = ["1月", "2月", "3月", "4月", "5月", "6月",
             "7月", "8月", "9月", "10月", "11月", "12月"]


class ReplayError(Exception):
    """确定性错误（链接无效、需登录等），不重试"""
    pass


class RetryableError(Exception):
    """临时性错误（Steam 502/超时等），可重试"""
    pass


def normalize_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise ReplayError("请输入 Steam 年度回顾分享链接")
    m = re.search(r"https?://[^\s]+", raw)
    if m:
        raw = m.group(0).rstrip("),.，。;；")
    raw = html.unescape(raw)
    if not raw.startswith("http"):
        raise ReplayError("链接格式不正确，需要以 http(s):// 开头")
    host = re.sub(r"^https?://", "", raw).split("/")[0].lower()
    allowed = ("s.team", "steampowered.com", "steamcommunity.com", "steamcdn-a.akamaihd.net")
    if not any(host == h or host.endswith("." + h) for h in allowed):
        raise ReplayError("这不是 Steam 的链接，请粘贴 s.team 或 store.steampowered.com 的分享链接")
    return raw


def _fetch_once(url: str) -> str:
    """纯requests实现，不再调用curl"""
    sess = requests.Session()
    try:
        resp = sess.get(
            url,
            headers=HEADERS,
            allow_redirects=True,
            timeout=50
        )
    except requests.exceptions.RequestException as e:
        raise RetryableError(f"网络请求异常 {str(e)}")

    final_url = resp.url
    code = str(resp.status_code)

    if "/login" in final_url.lower():
        raise ReplayError(
            "这个链接需要登录才能查看。请在 Steam 里把年度回顾设置为「公开」后重新生成分享链接。"
        )
    if code in ("429", "500", "502", "503", "504"):
        raise RetryableError(f"Steam 暂时无法响应（HTTP {code}）")
    if code != "200":
        raise ReplayError(f"获取页面失败（HTTP {code}），请检查链接是否正确")
    if "valve-ssr-data" not in resp.text:
        raise RetryableError("页面未返回年度回顾数据")
    return resp.text


def fetch_replay_page(url: str) -> str:
    last = None
    for attempt in range(5):
        try:
            return _fetch_once(url)
        except ReplayError:
            raise
        except RetryableError as e:
            last = e
            if attempt < 4:
                time.sleep(2 + attempt * 2)
        except Exception as e:
            last = e
            if attempt < 4:
                time.sleep(2 + attempt * 2)
    raise ReplayError(f"多次尝试后仍无法获取数据：{last}。Steam 可能暂时繁忙，请稍后再试。")


def parse_ssr(html_text: str) -> dict:
    m = re.search(r'<script type="application/json" id="valve-ssr-data"[^>]*>(.*?)</script>',
                  html_text, re.S)
    if not m:
        raise ReplayError("页面中未找到年度回顾数据，可能是链接已失效或年份无回顾")
    try:
        ssr = json.loads(m.group(1))
    except json.JSONDecodeError:
        raise ReplayError("页面数据解析失败（SSR JSON 损坏）")
    qd = (ssr.get("renderContext") or {}).get("queryData")
    if not qd:
        raise ReplayError("页面中未找到年度回顾查询数据")
    try:
        query = json.loads(qd) if isinstance(qd, str) else qd
    except json.JSONDecodeError:
        raise ReplayError("查询数据解析失败")
    return query


def build_app_index(queries: list) -> dict:
    index = {}
    for q in queries:
        k = q.get("queryKey", [])
        if not isinstance(k, list) or len(k) < 3:
            continue
        if k[0] == "StoreItem" and k[2] == "default_info":
            d = q.get("state", {}).get("data") or {}
            appid = d.get("appid")
            if appid:
                index.setdefault(str(appid), {})["name"] = d.get("name")
    return index


def header_url(appid) -> str:
    return f"{CDN}/{appid}/header.jpg"


def seconds_to_hours(sec) -> float:
    return round((sec or 0) / 3600, 1)


def pct(x100) -> float:
    return round((x100 or 0) / 100, 1)


def parse_replay(url: str) -> dict:
    url = normalize_url(url)
    t0 = time.time()
    page = fetch_replay_page(url)
    query = parse_ssr(page)
    queries = query.get("queries", [])
    yir = None
    for q in queries:
        if q.get("queryKey", [])[:2] == ["YIR", "Get"]:
            yir = q.get("state", {}).get("data")
            break
    if not yir or yir.get("eResult") not in (1, None):
        raise ReplayError("这个链接不包含可展示的年度回顾数据（可能未生成该年份的回顾）")
    stats = yir.get("stats", {})
    ps = stats.get("playtime_stats", {})
    app_index = build_app_index(queries)
    persona = {}
    for q in queries:
        if q.get("queryKey", [])[:1] == ["avatarandpersonas"]:
            persona = q.get("state", {}).get("data") or {}
            break
    steamid = str(persona.get("steamid") or stats.get("account_id") or "")
    total = ps.get("total_stats", {})
    total_seconds = sum(m.get("stats", {}).get("total_playtime_seconds", 0)
                        for m in ps.get("months", []))
    summary_stats = ps.get("summary_stats", {})
    by_numbers = ps.get("by_numbers", {})
    prev = yir.get("previous_year_summary", {})
    overview = {
        "year": stats.get("year"),
        "steamid": steamid,
        "persona_name": persona.get("persona_name") or f"玩家 {steamid[-6:]}",
        "avatar_url": persona.get("avatar_url") or "",
        "total_hours": seconds_to_hours(total_seconds),
        "total_sessions": total.get("total_sessions", 0),
        "games_played": len(ps.get("game_summary", [])),
        "total_achievements": summary_stats.get("total_achievements", 0),
        "rare_achievements": summary_stats.get("total_rare_achievements", 0),
        "games_with_achievements": summary_stats.get("total_games_with_achievements", 0),
    }
    months = []
    for m in ps.get("months", []):
        ts = m.get("rtime_month", 0)
        try:
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            midx = dt.month - 1
        except Exception:
            midx = 0
        st = m.get("stats", {})
        months.append({
            "month": MONTHS_CN[midx] if 0 <= midx < 12 else str(midx + 1),
            "hours": seconds_to_hours(st.get("total_playtime_seconds", 0)),
            "sessions": st.get("total_sessions", 0),
        })
    games = []
    for g in ps.get("games", []):
        appid = str(g.get("appid", ""))
        st = g.get("stats", {})
        info = app_index.get(appid, {})
        games.append({
            "appid": appid,
            "name": info.get("name") or f"App {appid}",
            "header": header_url(appid),
            "hours_pct": pct(st.get("total_playtime_percentagex100", 0)),
            "sessions": st.get("total_sessions", 0),
        })
    games.sort(key=lambda x: x["hours_pct"], reverse=True)
    platforms = [
        {"name": "Windows", "value": pct(total.get("windows_playtime_percentagex100", 0))},
        {"name": "Steam Deck", "value": pct(total.get("deck_playtime_percentagex100", 0))},
        {"name": "手柄", "value": pct(total.get("controller_playtime_percentagex100", 0))},
        {"name": "VR", "value": pct(total.get("vr_playtime_percentagex100", 0))},
    ]
    platforms = [p for p in platforms if p["value"] > 0]
    tag_names = {}
    for q in queries:
        if q.get("queryKey", [])[:1] == ["LocalizedTagNames"]:
            tag_names = q.get("state", {}).get("data") or {}
            break
    tag_stats = (ps.get("tag_stats") or {}).get("stats", [])
    raw_tags = []
    for t in tag_stats:
        raw_tags.append({
            "name": tag_names.get(str(t.get("tag_id")), f"标签 {t.get('tag_id')}"),
            "weight": round(t.get("tag_weight", 0), 1),
        })
    raw_tags.sort(key=lambda x: x["weight"], reverse=True)
    tags = raw_tags[:6]
    dist = yir.get("distribution", {})
    release_dist = [
        {"name": "今年新作", "value": dist.get("new_releases", 0)},
        {"name": "近7年作品", "value": dist.get("recent_releases", 0)},
        {"name": "经典老游戏", "value": dist.get("classic_releases", 0)},
    ]
    comparison = [
        {"name": "玩过的游戏", "you": overview["games_played"],
         "avg": by_numbers.get("games_played_avg", 0), "unit": "款",
         "pct": by_numbers.get("games_played_pct", 0)},
        {"name": "解锁成就", "you": overview["total_achievements"],
         "avg": by_numbers.get("achievements_avg", 0), "unit": "个",
         "pct": by_numbers.get("achievements_pct", 0)},
    ]
    social = [
        {"label": "新增好友", "value": by_numbers.get("friends_added", 0)},
        {"label": "送出礼物", "value": by_numbers.get("gifts_sent", 0)},
        {"label": "撰写评测", "value": by_numbers.get("written_reviews", 0)},
        {"label": "获得徽章", "value": by_numbers.get("badges_earned", 0)},
        {"label": "分享截图", "value": by_numbers.get("screenshots_shared", 0)},
        {"label": "创意工坊订阅", "value": by_numbers.get("workshop_subscriptions", 0)},
    ]
    year_compare = {
        "prev_games": prev.get("games_played", 0),
        "cur_games": overview["games_played"],
        "prev_achievements": prev.get("unlocked_achievements", 0),
        "cur_achievements": overview["total_achievements"],
    }
    return {
        "ok": True,
        "source_url": url,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "parse_seconds": round(time.time() - t0, 2),
        "overview": overview,
        "months": months,
        "games": games,
        "platforms": platforms,
        "tags": tags,
        "release_dist": release_dist,
        "comparison": comparison,
        "social": social,
        "year_compare": year_compare,
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python parser.py <分享链接>")
        sys.exit(1)
    result = parse_replay(sys.argv[1])
    print(json.dumps(result, ensure_ascii=False, indent=2))
