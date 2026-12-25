"""Write web/src/api-types.ts from the server's own OpenAPI document, so the app's types cannot drift from the replies.

    python -m server.ts_types            # write the file
    python -m server.ts_types --check    # fail when the file is out of date (tests/test_api.py runs this check)
"""
from __future__ import annotations

import sys
from typing import Any

from server.api import exact
from server.published import ROOT
from server.site import inner_app

OUT = ROOT / "web" / "src" / "api-types.ts"
PLAIN = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}


def ts(schema: dict[str, Any]) -> str:
    if ref := schema.get("$ref"):
        return ref.rsplit("/", 1)[1]
    if "enum" in schema:
        return " | ".join("null" if v is None else f"'{v}'" for v in schema["enum"])
    if "const" in schema:
        return f"'{schema['const']}'"
    if options := schema.get("oneOf") or schema.get("anyOf"):
        return " | ".join(dict.fromkeys(ts(o) for o in options))
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(PLAIN[k] for k in kind)
    if kind == "array":
        if items := schema.get("prefixItems"):
            return f"[{', '.join(ts(i) for i in items)}]"
        inner = ts(schema["items"])
        return f"({inner})[]" if "|" in inner else f"{inner}[]"
    if kind == "object":
        return f"Record<string, {ts(schema['additionalProperties'])}>"
    return PLAIN[str(kind)]


def render() -> str:
    schemas = exact(inner_app().openapi_schema.to_schema())["components"]["schemas"]
    out = ["// Made by server/ts_types.py from the server's OpenAPI document. Do not edit: run  python -m server.ts_types", ""]
    for name in sorted(schemas):
        body, must = schemas[name], set(schemas[name].get("required", []))
        if "properties" not in body:
            out += [f"export type {name} = {ts(body)}", ""]
            continue
        if body.get("description"):
            out.append(f"/** {' '.join(body['description'].split())} */")
        out += [f"export type {name} = {{", *(f"  {k}{'' if k in must else '?'}: {ts(v)}" for k, v in body["properties"].items()), "}", ""]
    return "\n".join(out)


def main() -> None:
    text = render()
    if "--check" in sys.argv[1:]:
        if OUT.read_text(encoding="utf-8") != text:
            raise SystemExit("web/src/api-types.ts is out of date: run  python -m server.ts_types")
        return
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
