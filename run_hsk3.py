#!/usr/bin/env python3
"""
HSK 3급 1분 상황별 중국어 회화 웹페이지 자동 업데이트기
- 매주 월·수·금 오전 9:00 (KST) 실행
- edge-tts로 남/여 2인 원어민 중국어 음성 MP3 생성 (장애 시 gTTS 자동 폴백)
- docs/episodes.json 및 history.json 업데이트 -> GitHub Pages 자동 반영
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "situations.json"
HISTORY_PATH = BASE_DIR / "history.json"
DOCS_DIR = BASE_DIR / "docs"
EPISODES_PATH = DOCS_DIR / "episodes.json"
AUDIO_DIR = DOCS_DIR / "audio"
KST = timezone(timedelta(hours=9))

VOICE_SPEAKER_A = "zh-CN-YunxiNeural"     # 또렷한 원어민 남성
VOICE_SPEAKER_B = "zh-CN-XiaoxiaoNeural"  # 또렷한 원어민 여성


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
        "last_published_date": None,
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


def main() -> None:
    parser = argparse.ArgumentParser(description="HSK 3급 1분 중국어 웹페이지 자동 업데이트")
    parser.add_argument("--topic-id", type=str, default=None, help="특정 주제 ID 강제 지정")
    parser.add_argument("--preview", action="store_true", help="history.json을 변경하지 않고 EP.01 미리보기 빌드")
    parser.add_argument("--force", action="store_true", help="오늘 이미 발행했더라도 강제 실행")
    args = parser.parse_args()

    history = load_history()
    today_kst = datetime.now(KST).strftime("%Y-%m-%d")

    if not args.preview and not args.force and history.get("last_published_date") == today_kst:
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
            print("🎉 준비된 30개 실전 상황 회화를 모두 발행 완료했습니다!")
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
    history["last_published_date"] = today_kst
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
    print(f"UPDATED history.json -> EP.{next_ep:02d} ({selected['id']})")


if __name__ == "__main__":
    main()
