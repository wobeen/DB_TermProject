import pytest

from scouting.gui import logic


def test_season_label_and_competition_name():
    assert logic.season_label(2024) == "2024/25"
    assert logic.season_label(1999) == "1999/00"
    assert logic.season_label(None) == "-"
    assert logic.competition_name("premier-league") == "Premier League"
    assert logic.competition_name("uefa-champions-league") == "UEFA Champions League"
    assert logic.competition_name("laliga") == "LaLiga"
    assert logic.competition_name("fa-cup") == "FA Cup"
    assert logic.competition_name(None) == "-"


def test_fee_and_eur_formatting():
    assert logic.fee_text(None) == "-"
    assert logic.fee_text(0) == "€0"
    assert logic.fee_text(22_000_000) == "€22.0M"
    assert logic.fee_text(500_000) == "€500K"
    assert logic.eur(50_000_000) == "€50.0M"
    assert logic.eur(None) == "-"


def test_banner_text():
    text = logic.banner_text({"game": "2026-07-06", "valuation": "2026-06-12", "season": 2025})
    assert text == "데이터 기준 경기 2026-07-06, 시장가치 2026-06-12 (2025/26 시즌까지, 이후 이적 미반영)"


def test_coverage_note():
    note = logic.coverage_note({"covered_leagues": 14, "types": ["domestic_league", "national_team_competition"],
                                "has_uefa": True})
    assert note == "유럽 1부 14개 리그, UEFA 대회, 주요 국가대항전만 수록. 그 외 리그(MLS, K리그 등) 기록은 없음."
    assert "국내컵" in logic.coverage_note({"covered_leagues": 14, "types": ["domestic_cup"], "has_uefa": False})


def test_rows_and_series():
    t = logic.transfer_rows([
        {"transfer_date": "2025-07-15", "transfer_season": "25/26", "from_club": "A", "to_club": "B",
         "fee_eur": None, "market_value_eur": 1_000_000, "upcoming": 1},
        {"transfer_date": "2020-01-01", "transfer_season": None, "from_club": None, "to_club": "B",
         "fee_eur": 2_000_000, "market_value_eur": None, "upcoming": 0}])
    assert t[0] == ("2025-07-15 (예정)", "25/26", "A → B", "-", "€1.0M")
    assert t[1] == ("2020-01-01", "-", "- → B", "€2.0M", "-")
    groups = logic.season_groups([
        {"season": 2024, "club_id": 1, "club_name": "A", "competition_slug": "premier-league", "apps": 3,
         "starts": None, "minutes": 200, "goals": 1, "assists": 0, "yellow": 0, "red": 0, "is_subtotal": 0},
        {"season": 2024, "club_id": 1, "club_name": "A", "competition_slug": "fa-cup", "apps": 1,
         "starts": 1, "minutes": 90, "goals": 0, "assists": 1, "yellow": 1, "red": 0, "is_subtotal": 0},
        {"season": 2024, "club_id": 2, "club_name": "B", "competition_slug": "laliga", "apps": 2,
         "starts": None, "minutes": 50, "goals": 0, "assists": 0, "yellow": 0, "red": 0, "is_subtotal": 0},
        {"season": 2024, "club_id": None, "club_name": None, "competition_slug": None, "apps": 6,
         "starts": 1, "minutes": 340, "goals": 1, "assists": 1, "yellow": 1, "red": 0, "is_subtotal": 1}])
    assert [(g["season"], g["club"]) for g in groups] == [("2024/25", "A"), ("2024/25", "B")]   # 구단별 부모, 소계 행은 무시
    assert groups[0]["values"] == (4, 1, 290, 1, 1, 1, 0)
    assert groups[0]["children"][0] == ("Premier League", (3, "-", 200, 1, 0, 0, 0))
    assert groups[0]["children"][1][0] == "FA Cup" and len(groups[0]["children"]) == 2
    assert groups[1]["values"][1] == "-"
    chart = logic.season_chart_series([{"season": 2024, "minutes": 200, "goals": 1, "assists": 2, "is_subtotal": 1},
                                       {"season": 2023, "minutes": 100, "goals": 0, "assists": 0, "is_subtotal": 1},
                                       {"season": 2023, "minutes": 100, "goals": 0, "assists": 0, "is_subtotal": 0}])
    assert chart == {"seasons": ["2023/24", "2024/25"], "minutes": [100, 200], "ga": [0, 3]}
    vals = logic.valuation_series([{"date": "2022-01-01", "market_value_eur": 10},
                                   {"date": "2021-01-01", "market_value_eur": 20}])
    assert vals["dates"] == ["2021-01-01", "2022-01-01"] and vals["peak"]["market_value_eur"] == 20
    moves = logic.club_moves([{"transfer_date": "2020-01-01", "from_club_id": 1, "to_club_id": 2, "to_club": "B"},
                              {"transfer_date": "2021-01-01", "from_club_id": 2, "to_club_id": 2, "to_club": "B"}])
    assert moves == [("2020-01-01", "B", None)]


def test_input_and_labels():
    assert logic.parse_int("21", "나이", 1, 100) == 21
    assert logic.parse_int("", "나이", 1, 100) is None
    with pytest.raises(ValueError):
        logic.parse_int("x", "나이", 1, 100)
    with pytest.raises(ValueError):
        logic.parse_int("101", "나이", 1, 100)
    assert logic.pos_group_of("공격수") == "FW" and logic.pos_group_of("") is None
    assert logic.identifier(1234567) == "1234567"


def _t(tid, date, to_id, to_club, fee=None):
    return {"transfer_id": tid, "transfer_date": date, "to_club_id": to_id, "to_club": to_club, "fee_eur": fee}


def test_tenures_cover_first_transfer_to_cutoff_without_gaps_or_overlaps():
    transfers = [_t(3, "2010-07-01", 3, "C", 5_000_000.0), _t(1, "2005-01-01", 1, "A"), _t(2, "2008-01-01", 2, "B"),
                 _t(4, "2013-07-01", 1, "A", 0.0),             # A 로 복귀
                 _t(5, "2030-01-01", 9, "Future", 1.0)]         # 기준일 이후(예정)는 제외
    blocks = logic.tenures(transfers, "2026-07-06")
    assert [b["club"] for b in blocks] == ["A", "B", "C", "A"]
    assert blocks[0]["start"] == "2005-01-01" and blocks[-1]["end"] == "2026-07-06"
    for prev, nxt in zip(blocks, blocks[1:]):
        assert prev["end"] == nxt["start"]                      # 빈틈도 겹침도 없다
    assert all(b["start"] < b["end"] for b in blocks)
    assert blocks[2]["fee"] == 5_000_000.0
    # 처음 등장한 구단 순서로 0,1,0 ... 복귀한 A 는 첫 재직 때 색을 유지
    # 위치 기준으로 번갈아: A=0, B=1, C=0. 복귀한 A 는 첫 색(0)이 이웃 C 와 같아져서 이번엔 반대색(1)
    assert [b["color"] for b in blocks] == [0, 1, 0, 1]
    assert all(a["color"] != b["color"] for a, b in zip(blocks, blocks[1:]))     # 이웃은 항상 다른 색


def test_tenures_edge_cases():
    assert logic.tenures([], "2026-01-01") == []
    # 같은 날 두 이적은 마지막 도착지만, 도착 구단이 없는 행은 무시, 기준일 당일 시작은 길이 0 이라 제외
    rows = [_t(1, "2020-01-01", 1, "A"), _t(2, "2020-01-01", 2, "B"), {"transfer_id": 3,
            "transfer_date": "2021-01-01", "to_club_id": None, "to_club": None},
            _t(4, "2026-01-01", 3, "C")]
    blocks = logic.tenures(rows, "2026-01-01")
    assert [(b["club"], b["start"], b["end"]) for b in blocks] == [("B", "2020-01-01", "2026-01-01")]


def test_fit_label_fits_truncates_or_drops():
    def measure(text):
        return 10 * len(text)

    assert logic.fit_label("Arsenal", 100, measure) == "Arsenal"
    assert logic.fit_label("Tottenham Hotspur", 80, measure) == "Tottenh…"      # 8글자(… 포함)까지
    assert logic.fit_label("Tottenham Hotspur", 30, measure) == "To…"           # 3글자까지는 허용
    assert logic.fit_label("Tottenham Hotspur", 29, measure) is None            # 3글자도 안 들어가면 라벨 없음
    assert logic.fit_label("", 100, measure) is None


def test_position_and_notes():
    assert logic.position_text({"pos_group": "FW", "sub_position": "Left Winger"}) == "AML 공격수 (Left Winger)"
    assert logic.position_text({"pos_group": "GK", "sub_position": None}) == "골키퍼"
    assert "14개" in logic.no_league_note({"covered_leagues": 14})
    assert logic.EMPTY_SEARCH.startswith("조건에 맞는 선수가 없습니다.")


def test_shorten_club_for_strip():
    cases = {
        "Los Angeles Football Club": "Los Angeles", "Bayer 04 Leverkusen": "Leverkusen",
        "Hamburger SV": "Hamburger", "SL Benfica": "Benfica", "FC Barcelona": "Barcelona",
        "Real Madrid Club de Fútbol": "Real Madrid", "Juventus Football Club": "Juventus",
        "Hannover 96": "Hannover", "1. FC Köln": "Köln", "SC Beira-Mar": "Beira-Mar",
        "Atlético de Madrid": "Atlético de Madrid", "Tottenham Hotspur": "Tottenham Hotspur",
        "Hamburger SV II": "Hamburger SV II", "FC": "FC", "Club Brugge": "Brugge",
    }
    for full, short in cases.items():
        assert logic.shorten_club(full) == short, full


def test_youth_collapse_and_strip_start():
    blocks = logic.tenures([_t(1, "2005-01-01", 1, "Hupyeong MS"), _t(2, "2007-01-01", 2, "Yukminkwan MS"),
                            _t(3, "2010-07-01", 3, "Hamburger SV II"), _t(4, "2013-07-01", 4, "Hamburger SV"),
                            _t(5, "2015-08-01", 5, "Tottenham")], "2026-07-06")
    # 첫 시장가치 2010-12-01, 첫 출전 2012-08-01 -> 이른 쪽(2010-12-01) 이전에 끝난 구간만 유스 (Hamburger SV II 는 걸침)
    out = logic.collapse_youth(blocks, "2010-12-01", "2012-08-01")
    assert [b["club"] for b in out] == ["유스", "Hamburger SV II", "Hamburger SV", "Tottenham"]
    assert (out[0]["start"], out[0]["end"], out[0]["color"]) == ("2005-01-01", "2010-07-01", 2)
    assert out[1]["start"] == out[0]["end"]                       # 빈틈 없음
    # 첫 출전이 더 이르면 그 날이 기준
    early = logic.collapse_youth(blocks, "2010-12-01", "2007-06-01")
    assert [b["club"] for b in early][:2] == ["유스", "Yukminkwan MS"] and early[0]["end"] == "2007-01-01"
    assert logic.collapse_youth(blocks, None, None) == blocks          # 기준이 없으면 그대로
    assert logic.collapse_youth(blocks, "2004-01-01", None) == blocks  # 끝난 구간이 없으면 그대로
    assert logic.strip_start("2005-01-01", "2010-12-01") == "2009-12-01"
    assert logic.strip_start("2012-01-01", "2010-12-01") == "2012-01-01"
    assert logic.strip_start("2005-01-01", None) == "2005-01-01"


def test_formations_and_codes():
    assert logic.FORMATIONS["4-3-3"] == (("LB", "CB", "CB", "RB"), ("CM", "DM", "CM"), ("AML", "ST", "AMR"))
    assert logic.formation_rows("4-2-3-1") == [("GK",), ("LB", "CB", "CB", "RB"), ("DM", "DM"),
                                              ("AML", "AMC", "AMR"), ("ST",)]
    assert logic.formation_rows("nope") == []
    assert set(logic.FORMATIONS) == {"4-4-2", "4-3-3", "4-2-3-1", "4-1-4-1", "4-4-1-1", "3-5-2", "3-4-3",
                                     "5-3-2", "5-4-1"}
    for name, rows in logic.FORMATIONS.items():                      # 필드 플레이어 10명, 모든 코드가 매핑됨
        assert sum(len(r) for r in rows) == 10, name
        assert all(code in logic.POSITION_SUBS for r in rows for code in r), name


def test_code_to_sub_position_mapping_and_reverse():
    assert logic.sub_positions_for(["LWB"]) == ["Left-Back", "Left Midfield"]
    assert logic.sub_positions_for(["AMC"]) == ["Attacking Midfield", "Second Striker"]
    assert logic.sub_positions_for(["ST"]) == ["Centre-Forward", "Second Striker"]
    assert logic.sub_positions_for(["AMR", "ST"]) == ["Right Winger", "Centre-Forward", "Second Striker"]
    assert logic.sub_positions_for(["CB", "DM"]) == ["Centre-Back", "Defensive Midfield"]
    assert logic.sub_positions_for(["AMC", "ST"]).count("Second Striker") == 1       # 합집합은 중복 없이
    assert logic.sub_positions_for(["XX"]) == [] and logic.sub_positions_for([]) == []
    assert logic.position_code("Right Winger") == "AMR" and logic.position_code("Left Winger") == "AML"
    assert logic.position_code("Second Striker") == "ST" and logic.position_code(None) is None
    # 모든 sub_position 은 대표 코드가 있고, 그 코드의 매핑에 다시 포함된다
    for sub, code in logic.SUB_TO_CODE.items():
        assert sub in logic.POSITION_SUBS[code], (sub, code)
    assert logic.position_label("FW", "Right Winger") == "AMR 공격수"
    assert logic.position_label("GK", "Goalkeeper") == "GK 골키퍼"
    assert logic.position_label("FW", None) == "공격수"


def test_country_aliases_and_nationality_suggestions():
    known = ["Argentina", "Japan", "Korea, North", "Korea, South", "South Africa", "Spain"]
    assert logic.suggest_nationalities("한국", known)[0] == "Korea, South"
    assert logic.suggest_nationalities("대한", known) == ["Korea, South"]
    assert logic.suggest_nationalities("일본", known) == ["Japan"]
    assert logic.suggest_nationalities("kor", known) == ["Korea, North", "Korea, South"]       # 접두 일치, 목록 순서
    assert logic.suggest_nationalities("SOUTH", known) == ["South Africa", "Korea, South"]     # 접두 먼저, 부분 일치 나중
    assert logic.suggest_nationalities("xyz", known) == [] and logic.suggest_nationalities("", known) == []
    assert logic.suggest_nationalities("a", known, limit=2) == ["Argentina", "Japan"][:2]
    assert len(logic.COUNTRY_ALIASES) >= 25
    for ko in ("한국", "대한민국", "일본", "잉글랜드", "스페인", "독일", "프랑스", "이탈리아", "브라질", "아르헨티나",
               "포르투갈", "네덜란드", "벨기에"):
        assert ko in logic.COUNTRY_ALIASES
    assert logic.resolve_nationality("korea, south", known) == "Korea, South"
    assert logic.resolve_nationality("대한민국", known) == "Korea, South"
    assert logic.resolve_nationality("sds", known) is None and logic.resolve_nationality("", known) is None
    assert logic.resolve_nationality("프랑스", known) is None             # 목록에 없는 나라는 별칭이어도 무효


def test_suggestion_row_text():
    item = {"name": "Heung-min Son", "pos_group": "FW", "sub_position": "Left Winger",
            "current_club_name": "Los Angeles FC", "birth_year": "1992"}
    assert logic.suggestion_row(item) == "Heung-min Son  AML 공격수 · Los Angeles FC  1992"
    assert logic.suggestion_row({"name": "X", "pos_group": None, "sub_position": None,
                                 "current_club_name": None, "birth_year": None}) == "X"
    assert logic.suggestion_row({"name": "Wesley Sonck", "pos_group": None, "sub_position": None,
                                 "current_club_name": "SK Beveren", "birth_year": "1978"}) == "Wesley Sonck  SK Beveren  1978"


def test_nearest_index_snaps_to_closest_point():
    days = [100.0, 200.0, 400.0]
    assert logic.nearest_index([], 5) is None
    assert logic.nearest_index(days, 50) == 0 and logic.nearest_index(days, 100) == 0
    assert logic.nearest_index(days, 149) == 0 and logic.nearest_index(days, 151) == 1
    assert logic.nearest_index(days, 150) == 0                    # 같은 거리면 앞쪽(더 이른 날짜)
    assert logic.nearest_index(days, 290) == 1 and logic.nearest_index(days, 310) == 2
    assert logic.nearest_index(days, 999) == 2


def test_tooltip_and_tenure_text():
    point = {"date": "2024-03-15", "market_value_eur": 60_000_000, "club_name": "Liverpool FC"}
    assert logic.tooltip_lines(point) == ["2024-03-15 (2023/24)", "€60.0M", "Liverpool FC"]
    assert logic.tooltip_lines({"date": "2020-01-01", "market_value_eur": 750_000, "club_name": None}) == [
        "2020-01-01 (2019/20)", "€750K", "-"]
    assert logic.duration_text("2025-07-23", "2025-07-30") == "1개월 미만"
    assert logic.duration_text("2025-01-10", "2025-12-10") == "11개월"
    assert logic.duration_text("2015-08-28", "2025-08-06") == "10년"
    assert logic.duration_text("2005-01-01", "2010-07-01") == "5년 6개월"
    assert logic.block_tooltip("Liverpool FC", "2025-07-23", "2026-07-06", "2026-07-06") == \
        "Liverpool FC / 2025-07 ~ 현재 (1년)"
    assert logic.block_tooltip("Tottenham Hotspur", "2015-08-28", "2025-08-06", "2026-07-06") == \
        "Tottenham Hotspur / 2015-08 ~ 2025-08 (10년)"


def test_stint_text_current_and_truncation():
    assert logic.stint_text([]) == "-"
    assert logic.stint_text([("2022-07-01", "2025-07-01")]) == "2022-07 ~ 2025-07"
    assert logic.stint_text([("2025-07-23", None)]) == "2025-07 ~ 현재"
    assert logic.stint_text([(None, "2024-07-01")]) == "시작 미상 ~ 2024-07"
    assert logic.stint_text([("2022-07-01", "2025-07-01", "transfer")]) == "2022-07 ~ 2025-07"
    three = [("2010-01-01", "2012-01-01"), ("2014-01-01", "2016-01-01"), ("2018-01-01", None)]
    assert logic.stint_text(three) == "2014-01 ~ 2016-01, 2018-01 ~ 현재 외 1회"       # 최근 2개 + 나머지 수
    assert logic.stint_text(three[1:]) == "2014-01 ~ 2016-01, 2018-01 ~ 현재"
    assert logic.stint_text(three + [("2020-01-01", "2021-01-01")]).endswith("외 2회")


def test_league_and_club_options():
    rows = [{"competition_id": "JAP1", "name": "j1-league", "country_name": "Japan", "is_covered": 0},
            {"competition_id": "ES1", "name": "laliga", "country_name": "Spain", "is_covered": 1},
            {"competition_id": "GB1", "name": "premier-league", "country_name": "England", "is_covered": 1},
            {"competition_id": "A1", "name": "bundesliga", "country_name": "Austria", "is_covered": 0}]
    opts = logic.league_options(rows)
    assert opts == [("전체", None), ("LaLiga (Spain)", "ES1"), ("Premier League (England)", "GB1"),
                    (logic.LEAGUE_SEPARATOR, None), ("Bundesliga (Austria)", "A1"), ("J1 League (Japan)", "JAP1")]
    assert logic.league_options(rows[:1])[0] == ("전체", None) and len(logic.league_options(rows[:1])) == 2
    clubs = logic.club_options([{"club_id": 5, "name": "Arsenal FC"}, {"club_id": 7, "name": "Same"},
                                {"club_id": 9, "name": "Same"}])
    assert clubs == [("리그 전체", None), ("Arsenal FC", 5), ("Same (#7)", 7), ("Same (#9)", 9)]


def test_club_filter_priority_and_note():
    assert logic.club_filter(31, [1, 2], "tot") == ("club", [31])           # 직접 고른 구단이 가장 우선
    assert logic.club_filter(None, [1, 2], "tot") == ("text", None)         # 이름 일부 > 리그 전체
    assert logic.club_filter(None, [1, 2], "  ") == ("league", [1, 2])
    assert logic.club_filter(None, None, "") == (None, None)
    assert logic.club_filter_note("club", club="Liverpool FC") == "적용: Liverpool FC (구단 선택)"
    assert logic.club_filter_note("league", league="Premier League (England)") == \
        "적용: Premier League (England) 전체 구단"
    assert logic.club_filter_note("text", text=" Tot ") == "적용: 이름에 'Tot' 포함 구단"
    assert logic.club_filter_note(None) == "적용 안 함"


def test_tenure_text_marks_only_possibly_truncated_appearance_stints():
    # 출전 기록 기반 구간이 수록 첫 시즌(2012/13) 안에서 시작하면 더 일찍 시작했을 수 있다 -> 표시
    assert logic.tenure_text(("2012-08-26", "2012-08-30", "appearance")) == "2012-08 ~ 2012-08 (2012/13 이전 미수록)"
    assert logic.tenure_text(("2012-08-26", None, "appearance")) == "2012-08 ~ 현재 (2012/13 이전 미수록)"
    # 그 뒤에 시작한 출전 기록 기반 구간은 정확하므로 표시하지 않는다
    assert logic.tenure_text(("2015-08-08", "2023-05-28", "appearance")) == "2015-08 ~ 2023-05"
    assert logic.tenure_text(("2011-01-31", "2013-06-30", "transfer")) == "2011-01 ~ 2013-06"
    assert logic.tenure_text(("2011-01-31", "2013-06-30")) == "2011-01 ~ 2013-06"          # 근거가 없으면 이적 기준
    mixed = [("2010-01-01", "2012-01-01", "transfer"), ("2012-09-01", "2013-03-01", "appearance")]
    assert logic.stint_text(mixed) == "2010-01 ~ 2012-01, 2012-09 ~ 2013-03 (2012/13 이전 미수록)"
    many = mixed + [("2016-01-01", "2017-01-01", "appearance")]
    assert logic.stint_text(many) == "2012-09 ~ 2013-03 (2012/13 이전 미수록), 2016-01 ~ 2017-01 외 1회"


def test_returning_club_keeps_colour_when_neighbours_differ():
    blocks = logic.tenures([_t(1, "2005-01-01", 1, "A"), _t(2, "2008-01-01", 2, "B"), _t(3, "2012-01-01", 1, "A"),
                            _t(4, "2015-01-01", 3, "C"), _t(5, "2018-01-01", 1, "A")], "2026-07-06")
    assert [b["club"] for b in blocks] == ["A", "B", "A", "C", "A"]
    assert [b["color"] for b in blocks] == [0, 1, 0, 1, 0]          # A 는 이웃(B, C)과 다르니 계속 같은 색
    assert all(a["color"] != b["color"] for a, b in zip(blocks, blocks[1:]))
    same = logic.tenures([_t(1, "2005-01-01", 1, "A"), _t(2, "2008-01-01", 1, "A")], "2026-07-06")
    assert all(a["color"] != b["color"] for a, b in zip(same, same[1:]))      # 같은 구단 연속도 서로 구분


def test_strip_blocks_are_contiguous_across_the_whole_strip():
    transfers = [_t(1, "2005-01-01", 1, "Hupyeong MS"), _t(2, "2007-01-01", 2, "Yukminkwan MS"),
                 _t(3, "2010-07-01", 3, "Hamburger SV II"), _t(4, "2013-07-01", 4, "Hamburger SV"),
                 _t(5, "2015-08-01", 5, "Tottenham"), _t(6, "2017-08-01", 4, "Hamburger SV"),
                 _t(7, "2017-08-01", 6, "Same-day winner"), _t(8, "2030-01-01", 9, "Future")]
    cutoff = "2026-07-06"
    for blocks in (logic.tenures(transfers, cutoff),
                   logic.collapse_youth(logic.tenures(transfers, cutoff), "2010-12-01", "2012-08-01")):
        assert blocks[0]["start"] == "2005-01-01" and blocks[-1]["end"] == cutoff
        for left, right in zip(blocks, blocks[1:]):
            assert left["end"] == right["start"]                      # 빈틈도 겹침도 없다
        assert all(b["start"] < b["end"] for b in blocks)


def test_season_dates_ranges_and_band_labels():
    assert logic.season_of("2021-03-18") == 2020 and logic.season_label(logic.season_of("2021-03-18")) == "2020/21"
    assert logic.season_of("2020-07-01") == 2020 and logic.season_of("2020-06-30") == 2019
    assert logic.season_of("2021-12-31") == 2021 and logic.season_of("2021-01-01") == 2020
    assert logic.season_range(2020) == ("2020-07-01", "2021-06-30")
    assert logic.short_season(2020) == "20/21" and logic.short_season(1999) == "99/00"
    assert logic.season_bands("2019-03-01", "2021-08-01") == [2018, 2019, 2020, 2021]
    assert logic.season_bands("2020-07-01", "2021-06-30") == [2020]
    # 라벨 충돌: 앞에 남긴 라벨과 여백 안에서 겹치면 건너뛰고, 건너뛴 라벨은 다음 라벨의 기준이 되지 않는다
    spans = [(0, 30), (25, 55), (40, 70), (60, 90), (95, 125)]
    assert logic.keep_uncolliding(spans, pad=4) == [True, False, True, False, True]
    assert logic.keep_uncolliding([(0, 10), (14, 24)], pad=4) == [True, True]
    assert logic.keep_uncolliding([(0, 10), (13, 24)], pad=4) == [True, False]
    assert logic.keep_uncolliding([], pad=4) == []


def test_base_point_label():
    assert logic.base_point_label("2026-07-01", "summer") == "2026년 7월 (2025/26 시즌 종료 후)"
    assert logic.base_point_label("2025-01-01", "winter") == "2025년 1월 (2024/25 시즌 중반)"
    assert logic.base_point_label("2000-01-01", "winter") == "2000년 1월 (1999/00 시즌 중반)"


def test_multiple_and_gap_formatting():
    assert logic.multiple_text(3.14) == "×3.1"
    assert logic.multiple_text(1.0) == "×1.0"
    assert logic.multiple_text(12.6) == "×13"
    assert logic.multiple_text(None) == "-"
    # log10(기대/실제): 실제가 기대의 38% -> 62% 낮음
    import math
    assert logic.gap_text(-math.log10(0.38)) == "기대보다 62% 낮음"
    assert logic.gap_text(-math.log10(1.25)) == "기대보다 25% 높음"
    assert logic.gap_text(0.0) == "기대와 비슷"
    assert logic.gap_text(None) == "-"
    assert logic.gap_text(-math.log10(0.38), short=True) == "62% 낮음"
    assert logic.gap_text(0.0, short=True) == "비슷"
    assert logic.percent_text(1.0) == "상위 1%"
    assert logic.percent_text(0.75) == "상위 25%"
    assert logic.percent_text(0.0) == "상위 100%"
    assert logic.minutes_text(1234) == "1,234분"


def test_prospect_row_hides_hindsight():
    row = {"rank": 1, "name": "A", "age": 19, "club_name": "C", "league_minutes": 2000, "value_eur": 2e6,
           "s2_multiple": 3.1, "s3_gap": 0.3, "hindsight": {"peak_eur": 3e7, "multiple": 15.0}}
    shown = logic.prospect_row(row, hindsight=True)
    assert shown[-2:] == ("€30.0M  ", "×15  ") and shown[6] == "×3.1  "
    assert logic.prospect_row(row, hindsight=False)[-2:] == ("", "")


def test_prospect_row_marks_missing_value():
    row = {"rank": 19, "name": "B", "age": 18, "club_name": "C", "league_minutes": 700, "value_eur": None,
           "s2_multiple": 5.1, "s3_gap": None, "hindsight": None}
    shown = logic.prospect_row(row, hindsight=False)
    assert shown[5] == "-  " and shown[7] == "가치 없음  "


def test_initials_and_avatar_colour_hashing():
    assert logic.initials("Lamine Yamal") == "LY"
    assert logic.initials("Heung-min Son") == "HS"
    assert logic.initials("Rodri") == "R"
    assert logic.initials("손흥민") == "손"
    assert logic.initials("  ") == "?" and logic.initials(None) == "?"
    assert logic.initials("Kylian Mbappé Lottin") == "KL"                   # 처음과 마지막 단어
    # 같은 키는 언제나 같은 색 번호 (crc32, 실행마다 바뀌는 hash() 가 아님), 범위 안
    assert logic.avatar_index(937958, 8) == logic.avatar_index("937958", 8)
    assert all(0 <= logic.avatar_index(k, 8) < 8 for k in range(200))
    assert len({logic.avatar_index(k, 8) for k in range(200)}) == 8         # 고르게 퍼진다
    assert logic.avatar_index(1, 0) == 0


def test_stat_tiles_use_latest_league_season():
    rows = [
        {"season": 2023, "is_subtotal": 0, "apps": 9, "goals": 9, "assists": 9},
        {"season": 2023, "is_subtotal": 1, "apps": 20, "goals": 5, "assists": 3},
        {"season": 2024, "is_subtotal": 1, "apps": 28, "goals": 5, "assists": None},
    ]
    assert logic.stat_tiles(rows) == {"season": "2024/25", "tiles": [("출전", 28), ("득점", 5), ("도움", 0)]}
    assert logic.stat_tiles([]) is None
    assert logic.stat_tiles(rows[:1]) is None                                 # 소계가 없으면 없음


def test_season_bars_keep_last_seasons_in_order():
    rows = [{"season": y, "is_subtotal": 1, "goals": y - 2018, "assists": None} for y in (2024, 2019, 2021, 2020,
                                                                                         2023, 2022)]
    bars = logic.season_bars(rows, last=5)
    assert bars["seasons"] == ["20/21", "21/22", "22/23", "23/24", "24/25"]
    assert bars["goals"] == [2, 3, 4, 5, 6] and bars["assists"] == [0] * 5
    assert logic.season_bars([]) == {"seasons": [], "goals": [], "assists": []}


def test_label_points_keep_first_last_and_peak():
    assert logic.label_points([1, 2, 3]) == [0, 1, 2]
    values = [1, 2, 9, 3, 4, 5, 6, 7, 8, 2]
    picks = logic.label_points(values, 5)
    assert len(picks) == 5 and {0, 9, 2} <= set(picks) and picks == sorted(picks)
    assert logic.label_points([], 5) == []


def test_profile_lines_and_badge():
    card = {"name": "X", "sub_position": "Right Winger", "pos_group": "FW", "current_club_name": "FC Barcelona",
            "country_of_citizenship": "Spain", "age": 18, "height_cm": 180, "foot": "left"}
    assert logic.position_caps(card) == "RIGHT WINGER"
    assert logic.position_caps({"pos_group": "MF"}) == "미드필더" and logic.position_caps({}) == "-"
    assert logic.club_nat_line(card) == "FC Barcelona  |  Spain"
    assert logic.profile_facts(card) == "나이 18세  ·  신장 180cm  ·  주발 왼발"
    assert logic.profile_facts({}) == "나이 -  ·  신장 -  ·  주발 -"
    assert logic.data_badge({"game": "2026-07-06", "valuation": "2026-06-12"}) == "데이터 기준 2026.07"
    assert logic.data_badge({"game": None, "valuation": "2026-06-12"}) == "데이터 기준 2026.06"
    assert logic.data_badge({}) == "데이터 기준 -"
    assert logic.nav_label("선수 비교", 0) == "선수 비교" and logic.nav_label("선수 비교", 3) == "선수 비교 (3)"


def test_pitch_spot_for_codes_and_groups():
    assert logic.pitch_spot({"sub_position": "Right Winger"}) == ("AMR", 0.74, 0.82)
    assert logic.pitch_spot({"sub_position": None, "pos_group": "DF"})[0] == "CB"
    assert logic.pitch_spot({}) is None
    for code in logic.POSITION_SUBS:                                          # 모든 코드에 자리가 있다
        x, y = logic.PITCH_SPOTS[code]
        assert 0 < x < 1 and 0 < y < 1
    assert logic.PITCH_SPOTS["GK"][0] < logic.PITCH_SPOTS["CB"][0] < logic.PITCH_SPOTS["ST"][0]   # 공격 = 오른쪽


def test_favourite_toggle_is_pure_and_keeps_order():
    a = {"player_id": 1, "name": "A", "age": 20, "extra": "x"}
    b = {"player_id": 2, "name": "B"}
    favs, added = logic.toggle_favourite({}, a)
    assert added and list(favs) == [1] and "extra" not in favs[1] and favs[1]["name"] == "A"
    favs2, added = logic.toggle_favourite(favs, b)
    assert added and list(favs2) == [1, 2] and list(favs) == [1]              # 원래 목록은 그대로
    favs3, added = logic.toggle_favourite(favs2, {"player_id": "1"})
    assert not added and list(favs3) == [2]
    row = logic.favourite_row({**logic.favourite_info(a), "pos_group": "FW", "sub_position": "Right Winger",
                               "latest_value_eur": 1_200_000})
    assert row == ("A", "AMR 공격수", "-", "-", "20", "€1.2M", "★")


def test_filter_chip_texts():
    assert logic.league_chip_text(None) == "리그 전체"
    assert logic.league_chip_text("league", league="Premier League (England)") == "Premier League"
    assert logic.league_chip_text("club", club="Alpha FC") == "Alpha FC"
    assert logic.league_chip_text("text", text=" Gamma ") == "구단 'Gamma'"
    assert logic.position_chip_text([]) == "포지션 전체"
    assert logic.position_chip_text(["ST", "AMR"]) == "포지션 ST, AMR"
    assert logic.position_chip_text(["ST", "AMR", "AML", "CM"]) == "포지션 ST, AMR, AML 외 1"
    assert logic.nationality_chip_text(" ") == "국적 전체" and logic.nationality_chip_text("Spain") == "국적 Spain"
    assert logic.age_chip_text("", "") == "나이 전체" and logic.age_chip_text("", "25") == "25세 이하"
    assert logic.age_chip_text("", "23") == "나이 범위"                    # '23세 이하' 칩과 같은 글을 되풀이하지 않는다
    assert not logic.age_filter_active("", "23") and logic.age_filter_active("", "25")
    assert logic.age_filter_active("18", "23") and not logic.age_filter_active(" ", "")
    assert logic.age_chip_text("18", "") == "18세 이상" and logic.age_chip_text("18", "23") == "18~23세"
    assert logic.short_league("LaLiga (Spain)") == "LaLiga"
