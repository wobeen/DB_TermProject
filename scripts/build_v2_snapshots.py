"""유망주 추천기 v2(GUI '저평가 유망주' 탭, bench/v2)가 쓰는 기준점 스냅샷을 모두 만든다(없거나 미빌드일 때만, 다시 돌려도 안전).

- 과거 기준점 w2013~w2024 (as_of Y-01-01), bt2013~bt2024 (Y-07-01): 비슷한 과거 선수(S2/S3) 풀과 백테스트.
  이웃의 3년 결과 창이 기준 시점 전에 끝나야 하므로, 최신 기준점도 이 과거 기준점이 있어야 점수가 나온다.
- 최신 기준점 w2025, w2026 (시즌 중반, player_season_partial 을 만든다), bt2026 (2026-07-01, 탭의 기본 기준점).
`current`(2026-07-07)는 CLI/v1 스냅샷이라 v2(7/1·1/1 기준점)에 쓰지 않는다.
scripts/setup_db.py 가 마지막 단계로 부른다(--no-v2 로 건너뛴다).

사용: python scripts/build_v2_snapshots.py [--db PATH]
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import derive  # noqa: E402
from scouting.db import connect, db_path  # noqa: E402

SNAPSHOTS = tuple(
    (f"{prefix}{year}", f"{year}-{month_day}")
    for year in range(2013, 2025) for prefix, month_day in (("w", "01-01"), ("bt", "07-01"))
) + (("w2025", "2025-01-01"), ("w2026", "2026-01-01"), ("bt2026", "2026-07-01"))


def build_all(conn: sqlite3.Connection, log=print) -> list[dict]:
    """SNAPSHOTS 중 아직 빌드되지 않은 것만 만든다. 새로 만든 스냅샷의 보고 목록을 돌려준다."""
    derive.ensure_partial_schema(conn)
    built = []
    for name, as_of in SNAPSHOTS:
        sid = derive.create_snapshot(conn, name, as_of)
        if conn.execute("SELECT built_at FROM snapshot WHERE snapshot_id = ?", (sid,)).fetchone()[0]:
            log(f"{name}: 이미 빌드됨 (snapshot_id={sid})")
            continue
        t0 = time.perf_counter()
        rep = derive.build_snapshot(conn, sid)
        built.append({"name": name, "seconds": round(time.perf_counter() - t0, 1),
                      "partial": rep["partial"], "z": rep["z"]})
        log(f"{name}: 빌드 {built[-1]['seconds']}초, partial {rep['partial']}행, z {rep['z']}행")
    return built


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db")
    args = ap.parse_args(argv)
    path = db_path(args.db)
    conn = connect(args.db)
    size0 = path.stat().st_size
    try:
        build_all(conn, log=lambda line: print(line, flush=True))
    finally:
        conn.close()
    size1 = path.stat().st_size
    print(f"DB 크기 {size0 / 1e6:,.1f} MB -> {size1 / 1e6:,.1f} MB (+{(size1 - size0) / 1e6:,.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
