"""제출용 파일을 dist/ 에 만든다: 보고서 PDF 두 개와, 소스+보고서를 묶은 zip 하나.

- 소스는 `git archive HEAD`(커밋된 파일만)로 넣는다. data/(DB, 원천)와 강의 PPT는 git에 없으므로 들어가지 않는다.
- 보고서에 이름·학번 자리표시자(NAME, 00000000)가 남아 있거나, PDF가 원고보다 오래됐거나, 커밋 안 된 변경이 있으면
  경고하고 실패한다. 확인하고도 만들려면 --force.
- --build: 먼저 python report/build.py, report/build_ko.py 로 PDF를 다시 만든다(Microsoft Word 필요).

사용: python scripts/make_submission.py [--build] [--force] [--name 파일이름_앞부분]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
REPORTS = (("report/report.md", "report/report.pdf", "report.pdf"),
           ("report/report_ko.md", "report/report_ko.pdf", "report_ko.pdf"))
PLACEHOLDERS = ("NAME", "00000000", "YYYY-MM-DD")
REPO_URL = "https://github.com/wobeen/DB_TermProject"

GUIDE = """DB 텀프로젝트 제출물: 축구 유망주 스카우팅 DB (SQLite + Python)

1. 보고서
   - 보고서/report.pdf     본 보고서 (영어, A4 6쪽, 강의 양식)
   - 보고서/report_ko.pdf  한국어 결과 보고서 (참고용)
2. 소스: source/ (커밋 {commit}, 저장소 {url})
3. 실행 (Python 3.11 이상, 표준 라이브러리만으로 CLI 실행 가능)
   cd source
   pip install -r requirements.txt          # pytest, matplotlib (테스트·GUI 그래프)
   python scripts/setup_db.py               # 공개 데이터 다운로드 → 적재 → 파생 → 스냅샷 (DB 약 1.8GB)
   python -m scouting create-admin admin --password admin1234
   python -m scouting                       # CLI
   python -m scouting.gui                   # GUI (선수 검색, 저평가 유망주, 선수 비교)
   python -m pytest -q                      # 테스트
   DB 파일(약 1.8GB)은 용량 때문에 넣지 않았다. setup_db.py 가 공개 데이터(Transfermarkt, CC0)로 다시 만든다.
   자세한 내용은 source/README.md 에 있다.
"""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def problems() -> list[str]:
    out = []
    for md, pdf, _ in REPORTS:
        head = (ROOT / md).read_text(encoding="utf-8").splitlines()[:8]
        left = [p for p in PLACEHOLDERS if any(p in line for line in head)]
        if left:
            out.append(f"{md}: 자리표시자 {', '.join(left)} 가 남아 있다 (이름·학번·제출일을 넣고 다시 빌드)")
        if not (ROOT / pdf).exists():
            out.append(f"{pdf}: 없다")
        elif (ROOT / pdf).stat().st_mtime < (ROOT / md).stat().st_mtime:
            out.append(f"{pdf}: {md} 보다 오래됐다 (다시 빌드)")
    dirty = [line for line in git("status", "--porcelain", "--untracked-files=no").splitlines() if line.strip()]
    if dirty:
        out.append(f"커밋 안 된 변경 {len(dirty)}개: zip 의 source/ 는 커밋된 HEAD 기준이다")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", action="store_true", help="보고서 PDF를 먼저 다시 만든다 (Word 필요)")
    ap.add_argument("--force", action="store_true", help="경고가 있어도 만든다")
    ap.add_argument("--name", default="DB_TermProject", help="zip 파일 이름 앞부분 (예: 학번_이름)")
    args = ap.parse_args(argv)

    if args.build:
        for script in ("report/build.py", "report/build_ko.py"):
            subprocess.run([sys.executable, script], cwd=ROOT, check=True)
    issues = problems()
    for issue in issues:
        print(f"[경고] {issue}")
    if issues and not args.force:
        print("제출 파일을 만들지 않았다. 고친 뒤 다시 실행하거나 --force 를 쓴다.")
        return 1

    DIST.mkdir(exist_ok=True)
    commit = git("rev-parse", "--short", "HEAD")
    archive = DIST / f"{args.name}_submission.zip"
    archive.unlink(missing_ok=True)
    git("archive", "--format=zip", f"--prefix={args.name}/source/", "-o", str(archive), "HEAD")
    with zipfile.ZipFile(archive, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        for _, pdf, name in REPORTS:
            zf.write(ROOT / pdf, f"{args.name}/보고서/{name}")
        zf.writestr(f"{args.name}/제출안내.txt", GUIDE.format(commit=commit, url=REPO_URL))
    for _, pdf, name in REPORTS:
        (DIST / name).write_bytes((ROOT / pdf).read_bytes())
    with zipfile.ZipFile(archive) as zf:
        n = len(zf.namelist())
    print(f"{archive.relative_to(ROOT)}: {archive.stat().st_size / 1e6:.1f} MB, 파일 {n}개 (소스 커밋 {commit})")
    print(f"보고서 PDF: dist/report.pdf, dist/report_ko.pdf")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
