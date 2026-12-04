# 코스트코 이번 주 할인

코스트코 코리아 온라인몰 '스페셜 할인' 목록을 매일 09:00(KST)에 수집해 카테고리별로 보여주는 페이지.

- `scripts/fetch.py` — 할인 상품 수집·분류 → `docs/data.json` (표준 라이브러리만 사용)
- `docs/index.html` — GitHub Pages로 공개되는 웹페이지
- `.github/workflows/update.yml` — 매일 실행, 바뀐 게 있으면 커밋

## 분류 방식
1. 할인 페이지 상단의 주차별 탭(`SPO-FY..P..W..-Food` 등). 코드가 매주 바뀌므로 실행 때마다 페이지에서 찾는다.
2. 탭에 없는 상품은 일반 카테고리 코드(`cos_N.x.x`)의 대분류로 보충.
3. 그래도 없으면 '기타'.

처음 보인 날로부터 7일간 `NEW`로 표시한다.

## 수동 실행
Actions 탭 → Update Costco deals → Run workflow

## 주의
비공식 내부 API를 사용하므로 사이트 구조가 바뀌면 동작이 멈출 수 있다.
GitHub Actions(해외 IP)에서 요청이 차단되면 self-hosted runner로 바꿔 `runs-on: self-hosted` 로 돌린다.
