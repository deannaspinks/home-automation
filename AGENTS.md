# IKEA lights

## Style

Follow [PEP 8](https://peps.python.org/pep-0008/). Cap lines at 99 characters (set in `pyproject.toml` for Ruff). Name exception classes with an `Error` suffix (`UnsupportedError`, not `Unsupported`). Abstract method bodies are `...`, not `pass`.

## Spelling

Use Australian English in names, comments, user-facing strings, and docs.

- `colour` not `color`
- `behaviour` not `behavior`
- `organise` not `organize`

Keep third-party identifiers as the vendor spelled them. DIRIGERA uses American English (`color_hue`, `set_light_color`, `color_temp`); call those names at the SDK boundary and spell them our way everywhere else.

## Trailing commas

Put a trailing comma on hanging indents (argument lists, literals, imports split across lines).

```python
def status(
    *,
    name: str | None = None,
    device_id: str | None = None,
) -> dict[str, Any]:
```

## Output

Use `click.echo` instead of `print`. Pass `err=True` for warnings and errors.
