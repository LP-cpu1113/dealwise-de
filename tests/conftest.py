import os

# core/ imports config.settings, which requires ANTHROPIC_API_KEY at import
# time. Tests never call the Claude API, so a dummy value is fine.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-for-pytest")
