#!/usr/bin/env python3
"""
HSK 3급 1분 상황별 중국어 회화 웹페이지 자동 업데이트 & 텔레그램 알림 발송기
- 매주 월·수·금 오전 9:00 (KST) 실행
- edge-tts로 남/여 2인 원어민 중국어 음성 MP3 생성 (문장별 + 핵심 표현별)
- docs/episodes.json 및 history.json 업데이트 -> GitHub Pages 자동 반영
- 텔레그램 Inline Button([🎧 오늘의 1분 중국어 열기]) 알림 전송
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "situations.json"
HISTORY_PATH = BASE_DIR / "history.json"
DOCS_DIR = BASE_DIR / "docs"
EPISODES_PATH = DOCS_DIR / "episodes.json"
AUDIO_DIR = DOCS_DIR / "audio"
ENV_PATH = BASE_DIR / ".env"
KST = timezone(timedelta(hours=9))

DEFAULT_SITE_URL = "https://lakers-la.github.io/hsk3-daily-conv/"
VOICE_SPEAKER_A = "zh-CN-YunxiNeural"     # 또렷한 원어민 남성
VOICE_SPEAKER_B = "zh-CN-XiaoxiaoNeural"  # 또렷한 원어민 여성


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
        "SITE_URL": os.environ.get("HSK3_SITE_URL", DEFAULT_SITE_URL).strip() or DEFAULT_SITE_URL,
    }


def save_gtts(text: str, out_mp3: Path) -> None:
    from gtts import gTTS

    tts = gTTS(text=text, lang="zh-CN", slow=False)
    tts.save(str(out_mp3))


async def generate_audio_files(episode: int, item: dict) -> tuple[list[str], list[str]]:
    ep_dir = AUDIO_DIR / f"ep-{episode:02d}"
    ep_dir.mkdir(parents=True, exist_ok=True)

    speakers: list[str] = []
    for t in item["dialogue"]:
        if t["speaker"] not in speakers:
            speakers.append(t["speaker"])

    use_edge = True
    try:
        import edge_tts
    except ImportError:
        edge_tts = None
        use_edge = False

    async def synth_one(text: str, voice: str, rate: str, out_mp3: Path) -> None:
        nonlocal use_edge
        if use_edge and edge_tts is not None:
            try:
                comm = edge_tts.Communicate(text, voice=voice, rate=rate)
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 200:
                    return
            except Exception as exc:
                print(f"[TTS] edge-tts unavailable ({exc}); switching to gTTS fallback.")
                use_edge = False
        save_gtts(text, out_mp3)

    turn_paths: list[str] = []
    for idx, turn in enumerate(item["dialogue"], start=1):
        voice = VOICE_SPEAKER_B if (len(speakers) > 1 and turn["speaker"] == speakers[1]) else VOICE_SPEAKER_A
        out_mp3 = ep_dir / f"turn-{idx}.mp3"
        await synth_one(turn["zh"], voice, "-8%", out_mp3)
        turn_paths.append(f"audio/ep-{episode:02d}/turn-{idx}.mp3")

    expr_paths: list[str] = []
    for idx, exp in enumerate(item["expressions"], start=1):
        out_mp3 = ep_dir / f"expr-{idx}.mp3"
        await synth_one(exp["hanzi"], VOICE_SPEAKER_B, "-10%", out_mp3)
        expr_paths.append(f"audio/ep-{episode:02d}/expr-{idx}.mp3")

    return turn_paths, expr_paths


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


def load_episodes() -> list[dict]:
    if EPISODES_PATH.exists():
        return json.loads(EPISODES_PATH.read_text(encoding="utf-8"))
    return []


def save_episodes(items: list[dict]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    EPISODES_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def telegram_send_message(token: str, body: dict) -> dict:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def build_episode_payload(episode: int, date_str: str, item: dict, turn_audio: list[str], expr_audio: list[str]) -> dict:
    return {
        "episode": episode,
        "date": date_str,
        "id": item["id"],
        "category": item["category"],
        "title_ko": item["title_ko"],
        "title_zh": item["title_zh"],
        "title_pinyin": item["title_pinyin"],
        "dialogue": [
            {
                "speaker": t["speaker"],
                "zh": t["zh"],
                "pinyin": t["pinyin"],
                "ko": t["ko"],
                "audio": turn_audio[i],
            }
            for i, t in enumerate(item["dialogue"])
        ],
        "expressions": [
            {
                "hanzi": e["hanzi"],
                "pinyin": e["pinyin"],
                "meaning": e["meaning"],
                "audio": expr_audio[i],
            }
            for i, e in enumerate(item["expressions"])
        ],
    }


def wait_for_pages_live(site_url: str, expected_ep: int, timeout_sec: int = 90) -> bool:
    check_url = site_url.rstrip("/") + f"/episodes.json?t={int(time.time())}"
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(check_url, timeout=10) as resp:
                eps = json.loads(resp.read().decode("utf-8"))
                if any(e.get("episode") == expected_ep for e in eps):
                    return True
        except Exception:
            pass
        time.sleep(5)
    return False


def send_episode_notification(token: str, chat_id: str, site_url: str, ep_data: dict, is_preview: bool = False) -> int:
    ep_num = ep_data["episode"]
    cat_icon = "✈️" if ep_data["category"] == "여행" else "☕"
    expr_summary = " · ".join(e["hanzi"] for e in ep_data["expressions"])
    prefix = "[테스트 미리보기 · HSK 3급 1분 중국어" if is_preview else "[HSK 3급 1분 중국어"
    ep_url = site_url.rstrip("/") + f"/?ep={ep_num}"

    text = (
        f"🇨🇳 {prefix} EP.{ep_num:02d}]\n"
        f"{cat_icon} {ep_data['category']} · {ep_data['title_ko']}\n"
        f"{ep_data['title_zh']} ({ep_data['title_pinyin']})\n\n"
        f"📌 핵심 표현: {expr_summary}\n"
        f"아래 버튼을 누르면 원어민 음성 ▶ 재생과 함께 바로 학습할 수 있어요."
    )

    body = {
        "chat_id": chat_id,
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": f"🎧 EP.{ep_num:02d} 1분 중국어 열기 (음성 재생)", "url": ep_url}]
            ]
        },
    }
    res = telegram_send_message(token, body)
    if not res.get("ok"):
        raise RuntimeError(f"Telegram sendMessage failed: {res}")
    return res["result"]["message_id"]


def main() -> None:
    parser = argparse.ArgumentParser(description="HSK 3급 1분 중국어 웹페이지 업데이트 및 텔레그램 알림")
    parser.add_argument("--topic-id", type=str, default=None, help="특정 주제 ID 강제 지정")
    parser.add_argument("--build-only", action="store_true", help="오디오 생성 및 docs/episodes.json, history.json만 업데이트")
    parser.add_argument("--notify-only", action="store_true", help="이미 빌드된 최신 회차 텔레그램 알림만 전송")
    parser.add_argument("--preview", action="store_true", help="history.json을 변경하지 않고 EP.01 미리보기 빌드")
    parser.add_argument("--wait-pages", action="store_true", help="텔레그램 알림 전 GitHub Pages 반영 대기")
    parser.add_argument("--force", action="store_true", help="오늘 이미 발송했더라도 강제 실행")
    args = parser.parse_args()

    config = get_runtime_config()
    token = config["TELEGRAM_BOT_TOKEN"]
    chat_id = config["TELEGRAM_CHAT_ID"]
    site_url = config["SITE_URL"]

    history = load_history()
    today_kst = datetime.now(KST).strftime("%Y-%m-%d")

    if args.notify_only:
        episodes = load_episodes()
        if not episodes:
            raise RuntimeError("No episodes found in docs/episodes.json")
        latest_ep = max(episodes, key=lambda e: e["episode"])
        if args.wait_pages:
            wait_for_pages_live(site_url, latest_ep["episode"], timeout_sec=75)

        errors = []
        for attempt in range(1, 3):
            try:
                if not token or not chat_id:
                    raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
                msg_id = send_episode_notification(token, chat_id, site_url, latest_ep, is_preview=args.preview)
                if not args.preview:
                    history["telegram_status"] = "sent"
                    history["telegram_message_id"] = msg_id
                    history["telegram_error_log"] = None
                    save_history(history)
                print(json.dumps({"episode": latest_ep["episode"], "telegram_status": "sent", "message_id": msg_id}, ensure_ascii=False))
                return
            except Exception as exc:
                errors.append(f"attempt {attempt}: {exc}")
                if attempt == 1:
                    time.sleep(2)
        if not args.preview:
            history["telegram_status"] = "failed"
            history["telegram_error_log"] = errors
            save_history(history)
        print(json.dumps({"telegram_status": "failed", "errors": errors}, ensure_ascii=False))
        sys.exit(1)

    if not args.preview and not args.force and history.get("last_sent_date") == today_kst:
        print(f"Already published on {today_kst}; skipping duplicate run.")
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
            notice = "🎉 [HSK 3급 1분 중국어] 준비된 30개 실전 상황 회화를 모두 완주했습니다!"
            print(notice)
            if not args.preview and token and chat_id:
                telegram_send_message(token, {"chat_id": chat_id, "text": notice})
            return

    next_ep = 1 if args.preview else int(history.get("episode", 0)) + 1
    turn_audio, expr_audio = asyncio.run(generate_audio_files(next_ep, selected))
    ep_payload = build_episode_payload(next_ep, today_kst, selected, turn_audio, expr_audio)

    episodes = [e for e in load_episodes() if e.get("episode") != next_ep]
    episodes.append(ep_payload)
    episodes.sort(key=lambda e: e["episode"])
    save_episodes(episodes)
    print(f"BUILT WEB EP.{next_ep:02d}: {selected['title_ko']} ({len(turn_audio)} turns + {len(expr_audio)} expr MP3s)")

    if args.preview:
        return

    history["episode"] = next_ep
    if selected["id"] not in history["sent_topic_ids"]:
        history["sent_topic_ids"].append(selected["id"])
    history["last_sent_date"] = today_kst
    history["telegram_status"] = "pending"
    history.setdefault("records", []).append(
        {
            "episode": next_ep,
            "date": today_kst,
            "topic_id": selected["id"],
            "category": selected["category"],
            "title_ko": selected["title_ko"],
            "title_zh": selected["title_zh"],
        }
    )
    save_history(history)

    if args.build_only:
        return

    msg_id = send_episode_notification(token, chat_id, site_url, ep_payload)
    history["telegram_status"] = "sent"
    history["telegram_message_id"] = msg_id
    save_history(history)
    print(json.dumps({"episode": next_ep, "telegram_status": "sent", "message_id": msg_id}, ensure_ascii=False))


if __name__ == "__main__":
    main()
