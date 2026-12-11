# Subscription Watchdog
Tracks free trials and subscriptions and warns you before you are charged. Class prototype.

Run: `pip install -r requirements.txt` then `streamlit run app.py`
Tests: `pip install pytest` then `pytest tests`

## Secrets (Streamlit: App settings > Secrets)
    GEMINI_API_KEY = "your key"
    GEMINI_MODEL = "gemini-3.1-flash-lite"
    REMIND_DAYS = 3
    AI_ENABLED = "true"     # "false" turns off the AI reader
    APP_ENABLED = "true"    # "false" turns off the whole app
