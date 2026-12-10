# Finding Undervalued Football Prospects: A Snapshot-Based Derived Layer and Leak-Free Evaluation in SQLite
Author: NAME (Student ID: 00000000)

## Abstract

Clubs pay large sums for young players, yet prospect evaluation still rests on scouts' judgement and on market value. We built a SQLite and Python scouting service around a derived layer of per-season facts and cohort statistics, stored once per snapshot date, so every query sees only the data available at that date. On a 1.88M-appearance Transfermarkt database it answers three scouting queries 16x to 6,237x faster than recomputing them from raw tables, with identical results. The same snapshots make the evaluation of prospect rankings leak-free. Market value remains the best ranking for a prospect's 3-year level, but for 3-year value growth our ranker v2 beats every baseline (Spearman ρ 0.296 vs 0.206 for "cheapest first"). A read-only GUI lists the most undervalued prospects with reasons.

%glance 1.88M|appearances in the database;16x–6,237x|faster scouting queries;ρ 0.296|growth ranking (baseline 0.206);99.989%|on-pitch minutes reproduced

## 1. Introduction

**Why it matters.** Transfer fees run into the hundreds of millions of euros, and a prospect bought at 18 may become a star or a loss. The decision rests on sparse, noisy information.

**The problem.** Rank today's prospects by how high they will rise and how much their value will grow, using past players of the same age. The service must answer interactively and evaluate itself without future information.

**Previous approaches.** Clubs scout live, and analytics-driven clubs such as Brentford and Brighton model proprietary event data from Opta or Wyscout. The public state of the art, ranking by Transfermarkt **market value**, is cheap and strong, so every new method must be compared with it.

**Our scheme.** A snapshot-keyed derived layer in SQLite stores per-season facts and age-by-position cohort statistics (Figure 1). On it, v1 finds similar past players with a k-NN query in SQL, and v2 ranks each 21-and-under cohort by two 3-year outcomes, *level* (peak value) and *growth* (value increase).

**Evaluation summary.** Queries run 16x to 6,237x faster than raw recomputation, while indexes alone speed up two of them by only 1.3x. On the 2020-2023 test data market value stays best for level, and v2 wins on growth (ρ 0.296 vs 0.206).

**Contributions.**

- **Analysis.** Which metrics the data supports; an on-pitch interval model reproduces recorded minutes within ±5 minutes for 99.989% of 2018 league appearances.
- **Design and implementation.** A three-layer, snapshot-keyed SQLite design, recommenders and set comparisons in SQL, a role-based CLI and a read-only GUI.
- **Leak-free evaluation design.** Snapshot views, partial seasons for mid-season dates, and closed-window rules for neighbours and weights (Figure 4).
- **Evaluation.** Raw versus derived query paths with EXPLAIN and cProfile, and a validation → test comparison of v2 with market value, random and v1.

**Outline.** §2 background, §3 design and implementation, §4 evaluation, §5 conclusion.

## 2. Background and Motivation

> Scouting means finding players whose future level exceeds their current reputation. Our data has playing time and market value but no event statistics, so the core work is large, time-consistent aggregation: a database problem.

**Data.** Public Transfermarkt dataset (`dcaribou/transfermarkt-datasets`, CC0, snapshot of 2026-07-06): 50,149 players, 87,744 games, 1,880,148 appearances in 44 competitions and 656,301 market values; metrics use the 14 first-division leagues with consistent coverage, seasons 2012-2025.

| Available | Not available |
|---|---|
| minutes, goals, assists and cards per appearance | tackles, passes, shots, expected goals (xG) |
| lineups; timed goal, card and substitution events | goals conceded while a player is on the pitch (rebuilt in §3.2) |
| dated market values | for defenders and goalkeepers, anything beyond playing time, on-pitch results and league level |

**Why a database.** Even these coarse metrics need per-season aggregation over 1.88M appearance rows and a cohort definition that is consistent in time. A derived layer with snapshots provides both.

## 3. Design and Implementation

### 3.1 Architecture

> Goal: fast scouting queries without look-ahead. Direction: aggregate once per season and per snapshot in SQL, key every derived row by snapshot, and keep all application SQL behind one service layer (Figure 1).

![w=1.0 Figure 1. Architecture and data flow. Raw data is loaded into the core layer, aggregated once per season, then rebuilt per snapshot date. All application SQL lives in the service package; the CLI and the GUI (search, prospects, compare and favourites pages) only call it.](figures/arch.png)

Reproduce: `python scripts/setup_db.py`, `python -m scouting create-admin NAME --password PW`, `python -m scouting[.gui]` and `python bench/run_all.py`.

![w=0.64 Figure 2. ER diagram (PK/FK marked; game_lineup, transfer, player_season_partial omitted). 1:N: club-player, player-appearance; N:M: user-player via `watchlist`.](figures/er.png)

**A view prevents look-ahead.** Snapshot queries read seasons only through `*_asof` views or snapshot-keyed tables, so a 2018 snapshot cannot see 2019 data (`db/views.sql`):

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

`STRICT` rejects wrongly typed values, and the composite foreign key with `ON DELETE CASCADE` keeps every z-score tied to an existing season.

**On-pitch goals.** Goals conceded while a player was on the pitch are rebuilt from lineups, substitutions and sending-offs. The interval model reproduces recorded minutes within ±5 minutes for 99.989% of 2018 league appearances.

**Metrics.** Each position group has a weighted metric set (goalkeepers: goals against, clean sheets; forwards: goals per 90), z-scored within snapshot, position group and age.

### 3.3 Recommenders and the validator

> v1 asks "whom does this prospect resemble?"; v2 asks "who will rise, and who is cheap for what he does?" (Figure 3). Both see only data from before the snapshot date (Figure 4).

**v1.** One SQL query compares a prospect's z-scores with all past players of the same age and position group. A `ROW_NUMBER()` window picks the neighbours, and the score is their distance-weighted share of "world-class" players (def 1: peak value ≥ €50M; def 2: Big-5 regular + CL minutes).

**v2.** It ranks each 21-and-under cohort per position group on 1 July or 1 January, from cohort percentiles of data before that date.

![w=1.0 Figure 3. The v2 ranking pipeline. The explanatory score (S1) only explains a ranking. The growth ranking averages the ranks of the trajectory neighbours (S2) and the undervaluation gap (S3); for level, validation selected plain market value.](figures/v2flow.png)

**Validator.** A fixed validator scores each cohort on *level* (is the 3-year peak value in the cohort's top 5%?) and *growth* (the 3-year value multiple). Each tuning step changed one thing and was kept only if validation improved; test ran after tuning ended, and once more after the leak fix.

![w=1.0 Figure 4. Leak-free evaluation. At as_of, completed seasons and the running season before as_of (`player_season_partial`) are visible; a past player is a neighbour only if his 3-year window closed before as_of. Weights are refitted per date the same way (rolling origin), which fixed a leak in our first, one-off fit.](figures/leak.png)

Reproduce v2 with `python bench/v2/backtest.py run --config bench/v2/configs/final_mv.json --splits val,test` and `python bench/v2/backtest.py baselines --splits val,test` (snapshots from `setup_db.py`).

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

Each recommendation run (with items and evidence) and each snapshot rebuild is one `with transaction(conn):` block, so a failure leaves nothing half-written.

**Set comparison (ALL/SOME).** "Breakout prospects" beat *every* or *some* world-class player of the same age. SQLite has no `ALL`/`SOME`, so we rewrite them (`scouting/services/recommend.py`, comment translated, labels dropped):

```python
#   mode="all":  cv.value >  ALL (SELECT s.value FROM s WHERE s.age = cv.age)
#                NOT EXISTS (SELECT 1 FROM s WHERE s.age = cv.age AND s.value >= cv.value)
#   mode="some": cv.value >  SOME (SELECT s.value FROM s WHERE s.age = cv.age)
#                EXISTS     (SELECT 1 FROM s WHERE s.age = cv.age AND s.value <  cv.value)
```

An extra `EXISTS (SELECT 1 FROM s WHERE s.age = cv.age)` stops an empty set from making `ALL` true for everyone. For forwards on `minutes_share`, ALL returned no player and SOME returned 84.

### 3.5 Front ends: from user action to SQL

> Both front ends only call service functions. The table shows the SQL behind representative user actions.

CLI menus: scout (search, profile, similar players, recommendation, history, watchlist, notes, breakout) and admin (data status, snapshot rebuild, definitions, backtest, roles).

| UI | User action | Service function | SQL (key clause) | Tables |
|---|---|---|---|---|
| GUI | search players | `players.search_players_ext` | `name LIKE ? ESCAPE '\'`; `club_id IN (SELECT value FROM json_each(?))` | player, club, appearance, transfer |
| GUI | open a career | `players.career_seasons` | `GROUP BY g.season, a.club_id, a.competition_id` | appearance, game, game_lineup |
| GUI | undervalued prospects | `prospects.undervalued_prospects` | `FROM v_player_season_asof_all WHERE is_partial = :partial`; `v.date < :as_of` | player_season, player_season_partial, player_valuation, transfer |
| CLI | profile percentiles | `players.cohort_percentiles` | `SUM(cm.value < ?)` over the `v_player_season_asof` cohort | player_season_metric |
| CLI | similar players | `players.similar_players` → `knn` | `ROW_NUMBER() OVER (PARTITION BY p.cand_id ORDER BY ...)` | player_season_z, world_class_label |
| CLI | run recommendation | `recommend.run_recommendation` | `with transaction(conn):` run + items + evidence | recommendation_run, _item, _evidence |
| CLI | breakout prospects | `recommend.breakout_prospects` | `NOT EXISTS (... s.value >= cv.value)` | player_season_metric, world_class_label |
| CLI | edit a note | `notes.update_note` | `UPDATE scouting_note SET ... WHERE note_id = ? AND user_id = ?` | scouting_note |

| GUI aspect | Detail |
|---|---|
| threads | long jobs run on a worker thread with its **own SQLite connection**; a sqlite3 connection must not cross threads |
| speed | a career loads in 10-20 ms; scoring one undervalued cohort takes 4-6 s (6.0 s in Figure 5) |
| hindsight columns | the actual 3-year result, shown only for past dates and never fed into the score |
| compare, favourites | compare: 2-4 players (value by age, summary table, league minutes by age) from the existing player services, no new SQL; favourites are held in memory only and never written to the DB |

**Execution result.** CLI menu 3 runs the similarity k-NN for a 2025 prospect on snapshot `current` (`report/console/menu3_similar.txt`):

```
시즌 2025 기준 유사 선수 Top-5
순위 |      ID | 이름                  | 시즌 | 나이 | 구단                                    |  거리 | 월클
-----+---------+-----------------------+------+------+-----------------------------------------+-------+-----
   1 |  467720 | Youssoufa Moukoko     | 2022 |   17 | Borussia Dortmund                       | 1.078 | -
   2 |  532826 | Mason Greenwood       | 2019 |   17 | Manchester United                       | 1.098 | O
```

![w=0.76 Figure 5. The sidebar GUI on the real database. Top: search page with profile card, and career page. Bottom: undervalued-prospects page (forwards, 2026-07-01, top 20 of 162, with reasons).](figures/gui.png)

### 3.6 Disadvantages, stability and robustness

> The price of the design is extra storage and an explicit refresh. Both are small for a dataset that changes at most once a year.

| Aspect | Cost or risk | Why it is acceptable |
|---|---|---|
| overhead | derived tables 116.5 MB; the 15 secondary indexes (8 on raw tables) add 301.2 MB (+52% file); refresh 14.3 s per season (180.5 s for all of 2012-2025), 10 to 60 s per snapshot | a one-minute refresh is quickly repaid: a raw k-NN query takes about 4 s, a derived one 15 ms |
| stability | `player_season_z` duplicates `age` and `pos_group` for its index | the build writes both in one transaction |
| robustness | SQLite has no `GRANT`; some read-only service calls trust their caller (known weakness) | constraints reject bad rows; the service layer checks roles (`require_admin`) and adds `AND user_id = ?` to every note or watchlist change; the CLI survives bad input |

## 4. Evaluation

> The derived layer is what makes queries fast; indexes alone are not enough. For ranking prospects, market value still wins on level, while v2 wins on growth.

| Setup | Value |
|---|---|
| sample | 20 players: season 2025, aged 16-21, at least 900 league minutes |
| queries | Q1 season history, Q2 cohort percentile, Q3 k-NN (k=10) |
| configurations | **B1** raw tables without indexes; **B2** raw tables with indexes; **P** derived tables |
| machine | Windows 11, 8 logical CPUs, Python 3.14.0, SQLite 3.50.4 |
| correctness | all eight checks: the raw path and P return the same results |

**Latency.** Median (p95) in ms, with speedup over B1 (Figure 6a):

| Query | B1 | B2 | P |
|---|---|---|---|
| Q1 season history | 1,529.88 (1,632.16) | 15.26 (22.72), 100.3x | **0.25 (0.40), 6,236.8x** |
| Q2 cohort percentile | 4,004.57 (4,458.73) | 3,056.09 (3,581.21), 1.3x | **247.34 (302.52), 16.2x** |
| Q3 k-NN | 4,063.40 (4,408.22) | 3,135.54 (3,630.22), 1.3x | **15.27 (21.05), 266.2x** |

![w=0.8 Figure 6. (a) Median query latency, log scale. (b) Growth ranking on the 28 test cohorts: Spearman ρ and P@10.](figures/perf.png)

**Why P is faster.** It touches far fewer rows, and the time goes to SQL, not Python:

| Config | EXPLAIN QUERY PLAN | cProfile |
|---|---|---|
| B1 | full table scans; 16 to 25 temporary automatic indexes per query | raw-path Q3: 3.075 of 3.077 s in `execute` |
| B2 | index searches, but on-pitch intervals and cohorts are recomputed per query, so Q2 and Q3 gain only 1.3x | - |
| P | no raw-table scan (only a `club` key lookup); Q3 uses the primary key of `player_season_z` and the covering index `ix_psz_cohort` | similarity recommendation for 84 candidates: 0.941 of 0.975 s in `sqlite3.Connection.execute`; Python k-NN code 0.019 s |

**Ranking prospects: market value still predicts a prospect's level best; v2's contribution is finding undervalued players.** Validator scores (AP = average precision, P@10 = precision in the top 10) averaged over cohorts (snapshot × position group), validation → test; v1 has summer snapshots only (Figure 6b):

| Method | Level AP | Level P@10 | Growth ρ | Growth P@10 |
|---|---|---|---|---|
| **v2 final** (level: market value; growth: neighbours + gap) | 0.592 → **0.791** | 0.408 → **0.448** | 0.239 → **0.296** | 0.250 → **0.289** |
| explanatory score (S1) | 0.565 → 0.630 | 0.417 → 0.372 | - | - |
| market value, highest first | 0.592 → 0.791 | 0.408 → 0.448 | -0.136 → -0.206 | 0.019 → 0.011 |
| market value, cheapest first | 0.027 → 0.029 | 0.000 → 0.000 | 0.136 → 0.206 | 0.188 → 0.175 |
| random (10 seeds) | 0.064 → 0.091 | 0.045 → 0.046 | -0.024 → 0.009 | 0.073 → 0.094 |
| v1 similarity, def 1 | 0.294 → 0.330 | 0.217 → 0.191 | -0.063 → -0.009 | 0.025 → 0.033 |
| v1 similarity, def 2 | 0.274 → 0.363 | 0.250 → 0.218 | -0.069 → -0.061 | 0.013 → 0.025 |

Market value wins on level, so v2 uses it; v1 trails clearly. For growth, v2 beats cheapest-first on ρ and P@10, with a larger ρ gain at winter snapshots (0.354 vs 0.247), while ranking by highest value correlates negatively with growth.

**Golden set (sanity check only).** 24 players who later became world-class and 5 who did not, never used for decisions:

| Check | Result |
|---|---|
| level label, summer snapshots | 17 of 24; none of the 5 |
| level label, winter snapshot where one exists | 19 of 24; none of the 5 |
| winter vs summer snapshot | 19 of 24 seen six months earlier, 16 of them at a lower value (Pedri €30M instead of €70M) |
| growth score, six famous undervalued cases | missed (median: top 39% of their cohort) |

## 5. Conclusion

**Findings.**

- A snapshot-keyed derived layer makes scouting queries 16x to 6,237x faster, with identical results, and makes look-ahead impossible by construction.
- Indexes alone are not enough; the gain comes from aggregating once.
- Leak-free evaluation needs schema support (partial seasons) and closed-window rules.
- Market value predicts level best; v2 ranks undervalued prospects better (ρ 0.296 vs 0.206).

**Limitations.** No event statistics; outcomes are later market values; the top-5% level threshold was chosen after seeing the golden set; v2 misses the famous undervalued cases; only three tuning rounds; no significance tests.

**What could be done better.** Event data such as xG; a small explanatory-score correction to market value for level; incremental snapshot refresh; confidence intervals; tighter service-layer permission checks.
