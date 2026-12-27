"""auction_chart.py가 만든 그래프를 품목·청과마다 게시글 1개씩 카페에 올린다.

사용법: python post_auction_articles.py [YYYYMMDD] [품목:무게 ...]  (항목 생략 시 환경변수 ITEM_GROUP 의 ITEMS_FIRST/ITEMS_SECOND, 기본 전체)
품목마다 BUBINS 의 청과 순서대로 하나씩 올린다.
제목: "[YYYY-MM-DD] 사과 10kg 가락시장 중앙청과 경매 결과"
"""
import sys
import time
from datetime import datetime
from pathlib import Path

from auction_analysis import analyze, to_html
from auction_chart import BUBINS, chart_path, default_items, fetch, fetch_previous, group_by_weight
from naver_auth import TokenError, get_access_token
from post_cafe_article import CLUB_ID, MENU_ID, post_article

POST_INTERVAL = 90  # 초
MAX_DIFF_LINES = 10  # 알림에 항목당 나열할 최대 가격대 수
OUTDIR = Path(__file__).parent / "output"
SUMMARY = OUTDIR / "summary.txt"  # 워크플로가 디스코드 알림 본문으로 쓰는 항목별 결과


def record(line):
    """항목별 결과를 출력하고 요약 파일에 바로 덧붙인다 (중간에 죽어도 지금까지의 결과가 남는다)."""
    print(line)
    with SUMMARY.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def record_diffs(label, prev_date, changed):
    """저장 데이터로 바꾼 경우, 어느 가격대 물량이 달랐는지 차이가 큰 순으로 기록한다."""
    record(f"🔁 {label}: 이전 영업일({prev_date}) 조회값이 저장 데이터와 달라 저장 데이터 사용")
    for price, current, saved in sorted(changed, key=lambda d: -abs(d[1] - d[2]))[:MAX_DIFF_LINES]:
        record(f"  • {price:,}원: 조회 {current:,} / 저장 {saved:,} (차이 {current - saved:+,})")
    if len(changed) > MAX_DIFF_LINES:
        record(f"  • 외 {len(changed) - MAX_DIFF_LINES}개 가격대")


def main():
    date = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime("%Y%m%d")
    pretty = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    OUTDIR.mkdir(exist_ok=True)
    SUMMARY.write_text("", encoding="utf-8")
    try:
        token = get_access_token()
    except TokenError as exc:
        record(f"❌ 네이버 토큰 오류: {exc}")
        sys.exit(2)

    items = [tuple(a.split(":", 1)) for a in sys.argv[2:]] or default_items()
    cache = {}  # (bubin, pummok) -> (오늘 groups, 이전 날짜, 이전 groups, diffs)
    failed = False
    targets = [(pummok, weight, bubin, name) for pummok, weight in items for bubin, name in BUBINS]
    for i, (pummok, weight, bubin, name) in enumerate(targets):
        if i:
            time.sleep(POST_INTERVAL)  # 연속 등록 제한 회피
        label = f"{name} {pummok} {weight}"
        if (bubin, pummok) not in cache:
            groups = group_by_weight(fetch(date, pummok, bubin), pummok)
            previous = fetch_previous(date, pummok, bubin) if groups else (None, {}, {})
            cache[bubin, pummok] = (groups, *previous)
        groups, prev_date, prev_groups, diffs = cache[bubin, pummok]
        if weight in diffs:
            record_diffs(label, prev_date, diffs[weight])
        image = chart_path(OUTDIR, date, name, pummok, weight)
        if not image.exists():
            if weight not in groups:  # auction_chart.py 가 데이터가 없어 그래프를 만들지 않은 경우
                record(f"⚠️ {label}: {pretty} 경매 데이터 없음, 건너뜀")
            else:
                record(f"⚠️ {label}: 그래프 파일 없음, 건너뜀")
            continue
        subject = f"[{pretty}] {pummok} {weight} 가락시장 {name} 경매 결과"
        content = f"{subject}<br><br>"
        try:
            content += to_html(analyze(pummok, weight, date, groups.get(weight, {}),
                                       prev_date, prev_groups.get(weight, {}), name))
        except Exception as exc:  # 분석 없는 글이 올라가지 않도록 건너뛴다
            record(f"❌ {label}: 분석 실패, 게시 건너뜀 ({exc})")
            failed = True
            continue
        res = post_article(token, CLUB_ID, MENU_ID, subject, content, [str(image)])
        print(subject, "->", res.status_code, res.text)
        if res.status_code == 200:
            record(f"✅ {label}: 게시 성공")
        else:
            record(f"❌ {label}: 게시 실패 (HTTP {res.status_code}) {res.text[:200]}")
        failed |= res.status_code != 200
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
