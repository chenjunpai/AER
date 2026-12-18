"""Public mode names and the fixed profile literals of wire revisions 1–4."""

import warnings

# Tuple positions are the two numeric codes in the archive header.
MODES = ("compact", "bytewise")
LABELS = ("体积模式", "精确模式")
PROFILES = ("science", "exact")
WIRE = dict(zip(MODES, PROFILES))
LOCALIZED = dict(zip(LABELS, MODES))
LOCALIZED["精确模型"] = "bytewise"  # original 4.x spelling
LEGACY = dict(zip(PROFILES, MODES))


def normalize_mode(value):
    """Normalize CLI/API inputs only. Archive directories require literal wire values."""
    if not isinstance(value, str):
        raise ValueError("expected compact or bytewise")
    if value in LEGACY:
        new = LEGACY[value]
        warnings.warn(f"mode {value!r} is deprecated, use {new!r}", FutureWarning, stacklevel=2)
        return new
    value = LOCALIZED.get(value, value)
    if value not in MODES:
        raise ValueError("expected compact (体积模式) or bytewise (精确模式)")
    return value
