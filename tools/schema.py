"""Machine-readable structural subset; graph, hashing and range checks stay in the spec."""

import json
import sys
from pathlib import Path


def arr(t):
    return dict(type="array", items=t)


def obj(**p):
    return dict(
        type="object", properties=p, required=list(p), additionalProperties=False
    )


def tuple_of(*p):
    return dict(type="array", prefixItems=p, minItems=len(p), maxItems=len(p))


num = dict(type="integer", minimum=0, maximum=2**63 - 1)
string = {"type": "string"}
name = dict(type="string", minLength=1, pattern=r"^[^/\u0000]+$")
digest = dict(type="string", pattern="^[a-f0-9]{64}$")
typ = dict(type="integer", minimum=1, maximum=12)
att = tuple_of(name, typ, num, dict(type="string", contentEncoding="base64"))
attrs = arr({"$ref": "#/$defs/attr"})
group = obj(
    parent=dict(anyOf=[num, dict(type="null")]),
    name=string,
    dims=arr(tuple_of(name, num, dict(type="boolean"))),
    attrs=attrs,
)
var = obj(
    g=num,
    name=name,
    type=typ,
    dims=arr(tuple_of(num, num)),
    shape=dict(**arr(num), maxItems=32),
    attrs=attrs,
)
schema = obj(
    format=dict(enum=[1, 2, 3, 4, 5]),
    groups=dict(**arr(group), minItems=1),
    vars=arr(var),
)


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc.modes import MODES, WIRE


def profile(m):
    return obj(
        profile={"const": WIRE[m], "description": m},
        source_size=num,
        source_sha256=digest,
        tile={"enum": [32, 64, 128, 256, 512]},
        **({"schema": schema} if m == "compact" else {}),
    )


spec = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "AER-NC wire 3 metadata",
    "$defs": {"attr": att},
    "oneOf": [profile(m) for m in MODES],
}
Path("docs/directory.schema.json").write_text(json.dumps(spec, indent=2) + "\n")
