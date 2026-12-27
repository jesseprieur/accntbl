"""Run the app's browser JavaScript in an embedded V8, loaded the same way a
<script> tag loads it (each file defines a global).
"""
import json
from pathlib import Path

import pytest
from py_mini_racer import MiniRacer

JS_DIR = Path(__file__).resolve().parents[2] / "app" / "static" / "js"


@pytest.fixture
def load_js():
    """Load the named scripts in order and return a `call(function, *args)`."""

    def load(*filenames):
        context = MiniRacer()
        for filename in filenames:
            context.eval((JS_DIR / filename).read_text(encoding="utf-8"))

        def call(function, *args):
            arguments = ", ".join(json.dumps(arg) for arg in args)
            return context.eval(f"{function}({arguments})")

        return call

    return load
