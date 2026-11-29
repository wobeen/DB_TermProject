"""GUI '저평가 유망주' 탭이 쓰는 최신 v2 기준점 스냅샷을 만든다(없거나 미빌드일 때만, 다시 돌려도 안전).

- bt2026 (as_of 2026-07-01): 2025/26 시즌 종료 후. 탭의 기본 기준점이다.
  `current`(2026-07-07)는 CLI/v1 스냅샷이라 v2(7/1·1/1 기준점)에 쓰지 않는다.
- w2025 (2025-01-01), w2026 (2026-01-01): 시즌 중반 기준점(player_season_partial 을 만든다).
과거 기준점(w2013~bt2024)은 bench/v2/build_snapshots.py 가 만든다.

사용: python scripts/build_v2_snapshots.py [--db PATH]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import derive  # noqa: E402
from scouting.db import connect, db_path  # noqa: E402

SNAPSHOTS = (("w2025", "2025-01-01"), ("w2026", "2026-01-01"), ("bt2026", "2026-07-01"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db")
    args = ap.parse_args(argv)
    path = db_path(args.db)
    conn = connect(args.db)
    try:
        derive.ensure_partial_schema(conn)
        size0 = path.stat().st_size
        for name, as_of in SNAPSHOTS:
            sid = derive.create_snapshot(conn, name, as_of)
            if conn.execute("SELECT built_at FROM snapshot WHERE snapshot_id = ?", (sid,)).fetchone()[0]:
                print(f"{name}: 이미 빌드됨 (snapshot_id={sid})")
                continue
            t0 = time.perf_counter()
            rep = derive.build_snapshot(conn, sid)
            print(f"{name}: 빌드 {time.perf_counter() - t0:.1f}초, partial {rep['partial']}행, z {rep['z']}행",
                  flush=True)
    finally:
        conn.close()
    size1 = path.stat().st_size
    print(f"DB 크기 {size0 / 1e6:,.1f} MB -> {size1 / 1e6:,.1f} MB (+{(size1 - size0) / 1e6:,.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
