"""제출용 파일을 dist/ 에 만든다: 보고서 PDF와, 소스+보고서를 묶은 zip 하나.

- 소스는 `git archive HEAD`(커밋된 파일만)로 넣는다. data/(DB, 원천)와 강의 PPT는 git에 없으므로 들어가지 않는다.
  단 report/ 아래에서 고친 파일(이름·학번을 넣은 원고와 다시 빌드한 docx/pdf)은 작업 폴더의 것으로 바꿔 넣는다.
  그래서 순서는 "이름·학번 입력 → --build 로 빌드·묶기" 한 번이면 되고, 커밋은 그 뒤에 해도 된다.
- 보고서에 이름·학번 자리표시자(NAME, 00000000)가 남아 있거나, PDF가 원고보다 오래됐거나, report/ 밖에 커밋 안 된
  변경이 있으면 경고하고 실패한다. 확인하고도 만들려면 --force.
- --build: 먼저 python report/build.py (--with-ko 면 report/build_ko.py 도) 로 PDF를 다시 만든다(Microsoft Word 필요).
- --with-ko: 한국어 참고 보고서(report_ko.pdf)도 보고서/ 에 넣는다. 기본은 본 보고서(영어) 하나만 넣는다.

사용: python scripts/make_submission.py [--build] [--with-ko] [--force] [--name 파일이름_앞부분]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
REPORT_EN = ("report/report.md", "report/report.pdf", "report.pdf")
REPORT_KO = ("report/report_ko.md", "report/report_ko.pdf", "report_ko.pdf")
REPORTS = (REPORT_EN,)
PLACEHOLDERS = ("NAME", "00000000", "YYYY-MM-DD")
REPO_URL = "https://github.com/wobeen/DB_TermProject"

GUIDE = """DB 텀프로젝트 제출물: 축구 유망주 스카우팅 DB (SQLite + Python)

1. 보고서
   - 보고서/report.pdf     본 보고서 (영어, A4 6쪽, 강의 양식){ko_line}
2. 소스: source/ (커밋 {commit}, 저장소 {url})
3. 실행 (Python 3.11 이상, 표준 라이브러리만으로 CLI 실행 가능)
   cd source
   pip install -r requirements.txt          # pytest, matplotlib (테스트·GUI 그래프)
   python scripts/setup_db.py               # 공개 데이터 다운로드 → 적재 → 파생 → 스냅샷 (DB 약 1.8GB)
   python -m scouting create-admin admin --password admin1234
   python -m scouting                       # CLI
   python -m scouting.gui                   # GUI (선수 검색, 유망주 탐색, 선수 비교, 관심 선수)
   python -m pytest -q                      # 테스트
   DB 파일(약 1.8GB)은 용량 때문에 넣지 않았다. setup_db.py 가 공개 데이터(Transfermarkt, CC0)로 다시 만든다.
   자세한 내용은 source/README.md 에 있다.
"""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.rstrip("\n")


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
    other = [p for p in dirty_paths() if not p.startswith("report/")]
    if other:
        out.append(f"report/ 밖에 커밋 안 된 변경 {len(other)}개 ({', '.join(other[:3])}): zip 의 source/ 는 HEAD 기준이다")
    return out


def dirty_paths() -> list[str]:
    """추적 중인 파일 중 작업 폴더에서 바뀐 경로 (git status --porcelain, 경로는 4번째 글자부터)."""
    lines = git("status", "--porcelain", "--untracked-files=no").splitlines()
    return [line[3:].strip().strip('"') for line in lines if line.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", action="store_true", help="보고서 PDF를 먼저 다시 만든다 (Word 필요)")
    ap.add_argument("--force", action="store_true", help="경고가 있어도 만든다")
    ap.add_argument("--name", default="DB_TermProject", help="zip 파일 이름 앞부분 (예: 학번_이름)")
    ap.add_argument("--with-ko", action="store_true", help="한국어 참고 보고서도 넣는다")
    args = ap.parse_args(argv)
    global REPORTS
    REPORTS = (REPORT_EN, REPORT_KO) if args.with_ko else (REPORT_EN,)

    if args.build:
        for md, _, _ in REPORTS:
            script = "report/build_ko.py" if md.endswith("_ko.md") else "report/build.py"
            subprocess.run([sys.executable, script], cwd=ROOT, check=True)
    issues = problems()
    for issue in issues:
        print(f"[경고] {issue}")
    if issues and not args.force:
        print("제출 파일을 만들지 않았다. 고친 뒤 다시 실행하거나 --force 를 쓴다.")
        return 1

    DIST.mkdir(exist_ok=True)
    commit = git("rev-parse", "--short", "HEAD")
    overlay = [p for p in dirty_paths() if p.startswith("report/") and (ROOT / p).is_file()]
    archive = DIST / f"{args.name}_submission.zip"
    raw = DIST / "_head.zip"
    archive.unlink(missing_ok=True)
    git("archive", "--format=zip", f"--prefix={args.name}/source/", "-o", str(raw), "HEAD")
    src = f"{args.name}/source/"
    with zipfile.ZipFile(raw) as head, zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for info in head.infolist():
            if info.filename[len(src):] not in overlay:
                zf.writestr(info, head.read(info))
        for path in overlay:                          # 이름·학번을 넣고 다시 빌드한 보고서 원고와 출력
            zf.write(ROOT / path, src + path)
        for _, pdf, name in REPORTS:
            zf.write(ROOT / pdf, f"{args.name}/보고서/{name}")
        source_note = commit + (f" + 작업 폴더의 report/ 파일 {len(overlay)}개" if overlay else "")
        ko_line = "\n   - 보고서/report_ko.pdf  한국어 결과 보고서 (참고용)" if args.with_ko else ""
        zf.writestr(f"{args.name}/제출안내.txt", GUIDE.format(commit=source_note, url=REPO_URL, ko_line=ko_line))
    raw.unlink()
    for _, pdf, name in REPORTS:
        (DIST / name).write_bytes((ROOT / pdf).read_bytes())
    with zipfile.ZipFile(archive) as zf:
        n = len(zf.namelist())
    print(f"{archive.relative_to(ROOT)}: {archive.stat().st_size / 1e6:.1f} MB, 파일 {n}개 (소스 커밋 {commit})")
    print("보고서 PDF: " + ", ".join(f"dist/{name}" for _, _, name in REPORTS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
