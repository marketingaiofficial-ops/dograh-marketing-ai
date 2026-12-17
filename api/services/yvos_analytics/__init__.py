"""YourVoiceOS call analytics (add-on).

Read-only: it reads `workflow_runs` and never writes. Nothing in Dograh's own
code imports it; the only hook is the router included in `api/routes/main.py`.
"""
