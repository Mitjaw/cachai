"""Build groups.json from vocab.txt (the hand-reviewed source of truth).

    python3 api/seed/build_seed.py

vocab.txt: "## key|Group name" starts a group; group order = teaching order.
Lines: es|en|word_type|is_chilenismo(0/1)|example_es|example_en
"""
import json
from collections import Counter
from pathlib import Path

SEED = Path(__file__).parent
TYPES = {"noun", "verb", "adjective", "adverb", "expression", "connector", "other"}


def parse(path: Path) -> list[dict]:
    groups, cur = [], None
    for n, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("# "):
            continue
        if line.startswith("## "):
            key, name = line[3:].split("|", 1)
            cur = {"key": key.strip(), "name": name.strip(), "words": []}
            groups.append(cur)
            continue
        parts = [p.strip() for p in line.split("|")]
        assert len(parts) == 6, f"line {n}: expected 6 fields, got {len(parts)}: {line}"
        es, en, wt, chil, ex_es, ex_en = parts
        assert wt in TYPES, f"line {n}: bad word_type {wt!r}"
        assert chil in ("0", "1"), f"line {n}: bad chilenismo flag {chil!r}"
        cur["words"].append({"es": es, "en": en, "word_type": wt, "is_chilenismo": chil == "1",
                             "example_es": ex_es, "example_en": ex_en})
    return groups


def main():
    groups = parse(SEED / "vocab.txt")
    seen = {}
    for i, g in enumerate(groups):
        g["order_index"] = (i + 1) * 10
        for w in g["words"]:
            k = (w["es"].lower(), w["en"].lower())
            assert k not in seen, f"duplicate {k} in {g['key']} and {seen[k]}"
            seen[k] = g["key"]
        mix = Counter(w["word_type"] for w in g["words"])
        print(f"{g['key']:<11} {len(g['words']):>3}  " + "  ".join(f"{t}:{c}" for t, c in mix.most_common()))
    (SEED / "groups.json").write_text(json.dumps(groups, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(groups)} groups, {len(seen)} words -> groups.json")


if __name__ == "__main__":
    main()
