#!/usr/bin/env python3
"""
HSK 3급 1분 상황별 중국어 회화 카드 생성 및 텔레그램 자동 발송기
- 매주 월·수·금 오전 9:00 (KST) 실행
- HTML/CSS 템플릿 -> Playwright Chromium 캡처 (가로 1080px, 세로 내용 맞춤 자동 조절 PNG 1장)
- history.json으로 발송 완료 주제 중복 방지
- 민감 정보는 코드에 하드코딩하지 않고 .env 또는 실행 환경변수에서 로드
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "situations.json"
HISTORY_PATH = BASE_DIR / "history.json"
OUTPUT_DIR = BASE_DIR / "output"
ENV_PATH = BASE_DIR / ".env"
KST = timezone(timedelta(hours=9))


def load_dotenv(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and not os.environ.get(key):
            os.environ[key] = value


def get_runtime_config() -> dict[str, str]:
    load_dotenv()
    return {
        "TELEGRAM_BOT_TOKEN": os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
        "TELEGRAM_CHAT_ID": os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
        "LLM_API_KEY": os.environ.get("LLM_API_KEY", "").strip(),
    }


def render_html(episode: int, item: dict) -> str:
    category = html.escape(item["category"])
    title_ko = html.escape(item["title_ko"])
    title_zh = html.escape(item["title_zh"])
    title_py = html.escape(item["title_pinyin"])
    cat_cls = "cat-travel" if item["category"] == "여행" else "cat-daily"

    # 화자별 좌/우 스타일 구분 (첫 등장 화자=A, 두 번째 화자=B)
    speakers_order: list[str] = []
    for turn in item["dialogue"]:
        sp = turn["speaker"]
        if sp not in speakers_order:
            speakers_order.append(sp)

    dialogue_html = []
    translation_html = []
    for idx, turn in enumerate(item["dialogue"], start=1):
        sp = turn["speaker"]
        is_right = len(speakers_order) > 1 and sp == speakers_order[1]
        side_cls = "turn-right" if is_right else "turn-left"
        badge_cls = "sp-badge-b" if is_right else "sp-badge-a"

        dialogue_html.append(
            f"""
            <div class="turn {side_cls}">
              <div class="turn-meta">
                <span class="sp-badge {badge_cls}">{html.escape(sp)}</span>
              </div>
              <div class="bubble {side_cls}">
                <div class="zh-line">{html.escape(turn['zh'])}</div>
                <div class="py-line">{html.escape(turn['pinyin'])}</div>
              </div>
            </div>
            """
        )

        translation_html.append(
            f"""
            <div class="tr-row">
              <span class="tr-speaker {badge_cls}">{html.escape(sp)}</span>
              <span class="tr-text">{html.escape(turn['ko'])}</span>
            </div>
            """
        )

    expr_html = []
    for idx, exp in enumerate(item["expressions"], start=1):
        expr_html.append(
            f"""
            <div class="expr-card">
              <div class="expr-top">
                <span class="expr-num">{idx}</span>
                <span class="expr-zh">{html.escape(exp['hanzi'])}</span>
                <span class="expr-py">{html.escape(exp['pinyin'])}</span>
                <span class="expr-meaning">{html.escape(exp['meaning'])}</span>
              </div>
              <div class="expr-tip">
                <span class="tip-badge">발음·읽기 팁</span>
                <span class="tip-text">{html.escape(exp['tip'])}</span>
              </div>
            </div>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="zh-Hans">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1080" />
<title>HSK 3급 1분 중국어 EP.{episode:02d} - {title_ko}</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&family=Noto+Sans+SC:wght@400;500;700;900&family=Noto+Sans:wght@400;600;700&display=swap" rel="stylesheet" />
<style>
  :root {{
    --bg: #F6F4EE;
    --ink: #1D2939;
    --ink-soft: #475467;
    --muted: #667085;
    --white: #FFFFFF;
    --border: #DCE2E8;
    --accent-red: #C64734;
    --accent-red-bg: #FDF1EE;
    --accent-teal: #1F6F6B;
    --accent-teal-bg: #EAF5F3;
    --accent-gold-bg: #FFF9EB;
    --accent-gold-border: #F2D794;
  }}

  * {{ box-sizing: border-box; margin: 0; padding: 0; }}

  html, body {{
    width: 1080px;
    background: var(--bg);
    color: var(--ink);
    font-family: "Noto Sans", "Noto Sans KR", "Noto Sans CJK KR", "AppleSDGothicNeo", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}

  .canvas {{
    width: 1080px;
    padding: 28px 38px 30px 38px;
    background: var(--bg);
    display: flex;
    flex-direction: column;
    gap: 20px;
  }}

  /* Header Banner */
  .header-card {{
    background: var(--ink);
    color: var(--white);
    border-radius: 20px;
    padding: 24px 30px;
    position: relative;
    overflow: hidden;
  }}

  .header-card::after {{
    content: "";
    position: absolute;
    right: -40px;
    top: -40px;
    width: 220px;
    height: 220px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.05);
  }}

  .header-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 11px;
  }}

  .badges {{
    display: flex;
    align-items: center;
    gap: 10px;
  }}

  .level-pill {{
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.25);
    color: #F9FAFB;
    font-size: 18px;
    font-weight: 700;
    padding: 6px 15px;
    border-radius: 999px;
  }}

  .cat-pill {{
    font-size: 18px;
    font-weight: 800;
    padding: 6px 16px;
    border-radius: 999px;
  }}
  .cat-travel {{ background: #E3644B; color: #FFFFFF; }}
  .cat-daily {{ background: #2D8A85; color: #FFFFFF; }}

  .ep-tag {{
    font-size: 19px;
    font-weight: 700;
    color: #CBD5E1;
    letter-spacing: 0.05em;
  }}

  .title-ko {{
    font-size: 36px;
    font-weight: 800;
    line-height: 1.22;
    letter-spacing: -0.02em;
    margin-bottom: 7px;
  }}

  .title-zh-row {{
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 12px;
  }}

  .title-zh {{
    font-family: "Noto Sans SC", "Noto Sans CJK SC", "PingFang SC", "Hiragino Sans GB", sans-serif;
    font-size: 29px;
    font-weight: 700;
    color: #F8D482;
  }}

  .title-py {{
    font-family: "Noto Sans", "DejaVu Sans", "Helvetica Neue", sans-serif;
    font-size: 20px;
    font-weight: 500;
    color: #D0D9E4;
  }}

  /* Section Box */
  .section-box {{
    background: var(--white);
    border: 1.5px solid var(--border);
    border-radius: 18px;
    padding: 20px 26px 22px 26px;
  }}

  .section-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 12px;
    margin-bottom: 14px;
    border-bottom: 2px solid #EEF1F4;
  }}

  .section-title {{
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 22px;
    font-weight: 800;
    color: var(--ink);
  }}

  .sec-dot {{
    width: 11px;
    height: 26px;
    border-radius: 6px;
    display: inline-block;
  }}
  .dot-conv {{ background: var(--accent-red); }}
  .dot-ko {{ background: var(--accent-teal); }}
  .dot-expr {{ background: #D99B26; }}

  .section-sub {{
    font-size: 17px;
    font-weight: 600;
    color: var(--muted);
  }}

  /* Dialogue Area */
  .dialogue-list {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}

  .turn {{
    display: flex;
    flex-direction: column;
    gap: 4px;
    max-width: 93%;
  }}

  .turn-left {{ align-self: flex-start; }}
  .turn-right {{ align-self: flex-end; align-items: flex-end; }}

  .sp-badge {{
    display: inline-block;
    font-size: 15px;
    font-weight: 800;
    padding: 3px 10px;
    border-radius: 7px;
  }}
  .sp-badge-a {{ background: var(--accent-red-bg); color: var(--accent-red); }}
  .sp-badge-b {{ background: var(--accent-teal-bg); color: var(--accent-teal); }}

  .bubble {{
    padding: 13px 18px;
    border-radius: 14px;
    border: 1.5px solid #E5E9EF;
  }}

  .bubble.turn-left {{
    background: #FCFBF8;
    border-top-left-radius: 4px;
  }}

  .bubble.turn-right {{
    background: #F2F8F7;
    border-color: #CEE3DF;
    border-top-right-radius: 4px;
  }}

  .zh-line {{
    font-family: "Noto Sans SC", "Noto Sans CJK SC", "PingFang SC", "Hiragino Sans GB", sans-serif;
    font-size: 28px;
    font-weight: 700;
    line-height: 1.35;
    color: var(--ink);
    margin-bottom: 4px;
  }}

  .py-line {{
    font-family: "Noto Sans", "DejaVu Sans", "Helvetica Neue", sans-serif;
    font-size: 19px;
    font-weight: 500;
    line-height: 1.38;
    color: #475467;
    letter-spacing: 0.01em;
  }}

  /* Korean Translation Area */
  .tr-list {{
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}

  .tr-row {{
    display: flex;
    align-items: flex-start;
    gap: 12px;
    padding: 7px 12px;
    background: #F9FAFB;
    border-radius: 10px;
  }}

  .tr-speaker {{
    font-size: 15px;
    font-weight: 800;
    padding: 3px 10px;
    border-radius: 6px;
    flex-shrink: 0;
    min-width: 70px;
    text-align: center;
  }}

  .tr-text {{
    font-size: 19.5px;
    font-weight: 500;
    line-height: 1.44;
    color: #273444;
    word-break: keep-all;
  }}

  /* Key Expressions Box */
  .expr-box {{
    background: var(--accent-gold-bg);
    border: 1.8px solid var(--accent-gold-border);
  }}

  .expr-box .section-header {{
    border-bottom-color: #EFE0B8;
  }}

  .expr-list {{
    display: flex;
    flex-direction: column;
    gap: 11px;
  }}

  .expr-card {{
    background: var(--white);
    border: 1.2px solid #EBD8A7;
    border-radius: 12px;
    padding: 13px 18px;
    display: flex;
    flex-direction: column;
    gap: 7px;
  }}

  .expr-top {{
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 10px;
  }}

  .expr-num {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 25px;
    height: 25px;
    border-radius: 50%;
    background: var(--ink);
    color: var(--white);
    font-size: 14.5px;
    font-weight: 800;
    flex-shrink: 0;
  }}

  .expr-zh {{
    font-family: "Noto Sans SC", "Noto Sans CJK SC", "PingFang SC", "Hiragino Sans GB", sans-serif;
    font-size: 25px;
    font-weight: 800;
    color: var(--ink);
  }}

  .expr-py {{
    font-family: "Noto Sans", "DejaVu Sans", "Helvetica Neue", sans-serif;
    font-size: 19px;
    font-weight: 600;
    color: var(--accent-red);
  }}

  .expr-meaning {{
    font-size: 20px;
    font-weight: 700;
    color: var(--ink-soft);
    margin-left: auto;
  }}

  .expr-tip {{
    display: flex;
    align-items: flex-start;
    gap: 9px;
    padding-top: 7px;
    border-top: 1px dashed #E5D9BA;
  }}

  .tip-badge {{
    background: #F4EFE1;
    color: #7A5612;
    font-size: 14px;
    font-weight: 800;
    padding: 2.5px 9px;
    border-radius: 6px;
    flex-shrink: 0;
  }}

  .tip-text {{
    font-size: 17.5px;
    font-weight: 500;
    line-height: 1.42;
    color: #3E4C5E;
    word-break: keep-all;
  }}

  /* Footer */
  .footer {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 4px 6px 0 6px;
    font-size: 16px;
    font-weight: 600;
    color: var(--muted);
  }}
</style>
</head>
<body>
  <main class="canvas" id="card-root">
    <header class="header-card">
      <div class="header-top">
        <div class="badges">
          <span class="cat-pill {cat_cls}">{category}</span>
          <span class="level-pill">HSK 3급 · 1분 실전 회화</span>
        </div>
        <span class="ep-tag">EP.{episode:02d}</span>
      </div>
      <h1 class="title-ko">{title_ko}</h1>
      <div class="title-zh-row">
        <span class="title-zh">{title_zh}</span>
        <span class="title-py">{title_py}</span>
      </div>
    </header>

    <section class="section-box">
      <div class="section-header">
        <h2 class="section-title"><span class="sec-dot dot-conv"></span>실전 회화</h2>
        <span class="section-sub">소리 내어 1분간 또박또박 읽어 보세요</span>
      </div>
      <div class="dialogue-list">
        {"".join(dialogue_html)}
      </div>
    </section>

    <section class="section-box">
      <div class="section-header">
        <h2 class="section-title"><span class="sec-dot dot-ko"></span>한국어 해석</h2>
        <span class="section-sub">대화 흐름 확인</span>
      </div>
      <div class="tr-list">
        {"".join(translation_html)}
      </div>
    </section>

    <section class="section-box expr-box">
      <div class="section-header">
        <h2 class="section-title"><span class="sec-dot dot-expr"></span>핵심 표현 &amp; 발음 팁</h2>
        <span class="section-sub">꼭 기억할 표현 {len(item['expressions'])}가지</span>
      </div>
      <div class="expr-list">
        {"".join(expr_html)}
      </div>
    </section>

    <footer class="footer">
      <span>매주 월 · 수 · 금 오전 9시 | HSK 3급 1분 중국어</span>
      <span>#중국어회화 #{category}</span>
    </footer>
  </main>
</body>
</html>
"""


def render_png_from_html(html_path: Path, png_path: Path) -> None:
    """Playwright Chromium으로 가로 1080px, 세로 내용 맞춤 자동 높이(locator) 캡처"""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception:
                mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
                if not mac_chrome.exists():
                    raise
                browser = p.chromium.launch(executable_path=str(mac_chrome))
            page = browser.new_page(viewport={"width": 1080, "height": 1600}, device_scale_factor=1)
            page.goto(html_path.as_uri(), wait_until="networkidle")
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            locator = page.locator("#card-root")
            locator.screenshot(path=str(png_path))
            browser.close()
        return
    except ImportError:
        pass

    # Fallback: Chrome headless CLI (Playwright 미설치 환경)
    chrome_candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ]
    chrome_bin = next((c for c in chrome_candidates if c and Path(c).exists()), None)
    if not chrome_bin:
        raise RuntimeError("Playwright or Chrome/Chromium binary is required to render PNG.")
    cmd = [
        chrome_bin,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--virtual-time-budget=2000",
        "--user-data-dir=/tmp/chrome-hsk3-profile",
        "--window-size=1080,2600",
        f"--screenshot={png_path}",
        html_path.as_uri(),
    ]
    subprocess.run(cmd, check=True, timeout=25)


def build_multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = f"----HSK3Bot{uuid.uuid4().hex}"
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")
    for name, filepath in files.items():
        p = Path(filepath)
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"; filename="{p.name}"\r\n'.encode())
        body.extend(b"Content-Type: image/png\r\n\r\n")
        body.extend(p.read_bytes())
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def telegram_send_photo(token: str, chat_id: str, png_path: Path, caption: str) -> dict:
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    payload, content_type = build_multipart(
        {"chat_id": chat_id, "caption": caption},
        {"photo": png_path},
    )
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": content_type}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def telegram_send_message(token: str, chat_id: str, text: str) -> dict:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    req = urllib.request.Request(
        url,
        data=json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_history() -> dict:
    if HISTORY_PATH.exists():
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    return {
        "episode": 0,
        "sent_topic_ids": [],
        "last_sent_date": None,
        "telegram_status": "pending",
        "telegram_message_id": None,
        "telegram_error_log": None,
        "records": [],
    }


def save_history(state: dict) -> None:
    state["updated_at"] = datetime.now(KST).isoformat()
    HISTORY_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="HSK 3급 1분 중국어 회화 카드 생성 및 발송")
    parser.add_argument("--topic-id", type=str, default=None, help="특정 주제 ID 강제 선택")
    parser.add_argument("--dry-run", action="store_true", help="이미지만 생성하고 history/텔레그램 전송 생략")
    parser.add_argument("--force", action="store_true", help="오늘 이미 발송했더라도 강제 재발송")
    args = parser.parse_args()

    config = get_runtime_config()
    token = config["TELEGRAM_BOT_TOKEN"]
    chat_id = config["TELEGRAM_CHAT_ID"]
    _llm_api_key = config["LLM_API_KEY"]

    history = load_history()
    today_kst = datetime.now(KST).strftime("%Y-%m-%d")

    if not args.dry_run and not args.force and history.get("last_sent_date") == today_kst:
        print(f"Already sent on {today_kst}; skipping duplicate send.")
        return

    situations = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    sent_ids = set(history.get("sent_topic_ids", []))

    if args.topic_id:
        selected = next((s for s in situations if s["id"] == args.topic_id), None)
        if not selected:
            raise RuntimeError(f"Topic ID not found: {args.topic_id}")
    else:
        selected = next((s for s in situations if s["id"] not in sent_ids), None)
        if not selected:
            notice = "🎉 [HSK 3급 1분 중국어] 준비된 30개 실전 상황 회화를 모두 완주했습니다! 새 시즌 주제를 추가해 주세요."
            print(notice)
            if not args.dry_run and token and chat_id:
                telegram_send_message(token, chat_id, notice)
            return

    next_ep = int(history.get("episode", 0)) + 1
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    html_path = OUTPUT_DIR / f"ep-{next_ep:02d}-{selected['id']}.html"
    png_path = OUTPUT_DIR / f"ep-{next_ep:02d}-{selected['id']}.png"

    html_path.write_text(render_html(next_ep, selected), encoding="utf-8")
    render_png_from_html(html_path, png_path)
    print(f"RENDERED: {png_path} ({png_path.stat().st_size} bytes)")

    if args.dry_run:
        return

    caption = (
        f"[HSK 3급 1분 중국어 EP.{next_ep:02d}] "
        f"{selected['category']} · {selected['title_ko']}\n"
        f"{selected['title_zh']} ({selected['title_pinyin']})"
    )

    errors = []
    for attempt in range(1, 3):
        try:
            if not token or not chat_id:
                raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
            res = telegram_send_photo(token, chat_id, png_path, caption)
            if not res.get("ok"):
                raise RuntimeError(f"sendPhoto failed: {res}")
            msg_id = res["result"]["message_id"]
            history["episode"] = next_ep
            if selected["id"] not in history["sent_topic_ids"]:
                history["sent_topic_ids"].append(selected["id"])
            history["last_sent_date"] = today_kst
            history["telegram_status"] = "sent"
            history["telegram_message_id"] = msg_id
            history["telegram_error_log"] = None
            history.setdefault("records", []).append(
                {
                    "episode": next_ep,
                    "date": today_kst,
                    "topic_id": selected["id"],
                    "category": selected["category"],
                    "title_ko": selected["title_ko"],
                    "title_zh": selected["title_zh"],
                    "message_id": msg_id,
                }
            )
            save_history(history)
            print(json.dumps({"episode": next_ep, "topic_id": selected["id"], "telegram_status": "sent", "message_id": msg_id}, ensure_ascii=False))
            return
        except Exception as exc:
            errors.append(f"attempt {attempt}: {exc}")
            if attempt == 1:
                time.sleep(2)

    history["telegram_status"] = "failed"
    history["telegram_error_log"] = errors
    save_history(history)
    print(json.dumps({"telegram_status": "failed", "errors": errors}, ensure_ascii=False))
    sys.exit(1)


if __name__ == "__main__":
    main()
