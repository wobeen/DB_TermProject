"""Pure presentation and validation helpers used by the Tk career explorer."""

from __future__ import annotations

import re
import zlib
from bisect import bisect_left
from datetime import date, timedelta
from typing import Iterable, Mapping

# 화면 라벨 -> DB pos_group (빈 값 = 전체)
POS_LABELS = {"": "", "골키퍼": "GK", "수비수": "DF", "미드필더": "MF", "공격수": "FW"}
POS_KO = {"GK": "골키퍼", "DF": "수비수", "MF": "미드필더", "FW": "공격수"}

TITLE = "축구 선수 커리어 탐색기"
DESCRIPTION = "Transfermarkt 공개 데이터로 선수의 이적, 시즌 기록, 시장가치 커리어를 찾아봅니다."

_WORD_FIX = {
    "uefa": "UEFA", "fa": "FA", "dfb": "DFB", "knvb": "KNVB", "laliga": "LaLiga", "j1": "J1",
    "hnl": "HNL", "supersport": "SuperSport", "liga-mx": "Liga MX", "mls": "MLS",
}


def parse_int(value: object, label: str, lo: int, hi: int, *, blank: int | None = None) -> int | None:
    text = str(value or "").strip().replace(",", "")
    if not text:
        return blank
    try:
        number = int(text)
    except ValueError as exc:
        raise ValueError(f"{label}: 숫자를 입력해 주세요.") from exc
    if not lo <= number <= hi:
        raise ValueError(f"{label}: 범위({lo}~{hi}) 안의 값을 입력해 주세요.")
    return number


def pos_group_of(label: str) -> str | None:
    return POS_LABELS.get(label or "") or None


def season_label(season: object) -> str:
    """2024 -> '2024/25' (시즌 시작 연도)."""
    if season is None or season == "":
        return "-"
    y = int(season)
    return f"{y}/{(y + 1) % 100:02d}"


def competition_name(slug: str | None) -> str:
    """'premier-league' -> 'Premier League', 'uefa-champions-league' -> 'UEFA Champions League'."""
    if not slug:
        return "-"
    words = []
    for w in slug.split("-"):
        words.append(_WORD_FIX.get(w, w[:1].upper() + w[1:]))
    return " ".join(words)


def eur(value: object) -> str:
    if value is None:
        return "-"
    amount = float(value)
    if abs(amount) >= 1_000_000:
        return f"€{amount / 1_000_000:.1f}M"
    if amount == 0:
        return "€0"
    return f"€{amount / 1_000:.0f}K"


def fee_text(fee: object) -> str:
    """이적료: 알 수 없으면 '-'. 데이터에 이적 유형 컬럼이 없으므로 '자유 이적'/'임대'는 추정하지 않는다."""
    return "-" if fee is None else eur(fee)


def banner_text(cutoff: Mapping) -> str:
    season = cutoff.get("season")
    tail = f"({season_label(season)} 시즌까지, 이후 이적 미반영)" if season is not None else "(이후 이적 미반영)"
    return f"데이터 기준 경기 {cutoff.get('game') or '-'}, 시장가치 {cutoff.get('valuation') or '-'} {tail}"


def coverage_note(summary: Mapping) -> str:
    parts = [f"유럽 1부 {summary.get('covered_leagues', 0)}개 리그"]
    types = set(summary.get("types", ()))
    if "domestic_cup" in types:
        parts.append("국내컵")
    if summary.get("has_uefa"):
        parts.append("UEFA 대회")
    if "national_team_competition" in types:
        parts.append("주요 국가대항전")
    return ", ".join(parts) + "만 수록. 그 외 리그(MLS, K리그 등) 기록은 없음."


def no_league_note(summary: Mapping) -> str:
    return (f"이 선수는 수록된 리그(유럽 1부 {summary.get('covered_leagues', 0)}개) 경기 기록이 없습니다. "
            "이적 이력과 시장가치만 표시합니다.")


EMPTY_SEARCH = "조건에 맞는 선수가 없습니다. 이름 일부나 구단 이름으로 다시 찾아보세요."


def transfer_rows(rows: Iterable[Mapping]) -> list[tuple]:
    """transfer_history 결과 -> 표 행 (날짜, 시즌, 이전 → 이후, 이적료, 당시 시장가치)."""
    out = []
    for r in rows:
        date = r["transfer_date"] + (" (예정)" if r.get("upcoming") else "")
        out.append((date, r.get("transfer_season") or "-",
                    f"{r.get('from_club') or '-'} → {r.get('to_club') or '-'}",
                    fee_text(r.get("fee_eur")), eur(r.get("market_value_eur"))))
    return out


def season_groups(rows: Iterable[Mapping]) -> list[dict]:
    """career_seasons 결과 -> 시즌·구단별 부모 행(합계)과 대회별 자식 행.

    값 순서: 출전, 선발, 분, 골, 도움, 경고, 퇴장. 선발은 라인업 데이터가 없으면 '-'.
    """
    keys = ("apps", "starts", "minutes", "goals", "assists", "yellow", "red")
    groups: dict[tuple, dict] = {}
    for r in rows:
        if r.get("is_subtotal"):
            continue
        g = groups.setdefault((r["season"], r["club_id"]), {
            "season": season_label(r["season"]), "club": r["club_name"], "children": [], "src": []})
        g["children"].append((competition_name(r["competition_slug"]), tuple(_cell(r[k]) for k in keys)))
        g["src"].append(r)
    out = []
    for g in groups.values():
        src = g.pop("src")
        totals = []
        for k in keys:
            vals = [r[k] for r in src if r[k] is not None]
            totals.append(_cell(sum(vals) if vals else None))
        g["values"] = tuple(totals)
        out.append(g)
    return out


def _cell(value: object) -> object:
    return "-" if value is None else value


def season_chart_series(rows: Iterable[Mapping]) -> dict:
    """소계 행에서 시즌별 (분, 골+도움) 시리즈. 리그만/전체 대회 두 벌을 만들 때 각각 호출."""
    subs = [r for r in rows if r.get("is_subtotal")]
    subs.sort(key=lambda r: r["season"])
    return {"seasons": [season_label(r["season"]) for r in subs],
            "minutes": [r["minutes"] for r in subs],
            "ga": [r["goals"] + r["assists"] for r in subs]}


def valuation_series(rows: Iterable[Mapping]) -> dict:
    ordered = sorted(rows, key=lambda row: row.get("date") or "")
    dates = [row.get("date") for row in ordered]
    values = [row.get("market_value_eur") for row in ordered]
    peak = None
    if ordered:
        peak = dict(max(ordered, key=lambda row: (row.get("market_value_eur") or -1, row.get("date") or "")))
    return {"dates": dates, "values": values, "peak": peak}


def club_moves(transfers: Iterable[Mapping]) -> list[tuple[str, str, float | None]]:
    """구단이 바뀐 이적의 (날짜, 도착 구단, 이적료). 도착 구단이 없는 행은 제외."""
    return [(t["transfer_date"], t["to_club"], t.get("fee_eur")) for t in transfers
            if t.get("to_club") and t.get("from_club_id") != t.get("to_club_id")]


def tenures(transfers: Iterable[Mapping], cutoff: str) -> list[dict]:
    """이적 이력 -> 구단 재직 구간. 첫 이적일부터 cutoff 까지 빈틈·겹침 없이 이어진다.

    각 구간: club, start, end(ISO 날짜), color(0/1: 위치 기준으로 번갈아 — 이웃 블록과 색이 겹치지 않게 —,
    복귀한 구단은 그게 이웃과 같은 색이 되지 않을 때만 첫 재직 때의 색을 유지), fee(그 구간을 시작한 이적의 이적료). cutoff 이후(예정) 이적과 도착 구단이 없는 행은 무시한다.
    """
    moves = sorted((t for t in transfers if t.get("to_club") and t["transfer_date"] <= cutoff),
                   key=lambda t: (t["transfer_date"], t.get("transfer_id") or 0))
    kept: list[Mapping] = []
    for t in moves:
        if kept and kept[-1]["transfer_date"] == t["transfer_date"]:
            kept[-1] = t                       # 같은 날 여러 이적이면 마지막 도착지만
        else:
            kept.append(t)
    colors: dict = {}
    out: list[dict] = []
    for i, t in enumerate(kept):
        key = t.get("to_club_id") if t.get("to_club_id") is not None else t["to_club"]
        end = kept[i + 1]["transfer_date"] if i + 1 < len(kept) else cutoff
        if end <= t["transfer_date"]:
            continue
        prev = out[-1]["color"] if out else None
        if key in colors:
            color = colors[key]
            if color == prev:              # 이웃 블록과 같은 색이 되면 다른 색으로 (이번 블록만)
                color = 1 - color
        else:
            color = 0 if prev is None else 1 - prev
            colors[key] = color
        out.append({"club": t["to_club"], "start": t["transfer_date"], "end": end,
                    "color": color, "fee": t.get("fee_eur")})
    return out


YOUTH_LABEL = "유스"
_PHRASES = ("Club de Fútbol", "Football Club", "de Fútbol", "Bayer 04")
_GENERIC = {"FC", "CF", "AFC", "SC", "SL", "SV", "Club", "Football", "Calcio"}
_NUMBER = re.compile(r"^\d+\.?$")          # 04, 1909, '1.' 같은 숫자 토큰


def shorten_club(name: str) -> str:
    """차트 띠 전용 이름 줄이기: 'Los Angeles Football Club' -> 'Los Angeles', 'Bayer 04 Leverkusen' -> 'Leverkusen'.

    구 표기(Football Club, de Fútbol …)와 앞뒤의 FC/SC/SL/SV 같은 일반 토큰, 설립 연도 숫자를 뗀다. 다 떼면 원래 이름.
    """
    text = name
    for phrase in _PHRASES:
        text = text.replace(phrase, " ")
    words = text.split()
    while words and (words[0] in _GENERIC or _NUMBER.match(words[0])):
        words.pop(0)
    while words and (words[-1] in _GENERIC or _NUMBER.match(words[-1])):
        words.pop()
    return " ".join(words) or name


def strip_start(first_transfer: str, first_valuation: str | None) -> str:
    """띠/시장가치 공통 x 축 시작일: max(첫 이적일, 첫 시장가치일 - 1년)."""
    if not first_valuation:
        return first_transfer
    earliest = (date.fromisoformat(first_valuation) - timedelta(days=365)).isoformat()
    return max(first_transfer, earliest)


def collapse_youth(blocks: list[dict], first_valuation: str | None, first_appearance: str | None) -> list[dict]:
    """첫 시장가치일/첫 출전일 중 이른 날 이전에 끝난 재직 구간을 하나의 '유스' 블록(color=2)으로 합친다."""
    marks = [d for d in (first_valuation, first_appearance) if d]
    if not marks or not blocks:
        return blocks
    boundary = min(marks)
    youth = [b for b in blocks if b["end"] <= boundary]
    if not youth:
        return blocks
    merged = {"club": YOUTH_LABEL, "start": youth[0]["start"], "end": youth[-1]["end"], "color": 2,
              "fee": None, "youth": True}
    return [merged] + blocks[len(youth):]


def fit_label(name: str, available: float, measure, min_chars: int = 3) -> str | None:
    """블록 폭(available) 안에 들어가는 라벨. 안 들어가면 '…' 로 줄이고, 3글자('…' 포함)도 안 들어가면 None.

    measure(text) -> 그 글자열의 폭(같은 단위). 폭은 렌더러가 잰 값을 넣는다.
    """
    if not name:
        return None
    if measure(name) <= available:
        return name
    for total in range(len(name) - 1, min_chars - 1, -1):      # total: '…' 를 포함한 글자 수
        text = name[: total - 1].rstrip() + "…"
        if measure(text) <= available:
            return text
    return None


# --- 포메이션과 포지션 코드 ---------------------------------------------------------------
# 코드 -> player.sub_position (Transfermarkt 등록 주 포지션). 순서는 화면 표시 순서.
POSITION_SUBS = {
    "GK": ("Goalkeeper",),
    "LB": ("Left-Back",), "RB": ("Right-Back",), "CB": ("Centre-Back",),
    "LWB": ("Left-Back", "Left Midfield"), "RWB": ("Right-Back", "Right Midfield"),
    "DM": ("Defensive Midfield",), "CM": ("Central Midfield",),
    "LM": ("Left Midfield", "Left Winger"), "RM": ("Right Midfield", "Right Winger"),
    "AMC": ("Attacking Midfield", "Second Striker"),
    "AML": ("Left Winger",), "AMR": ("Right Winger",),
    "ST": ("Centre-Forward", "Second Striker"),
}
# sub_position -> 대표 코드 (결과 표/프로필에 보이는 코드). 여러 코드에 걸치면 가장 흔한 쪽.
SUB_TO_CODE = {
    "Goalkeeper": "GK", "Left-Back": "LB", "Right-Back": "RB", "Centre-Back": "CB",
    "Defensive Midfield": "DM", "Central Midfield": "CM", "Left Midfield": "LM", "Right Midfield": "RM",
    "Attacking Midfield": "AMC", "Left Winger": "AML", "Right Winger": "AMR",
    "Centre-Forward": "ST", "Second Striker": "ST",
}
NO_FORMATION = "선택 안 함"
# 아래(수비)에서 위(공격) 순서. GK 줄은 모든 포메이션에 공통으로 맨 아래에 붙는다.
FORMATIONS = {
    "4-4-2": (("LB", "CB", "CB", "RB"), ("LM", "CM", "CM", "RM"), ("ST", "ST")),
    "4-3-3": (("LB", "CB", "CB", "RB"), ("CM", "DM", "CM"), ("AML", "ST", "AMR")),
    "4-2-3-1": (("LB", "CB", "CB", "RB"), ("DM", "DM"), ("AML", "AMC", "AMR"), ("ST",)),
    "4-1-4-1": (("LB", "CB", "CB", "RB"), ("DM",), ("LM", "CM", "CM", "RM"), ("ST",)),
    "4-4-1-1": (("LB", "CB", "CB", "RB"), ("LM", "CM", "CM", "RM"), ("AMC",), ("ST",)),
    "3-5-2": (("CB", "CB", "CB"), ("LWB", "CM", "DM", "CM", "RWB"), ("ST", "ST")),
    "3-4-3": (("CB", "CB", "CB"), ("LWB", "CM", "CM", "RWB"), ("AML", "ST", "AMR")),
    "5-3-2": (("LWB", "CB", "CB", "CB", "RWB"), ("CM", "DM", "CM"), ("ST", "ST")),
    "5-4-1": (("LWB", "CB", "CB", "CB", "RWB"), ("LM", "CM", "CM", "RM"), ("ST",)),
}


def formation_rows(formation: str) -> list[tuple[str, ...]]:
    """GK 줄을 포함한 줄 목록(아래 -> 위). 모르는 이름이면 빈 목록."""
    rows = FORMATIONS.get(formation)
    return [("GK",), *rows] if rows else []


def sub_positions_for(codes: Iterable[str]) -> list[str]:
    """선택한 코드들의 sub_position 합집합 (중복 없이, 코드 순서대로)."""
    out: list[str] = []
    for code in codes:
        for sub in POSITION_SUBS.get(code, ()):
            if sub not in out:
                out.append(sub)
    return out


def position_code(sub_position: str | None) -> str | None:
    return SUB_TO_CODE.get(sub_position or "")


def position_label(pos_group: str | None, sub_position: str | None) -> str:
    """결과 표의 포지션 칸: 'AMR 공격수'. 코드가 없으면 그룹 이름만."""
    group = POS_KO.get(pos_group, "-")
    code = position_code(sub_position)
    return f"{code} {group}" if code else group


# --- 국적 연관검색 ------------------------------------------------------------------------
COUNTRY_ALIASES = {
    "한국": "Korea, South", "대한민국": "Korea, South", "남한": "Korea, South", "북한": "Korea, North",
    "일본": "Japan", "중국": "China", "잉글랜드": "England", "영국": "England", "스코틀랜드": "Scotland",
    "웨일스": "Wales", "스페인": "Spain", "독일": "Germany", "프랑스": "France", "이탈리아": "Italy",
    "브라질": "Brazil", "아르헨티나": "Argentina", "포르투갈": "Portugal", "네덜란드": "Netherlands",
    "벨기에": "Belgium", "크로아티아": "Croatia", "세르비아": "Serbia", "폴란드": "Poland",
    "스위스": "Switzerland", "덴마크": "Denmark", "스웨덴": "Sweden", "노르웨이": "Norway",
    "우루과이": "Uruguay", "콜롬비아": "Colombia", "멕시코": "Mexico", "미국": "United States",
    "나이지리아": "Nigeria", "세네갈": "Senegal", "모로코": "Morocco", "이집트": "Egypt",
    "호주": "Australia", "튀르키예": "Turkey", "터키": "Turkey", "러시아": "Russia", "우크라이나": "Ukraine",
}


def suggest_nationalities(text: str, nationalities: Iterable[str], limit: int = 8) -> list[str]:
    """영문은 대소문자 무시 부분 일치, 한글은 별칭 부분 일치. 접두 일치를 먼저, 그다음 부분 일치(목록 순서 유지)."""
    q = (text or "").strip().lower()
    if not q:
        return []
    known = list(nationalities)
    present = set(known)
    first: list[str] = []
    for alias, country in COUNTRY_ALIASES.items():          # 별칭: 입력이 별칭의 앞부분이면 그 나라
        if alias.startswith(q) and country in present and country not in first:
            first.append(country)
    prefix = [n for n in known if n.lower().startswith(q) and n not in first]
    inner = [n for n in known if q in n.lower() and not n.lower().startswith(q) and n not in first]
    contains_alias = [c for a, c in COUNTRY_ALIASES.items()
                      if q in a and not a.startswith(q) and c in present and c not in first + prefix + inner]
    out = first + prefix + contains_alias + inner
    return list(dict.fromkeys(out))[:limit]


def resolve_nationality(text: str, nationalities: Iterable[str]) -> str | None:
    """입력 문자열이 목록의 나라(대소문자 무시)나 한글 별칭과 정확히 같을 때만 그 나라를 돌려준다."""
    q = (text or "").strip()
    if not q:
        return None
    known = list(nationalities)
    for n in known:
        if n.lower() == q.lower():
            return n
    alias = COUNTRY_ALIASES.get(q)
    return alias if alias in known else None


NATIONALITY_ERROR = "국적 목록에서 골라 주세요"


def suggestion_row(item: Mapping) -> str:
    """이름 제안 목록의 한 줄: 'Heung-min Son  AML 공격수 · Los Angeles FC  1992' (모르는 항목은 생략)."""
    label = position_label(item.get("pos_group"), item.get("sub_position"))
    meta = " · ".join(part for part in (label if label != "-" else "", item.get("current_club_name") or "") if part)
    text = item.get("name") or "-"
    if meta:
        text += "  " + meta
    if item.get("birth_year"):
        text += "  " + str(item["birth_year"])
    return text


def position_text(card: Mapping) -> str:
    """'AML 공격수 (Left Winger)'. 세부 포지션이 없으면 그룹 이름만."""
    label = position_label(card.get("pos_group"), card.get("sub_position"))
    if label == "-":
        label = card.get("position") or "-"
    return f"{label} ({card['sub_position']})" if card.get("sub_position") else label


# --- 차트 hover: 가장 가까운 시장가치 점, 툴팁 문구, 재직 기간 -------------------------------
def nearest_index(days: list[float], x: float) -> int | None:
    """오름차순 날짜(일 단위 숫자) 목록에서 x 에 가장 가까운 점의 인덱스. 같은 거리면 앞쪽(더 이른 날짜)."""
    if not days:
        return None
    i = bisect_left(days, x)
    if i == 0:
        return 0
    if i == len(days):
        return len(days) - 1
    return i - 1 if x - days[i - 1] <= days[i] - x else i


def season_of(day: str) -> int:
    """날짜가 속한 시즌의 시작 연도. 시즌은 7/1 에 시작한다: 2021-03-18 -> 2020 (2020/21)."""
    d = date.fromisoformat(day)
    return d.year if d.month >= 7 else d.year - 1


def season_range(season: int) -> tuple[str, str]:
    """시즌 시작 연도 -> (시작일, 종료일) ISO: 2020 -> ('2020-07-01', '2021-06-30')."""
    return f"{season}-07-01", f"{season + 1}-06-30"


def short_season(season: int) -> str:
    return f"{season % 100:02d}/{(season + 1) % 100:02d}"


def season_bands(lo: str, hi: str) -> list[int]:
    """[lo, hi] 와 겹치는 시즌들의 시작 연도."""
    return list(range(season_of(lo), season_of(hi) + 1))


def keep_uncolliding(spans: list[tuple[float, float]], pad: float = 4.0) -> list[bool]:
    """왼쪽부터 보며 앞서 남긴 라벨과 겹치는(여백 pad 포함) 라벨은 건너뛴다. 결과는 spans 와 같은 순서."""
    keep: list[bool] = []
    last_end = float("-inf")
    for x0, x1 in spans:
        ok = x0 >= last_end + pad
        keep.append(ok)
        if ok:
            last_end = x1
    return keep


def tooltip_lines(point: Mapping) -> list[str]:
    """시장가치 점 툴팁 세 줄: '날짜 (시즌)', 금액, 그 시점의 구단."""
    day = point["date"]
    return [f"{day} ({season_label(season_of(day))})", eur(point["market_value_eur"]), point.get("club_name") or "-"]


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month      # 화면에 보이는 '연-월' 기준


def duration_text(start: str, end: str) -> str:
    """'1개월 미만' / '11개월' / '1년' / '5년 6개월'."""
    months = _months_between(date.fromisoformat(start), date.fromisoformat(end))
    if months < 1:
        return "1개월 미만"
    years, rest = divmod(months, 12)
    if not years:
        return f"{rest}개월"
    return f"{years}년" + (f" {rest}개월" if rest else "")


def block_tooltip(club: str, start: str, end: str, cutoff: str) -> str:
    """커리어 띠 블록 툴팁: 'Liverpool FC / 2025-07 ~ 현재 (1년)'."""
    last = "현재" if end >= cutoff else end[:7]
    return f"{club} / {start[:7]} ~ {last} ({duration_text(start, min(end, cutoff))})"


# 출전 기록은 2012/13 시즌부터 있다. 출전 기록으로만 잡은 구간이 그 첫 시즌 안에서 시작하면
# 실제로는 더 일찍 시작했을 수 있으므로 그때만 표시한다(이후 시즌에서 시작한 구간은 출전 기록이 정확하다).
COVERAGE_FIRST_SEASON_END = "2013-07-01"
TRUNCATED_NOTE = "2012/13 이전 미수록"


def tenure_text(stint: tuple) -> str:
    """한 구간의 글: '2022-07 ~ 2025-07', '2025-07 ~ 현재'.

    근거가 출전 기록이고 수록 첫 시즌 안에서 시작하면 ' (2012/13 이전 미수록)' 을 붙인다.
    """
    start, end = stint[0], stint[1]
    source = stint[2] if len(stint) > 2 else "transfer"
    text = f"{(start[:7] if start else '시작 미상')} ~ {(end[:7] if end else '현재')}"
    truncated = source == "appearance" and start is not None and start < COVERAGE_FIRST_SEASON_END
    return f"{text} ({TRUNCATED_NOTE})" if truncated else text


def stint_text(stints: Iterable[tuple], max_shown: int = 2) -> str:
    """재직 기간 칸: 여러 번이면 ', ' 로 잇고 최근 2개만, 나머지는 ' 외 N회'. (시작, 끝[, 근거]) 튜플을 받는다."""
    stints = list(stints)
    if not stints:
        return "-"
    text = ", ".join(tenure_text(s) for s in stints[-max_shown:])
    extra = len(stints) - max_shown
    return f"{text} 외 {extra}회" if extra > 0 else text


# --- 리그 -> 구단 고르기 --------------------------------------------------------------------
LEAGUE_ALL = "전체"
CLUB_ALL = "리그 전체"
LEAGUE_SEPARATOR = "──── 그 외 리그 ────"


def league_label(row: Mapping) -> str:
    """'Premier League (England)'."""
    name = competition_name(row.get("name"))
    return f"{name} ({row['country_name']})" if row.get("country_name") else name


def league_options(rows: Iterable[Mapping]) -> list[tuple[str, str | None]]:
    """[(라벨, competition_id)]: '전체', 수록 14개 리그(이름순), 구분선, 나머지 리그(이름순). 구분선과 '전체'는 id 가 None."""
    rows = list(rows)
    covered = sorted((r for r in rows if r.get("is_covered")), key=league_label)
    others = sorted((r for r in rows if not r.get("is_covered")), key=league_label)
    out: list[tuple[str, str | None]] = [(LEAGUE_ALL, None)]
    out += [(league_label(r), r["competition_id"]) for r in covered]
    if covered and others:
        out.append((LEAGUE_SEPARATOR, None))
    out += [(league_label(r), r["competition_id"]) for r in others]
    return out


def club_options(clubs: Iterable[Mapping]) -> list[tuple[str, int | None]]:
    """[(라벨, club_id)]: '리그 전체' 다음에 이름순 구단. 이름이 같은 구단은 id 를 붙여 구분한다."""
    clubs = list(clubs)
    seen: dict[str, int] = {}
    for c in clubs:
        seen[c["name"]] = seen.get(c["name"], 0) + 1
    out: list[tuple[str, int | None]] = [(CLUB_ALL, None)]
    for c in clubs:
        label = c["name"] if seen[c["name"]] == 1 else f"{c['name']} (#{c['club_id']})"
        out.append((label, c["club_id"]))
    return out


def club_filter(picked_club_id, league_club_ids, text: str | None) -> tuple[str | None, list[int] | None]:
    """구단 조건 우선순위: 직접 고른 구단 > 이름 일부 > 리그 전체. (적용 방식, 구단 id 목록) — 이름 일부는 id 를 나중에 푼다."""
    if picked_club_id is not None:
        return "club", [int(picked_club_id)]
    if text and text.strip():
        return "text", None
    if league_club_ids:
        return "league", [int(i) for i in league_club_ids]
    return None, None


def club_filter_note(mode: str | None, *, club: str = "", league: str = "", text: str = "") -> str:
    if mode == "club":
        return f"적용: {club} (구단 선택)"
    if mode == "text":
        return f"적용: 이름에 '{text.strip()}' 포함 구단"
    if mode == "league":
        return f"적용: {league} 전체 구단"
    return "적용 안 함"


def identifier(value: object) -> str:
    return "-" if value is None else str(int(value))


# --- 저평가 유망주 탭 ---------------------------------------------------------------
PROSPECTS_TITLE = "저평가 유망주"
PROSPECTS_INTRO = ("비슷한 기록의 과거 선수들이 3년 뒤 얼마나 올랐는지와 지금 가격을 비교해, "
                   "시장이 아직 덜 반영한 21세 이하 선수를 찾습니다.")
PROSPECTS_EMPTY = "이 시점·포지션에는 조건(21세 이하, 리그 출전)을 만족하는 선수가 없습니다."
PROSPECT_POSITIONS = (("공격수", "FW"), ("미드필더", "MF"), ("수비수", "DF"), ("골키퍼", "GK"))
# S1 블록 (prospects.BLOCKS 의 키) -> 짧은 한국어 라벨, 화면 순서
BLOCK_LABELS = (("time", "출전"), ("stage", "무대 수준"), ("output", "기록"), ("value", "시장가치"),
                ("momentum", "상승세"), ("youth", "나이"))
HINDSIGHT_HEADING = "결과(사후)"
NO_VALUE_TABLE = "가치 없음"
NO_VALUE_NOTE = ("기준 시점 시장가치 기록이 없어 기대 가치와 비교하지 못했습니다. 이 항목은 코호트 중간값으로 처리해, "
                 "순위는 주로 비슷한 선수 상승으로 정해졌습니다.")


def base_point_label(as_of: str, kind: str) -> str:
    """'2026-07-01', summer -> '2026년 7월 (2025/26 시즌 종료 후)'; '2025-01-01', winter -> '2025년 1월 (2024/25 시즌 중반)'."""
    year, month = int(as_of[:4]), int(as_of[5:7])
    tail = "시즌 종료 후" if kind == "summer" else "시즌 중반"
    return f"{year}년 {month}월 ({season_label(year - 1)} {tail})"


def multiple_text(value: object) -> str:
    """3.14 -> '×3.1', 12.3 -> '×12', None -> '-'."""
    if value is None:
        return "-"
    x = float(value)
    return f"×{x:.0f}" if x >= 10 else f"×{x:.1f}"


def gap_text(log10_gap: object, *, short: bool = False) -> str:
    """S3 차이(log10 기대 - 실제) -> '기대보다 62% 낮음' / '기대보다 25% 높음' / '기대와 비슷'.

    short=True (표의 '기대 가치 대비' 열): '62% 낮음' / '25% 높음' / '비슷'.
    """
    if log10_gap is None:
        return "-"
    ratio = 10 ** (-float(log10_gap))          # 실제 / 기대
    pct = round(abs(1 - ratio) * 100)
    if not pct:
        return "비슷" if short else "기대와 비슷"
    text = f"{pct}% {'낮음' if ratio < 1 else '높음'}"
    return text if short else f"기대보다 {text}"


def percent_text(fraction: object) -> str:
    """0~1 백분위 -> '상위 12%' (1 = 가장 높음)."""
    if fraction is None:
        return "-"
    return f"상위 {max(1, round((1 - float(fraction)) * 100))}%"


def minutes_text(minutes: object) -> str:
    return "-" if minutes is None else f"{int(minutes):,}분"


def prospect_row(row: Mapping, *, hindsight: bool) -> tuple:
    """undervalued_prospects 한 행 -> 표 값 (hindsight=False 면 사후 두 칸은 비운다)."""
    values = (
        str(row["rank"]), row["name"], str(row["age"]) + "  ", row.get("club_name") or "-",
        minutes_text(row.get("league_minutes")) + "  ", eur(row.get("value_eur")) + "  ",
        multiple_text(row.get("s2_multiple")) + "  ",
        (NO_VALUE_TABLE if row.get("value_eur") is None else gap_text(row.get("s3_gap"), short=True)) + "  ",
    )
    h = row.get("hindsight") if hindsight else None
    return values + ((eur(h["peak_eur"]) + "  ", multiple_text(h["multiple"]) + "  ") if h else ("", ""))


# --- 선수 비교 탭 -------------------------------------------------------------------
COMPARE_TITLE = "선수 비교"
COMPARE_MIN, COMPARE_MAX = 2, 4
COMPARE_INTRO = ("2~4명을 골라 시장가치 흐름, 리그 기록, 나이별 리그 출전을 나란히 봅니다. "
                 "위 이름 칸에서 고르거나, 검색 결과·커리어 화면의 '비교에 추가'를 누릅니다.")
COMPARE_EMPTY = COMPARE_INTRO + "\n\n비교할 선수를 2명 이상 추가하세요 (최대 4명)."
COMPARE_ONE_MORE = COMPARE_INTRO + "\n\n1명 더 추가하면 비교가 나옵니다 (최대 4명)."
COMPARE_EMPHASIS_NOTE = ("파란 칸: 그 행에서 가장 큰 값 (나이·이적처럼 크고 작음이 우열이 아닌 행은 표시하지 않음). "
                         "리그 = 수록된 유럽 1부 리그.")
AGE_AXIS, DATE_AXIS = "age", "date"


def compare_add(ids: list, pid: int, limit: int = COMPARE_MAX) -> tuple[list, str]:
    """비교 목록에 선수를 더한다. (새 목록, 'added' | 'duplicate' | 'full'). 원래 목록은 바꾸지 않는다."""
    pid = int(pid)
    if pid in ids:
        return list(ids), "duplicate"
    if len(ids) >= limit:
        return list(ids), "full"
    return [*ids, pid], "added"


def compare_message(outcome: str, name: str, count: int, limit: int = COMPARE_MAX) -> str:
    """'비교에 추가' 결과를 상태줄 문구로."""
    if outcome == "duplicate":
        return f"{name}: 이미 비교 목록에 있습니다 ({count}/{limit}명)."
    if outcome == "full":
        return f"비교는 최대 {limit}명까지입니다. '선수 비교' 탭에서 칩의 ×로 한 명을 뺀 뒤 추가하세요."
    tail = "'선수 비교' 탭에서 봅니다." if count >= COMPARE_MIN else f"{COMPARE_MIN - count}명 더 고르면 비교할 수 있습니다."
    return f"{name}을(를) 비교에 추가했습니다 ({count}/{limit}명). {tail}"


def per90_text(value: object) -> str:
    """90분당 공격포인트: 1.2478 -> '1.25'."""
    return "-" if value is None else f"{float(value):.2f}"


def count_text(value: object) -> str:
    return "-" if value is None else f"{int(value):,}"


def best_in_row(values: Iterable[object]) -> set[int]:
    """한 행에서 가장 큰 값의 위치들. None 은 무시하고, 같은 최댓값은 모두 표시한다.

    값이 있는 칸이 둘 미만이거나 모두 같으면 비교할 것이 없으므로 빈 집합.
    """
    numbers = [(i, float(v)) for i, v in enumerate(values) if v is not None]
    if len(numbers) < 2:
        return set()
    top = max(v for _i, v in numbers)
    if all(v == top for _i, v in numbers):
        return set()
    return {i for i, v in numbers if v == top}


def _dob_cell(s: Mapping) -> str:
    dob = s.get("date_of_birth")
    if not dob:
        return "-"
    return dob if s.get("age") is None else f"{dob} ({s['age']}세)"


def _peak_cell(s: Mapping) -> str:
    value = s.get("peak_value_eur")
    if value is None:
        return "-"
    return eur(value) + ("" if s.get("peak_age") is None else f" ({s['peak_age']}세)")


def _transfer_cell(s: Mapping) -> str:
    count = s.get("transfers") or 0
    fee = s.get("max_fee_eur")
    return f"{count}회" + ("" if fee is None else f" · 최고 {eur(fee)}")


def _field(key: str, fmt=None):
    return lambda s: fmt(s.get(key)) if fmt else (s.get(key) or "-")


# (강조에 쓰는 summary 키, 라벨, 칸 글(summary -> str), 강조 여부).
# 강조는 '가장 큰 값'만 한다. 크고 작음이 우열이 아닌 행(나이·이적)은 하지 않는다.
COMPARE_ROWS = (
    ("position", "포지션", lambda s: position_label(s.get("pos_group"), s.get("sub_position")), False),
    ("nationality", "국적", _field("nationality"), False),
    ("date_of_birth", "생년월일 (기준일 만 나이)", _dob_cell, False),
    ("current_club", "현재 구단", _field("current_club"), False),
    ("current_value_eur", "현재 가치", _field("current_value_eur", eur), True),
    ("peak_value_eur", "최고 가치 (그때 만 나이)", _peak_cell, True),
    ("league_seasons", "리그 시즌 수", _field("league_seasons", count_text), True),
    ("league_apps", "리그 출전", _field("league_apps", count_text), True),
    ("league_minutes", "리그 출전 시간", _field("league_minutes", minutes_text), True),
    ("league_goals", "리그 골", _field("league_goals", count_text), True),
    ("league_assists", "리그 도움", _field("league_assists", count_text), True),
    ("ga_per90", "90분당 공격포인트", _field("ga_per90", per90_text), True),
    ("u21_minutes", "21세 전 리그 출전 시간", _field("u21_minutes", minutes_text), True),
    ("transfers", "이적 · 최고 이적료", _transfer_cell, False),
)


def compare_table(items: Iterable[Mapping]) -> list[dict]:
    """compare_players 결과 -> 요약 표 행 [{key, label, cells, best}] (열 = 선수, 입력 순서)."""
    summaries = [item["summary"] for item in items]
    rows = []
    for key, label, cell, emphasize in COMPARE_ROWS:
        best = best_in_row([s.get(key) for s in summaries]) if emphasize else set()
        rows.append({"key": key, "label": label, "cells": [cell(s) for s in summaries], "best": best})
    return rows


def by_age_cell(row: Mapping | None) -> str:
    """나이별 표 한 칸: 'Dortmund · 2,410분 · 35' (구단 · 리그 출전 시간 · 골+도움). 그 시즌 구단이 둘 이상이면 '외 n'."""
    if not row:
        return ""
    clubs = row.get("clubs") or [row.get("club_name")]
    club = shorten_club(clubs[0] or "-")
    if len(clubs) > 1:
        club += f" 외 {len(clubs) - 1}"
    return f"{club} · {row['minutes']:,}분 · {row['ga']}"


def by_age_table(items: Iterable[Mapping]) -> list[tuple[int, list[str]]]:
    """나이별 표: 어느 선수든 리그 기록이 있는 가장 어린 나이부터 가장 많은 나이까지 한 줄씩. 기록 없는 칸은 ''."""
    per_player = [{r["age"]: r for r in item["by_age"] if r.get("age") is not None} for item in items]
    ages = [age for rows in per_player for age in rows]
    if not ages:
        return []
    return [(age, [by_age_cell(rows.get(age)) for rows in per_player]) for age in range(min(ages), max(ages) + 1)]


def compare_series(valuations: Iterable[Mapping], axis: str) -> dict:
    """시장가치 선 하나: axis='age' 면 x = 평가일 나이(나이를 모르면 그 점은 뺀다), 'date' 면 x = ISO 날짜.

    {points, x, y(€M), peak(points 안의 위치 | None)}. peak 는 처음으로 최고 값에 닿은 점.
    """
    points = [v for v in valuations if axis != AGE_AXIS or v.get("age") is not None]
    x = [v["age"] if axis == AGE_AXIS else v["date"] for v in points]
    y = [v["value_eur"] / 1e6 for v in points]
    peak = y.index(max(y)) if y else None
    return {"points": points, "x": x, "y": y, "peak": peak}


def compare_tooltip(name: str, point: Mapping) -> list[str]:
    """비교 차트 툴팁: 선수, '날짜 · 만 n.n세', 금액."""
    age = point.get("age")
    when = point["date"] + ("" if age is None else f" · 만 {age:.1f}세")
    return [name, when, eur(point["value_eur"])]


# --- SCOUT NOTE 셸: 사이드바, 머리말, 검색 화면 -------------------------------------------------
BRAND = "SCOUT NOTE"
BRAND_SUB = "축구 선수 스카우팅 데이터베이스"
SEARCH_TITLE = "다음 가능성을 발견하세요"
SEARCH_SUBTITLE = "데이터로 살펴보는 선수의 현재와 미래"
SEARCH_PLACEHOLDER = "선수 이름 또는 구단 검색"
CAREER_SUBTITLE = "이적, 시즌 기록, 시장가치로 보는 커리어"
COMPARE_SUBTITLE = "2~4명의 시장가치 흐름과 리그 기록을 나란히 봅니다"
FAVOURITES_TITLE = "관심 선수"
FAVOURITES_NOTE = "이번 실행 동안만 유지됩니다"
FAVOURITES_SUBTITLE = f"☆ 를 눌러 모은 선수 · {FAVOURITES_NOTE}"
FAVOURITES_EMPTY = ("아직 관심 선수가 없습니다.\n검색 결과나 커리어 화면에서 ☆ 를 누르면 여기에 모입니다.\n\n"
                    f"{FAVOURITES_NOTE}. 프로그램을 닫으면 사라지며 DB 에는 저장하지 않습니다.")
DETAIL_EMPTY = "목록에서 선수를 고르면\n프로필이 여기에 나옵니다."
# 사이드바 메뉴: (화면 키, 글, 아이콘)
NAV_ITEMS = (("search", "선수 검색", "search"), ("prospects", "유망주 탐색", "bars"),
             ("compare", COMPARE_TITLE, "swap"), ("favourites", FAVOURITES_TITLE, "star"))
U23_AGE = 23
STAR_ON, STAR_OFF = "★", "☆"
FOOT_KO = {"left": "왼발", "right": "오른발", "both": "양발"}


def nav_label(title: str, count: int) -> str:
    """'선수 비교' -> 인원이 있으면 '선수 비교 (3)'."""
    return f"{title} ({count})" if count else title


def data_badge(cutoff: Mapping) -> str:
    """머리말 오른쪽 배지: 마지막 경기일(없으면 시장가치일)의 연·월 -> '데이터 기준 2026.07'."""
    day = cutoff.get("game") or cutoff.get("valuation")
    return f"데이터 기준 {day[:4]}.{day[5:7]}" if day else "데이터 기준 -"


def initials(name: str | None) -> str:
    """아바타 글자: 'Lamine Yamal' -> 'LY', 'Rodri' -> 'R', 'Heung-min Son' -> 'HS', '손흥민' -> '손'."""
    words = [w for w in re.split(r"[\s\-]+", (name or "").strip()) if w and w[0].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][0].upper()
    return (words[0][0] + words[-1][0]).upper()


def avatar_index(key: object, size: int) -> int:
    """아바타 색 번호: 같은 선수는 실행할 때마다 같은 색 (Python hash 는 실행마다 달라 crc32 를 쓴다)."""
    return zlib.crc32(str(key).encode("utf-8")) % size if size > 0 else 0


def position_caps(card: Mapping) -> str:
    """상세 패널의 파란 대문자 포지션: 'Right Winger' -> 'RIGHT WINGER'. 없으면 그룹/포지션."""
    text = card.get("sub_position") or card.get("position") or POS_KO.get(card.get("pos_group"), "")
    return text.upper() if text else "-"


def club_nat_line(card: Mapping) -> str:
    """'FC Barcelona  |  Spain' (모르는 쪽은 '-')."""
    return f"{card.get('current_club_name') or '-'}  |  {card.get('country_of_citizenship') or '-'}"


def profile_facts(card: Mapping) -> str:
    """'나이 18세 · 신장 180cm · 주발 왼발' (모르는 값은 '-')."""
    age = "-" if card.get("age") is None else f"{card['age']}세"
    height = f"{card['height_cm']}cm" if card.get("height_cm") else "-"
    return f"나이 {age}  ·  신장 {height}  ·  주발 {FOOT_KO.get(card.get('foot'), '-')}"


def stat_tiles(rows: Iterable[Mapping]) -> dict | None:
    """career_seasons(league_only=True) -> 가장 최근 리그 시즌의 출전/득점/도움 타일. 리그 기록이 없으면 None."""
    subs = [r for r in rows if r.get("is_subtotal")]
    if not subs:
        return None
    last = max(subs, key=lambda r: r["season"])
    return {"season": season_label(last["season"]),
            "tiles": [("출전", last["apps"] or 0), ("득점", last["goals"] or 0), ("도움", last["assists"] or 0)]}


def season_bars(rows: Iterable[Mapping], last: int = 5) -> dict:
    """시즌 기록 막대: 최근 last 시즌의 리그 득점·도움 (시즌 라벨은 '24/25')."""
    subs = sorted((r for r in rows if r.get("is_subtotal")), key=lambda r: r["season"])[-last:]
    return {"seasons": [short_season(r["season"]) for r in subs],
            "goals": [r["goals"] or 0 for r in subs], "assists": [r["assists"] or 0 for r in subs]}


def label_points(values: list, max_labels: int = 5) -> list[int]:
    """시장가치 추이에서 값을 적을 점: 처음·마지막·최고 + 고르게 떨어진 점, 최대 max_labels 개 (오름차순 위치)."""
    n = len(values)
    if n <= max_labels:
        return list(range(n))
    keep = {0, n - 1, max(range(n), key=lambda i: (values[i], i))}
    step = (n - 1) / (max_labels - 1)
    for k in range(1, max_labels - 1):
        if len(keep) >= max_labels:
            break
        keep.add(round(k * step))
    return sorted(keep)


# 가로 경기장(공격 = 오른쪽) 위 포지션 코드의 자리 (x, y: 0~1, y 는 위가 왼쪽 측면)
PITCH_SPOTS = {
    "GK": (0.07, 0.5), "CB": (0.2, 0.5), "LB": (0.24, 0.16), "RB": (0.24, 0.84),
    "LWB": (0.33, 0.12), "RWB": (0.33, 0.88), "DM": (0.36, 0.5), "CM": (0.5, 0.5),
    "LM": (0.52, 0.14), "RM": (0.52, 0.86), "AMC": (0.65, 0.5), "AML": (0.74, 0.18),
    "AMR": (0.74, 0.82), "ST": (0.84, 0.5),
}
GROUP_SPOTS = {"GK": "GK", "DF": "CB", "MF": "CM", "FW": "ST"}


def pitch_spot(card: Mapping) -> tuple[str, float, float] | None:
    """주요 포지션 미니 경기장의 점: (코드, x, y). 세부 포지션이 없으면 그룹의 대표 자리, 둘 다 없으면 None."""
    code = position_code(card.get("sub_position")) or GROUP_SPOTS.get(card.get("pos_group") or "")
    if not code:
        return None
    return (code, *PITCH_SPOTS[code])


FAVOURITE_KEYS = ("player_id", "name", "pos_group", "sub_position", "current_club_name", "country_of_citizenship",
                  "age", "latest_value_eur")


def favourite_info(row: Mapping) -> dict:
    """검색 결과 행이나 player_card 에서 관심 선수 목록에 쓸 값만 (DB 에 쓰지 않고 메모리에만 둔다)."""
    return {key: row.get(key) for key in FAVOURITE_KEYS}


def toggle_favourite(favourites: Mapping, row: Mapping) -> tuple[dict, bool]:
    """관심 선수 토글. (새 목록(추가 순서 유지), 추가했으면 True). 원래 목록은 바꾸지 않는다."""
    pid = int(row["player_id"])
    out = dict(favourites)
    if pid in out:
        del out[pid]
        return out, False
    out[pid] = favourite_info(row)
    return out, True


def favourite_row(info: Mapping, *, starred: bool = True) -> tuple:
    """관심 선수 표 한 줄: 이름, 포지션, 소속, 국적, 나이, 시장가치, 별."""
    age = info.get("age")
    return (info.get("name") or "-", position_label(info.get("pos_group"), info.get("sub_position")),
            info.get("current_club_name") or "-", info.get("country_of_citizenship") or "-",
            "-" if age is None else str(age), eur(info.get("latest_value_eur")), STAR_ON if starred else STAR_OFF)


# --- 필터 칩 글 -------------------------------------------------------------------------------
def short_league(label: str) -> str:
    """'Premier League (England)' -> 'Premier League'."""
    return re.sub(r"\s*\([^)]*\)$", "", label or "")


def league_chip_text(mode: str | None, *, league: str = "", club: str = "", text: str = "") -> str:
    if mode == "club":
        return club
    if mode == "text":
        return f"구단 '{text.strip()}'"
    if mode == "league":
        return short_league(league)
    return "리그 전체"


def position_chip_text(codes: list[str]) -> str:
    if not codes:
        return "포지션 전체"
    return "포지션 " + ", ".join(codes[:3]) + (f" 외 {len(codes) - 3}" if len(codes) > 3 else "")


def nationality_chip_text(nationality: str) -> str:
    return f"국적 {nationality.strip()}" if nationality and nationality.strip() else "국적 전체"


def age_chip_text(low: str, high: str) -> str:
    """'나이 전체' / '18세 이상' / '18~23세' / '25세 이하'. 최대 23만 걸리면 옆의 '23세 이하' 칩이 이미 보여 주므로
    이 칩은 '나이 범위'로 둔다 (같은 글이 두 번 나오지 않게)."""
    low, high = (low or "").strip(), (high or "").strip()
    if low and high:
        return f"{low}~{high}세"
    if low:
        return f"{low}세 이상"
    if high == str(U23_AGE):
        return "나이 범위"
    if high:
        return f"{high}세 이하"
    return "나이 전체"


def age_filter_active(low: str, high: str) -> bool:
    """나이 칩을 강조할지: '23세 이하' 칩만 켜진 경우는 그 칩이 강조되므로 제외."""
    low, high = (low or "").strip(), (high or "").strip()
    return bool(low or (high and high != str(U23_AGE)))
