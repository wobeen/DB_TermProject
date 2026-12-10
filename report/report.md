# Finding Undervalued Football Prospects: A Snapshot-Based Derived Layer and Leak-Free Evaluation in SQLite
Author: NAME (Student ID: 00000000)

## Abstract

Clubs spend large sums on young players, yet prospect evaluation still rests on scouts' judgement and on market value. We built a scouting service on SQLite and Python whose core is a derived layer: per-season facts and cohort statistics, stored once per snapshot date, so that every query sees only the data available at that date. On a 1.88M-appearance Transfermarkt database, this layer answers three scouting queries 16x to 6,237x faster than recomputing them from raw tables, with identical results. The same snapshot design lets us evaluate prospect rankings without leaking future information. For a prospect's 3-year level, market value remains the best ranking; for 3-year value growth, our ranker v2 beats every baseline (Spearman ρ 0.296 vs 0.206 for "cheapest first"). A read-only GUI lists the most undervalued prospects together with the reasons.

%glance 1.88M|appearances in the database;16x–6,237x|faster scouting queries;ρ 0.296|growth ranking (baseline 0.206);99.989%|minutes reproduced on the pitch

## 1. Introduction

**Why it matters.** Transfer fees run into the hundreds of millions of euros. A prospect bought at 18 may become a star or a loss, and the decision rests on sparse, noisy information.

**The problem.** Given today's young players and the history of past players at the same age, rank the prospects by how high they will rise and how much their value will grow. A database-backed service must answer this interactively. It must also evaluate itself without using information from the future.

**Previous approaches.** Clubs rely on live scouting, and analytics-driven clubs such as Brentford and Brighton add statistical models built on proprietary event data from Opta or Wyscout. The public baseline is simply to rank prospects by Transfermarkt **market value**. It is cheap and strong because it already aggregates crowd knowledge, so every new method must be compared with it.

**Our scheme.** We load the public Transfermarkt data into a normalized SQLite database. A derived layer stores per-season facts and age-by-position cohort statistics, once per *snapshot* date. Two recommenders run on it. v1 finds each prospect's most similar past players with a k-NN query in SQL. v2 ranks each snapshot's under-21 cohort by two fixed 3-year outcomes: *level* (peak value) and *growth* (value increase).

**Evaluation summary.** The derived layer answers three scouting queries 16x to 6,237x faster than raw recomputation, with identical results; indexes alone speed up two of them by only 1.3x. For level, market value stays the best ranking. For growth, v2 beats every baseline on the 2020-2023 test data (ρ 0.296 vs 0.206 for "cheapest first").

**Contributions.**

- **Analysis.** We show which metrics the data can and cannot support. An on-pitch interval model reproduces recorded minutes within ±5 minutes for 99.989% of appearances.
- **Design and implementation.** A three-layer SQLite design with snapshot-keyed derived tables, recommenders and set-comparison queries in SQL, a role-based CLI, and a read-only GUI with an undervalued-prospects tab.
- **Leak-free evaluation design.** Snapshot views, a partial-season table for mid-season dates, and rules that never use outcomes from after the evaluation date.
- **Evaluation.** Raw versus derived query paths, explained with EXPLAIN and cProfile, and a validation → test comparison of v2 with market value, random and v1.

**Outline.** §2 gives the background, §3 the design and implementation, §4 the evaluation and §5 the conclusion.

## 2. Background and Motivation

> Scouting means finding players whose future level exceeds their current reputation. Our data is rich in playing time and market value but has no event statistics, so the core work is large, time-consistent aggregation: a database problem.

**Data.** We use the public Transfermarkt dataset (CC0, snapshot of 2026-07-06): 50,149 players, 87,744 games, 1,880,148 appearances and 656,301 market-value records. We keep the 14 first-division leagues with consistent coverage, seasons 2012-2025.

**What exists and what does not.** Each appearance has minutes, goals, assists and cards. Games have lineups and timed goal, card and substitution events, and players have dated market values. There are no tackles, passes, shots or xG. Defenders and goalkeepers can therefore only be described by playing time, results while on the pitch, and league level.

**Why a database.** Even these coarse metrics need per-season aggregation over 1.9M appearance rows and a cohort definition that is consistent in time. A derived layer with snapshots provides both.

## 3. Design and Implementation

### 3.1 Architecture

> The goal is to answer scouting questions quickly and to evaluate them without look-ahead. We therefore aggregate once per season and per snapshot in SQL, key every derived row by snapshot, and keep all SQL behind one service layer.

- **Core layer** (9 tables, e.g. `player`, `game`, `appearance`, `player_valuation`): normalized raw data with CHECK, FK and STRICT constraints.
- **Derived layer**: per-season facts (`player_season`), 11 metrics per season, and per snapshot the cohort statistics, z-scores, labels and partial seasons.
- **Service layer**: users, watchlists, notes and stored recommendation runs.

A Python service package exposes every feature as a function. Two front ends call it: a Korean-language CLI and a read-only Tkinter GUI that contains no SQL. Reproduce with `python scripts/setup_db.py`, `python -m scouting create-admin`, `python -m scouting` and `python bench/run_all.py`.

![w=0.78 Figure 1. ER diagram (PK/FK marked). 1:N: club-player, player-appearance; N:M: user-player via `watchlist`.](figures/er.png)

**A view prevents look-ahead.** A snapshot is a cut-off date. Code reads seasons only through views such as this one, so a 2018 snapshot cannot see 2019 data (`db/views.sql`):

```sql
CREATE VIEW v_player_season_asof AS
SELECT s.snapshot_id, ps.*
FROM snapshot s
JOIN player_season ps ON date((ps.season + 1) || '-06-30') < s.as_of_date;
```

### 3.2 Derived tables and metrics

> The derived tables store expensive aggregates once, and constraints keep them consistent with the raw data.

The largest table holds one z-score per snapshot, player, season and metric (`db/schema.sql`, comment translated):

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

`STRICT` rejects wrongly typed values. The composite foreign key with `ON DELETE CASCADE` means a z-score can never point to a missing season.

**On-pitch goals.** Defenders are judged by goals conceded while they were on the pitch, which the data does not record. We rebuild each player's on-pitch interval from lineups, substitutions and sending-offs, and count a goal if it falls inside it. This reproduces recorded minutes within ±5 minutes for 99.989% of 2018 league appearances.

**Metrics.** Each position group has its own weighted metric set: goalkeepers use goals against and clean sheets, forwards goals per 90. Every metric becomes a z-score within its snapshot, position group and age.

### 3.3 Recommenders and the validator

> v1 asks "whom does this prospect resemble?". v2 asks "who will rise, and who is cheap for what he does?". Both use only data visible at the snapshot date.

**v1: similarity k-NN.** For each prospect, one SQL query compares z-scores with all past players of the same age and position group. A `ROW_NUMBER()` window picks the nearest neighbours, and the score is the share of "world-class" neighbours.

**v2: level and growth.** v2 ranks a snapshot's under-21 cohort per position group, on 1 July or 1 January. All signals (playing time, league level, output, value and its trend, age) are cohort percentiles computed from data before that date. It has three scores:

- **Explanatory score** (S1): a weighted sum of six signal groups. It explains a ranking; it does not produce one.
- **Trajectory neighbours** (S2): the average 3-year outcome of the 25 most similar past players.
- **Undervaluation gap** (S3): the value of past players with similar performance, minus the player's own value.

The growth ranking averages the ranks of the last two scores. For level, validation selected plain market value.

**Validator.** A fixed validator scores each cohort on *level* (is the 3-year peak value in the cohort's top 5%?) and *growth* (the 3-year value multiple). Snapshots are split by date into training (2015-17), validation (2018-19) and test (2020-23). Each tuning step changed one thing and was kept only if validation improved; test ran once, at the end.

**Leak rules.** A past player can be a neighbour only if his 3-year outcome window closed before the snapshot date. Weights are refitted for each date from earlier data only (a rolling origin). Our own review found and fixed a leak in the first, one-off fit.

**Winter snapshots.** A 1 January snapshot needs the current season so far. The completed-season row already contains later games, so a separate table, `player_season_partial`, counts only games before the date, and a view merges it with the completed seasons.

Reproduce the v2 results with `python bench/v2/backtest.py run --config bench/v2/configs/final_mv.json --splits val,test` and `python bench/v2/backtest.py baselines --splits val,test` (the snapshots are built by `setup_db.py`).

### 3.4 DB connection, transactions and ALL/SOME

> All code uses one connection helper, every multi-table write is one transaction, and every user value is a bound parameter.

`scouting/db.py` (excerpt; docstrings and the nested SAVEPOINT branch elided):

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

A recommendation run, its items and its evidence are written in one `with transaction(conn):` block. Snapshot rebuilds also run in one transaction, so a failure leaves nothing half-written.

**Set comparison (ALL/SOME).** The "breakout prospects" feature lists candidates whose metric beats *every* or *some* world-class player of the same age. SQLite has no `ALL`/`SOME`, so we rewrite them with `NOT EXISTS` and `EXISTS` (`scouting/services/recommend.py`, comment translated):

```python
#   mode="all":  cv.value >  ALL (SELECT s.value FROM s WHERE s.age = cv.age)
#                NOT EXISTS (SELECT 1 FROM s WHERE s.age = cv.age AND s.value >= cv.value)
#   mode="some": cv.value >  SOME (SELECT s.value FROM s WHERE s.age = cv.age)
#                EXISTS     (SELECT 1 FROM s WHERE s.age = cv.age AND s.value <  cv.value)
```

An empty comparison set would make `ALL` true for everyone, so the query also requires `EXISTS (SELECT 1 FROM s WHERE s.age = cv.age)`. For forwards on `minutes_share`, ALL returned no player and SOME returned 84.

### 3.5 Front ends: from user action to SQL

> Both front ends only call service functions. The table shows the SQL behind the most representative user actions.

The CLI has a scout menu (search, profile, similar players, recommendation, history, watchlist, notes, breakout) and an admin menu (data status, snapshot rebuild, definitions, backtest, roles).

| UI | User action | Service function | SQL (key clause) | Tables |
|---|---|---|---|---|
| GUI | search players | `players.search_players_ext` | `name LIKE ? ESCAPE '\'`; `club_id IN (SELECT value FROM json_each(?))` | player, club, appearance, transfer |
| GUI | open a career | `career_seasons` | `GROUP BY g.season, a.club_id, a.competition_id` | appearance, game, game_lineup |
| GUI | undervalued prospects | `prospects.undervalued_prospects` | `FROM v_player_season_asof_all WHERE is_partial = :partial`; `v.date < :as_of` | player_season, player_season_partial, player_valuation |
| CLI | profile percentiles | `players.cohort_percentiles` | `SUM(cm.value < ?)` over the `v_player_season_asof` cohort | player_season_metric |
| CLI | similar players | `players.similar_players` | `ROW_NUMBER() OVER (PARTITION BY p.cand_id ORDER BY ...)` | player_season_z, world_class_label |
| CLI | run recommendation | `recommend.run_recommendation` | `with transaction(conn):` run + items + evidence | recommendation_run, _item, _evidence |
| CLI | breakout prospects | `recommend.breakout_prospects` | `NOT EXISTS (... s.value >= cv.value)` | player_season_metric, world_class_label |
| CLI | edit a note | `notes.update_note` | `UPDATE scouting_note SET ... WHERE note_id = ? AND user_id = ?` | scouting_note |

The GUI is read-only. Long jobs run on a worker thread with its **own SQLite connection**, because a sqlite3 connection must not cross threads. A career loads in a median of 9 ms; scoring one cohort for the undervalued tab takes 4.3 s. The tab's hindsight columns (the actual 3-year result) appear only for past dates and never feed the score. A third tab compares 2-4 selected players (value by age, a summary table, league minutes by age) by reusing the existing player services, with no new SQL.

**Execution result.** CLI menu 3 runs the similarity k-NN of §3.3 for a 2025 prospect on snapshot `current` (`report/console/menu3_similar.txt`):

```
시즌 2025 기준 유사 선수 Top-5
순위 |      ID | 이름                  | 시즌 | 나이 | 구단                                    |  거리 | 월클
-----+---------+-----------------------+------+------+-----------------------------------------+-------+-----
   1 |  467720 | Youssoufa Moukoko     | 2022 |   17 | Borussia Dortmund                       | 1.078 | -
   2 |  532826 | Mason Greenwood       | 2019 |   17 | Manchester United                       | 1.098 | O
```

![w=0.86 Figure 2. The Tkinter GUI on the real database. Top: search and career view. Bottom: undervalued-prospects tab (forwards, 2026-07-01, top 20 of 162, with reasons).](figures/gui.png)

### 3.6 Disadvantages, stability and robustness

> The price of the design is extra storage and an explicit refresh. Both are small for a dataset that changes at most once a year.

- **Overhead.** The derived tables take 116.5 MB and their 15 indexes another 301.2 MB (+52%). Refreshing one season takes 14.3 s (180.5 s for all of 2012-2025); rebuilding a snapshot takes 10.1 to 58.0 s. `player_season_z` duplicates `age` and `pos_group` for its index, so the build writes both in one transaction.
- **Why this is acceptable.** A one-minute refresh is quickly repaid: a raw k-NN query takes about 4 s, a derived one 15 ms.
- **Robustness.** Constraints reject bad rows inside the database. SQLite has no `GRANT`, so the service layer checks roles (`require_admin`), and every note or watchlist change includes `AND user_id = ?`. The CLI catches constraint errors and bad input without exiting. A known weakness: some read-only service calls trust their caller.

## 4. Evaluation

> The derived layer is what makes queries fast; indexes alone are not enough. For ranking prospects, market value still wins on level, while v2 wins on growth.

**Setup.** We timed three queries for 20 sampled players (season 2025, aged 16-21, at least 900 league minutes): Q1 season history, Q2 cohort percentile and Q3 k-NN (k=10). The machine ran Windows 11 with 8 logical CPUs, Python 3.14.0 and SQLite 3.50.4. **B1** recomputes from raw tables without indexes, **B2** does the same with indexes, and **P** reads the derived tables. All eight checks confirm that the raw path and P return the same results.

**Latency.** Median (p95) in ms, with speedup over B1:

| Query | B1 | B2 | P |
|---|---|---|---|
| Q1 season history | 1,529.88 (1,632.16) | 15.26 (22.72), 100.3x | **0.25 (0.40), 6,236.8x** |
| Q2 cohort percentile | 4,004.57 (4,458.73) | 3,056.09 (3,581.21), 1.3x | **247.34 (302.52), 16.2x** |
| Q3 k-NN | 4,063.40 (4,408.22) | 3,135.54 (3,630.22), 1.3x | **15.27 (21.05), 266.2x** |

![w=0.8 Figure 3. (a) Median query latency, log scale. (b) Growth ranking on the 28 test cohorts: Spearman ρ and P@10.](figures/perf.png)

**Why P is faster: it touches far fewer rows, and the time is spent in SQL, not Python.** In B1, `EXPLAIN QUERY PLAN` shows full table scans and 16 to 25 temporary automatic indexes per query. B2's indexes turn the scans into index searches, but each query still recomputes on-pitch intervals and cohorts, so Q2 and Q3 gain only 1.3x. P reads no raw table: Q3 uses the primary key of `player_season_z` and the covering index `ix_psz_cohort`. cProfile confirms where the time goes. A full similarity recommendation for 84 candidates takes 0.975 s, of which 0.941 s is in `sqlite3.Connection.execute`; the Python k-NN code takes 0.019 s. A raw-path Q3 spends 3.075 of its 3.077 s in `execute`.

**Ranking prospects: market value still predicts a prospect's level best; v2's contribution is finding undervalued players.** The table shows validator scores averaged over cohorts (snapshot x position group), validation → test; v1 has summer snapshots only:

| Method | Level AP | Level P@10 | Growth ρ | Growth P@10 |
|---|---|---|---|---|
| **v2 final** (level: market value; growth: neighbours + gap) | 0.592 → **0.791** | 0.408 → **0.448** | 0.239 → **0.296** | 0.250 → **0.289** |
| explanatory score (S1) | 0.565 → 0.630 | 0.417 → 0.372 | - | - |
| market value, highest first | 0.592 → 0.791 | 0.408 → 0.448 | -0.136 → -0.206 | 0.019 → 0.011 |
| market value, cheapest first | 0.027 → 0.029 | 0.000 → 0.000 | 0.136 → 0.206 | 0.188 → 0.175 |
| random (10 seeds) | 0.064 → 0.091 | 0.045 → 0.046 | -0.024 → 0.009 | 0.073 → 0.094 |
| v1 similarity, def 1 | 0.294 → 0.330 | 0.217 → 0.191 | -0.063 → -0.009 | 0.025 → 0.033 |
| v1 similarity, def 2 | 0.274 → 0.363 | 0.250 → 0.218 | -0.069 → -0.061 | 0.013 → 0.025 |

Market value wins on level, so v2 uses it for level; v1 trails it clearly. For growth, v2 beats the cheapest-first baseline on both ρ and P@10, while ranking by highest value correlates negatively with growth. The gain is larger at winter snapshots than at summer ones.

**Golden set (sanity check only).** We hand-picked 24 players who later became world-class and 5 who did not, and never used them for decisions. The level label marks 17 of the 24 at summer snapshots, 19 when a winter snapshot is used where one exists, and none of the 5. Winter snapshots see 19 of the 24 six months earlier, 16 of them at a lower value (Pedri €30M instead of €70M). The growth score, however, misses the six famous undervalued cases (median: top 39% of their cohort).

## 5. Conclusion

**Findings.**

- A snapshot-keyed derived layer makes scouting queries 16x to 6,237x faster than raw recomputation, with identical results, and its views make look-ahead impossible by construction.
- Indexes alone are not enough; the gain comes from aggregating once.
- Leak-free evaluation needs schema support (partial seasons) and strict rules for neighbours and weight fitting.
- Market value remains the best predictor of level; v2 adds a better ranking of undervalued prospects (ρ 0.296 vs 0.206).

**Limitations.** The data has no event statistics, and outcomes are later market values. The top-5% level threshold was chosen after seeing the golden set. v2 misses the famous undervalued cases, only three tuning rounds ran, and we computed no significance tests.

**What could be done better.** Add event data such as xG; add a small explanatory-score correction to market value for level; refresh snapshots incrementally; add confidence intervals; and tighten service-layer permission checks.
