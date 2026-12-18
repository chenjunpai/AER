"""Platform-specific native library names; explicit paths remain user-controlled."""

import os
import sys


def library_names():
    if os.name == "nt":
        return ("libaer.dll", "aer.dll")
    if sys.platform == "darwin":
        return ("libaer.dylib",)
    return ("libaer.so",)
