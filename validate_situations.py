#!/usr/bin/env python3
"""
HSK 3단계(초급/중급/고급) 상황별 회화 데이터 검증 및 병합 스크립트
- 파트 검증: python3 validate_situations.py data/levels_part_1.json 10
- 병합 검증: python3 validate_situations.py --merge-levels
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
NUM_TONE_RE = re.compile(r"[a-zA-Z][1-5]\b")

LEVEL_META = {
    "beginner": ("초급", "HSK 3급"),
    "intermediate": ("중급", "HSK 4~5급"),
    "advanced": ("고급", "HSK 6급"),
}


def validate_level_block(prefix: str, lvl_key: str, blk: dict) -> list[str]:
    errs = []
    dialogue = blk.get("dialogue", [])
    if not (6 <= len(dialogue) <= 8):
        errs.append(f"{prefix}.{lvl_key}: dialogue must have 6..8 turns, got {len(dialogue)}")
    for ti, turn in enumerate(dialogue, start=1):
        for k in ("speaker", "zh", "pinyin", "ko"):
            if not isinstance(turn.get(k), str) or not turn[k].strip():
                errs.append(f"{prefix}.{lvl_key}: turn {ti} missing {k}")
        if not ZH_RE.search(turn.get("zh", "")):
            errs.append(f"{prefix}.{lvl_key}: turn {ti} zh missing Chinese")
        py = turn.get("pinyin", "")
        if not TONE_RE.search(py):
            errs.append(f"{prefix}.{lvl_key}: turn {ti} pinyin missing tone marks")
        if NUM_TONE_RE.search(py):
            errs.append(f"{prefix}.{lvl_key}: turn {ti} pinyin has numeric tone: {py}")

    exprs = blk.get("expressions", [])
    if not (3 <= len(exprs) <= 4):
        errs.append(f"{prefix}.{lvl_key}: expressions must have 3..4 items, got {len(exprs)}")
    for ei, exp in enumerate(exprs, start=1):
        for k in ("hanzi", "pinyin", "meaning"):
            if not isinstance(exp.get(k), str) or not exp[k].strip():
                errs.append(f"{prefix}.{lvl_key}: expr {ei} missing {k}")
        if "tip" in exp:
            errs.append(f"{prefix}.{lvl_key}: expr {ei} should not contain tip")
        if not ZH_RE.search(exp.get("hanzi", "")):
            errs.append(f"{prefix}.{lvl_key}: expr {ei} hanzi missing Chinese")
        if not TONE_RE.search(exp.get("pinyin", "")):
            errs.append(f"{prefix}.{lvl_key}: expr {ei} pinyin missing tone marks")
    return errs


def validate_items(items: list[dict], expected_count: int | None = None) -> list[str]:
    errors = []
    if expected_count is not None and len(items) != expected_count:
        errors.append(f"Expected {expected_count} items, got {len(items)}")

    seen_ids = set()
    for i, item in enumerate(items, start=1):
        tid = item.get("id", "")
        prefix = f"Item[{i}]({tid})"
        if not tid or tid in seen_ids:
            errors.append(f"{prefix}: missing or duplicate id")
        seen_ids.add(tid)
        if item.get("category") not in ("여행", "일상"):
            errors.append(f"{prefix}: invalid category")
        for k in ("title_ko", "title_zh", "title_pinyin"):
            if not item.get(k):
                errors.append(f"{prefix}: missing {k}")
        levels = item.get("levels", {})
        for lk in ("beginner", "intermediate", "advanced"):
            if lk not in levels:
                errors.append(f"{prefix}: missing level {lk}")
            else:
                errors.extend(validate_level_block(prefix, lk, levels[lk]))
    return errors


def main():
    if "--merge-levels" in sys.argv:
        merged = []
        for p_idx in (1, 2, 3):
            part = json.loads((DATA_DIR / f"levels_part_{p_idx}.json").read_text(encoding="utf-8"))
            merged.extend(part)
        # Normalize level metadata
        for item in merged:
            for lk, (lbl, badge) in LEVEL_META.items():
                item["levels"][lk]["label"] = lbl
                item["levels"][lk]["badge"] = badge
        errors = validate_items(merged, expected_count=30)
        if errors:
            print(f"VALIDATION FAILED ({len(errors)} errors):")
            for e in errors[:30]:
                print(" -", e)
            sys.exit(1)
        OUT_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"MERGED & VALIDATED OK: {len(merged)} topics x 3 levels (90 dialogues) -> {OUT_PATH}")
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
    print(f"PART OK: {path.name} ({len(items)} topics x 3 levels)")


if __name__ == "__main__":
    main()
