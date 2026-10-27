"""Test package marker.

Present so helper modules import as `tests.mock_openai` / `tests.fake_copilot`
rather than as bare top-level names. Without it pytest puts `backend/tests/`
itself on sys.path, and the helpers would shadow any same-named module.
"""
