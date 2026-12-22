# HSK 3급 1분 상황별 중국어 회화 자동 발송

매주 **월·수·금 오전 9:00 (Asia/Seoul, KST)**에 HSK 3급 수준의 1분 분량(6~8턴) 실전 상황별 중국어 회화를 HTML/CSS → Playwright Chromium으로 **한 장의 세로 카드 이미지(가로 1080px, 세로 자동 조절)**로 렌더링해 텔레그램 봇으로 자동 발송합니다.

## 구성 파일
- `.github/workflows/hsk3-mwf.yml`: 매주 월·수·금 `0 0 * * 1,3,5` (UTC = KST 오전 9:00) 자동 실행 및 `history.json` 자동 커밋
- `run_hsk3.py`: 미발송 주제 자동 선택 → HTML/CSS 생성 → Playwright PNG 캡처 → 텔레그램 `sendPhoto` 발송 → `history.json` 업데이트
- `data/situations.json`: 여행 15개 + 일상 15개 = 총 30개 HSK 3급 실전 상황 회화 (여행/일상 교차 로테이션)
- `history.json`: 발송 완료 주제 ID(`sent_topic_ids`) 및 중복 발송 방지 기록
- `.env.example`: 로컬 환경변수 템플릿 (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `LLM_API_KEY`)

## 로컬 테스트 방법
```bash
pip install -r requirements.txt
playwright install chromium
python3 run_hsk3.py --dry-run
```
