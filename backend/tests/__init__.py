"""Test package marker.

Present so helper modules import as `tests.copilot_helpers` / `tests.fake_copilot`
rather than as bare top-level names. Without it pytest puts `backend/tests/`
itself on sys.path, and the helpers would shadow any same-named module.
"""
