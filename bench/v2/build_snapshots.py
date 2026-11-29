"""v2 백테스트에 필요한 스냅샷을 만든다(없거나 미빌드일 때만). DB 크기 증가를 기록한다.

여름 bt{Y}(as_of Y-07-01), 겨울 w{Y}(as_of Y-01-01). 2013~2014 는 k-NN 비교 풀 전용이다
(이웃의 3년 결과 창이 평가 시점 이전에 끝나야 하므로).
사용: python bench/v2/build_snapshots.py [--db PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pipeline import derive  # noqa: E402
from scouting.db import connect, db_path  # noqa: E402

YEARS = range(2013, 2025)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db")
    args = ap.parse_args(argv)
    conn = connect(args.db)
    derive.ensure_partial_schema(conn)
    size0 = db_path(args.db).stat().st_size
    log = []
    for y in YEARS:
        for name, as_of in ((f"w{y}", f"{y}-01-01"), (f"bt{y}", f"{y}-07-01")):
            sid = derive.create_snapshot(conn, name, as_of)
            if conn.execute("SELECT built_at FROM snapshot WHERE snapshot_id = ?", (sid,)).fetchone()[0]:
                continue
            t0 = time.perf_counter()
            rep = derive.build_snapshot(conn, sid)
            log.append({"name": name, "seconds": round(time.perf_counter() - t0, 1), "partial": rep["partial"],
                        "z": rep["z"]})
            print(log[-1], flush=True)
    conn.close()
    size1 = db_path(args.db).stat().st_size
    out = {"built": log, "db_bytes_before": size0, "db_bytes_after": size1,
           "growth_mb": round((size1 - size0) / 1e6, 1)}
    (ROOT / "bench" / "v2" / "results").mkdir(parents=True, exist_ok=True)
    (ROOT / "bench" / "v2" / "results" / "snapshot_build.json").write_text(json.dumps(out, indent=2))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
