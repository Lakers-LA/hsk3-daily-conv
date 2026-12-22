#!/usr/bin/env python3
"""
1분 상황별 중국어 회화(초급/중급/고급) 웹페이지 자동 업데이트기
- 매주 월·수·금 오전 9:00 (KST) 실행
- 같은 실전 상황을 초급(HSK 3급) · 중급(HSK 4~5급) · 고급(HSK 6급) 3단계로 발행
- edge-tts로 남/여 2인 원어민 중국어 음성 MP3 병렬 생성 (장애 시 gTTS 자동 폴백)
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
LEVEL_KEYS = ("beginner", "intermediate", "advanced")
LEVEL_RATES = {
    "beginner": ("-10%", "-12%"),
    "intermediate": ("-5%", "-8%"),
    "advanced": ("+0%", "-4%"),
}


def save_gtts(text: str, out_mp3: Path) -> None:
    from gtts import gTTS

    tts = gTTS(text=text, lang="zh-CN", slow=False)
    tts.save(str(out_mp3))


async def generate_all_level_audio(episode: int, item: dict) -> dict[str, tuple[list[str], list[str]]]:
    use_edge = True
    try:
        import edge_tts
    except ImportError:
        edge_tts = None
        use_edge = False

    sem = asyncio.Semaphore(4)

    async def synth_one(text: str, voice: str, rate: str, out_mp3: Path) -> None:
        nonlocal use_edge
        async with sem:
            if use_edge and edge_tts is not None:
                try:
                    comm = edge_tts.Communicate(text, voice=voice, rate=rate)
                    await comm.save(str(out_mp3))
                    if out_mp3.exists() and out_mp3.stat().st_size > 200:
                        return
                except Exception as exc:
                    print(f"[TTS] edge-tts unavailable ({exc}); switching to gTTS fallback.")
                    use_edge = False
            await asyncio.to_thread(save_gtts, text, out_mp3)

    results: dict[str, tuple[list[str], list[str]]] = {}
    tasks = []

    for lvl in LEVEL_KEYS:
        blk = item["levels"][lvl]
        lvl_dir = AUDIO_DIR / f"ep-{episode:02d}" / lvl
        lvl_dir.mkdir(parents=True, exist_ok=True)
        turn_rate, expr_rate = LEVEL_RATES[lvl]

        speakers: list[str] = []
        for t in blk["dialogue"]:
            if t["speaker"] not in speakers:
                speakers.append(t["speaker"])

        turn_paths: list[str] = []
        for idx, turn in enumerate(blk["dialogue"], start=1):
            voice = VOICE_SPEAKER_B if (len(speakers) > 1 and turn["speaker"] == speakers[1]) else VOICE_SPEAKER_A
            out_mp3 = lvl_dir / f"turn-{idx}.mp3"
            rel = f"audio/ep-{episode:02d}/{lvl}/turn-{idx}.mp3"
            turn_paths.append(rel)
            tasks.append(synth_one(turn["zh"], voice, turn_rate, out_mp3))

        expr_paths: list[str] = []
        for idx, exp in enumerate(blk["expressions"], start=1):
            out_mp3 = lvl_dir / f"expr-{idx}.mp3"
            rel = f"audio/ep-{episode:02d}/{lvl}/expr-{idx}.mp3"
            expr_paths.append(rel)
            tasks.append(synth_one(exp["hanzi"], VOICE_SPEAKER_B, expr_rate, out_mp3))

        results[lvl] = (turn_paths, expr_paths)

    await asyncio.gather(*tasks)
    return results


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


def build_episode_payload(
    episode: int,
    date_str: str,
    item: dict,
    audio_by_level: dict[str, tuple[list[str], list[str]]],
) -> dict:
    levels_payload = {}
    for lvl in LEVEL_KEYS:
        blk = item["levels"][lvl]
        turn_audio, expr_audio = audio_by_level[lvl]
        levels_payload[lvl] = {
            "label": blk["label"],
            "badge": blk["badge"],
            "dialogue": [
                {
                    "speaker": t["speaker"],
                    "zh": t["zh"],
                    "pinyin": t["pinyin"],
                    "ko": t["ko"],
                    "audio": turn_audio[i],
                }
                for i, t in enumerate(blk["dialogue"])
            ],
            "expressions": [
                {
                    "hanzi": e["hanzi"],
                    "pinyin": e["pinyin"],
                    "meaning": e["meaning"],
                    "audio": expr_audio[i],
                }
                for i, e in enumerate(blk["expressions"])
            ],
        }

    return {
        "episode": episode,
        "date": date_str,
        "id": item["id"],
        "category": item["category"],
        "title_ko": item["title_ko"],
        "title_zh": item["title_zh"],
        "title_pinyin": item["title_pinyin"],
        "levels": levels_payload,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="1분 중국어(초급/중급/고급) 웹페이지 자동 업데이트")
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
    audio_by_level = asyncio.run(generate_all_level_audio(next_ep, selected))
    ep_payload = build_episode_payload(next_ep, today_kst, selected, audio_by_level)

    episodes = [e for e in load_episodes() if e.get("episode") != next_ep]
    episodes.append(ep_payload)
    episodes.sort(key=lambda e: e["episode"])
    save_episodes(episodes)
    total_mp3 = sum(len(t) + len(e) for t, e in audio_by_level.values())
    print(f"BUILT WEB EP.{next_ep:02d}: {selected['title_ko']} (3 levels, {total_mp3} MP3s)")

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
