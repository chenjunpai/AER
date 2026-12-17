"""AER-NC structural checks performed before invoking the NetCDF writer."""

import base64
import json
import math
import re

from .modes import PROFILES
from .ncbridge import FLAGS, TYPES, dtype, namebytes, need, stringlist


def integer(n):
    return type(n) is int and 0 <= n < 2**63


def sha(h):
    return type(h) is str and re.fullmatch("[0-9a-f]{64}", h)


def parse(raw, binary=False):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs), "duplicate JSON key")
        return obj

    def nonint(s):
        raise ValueError("expected integer in directory")

    def parse_integer(s):
        need(s.isdigit() and len(s) <= 19, "unsigned integer expected")
        return int(s)

    d = json.loads(
        raw.decode("utf8"),
        object_pairs_hook=unique,
        parse_int=parse_integer,
        parse_float=nonint,
        parse_constant=nonint,
    )
    need(type(d) is dict)
    if binary:
        need("records" not in d)
        d["records"] = []
    fields = {"profile", "source_size", "source_sha256", "tile", "records"}
    need(d.get("profile") in PROFILES, "invalid wire profile")
    if d["profile"] == PROFILES[0]:
        fields.add("schema")
    need(
        set(d) == fields and integer(d["source_size"]) and sha(d["source_sha256"]),
        "directory keys or identity",
    )
    need(integer(d["tile"]) and isinstance(d["records"], list))
    return d


def attributes(items, max_type):
    need(type(items) is list and all(type(x) is list and len(x) == 4 for x in items))
    seen = set()
    for k, t, n, s in items:
        namebytes(k)
        need(
            k not in seen and integer(t) and t in TYPES and t <= max_type and integer(n)
        )
        seen.add(k)
        b = base64.b64decode(s, validate=True)
        need(base64.b64encode(b).decode() == s)
        if t == 12:
            need(n <= len(b) // 4)
            stringlist(b, n)
        else:
            need(n * dtype(t).itemsize == len(b), "attribute size")


def manifest_check(s):
    need(
        type(s) is dict
        and set(s) == {"format", "groups", "vars"}
        and integer(s["format"])
        and s["format"] in FLAGS
        and type(s["groups"]) is list
        and type(s["vars"]) is list
        and s["groups"]
    )
    seen = set()
    keys = set()
    max_type = {1: 6, 2: 6, 3: 12, 4: 6, 5: 11}[s["format"]]
    unlim = set()
    for i, g in enumerate(s["groups"]):
        need(set(g) == {"name", "parent", "attrs", "dims"})
        if i:
            need(s["format"] == 3 and integer(g["parent"]) and g["parent"] < i)
            namebytes(g["name"])
            key = (g["parent"], g["name"])
            need(key not in keys)
            keys.add(key)
        else:
            need(g["parent"] is None and g["name"] == "")
        attributes(g["attrs"], max_type)
        need(
            type(g["dims"]) is list
            and all(type(x) is list and len(x) == 3 for x in g["dims"])
        )
        for name, n, u in g["dims"]:
            namebytes(name)
            need(integer(n) and type(u) == bool and (n or u) and (i, name) not in seen)
            seen.add((i, name))
            if u:
                unlim.add((i, name))
    need(s["format"] == 3 or len(unlim) <= 1, "multiple unlimited dimensions")
    for v in s["vars"]:
        need(set(v) == {"g", "name", "shape", "type", "dims", "attrs"})
        namebytes(v["name"])
        attributes(v["attrs"], max_type)
        need(
            type(v["dims"]) is list
            and type(v["shape"]) is list
            and all(type(x) is list and len(x) == 2 for x in v["dims"])
        )
        i = v["g"]
        need(integer(i) and i < len(s["groups"]))
        key = (i, v["name"])
        need(key not in keys)
        keys.add(key)
        need(
            integer(v["type"])
            and v["type"] in TYPES
            and v["type"] <= max_type
            and len(v["shape"]) == len(v["dims"]) <= 32
        )
        scope = set()
        while i is not None:
            scope.add(i)
            i = s["groups"][i]["parent"]
        for axis, ((g, d), n) in enumerate(zip(v["dims"], v["shape"])):
            need(
                integer(g)
                and g in scope
                and integer(d)
                and d < len(s["groups"][g]["dims"])
            )
            need(not axis or s["format"] == 3 or not s["groups"][g]["dims"][d][2])
            need(
                integer(n) and n == s["groups"][g]["dims"][d][1], "axis length mismatch"
            )


def record(off, size, raw, tag, a, c):
    need(all(integer(x) for x in (off, size, raw)) and sha(a) and sha(c))
    need(
        tag in tuple("RZSIATDPM") and (tag != "R" or size == 1 + raw), "tag or raw size"
    )


def typesize(t, sh, tag, n):
    if t != 12:
        need(n == math.prod(sh) * dtype(t).itemsize)
    else:
        need(n >= 4 * math.prod(sh))
    if tag in ("R", "Z"):
        return
    if tag in ("F", "K", "B", "X"):
        need(t not in (2, 12) and (tag == "F" or len(sh) >= (2 if tag == "B" else 3)))
        return
    if tag == "S":
        need(t not in (2, 12))
        return
    need(len(sh) >= 2)
    if tag == "I":
        need(t in (1, 3, 4, 7, 8, 9))
    else:
        need(t in (5, 6))
