#!/usr/bin/env python3
"""promtool wants plain rule files. Print the `spec` of the PrometheusRule, dedented."""
import pathlib
import textwrap

text = pathlib.Path("platform/monitoring/rules.yaml").read_text()
print(textwrap.dedent(text.split("\nspec:\n", 1)[1]), end="")
