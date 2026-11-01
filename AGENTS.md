# Home automation system

Home automation system is built on the Aiko Services framework
(github.com/geekscape/aiko_services) and follows its Design
Principles: constitution/p_00_DesignPrinciples.md in that repository.

## Rules for every coding session

- Read the Design Principles before designing anything. When you make
  a design decision, say which principle (P-number) guided it.
- Prefer building a Pipeline of PipelineElements. Reuse existing
  elements from framework/src/aiko_services/elements/ before writing
  new ones. Learn from framework/src/aiko_services/examples/pipeline/.
- Never make a method return a value across the network. Never use
  async/await with the framework. Never hard-code addresses or topics.
- Always write "Aiko Services" in full. Name ReadMe files "ReadMe.md".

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
