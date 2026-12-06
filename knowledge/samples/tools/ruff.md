# ruff (static analysis, Python) - summary notes
Linter and formatter written in Rust. Single binary installed with pip, configured in pyproject.toml.
Implements rules from flake8, isort, pyupgrade and others. Very fast on large code bases. No server needed.
Setup steps: pip install ruff; add [tool.ruff] to pyproject.toml; run "ruff check".
