#!/usr/bin/env python3
"""Validate body event schema, examples and negative cases."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "contracts/v0.1/body-event.schema.json"
EXAMPLES_DIR = ROOT / "contracts/v0.1/examples"


def main() -> int:
    try:
        import jsonschema
    except ImportError:
        print("缺少 jsonschema：python3 -m pip install jsonschema", file=sys.stderr)
        return 2

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)

    examples = sorted(EXAMPLES_DIR.glob("*.json"))
    if not examples:
        print("没有找到示例事件", file=sys.stderr)
        return 1

    ok = True
    for path in examples:
        event = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(event), key=str)
        if errors:
            ok = False
            print(f"FAIL {path.name}")
            for err in errors:
                print(f"  - {err.json_path}: {err.message}")
        else:
            print(f"ok   {path.name}")

    base = json.loads(examples[0].read_text(encoding="utf-8"))
    negatives = [
        ("缺少 topic", lambda e: e.pop("topic")),
        ("secret 不能 durable", lambda e: e.update({"privacy": "secret", "retention": "durable"})),
        ("未知 schema 版本", lambda e: e.update({"schema": "laap.body.event/v9.9"})),
        ("seq 为负", lambda e: e.update({"seq": -1})),
    ]
    for name, mutate in negatives:
        event = copy.deepcopy(base)
        mutate(event)
        if validator.is_valid(event):
            ok = False
            print(f"FAIL 反例被接受：{name}")
        else:
            print(f"ok   拒绝：{name}")

    print("结果：" + ("全部通过" if ok else "存在失败"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
