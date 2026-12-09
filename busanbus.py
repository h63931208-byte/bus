import base64
from concurrent.futures import ThreadPoolExecutor
import html
import io
import json
import math
import re
import threading
import time
from collections import deque
from datetime import datetime
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import quote

import pandas as pd
import pydeck as pdk
import requests
import streamlit as st
from PIL import Image, ImageDraw
from streamlit_geolocation import streamlit_geolocation
from streamlit_local_storage import LocalStorage

st.set_page_config(page_title="부산 버스정보시스템 (Busan BIMS v2.0)", layout="wide")

Record = dict[str, Any]

DEFAULT_BASE_URL = "https://apis.data.go.kr/6260000/BusanBIMS"

PAGE_HOME = "홈"
PAGE_STOP = "정류장"
PAGE_ROUTE = "노선"
PAGES = [PAGE_HOME, PAGE_STOP, PAGE_ROUTE]
STOP_QUERY_KEY = "stop_query"
ROUTE_QUERY_KEY = "route_query"

ARRIVAL_BY_STOP_ID = "정류장 ID"
ARRIVAL_BY_ARS = "ARS 번호"

FAVORITES_STORAGE_KEY = "busanbus_favorites_v1"
STOP_FAVORITE = ("fav_stops", "bstopid")
ROUTE_FAVORITE = ("fav_routes", "lineid")

FAVORITE_HINT = "즐겨찾기를 추가하여 더 편리하게 이용해보세요!"

RED_RGBA = (239, 68, 68, 245)
GREEN_RGBA = (34, 197, 94, 245)

SAMPLE_STOPS: list[Record] = [
    {"bstopid": "505780000", "bstopnm": "부산시청", "arsno": "13708", "gpsx": 129.07691415917, "gpsy": 35.179937855685, "stoptype": "일반"},
    {"bstopid": "175090301", "bstopnm": "부곡4동주민센터(온천장역)", "arsno": "11106", "gpsx": 129.0886784, "gpsy": 35.2207808, "stoptype": "일반"},
    {"bstopid": "192120101", "bstopnm": "서면역", "arsno": "05501", "gpsx": 129.0591, "gpsy": 35.1578, "stoptype": "일반"},
]

SAMPLE_ROUTES: list[Record] = [
    {
        "lineid": "5200179000",
        "buslinenum": "179",
        "bustype": "일반버스",
        "startpoint": "회동동",
        "endpoint": "국제백양",
        "firsttime": "04:55",
        "endtime": "23:05",
        "headway": "5-6",
    },
    {
        "lineid": "5201010000",
        "buslinenum": "1010",
        "bustype": "급행버스",
        "startpoint": "기장군",
        "endpoint": "서면",
        "firsttime": "05:00",
        "endtime": "22:50",
        "headway": "10-15",
    },
]

SAMPLE_ARRIVALS_BY_STOP: dict[str, list[Record]] = {
    "505780000": [
        {
            "lineid": "5201010000",
            "lineno": "1010",
            "bustype": "급행버스",
            "nodenm": "부산시청",
            "bstopidx": "53",
            "carno1": "5217",
            "min1": "5",
            "station1": "2",
            "lowplate1": "0",
            "seat1": "-1",
            "carno2": "5201",
            "min2": "운행대기",
            "station2": "5",
            "lowplate2": "0",
            "seat2": "-1",
        },
        {
            "lineid": "5200179000",
            "lineno": "179",
            "bustype": "일반버스",
            "nodenm": "부산시청",
            "bstopidx": "28",
            "carno1": "2938",
            "min1": "3",
            "station1": "1",
            "lowplate1": "1",
            "seat1": "-1",
            "carno2": "2775",
            "min2": "8",
            "station2": "4",
            "lowplate2": "0",
            "seat2": "-1",
        },
    ],
    "175090301": [
        {
            "lineid": "5200179000",
            "lineno": "179",
            "bustype": "일반버스",
            "nodenm": "부곡4동주민센터(온천장역)",
            "bstopidx": "14",
            "carno1": "2758",
            "min1": "2",
            "station1": "1",
            "lowplate1": "1",
            "seat1": "-1",
            "carno2": "2810",
            "min2": "7",
            "station2": "3",
            "lowplate2": "0",
            "seat2": "-1",
        }
    ],
    "192120101": [
        {
            "lineid": "5201010000",
            "lineno": "1010",
            "bustype": "급행버스",
            "nodenm": "서면역",
            "bstopidx": "31",
            "carno1": "5217",
            "min1": "6",
            "station1": "3",
            "lowplate1": "0",
            "seat1": "-1",
            "carno2": "",
            "min2": "",
            "station2": "",
            "lowplate2": "",
            "seat2": "",
        }
    ],
}

SAMPLE_LINE_STATIONS_AND_BUSES: dict[str, list[Record]] = {
    "5200179000": [
        {"bstopidx": 14, "bstopnm": "부곡4동주민센터(온천장역)", "arsno": "11106", "nodeid": "175090301", "nodekn": "3", "rpoint": "0", "lat": 35.2207808, "lon": 129.0886784, "carno": "70자2758", "direction": "1", "gpsym": "174503", "lowplate": "1"},
        {"bstopidx": 28, "bstopnm": "부산시청", "arsno": "13708", "nodeid": "505780000", "nodekn": "3", "rpoint": "0", "lat": 35.179937855685, "lon": 129.07691415917, "carno": "", "direction": "", "gpsym": "", "lowplate": ""},
        {"bstopidx": 35, "bstopnm": "서면역", "arsno": "05501", "nodeid": "192120101", "nodekn": "3", "rpoint": "0", "lat": 35.1578, "lon": 129.0591, "carno": "70자2938", "direction": "1", "gpsym": "174510", "lowplate": "0"},
    ],
    "5201010000": [
        {"bstopidx": 31, "bstopnm": "서면역", "arsno": "05501", "nodeid": "192120101", "nodekn": "3", "rpoint": "0", "lat": 35.1578, "lon": 129.0591, "carno": "", "direction": "", "gpsym": "", "lowplate": ""},
        {"bstopidx": 53, "bstopnm": "부산시청", "arsno": "13708", "nodeid": "505780000", "nodekn": "3", "rpoint": "0", "lat": 35.179937855685, "lon": 129.07691415917, "carno": "74사5217", "direction": "1", "gpsym": "174515", "lowplate": "0"},
    ],
}


def init_state() -> None:
    defaults: Record = {
        "page": PAGE_HOME,
        "selected_stop": SAMPLE_STOPS[0],
        "selected_route": SAMPLE_ROUTES[0],
        "fav_stops": [],
        "fav_routes": [],
        "run_times": [],
        "throttled_until": 0.0,
        "fav_collapsed": set(),
        "collapsed_loaded": False,
        "collapsed_dirty": False,
        "collapsed_save_count": 0,
        "hidden_lines": {},
        "hidden_loaded": False,
        "hidden_dirty": False,
        "hidden_save_count": 0,
        "refresh_times": {},
        "refresh_loaded": False,
        "refresh_dirty": False,
        "refresh_save_count": 0,
        "route_group_toggled": set(),
        "route_group_limits": {},
        "stop_group_toggled": set(),
        "stop_group_limits": {},
        "fav_loaded": False,
        "fav_dirty": False,
        "fav_save_count": 0,
        "my_loc": None,
        "focus_me": False,
        "map_nonce": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def go_stop(stop: Record) -> None:
    st.session_state.selected_stop = stop
    st.session_state.page = PAGE_STOP


def go_route(route: Record) -> None:
    st.session_state.selected_route = route
    st.session_state.page = PAGE_ROUTE
    st.session_state.focus_me = False


def is_favorite(state_key: str, id_field: str, item: Record) -> bool:
    target = str(item[id_field])
    return any(str(saved[id_field]) == target for saved in st.session_state[state_key])


def toggle_favorite(state_key: str, id_field: str, item: Record) -> None:
    target = str(item[id_field])
    saved_items: list[Record] = st.session_state[state_key]
    if is_favorite(state_key, id_field, item):
        st.session_state[state_key] = [saved for saved in saved_items if str(saved[id_field]) != target]
    else:
        st.session_state[state_key] = [*saved_items, item]
    st.session_state.fav_dirty = True


def request_focus_me() -> None:
    st.session_state.focus_me = True
    st.session_state.map_nonce += 1


def clear_focus_me() -> None:
    st.session_state.focus_me = False
    st.session_state.map_nonce += 1


DAILY_LIMIT_PER_OPERATION = 10000
USAGE_NOTICE_RATIO = 0.8
USAGE_HIGH_RATIO = 0.9
BURST_WINDOW_SECONDS = 60
BURST_CALL_LIMIT = 300
BURST_PAUSE_SECONDS = 120
SESSION_RUN_WINDOW_SECONDS = 10
SESSION_RUN_LIMIT = 40
SESSION_PAUSE_SECONDS = 30
REFRESH_MIN_INTERVAL_SECONDS = 10
STOP_LINES_LOOKUP_LIMIT = 5
ARRIVAL_BASE_TTL_SECONDS = 20
ROUTE_BASE_TTL_SECONDS = 20
GUARD_TIMEZONE = ZoneInfo("Asia/Seoul")
OPERATION_LABELS = {
    "stopArrByBstopid": "정류장 도착 정보",
    "bitArrByArsno": "정류장 도착 정보(ARS)",
    "busInfo": "노선 정보",
    "busInfoByRouteId": "노선 정류소·버스 위치",
    "busStopList": "정류장 정보",
}


class QuotaExceededError(RuntimeError):
    pass


class ApiPausedError(RuntimeError):
    pass


def make_guard_state() -> dict[str, Any]:
    return {
        "lock": threading.Lock(),
        "day": "",
        "counts": {},
        "recent": deque(),
        "paused_until": 0.0,
        "blocked_ops": set(),
        "last_good": {},
    }


@st.cache_resource(show_spinner=False)
def api_guard_state() -> dict[str, Any]:
    return make_guard_state()


ACTIVE_GUARD: dict[str, Any] = {}


def guard_state() -> dict[str, Any]:
    state = ACTIVE_GUARD.get("state")
    if state is None:
        state = make_guard_state()
        ACTIVE_GUARD["state"] = state
    return state


def guard_roll_day(state: dict[str, Any]) -> None:
    today = datetime.now(GUARD_TIMEZONE).strftime("%Y-%m-%d")
    if state["day"] != today:
        state["day"] = today
        state["counts"] = {}
        state["blocked_ops"] = set()


def guard_before_call(operation: str) -> None:
    state = guard_state()
    now = time.time()
    with state["lock"]:
        guard_roll_day(state)
        if operation in state["blocked_ops"] or state["counts"].get(operation, 0) >= DAILY_LIMIT_PER_OPERATION:
            state["blocked_ops"].add(operation)
            raise QuotaExceededError(f"{operation} 일일 호출 한도를 모두 사용했습니다.")
        if now < state["paused_until"]:
            raise ApiPausedError("비정상적으로 많은 요청이 감지되어 조회를 잠시 멈췄습니다.")
        recent: deque[float] = state["recent"]
        while recent and now - recent[0] > BURST_WINDOW_SECONDS:
            recent.popleft()
        if len(recent) >= BURST_CALL_LIMIT:
            state["paused_until"] = now + BURST_PAUSE_SECONDS
            recent.clear()
            raise ApiPausedError("비정상적으로 많은 요청이 감지되어 조회를 잠시 멈췄습니다.")
        recent.append(now)
        state["counts"][operation] = state["counts"].get(operation, 0) + 1


def guard_mark_quota_exceeded(operation: str) -> None:
    state = guard_state()
    with state["lock"]:
        state["blocked_ops"].add(operation)


def guard_status() -> dict[str, Any]:
    state = guard_state()
    with state["lock"]:
        guard_roll_day(state)
        counts = dict(state["counts"])
        blocked = sorted(OPERATION_LABELS.get(op, op) for op in state["blocked_ops"])
        paused_seconds = max(0, math.ceil(state["paused_until"] - time.time()))
    ratio = max(counts.values(), default=0) / DAILY_LIMIT_PER_OPERATION
    return {"blocked": blocked, "paused_seconds": paused_seconds, "ratio": ratio}


def guard_ttl_multiplier() -> int:
    ratio = guard_status()["ratio"]
    if ratio >= USAGE_HIGH_RATIO:
        return 4
    if ratio >= USAGE_NOTICE_RATIO:
        return 2
    return 1


def cache_bucket(base_seconds: int) -> int:
    return int(time.time() // (base_seconds * guard_multiplier_cached()))


def guard_multiplier_cached() -> int:
    cached = ACTIVE_GUARD.get("multiplier")
    now = time.time()
    if cached is not None and now - cached[0] < 5:
        return cached[1]
    value = guard_ttl_multiplier()
    ACTIVE_GUARD["multiplier"] = (now, value)
    return value


def is_guard_error(exc: Exception) -> bool:
    return isinstance(exc, (QuotaExceededError, ApiPausedError))


def remember_good(key: str, value: list[Record]) -> None:
    state = guard_state()
    with state["lock"]:
        state["last_good"][key] = value


def recall_good(key: str) -> list[Record]:
    state = guard_state()
    with state["lock"]:
        return list(state["last_good"].get(key, []))


def report_live_error(label: str, exc: Exception) -> None:
    if not is_guard_error(exc):
        st.warning(f"{label} 오류: {exc}")


def is_quota_response(code: str, message: str) -> bool:
    upper = message.upper()
    return code == "22" or "LIMITED" in upper or "EXCEEDS" in upper or "한도" in message or "초과" in message


def get_api_key() -> str:
    try:
        api_key = str(st.secrets["busankey"]).strip()
    except Exception:
        return ""
    return api_key if api_key and api_key != "YOUR_API_KEY" else ""


def call_bims_xml(operation: str, params: Record, base_url: str = DEFAULT_BASE_URL) -> list[dict[str, str]]:
    return call_bims_page(operation, params, base_url)[0]


def call_bims_page(
    operation: str, params: Record, base_url: str = DEFAULT_BASE_URL
) -> tuple[list[dict[str, str]], int | None]:
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError('st.secrets["busankey"] 인증키가 설정되지 않았습니다.')

    query_items = [f"serviceKey={api_key}"]
    for name, value in params.items():
        if value is not None and str(value).strip() != "":
            query_items.append(f"{name}={quote(str(value).strip())}")

    guard_before_call(operation)
    url = f"{base_url.rstrip('/')}/{operation}?{'&'.join(query_items)}"
    response = requests.get(url, timeout=8)
    if response.status_code == 429:
        guard_mark_quota_exceeded(operation)
        raise QuotaExceededError(f"{operation} 호출 한도를 초과했습니다.")
    response.raise_for_status()

    root = ET.fromstring(response.content)
    result_code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
    result_msg = (
        root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg") or ""
    ).strip()
    if result_code and result_code != "00":
        if is_quota_response(result_code, result_msg):
            guard_mark_quota_exceeded(operation)
            raise QuotaExceededError(f"{operation} 호출 한도를 초과했습니다. [{result_code}]")
        raise RuntimeError(f"OpenAPI 오류 [{result_code}]: {result_msg}")

    rows: list[dict[str, str]] = []
    for item in root.findall(".//item"):
        entry = {child.tag.lower(): (child.text or "").strip() for child in item}
        if entry:
            rows.append(entry)
    total_text = (root.findtext(".//totalCount") or "").strip()
    return rows, int(total_text) if total_text.isdigit() else None


def request_arrivals(bstopid: str, arsno: str, mode: str, base_url: str) -> list[dict[str, str]]:
    if mode == ARRIVAL_BY_ARS and arsno and arsno != "-":
        return call_bims_xml("bitArrByArsno", {"arsno": arsno}, base_url)
    return call_bims_xml("stopArrByBstopid", {"bstopid": bstopid}, base_url)


def line_sort_key(lineno: str) -> list[Any]:
    return [int(token) if token.isdigit() else token for token in re.split(r"(\d+)", lineno)]


ROUTE_SUFFIXES = ("번", "버스", "번버스")
ROUTE_TYPO_PATTERN = re.compile(r"^(?P<core>[가-힣]{0,3}\d+(?:-\d+)?)\s*(?P<suffix>[가-힣]{1,3})$")


def normalize_route_query(query: str) -> str:
    compact = re.sub(r"\s+", "", query)
    return re.sub(r"(번버스|번|버스)$", "", compact)


def to_jamo(text: str) -> list[int]:
    jamo: list[int] = []
    for char in text:
        code = ord(char) - 0xAC00
        if 0 <= code < 11172:
            jamo.extend((code // 588, 100 + (code % 588) // 28, 200 + code % 28))
        else:
            jamo.append(1000 + ord(char))
    return jamo


def edit_distance(first: list[int], second: list[int]) -> int:
    previous = list(range(len(second) + 1))
    for i, left in enumerate(first, start=1):
        current = [i]
        for j, right in enumerate(second, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def suggest_route_query(query: str) -> str | None:
    match = ROUTE_TYPO_PATTERN.match(query.strip())
    if not match or match["suffix"] in ROUTE_SUFFIXES:
        return None
    suffix_jamo = to_jamo(match["suffix"])
    if any(edit_distance(suffix_jamo, to_jamo(valid)) <= 1 for valid in ROUTE_SUFFIXES):
        return match["core"]
    return None


def apply_search_suggestion(text: str, query_key: str) -> None:
    st.session_state[query_key] = text


STOP_INDEX_PAGE_SIZES = (1000, 100)
STOP_INDEX_MAX_PAGES = 120
STOP_INDEX_RETRY_SECONDS = 600
MAX_STOP_SUGGESTIONS = 3


def typo_tolerance(length: int) -> int:
    if length <= 6:
        return 1
    return 2 if length <= 15 else 3


def substring_distance(pattern: list[int], text: list[int]) -> int:
    previous = list(range(len(pattern) + 1))
    best = previous[-1]
    for symbol in text:
        current = [0]
        for i, expected in enumerate(pattern, start=1):
            current.append(min(previous[i] + 1, current[i - 1] + 1, previous[i - 1] + (expected != symbol)))
        previous = current
        best = min(best, previous[-1])
        if best == 0:
            break
    return best


def parse_stop_row(row: dict[str, str]) -> Record:
    lon = pd.to_numeric(row.get("gpsx"), errors="coerce")
    lat = pd.to_numeric(row.get("gpsy"), errors="coerce")
    return {
        "bstopid": row.get("bstopid", ""),
        "bstopnm": row.get("bstopnm", ""),
        "arsno": row.get("arsno", "-"),
        "gpsx": float(lon) if pd.notna(lon) else 129.0756,
        "gpsy": float(lat) if pd.notna(lat) else 35.1796,
        "stoptype": row.get("stoptype", "일반"),
    }


STOP_INDEX_MAX_WORKERS = 6


def fetch_stop_page(base_url: str, page: int, page_size: int) -> tuple[list[dict[str, str]], int | None]:
    last_error: Exception | None = None
    for _ in range(2):
        try:
            return call_bims_page("busStopList", {"pageNo": page, "numOfRows": page_size}, base_url)
        except Exception as exc:
            last_error = exc
            if is_guard_error(exc):
                break
    raise last_error if last_error else RuntimeError("정류소 목록을 불러오지 못했습니다.")


def index_stop_rows(pages: list[list[dict[str, str]]]) -> dict[str, Record]:
    stops: dict[str, Record] = {}
    for rows in pages:
        for row in rows:
            stop_id = row.get("bstopid")
            if stop_id and stop_id not in stops:
                stops[stop_id] = parse_stop_row(row)
    return stops


def collect_stops_sequentially(base_url: str, page_size: int) -> dict[str, Record]:
    pages: list[list[dict[str, str]]] = []
    for page in range(1, STOP_INDEX_MAX_PAGES + 1):
        try:
            rows, _ = fetch_stop_page(base_url, page, page_size)
        except Exception:
            if page == 1:
                raise
            break
        if not rows:
            break
        pages.append(rows)
    return index_stop_rows(pages)


def collect_all_stops(base_url: str, page_size: int) -> list[Record]:
    first_rows, total = fetch_stop_page(base_url, 1, page_size)
    if total is None:
        return list(collect_stops_sequentially(base_url, page_size).values())
    pages: list[list[dict[str, str]]] = [first_rows]
    remaining = list(range(2, min(STOP_INDEX_MAX_PAGES, math.ceil(total / page_size)) + 1))
    if remaining:
        workers = max(1, min(STOP_INDEX_MAX_WORKERS, len(remaining)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pages.extend(rows for rows, _ in pool.map(lambda page: fetch_stop_page(base_url, page, page_size), remaining))
    stops = index_stop_rows(pages)
    if len(stops) < total * 0.98:
        stops = collect_stops_sequentially(base_url, page_size)
    return list(stops.values())


def load_all_stops(base_url: str) -> list[Record]:
    last_error: Exception | None = None
    for page_size in STOP_INDEX_PAGE_SIZES:
        try:
            return collect_all_stops(base_url, page_size)
        except Exception as exc:
            if is_guard_error(exc):
                raise
            last_error = exc
    raise last_error if last_error else RuntimeError("정류소 목록을 불러오지 못했습니다.")


@st.cache_resource(show_spinner=False)
def index_failure_log() -> dict[str, float]:
    return {"last_failure": 0.0}


@st.cache_resource(ttl=86400, show_spinner="전체 정류장 목록을 불러오는 중입니다.")
def build_all_stops(live: bool, base_url: str) -> list[Record]:
    if live and get_api_key():
        stops = load_all_stops(base_url)
    else:
        stops = list(SAMPLE_STOPS)
    return sorted(stops, key=stop_sort_key)


def get_all_stops(live: bool, base_url: str) -> list[Record]:
    failure_log = index_failure_log()
    if time.time() - failure_log["last_failure"] < STOP_INDEX_RETRY_SECONDS:
        return []
    try:
        return build_all_stops(live, base_url)
    except Exception:
        failure_log["last_failure"] = time.time()
        return []


@st.cache_resource(ttl=86400, show_spinner=False)
def build_stop_name_index(live: bool, base_url: str) -> list[tuple[str, list[int]]]:
    names = sorted({str(stop["bstopnm"]).strip() for stop in get_all_stops(live, base_url)} - {""})
    return [(name, to_jamo(re.sub(r"\s+", "", name).lower())) for name in names]


def get_stop_name_index(live: bool, base_url: str) -> list[tuple[str, list[int]]]:
    try:
        return build_stop_name_index(live, base_url)
    except Exception:
        return []


@st.cache_data(ttl=300, show_spinner=False)
def suggest_stop_names(query: str, live: bool, base_url: str) -> list[str]:
    compact = re.sub(r"\s+", "", query).lower()
    if len(compact) < 2 or compact.isdigit():
        return []
    pattern = to_jamo(compact)
    tolerance = typo_tolerance(len(pattern))
    candidates: list[tuple[int, int, str]] = []
    for name, jamo in get_stop_name_index(live, base_url):
        if len(jamo) + tolerance < len(pattern):
            continue
        distance = substring_distance(pattern, jamo)
        if distance <= tolerance:
            candidates.append((distance, abs(len(jamo) - len(pattern)), name))
    candidates.sort()
    return [name for _, _, name in candidates[:MAX_STOP_SUGGESTIONS]]


def eta_sort_key(minute: str) -> tuple[int, int]:
    value = (minute or "").strip()
    return (0, int(value)) if value.isdigit() else (1, 9999)


def format_eta_label(minute: str, station: str) -> str:
    minute = (minute or "").strip()
    station = (station or "").strip()
    if not minute and not station:
        return "정보 없음"
    if minute.isdigit():
        return f"{minute}분 후 ({station}정거장 전)" if station else f"{minute}분 후"
    return f"{minute} ({station}정거장 전)" if station else minute


def build_arrival_row(item: Record) -> list[str]:
    line_label = f"{str(item.get('lineno', '-')).strip()}번"
    minute = str(item.get("min1", "")).strip()
    station = str(item.get("station1", "")).strip()

    if minute.isdigit():
        if int(minute) == 0:
            return [line_label, "곧 도착"]
        eta = f"{int(minute)}분 후"
        if station.isdigit():
            return [line_label, f"{int(station)}정거장 전", eta]
        return [line_label, eta]
    if minute:
        return [line_label, minute]
    return [line_label, "도착 정보 없음"]


@st.cache_data(ttl=60, show_spinner=False)
def fetch_stops(query: str, live: bool, base_url: str) -> list[Record]:
    keyword = query.strip()
    if live and get_api_key():
        try:
            params: Record = {"pageNo": 1, "numOfRows": 20}
            if keyword:
                if keyword.isdigit() and len(keyword) <= 5:
                    params["arsno"] = keyword
                else:
                    params["bstopnm"] = keyword
            return [parse_stop_row(row) for row in call_bims_xml("busStopList", params, base_url)]
        except Exception as exc:
            report_live_error("정류소정보 조회", exc)
            return []

    if not keyword:
        return SAMPLE_STOPS
    return [
        stop for stop in SAMPLE_STOPS
        if keyword.lower() in stop["bstopnm"].lower() or keyword in str(stop["arsno"])
    ]


@st.cache_data(ttl=60, show_spinner=False)
def fetch_routes(query: str, live: bool, base_url: str) -> list[Record]:
    keyword = query.strip()
    if live and get_api_key():
        try:
            params: Record = {}
            if keyword:
                if keyword.isdigit() and len(keyword) >= 8:
                    params["lineid"] = keyword
                else:
                    params["lineno"] = keyword
            parsed: list[Record] = []
            for row in call_bims_xml("busInfo", params, base_url):
                parsed.append({
                    "lineid": row.get("lineid", ""),
                    "buslinenum": row.get("buslinenum") or row.get("lineno") or keyword,
                    "bustype": row.get("bustype", "일반버스"),
                    "startpoint": row.get("startpoint", ""),
                    "endpoint": row.get("endpoint", ""),
                    "firsttime": row.get("firsttime", ""),
                    "endtime": row.get("endtime", ""),
                    "headway": row.get("headway", ""),
                })
            return parsed
        except Exception as exc:
            report_live_error("노선정보 조회", exc)
            return []

    if not keyword:
        return SAMPLE_ROUTES
    return [
        route for route in SAMPLE_ROUTES
        if keyword.lower() in str(route["buslinenum"]).lower()
        or keyword.lower() in route["startpoint"].lower()
        or keyword.lower() in route["endpoint"].lower()
    ]


@st.cache_data(ttl=600, show_spinner=False)
def fetch_stop_arrivals(
    bstopid: str, arsno: str, mode: str, live: bool, base_url: str, nonce: int = 0, bucket: int = 0
) -> list[Record]:
    if live and get_api_key():
        memory_key = f"arrivals:{bstopid}:{mode}"
        try:
            rows = request_arrivals(bstopid, arsno, mode, base_url)
            remember_good(memory_key, rows)
            return rows
        except Exception as exc:
            report_live_error("정류소 도착정보 조회", exc)
            return recall_good(memory_key) if is_guard_error(exc) else []
    return SAMPLE_ARRIVALS_BY_STOP.get(str(bstopid), [])


STOP_LINES_TTL_SECONDS = 3600
STOP_LINES_FAILURE_SECONDS = 120
STOP_LINES_MAX_WORKERS = 8


@st.cache_resource(show_spinner=False)
def stop_lines_store() -> dict[str, tuple[float, list[str], bool]]:
    return {}


def request_stop_lines(bstopid: str, live: bool, base_url: str, api_key: str) -> list[str]:
    if live and api_key:
        rows: list[Record] = request_arrivals(bstopid, "", ARRIVAL_BY_STOP_ID, base_url)
    else:
        rows = SAMPLE_ARRIVALS_BY_STOP.get(str(bstopid), [])
    names = {str(row.get("lineno", "")).strip() for row in rows}
    names.discard("")
    return sorted(names, key=line_sort_key)


def get_stop_lines_map(stops: list[Record], live: bool, base_url: str) -> dict[str, list[str]]:
    store = stop_lines_store()
    now = time.time()
    result: dict[str, list[str]] = {}
    missing: list[str] = []
    for stop in stops:
        stop_id = str(stop["bstopid"])
        key = f"{live}|{base_url}|{stop_id}"
        entry = store.get(key)
        if entry is not None:
            ttl = STOP_LINES_TTL_SECONDS if entry[2] else STOP_LINES_FAILURE_SECONDS
            if now - entry[0] < ttl:
                result[stop_id] = entry[1]
                continue
        if stop_id not in missing:
            missing.append(stop_id)
    if missing:
        api_key = get_api_key() if live else ""

        def worker(stop_id: str) -> tuple[str, list[str], bool]:
            try:
                return stop_id, request_stop_lines(stop_id, live, base_url, api_key), True
            except Exception:
                return stop_id, [], False

        with st.spinner("경유 노선을 불러오는 중입니다..."):
            workers = max(1, min(STOP_LINES_MAX_WORKERS, len(missing)))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                fetched = list(pool.map(worker, missing))
        for stop_id, lines, ok in fetched:
            store[f"{live}|{base_url}|{stop_id}"] = (time.time(), lines, ok)
            result[stop_id] = lines
    return result


ROUTE_SEQUENCE_TTL_SECONDS = 86400
ROUTE_SEQUENCE_FAILURE_SECONDS = 300
ROUTE_SEQUENCE_MAX_WORKERS = 8
TERMINAL_LABEL = "종점"


@st.cache_resource(show_spinner=False)
def route_sequence_store() -> dict[str, tuple[float, list[Record], bool]]:
    return {}


def request_route_sequence(lineid: str, live: bool, base_url: str, api_key: str) -> list[Record]:
    if live and api_key:
        rows = call_bims_xml("busInfoByRouteId", {"lineid": lineid}, base_url)
    else:
        rows = [
            {key: str(value) for key, value in row.items()}
            for row in SAMPLE_LINE_STATIONS_AND_BUSES.get(str(lineid), [])
        ]
    sequence: list[Record] = []
    for row in rows:
        index = pd.to_numeric(row.get("bstopidx"), errors="coerce")
        sequence.append({
            "bstopidx": int(index) if pd.notna(index) else -1,
            "bstopnm": str(row.get("bstopnm", "")).strip(),
            "arsno": str(row.get("arsno", "")).strip(),
            "bstopid": str(row.get("bstopid") or row.get("nodeid") or "").strip(),
        })
    sequence = [row for row in sequence if row["bstopnm"]]
    sequence.sort(key=lambda row: row["bstopidx"])
    return sequence


def get_route_sequences(lineids: list[str], live: bool, base_url: str) -> dict[str, list[Record]]:
    store = route_sequence_store()
    now = time.time()
    result: dict[str, list[Record]] = {}
    missing: list[str] = []
    for lineid in lineids:
        key = f"{live}|{base_url}|{lineid}"
        entry = store.get(key)
        if entry is not None:
            ttl = ROUTE_SEQUENCE_TTL_SECONDS if entry[2] else ROUTE_SEQUENCE_FAILURE_SECONDS
            if now - entry[0] < ttl:
                result[lineid] = entry[1]
                continue
        if lineid not in missing:
            missing.append(lineid)
    if missing:
        api_key = get_api_key() if live else ""

        def worker(lineid: str) -> tuple[str, list[Record], bool]:
            try:
                return lineid, request_route_sequence(lineid, live, base_url, api_key), True
            except Exception:
                return lineid, [], False

        workers = max(1, min(ROUTE_SEQUENCE_MAX_WORKERS, len(missing)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fetched = list(pool.map(worker, missing))
        for lineid, sequence, ok in fetched:
            store[f"{live}|{base_url}|{lineid}"] = (time.time(), sequence, ok)
            result[lineid] = sequence
    return result


def find_stop_positions(sequence: list[Record], stop: Record, bstopidx: Any) -> list[int]:
    index = pd.to_numeric(bstopidx, errors="coerce")
    if pd.notna(index):
        positions = [i for i, row in enumerate(sequence) if row["bstopidx"] == int(index)]
        if positions:
            return positions
    arsno = str(stop.get("arsno", "")).strip()
    if arsno and arsno != "-":
        positions = [i for i, row in enumerate(sequence) if row["arsno"] == arsno]
        if positions:
            return positions
    stop_id = str(stop.get("bstopid", "")).strip()
    if stop_id:
        return [i for i, row in enumerate(sequence) if row["bstopid"] == stop_id]
    return []


def next_stop_name(sequence: list[Record], position: int) -> str | None:
    current = sequence[position]
    following = sequence[position + 1:]
    is_loop = len(sequence) > 2 and position == len(sequence) - 1 and (
        (current["bstopid"] and current["bstopid"] == sequence[0]["bstopid"])
        or (current["arsno"] and current["arsno"] == sequence[0]["arsno"])
    )
    if is_loop:
        following = sequence[1:]
    for row in following:
        if row["bstopnm"] != current["bstopnm"]:
            return row["bstopnm"]
    return None


def direction_label(sequence: list[Record], stop: Record, bstopidx: Any) -> str:
    labels: list[str] = []
    for position in find_stop_positions(sequence, stop, bstopidx):
        name = next_stop_name(sequence, position)
        label = f"{name} 방면" if name else TERMINAL_LABEL
        if label not in labels:
            labels.append(label)
    return " · ".join(labels)


def build_direction_labels(stop: Record, arrivals: list[Record], live: bool, base_url: str) -> dict[str, str]:
    lineids = sorted({str(row.get("lineid", "")).strip() for row in arrivals} - {""})
    if not lineids:
        return {}
    try:
        sequences = get_route_sequences(lineids, live, base_url)
    except Exception:
        return {}
    labels: dict[str, str] = {}
    for row in arrivals:
        lineid = str(row.get("lineid", "")).strip()
        lineno = str(row.get("lineno", "")).strip()
        sequence = sequences.get(lineid)
        if not sequence or not lineno:
            continue
        label = direction_label(sequence, stop, row.get("bstopidx"))
        if label:
            labels[lineno] = label
    return labels


@st.cache_data(ttl=600, show_spinner=False)
def fetch_route_stations_and_buses(lineid: str, live: bool, base_url: str, nonce: int = 0, bucket: int = 0) -> list[Record]:
    if live and get_api_key():
        if not lineid:
            return []
        memory_key = f"route:{lineid}"
        try:
            rows = call_bims_xml("busInfoByRouteId", {"lineid": lineid}, base_url)
        except Exception as exc:
            report_live_error("노선 정류소/버스 위치 조회", exc)
            return recall_good(memory_key) if is_guard_error(exc) else []
        parsed: list[Record] = []
        for row in rows:
            lat = pd.to_numeric(row.get("lat") or row.get("gpsy"), errors="coerce")
            lon = pd.to_numeric(row.get("lin") or row.get("lon") or row.get("gpsx"), errors="coerce")
            seq = pd.to_numeric(row.get("bstopidx"), errors="coerce")
            parsed.append({
                "bstopidx": int(seq) if pd.notna(seq) else 0,
                "bstopnm": row.get("bstopnm", ""),
                "arsno": row.get("arsno", ""),
                "nodeid": row.get("nodeid", ""),
                "nodekn": row.get("nodekn", ""),
                "rpoint": row.get("rpoint", "0"),
                "lat": float(lat) if pd.notna(lat) else None,
                "lon": float(lon) if pd.notna(lon) else None,
                "carno": row.get("carno", ""),
                "direction": row.get("direction", ""),
                "gpsym": row.get("gpsym", ""),
                "lowplate": row.get("lowplate", ""),
            })
        remember_good(memory_key, parsed)
        return parsed

    return SAMPLE_LINE_STATIONS_AND_BUSES.get(str(lineid), [])


def inject_css() -> None:
    st.markdown(
        """
        <style>
        [class*="st-key-del_"] button {
            border: 1.5px solid #ef4444 !important;
            color: #ef4444 !important;
        }
        [class*="st-key-del_"] button,
        [class*="st-key-fp_toggle_"] button,
        [data-testid="stPopover"] button {
            width: 2.5rem !important;
            min-width: 2.5rem !important;
            height: 2.5rem !important;
            min-height: 2.5rem !important;
            padding: 0 !important;
            box-sizing: border-box !important;
        }
        .st-key-guide_box {
            background: rgba(28, 131, 225, 0.1) !important;
            border-color: rgba(28, 131, 225, 0.25) !important;
        }
        [class*="st-key-favrow_"] [data-testid="stHorizontalBlock"] {
            flex-wrap: nowrap !important;
            align-items: center !important;
        }
        [class*="st-key-favrow_"] [data-testid="stColumn"]:first-child {
            flex: 1 1 0 !important;
            min-width: 0 !important;
        }
        [class*="st-key-favrow_"] [data-testid="stColumn"]:not(:first-child) {
            flex: 0 0 2.5rem !important;
            width: 2.5rem !important;
            min-width: 2.5rem !important;
        }
        [class*="st-key-del_"] button:hover {
            background: rgba(239, 68, 68, 0.12) !important;
            border-color: #ef4444 !important;
        }
        [class*="st-key-suggest_"] button {
            border: none !important;
            background: transparent !important;
            padding: 0 !important;
            min-height: auto !important;
        }
        [class*="st-key-suggest_"] button p {
            font-size: 0.8rem !important;
            color: #9ca3af !important;
            text-decoration: underline !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, *, large: bool = False) -> None:
    title_size, hint_size, padding = ("2rem", "1.1rem", "140px 0") if large else ("1rem", "0.8rem", "18px 0")
    st.markdown(
        f'<div style="padding:{padding};text-align:center;">'
        f'<div style="color:#9ca3af;font-size:{title_size};">{html.escape(title)}</div>'
        f'<div style="color:#9ca3af;font-size:{hint_size};margin-top:6px;">{html.escape(FAVORITE_HINT)}</div>'
        "</div>",
        unsafe_allow_html=True,
    )


ARRIVAL_GRID_STYLE = (
    "display:grid;grid-template-columns:max-content max-content minmax(0,1fr);"
    "column-gap:1.1rem;row-gap:0.35rem;align-items:baseline;padding:2px 0;"
    "font-variant-numeric:tabular-nums;"
)


def render_arrival_lines(arrivals: list[Record], directions: dict[str, str] | None = None) -> None:
    cells: list[str] = []
    for item in sorted(arrivals, key=lambda row: eta_sort_key(str(row.get("min1", "")))):
        parts = build_arrival_row(item)
        direction = (directions or {}).get(str(item.get("lineno", "")).strip(), "")
        route_cell = f'<div style="font-weight:700;white-space:nowrap;">{html.escape(parts[0])}</div>'
        if direction:
            route_cell = (
                '<div><div style="font-weight:700;white-space:nowrap;">'
                f'{html.escape(parts[0])}</div>'
                '<div style="font-size:0.75rem;color:#9ca3af;">'
                f'{html.escape(direction)}</div></div>'
            )
        cells.append(route_cell)
        if len(parts) == 2:
            cells.append(f'<div style="grid-column:2 / -1;">{html.escape(parts[1])}</div>')
            continue
        cells.append(f'<div style="white-space:nowrap;">{html.escape(parts[1])}</div>')
        cells.append(f'<div>{html.escape(parts[2])}</div>')
    st.markdown(f'<div style="{ARRIVAL_GRID_STYLE}">{"".join(cells)}</div>', unsafe_allow_html=True)


def get_stop_arrivals(stop: Record, live: bool, base_url: str) -> list[Record]:
    return fetch_stop_arrivals(
        str(stop["bstopid"]),
        str(stop["arsno"]),
        ARRIVAL_BY_STOP_ID,
        live,
        base_url,
        refresh_nonce(stop_refresh_target(stop)),
        cache_bucket(ARRIVAL_BASE_TTL_SECONDS),
    )


def arrival_line_names(arrivals: list[Record]) -> list[str]:
    names = {str(row.get("lineno", "")).strip() for row in arrivals}
    names.discard("")
    return sorted(names, key=line_sort_key)


def render_stop_arrivals(stop: Record, live: bool, base_url: str, hidden: set[str] | None = None) -> None:
    arrivals = get_stop_arrivals(stop, live, base_url)
    if not arrivals:
        st.caption("현재 도착 예정 버스 정보가 없습니다.")
        return
    if hidden:
        arrivals = [row for row in arrivals if str(row.get("lineno", "")).strip() not in hidden]
    if arrivals:
        render_arrival_lines(arrivals, build_direction_labels(stop, arrivals, live, base_url))


def has_visible_arrivals(stop: Record, live: bool, base_url: str) -> bool:
    arrivals = get_stop_arrivals(stop, live, base_url)
    if not arrivals:
        return True
    hidden = hidden_lines_for(stop)
    return any(str(row.get("lineno", "")).strip() not in hidden for row in arrivals)


def hidden_lines_for(stop: Record) -> set[str]:
    return set(st.session_state.hidden_lines.get(str(stop["bstopid"]), []))


def set_line_visibility(bstopid: str, line: str, widget_key: str) -> None:
    hidden = set(st.session_state.hidden_lines.get(bstopid, []))
    if st.session_state[widget_key]:
        hidden.discard(line)
    else:
        hidden.add(line)
    if hidden:
        st.session_state.hidden_lines[bstopid] = sorted(hidden, key=line_sort_key)
    else:
        st.session_state.hidden_lines.pop(bstopid, None)
    st.session_state.hidden_dirty = True


def render_line_visibility_menu(stop: Record, live: bool, base_url: str) -> None:
    bstopid = str(stop["bstopid"])
    with st.popover(":material/menu:", help="표시할 노선 선택", width="stretch"):
        st.markdown("**도착 정보를 표시할 노선**")
        lines = arrival_line_names(get_stop_arrivals(stop, live, base_url))
        if not lines:
            st.caption("선택할 수 있는 노선이 없습니다.")
            return
        hidden = hidden_lines_for(stop)
        for line in lines:
            widget_key = f"vis_{bstopid}_{line}"
            st.checkbox(
                f"{line}번",
                value=line not in hidden,
                key=widget_key,
                on_change=set_line_visibility,
                args=(bstopid, line, widget_key),
            )


def render_base_url() -> None:
    st.markdown("Busan BIMS API를 사용합니다.")
    st.markdown(
        f'<div style="font-size:0.8rem;color:#9ca3af;word-break:break-all;">{html.escape(DEFAULT_BASE_URL)}</div>',
        unsafe_allow_html=True,
    )
    markup = """
    <style>
      body { margin: 0; font-family: "Source Sans", "Source Sans Pro", sans-serif; }
      button {
        width: 100%; height: 38px; border-radius: 8px; cursor: pointer;
        border: 1px solid rgba(128,128,128,0.5); background: #31333F; color: #fff; font-size: 14px;
      }
      button:hover { border-color: #ff4b4b; color: #ff4b4b; }
      #msg { margin-top: 6px; font-size: 12px; min-height: 16px; }
    </style>
    <button id="copy-btn">URL 복사하기</button>
    <div id="msg"></div>
    <script>
      const url = __URL__;
      const msg = document.getElementById("msg");
      function done() {
        msg.style.color = "#21c354";
        msg.textContent = "URL이 클립보드에 복사되었습니다.";
      }
      function fallbackCopy() {
        const area = document.createElement("textarea");
        area.value = url;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        try {
          document.execCommand("copy");
          done();
        } catch (err) {
          msg.style.color = "#ef4444";
          msg.textContent = "복사에 실패했습니다. 주소를 직접 선택해 복사해 주세요.";
        }
        document.body.removeChild(area);
      }
      document.getElementById("copy-btn").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(url);
          done();
        } catch (error) {
          fallbackCopy();
        }
      });
    </script>
    """.replace("__URL__", json.dumps(DEFAULT_BASE_URL))
    try:
        import streamlit.components.v1 as components

        components.html(markup, height=80)
    except Exception:
        st.code(DEFAULT_BASE_URL, language=None)


def compute_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    if abs(lat2 - lat1) < 1e-7 and abs(lon2 - lon1) < 1e-7:
        return 0.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_lon = math.radians(lon2 - lon1)
    x = math.sin(delta_lon) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(delta_lon)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


@st.cache_data(show_spinner=False)
def arrow_png_bytes(fill_rgba: tuple[int, int, int, int]) -> bytes:
    size = 128
    outline = (255, 255, 255, 255)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    points = [(64, 10), (110, 110), (64, 84), (18, 110)]
    draw.polygon(points, fill=fill_rgba, outline=outline)
    draw.line(points + [points[0]], fill=outline, width=6, joint="curve")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def build_icon_spec(fill_rgba: tuple[int, int, int, int]) -> Record:
    encoded = base64.b64encode(arrow_png_bytes(fill_rgba)).decode("ascii")
    return {
        "url": f"data:image/png;base64,{encoded}",
        "width": 128,
        "height": 128,
        "anchorX": 64,
        "anchorY": 64,
        "mask": False,
    }


def lowplate_mark(value: Any) -> str:
    text = str(value).strip()
    if text == "1":
        return "O"
    if text == "0":
        return "X"
    return "-"


def resolve_bearing(row: pd.Series, next_points: dict[int, tuple[float, float]]) -> float:
    index = int(row["bstopidx"])
    lat = float(row["lat"])
    lon = float(row["lon"])
    if index in next_points:
        next_lat, next_lon = next_points[index]
        return compute_bearing_deg(lat, lon, next_lat, next_lon)
    direction = str(row.get("direction", "")).strip()
    if direction in ("1", "상행", "정방향"):
        return 90.0
    if direction in ("2", "하행", "역방향"):
        return 270.0
    return 0.0


def annotate_buses(df_buses: pd.DataFrame, next_points: dict[int, tuple[float, float]]) -> pd.DataFrame:
    bearings = [resolve_bearing(row, next_points) for _, row in df_buses.iterrows()]
    low_flags = [str(value).strip() == "1" for value in df_buses["lowplate"]]
    headings = [f"{bearing:.0f}°" for bearing in bearings]
    labels = [
        f"{str(carno).strip()}(저상)" if low else str(carno).strip()
        for carno, low in zip(df_buses["carno"], low_flags)
    ]
    icon_red = build_icon_spec(RED_RGBA)
    icon_green = build_icon_spec(GREEN_RGBA)

    df_buses["angle"] = [(-bearing) % 360.0 for bearing in bearings]
    df_buses["heading_deg"] = headings
    df_buses["lowplate_ox"] = [lowplate_mark(value) for value in df_buses["lowplate"]]
    df_buses["carno_label"] = labels
    df_buses["icon_data"] = [icon_green if low else icon_red for low in low_flags]
    df_buses["tip"] = [
        f"차량: {label}\n정류장: {name} (순번 {index})\n진행방위: {heading}\nGPS시간: {gps}"
        for label, name, index, heading, gps in zip(
            labels, df_buses["bstopnm"], df_buses["bstopidx"], headings, df_buses["gpsym"]
        )
    ]
    return df_buses


def prepare_route_data(records: list[Record]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df_all = pd.DataFrame(records).sort_values("bstopidx").reset_index(drop=True)
    df_coords = df_all.dropna(subset=["lat", "lon"]).copy()
    df_coords["tip"] = [
        f"정류장: {name} (순번 {index})"
        for name, index in zip(df_coords["bstopnm"], df_coords["bstopidx"])
    ]

    rows = df_coords.to_dict("records")
    next_points = {
        int(current["bstopidx"]): (float(following["lat"]), float(following["lon"]))
        for current, following in zip(rows, rows[1:])
    }

    df_buses = df_coords[df_coords["carno"].fillna("").astype(str).str.strip() != ""].copy()
    if not df_buses.empty:
        df_buses = annotate_buses(df_buses, next_points)
    return df_all, df_coords, df_buses


def build_route_layers(df_coords: pd.DataFrame, df_buses: pd.DataFrame, my_loc: Record | None) -> list[pdk.Layer]:
    layers: list[pdk.Layer] = []

    if not df_coords.empty:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=df_coords,
                get_position=["lon", "lat"],
                get_radius=40,
                radius_min_pixels=3,
                radius_max_pixels=8,
                get_fill_color=[148, 163, 184, 170],
                pickable=True,
            )
        )

    if not df_buses.empty:
        layers.append(
            pdk.Layer(
                "IconLayer",
                data=df_buses,
                get_icon="icon_data",
                get_position=["lon", "lat"],
                get_angle="angle",
                size_units="meters",
                get_size=200,
                size_scale=1,
                size_min_pixels=14,
                size_max_pixels=40,
                pickable=True,
            )
        )

    if my_loc:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=pd.DataFrame([{"lat": my_loc["lat"], "lon": my_loc["lon"]}]),
                get_position=["lon", "lat"],
                get_radius=30,
                radius_min_pixels=7,
                radius_max_pixels=14,
                get_fill_color=[37, 99, 235, 255],
                stroked=True,
                get_line_color=[255, 255, 255, 255],
                line_width_min_pixels=2,
                pickable=False,
            )
        )
    return layers


def build_view_state(
    df_coords: pd.DataFrame,
    df_buses: pd.DataFrame,
    my_loc: Record | None,
    focus_me: bool,
) -> pdk.ViewState | None:
    if focus_me and my_loc:
        return pdk.ViewState(latitude=my_loc["lat"], longitude=my_loc["lon"], zoom=14, pitch=0)

    center_df = df_buses if not df_buses.empty else df_coords
    if center_df.empty:
        return None

    in_busan = center_df[center_df["lat"].between(34.9, 35.5) & center_df["lon"].between(128.7, 129.4)]
    target = in_busan if not in_busan.empty else center_df
    return pdk.ViewState(
        latitude=float(target["lat"].mean()),
        longitude=float(target["lon"].mean()),
        zoom=12,
        pitch=0,
    )


def render_map_legend() -> None:
    for rgba, label in ((RED_RGBA, "일반"), (GREEN_RGBA, "저상")):
        col_icon, col_text = st.columns([0.4, 12], vertical_alignment="center")
        col_icon.image(arrow_png_bytes(rgba), width=24)
        col_text.markdown(f"\\- {label}")


def render_favorite_stop_boxes(live: bool, base_url: str) -> None:
    stops: list[Record] = st.session_state.fav_stops
    if not stops:
        render_empty_state("즐겨찾기한 정류장이 없습니다.")
        return
    for stop in list(stops):
        with st.container(border=has_visible_arrivals(stop, live, base_url)):
            with st.container(key=f"favrow_s_{stop['bstopid']}"):
                col_open, col_menu, col_delete = st.columns([5, 1, 1])
                col_open.button(
                    f"{stop['bstopnm']} ({stop['arsno']})",
                    key=f"fav_s_{stop['bstopid']}",
                    width="stretch",
                    on_click=go_stop,
                    args=(stop,),
                )
                with col_menu:
                    render_line_visibility_menu(stop, live, base_url)
                col_delete.button(
                    "🗑️",
                    key=f"del_s_{stop['bstopid']}",
                    help="즐겨찾기 해제",
                    on_click=toggle_favorite,
                    args=(*STOP_FAVORITE, stop),
                )
            render_stop_arrivals(stop, live, base_url, hidden_lines_for(stop))


def render_favorite_route_buttons() -> None:
    routes: list[Record] = st.session_state.fav_routes
    if not routes:
        render_empty_state("즐겨찾기한 노선이 없습니다.")
        return
    for route in list(routes):
        label = f"{route['buslinenum']}번"
        if route.get("startpoint") or route.get("endpoint"):
            label += f" ({route.get('startpoint', '')} ↔ {route.get('endpoint', '')})"
        with st.container(key=f"favrow_r_{route['lineid']}"):
            col_open, col_delete = st.columns([5, 1])
            col_open.button(
                label,
                key=f"fav_r_{route['lineid']}",
                width="stretch",
                on_click=go_route,
                args=(route,),
            )
            col_delete.button(
                "🗑️",
                key=f"del_r_{route['lineid']}",
                help="즐겨찾기 해제",
                on_click=toggle_favorite,
                args=(*ROUTE_FAVORITE, route),
            )


STOP_GROUP_ORDER = ("ㄱ", "ㄴ", "ㄷ", "ㄹ", "ㅁ", "ㅂ", "ㅅ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ", "숫자", "영문", "기타")
CHOSEONG_LIST = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
CHOSEONG_MERGE = {"ㄲ": "ㄱ", "ㄸ": "ㄷ", "ㅃ": "ㅂ", "ㅆ": "ㅅ", "ㅉ": "ㅈ"}
STOP_FLAT_LIST_LIMIT = 20
STOP_GROUP_AUTO_EXPAND_LIMIT = 100
STOP_GROUP_PAGE_SIZE = 100


LEADING_BRACKET_PATTERN = re.compile(r"^\s*[\(\[（［][^\)\]）］]*[\)\]）］]\s*")


def strip_leading_brackets(name: str) -> str:
    text = name.strip()
    while True:
        stripped = LEADING_BRACKET_PATTERN.sub("", text, count=1)
        if stripped == text or not stripped:
            return text
        text = stripped


def stop_sort_key(stop: Record) -> tuple[str, str, str]:
    name = str(stop["bstopnm"])
    return strip_leading_brackets(name), name, str(stop["arsno"])


def stop_group_name(stop: Record) -> str:
    name = strip_leading_brackets(str(stop.get("bstopnm", "")))
    if not name:
        return "기타"
    first = name[0]
    code = ord(first)
    if 0xAC00 <= code <= 0xD7A3:
        initial = CHOSEONG_LIST[(code - 0xAC00) // 588]
        return CHOSEONG_MERGE.get(initial, initial)
    if first.isdigit():
        return "숫자"
    if first.isascii() and first.isalpha():
        return "영문"
    return "기타"


def group_stops_by_initial(stops: list[Record]) -> list[tuple[str, list[Record]]]:
    groups: dict[str, list[Record]] = {}
    for stop in stops:
        groups.setdefault(stop_group_name(stop), []).append(stop)
    for members in groups.values():
        members.sort(key=stop_sort_key)
    return [(name, groups[name]) for name in STOP_GROUP_ORDER if name in groups]


def search_stops(query: str, live: bool, base_url: str) -> list[Record]:
    all_stops = get_all_stops(live, base_url)
    if not all_stops:
        return fetch_stops(query, live, base_url)
    keyword = re.sub(r"\s+", "", query).lower()
    if not keyword:
        return all_stops
    return [
        stop for stop in all_stops
        if keyword in re.sub(r"\s+", "", str(stop["bstopnm"])).lower()
        or (keyword.isdigit() and str(stop["arsno"]).startswith(keyword))
    ]


def toggle_stop_group(token: str) -> None:
    toggled: set[str] = st.session_state.stop_group_toggled
    toggled.symmetric_difference_update({token})


def show_more_stops(token: str) -> None:
    limits: dict[str, int] = st.session_state.stop_group_limits
    limits[token] = limits.get(token, STOP_GROUP_PAGE_SIZE) + STOP_GROUP_PAGE_SIZE


def render_stop_item(stop: Record, lines: list[str]) -> None:
    label = f"{stop['bstopnm']} [ARS {stop['arsno']}]"
    if lines:
        label += f" ({', '.join(f'{line}번' for line in lines)})"
    col_open, col_star = st.columns([5, 1])
    col_open.button(
        label,
        key=f"open_s_{stop['bstopid']}",
        width="stretch",
        on_click=go_stop,
        args=(stop,),
    )
    col_star.button(
        "★" if is_favorite(*STOP_FAVORITE, stop) else "☆",
        key=f"star_s_{stop['bstopid']}",
        on_click=toggle_favorite,
        args=(*STOP_FAVORITE, stop),
    )


def render_stop_results(stops: list[Record], live: bool, base_url: str, query: str) -> None:
    st.subheader("정류장 검색", anchor=False)
    if not stops:
        st.caption("정류장 검색 결과가 없습니다.")
        return
    if len(stops) <= STOP_FLAT_LIST_LIMIT:
        lines_by_stop = get_stop_lines_map(stops, live, base_url) if len(stops) <= STOP_LINES_LOOKUP_LIMIT else {}
        st.caption(f"총 {len(stops):,}개 정류장")
        for stop in stops:
            render_stop_item(stop, lines_by_stop.get(str(stop["bstopid"]), []))
        return
    st.caption(f"총 {len(stops):,}개 정류장 (초성별)")
    default_open = len(stops) <= STOP_GROUP_AUTO_EXPAND_LIMIT
    for name, members in group_stops_by_initial(stops):
        token = f"{query.strip()}|{name}"
        is_open = default_open != (token in st.session_state.stop_group_toggled)
        st.button(
            f"{'▼' if is_open else '▶'} {name} ({len(members):,}건)",
            key=f"stop_group_{token}",
            width="stretch",
            on_click=toggle_stop_group,
            args=(token,),
        )
        if not is_open:
            continue
        limit = st.session_state.stop_group_limits.get(token, STOP_GROUP_PAGE_SIZE)
        for stop in members[:limit]:
            render_stop_item(stop, [])
        if len(members) > limit:
            st.button(
                f"더 보기 ({limit:,}/{len(members):,})",
                key=f"stop_more_{token}",
                on_click=show_more_stops,
                args=(token,),
            )


ROUTE_GROUP_ORDER = ("일반버스", "급행버스", "마을버스")
ROUTE_GROUP_AUTO_EXPAND_LIMIT = 12


def route_group_name(route: Record) -> str:
    bustype = str(route.get("bustype", "")).strip()
    return bustype or "일반버스"


def group_routes_by_type(routes: list[Record]) -> list[tuple[str, list[Record]]]:
    groups: dict[str, list[Record]] = {}
    for route in routes:
        groups.setdefault(route_group_name(route), []).append(route)
    ordered = [name for name in ROUTE_GROUP_ORDER if name in groups]
    ordered += sorted(name for name in groups if name not in ROUTE_GROUP_ORDER)
    return [(name, groups[name]) for name in ordered]


def render_route_item(route: Record) -> None:
    label = f"{route['buslinenum']}번"
    if route.get("startpoint") or route.get("endpoint"):
        label += f" — {route.get('startpoint', '')} → {route.get('endpoint', '')}"
    col_open, col_star = st.columns([5, 1])
    col_open.button(
        label,
        key=f"open_r_{route['lineid']}",
        width="stretch",
        on_click=go_route,
        args=(route,),
    )
    col_star.button(
        "★" if is_favorite(*ROUTE_FAVORITE, route) else "☆",
        key=f"star_r_{route['lineid']}",
        on_click=toggle_favorite,
        args=(*ROUTE_FAVORITE, route),
    )


ROUTE_GROUP_PAGE_SIZE = 100


def toggle_route_group(token: str) -> None:
    toggled: set[str] = st.session_state.route_group_toggled
    toggled.symmetric_difference_update({token})


def show_more_routes(token: str) -> None:
    limits: dict[str, int] = st.session_state.route_group_limits
    limits[token] = limits.get(token, ROUTE_GROUP_PAGE_SIZE) + ROUTE_GROUP_PAGE_SIZE


def render_route_results(routes: list[Record], query: str) -> None:
    st.subheader("노선 검색", anchor=False)
    if not routes:
        st.caption("노선 검색 결과가 없습니다.")
        return
    st.caption(f"총 {len(routes):,}개의 노선 (유형별)")
    default_open = len(routes) <= ROUTE_GROUP_AUTO_EXPAND_LIMIT
    for name, group in group_routes_by_type(routes):
        token = f"{query.strip()}|{name}"
        is_open = default_open != (token in st.session_state.route_group_toggled)
        st.button(
            f"{'▼' if is_open else '▶'} {name} ({len(group):,}건)",
            key=f"route_group_{token}",
            width="stretch",
            on_click=toggle_route_group,
            args=(token,),
        )
        if not is_open:
            continue
        limit = st.session_state.route_group_limits.get(token, ROUTE_GROUP_PAGE_SIZE)
        ordered = sorted(group, key=lambda route: line_sort_key(str(route.get("buslinenum", ""))))
        for route in ordered[:limit]:
            render_route_item(route)
        if len(ordered) > limit:
            st.button(
                f"더 보기 ({limit:,}/{len(ordered):,})",
                key=f"route_more_{token}",
                on_click=show_more_routes,
                args=(token,),
            )


def render_route_suggestions(query: str) -> None:
    route_suggestion = suggest_route_query(query)
    if route_suggestion:
        st.button(
            f"혹시 {route_suggestion}번 버스를 검색하셨나요?",
            key="suggest_route",
            on_click=apply_search_suggestion,
            args=(f"{route_suggestion}번", ROUTE_QUERY_KEY),
        )


def render_stop_suggestions(query: str, stops: list[Record], live: bool, base_url: str) -> None:
    if stops or not query.strip():
        return
    for position, name in enumerate(suggest_stop_names(query, live, base_url)):
        st.button(
            f"혹시 {name} 정류장을 검색하셨나요?",
            key=f"suggest_stop_{position}",
            on_click=apply_search_suggestion,
            args=(name, STOP_QUERY_KEY),
        )


REFRESH_TIMEZONE = ZoneInfo("Asia/Seoul")
REFRESH_STORAGE_KEY = "busanbus_refresh_v1"
REFRESH_MAX_SAVED = 200


def stop_refresh_target(stop: Record) -> str:
    return f"stop:{stop['bstopid']}"


def route_refresh_target(route: Record) -> str:
    return f"route:{route['lineid']}"


def refresh_nonce(target: str) -> int:
    moment = st.session_state.refresh_times.get(target)
    return int(moment.timestamp() * 1000) if moment else 0


def refresh_targets(targets: tuple[str, ...]) -> None:
    now = datetime.now(REFRESH_TIMEZONE)
    refreshed = False
    wait_seconds = 0
    for target in targets:
        last = st.session_state.refresh_times.get(target)
        if last is not None:
            elapsed = (now - last).total_seconds()
            if elapsed < REFRESH_MIN_INTERVAL_SECONDS:
                wait_seconds = max(wait_seconds, math.ceil(REFRESH_MIN_INTERVAL_SECONDS - elapsed))
                continue
        st.session_state.refresh_times[target] = now
        refreshed = True
    if refreshed:
        st.session_state.refresh_dirty = True
    elif wait_seconds:
        st.toast(f"방금 새로고침했습니다. {wait_seconds}초 뒤에 다시 눌러 주세요.")


def format_refresh_time(moment: datetime) -> str:
    local = moment.astimezone(REFRESH_TIMEZONE)
    period = "오전" if local.hour < 12 else "오후"
    hour = local.hour % 12 or 12
    return f"{period} {hour}:{local.minute:02d}분에 새로고침함"


def render_refresh_caption(targets: tuple[str, ...]) -> None:
    moments = [st.session_state.refresh_times[t] for t in targets if t in st.session_state.refresh_times]
    if moments:
        st.caption(format_refresh_time(max(moments)))


def render_refresh_button(label: str, key: str, targets: tuple[str, ...]) -> None:
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.button(label, key=key, on_click=refresh_targets, args=(targets,))
        render_refresh_caption(targets)


def favorite_stop_targets() -> tuple[str, ...]:
    return tuple(stop_refresh_target(stop) for stop in st.session_state.fav_stops)


def render_api_status_notice() -> None:
    status = guard_status()
    if status["blocked"]:
        st.error(
            f"오늘 {', '.join(status['blocked'])} 조회 한도를 모두 사용했습니다. "
            "이미 불러온 정보만 보여드리며, 한국 시간 자정 이후에 다시 이용할 수 있습니다."
        )
    elif status["ratio"] >= USAGE_NOTICE_RATIO:
        interval = ARRIVAL_BASE_TTL_SECONDS * guard_ttl_multiplier()
        st.info(
            f"오늘 호출량이 많아(약 {int(status['ratio'] * 100)}%) "
            f"도착 정보와 버스 위치는 약 {interval}초 간격으로 갱신됩니다."
        )
    if status["paused_seconds"] > 0:
        st.warning(
            f"비정상적으로 많은 요청이 감지되어 약 {status['paused_seconds']}초 동안 새 정보 조회를 잠시 멈췄습니다. "
            "이미 불러온 정보는 계속 보입니다."
        )


def session_throttle_seconds() -> int:
    now = time.time()
    state = st.session_state
    if now < state.throttled_until:
        return math.ceil(state.throttled_until - now)
    runs = [moment for moment in state.run_times if now - moment <= SESSION_RUN_WINDOW_SECONDS]
    runs.append(now)
    state.run_times = runs
    if len(runs) > SESSION_RUN_LIMIT:
        state.throttled_until = now + SESSION_PAUSE_SECONDS
        state.run_times = []
        return SESSION_PAUSE_SECONDS
    return 0


GUIDE_COLLAPSE_TOKEN = "__guide__"
USAGE_GUIDE_BODY = """
- **홈**: 즐겨찾기한 정류장과 노선만 모아 보여줍니다. 정류장별 실시간 도착 정보를 바로 확인하세요.
- **검색**: '정류장' 화면에서 정류장 이름이나 ARS 번호를, '노선' 화면에서 버스 번호를 찾습니다. 찾은 뒤에도 같은 화면에서 계속 다른 정류장·노선을 찾을 수 있습니다. 오타가 있으면 "혹시 ○○를 검색하셨나요?"로 알려드립니다.
- **즐겨찾기**: ☆를 누르면 홈에 저장되고, 🗑️로 삭제합니다. ≡ 버튼에서 보고 싶은 노선만 고를 수 있습니다.
- **도착 정보**: 노선 아래 작은 글씨는 다음 정류장 방면(반대편 정류장은 ARS 번호로 구분)입니다. 새로고침 버튼 옆에 마지막 새로고침 시각이 표시됩니다.
- **목록**: 정류장은 초성별, 노선은 유형별로 접고 펼 수 있습니다.
- **노선 화면**: 버스 위치를 지도로 보여줍니다(초록색은 저상버스). 사이드바 '내 위치'를 누르면 내 위치 기준으로 볼 수 있습니다.

**이런 원리로 동작해요**
- 부산 BIMS 공공 API에서 실시간으로 가져오며, 같은 조회는 잠시 저장해 두어 빠르게 보여줍니다.
- 즐겨찾기와 설정은 이 브라우저에만 저장됩니다. 다른 기기에서는 따로 설정해야 합니다.
- 심야·새벽에는 운행 버스가 없어 지도 정보가 비어 있을 수 있습니다.
"""


def render_usage_guide() -> None:
    is_collapsed = GUIDE_COLLAPSE_TOKEN in st.session_state.fav_collapsed
    with st.container(border=True, key="guide_box"):
        with st.container(key="favrow_guide"):
            col_title, col_toggle = st.columns([5, 1])
            col_title.markdown(":material/info: **이렇게 사용하세요**")
            col_toggle.button(
                ":material/keyboard_arrow_up:" if is_collapsed else ":material/keyboard_arrow_down:",
                key="fp_toggle_guide",
                help="사용법 펼치기" if is_collapsed else "사용법 접기",
                on_click=toggle_favorite_collapse,
                args=(GUIDE_COLLAPSE_TOKEN,),
            )
        if not is_collapsed:
            st.markdown(USAGE_GUIDE_BODY)


def render_home(live: bool, base_url: str) -> None:
    col_head, col_guide = st.columns([1.35, 1])
    with col_head:
        st.title("부산 버스정보시스템 (Busan BIMS)", anchor=False)
        st.caption("공공데이터 오픈API 활용가이드 v2.0 기준 — 즐겨찾기 홈 화면")
        render_api_status_notice()
    with col_guide:
        render_usage_guide()

    st.subheader("즐겨찾기", anchor=False)
    render_refresh_button("도착 정보 새로고침", "home_refresh", favorite_stop_targets())
    col_stops, col_routes = st.columns(2)
    with col_stops:
        st.markdown("**즐겨찾기 정류장**")
        render_favorite_stop_boxes(live, base_url)
    with col_routes:
        st.markdown("**즐겨찾기 노선**")
        render_favorite_route_buttons()


def toggle_favorite_collapse(bstopid: str) -> None:
    collapsed: set[str] = st.session_state.fav_collapsed
    collapsed.symmetric_difference_update({bstopid})
    st.session_state.collapsed_dirty = True


def render_stop_card(item: Record, stop: Record, index: int, direction: str = "") -> None:
    with st.container(border=True):
        col_line, col_front, col_rear, col_action = st.columns([2, 2.5, 2.5, 2])
        col_line.subheader(f"{item.get('lineno', '-')}번", anchor=False)
        col_line.caption(f"{item.get('bustype', '')}" + (f" · {direction}" if direction else ""))

        front_type = "저상" if str(item.get("lowplate1", "")) == "1" else "일반"
        col_front.markdown("**앞차 도착정보**")
        col_front.write(format_eta_label(str(item.get("min1", "")), str(item.get("station1", ""))))
        col_front.caption(f"차량번호: {item.get('carno1') or '-'} ({front_type})")

        col_rear.markdown("**뒷차 도착정보**")
        if item.get("min2") or item.get("station2") or item.get("carno2"):
            rear_type = "저상" if str(item.get("lowplate2", "")) == "1" else "일반"
            col_rear.write(format_eta_label(str(item.get("min2", "")), str(item.get("station2", ""))))
            col_rear.caption(f"차량번호: {item.get('carno2') or '-'} ({rear_type})")
        else:
            col_rear.caption("뒷차 정보 없음")

        with col_action:
            st.write("")
            route_info = {
                "lineid": item.get("lineid", ""),
                "buslinenum": item.get("lineno", ""),
                "bustype": item.get("bustype", ""),
                "startpoint": "",
                "endpoint": item.get("nodenm", stop["bstopnm"]),
            }
            st.button(
                "노선 버스 위치 지도",
                key=f"map_btn_{item.get('lineid', index)}_{index}",
                width="stretch",
                on_click=go_route,
                args=(route_info,),
            )


def render_stop(live: bool, base_url: str) -> None:
    col_search, col_detail = st.columns([1, 1.8])
    with col_search:
        query = st.text_input(
            "정류장 이름 또는 ARS 번호 검색",
            key=STOP_QUERY_KEY,
            placeholder="예: 부산시청, 13708",
        )
        stops = search_stops(query, live, base_url)
        render_stop_suggestions(query, stops, live, base_url)
        render_stop_results(stops, live, base_url, query)
    with col_detail:
        render_stop_detail(live, base_url)


def render_stop_detail(live: bool, base_url: str) -> None:
    stop = st.session_state.selected_stop
    col_title, col_favorite = st.columns([5, 1])
    with col_title:
        st.title(f"정류장: {stop['bstopnm']}", anchor=False)
        st.caption(f"정류소ID: {stop['bstopid']} | ARS 번호: {stop['arsno']} | 구분: {stop.get('stoptype', '일반')}")
    with col_favorite:
        st.button(
            "★ 해제" if is_favorite(*STOP_FAVORITE, stop) else "☆ 추가",
            key="cur_s_star",
            width="stretch",
            on_click=toggle_favorite,
            args=(*STOP_FAVORITE, stop),
        )

    render_refresh_button("도착 정보 새로고침", "stop_refresh", (stop_refresh_target(stop),))
    mode = st.radio("도착정보 조회 기준", [ARRIVAL_BY_STOP_ID, ARRIVAL_BY_ARS], horizontal=True)

    arrivals = fetch_stop_arrivals(
        str(stop["bstopid"]),
        str(stop["arsno"]),
        mode,
        live,
        base_url,
        refresh_nonce(stop_refresh_target(stop)),
        cache_bucket(ARRIVAL_BASE_TTL_SECONDS),
    )
    if not arrivals:
        st.info("현재 도착 예정 버스 정보가 없습니다.")
        return

    ordered = sorted(arrivals, key=lambda row: eta_sort_key(str(row.get("min1", ""))))
    st.subheader(f"경유 노선 실시간 도착 정보 ({len(ordered)}개 노선)", anchor=False)
    directions = build_direction_labels(stop, ordered, live, base_url)
    for index, item in enumerate(ordered):
        render_stop_card(item, stop, index, directions.get(str(item.get("lineno", "")).strip(), ""))


def render_route_tables(df_all: pd.DataFrame, df_buses: pd.DataFrame) -> None:
    col_buses, col_stations = st.columns(2)
    with col_buses:
        st.subheader(f"현재 운행 중 버스 ({len(df_buses)}대)", anchor=False)
        st.caption("정류장 순서: 이 노선의 정류장 목록에서 버스가 있는 정류장의 번호입니다.")
        if df_buses.empty:
            st.caption("현재 좌표가 잡힌 운행 차량이 없습니다.")
        else:
            st.dataframe(
                df_buses[["carno", "bstopnm", "bstopidx", "heading_deg", "gpsym", "lowplate_ox"]].rename(
                    columns={
                        "carno": "차량번호",
                        "bstopnm": "위치 정류장",
                        "bstopidx": "정류장 순서",
                        "heading_deg": "진행방위",
                        "gpsym": "GPS시간",
                        "lowplate_ox": "저상",
                    }
                ),
                width="stretch",
                hide_index=True,
            )

    with col_stations:
        st.subheader(f"노선 정류소 목록 ({len(df_all)}개)", anchor=False)
        st.caption("회차점인 정류장은 이름 옆에 (회차점)으로 표시됩니다.")
        stations = df_all[["bstopidx", "bstopnm", "arsno", "nodekn", "rpoint"]].copy()
        is_turning_point = stations["rpoint"].map(lambda value: str(value).strip() == "1")
        stations.loc[is_turning_point, "bstopnm"] = stations.loc[is_turning_point, "bstopnm"] + " (회차점)"
        st.dataframe(
            stations.drop(columns=["rpoint"]).rename(
                columns={
                    "bstopidx": "정류장 순서",
                    "bstopnm": "정류소명",
                    "arsno": "ARS",
                    "nodekn": "노드구분",
                }
            ),
            width="stretch",
            hide_index=True,
        )


def render_route(live: bool, base_url: str) -> None:
    col_search, col_detail = st.columns([1, 2])
    with col_search:
        query = st.text_input(
            "버스 번호 검색",
            key=ROUTE_QUERY_KEY,
            placeholder="예: 179, 100번, 1010",
        )
        routes = fetch_routes(normalize_route_query(query), live, base_url)
        render_route_suggestions(query)
        render_route_results(routes, query)
    with col_detail:
        render_route_detail(live, base_url)


def render_route_detail(live: bool, base_url: str) -> None:
    route = st.session_state.selected_route
    col_title, col_favorite = st.columns([5, 1])
    with col_title:
        st.title(f"노선: {route.get('buslinenum', '')}번", anchor=False)
        meta = [f"노선ID: {route.get('lineid', '')}"]
        if route.get("bustype"):
            meta.append(f"종류: {route['bustype']}")
        if route.get("startpoint") or route.get("endpoint"):
            meta.append(f"기점→종점: {route.get('startpoint', '')} → {route.get('endpoint', '')}")
        if route.get("headway"):
            meta.append(f"배차간격: {route['headway']}분")
        st.caption(" | ".join(meta))
    with col_favorite:
        st.button(
            "★ 해제" if is_favorite(*ROUTE_FAVORITE, route) else "☆ 추가",
            key="cur_r_star",
            width="stretch",
            on_click=toggle_favorite,
            args=(*ROUTE_FAVORITE, route),
        )

    render_refresh_button("실시간 버스 위치 새로고침", "route_refresh", (route_refresh_target(route),))

    records = fetch_route_stations_and_buses(
        str(route["lineid"]),
        live,
        base_url,
        refresh_nonce(route_refresh_target(route)),
        cache_bucket(ROUTE_BASE_TTL_SECONDS),
    )
    if not records:
        st.info("조회된 노선 정류소 및 버스 위치 데이터가 없습니다.")
        return

    df_all, df_coords, df_buses = prepare_route_data(records)
    my_loc = st.session_state.get("my_loc")
    focus_me = bool(my_loc) and st.session_state.get("focus_me", False)

    st.subheader("실시간 운행 버스 위치 지도", anchor=False)
    view = build_view_state(df_coords, df_buses, my_loc, focus_me)
    if view is None:
        st.info("지도에 표시할 좌표 데이터가 없습니다.")
        st.caption("심야 및 새벽 시간대에는 지도 정보가 제공되지 않을 수 있습니다.")
    else:
        st.pydeck_chart(
            pdk.Deck(
                layers=build_route_layers(df_coords, df_buses, my_loc),
                initial_view_state=view,
                tooltip={"text": "{tip}"},
            ),
            width="stretch",
            key=f"route_map_{route.get('lineid', '')}_{st.session_state.get('map_nonce', 0)}",
        )
        render_map_legend()

    render_route_tables(df_all, df_buses)


LOCATION_PRIVACY_NOTE = """
위 버튼을 누르고 브라우저의 위치 권한을 허용하면, 지도에 내 위치를 표시할 수 있습니다.

**내 위치는 이렇게 사용됩니다**
- 지도에 '내 위치' 점을 찍고, 지도를 내 위치 중심으로 옮기는 데에만 사용합니다.
- 버튼을 누르고 직접 허용한 경우에만 확인합니다. 허용하지 않으면 위치를 받지 않습니다.

**안전한 이유**
- 위치는 지금 보고 있는 화면의 임시 메모리에만 있으며, 새로고침하거나 창을 닫으면 사라집니다.
- 이 앱은 위치를 서버 저장소나 데이터베이스, 브라우저 저장 공간에 저장하지 않습니다.
- 부산 버스 API 등 외부로 보내지 않으며, 다른 사용자에게도 보이지 않습니다.
- 브라우저 설정에서 언제든 위치 권한을 취소할 수 있습니다.
"""


def render_location_controls() -> None:
    st.markdown("**내 위치**")
    location = streamlit_geolocation()
    if location and location.get("latitude") is not None and location.get("longitude") is not None:
        st.session_state.my_loc = {
            "lat": float(location["latitude"]),
            "lon": float(location["longitude"]),
        }

    if st.session_state.get("my_loc"):
        st.button("지도를 내 위치 중심으로", key="btn_focus_me", width="stretch", on_click=request_focus_me)
        if st.session_state.get("focus_me"):
            st.button("노선 중심으로 되돌리기", key="btn_focus_route", width="stretch", on_click=clear_focus_me)
    st.caption(LOCATION_PRIVACY_NOTE)


def render_sidebar(live: bool) -> None:
    with st.sidebar:
        st.header("화면 이동", anchor=False)
        st.radio("메뉴", PAGES, key="page")

        st.divider()
        render_base_url()
        if not live:
            st.caption('`.streamlit/secrets.toml` 또는 Streamlit Secrets에 `busankey`를 설정하면 실데이터를 호출합니다.')

        st.divider()
        render_location_controls()


PAGE_RENDERERS = {
    PAGE_HOME: render_home,
    PAGE_STOP: render_stop,
    PAGE_ROUTE: render_route,
}


HIDDEN_LINES_STORAGE_KEY = "busanbus_hidden_lines_v1"
COLLAPSED_STORAGE_KEY = "busanbus_collapsed_v1"


def decode_stored_json(raw: Any) -> Any:
    data = raw
    for _ in range(3):
        if isinstance(data, (str, bytes)):
            try:
                data = json.loads(data)
            except ValueError:
                return None
    return data


def parse_stored_favorites(raw: Any) -> tuple[list[Record], list[Record]] | None:
    data = decode_stored_json(raw)
    if not isinstance(data, dict):
        return None
    stops = [item for item in data.get("stops", []) if isinstance(item, dict) and "bstopid" in item]
    routes = [item for item in data.get("routes", []) if isinstance(item, dict) and "lineid" in item]
    return stops, routes


def parse_stored_refresh_times(raw: Any) -> dict[str, datetime] | None:
    data = decode_stored_json(raw)
    if not isinstance(data, dict):
        return None
    times: dict[str, datetime] = {}
    for target, value in data.items():
        try:
            moment = datetime.fromisoformat(str(value))
        except ValueError:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=REFRESH_TIMEZONE)
        times[str(target)] = moment
    return times


def parse_stored_hidden_lines(raw: Any) -> dict[str, list[str]] | None:
    data = decode_stored_json(raw)
    if not isinstance(data, dict):
        return None
    return {
        str(stop_id): [str(line) for line in lines]
        for stop_id, lines in data.items()
        if isinstance(lines, list) and lines
    }


def favorites_payload() -> str:
    return json.dumps(
        {"stops": st.session_state.fav_stops, "routes": st.session_state.fav_routes},
        ensure_ascii=False,
    )


def refresh_payload() -> str:
    newest = sorted(st.session_state.refresh_times.items(), key=lambda item: item[1], reverse=True)
    return json.dumps(
        {target: moment.isoformat() for target, moment in newest[:REFRESH_MAX_SAVED]},
        ensure_ascii=False,
    )


def collapsed_payload() -> str:
    return json.dumps(sorted(st.session_state.fav_collapsed), ensure_ascii=False)


def apply_stored_collapsed(raw: Any) -> bool:
    data = decode_stored_json(raw)
    if not isinstance(data, list):
        return False
    st.session_state.fav_collapsed = {str(item) for item in data}
    return True


def hidden_payload() -> str:
    return json.dumps(st.session_state.hidden_lines, ensure_ascii=False)


def apply_stored_favorites(raw: Any) -> bool:
    parsed = parse_stored_favorites(raw)
    if parsed is None:
        return False
    st.session_state.fav_stops, st.session_state.fav_routes = parsed
    return True


def apply_stored_refresh(raw: Any) -> bool:
    parsed = parse_stored_refresh_times(raw)
    if parsed is None:
        return False
    st.session_state.refresh_times = {**parsed, **st.session_state.refresh_times}
    return True


def apply_stored_hidden(raw: Any) -> bool:
    parsed = parse_stored_hidden_lines(raw)
    if parsed is None:
        return False
    st.session_state.hidden_lines = {**parsed, **st.session_state.hidden_lines}
    for key in [name for name in st.session_state if str(name).startswith("vis_")]:
        del st.session_state[key]
    return True


def sync_storage_item(storage: LocalStorage, name: str, storage_key: str, make_payload: Any, apply_stored: Any) -> bool:
    state = st.session_state
    if state[f"{name}_dirty"]:
        state[f"{name}_save_count"] += 1
        storage.setItem(storage_key, make_payload(), key=f"{name}_save_{state[f'{name}_save_count']}")
        state[f"{name}_dirty"] = False
        state[f"{name}_loaded"] = True
        return False
    if state[f"{name}_loaded"]:
        return False
    try:
        stored = storage.getItem(storage_key)
    except Exception:
        return False
    if stored is None:
        return False
    state[f"{name}_loaded"] = True
    return bool(apply_stored(stored))


def sync_browser_storage() -> None:
    storage = LocalStorage()
    changed = [
        sync_storage_item(storage, "fav", FAVORITES_STORAGE_KEY, favorites_payload, apply_stored_favorites),
        sync_storage_item(storage, "refresh", REFRESH_STORAGE_KEY, refresh_payload, apply_stored_refresh),
        sync_storage_item(storage, "hidden", HIDDEN_LINES_STORAGE_KEY, hidden_payload, apply_stored_hidden),
        sync_storage_item(storage, "collapsed", COLLAPSED_STORAGE_KEY, collapsed_payload, apply_stored_collapsed),
    ]
    if any(changed):
        st.rerun()


def main() -> None:
    ACTIVE_GUARD["state"] = api_guard_state()
    init_state()
    wait_seconds = session_throttle_seconds()
    if wait_seconds:
        st.warning(f"짧은 시간에 요청이 너무 많아 약 {wait_seconds}초 동안 화면 갱신을 잠시 멈췄습니다. 잠시 후 다시 시도해 주세요.")
        st.stop()
    inject_css()

    live = bool(get_api_key())
    render_sidebar(live)
    PAGE_RENDERERS[st.session_state.page](live, DEFAULT_BASE_URL)
    sync_browser_storage()


if __name__ == "__main__":
    main()
