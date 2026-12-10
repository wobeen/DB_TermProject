# 축구 유망주 스카우팅 DB
%sub 스냅샷 기반 파생 계층과 누수 없는 유망주 추천 (SQLite + Python)
%meta 과목: 데이터베이스 텀프로젝트
%meta 이름: NAME / 학번: 00000000
%meta 제출일: YYYY-MM-DD
[[COVER]]
[[TOC]]

## 1. 프로젝트 개요

### 1.1 목적

구단은 어린 유망주에게 큰 돈을 쓴다. 그러나 유망주 평가는 아직 스카우트의 판단과 시장가치에 크게 기댄다. 이 프로젝트는 공개 데이터로 두 가지를 해결하는 것을 목표로 했다.

- **빠른 스카우팅 질의**: 선수의 시즌별 기록, 같은 나이·포지션 안에서의 위치, 비슷한 과거 선수를 대화형 속도로 보여 준다.
- **미래 정보 누수 없는 평가**: 과거 시점에서 추천을 다시 만들고 실제 결과와 비교한다. 이때 그 시점 이후의 데이터가 섞이면 안 된다.

두 목표의 공통 해법은 DB 설계다. 원천 기록을 질의마다 집계하지 않고, 시즌 단위 사실과 기준 시점(스냅샷)별 표준화 점수를 미리 만들어 둔다. 모든 파생 행에는 스냅샷 키를 붙인다.

### 1.2 무엇을 만들었나

| 구성 요소 | 내용 | 위치 |
|---|---|---|
| DB 스키마 | 원천 9개, 파생·기준 데이터 11개, 서비스 7개 테이블과 `*_asof` 뷰, 인덱스 | `db/schema.sql`, `views.sql`, `indexes.sql`, `reference_data.sql` |
| 적재·파생 파이프라인 | 다운로드, 적재, 출전 구간 모델, 시즌 지표, 스냅샷 빌드 | `pipeline/`, `scripts/setup_db.py` |
| 서비스 계층 | 모든 기능을 Python 함수로 제공한다. SQL은 여기에만 있다 | `scouting/services/` |
| CLI | 한국어 메뉴. 스카우트 메뉴 8개 + 관리자 메뉴 5개 | `python -m scouting` |
| GUI | 읽기 전용 탐색기. 탭 3개: 선수 검색(커리어 화면 포함), 저평가 유망주, 선수 비교 (Tkinter + matplotlib) | `python -m scouting.gui` |
| 유망주 추천기 v2 | 3년 뒤 수준(level)과 성장(growth)을 따로 순위화한다 | `scouting/services/prospects.py`, `bench/v2/` |
| 벤치마크 | 원천 재계산과 파생 경로의 속도 비교, EXPLAIN, cProfile, 갱신 비용 | `bench/` |

### 1.3 결과 요약

| 항목 | 결과 | 근거 |
|---|---|---|
| 데이터 규모 | 선수 50,149명, 경기 87,744건, 출전 1,880,148건, 경기 이벤트 1,255,088건, 시장가치 656,301건 | `bench/results/env.json` |
| 질의 속도 | 원천 재계산(인덱스 없음) 대비 16.2배 ~ 6,236.8배 빠르다. 결과는 같다(검증 8항목 모두 PASS) | `bench/results/query_summary.csv` |
| 추가 비용 | 파생 테이블 116.5 MB, 시즌 1개 갱신 14.3초 | `bench/results/refresh.csv` |
| 3년 뒤 수준 예측 | 시장가치 순위가 가장 강하다(test AP 0.791). v1 유사도는 0.330 / 0.363 | `bench/v2/results/summary.md` |
| 3년 뒤 성장 예측 | v2 성장 점수가 모든 기준선을 이긴다. test Spearman ρ 0.296, P@10 0.289 (싼 선수 순 0.206, 0.175) | `bench/v2/results/summary.md` |
| 누수 방지 | 스냅샷 키, `*_asof` 뷰, 부분 시즌 테이블, 결과 창 규칙, rolling origin 보정 | 4.5절, 7.3절 |

> **핵심 결론.** 스냅샷 키를 가진 파생 계층은 속도와 정확성을 함께 얻는 DB 설계다. 인덱스만으로는 부족했다(Q2·Q3에서 1.3배). 유망주의 3년 뒤 "수준"은 시장가치가 가장 잘 맞힌다. 이 프로젝트의 추천기가 더한 가치는 "저평가 순위", 즉 3년 동안 가치가 가장 많이 오를 선수를 고르는 일이다.

## 2. 데이터

### 2.1 출처와 규모

- 출처: Transfermarkt datasets (`dcaribou/transfermarkt-datasets`), 라이선스 CC0, 2026-07-06 스냅샷.
- 범위: 출전 기록이 꾸준한 유럽 1부 리그 14개(GB1, ES1, IT1, L1, FR1, PO1, NL1, BE1, TR1, RU1, UKR1, SC1, GR1, DK1), 2012~2025 시즌.
- 2024년부터 추가된 리그(MLS, K리그 등)는 출전 기록이 0건이라 분석에서 뺐다. 이적 이력에는 나온다.

적재 후 규모는 선수 50,149명, 경기 87,744건, 출전 1,880,148건, 라인업 2,830,412건, 경기 이벤트 1,255,088건, 시장가치 656,301건, 이적 175,165건이다(`env.json`). 테이블별 행 수는 4.2절에 있다.

### 2.2 있는 것과 없는 것

| 있는 것 | 없는 것 |
|---|---|
| 출전별 출전 시간, 골, 도움, 카드 | 태클, 인터셉트, 패스, 슈팅 |
| 경기별 선발 명단(2013~2025 시즌 약 99%, 2012 시즌 0%) | 골키퍼 선방 기록 |
| 골·카드·교체 이벤트와 발생 분 | xG 등 이벤트 단위 고급 지표 |
| 날짜가 붙은 시장가치, 이적 기록 | 2024년 이후 추가 리그의 출전 기록 |

없는 지표 때문에 수비수와 골키퍼는 출전 시간, **출전 중** 실점·무실점·득실차, 리그 수준으로만 묘사할 수 있다. 출전 중 실점은 데이터에 직접 없다. 그래서 출전 구간 모델을 만들었다(5.1절).

### 2.3 데이터 품질 확인

| 확인 항목 | 결과 (`docs/CONTRACT.md` §1) |
|---|---|
| 득점 이벤트 정합성 | 구단별 득점 이벤트 합이 경기 스코어와 일치하는 비율 99.74% (2013~2023 리그) |
| 출전 구간 모델 | 계산한 출전 시간이 `minutes_played`와 ±5분 이내인 비율 99.989% (109,855 / 109,867, 2018 시즌 리그) |
| 참조 무결성 | 원천에 없는 구단 17,923개를 stub 구단으로 추가했다. 선수 정보가 없는 라인업 315,555행은 뺐다 |
| 중복·이상값 | 라인업 (경기, 선수) 중복 12건은 선발 행만 남겼다. 키 140cm 미만 13건은 NULL로 바꿨다 |
| 포지션 분포 | Attack 13,502 / Defender 15,961 / Goalkeeper 5,828 / Midfield 14,272 / Missing 586 |
| 출전 기록 누락 | 원천 자체에 빠진 시즌이 있다. 예: Vinícius Júnior의 2020/21 시즌 출전 행이 0건이다(9장) |

## 3. 시스템 구성

### 3.1 3계층 구조

DB는 원천, 파생, 서비스의 3계층으로 나눴다. 애플리케이션은 화면, 서비스, 연결의 3단으로 나눴다.

```diagram
  CLI: python -m scouting              GUI: python -m scouting.gui
  (한국어 메뉴, 전체 기능)             (읽기 전용 탐색기, SQL 없음)
            |                                   |
            +-----------------+-----------------+
                              |
                  scouting/services  (모든 SQL은 여기에만 있다)
                              |
                  scouting/db.py     (connect, transaction)
                              |
                  SQLite data/scouting.sqlite (단일 파일)
                  원천 계층 → 파생 계층 → 서비스 계층
```

| 계층 | 하는 일 | 대표 테이블 |
|---|---|---|
| 원천 계층 | Transfermarkt 원천을 정규화해 그대로 보관한다. CHECK, FK, STRICT 타입으로 잘못된 행을 막는다 | `player`, `game`, `appearance`, `game_event`, `player_valuation` |
| 파생 계층 | 선수×시즌 사실과 지표를 한 번 계산해 둔다. 스냅샷마다 코호트 기준치, z-score, 월드클래스 라벨을 저장한다 | `player_season`, `player_season_metric`, `player_season_z`, `world_class_label` |
| 서비스 계층 | 사용자와 사용자가 만든 데이터를 저장한다 | `app_user`, `watchlist`, `scouting_note`, `recommendation_*` |

### 3.2 사용 기술

| 영역 | 기술 | 비고 |
|---|---|---|
| DBMS | SQLite ≥ 3.37 (STRICT 테이블) | 측정 환경 SQLite 3.50.4 |
| 언어 | Python ≥ 3.11 | 런타임은 표준 라이브러리만 쓴다. 측정 환경 Python 3.14.0 |
| 추천 로직 | SQL (CTE, 윈도 함수, GROUP BY) | ML 라이브러리(numpy, pandas, sklearn)는 쓰지 않았다 |
| GUI | Tkinter + matplotlib | 작업 스레드마다 별도 SQLite 연결 |
| 테스트·실험 | pytest, cProfile, `EXPLAIN QUERY PLAN` | `tests/`, `bench/` |
| 보고서 | python-docx, Microsoft Word(PDF 변환), PyMuPDF | `report/` |

### 3.3 디렉터리 구조

| 경로 | 내용 |
|---|---|
| `db/` | `schema.sql`, `views.sql`, `indexes.sql`, `reference_data.sql` |
| `pipeline/` | `download.py`, `load.py`, `derive.py` (출전 구간, 시즌 지표, 스냅샷) |
| `scripts/` | `setup_db.py`, `build_v2_snapshots.py`, `capture_gui.py` |
| `scouting/db.py` | 유일한 DB 연결 지점(`connect`, `transaction`) |
| `scouting/services/` | `players`, `knn`, `recommend`, `prospects`, `backtest`, `notes`, `watchlist`, `users`, `admin` |
| `scouting/cli/`, `scouting/gui/` | 한국어 CLI, Tkinter GUI(탭: 선수 검색, 저평가 유망주, 선수 비교) |
| `tests/` | `pipeline/`, `app/`, `gui/`, `v2/` |
| `bench/` | 성능 실험(`run_all.py`), v2 검증기와 반복 기록(`bench/v2/`), 결과(`bench/results/`) |
| `docs/` | 요구사항, 기획안, 구현 계약서(`CONTRACT.md`), 교차 리뷰 |
| `report/` | 영문 보고서, 이 한국어 보고서, 그림, CLI 출력 기록 |

## 4. DB 설계

### 4.1 ER 다이어그램

![w=1.0 그림 1. ER 다이어그램. 파란색은 원천, 초록색은 파생(스냅샷 키), 주황색은 서비스 계층이다. 화살표는 FK(자식 → 부모)다. NOT NULL과 CHECK 조건은 `db/schema.sql`에 있다.](figures/er_ko.png)

- 1:N 관계: 구단–선수, 선수–출전, 스냅샷–z-score.
- N:M 관계: 사용자–선수(`watchlist`로 해소).
- `player_season_z`의 `age`, `pos_group`(그림의 * 표시)은 k-NN 인덱스를 위해 일부러 비정규화했다. 같은 트랜잭션에서 함께 쓰도록 빌드 코드가 보장한다.

### 4.2 테이블 목록

행 수는 벤치마크 시점 `env.json` 값이다(스냅샷 4개: `current`, `bt2018`, `bt2019`, `bt2020`). 측정용 DB라 서비스 계층에는 관리자 계정 1개만 있었다. 기본키는 그림 1에 있다.

| 계층 | 테이블 | 행 수 | 역할 |
|---|---|---|---|
| 원천 | `competition` | 65 | 리그·대회, 수록 여부(`is_covered`), 빅5 여부 |
| 원천 | `club` | 18,719 | 구단, stub 여부 |
| 원천 | `player` | 50,149 | 선수, 생성 열 `pos_group` |
| 원천 | `game` | 87,744 | 경기, 시즌, 스코어 |
| 원천 | `appearance` | 1,880,148 | 출전, UNIQUE(game_id, player_id) |
| 원천 | `game_lineup` | 2,830,412 | 선발 여부 |
| 원천 | `game_event` | 1,255,088 | 골·카드·교체 이벤트와 분 |
| 원천 | `player_valuation` | 656,301 | 시장가치 이력, PK (player_id, date) |
| 원천 | `transfer` | 175,165 | 이적과 이적료 |
| 파생 | `competition_season_strength` | 196 | 리그×시즌 수준(평균 시장가치) |
| 파생 | `player_season` | 90,238 | 시즌 사실: 나이, 출전, 출전 중 득실. PK (player_id, season) |
| 기준 | `metric`, `metric_weight` | 11, 29 | 지표 사전, 포지션별 지표 가중치 |
| 파생 | `player_season_metric` | 817,106 | 지표 값(세로형). PK (player_id, season, metric_code) |
| 파생 | `snapshot` | 4 | 기준 시점 `as_of_date` |
| 파생 | `player_season_partial` | - | 겨울 스냅샷의 진행 중 시즌 부분 집계 |
| 파생 | `cohort_baseline` | 3,520 | 스냅샷·포지션·나이·지표별 평균, 표준편차, n |
| 파생 | `player_season_z` | 1,997,025 | 코호트 z-score. PK에 `snapshot_id` 포함 |
| 기준 | `world_class_definition` | 2 | 월드클래스 정의 2개 |
| 파생 | `world_class_label` | 396,504 | 스냅샷·정의별 월드클래스 라벨 |
| 서비스 | `app_user` | 1 | 사용자, 역할 scout\|admin |
| 서비스 | `watchlist`, `scouting_note` | 0, 0 | 관심 선수와 메모, 평점 1~5와 노트 |
| 서비스 | `recommendation_run`, `_item`, `_evidence` | 0, 0, 0 | 추천 실행 조건, 결과, 근거 이웃 |
| 서비스 | `backtest_result` | 0 | 백테스트 precision/recall |

`player_season_partial`은 겨울 스냅샷에만 행이 있다. 벤치마크 시점에는 겨울 스냅샷이 없어서 `env.json`에 행 수가 없다.

지표는 11개이고, 포지션군마다 쓰는 지표와 가중치가 다르다(`db/reference_data.sql`, "-"는 쓰지 않음). 두 지표는 낮을수록 좋다.

| 지표 | 의미 | 공식 | GK | DF | MF | FW |
|---|---|---|---|---|---|---|
| `minutes_share` | 출전 시간 점유율 | league_minutes / (team_league_games·90) | 2.0 | 2.0 | 2.0 | 2.0 |
| `start_rate` | 선발 비율 | league_starts / team_league_games | 1.0 | 1.0 | 1.0 | 1.0 |
| `goals_per90` | 90분당 득점 | goals·90 / league_minutes | - | - | - | 2.0 |
| `assists_per90` | 90분당 도움 | assists·90 / league_minutes | - | - | 1.0 | - |
| `ga_per90` | 90분당 공격포인트 | (goals+assists)·90 / league_minutes | - | 0.5 | 1.5 | 1.5 |
| `onpitch_gd_per90` | 출전 중 90분당 득실차 | (onpitch_gf−onpitch_ga)·90 / league_minutes | - | 1.0 | 1.0 | 0.5 |
| `onpitch_ga_per90` | 출전 중 90분당 실점 (낮을수록 좋음) | onpitch_ga·90 / league_minutes | 2.0 | 1.5 | - | - |
| `clean_sheet_rate` | 무실점 선발 비율 | clean_sheets / league_starts | 2.0 | 1.0 | - | - |
| `cards_per90` | 90분당 카드 (낮을수록 좋음) | (yellow+3·red)·90 / league_minutes | - | 0.5 | - | - |
| `comp_strength` | 리그 수준 | log10(comp_strength_eur + 1) | 2.0 | 2.0 | 2.0 | 2.0 |
| `uefa_minutes` | UEFA 대회 출전 | ln(1 + uefa_minutes) | 1.0 | 1.0 | 1.0 | 1.0 |

z-score는 같은 스냅샷·포지션군·나이 코호트 안에서 계산한다. 코호트 크기 n ≥ 20, 표준편차 > 0인 경우만 만들고, 낮을수록 좋은 지표는 부호를 뒤집고, [-4, 4]로 자른다.

### 4.3 주요 DDL

가장 큰 파생 테이블 `player_season_z`의 정의다(`db/schema.sql`). `STRICT`는 타입이 틀린 값을 변환하지 않고 거부한다. 복합 FK와 `ON DELETE CASCADE` 때문에 z-score는 없는 시즌 사실을 가리킬 수 없다. 시즌을 다시 계산하면 그 시즌의 z 행도 함께 지워진다.

```sql
CREATE TABLE player_season_z (
    snapshot_id  INTEGER NOT NULL REFERENCES snapshot(snapshot_id) ON DELETE CASCADE,
    player_id    INTEGER NOT NULL,
    season       INTEGER NOT NULL,
    pos_group    TEXT    NOT NULL CHECK (pos_group IN ('GK','DF','MF','FW')),
    age          INTEGER NOT NULL,
    metric_code  TEXT    NOT NULL REFERENCES metric(metric_code),
    z            REAL    NOT NULL,   -- higher_is_better=0 지표는 부호를 뒤집어 저장(클수록 좋음)
    PRIMARY KEY (snapshot_id, player_id, season, metric_code),
    FOREIGN KEY (player_id, season) REFERENCES player_season(player_id, season) ON DELETE CASCADE
) WITHOUT ROWID, STRICT;
```

### 4.4 제약조건

| 종류 | 예 | 막는 것 |
|---|---|---|
| STRICT 타입 | 모든 테이블 `STRICT` | 문자열이 숫자 열에 들어가는 등 암묵적 타입 변환 |
| 도메인 CHECK | `pos_group IN ('GK','DF','MF','FW')`, `minutes_played BETWEEN 0 AND 150`, `rating BETWEEN 1 AND 5` | 범위 밖 값 |
| 날짜 형식 CHECK | `date IS date(date)` | 'YYYY-MM-DD'가 아닌 날짜 |
| 행 내부 CHECK | `league_starts BETWEEN 0 AND league_apps`, `home_club_id <> away_club_id` | 서로 모순되는 열 값 |
| 라벨 일관성 | `CHECK ((is_world_class = 1) = (achieved_on IS NOT NULL))` | 월드클래스인데 달성일이 없는 라벨 |
| UNIQUE | `appearance(game_id, player_id)`, `app_user.username`, `snapshot.name` | 중복 출전, 중복 계정 |
| FK + CASCADE | `player_season_z` → `player_season`, `snapshot` | 고아 z-score, 스냅샷 삭제 후 남는 행 |

적재 후 `PRAGMA foreign_key_check` 결과가 0행이어야 한다는 규칙도 두었다(`docs/CONTRACT.md` §3.1).

### 4.5 스냅샷과 누수 방지

`player_season`에는 모든 시즌이 있다. 2018-07-01 시점의 추천을 재현할 때 그 뒤에 끝난 시즌이 보이면 안 된다. 질의마다 날짜 조건을 붙이는 대신 뷰 하나로 막았다(`db/views.sql`):

```sql
-- 시즌 종료일(season+1년 6/30)이 as_of 이전인 완료 시즌만
CREATE VIEW v_player_season_asof AS
SELECT s.snapshot_id, ps.*
FROM snapshot s
JOIN player_season ps ON date((ps.season + 1) || '-06-30') < s.as_of_date;
```

- 추천과 백분위 코드는 원천 테이블을 직접 읽지 않는다. `*_asof` 뷰나 스냅샷 키 테이블만 읽는다.
- 코호트 기준치, z-score, 라벨은 기본키에 `snapshot_id`가 있다. 스냅샷마다 따로 계산되므로 다른 시점의 값이 섞일 수 없다.
- 시장가치도 `v_valuation_asof`, `v_latest_value_asof`처럼 `date < as_of_date`인 행만 보인다.
- 교차 리뷰(`docs/reviews/review_pipeline_app.md`)에서 `bt2018` 스냅샷에 2017 시즌 이후의 z 행이 0건, `achieved_on`이 as_of 이후인 라벨이 0건임을 확인했다.

겨울 기준점(1월 1일)은 진행 중인 시즌이 필요하다. 그런데 `player_season`의 그 시즌 행은 as_of 뒤의 경기까지 센다. 그래서 `player_season_partial`(as_of 이전 경기만 센 부분 집계)을 따로 두고, 두 테이블을 뷰 하나로 합쳤다(`db/views.sql`, 열 목록 생략):

```sql
CREATE VIEW v_player_season_asof_all AS
SELECT snapshot_id, player_id, season, age, pos_group, ..., comp_strength_eur, 0 AS is_partial
FROM v_player_season_asof
UNION ALL
SELECT snapshot_id, player_id, season, age, pos_group, ..., comp_strength_eur, 1 AS is_partial
FROM player_season_partial;
```

### 4.6 인덱스

`db/indexes.sql`에 `ix_` 인덱스 15개가 있다. 성능에 가장 중요한 세 개는 다음과 같다.

| 인덱스 | 정의 | 쓰임 |
|---|---|---|
| `ix_appearance_player_date` | appearance(player_id, date) | 선수 한 명의 출전 기록 조회(원천 경로) |
| `ix_game_event_game_type` | game_event(game_id, type, minute) | 경기별 골·교체 이벤트(출전 구간 계산) |
| `ix_psz_cohort` | player_season_z(snapshot_id, pos_group, age, metric_code, player_id, season, z) | k-NN 비교 풀. 필요한 열을 모두 담은 커버링 인덱스 |

## 5. 구현

### 5.1 적재와 파생 계산

파이프라인은 다운로드(sha256 확인) → 적재(`load_all`, 테이블마다 트랜잭션 하나) → 리그 수준(`build_competition_strength`) → 시즌 사실(`build_player_season`) → 스냅샷(`build_snapshot`, 한 트랜잭션) 순서로 돈다. 모두 `scripts/setup_db.py` 하나로 실행된다.

수비수와 골키퍼에게 중요한 값은 **그 선수가 뛰는 동안** 팀이 내준 골이다. 데이터에는 이 값이 없어서 출전 구간 `(in, out]`을 복원했다.

- `in`: 선발이면 0, 아니면 교체 투입 이벤트의 분.
- `out`: 교체 아웃 분과 퇴장 분 중 이른 쪽. 둘 다 없으면 무한대.
- 골 이벤트 분 `m`이 `in < m ≤ out`이면 출전 중 득점 또는 실점으로 센다.
- 선발 여부는 라인업 테이블에서 읽는다. 라인업이 없는 2012 시즌은 "교체 투입 이벤트가 없으면 선발"로 판정한다.

이 모델은 2018 시즌 리그 출전의 99.989%(109,855 / 109,867)에서 기록된 출전 시간을 ±5분 안으로 재현했다. 핵심 SQL은 다음과 같다(`pipeline/derive.py`):

```sql
CREATE TEMP TABLE t_pitch AS
SELECT x.game_id, x.player_id,
       COALESCE(SUM(CASE WHEN gl.club_id = x.club_id THEN 1 END), 0) AS gf,
       COALESCE(SUM(CASE WHEN gl.club_id <> x.club_id THEN 1 END), 0) AS ga
FROM t_lg0 x
JOIN t_goal gl ON gl.game_id = x.game_id
WHERE x.side_ok = 1 AND x.inn IS NOT NULL
  AND gl.club_id IN (x.home_club_id, x.away_club_id)
  AND ((gl.minute = -1 AND x.inn = 0 AND x.out_min IS NULL)
       OR (gl.minute >= 0 AND gl.minute > x.inn AND gl.minute <= COALESCE(x.out_min, 1000000)))
GROUP BY x.game_id, x.player_id
```

### 5.2 DB 연결과 트랜잭션

모든 모듈은 `scouting/db.py`로만 연결한다. 연결은 autocommit 모드이고, 외래키 검사를 켜고, 잠금 대기 시간을 둔다. 쓰기는 반드시 `transaction()`으로 감싼다. 이미 트랜잭션 안이면 SAVEPOINT로 중첩한다. 아래는 실제 코드에서 독스트링을 빼고, 버전 검사와 SAVEPOINT 분기를 `...`로 줄인 것이다(`scouting/db.py`):

```python
def connect(path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    ...
    conn = sqlite3.connect(db_path(path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn

@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    if conn.in_transaction:
        ...
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
```

- `BEGIN IMMEDIATE`는 시작할 때 쓰기 잠금을 잡는다. 다른 쓰기 작업과 겹치면 `busy_timeout` 5초 동안 기다린다.
- 추천 실행은 실행 조건(`_save_run`), 결과 항목(`_save_items`), 근거 이웃(`_save_evidence`)을 `with transaction(conn):` 하나로 저장한다(`scouting/services/recommend.py`). 중간에 실패하면 아무것도 남지 않는다.
- `build_snapshot`도 기존 행 삭제와 재계산을 한 트랜잭션으로 한다. 실패하면 이전 스냅샷 값이 그대로 남는다.

### 5.3 핵심 SQL 1: 유사 선수 k-NN

후보 선수(시즌 L)와 같은 포지션군·같은 나이의 과거 선수-시즌을 비교한다. 거리는 공유 지표의 가중 RMS z 차이다. 공유 지표 가중치가 60% 미만이면 비교하지 않는다. 거리 계산과 이웃 선정을 SQL 하나로 처리한다(`scouting/services/knn.py`, 발췌):

```sql
pairs AS (  -- 후보 × 비교 풀(같은 스냅샷·포지션군·나이, season <= pool_max, 본인 제외)
    SELECT cv.player_id AS cand_id, pz.player_id AS nb_id, pz.season AS nb_season,
           SUM(cv.weight * (cv.z - pz.z) * (cv.z - pz.z)) AS wss,
           SUM(cv.weight) AS sw
    FROM cv
    JOIN player_season_z pz
      ON pz.snapshot_id = :snap AND pz.pos_group = :pos
     AND pz.age = cv.age AND pz.metric_code = cv.metric_code
    WHERE pz.season <= :pool_max AND pz.player_id <> cv.player_id
    GROUP BY cv.player_id, pz.player_id, pz.season
),
ranked AS (
    SELECT p.cand_id, p.nb_id, p.nb_season, p.wss / p.sw AS d2,
           ROW_NUMBER() OVER (PARTITION BY p.cand_id
                              ORDER BY p.wss / p.sw, p.nb_id, p.nb_season) AS rn
    FROM pairs p
    JOIN ctot t ON t.player_id = p.cand_id
    WHERE p.sw * 10 >= t.tw * 6
)
```

- 60% 규칙은 `p.sw * 10 >= t.tw * 6`처럼 정수 비교로 써서 부동소수 오차를 피했다.
- 정렬은 d²로 하고, 제곱근은 Python에서 취한다. SQLite 빌드에 따라 수학 함수가 없을 수 있기 때문이다.
- v1 추천 점수는 이웃 중 월드클래스의 거리 가중 비율이다: `sum(is_wc/(d+0.1)) / sum(1/(d+0.1))`.
- `pz` 조회는 커버링 인덱스 `ix_psz_cohort`로 처리된다(8.3절).

### 5.4 핵심 SQL 2: 집합 비교 ALL / SOME

"기준 돌파 유망주"는 같은 나이의 월드클래스 선수 **전원**(ALL) 또는 **한 명 이상**(SOME)보다 지표가 높은 후보를 찾는다. SQLite에는 `ALL`/`SOME`이 없어서 존재 한정자로 바꿔 썼다. 코드 주석에 원래 형태를 함께 남겼다(`scouting/services/recommend.py`):

```python
# SQLite 는 ALL/SOME/ANY 를 지원하지 않으므로 존재 한정자로 재작성한다.
#   mode="all":  원래 형태  cv.value >  ALL (SELECT s.value FROM s WHERE s.age = cv.age)
#                재작성     NOT EXISTS (SELECT 1 FROM s WHERE s.age = cv.age AND s.value >= cv.value)
#   mode="some": 원래 형태  cv.value >  SOME (SELECT s.value FROM s WHERE s.age = cv.age)
#                재작성     EXISTS     (SELECT 1 FROM s WHERE s.age = cv.age AND s.value <  cv.value)
# 빈 집합에서 > ALL 은 참이지만(공허한 참) 의미가 없으므로 비교 월클이 0명이면 제외한다(EXISTS 조건).
```

- 비교 집합 `S`가 비면 `x > ALL(S)`는 모든 후보에게 참이 된다. 그래서 질의에 `WHERE EXISTS (SELECT 1 FROM s WHERE s.age = cv.age)`를 추가했다.
- `x > SOME(S)`는 빈 집합에서 거짓이므로 이 보호 조건이 필요 없다.
- 테스트는 두 재작성 결과를 `x > MAX(S)`, `x > MIN(S)`와 비교한다.

### 5.5 서비스 계층 원칙

- **SQL은 서비스 계층에만 있다.** CLI와 GUI는 `scouting/services`의 함수만 부른다. GUI 코드에는 SQL이 없다.
- **값은 항상 바인딩한다.** 사용자 입력은 `?`나 `:name`으로만 넣고, f-string으로 값을 끼워 넣지 않는다.
- **소유권은 WHERE 절로 강제한다.** 노트와 워치리스트의 `UPDATE`/`DELETE`에는 항상 `AND user_id = ?`가 붙는다.
- **권한은 서비스가 검사한다.** SQLite에는 `GRANT`와 사용자 계정이 없다. 관리자 함수는 `require_admin(conn, actor)`로 DB에 저장된 현재 역할을 확인한다.
- **스레드마다 연결을 따로 쓴다.** GUI의 오래 걸리는 작업은 작업 스레드(`scouting/gui/common.py:BackgroundJobs`)에서 돌고, 그 스레드는 `scouting.db.connect`로 자기 연결을 연다. sqlite3 연결은 스레드를 넘으면 안 되기 때문이다. 결과는 큐로 돌려준다.
- **잘못된 입력에도 멈추지 않는다.** CLI는 `IntegrityError`와 잘못된 입력을 한국어 안내로 바꾸고 같은 항목을 다시 묻는다.

## 6. 기능과 실행 결과

### 6.1 CLI 메뉴

`python -m scouting`으로 실행한다. 로그인하면 역할에 따라 메뉴가 달라진다.

| 번호 | 메뉴 | 하는 일 | 권한 |
|---|---|---|---|
| 1 | 선수 검색 | 이름·포지션군·최대 나이·리그로 찾는다 | scout |
| 2 | 선수 프로필 | 시즌별 성장표, 시장가치 추이, 스냅샷 기준 동나이대 백분위 | scout |
| 3 | 유사 선수 Top-k | 같은 나이·포지션의 과거 선수 중 가장 비슷한 k명(5.3절 k-NN) | scout |
| 4 | 다음 월클 추천 실행 | random, market_value, similarity, hybrid 중 하나로 상위 20명을 추천하고 저장한다 | scout |
| 5 | 내 추천 기록 | 저장된 run, 선수별 근거 이웃 | scout |
| 6 | 워치리스트 | 관심 선수 조회·추가·메모 수정·삭제 | scout |
| 7 | 스카우팅 노트 | 평점(1~5)과 메모. 본인 노트만 수정·삭제 | scout |
| 8 | 기준 돌파 유망주 | 같은 나이 월클과 `> ALL` / `> SOME` 비교(5.4절) | scout |
| 9 | 데이터 현황 | 테이블별 행 수, 스냅샷 목록과 빌드 시각 | admin |
| 10 | 스냅샷 재계산 | 코호트 기준치·z-score·라벨 재계산(한 트랜잭션) | admin |
| 11 | 월클 정의 관리 | 정의 추가·수정·삭제. 수정하면 라벨을 다시 계산한다 | admin |
| 12 | 백테스트 실행 | 과거 스냅샷 run의 precision/recall | admin |
| 13 | 사용자 역할 변경 | scout ↔ admin | admin |

### 6.2 콘솔 실행 결과

아래 출력은 실제 DB 복사본에서 관리자 계정 `demo`로 메뉴를 실행한 기록이다(`report/console/`, 입력은 `drive.py`가 넣었다).

**메뉴 3: 유사 선수 Top-k.** Lamine Yamal(ID 937958), 스냅샷 `current`, k = 5, 정의 1(최고 시장가치 €50M 이상). 같은 17세 시점의 과거 공격수 중 가장 비슷한 5명이 나왔고, 그중 3명이 뒤에 월드클래스(O)가 됐다.

```console
시즌 2025 기준 유사 선수 Top-5
순위 |      ID | 이름                  | 시즌 | 나이 | 구단                                    |  거리 | 월클
-----+---------+-----------------------+------+------+-----------------------------------------+-------+-----
   1 |  467720 | Youssoufa Moukoko     | 2022 |   17 | Borussia Dortmund                       | 1.078 | -
   2 |  532826 | Mason Greenwood       | 2019 |   17 | Manchester United                       | 1.098 | O
   3 |  342229 | Kylian Mbappé         | 2016 |   17 | AS Monaco                               | 1.174 | O
   4 | 1060087 | Charalampos Kostoulas | 2024 |   17 | Olympiakos Syndesmos Filathlon Peiraios | 1.314 | -
   5 |  315779 | Christian Pulisic     | 2016 |   17 | Borussia Dortmund                       | 1.326 | O
```

**메뉴 4: 다음 월클 추천.** 스냅샷 `current`, 정의 1, 포지션 DF, 방식 similarity, 기본값(max_age 21, min_minutes 900, k 25, top_n 20). 후보 107명 중 상위 20명을 0.7초에 계산하고 run #2로 저장했다. 상위 5명만 싣는다.

```console
계산 중... (후보 107명)
추천 완료: run #2 (소요 0.7초)
run #2  method=similarity pos=DF max_age=21 k=25 top_n=20 seed=42
순위 |      ID | 이름              | 구단                 |  점수 | 월클이웃 | 시장가치(as_of)
-----+---------+-------------------+----------------------+-------+----------+----------------
   1 |  924117 | Finn Jeltsch      | VfB Stuttgart        | 0.388 |        9 | €35.0M
   2 | 1121298 | Juma Bah          | OGC Nice             | 0.322 |        9 | €10.0M
   3 |  935480 | Martim Fernandes  | FC Porto             | 0.287 |        7 | €12.0M
   4 |  895334 | Yarek Gasiorowski | PSV Eindhoven        | 0.280 |        7 | €18.0M
   5 | 1061336 | Pau Navarro       | Villarreal CF        | 0.260 |        6 | €15.0M
```

**메뉴 8: 기준 돌파 유망주.** 스냅샷 `current`, 정의 1, FW, 지표 `minutes_share`(출전 시간 점유율). ALL 비교는 결과가 없었다. 그 나이의 월드클래스 전원보다 높은 후보가 없기 때문이다(예: 20세는 비교 대상 89명). CLI는 빈 결과의 이유를 함께 알려 준다.

```console
번호> 1
후보 최대 나이 15~30 (빈 입력=21):
표시할 데이터가 없습니다. (기준을 넘는 후보가 없습니다. 방식을 some 으로 바꾸거나 나이·지표를 바꿔 보세요)
```

같은 조건에서 SOME 비교는 84명을 돌려줬다. 상위 5명이다.

```console
FW / minutes_share / SOME 비교: 84명
순위 |      ID | 이름                   | 나이 |    값 | 비교 월클 수 | 월클 최댓값 | 월클 최솟값
-----+---------+------------------------+------+-------+--------------+-------------+------------
   1 |  671735 | Jorg Schreuders        |   20 | 0.925 |           89 |       0.934 |       0.003
   2 |  748804 | Mika Godts             |   20 | 0.878 |           89 |       0.934 |       0.003
   3 |  935109 | Artem Slesar           |   20 | 0.867 |           89 |       0.934 |       0.003
   4 | 1037971 | Dmitriy Pestryakov     |   18 | 0.851 |           70 |       0.900 |       0.000
   5 | 1380311 | Prince Amoako Junior   |   18 | 0.844 |           70 |       0.900 |       0.000
```

1위 Jorg Schreuders의 값 0.925는 20세 월드클래스 최댓값 0.934보다 낮다. 그래서 ALL에는 걸리지 않고 SOME에만 걸린다. 두 결과가 재작성 규칙대로 나온 것이다.

### 6.3 GUI 화면

GUI(`python -m scouting.gui`)는 로그인 없는 읽기 전용 탐색기다. 상단 띠의 `선수 검색` | `저평가 유망주` | `선수 비교` 탭으로 화면을 바꾼다. 오른쪽 위에는 데이터 기준일(경기 2026-07-06, 시장가치 2026-06-12)이 항상 보인다. 아래 화면은 모두 실제 DB에서 찍었다(`scripts/capture_gui.py`).

**선수 검색 화면.** 왼쪽에서 이름, 포메이션 자리, 국적, 거쳐 간 구단, 나이 범위를 고른다. 구단 조건이 있으면 그 구단의 재직 기간 열이 생긴다.

- 이름은 2글자부터 연관 선수 목록이 뜬다.
- 포지션은 선수의 등록 주 포지션 기준이다(예: ST = Centre-Forward).
- 출전 기록만으로 계산한 재직 기간이 2012/13 시즌에 걸치면 `(2012/13 이전 미수록)`을 붙인다.
- 결과 행을 더블클릭하거나 `커리어 보기`를 누르면 커리어 화면으로 간다.

![w=1.0 그림 2. 선수 검색 화면. 조건은 포메이션 4-3-3의 ST 자리, 거쳐 간 구단 Liverpool FC(Premier League)다. 20명을 1.6초에 찾았고, 재직 기간 열은 이적 기록으로 계산했다.](figures/gui_search.png)

**커리어 화면.** 프로필, 구단별 커리어 경로 띠, 같은 시간축의 시장가치 그래프, 시즌별 기록, 출전 시간·공격포인트 그래프, 이적 이력을 한 화면에 보여 준다.

- 시즌별 기록은 시즌 합계 한 줄씩 보여 주고 `＋`로 대회별 행을 펼친다.
- 이적 이력은 최근 5건을 보여 주고 `전체 보기`로 모두 펼친다. 기준일 이후 날짜는 `(예정)`으로 표시한다.
- 시즌별 기록 함수 `career_seasons`는 선수 91845에 대해 실제 DB에서 중앙값 9 ms가 걸린다.

![w=1.0 그림 3. 커리어 화면(Heung-min Son). 위에서부터 프로필과 현재·최고 시장가치, 구단별 경로 띠(노란 눈금은 이적료가 있는 이적), 시장가치 그래프, 시즌별 기록과 그래프, 이적 이력이다. 불러오는 데 0.2초 걸렸다.](figures/gui_career.png)

**저평가 유망주 탭.** 유망주 추천기 v2(7장)의 최종 성장 점수로 21세 이하 선수 상위 20명을 보여 준다.

![w=1.0 그림 4. 저평가 유망주 탭. 기준 시점 2026년 7월(2025/26 시즌 종료 후), 공격수 코호트 162명 중 상위 20명이다. 오른쪽 "추천 이유"는 코호트 안 백분위(S1, 설명용)와 가장 가까운 과거 선수 5명이다. 계산에 4.3초 걸렸다.](figures/gui_undervalued.png)

- 표의 "비슷한 선수 3년 평균 상승"은 S2, "기대 가치 대비"는 S3에 해당한다(7.2절).
- 기준 시점 가치는 오늘 가치가 아니라 그 시점의 가치다.
- 오른쪽 과거 선수 5명은 3년 결과가 모두 기준 시점 전에 끝난 선수다(누수 방지).
- 결과 창이 데이터 안에서 끝난 과거 기준점을 고르면 `사후 3년 최고`, `사후 배수` 열이 생긴다. 이 값은 순위를 매긴 뒤에 읽으므로 점수에 쓰이지 않는다. 최신 기준점에서는 숨긴다.
- 계산은 작업 스레드에서 돌고, 그동안 화면은 멈추지 않는다.

**선수 비교 탭.** 선수 2~4명을 나란히 놓고 시장가치, 리그 기록, 나이별 출전을 비교한다.

![w=1.0 그림 5. 선수 비교 탭. Kylian Mbappé, Erling Haaland, Vinícius Júnior, Jude Bellingham 4명이다. 왼쪽은 나이 기준 시장가치(큰 점은 최고 가치), 오른쪽은 요약 표(노란 칸은 행의 최댓값), 아래는 나이별 리그 출전이다. Vinícius Júnior의 19세 칸이 빈 이유는 9장에 있다.](figures/gui_compare.png)

- **고르기**: 탭 위 `선수 추가` 칸에 이름을 2글자 이상 치고 연관 목록에서 고른다. 검색 결과의 `비교에 추가` 단추(행 오른쪽 클릭 메뉴에도 있다)나 커리어 화면의 `비교에 추가`로도 더한다. 이미 있는 선수는 다시 넣지 않고, 5번째는 거절한다(최대 4명).
- **시장가치 비교**: 선수마다 선 하나다. x축은 `나이 기준`(평가일 당시 나이, 기본)과 `연도 기준`으로 바꾼다. 큰 점은 각자의 최고 가치이고, 점에 커서를 올리면 선수·날짜·나이·금액이 뜬다.
- **요약 표**: 포지션, 국적, 생년월일(기준일 만 나이), 현재 구단·가치, 최고 가치(그때 나이), 리그 시즌 수·출전·출전 시간·골·도움, 90분당 공격포인트, 21세 전 리그 출전 시간, 이적 횟수·최고 이적료. 행마다 가장 큰 값을 노랗게 칠한다(`logic.best_in_row`, 같으면 모두). 나이, 이적 횟수, 이적료처럼 크고 작음이 우열이 아닌 행은 칠하지 않는다. 종합 점수는 만들지 않는다.
- **나이별 리그 출전**: 나이는 시즌 시작일(7월 1일)의 만 나이다. 칸은 `구단 · 리그 출전 시간 · 골+도움`이고, 기록이 없으면 빈칸이다. 누가 더 일찍 1부 리그에서 꾸준히 뛰었는지 보인다.
- **새 SQL이 없다**: `compare.compare_players`는 기존 선수 서비스 `player_card`, `valuation_history`, `career_seasons(league_only=True)`, `transfer_history`를 선수마다 한 번씩 부르고, 요약과 나이별 행은 Python에서 만든다. 실제 DB에서 4명을 불러오는 데 15~22 ms가 걸린다. GUI가 이미 가진 데이터 기준일(`cutoff`)을 넘긴 값이고, 넘기지 않으면 약 172 ms다.
- **화면에서 읽은 것**: 21세 전 리그 출전 시간은 Bellingham이 9,513분으로 가장 많다. 17~20세에 Dortmund와 Real Madrid에서 매 시즌 1,700분 넘게 뛰었다.

### 6.4 사용자 동작과 SQL

GUI와 CLI는 서비스 함수만 부른다. 사용자 동작이 어떤 SQL로 이어지는지 정리했다.

| 화면 | 사용자 동작 | 서비스 함수 | SQL 핵심 절 |
|---|---|---|---|
| GUI | 이름·국적·구단으로 검색 | `players.search_players_ext` | `name LIKE ? ESCAPE '\'`, `club_id IN (SELECT value FROM json_each(?))` |
| GUI | 커리어·이적 이력 열기 | `career_seasons`, `transfer_history` | `GROUP BY g.season, a.club_id, a.competition_id`, `WHERE t.player_id = ? ORDER BY t.transfer_date` |
| GUI | 재직 기간 열 | `players.club_tenures` | `player_id IN (SELECT value FROM json_each(?))`, `MIN(date), MAX(date)` |
| GUI | 저평가 유망주 탭 | `prospects.undervalued_prospects` | `FROM v_player_season_asof_all WHERE is_partial = :partial`, `v.date < :as_of`, S2 풀 `plus_years(as_of′, 3) <= as_of` |
| GUI | 선수 비교 탭 | `compare.compare_players` → `player_card`, `valuation_history`, `career_seasons(league_only=True)`, `transfer_history` | 새 SQL 없음. 위 함수들의 `WHERE ... player_id = ?` 조회를 선수마다 반복 (player, club, player_valuation, appearance, game, game_lineup, transfer) |
| CLI | 프로필 백분위 | `players.cohort_percentiles` | `v_player_season_asof` 코호트에서 `COUNT(*)`, `SUM(cm.value < ?)` |
| CLI | 유사 선수 | `players.similar_players` | `ROW_NUMBER() OVER (PARTITION BY p.cand_id ORDER BY ...)` (`KNN_SQL`) |
| CLI | 추천 실행 | `recommend.run_recommendation` | `with transaction(conn):` run + item + evidence |
| CLI | 기준 돌파 유망주 | `recommend.breakout_prospects` | `NOT EXISTS (... s.value >= cv.value)` / `EXISTS (... s.value < cv.value)` |
| CLI | 노트 수정 | `notes.update_note` | `UPDATE scouting_note SET ... WHERE note_id = ? AND user_id = ?` |

## 7. 유망주 추천기 v2

### 7.1 v1의 결과와 v2를 만든 이유

v1(메뉴 4의 similarity)은 "비슷한 과거 선수 중 월드클래스가 된 비율"로 순위를 매긴다. 백테스트(스냅샷 bt2018~bt2020, 결과 스냅샷 `current`)에서 v1은 시장가치 순위를 넘지 못했다. GK는 후보가 너무 적어 모든 방식의 값이 같으므로 뺐다(`bench/results/SUMMARY.md` §5.4b).

| 방식 (GK 제외, 18셀 평균) | precision@20 | precision@50 | recall@20 | recall@50 |
|---|---|---|---|---|
| random | 0.131 | 0.126 | 0.235 | 0.567 |
| market_value | 0.378 | 0.211 | 0.696 | 0.949 |
| similarity (v1) | 0.294 | 0.186 | 0.546 | 0.847 |
| hybrid | 0.344 | 0.206 | 0.638 | 0.930 |

v1에는 두 가지 문제가 있었다.

- "월드클래스" 라벨이 임의 임계값에 기댄다(정의 1: 최고 시장가치 €50M, GK €30M / 정의 2: 빅5 주전 3시즌 + CL 900분).
- 정의 1은 시장가치와 같은 변수라 시장가치 기준선이 구조적으로 유리하다.

그래서 v2는 라벨 대신 고정 규칙의 3년 결과 두 가지로 순위를 평가한다. **수준(level)**은 3년 안에 얼마나 높이 올라가는가, **성장(growth)**은 3년 동안 가치가 몇 배 오르는가다.

### 7.2 점수 구성

평가 단위는 **기준점(코호트)** 이다. 스냅샷 하나의 포지션군 하나에서 시즌 시작 기준 21세 이하 선수들이다.

| 기준점 종류 | as_of | 읽는 시즌 | 최소 출전 |
|---|---|---|---|
| 여름 | 7월 1일 | 마지막으로 끝난 시즌 | 리그 900분 |
| 겨울 | 1월 1일 | 진행 중 시즌의 부분 집계(`player_season_partial`) | 리그 450분 |

신호는 `*_asof` 뷰와 `date < as_of`인 시장가치·이적만 읽어 만들고, 모두 코호트 안 백분위로 바꾼다. 신호는 6개 블록으로 묶인다: 출전(출전·선발 비율과 그 변화), 무대(리그·UEFA·구단 수준), 기록(포지션별 per90 지표의 z-score 가중 평균), 가치(as_of 시장가치), 상승세(12개월 가치 변화, 마지막 이적료 / 당시 가치), 나이(어릴수록 높다).

| 점수 | 묻는 질문 | 계산 | 최종 쓰임 |
|---|---|---|---|
| S1 | 지금 얼마나 좋은가 | 6개 블록 백분위의 Spearman 가중 합(rolling origin 보정) | 설명용(GUI 추천 이유 막대) |
| S2 | 비슷한 과거 선수는 3년 뒤 얼마나 올랐나 | 궤적 벡터(최근 3시즌 출전 비율, 2시즌 리그 수준, 기록, 가치)가 가까운 과거 기준점 선수 k = 25명의 결과 평균 | 성장 점수의 절반 |
| S3 | 비슷한 성과의 선수보다 지금 얼마나 싼가 | 성과 벡터(출전, 리그 수준, 기록, UEFA, 구단 수준. 시장 신호 제외)가 가까운 과거 선수 25명의 상대 로그 가치 − 본인 값 | 성장 점수의 절반 |
| 최종 level | 3년 뒤 수준 | 시장가치 내림차순(val에서 선택) | 수준 순위 |
| 최종 growth | 3년 뒤 성장 | S2와 S3의 코호트 안 백분위 평균 | 저평가 유망주 탭 |

### 7.3 누수 방지 규칙

| 규칙 | 구현 | 막는 누수 |
|---|---|---|
| 끝난 시즌만 보인다 | `v_player_season_asof` | 기준 시점 뒤에 끝나는 시즌 |
| 겨울은 부분 시즌을 쓴다 | `player_season_partial`, `game.date < as_of` | 진행 중 시즌의 as_of 뒤 경기 |
| 가치·이적은 as_of 이전만 | `v.date < :as_of` | 미래 시장가치 |
| S2 이웃은 결과 창이 닫힌 선수만 | as_of′ + 3년 ≤ as_of, 어기면 `cohort_outcomes(..., visible_before=as_of)`가 `ValueError` | 아직 일어나지 않은 3년 결과 |
| S1 가중치는 rolling origin | 기준점마다 결과 창이 닫힌 train 기준점으로 다시 보정 | 미래 결과로 맞춘 가중치 |
| 사후 열은 점수 뒤에 읽는다 | GUI는 순위 계산 뒤, 결과 창이 닫힌 기준점에서만 표시 | 화면 값이 점수로 새는 것 |

S2 이웃 규칙의 실제 코드다(`scouting/services/prospects.py`, `neighbour_pool`):

```python
        if need_outcome:
            if plus_years(sn["as_of"], OUTCOME_YEARS) > as_of:
                continue
        elif sn["as_of"] >= as_of:
            continue
```

**발견하고 고친 누수.** 처음에는 S1 가중치를 train 결과로 한 번만 보정했다(static). 그 결과 창은 2020-07-01까지 가므로, val 기준점(2018~19)과 test 기준점 w2020(as_of 2020-01-01)에 미래 정보가 섞였다. 검토에서 이를 찾아 rolling origin으로 바꿨다. 수정 후 S1 level AP는 val 0.542 → 0.565, test 0.606 → 0.630이 됐다. 그래도 val에서 시장가치(0.592)가 S1(0.565)을 이겼으므로, 최종 level 출력은 시장가치로 정했다.

### 7.4 검증 방법

검증기 `bench/v2/validator.py`는 반복을 시작하기 전에 고정했고 이후 바꾸지 않았다.

| 목표 | 정답 정의 | 지표 |
|---|---|---|
| 수준(level) | as_of부터 3년 안의 최고 시장가치가 코호트 상위 5% | AP, P@10 |
| 성장(growth) | ln(3년 안 최고 가치 / as_of 가치) | Spearman ρ, P@10(상위 10%) |

기준점은 as_of 날짜로 나눴고 섞지 않았다.

| 분할 | 기준점 | 쓰임 |
|---|---|---|
| train | bt2015~17, w2015~17 | S1 가중치 보정 |
| validation | bt2018~19, w2018~19 | 반복마다 유지/되돌림 결정 |
| test | bt2020~22, w2020~23 | 마지막에 한 번만 실행. 그 뒤 조정 없음 |

bt2023은 결과 창 끝(2026-07-01)이 마지막 시장가치 날짜(2026-06-12)보다 늦어 자동으로 빠졌다.

반복 규칙은 다음과 같다(`bench/v2/ITERATIONS.md`).

- 한 번에 하나만 바꾼다.
- 주 지표(level AP, growth ρ) 중 하나가 val에서 0.01 이상 오르고, 다른 하나가 0.01 넘게 떨어지지 않으면 유지한다.
- 2회 연속 개선이 없으면 멈춘다.
- 골든 세트는 결정에 쓰지 않는다.

| 반복 | 변경 | val 결과 | 결정 |
|---|---|---|---|
| 0 | 기본 설정: level = S1, growth = S2 | level AP 0.542, growth ρ 0.177 | 출발점 |
| 1 | growth = S2 + S3 순위 평균 | growth ρ 0.239 (+0.062) | 유지 |
| 2 | S2/S3 이웃 풀에 여름+겨울 기준점 모두 | growth ρ 0.196 (−0.043) | 되돌림 |
| 3 | S1 가중치를 sign(ρ)·ρ²로 | level AP 0.539 (−0.003) | 되돌림, 2회 연속 미개선으로 종료 |

반복 0의 level AP 0.542는 static 보정 값이다. rolling 보정으로 다시 재면 반복 0은 0.565 / 0.177, 반복 1은 0.565 / 0.239로, 유지 결정은 같다.

### 7.5 결과

test 결과다. 값은 코호트(스냅샷 × 포지션군) 평균이고, 각 칸은 `val → test`다. test 코호트는 level 25개, growth 28개다(`bench/v2/results/summary.md`).

| 방식 | level AP | level P@10 | growth ρ | growth P@10 |
|---|---|---|---|---|
| **v2 최종** (level: 시장가치, growth: S2+S3) | 0.592 → **0.791** | 0.408 → **0.448** | 0.239 → **0.296** | 0.250 → **0.289** |
| S1 rolling (설명용) | 0.565 → 0.630 | 0.417 → 0.372 | - | - |
| 시장가치 내림차순 (비싼 선수 순) | 0.592 → 0.791 | 0.408 → 0.448 | −0.136 → −0.206 | 0.019 → 0.011 |
| 시장가치 오름차순 (싼 선수 순) | 0.027 → 0.029 | 0.000 → 0.000 | 0.136 → 0.206 | 0.188 → 0.175 |
| 무작위 (시드 10개 평균) | 0.064 → 0.091 | 0.045 → 0.046 | −0.024 → 0.009 | 0.073 → 0.094 |
| v1 유사도, 정의 1 (여름만) | 0.294 → 0.330 | 0.217 → 0.191 | −0.063 → −0.009 | 0.025 → 0.033 |
| v1 유사도, 정의 2 (여름만) | 0.274 → 0.363 | 0.250 → 0.218 | −0.069 → −0.061 | 0.013 → 0.025 |

![w=0.9 그림 5. 성장 순위 test 결과(코호트 28개 평균). v2 성장 점수가 Spearman ρ와 P@10 모두에서 가장 높다. 비싼 선수 순은 성장과 음의 상관을 보인다. 출처: `bench/v2/results/final_mv.json`, `baselines_val_test_rerun.json`.](figures/growth_ko.png)

여름과 겨울 기준점을 나눠 보면 다음과 같다(test).

| 기준점 | v2 level AP | v2 growth ρ | 싼 선수 순 growth ρ | v2 growth P@10 | 싼 선수 순 growth P@10 | test 코호트 (level / growth) |
|---|---|---|---|---|---|---|
| 여름 | 0.765 | 0.217 | 0.152 | 0.250 | 0.117 | 11 / 12 |
| 겨울 | 0.812 | 0.354 | 0.247 | 0.319 | 0.219 | 14 / 16 |

- **수준은 시장의 몫이다.** val에서 고른 level 순위기는 시장가치다. S1은 설명용으로만 남겼고, v1은 0.330 / 0.363에 그쳤다.
- **v2의 기여는 저평가 순위다.** test growth ρ 0.296으로 싼 선수 순(0.206)보다 높고, P@10도 0.289로 0.175보다 높다.
- 비싼 선수 순은 성장과 음의 상관(−0.206)을 보인다. 이미 비싼 선수는 더 오를 여지가 작다.
- 겨울 기준점에서 성장 순위가 더 잘 맞는다(ρ 0.354 vs 0.217).

### 7.6 골든 세트 점검

`bench/golden_players.csv`는 뒤에 월드클래스가 된 선수 24명(양성), 대조군 5명, 판정 보류 2명이다. 사후 지식으로 고른 목록이라 **결정에는 한 번도 쓰지 않았고** 점검에만 썼다(`bench/results/golden_summary.md`).

| 점검 항목 | 결과 |
|---|---|
| level 정답 라벨 | 여름 기준점에서 양성 17/24, 선수별 기준점(겨울 우선)에서 19/24. 대조군 0/5 |
| 최종 level 순위(시장가치) | 양성 중앙값 상위 11.5%(11/24가 상위 10%), 대조군 16.4%(1/5) |
| S1 rolling(설명용) | 양성 9.2%(13/24), 대조군 22.4%(2/5) |
| 성장 순위(S2+S3) | 양성 48.5%, 유명 저평가 사례 39.2%(0/6이 상위 10%), 대조군 47.2% |

겨울 기준점은 양성 19명을 여름보다 6개월 먼저 잡고, 그중 16명은 더 싼 가격일 때 잡는다. 예를 들어 겨울과 여름 가치는 Kylian Mbappé €4.0M과 €35.0M, Jude Bellingham €27.0M과 €55.0M, Pedri €30.0M과 €70.0M, Matthijs de Ligt €5.0M과 €40.0M이다.

### 7.7 정직한 한계

- 성장 순위는 유명 저평가 사례 6명을 놓쳤다(중앙값 상위 39.2%, 상위 10% 안 0명).
- 정답은 3년 뒤 **시장가치**다. 실제 경기력이 아니다.
- level 정답의 상위 5% 임계값은 골든 세트를 본 뒤에 정했다.
- 반복은 3회만 돌았다. 반복 3의 판정은 static 보정 값으로 했다.
- 신뢰구간과 유의성 검정은 하지 않았다. 코호트 사이의 차이가 우연일 수 있다.

## 8. 성능 평가

### 8.1 실험 설계

| 항목 | 내용 |
|---|---|
| 환경 | Windows 11 (10.0.26300), Intel64 Family 6 Model 189, 논리 CPU 8개, Python 3.14.0, SQLite 3.50.4 |
| 표본 | 선수 20명(seed 42, 포지션군별 5명), 시즌 2025, 16~21세, 리그 900분 이상 |
| B1 | 원천 테이블에서 매번 다시 계산, `ix_` 인덱스 15개 모두 삭제 |
| B2 | 원천 테이블에서 매번 다시 계산, 인덱스 있음 |
| P | 파생 테이블 + 인덱스(제안 방식) |
| 질의 | Q1 시즌별 기록, Q2 동나이대 백분위, Q3 유사 선수 k-NN(k = 10) |
| 측정 횟수 | P와 Q1/B2는 워밍업 3 + 선수당 30회. 원천 경로 Q2/Q3는 1회가 수 초라 워밍업 1 + 선수당 5회(Q1/B1은 10회) |

원천 경로(`bench/raw_queries.py`)는 출전 구간과 지표 공식을 `WITH` 질의 하나로 매번 계산한다. 결과가 P와 같아야 측정이 유효하다. 지표 오차 1e-9 이하, 이웃과 라벨 동일을 기준으로 8개 항목(Q1·Q2는 B1, B2 각 20명, Q3는 B1·B2 × 정의 1·2)을 검증했고 모두 PASS였다. B1에서 정의 2의 Q3는 질의당 약 50초라 3명만 검증했다.

### 8.2 지연 시간

중앙값(p95), 단위 ms. 배수는 B1 대비 속도 향상이다.

| 질의 | B1 | B2 | P |
|---|---|---|---|
| Q1 시즌별 기록 | 1,529.88 (1,632.16) | 15.26 (22.72), 100.3x | 0.25 (0.40), 6,236.8x |
| Q2 동나이대 백분위 | 4,004.57 (4,458.73) | 3,056.09 (3,581.21), 1.3x | 247.34 (302.52), 16.2x |
| Q3 유사 선수 k-NN | 4,063.40 (4,408.22) | 3,135.54 (3,630.22), 1.3x | 15.27 (21.05), 266.2x |

![w=0.9 그림 6. 질의별 중앙값 지연 시간(로그 축). 출처: `bench/results/query_summary.csv`.](figures/latency_ko.png)

- B2 → P 단계의 향상은 Q1 62.2배, Q2 12.4배, Q3 205.4배다.
- 인덱스만 추가한 B2는 Q1에서 100.3배 빨라졌지만, Q2와 Q3에서는 1.3배에 그쳤다.
- P에서도 Q2는 247 ms가 걸린다. 지표마다 나이·포지션 코호트 전체를 세기 때문이다.

### 8.3 빨라진 이유: EXPLAIN과 cProfile

`EXPLAIN QUERY PLAN`(`bench/results/explain/`)에서 인덱스 SEARCH 수와 질의 중에 만드는 임시 AUTOMATIC INDEX 수를 셌다. 각 칸은 "SEARCH / AUTOMATIC INDEX"다.

| 질의 | B1 | B2 | P |
|---|---|---|---|
| Q1 | 6 / 16 | 11 / 11 | 3 / 0 |
| Q2 | 5 / 17 | 10 / 12 | 3 / 0 |
| Q3 | 12 / 25 | 17 / 20 | 8 / 1 |

- **B1**: 보조 인덱스가 없어 원천 테이블을 훑거나(`SCAN a`, `SCAN seasons`, `SCAN pairs`) 질의마다 임시 AUTOMATIC INDEX를 만든다.
- **B2**: `ix_appearance_player_date` 등으로 SEARCH가 되지만, 출전 구간과 코호트 통계는 여전히 매번 계산한다. 그래서 Q2, Q3는 1.3배밖에 빨라지지 않았다.
- **P**: 원천 테이블을 전혀 읽지 않는다. 미리 계산한 z-score를 기본키와 커버링 인덱스로 찾는다.

Q3의 실행 계획 일부를 비교하면 차이가 보인다.

```text
Q3_B1.txt (발췌)
  64   63  SCAN seasons
 112   42  SEARCH p USING AUTOMATIC PARTIAL COVERING INDEX (pos_group=?)
 154   39  SCAN pairs
 172   36  SCAN a

Q3_P.txt (발췌)
  30    7  SEARCH z USING PRIMARY KEY (snapshot_id=? AND player_id=? AND season=? AND metric_code=?)
  41    7  SEARCH pz USING COVERING INDEX ix_psz_cohort (snapshot_id=? AND pos_group=? AND age=? AND metric_code=?)
```

cProfile 결과도 같은 결론이다. 시간 대부분이 SQL 실행 호출에 쓰이고, Python 후처리는 작다.

| 측정 | 전체 시간 | SQL 실행 호출 | Python 쪽 주요 비용 |
|---|---|---|---|
| similarity 추천 1회 (P, FW 후보 84명) | 0.975 s | `execute` 6회, 0.941 s | `knn.py:knn` 0.019 s, `executemany` 0.006 s, `math.sqrt` 2,100회 |
| Q3 원천 경로 1회 (B1) | 3.077 s | `execute` 2회, 3.075 s | 거의 없음 |

병목은 Python이 아니라 SQL이 읽고 계산하는 행 수다. 파생 계층은 그 행 수를 줄이는 방법이다.

### 8.4 갱신 비용과 저장 공간

| 항목 | 값 | 출처 |
|---|---|---|
| `build_player_season`, 1시즌(2025) | 14.3 s (3회: 16.3, 14.3, 13.5 s) | `refresh.csv` |
| `build_player_season`, 전체 2012~2025 | 180.5 s | `refresh.csv` |
| `build_snapshot(current)` 단독 | 58.0 s (z 행 805,714) | `refresh.csv` |
| `build_snapshot(current)`, 전체 재계산 직후 | 21.8 s | `refresh.csv` |
| `build_snapshot(bt2018)`, 전체 재계산 직후 | 10.1 s (z 행 340,722) | `refresh.csv` |
| DB 크기, 인덱스 있음 | 882.5 MB | `env.json` |
| DB 크기, `ix_` 인덱스 없음 | 581.3 MB (인덱스 15개가 +301.2 MB, +52%) | `env.json` |
| 파생 테이블 6개 (인덱스 제외) | 116.5 MB (전체 DB의 13%) | `refresh.csv` (VACUUM 차이) |

이 비용을 받아들일 수 있다고 본 이유는 다음과 같다.

- 원천은 정적인 CC0 공개본이다. 바뀌어도 1년에 시즌 하나가 늘어나는 정도다.
- 1시즌 갱신은 전체 재계산 시간의 8%다. 스냅샷 재계산은 10~58초다.
- 갱신 1분 정도의 비용으로 모든 질의가 이득을 본다. 원천 경로 k-NN은 약 4초, 파생 경로는 15 ms다.
- 대신 원천이 바뀌면 해당 시즌 `build_player_season` → `build_snapshot`을 다시 돌려야 한다. 스냅샷 재계산은 관리자 메뉴 10에서 한 트랜잭션으로 실행된다.

## 9. 결론과 한계

### 9.1 결론

1. **스냅샷 키를 가진 파생 계층은 스카우팅 분석에 효과적인 DB 설계다.** 원천 재계산보다 16.2~6,236.8배 빠르고 결과는 같다. 비용은 116.5 MB와 시즌당 갱신 약 14초다. 모든 파생 행이 스냅샷 키를 가지므로 미래 정보 누수가 구조적으로 막힌다.
2. **인덱스만으로는 부족하다.** 인덱스만 붙인 B2는 Q1에서 100.3배 빨라졌지만 Q2·Q3에서는 1.3배에 그쳤다. 무거운 집계를 미리 해 두는 파생 계층이 필요했다.
3. **누수 없는 평가에는 스키마의 뒷받침이 필요하다.** 시즌 중반 기준점(`player_season_partial`), 결과 창이 닫힌 이웃만 쓰는 규칙, rolling origin 보정을 함께 써야 했다. 처음의 static 보정에서 누수를 찾아 고쳤다.
4. **수준(level)은 시장가치가 이기고, v2의 기여는 저평가 순위다.** test 성장 Spearman ρ 0.296으로 "싼 선수부터"(0.206)를 포함한 모든 기준선을 이겼다.
5. **GUI는 이 결과를 읽기 전용으로 보여 준다.** 선수 검색, 저평가 유망주(추천 이유와 사후 결과), 선수 비교 세 탭이 모두 서비스 계층 함수만 부른다.

### 9.2 한계와 개선점

| 한계 | 영향 | 개선 방향 |
|---|---|---|
| 이벤트 단위 기록(태클, 패스, xG, 선방)이 없다 | GK·DF 프로필은 출전 중 실점과 출전 시간에 기댄다 | xG 등 이벤트 데이터를 추가해 수비·골키퍼 지표를 만든다 |
| 결과 정답이 3년 뒤 시장가치다 | 시장의 평가를 맞히는 것이지 경기력을 맞히는 것이 아니다 | 출전 시간 등 경기 기반 결과를 함께 본다 |
| level 임계값(상위 5%)을 골든 세트를 본 뒤 정했다 | level 결과가 약간 낙관적일 수 있다 | 임계값을 검증 전에 고정하고 다시 잰다 |
| level에서 시장가치를 넘지 못했다 | 수준 순위는 시장가치를 그대로 쓴다 | 시장가치에 작은 S1 잔차 항을 더해 val에서 확인한다 |
| 성장 순위가 유명 저평가 사례를 놓쳤다 | 중앙값 상위 39.2%, 상위 10% 안 0/6 | 이벤트 지표가 생기면 S3 성과 벡터를 보강한다 |
| 반복 3회, 유의성 검정 없음 | 방식 사이 차이의 불확실성을 말할 수 없다 | 코호트 부트스트랩으로 신뢰구간을 붙인다 |
| 파생 데이터 중복 | 116.5 MB와 갱신 비용. 비정규화 열의 일관성은 빌드 코드가 지킨다 | 바뀐 시즌만 증분 갱신한다 |
| 일부 조회 서비스 함수는 호출자를 믿는다(교차 리뷰 지적) | 권한 검사는 `actor` 인자가 있는 함수에만 있다 | 모든 조회 함수에 권한 검사를 넣는다 |
| 하이브리드 공식 테스트가 얇다(교차 리뷰 지적) | 공식 오류를 늦게 발견할 수 있다 | 테스트를 보강한다 |
| 원천 데이터에 출전 기록이 빠진 시즌이 있다. Vinícius Júnior(player_id 371998)는 2020/21 시즌 출전 행이 0건이다. 그 시즌 Real Madrid의 ES1 출전 행은 419건으로, 2018·2019·2021·2022 시즌의 530~573건보다 적다 | 선수 비교의 나이별 표에서 그의 19세 줄이 비고, 리그 합계가 한 시즌 모자란다(리그 시즌 7) | 경기별 라인업 수를 원천과 대조하는 적재 검사를 추가한다 |

## 10. 실행 방법

### 10.1 설치와 DB 구축

```text
pip install -r requirements.txt      # pytest, matplotlib (테스트·벤치용)
python scripts/setup_db.py           # 다운로드, 적재, 파생 계산, 스냅샷 current·bt2018, v2 기준점 27개
python -m scouting create-admin admin --password admin1234
```

- `data/`는 git에 없다. 새로 받은 저장소에서는 `setup_db.py`를 먼저 실행한다.
- 옵션: `--db PATH`, `--raw data/raw`, `--force`(기존 DB를 지우고 다시 만든다), `--no-v2`(v2 기준점을 만들지 않는다).
- v2 기준점은 저평가 유망주 탭과 v2 백테스트가 쓴다(w/bt2013~2024, w2025, w2026, bt2026). `--no-v2`로 만든 DB는 나중에 `python scripts/build_v2_snapshots.py`로 채운다(이미 있는 것은 건너뛴다).

### 10.2 CLI와 GUI

```text
python -m scouting                    # CLI, 기본 DB data/scouting.sqlite
python -m scouting --db PATH          # 다른 DB 파일
python -m scouting.gui                # GUI (읽기 전용 커리어 탐색기)
python scripts/build_v2_snapshots.py  # v2 기준점 (setup_db.py 가 이미 만든다. 없는 것만 만든다)
python scripts/capture_gui.py         # 보고서용 GUI 스크린샷 (DB 복사본 사용)
python scripts/capture_gui.py --compare-only   # 선수 비교 탭만 다시 찍는다
```

### 10.3 테스트와 벤치마크 재현

```text
python -m pytest -q                   # tests/pipeline, app, gui, v2
python bench/run_all.py               # B1/B2/P 지연 시간, 갱신 비용, EXPLAIN, cProfile, 백테스트
python bench/run_all.py --quick       # 반복 5회, 스냅샷 bt2018만
python bench/v2/build_snapshots.py    # 백테스트 당시 쓴 과거 기준점 스크립트 (setup_db.py 가 이미 만든다)
python bench/v2/backtest.py run --config bench/v2/configs/final_mv.json --splits val,test
python bench/v2/backtest.py baselines --splits val,test
```

결과는 `bench/results/`(SUMMARY.md, CSV, explain, profile)와 `bench/v2/results/`(summary.md, JSON)에 남는다.

### 10.4 보고서 빌드

```text
pip install python-docx docx2pdf pymupdf matplotlib pywin32
python report/make_figures.py         # 그림 (영문 er/perf/gui, 한국어 er_ko/latency_ko/growth_ko)
python report/build.py                # 영문 논문형 보고서 report.pdf (6쪽)
python report/build_ko.py             # 이 한국어 보고서 report_ko.pdf (목차 갱신, 쪽수 출력)
```
