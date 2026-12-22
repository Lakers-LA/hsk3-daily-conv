#!/usr/bin/env python3
"""
HSK 3급 상황별 회화 데이터 검증 및 병합 스크립트
- 배치 검증: python3 validate_situations.py data/batch_travel.json 15
- 병합 검증: python3 validate_situations.py --merge
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASE_DIR = Path("/Users/sfcjihun/.gemini/antigravity/scratch/hsk3-daily-conv")
DATA_DIR = BASE_DIR / "data"
OUT_PATH = DATA_DIR / "situations.json"
TONE_RE = re.compile(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜĀÁǍÀĒÉĚÈĪÍǏÌŌÓǑÒ]")
ZH_RE = re.compile(r"[\u4e00-\u9fff]")


def validate_items(items: list[dict], expected_count: int | None = None) -> list[str]:
    errors = []
    if expected_count is not None and len(items) != expected_count:
        errors.append(f"Expected {expected_count} items, got {len(items)}")

    seen_ids = set()
    seen_titles = set()
    for i, item in enumerate(items, start=1):
        prefix = f"Item[{i}] ({item.get('id', '?')})"
        tid = item.get("id", "")
        if not tid or tid in seen_ids:
            errors.append(f"{prefix}: missing or duplicate id")
        seen_ids.add(tid)

        tko = item.get("title_ko", "")
        if not tko or tko in seen_titles:
            errors.append(f"{prefix}: missing or duplicate title_ko")
        seen_titles.add(tko)

        if item.get("category") not in ("여행", "일상"):
            errors.append(f"{prefix}: invalid category {item.get('category')}")
        if not ZH_RE.search(item.get("title_zh", "")):
            errors.append(f"{prefix}: title_zh missing Chinese characters")
        if not TONE_RE.search(item.get("title_pinyin", "")):
            errors.append(f"{prefix}: title_pinyin missing tone marks")

        dialogue = item.get("dialogue", [])
        if not (6 <= len(dialogue) <= 8):
            errors.append(f"{prefix}: dialogue must have 6..8 turns, got {len(dialogue)}")
        for ti, turn in enumerate(dialogue, start=1):
            for k in ("speaker", "zh", "pinyin", "ko"):
                if not isinstance(turn.get(k), str) or not turn[k].strip():
                    errors.append(f"{prefix}: turn {ti} missing {k}")
            if not ZH_RE.search(turn.get("zh", "")):
                errors.append(f"{prefix}: turn {ti} zh has no Chinese chars")
            if not TONE_RE.search(turn.get("pinyin", "")):
                errors.append(f"{prefix}: turn {ti} pinyin missing tone marks: {turn.get('pinyin')}")

        exprs = item.get("expressions", [])
        if not (3 <= len(exprs) <= 4):
            errors.append(f"{prefix}: expressions must have 3..4 items, got {len(exprs)}")
        for ei, exp in enumerate(exprs, start=1):
            for k in ("hanzi", "pinyin", "meaning", "tip"):
                if not isinstance(exp.get(k), str) or not exp[k].strip():
                    errors.append(f"{prefix}: expr {ei} missing {k}")
            if not ZH_RE.search(exp.get("hanzi", "")):
                errors.append(f"{prefix}: expr {ei} hanzi missing Chinese chars")
            if not TONE_RE.search(exp.get("pinyin", "")):
                errors.append(f"{prefix}: expr {ei} pinyin missing tone marks")

    return errors


def main():
    if "--merge" in sys.argv:
        travel = json.loads((DATA_DIR / "batch_travel.json").read_text(encoding="utf-8"))
        daily = json.loads((DATA_DIR / "batch_daily.json").read_text(encoding="utf-8"))
        # Interleave 여행 / 일상 alternately so every week feels fresh!
        merged = []
        for t, d in zip(travel, daily):
            merged.append(t)
            merged.append(d)
        errors = validate_items(merged, expected_count=30)
        if errors:
            print(f"VALIDATION FAILED ({len(errors)} errors):")
            for e in errors[:30]:
                print(" -", e)
            sys.exit(1)
        OUT_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"MERGED & VALIDATED OK: {len(merged)} situations (여행/일상 교차) -> {OUT_PATH}")
        return

    path = Path(sys.argv[1])
    exp_cnt = int(sys.argv[2]) if len(sys.argv) > 2 else None
    items = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_items(items, expected_count=exp_cnt)
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} errors):")
        for e in errors[:30]:
            print(" -", e)
        sys.exit(1)
    print(f"BATCH OK: {path.name} ({len(items)} situations)")


if __name__ == "__main__":
    main()
