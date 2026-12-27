# contracts v0.1

- `body-event.schema.json` — `laap.body.event/v0.1` 信封 Schema(JSON Schema 2020-12)
- `examples/` — 4 个通过校验的示例

规范说明见 [docs/contracts/body-event-bus.md](../../docs/contracts/body-event-bus.md)。

校验：

```bash
python3 -m pip install jsonschema
python3 tools/validate_contracts.py
```
