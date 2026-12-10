# Finding Undervalued Football Prospects: A Snapshot-Based Derived Layer and Leak-Free Evaluation in SQLite
Author: NAME (Student ID: 00000000)

## Abstract

Clubs spend large sums on youth prospects, yet prospect evaluation still rests on scouts' judgement and market value. We built a football scouting service on SQLite and Python around a derived layer (per-season facts, per-snapshot cohort z-scores and labels) keyed by a snapshot date, so that every query sees only data visible at that date. On a 1.88M-appearance Transfermarkt database it answers three scouting queries 16x to 6,237x faster than raw recomputation, with identical results, for 116.5 MB of derived tables and a 14.3-second refresh per season. The same design makes prospect evaluation leak-free: winter snapshots from partial seasons, a date-based train/validation/test split, neighbours with closed outcome windows and rolling-origin fitting. For 3-year level, market value wins (test AP 0.791); for 3-year value growth, our ranker v2 beats every baseline on test (Spearman ρ 0.296 vs 0.206 for "cheapest first", P@10 0.289 vs 0.175) and drives a GUI tab of undervalued prospects.

## 1. Introduction

**Why it matters.** Transfer fees run into the hundreds of millions of euros, and a prospect bought at 18 may become a star or a loss; the decision is made with sparse, noisy information.

**The general problem.** Given a pool of young players and the history of past players at the same age, rank today's prospects by how high they will rise and how much their value will grow. A database-backed service must answer interactively and evaluate itself without leaking future information into the past.

**Previous approaches.** Traditional scouting relies on live observation and personal networks; *Moneyball*-style analytics and clubs such as Brentford and Brighton added statistical models, and Opta and Wyscout sell proprietary event-level data (passes, tackles, xG). The de-facto public baseline is the **market-value ranking** (sort prospects by Transfermarkt valuation): cheap and strong, because it already aggregates crowd knowledge, so any new method must be compared against it.

**Proposed scheme.** We store the raw Transfermarkt data in a normalized core layer, derive per-(player, season) facts and metrics, and standardise them into age-by-position cohort z-scores per *snapshot*. Recommender v1 runs in SQL: a weighted k-NN over z-scores scores each candidate by the share of "world-class" neighbours of the same age. Because that label rests on arbitrary thresholds, v2 ranks each snapshot's under-21 cohort by two fixed-rule 3-year outcomes, *level* and *growth*.

**Evaluation summary.** On the 20-player query sample, the derived layer gives median latencies of 0.25 ms (season history), 247.34 ms (cohort percentile) and 15.27 ms (k-NN), versus 1,529.88, 4,004.57 and 4,063.40 ms on raw tables without indexes: speedups of 6,236.8x, 16.2x and 266.2x, with identical results (all verification checks PASS). On the 2020-2023 test bases the validation-selected level ranker is market value (AP 0.791; v1 similarity 0.33-0.36), and v2's growth ranking reaches ρ 0.296 and P@10 0.289 against 0.206 and 0.175 for cheapest-first.

**Contributions.**

- **Analysis.** An on-pitch interval model reproduces recorded minutes within ±5 minutes for 99.989% of appearances, and we state which metrics cannot be built (no tackles, passes or xG).
- **Design and implementation.** A three-layer SQLite design (raw, derived, service) with snapshot-keyed derived tables, the k-NN and set-comparison queries in SQL, a role-based CLI and a read-only Tkinter explorer with an undervalued-prospects tab.
- **Leak-free evaluation design.** Snapshots and `*_asof` views, partial seasons for mid-season bases, a closed-outcome-window rule for neighbours and rolling-origin fitting; our review found and fixed a leak in the first, static fit.
- **Evaluation.** Raw (B1, B2) versus derived (P) paths with EXPLAIN and cProfile evidence, refresh and storage cost, and a validation → test comparison of v2 with market value, cheapest-first, random and v1.

**Outline.** Section 2 gives background, §3 the design and implementation, §4 the evaluation, §5 conclusions and limitations.

## 2. Background and Motivation

**Scouting** is the process of identifying players whose future level exceeds their current reputation. We use the public Transfermarkt dataset (CC0, snapshot of 2026-07-06): 50,149 players, 87,744 games, 1,880,148 appearances, 1,255,088 game events and 656,301 market-value records after loading (`bench/results/env.json`). The 14 first-division leagues with consistent coverage span seasons 2012-2025; leagues added from 2024 have no appearance records and are excluded.

**What exists.** Per appearance: minutes, goals, assists, cards; per game: lineups (about 99% of 2013-2025 appearances, 0% in 2012), goal, card and substitution events with minutes; dated market values. Team goal events match the game score in 99.74% of cases.

**What does not exist.** There are no tackles, interceptions, passes, shots, saves or xG. Defenders and goalkeepers can only be described by playing time, results while on the pitch (goals against per 90, clean-sheet rate, goal difference) and league level. The motivation is therefore a *database* one: even with coarse data, a recommender needs expensive per-season aggregation over 1.9M rows and a time-consistent cohort definition, which a derived layer with snapshots provides.

## 3. Design and Implementation

### 3.1 Architecture

**Goal and direction.** The goal is to answer scouting questions interactively and to evaluate them without look-ahead. The design direction follows from it: aggregate once per season and per snapshot in SQL, key every derived row by snapshot, and keep all SQL behind one service layer. The database has three layers. The **core layer** (9 tables, e.g. `player`, `game`, `appearance`, `game_event`, `player_valuation`) holds normalized raw data with CHECK, FK and STRICT-type constraints. The **derived layer** holds `player_season` (one row per player and season: age, minutes, on-pitch goals for/against, clean sheets, league strength), `player_season_metric` (11 metrics) and, per *snapshot*, `cohort_baseline`, `player_season_z`, `world_class_label` and (winter snapshots only) `player_season_partial`. The **service layer** holds users, watchlists, notes and recommendation runs with their evidence. On top, a Python **service package** (`scouting/services`) exposes every feature as a function, and two front ends call it: the Korean-language **CLI** (`python -m scouting`) for the scouting workflow, and the read-only Tkinter + matplotlib **GUI** (`python -m scouting.gui`), which contains no SQL. A snapshot (`snapshot.as_of_date`) is a cut-off date: views such as `v_player_season_asof` expose only seasons ending before it, and all z-scores and labels carry `snapshot_id` in their primary key, so leakage is prevented by the schema rather than by developer discipline. Refresh is explicit: `build_player_season` recomputes seasons, `build_snapshot` rebuilds one snapshot in a single transaction. Reproduce with `scripts/setup_db.py` (load, derive, two snapshots), `python -m scouting create-admin`, `python -m scouting` and `python bench/run_all.py`.

![w=0.58 Figure 1. ER diagram (PK/FK marked; NOT NULL/CHECK in `db/schema.sql`). 1:N: club-player, player-appearance; N:M: user-player via `watchlist`.](figures/er.png)

**A view as the fix for look-ahead.** A backtest at 2018-07-01 must not see seasons that end after that date, but `player_season` holds all seasons. One view in `db/views.sql` replaces per-query filters; recommendation and percentile code read only `*_asof` views or snapshot-keyed tables:

```sql
CREATE VIEW v_player_season_asof AS
SELECT s.snapshot_id, ps.*
FROM snapshot s
JOIN player_season ps ON date((ps.season + 1) || '-06-30') < s.as_of_date;
```

The cross-review (`docs/reviews/review_pipeline_app.md`) measured 0 z rows after season 2017 and 0 labels with `achieved_on` on or after `as_of` for `bt2018`.

### 3.2 Key tables and the on-pitch interval model

| Table | Key | Rows (env.json) | Role |
|---|---|---|---|
| `player_season` | (player_id, season) | 90,238 | season facts (derived) |
| `player_season_metric` | (player_id, season, metric_code) | 817,106 | 11 metrics, long format |
| `player_season_z` | (snapshot_id, player_id, season, metric_code) | 1,997,025 | cohort z, 4 snapshots |
| `cohort_baseline` | (snapshot_id, pos_group, age, metric_code) | 3,520 | mean, std, n |
| `world_class_label` | (snapshot_id, def_id, player_id) | 396,504 | label per definition |

The largest table, `player_season_z`, is declared as follows (`db/schema.sql`; comment translated). `STRICT` makes SQLite reject wrongly typed values instead of coercing them, and the composite foreign key with `ON DELETE CASCADE` means z-scores can never point to a missing season fact: rebuilding a season removes its z rows too.

```sql
CREATE TABLE player_season_z (
    snapshot_id  INTEGER NOT NULL REFERENCES snapshot(snapshot_id) ON DELETE CASCADE,
    player_id    INTEGER NOT NULL,
    season       INTEGER NOT NULL,
    pos_group    TEXT    NOT NULL CHECK (pos_group IN ('GK','DF','MF','FW')),
    age          INTEGER NOT NULL,
    metric_code  TEXT    NOT NULL REFERENCES metric(metric_code),
    z            REAL    NOT NULL,   -- sign flipped when lower is better
    PRIMARY KEY (snapshot_id, player_id, season, metric_code),
    FOREIGN KEY (player_id, season) REFERENCES player_season(player_id, season) ON DELETE CASCADE
) WITHOUT ROWID, STRICT;
```

Defender and goalkeeper quality is mostly about goals conceded *while the player was on the pitch*, which the data does not record. We reconstruct a playing interval `(in, out]` per appearance: `in` = 0 for starters or the minute of the substitution-in event; `out` = the earlier of substitution-out and sending-off minute, else infinity. A goal at minute `m` counts for the player's team if `in < m <= out`. Starters come from the lineup table (season 2012: players with no substitution-in event). For 2018 league appearances the model reproduces `minutes_played` within ±5 minutes in **99.989%** (109,855 of 109,867) of cases (CONTRACT §1). The core of the SQL, copied from `pipeline/derive.py`:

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

### 3.3 Metrics per position group

`metric_weight` (in `db/reference_data.sql`) gives each position group its own weighted metric set. GK: minutes share, on-pitch goals against per 90, clean-sheet rate, league level, UEFA minutes. DF adds on-pitch goal difference and cards; MF goal contributions and assists; FW goals per 90. All metrics are z-scored within the same snapshot, position group and age (cohort size n >= 20, std > 0), sign-flipped when lower is better, and clipped to [-4, 4].

### 3.4 Similarity k-NN in SQL

For a candidate (player, season L), the pool is all past player-seasons of the same position group and age; distance is the weighted RMS z-difference over shared metrics, neighbours are chosen with `ROW_NUMBER()`, and candidates sharing under 60% of metric weight are skipped. `scouting/services/knn.py` (excerpt; comment translated, line breaks condensed; named binds only):

```sql
pairs AS (  -- candidate x pool (same snapshot, pos group, age; season <= pool_max; not self)
    SELECT cv.player_id AS cand_id, pz.player_id AS nb_id, pz.season AS nb_season,
           SUM(cv.weight * (cv.z - pz.z) * (cv.z - pz.z)) AS wss, SUM(cv.weight) AS sw
    FROM cv JOIN player_season_z pz
      ON pz.snapshot_id = :snap AND pz.pos_group = :pos
     AND pz.age = cv.age AND pz.metric_code = cv.metric_code
    WHERE pz.season <= :pool_max AND pz.player_id <> cv.player_id
    GROUP BY cv.player_id, pz.player_id, pz.season ),
ranked AS (
    SELECT p.cand_id, p.nb_id, p.nb_season, p.wss / p.sw AS d2,
           ROW_NUMBER() OVER (PARTITION BY p.cand_id
                              ORDER BY p.wss / p.sw, p.nb_id, p.nb_season) AS rn
    FROM pairs p JOIN ctot t ON t.player_id = p.cand_id
    WHERE p.sw * 10 >= t.tw * 6 )
```

The score is the inverse-distance-weighted share of world-class neighbours, `sum(is_wc/(d+0.1)) / sum(1/(d+0.1))`; `ix_psz_cohort` (snapshot_id, pos_group, age, metric_code, ...) is a covering index for the `pz` lookup.

### 3.5 Recommender v2 and the validator

v2 (`scouting/services/prospects.py`, CONTRACT §4.5) ranks a *base*: one snapshot's under-21 cohort per position group, at 1 July (last completed season, ≥ 900 league minutes) or 1 January (season so far, ≥ 450). Signals (playing time, stage, output, value and its 12-month change, age) come only from `*_asof` views and from valuations and transfers dated before `as_of`, as cohort percentiles. **S1** is a Spearman-weighted sum of six signal-block percentiles; **S2** averages the 3-year outcome of the 25 past bases (same age, position, kind) nearest on a trajectory vector; **S3** is an undervaluation gap, the relative log value of the 25 past players nearest on performance (market signals excluded) minus the player's own. Growth = rank average of S2 and S3.

**Validator and protocol.** `bench/v2/validator.py`, fixed before tuning, scores each cohort on *level* (is the peak value in [`as_of`, `as_of`+3y) in the top 5%? AP, P@10) and *growth* (ln(peak / value at `as_of`); Spearman ρ, P@10 for the top 10%). Bases are split by `as_of`: train 2015-17, validation 2018-19, test 2020-23. Each iteration changes one thing and is kept only if a primary val metric gains ≥ 0.01 and the other loses ≤ 0.01; after 3 iterations (S2+S3 kept, val ρ 0.177 → 0.239; two reverted) the loop stopped and test ran once (`bench/v2/ITERATIONS.md`).

**Two leak rules.** (1) A past base is an S2 neighbour only if its outcome window has closed (`as_of`′ + 3 years ≤ `as_of`); `cohort_outcomes(..., visible_before=as_of)` raises an error otherwise. (2) S1 is fitted per base with a rolling origin, on training bases whose windows close before it. The first, static fit used outcomes up to 2020-07-01 everywhere; fixing it moved S1 level AP from 0.542 to 0.565 (val) and from 0.606 to 0.630 (test). Market value still wins on val (0.592 vs 0.565), so it is the final level output and S1 only explains. Rule (1) in `neighbour_pool`:

```python
        if need_outcome:
            if plus_years(sn["as_of"], OUTCOME_YEARS) > as_of:
                continue
```

**Winter snapshots.** `v_player_season_asof` admits a season only after it ends, and a running season's `player_season` row already counts later games, so a 1 January base would see last season only or a leaky full season. `player_season_partial` (key snapshot_id, player_id, season; deleted with its snapshot) counts only games before `as_of`, and one view merges both (`db/views.sql`, column lists condensed):

```sql
CREATE VIEW v_player_season_asof_all AS
SELECT snapshot_id, player_id, season, age, pos_group, ..., comp_strength_eur, 0 AS is_partial
FROM v_player_season_asof
UNION ALL
SELECT snapshot_id, player_id, season, age, pos_group, ..., comp_strength_eur, 1 AS is_partial
FROM player_season_partial;
```

Reproduce: `python bench/v2/build_snapshots.py` (bases 2013-2024), `python scripts/build_v2_snapshots.py` (bt2026, w2025, w2026), then `python bench/v2/backtest.py run --config bench/v2/configs/final_mv.json --splits val,test` and `python bench/v2/backtest.py baselines --splits val,test`.

### 3.6 DB connection, transactions and ALL/SOME

All code connects only through `scouting/db.py` (autocommit connection, foreign keys on, every write wrapped in `transaction`, which nests as SAVEPOINT; excerpt of `connect` and `transaction`, docstrings and the SAVEPOINT branch elided):

```python
conn = sqlite3.connect(db_path(path), isolation_level=None)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA foreign_keys = ON")
conn.execute("PRAGMA busy_timeout = 5000")
...
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
```

A recommendation run with its items and evidence is written inside one `with transaction(conn):` (`recommend.py`), and `build_snapshot` rebuilds in one transaction, so a failure leaves nothing half-written. User values are always `?` or `:name` binds.

**Set comparison (ALL/SOME).** The "breakout prospects" feature lists candidates whose metric exceeds *every* (or *some*) world-class player of the same age. SQLite has no `ALL`/`SOME`, so `x > ALL(S)` is rewritten as `NOT EXISTS (... s >= x)` and `x > SOME(S)` as `EXISTS (... s < x)`; tests compare them with `x > MAX(S)` and `x > MIN(S)`. From the comment block in `scouting/services/recommend.py` (translated from Korean, whitespace condensed):

```python
#   mode="all":  cv.value >  ALL (SELECT s.value FROM s WHERE s.age = cv.age)
#                NOT EXISTS (SELECT 1 FROM s WHERE s.age = cv.age AND s.value >= cv.value)
#   mode="some": cv.value >  SOME (SELECT s.value FROM s WHERE s.age = cv.age)
#                EXISTS     (SELECT 1 FROM s WHERE s.age = cv.age AND s.value <  cv.value)
```

If `S` is empty, `x > ALL(S)` is vacuously true for every candidate, which would flag everyone. The query therefore adds `WHERE EXISTS (SELECT 1 FROM s WHERE s.age = cv.age)`, so ages with no world-class reference return nothing, and the CLI explains why. (`x > SOME(S)` is false on an empty set, so only ALL needs the guard.)

### 3.7 CLI and GUI functions and execution results

`python -m scouting` (`scouting/cli/main.py`) has a scout menu (search, profile, similar players, recommendation, history, watchlist, notes, breakout) and an admin menu (data status, snapshot rebuild, definitions, backtest, roles). Menu 3 runs the k-NN above (`report/console/menu3_similar.txt`, snapshot `current`, definition 1):

```
순위 |      ID | 이름                  | 시즌 | 나이 | 구단              | 거리  | 월클
   1 |  467720 | Youssoufa Moukoko     | 2022 |   17 | Borussia Dortmund | 1.078 | -
```

Menu 8 with `minutes_share`, FW, snapshot `current` returned no row for ALL (no candidate exceeds every world-class value of his age; e.g. 89 comparison values at age 20), and 84 for SOME. 
```
순위 |      ID | 이름            | 나이 |    값 | 비교 월클 수 | 월클 최댓값 | 월클 최솟값
   1 |  671735 | Jorg Schreuders |   20 | 0.925 |           89 |       0.934 |       0.003
```

**User action to SQL.** Both front ends only call service functions:

| UI | User action | Service function | SQL (key clause) | Tables |
|---|---|---|---|---|
| GUI | search by name, nationality, club | `players.search_players_ext` | `name LIKE ? ESCAPE '\'`; `club_id IN (SELECT value FROM json_each(?))` | player, club, appearance, transfer |
| GUI | open career, transfers | `career_seasons`, `transfer_history` | `GROUP BY g.season, a.club_id, a.competition_id`; `WHERE t.player_id = ? ORDER BY t.transfer_date` | appearance, game, game_lineup, transfer |
| GUI | tenure column | `players.club_tenures` | `player_id IN (SELECT value FROM json_each(?))`, `MIN(date), MAX(date)` | transfer, appearance, player |
| GUI | undervalued prospects tab | `prospects.undervalued_prospects` | `FROM v_player_season_asof_all WHERE is_partial = :partial`; `v.date < :as_of`; S2 pool: `plus_years(as_of′, 3) <= as_of` | player_season, player_season_partial, player_valuation, transfer, player, club |
| CLI | profile percentiles | `players.cohort_percentiles` | `COUNT(*)`, `SUM(cm.value < ?)` over `v_player_season_asof` cohort | player_season_metric, metric_weight |
| CLI | similar players | `players.similar_players` (`KNN_SQL`) | `ROW_NUMBER() OVER (PARTITION BY p.cand_id ORDER BY ...)` | player_season_z, metric_weight, world_class_label |
| CLI | run recommendation | `recommend.run_recommendation` | `with transaction(conn):` run + items + evidence | recommendation_run, _item, _evidence |
| CLI | breakout prospects | `recommend.breakout_prospects` | `NOT EXISTS (... s.value >= cv.value)` / `EXISTS (... s.value < cv.value)` | player_season_metric, world_class_label |
| CLI | edit a note | `notes.update_note` | `UPDATE scouting_note SET ... WHERE note_id = ? AND user_id = ?` | scouting_note |

![w=1.0 Figure 2. Tkinter explorer (`python -m scouting.gui`) on the real database. Left: search; middle: career view; right: undervalued-prospects tab (FW cohort, 2026-07-01 base, top 20 of 162, with reasons).](figures/gui.png)

The GUI is read-only, needs no login, holds no SQL, and only formats the functions above plus `data_cutoff`; a third tab compares 2-4 players by reusing them. `career_seasons` for player 91845 takes a median of 9 ms on the real database. Long jobs run on a worker thread (`scouting/gui/common.py:BackgroundJobs`) with its **own SQLite connection** from `scouting.db.connect`, since a sqlite3 connection must not cross threads; results return via a queue. The undervalued tab scores a cohort there (4.3 s in Figure 2); its hindsight columns (actual 3-year peak and multiple) appear only for past bases with a closed window and are read after ranking, so they never feed the score.

### 3.8 Disadvantages, stability and robustness

*Overhead.* The derived layer duplicates information: its six tables take 116.5 MB (VACUUM difference) and the 15 `ix_` indexes add 301.2 MB (581.3 to 882.5 MB, +52%). `player_season_z` deliberately denormalizes `age` and `pos_group` for the k-NN index, so the build code must write both in one transaction. Refresh costs 14.3 s per season (full 2012-2025 rebuild: 180.5 s, so 8%) and 10.1 to 58.0 s per snapshot (`bench/results/refresh.csv`). *Why this is acceptable.* The source is a static CC0 release (at most a new season per year), so a refresh of about a minute is amortised over every query: a raw-path k-NN costs about 4 s, a derived-path one 15 ms. 117 MB is 13% of the 882.5 MB database. *Robustness.* Constraints (STRICT types, CHECK, FK, UNIQUE) reject bad rows; SQLite has no `GRANT` or user accounts (unlike MySQL), so the service layer enforces scout/admin roles: admin functions call `require_admin(conn, actor)`, and every note and watchlist `UPDATE`/`DELETE` carries `AND user_id = ?`; the CLI catches `IntegrityError` and malformed input without exiting. Known weaknesses (`docs/reviews/review_pipeline_app.md`): some read-only service calls trust the caller; hybrid-formula tests are thin.

## 4. Evaluation

**Setup.** Windows 11 (10.0.26300), Intel64 Family 6 Model 189, 8 logical CPUs, Python 3.14.0, SQLite 3.50.4 (`env.json`). Sample: 20 players (seed 42, 5 per position group), season 2025, aged 16-21, at least 900 league minutes. Configurations: **B1** = recompute from raw tables with all `ix_` indexes dropped; **B2** = raw path with indexes; **P** = derived tables plus indexes. Queries: Q1 season history, Q2 cohort percentile, Q3 k-NN (k=10). The raw path (`bench/raw_queries.py`) evaluates the §3.2 formulas in one `WITH` query and matches P (metric error <= 1e-9, same neighbours and labels): all eight verification checks PASS. *Deviation from plan:* raw-path Q2/Q3 used 1 warm-up + 5 runs per player (Q1/B1: 1 + 10) instead of 3 + 30, as one run takes seconds; P and Q1/B2 used 3 + 30; Q3/B1 with definition 2 was verified on 3 players only (about 50 s per query).

**Latency.** Median (p95) in ms, with speedup over B1:

| Query | B1 | B2 | P |
|---|---|---|---|
| Q1 season history | 1,529.88 (1,632.16) | 15.26 (22.72), 100.3x | 0.25 (0.40), 6,236.8x |
| Q2 cohort percentile | 4,004.57 (4,458.73) | 3,056.09 (3,581.21), 1.3x | 247.34 (302.52), 16.2x |
| Q3 k-NN | 4,063.40 (4,408.22) | 3,135.54 (3,630.22), 1.3x | 15.27 (21.05), 266.2x |

![w=0.68 Figure 3. (a) Median query latency, log scale (`query_summary.csv`). (b) Growth ranking on the 28 test cohorts: Spearman ρ and P@10 (`bench/v2/results/final_mv.json`, `baselines_val_test_rerun.json`).](figures/perf.png)

**Why P is faster (EXPLAIN, cProfile).** In B1, `EXPLAIN QUERY PLAN` shows full scans (`SCAN a`, `SCAN seasons`, `SCAN pairs`) and temporary `AUTOMATIC INDEX` builds, 16, 17 and 25 for Q1, Q2 and Q3. Indexes in B2 turn these into `SEARCH ... USING INDEX ix_appearance_player_date`, but the interval and cohort aggregation is still recomputed per query (automatic indexes: 11, 12, 20), which is why Q2 and Q3 gain only 1.3x. In P, no raw table is touched: Q3's plan uses `SEARCH z USING PRIMARY KEY (snapshot_id=? AND player_id=? AND season=? AND metric_code=?)` and `SEARCH pz USING COVERING INDEX ix_psz_cohort (snapshot_id=? AND pos_group=? ...)` (one automatic index). cProfile of one `similarity` recommendation (84 FW candidates, 0.975 s total) attributes 0.941 s to 6 calls of `sqlite3.Connection.execute`; Python code is small (`knn.py:knn` 0.019 s, `executemany` 0.006 s, `math.sqrt` 2,100 calls). A raw-path Q3 (B1) spends 3.075 s of 3.077 s in 2 `execute` calls: the bottleneck is the number of rows SQL touches, which the derived layer reduces. Q2 keeps 247 ms because it counts over a whole age-position cohort per metric.

**Refresh cost.** `build_player_season`: 14.3 s for 2025 (runs 16.3, 14.3, 13.5 s), 180.5 s for 2012-2025. `build_snapshot(current)`: 58.0 s alone (21.8 s after a full rebuild); `bt2018`: 10.1 s.

**Prospect ranking versus baselines (R-20).** Validator metrics (§3.5), mean over cohorts (snapshot x position group), validation → test; 25 level and 28 growth test cohorts (`bench/v2/results/summary.md`). v1 (world-class def 1: peak value ≥ €50M; def 2: big-5 regular plus CL minutes) has summer bases only:

| Method | Level AP | Level P@10 | Growth ρ | Growth P@10 |
|---|---|---|---|---|
| **v2 final** (level: market value; growth: S2+S3) | 0.592 → **0.791** | 0.408 → **0.448** | 0.239 → **0.296** | 0.250 → **0.289** |
| S1 rolling (explanatory) | 0.565 → 0.630 | 0.417 → 0.372 | - | - |
| market value desc | 0.592 → 0.791 | 0.408 → 0.448 | -0.136 → -0.206 | 0.019 → 0.011 |
| market value asc ("cheapest first") | 0.027 → 0.029 | 0.000 → 0.000 | 0.136 → 0.206 | 0.188 → 0.175 |
| random (10 seeds) | 0.064 → 0.091 | 0.045 → 0.046 | -0.024 → 0.009 | 0.073 → 0.094 |
| v1 similarity, def 1 | 0.294 → 0.330 | 0.217 → 0.191 | -0.063 → -0.009 | 0.025 → 0.033 |
| v1 similarity, def 2 | 0.274 → 0.363 | 0.250 → 0.218 | -0.069 → -0.061 | 0.013 → 0.025 |

**The level result is the market's:** the val-selected level ranker is market value, S1 only explains it, and v1 reaches 0.330/0.363. **v2's contribution is the undervalued ranking:** test growth ρ 0.296 vs 0.206 for cheapest-first and P@10 0.289 vs 0.175, while expensive-first correlates negatively with growth (-0.206). Summer vs winter bases: test growth ρ 0.217 vs 0.354 (cheapest-first 0.152, 0.247), level AP 0.765 vs 0.812.

**Golden set (sanity check only).** `bench/golden_players.csv` (24 later world-class players, 5 controls, 2 pending) was picked with hindsight and never used for decisions (`bench/results/golden_summary.md`). The level label marks 17/24 positives at summer and 19/24 at winter-first bases vs 0/5 controls (threshold chosen after seeing the set). Winter bases catch 19 positives 6 months earlier, 16 cheaper (Pedri €30M vs €70M, Bellingham €27M vs €55M). Growth misses the six famous undervalued cases (v2 `summary.md`: median top 39.2%, 0/6 in the top 10%).

## 5. Conclusion

**Findings.** (1) A snapshot-keyed derived layer is an effective database design for scouting analytics: 16.2x to 6,236.8x faster than raw recomputation with identical results, at 117 MB and about 14 s per season refresh, and it makes look-ahead leakage structurally impossible. (2) Indexes alone are not enough (B2: 100.3x for Q1, 1.3x for Q2 and Q3). (3) Leak-free evaluation needs schema support (partial seasons) plus closed-window and rolling-origin rules. (4) For level, market value wins; v2's contribution is the undervalued ranking (test ρ 0.296 vs 0.206).

**Limitations.** No event-level statistics, so GK and defender profiles rest on on-pitch goals and playing time; outcomes are later market values; the top-5% level threshold was chosen after seeing the golden set; v2 misses its famous undervalued cases (median top 39%); only 3 loop iterations ran; no significance tests.

**What could be done better.** Add event data (e.g. xG); add a small S1 residual to market value for level; update snapshots incrementally; add confidence intervals; tighten service-layer permission checks.
