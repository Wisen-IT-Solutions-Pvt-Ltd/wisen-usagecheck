# Releasing

1. Add `Source` and `Issues` links to `[project.urls]` in `pyproject.toml` once the repository is public.
2. Set `__version__` in `src/wisen_usagecheck/__init__.py` and date the entry in `CHANGELOG.md`.
3. Test and build from a clean checkout, with no old files in `dist/`:

   ```bash
   python -m pip install -e ".[dev]"
   python -m pytest --cov --cov-fail-under=95
   python -m ruff check .
   python -m mypy
   python -m build
   python -m twine check --strict dist/*
   ```

4. Try TestPyPI first, then install from it in a new virtual environment:

   ```bash
   python -m twine upload --repository testpypi dist/*
   python -m pip install --index-url https://test.pypi.org/simple/ wisen-usagecheck
   ```

5. Publish:

   ```bash
   python -m twine upload dist/*
   ```

Twine asks for an API token. PyPI and TestPyPI use separate accounts and tokens. Never commit
a token. A version number cannot be uploaded twice, so a fix after publishing needs a new
version.
