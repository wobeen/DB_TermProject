"""results/*.json → results/summary.md (val → test 표, 기준선 비교). 계산은 하지 않고 표만 만든다."""
from __future__ import annotations

import json
from pathlib import Path

R = Path(__file__).resolve().parent / "results"


def _load(name):
    return json.loads((R / f"{name}.json").read_text(encoding="utf-8"))


def _f(v):
    return "-" if v is None else f"{v:.3f}"


def main() -> int:
    fin, roll, old = _load("final_mv"), _load("final_rolling"), _load("final")
    bl = {**{f"val:{k}": v for k, v in _load("baselines_train_val")["val"].items()},
          **{f"test:{k}": v for k, v in _load("baselines_test")["test"].items()}}
    methods = [("**v2 final**: level = 시장가치 내림차순(val 선택), growth = S2+S3", lambda sp: fin[sp]["agg"]),
               ("S1 level (설명용) + S2+S3, **수정** rolling origin 보정", lambda sp: roll[sp]["agg"]),
               ("S1 level + S2+S3, 구 결과(static 보정, 누수)", lambda sp: old[sp]["agg"]),
               ("random (10 seeds)", lambda sp: bl[f"{sp}:random"]["agg"]),
               ("market value desc", lambda sp: bl[f"{sp}:mv_desc"]["agg"]),
               ("market value asc (cheap)", lambda sp: bl[f"{sp}:mv_asc"]["agg"]),
               ("v1 similarity def1 (summer only)", lambda sp: bl[f"{sp}:v1_def1"]["agg"]),
               ("v1 similarity def2 (summer only)", lambda sp: bl[f"{sp}:v1_def2"]["agg"])]
    lines = ["# v2 결과 요약 (val → test)", "",
             "- 값은 코호트(스냅샷 x 포지션군) 평균이다. 각 칸은 `val → test`.",
             "- S1 가중치는 rolling origin으로 보정한다. 기준점 as_of = A마다 결과 창 끝이 A 이하인 "
             "train 이전 기준점(bt/w2013~2017)만 쓴다.",
             "- 구 결과(static)는 2020-07-01까지 끝나는 train 결과로 한 번 보정한 값이다. val/test 기준점에 미래 정보가 섞였다.",
             "- growth 점수(S2+S3)는 S1을 쓰지 않으므로 두 방식의 값이 같다. 기준선은 보정이 없어 다시 돌려도 같다"
             "(`baselines_val_test_rerun.json`).", ""]
    for kind in ("summer", "winter", "all"):
        lines += [f"## {kind}", "", "| 방법 | level AP | level P@10 | growth ρ | growth P@10 |", "|---|---|---|---|---|"]
        for name, get in methods:
            v, t = get("val")[kind], get("test")[kind]
            cells = [f"{_f(v[m])} → {_f(t[m])}" for m in ("level_ap", "level_p10", "growth_rho", "growth_p10")]
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
        n = fin["test"]["agg"][kind]
        lines += ["", f"test 코호트 수: level {n['level_ap_n']}, growth {n['growth_rho_n']}.", ""]
    lines += ["## 골든 세트 (점검 전용)", "",
              f"- 최종(level = 시장가치): {fin['golden']['line']}",
              f"- S1 rolling(설명용 level 점수): {roll['golden']['line']}", ""]
    text = chr(10).join(lines)
    (R / "summary.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
