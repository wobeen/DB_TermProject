from scouting.gui import logic


def _item(pid, name, **summary):
    base = {"position": "Attack", "sub_position": "Centre-Forward", "pos_group": "FW", "nationality": "France",
            "date_of_birth": "1998-12-20", "age": 27, "current_club": "Real Madrid", "current_value_eur": 180e6,
            "peak_value_eur": 200e6, "peak_date": "2018-06-01", "peak_age": 19, "league_seasons": 11,
            "league_apps": 311, "league_minutes": 23728, "league_goals": 247, "league_assists": 82,
            "ga_per90": 1.2479, "u21_minutes": 7805, "transfers": 8, "max_fee_eur": 180e6}
    return {"player_id": pid, "name": name, "summary": {**base, **summary}, "valuations": [], "by_age": []}


def test_compare_add_refuses_duplicates_and_a_fifth_player():
    ids = [1, 2, 3]
    added, outcome = logic.compare_add(ids, 4)
    assert (added, outcome) == ([1, 2, 3, 4], "added") and ids == [1, 2, 3]       # 원래 목록은 그대로
    assert logic.compare_add(added, 5) == ([1, 2, 3, 4], "full")
    assert logic.compare_add(added, 2) == ([1, 2, 3, 4], "duplicate")
    assert logic.compare_add([], "7") == ([7], "added")


def test_compare_messages():
    assert logic.compare_message("added", "Erling Haaland", 1) == \
        "Erling Haaland을(를) 비교에 추가했습니다 (1/4명). 1명 더 고르면 비교할 수 있습니다."
    assert logic.compare_message("added", "Erling Haaland", 2).endswith("'선수 비교' 탭에서 봅니다.")
    assert logic.compare_message("duplicate", "Erling Haaland", 3) == "Erling Haaland: 이미 비교 목록에 있습니다 (3/4명)."
    assert "최대 4명" in logic.compare_message("full", "X", 4) and "×" in logic.compare_message("full", "X", 4)


def test_number_formatting_helpers():
    assert logic.per90_text(1.2479) == "1.25" and logic.per90_text(0) == "0.00" and logic.per90_text(None) == "-"
    assert logic.count_text(23728) == "23,728" and logic.count_text(None) == "-"
    assert logic.minutes_text(7805) == "7,805분"


def test_best_in_row_ties_and_none():
    assert logic.best_in_row([1, 3, 3, None]) == {1, 2}              # 같은 최댓값은 모두
    assert logic.best_in_row([0, None, 0.5]) == {2}
    assert logic.best_in_row([None, 5]) == set()                     # 값이 하나뿐이면 비교할 것이 없다
    assert logic.best_in_row([2, 2.0]) == set()                      # 모두 같으면 표시하지 않는다
    assert logic.best_in_row([None, None]) == set() and logic.best_in_row([]) == set()
    assert logic.best_in_row([0, 0, 1]) == {2}


def test_compare_table_cells_and_emphasis():
    a = _item(1, "A")
    b = _item(2, "B", sub_position="Attacking Midfield", pos_group="MF", date_of_birth="2003-06-29", age=23,
              current_value_eur=None, peak_value_eur=200e6, peak_age=20, league_minutes=13924, ga_per90=None,
              u21_minutes=9513, transfers=3, max_fee_eur=None)
    rows = {r["key"]: r for r in logic.compare_table([a, b])}
    assert [r["label"] for r in logic.compare_table([a, b])][:3] == ["포지션", "국적", "생년월일 (기준일 만 나이)"]
    assert rows["position"]["cells"] == ["ST 공격수", "AMC 미드필더"]
    assert rows["date_of_birth"]["cells"] == ["1998-12-20 (27세)", "2003-06-29 (23세)"]
    assert rows["current_value_eur"]["cells"] == ["€180.0M", "-"] and rows["current_value_eur"]["best"] == set()
    assert rows["peak_value_eur"]["cells"] == ["€200.0M (19세)", "€200.0M (20세)"]
    assert rows["peak_value_eur"]["best"] == set()                        # 같은 값끼리는 표시 없음
    assert rows["league_minutes"]["cells"] == ["23,728분", "13,924분"] and rows["league_minutes"]["best"] == {0}
    assert rows["ga_per90"]["cells"] == ["1.25", "-"] and rows["ga_per90"]["best"] == set()
    assert rows["u21_minutes"]["best"] == {1}
    assert rows["transfers"]["cells"] == ["8회 · 최고 €180.0M", "3회"]
    for key in ("position", "nationality", "date_of_birth", "current_club", "transfers"):
        assert rows[key]["best"] == set()                                 # 우열이 아닌 행은 강조하지 않는다
    c = _item(3, "C", date_of_birth=None, age=None, peak_value_eur=None, peak_age=None, current_club=None)
    rows = {r["key"]: r for r in logic.compare_table([c])}
    assert rows["date_of_birth"]["cells"] == ["-"] and rows["peak_value_eur"]["cells"] == ["-"]
    assert rows["current_club"]["cells"] == ["-"]


def test_by_age_cells_and_table_cover_the_full_age_range():
    assert logic.by_age_cell(None) == ""
    row = {"age": 18, "club_name": "Paris Saint-Germain", "clubs": ["Paris Saint-Germain", "AS Monaco"],
           "minutes": 2171, "ga": 20}
    assert logic.by_age_cell(row) == "Paris Saint-Germain 외 1 · 2,171분 · 20"
    assert logic.by_age_cell({"club_name": "Bayer 04 Leverkusen", "clubs": ["Bayer 04 Leverkusen"], "minutes": 90,
                              "ga": 0}) == "Leverkusen · 90분 · 0"
    a = {"by_age": [{"age": 17, "club_name": "A", "clubs": ["A"], "minutes": 100, "ga": 1},
                    {"age": 20, "club_name": "A", "clubs": ["A"], "minutes": 300, "ga": 3}]}
    b = {"by_age": [{"age": 19, "club_name": "B", "clubs": ["B"], "minutes": 50, "ga": 0},
                    {"age": None, "club_name": "B", "clubs": ["B"], "minutes": 9, "ga": 0}]}
    table = logic.by_age_table([a, b])
    assert [age for age, _cells in table] == [17, 18, 19, 20]             # 빈 나이도 한 줄
    assert table[0][1] == ["A · 100분 · 1", ""] and table[1][1] == ["", ""] and table[2][1] == ["", "B · 50분 · 0"]
    assert logic.by_age_table([{"by_age": []}]) == []


def test_compare_series_and_tooltip():
    vals = [{"date": "2017-01-01", "age": None, "value_eur": 1e6},
            {"date": "2018-01-01", "age": 19.04, "value_eur": 5e6},
            {"date": "2019-01-01", "age": 20.04, "value_eur": 5e6},
            {"date": "2020-01-01", "age": 21.04, "value_eur": 2e6}]
    by_age = logic.compare_series(vals, logic.AGE_AXIS)
    assert by_age["x"] == [19.04, 20.04, 21.04] and by_age["y"] == [5.0, 5.0, 2.0]   # 나이를 모르면 뺀다
    assert by_age["peak"] == 0                                                         # 처음 최고값에 닿은 점
    by_date = logic.compare_series(vals, logic.DATE_AXIS)
    assert by_date["x"][0] == "2017-01-01" and len(by_date["points"]) == 4 and by_date["peak"] == 1
    assert logic.compare_series([], logic.AGE_AXIS)["peak"] is None
    assert logic.compare_tooltip("Kylian Mbappé", vals[1]) == ["Kylian Mbappé", "2018-01-01 · 만 19.0세", "€5.0M"]
    assert logic.compare_tooltip("X", vals[0]) == ["X", "2017-01-01", "€1.0M"]
