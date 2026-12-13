import os

from dotenv import load_dotenv

load_dotenv()

# --- credentials / models -------------------------------------------------
ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash")

USE_MOCK_JOBS = os.getenv("USE_MOCK_JOBS", "false").lower() == "true"
MOCK_TOTAL = int(os.getenv("MOCK_TOTAL", "120"))

# --- graph decisions --------------------------------------------------------
MIN_POSTINGS = 15           # "enough postings" threshold (Decision B)
MAX_RETRIES = 2             # broaden at most twice
MAX_CLARIFY_ROUNDS = 2      # clarification pauses before proceeding with assumptions

# --- fetching ---------------------------------------------------------------
PAGE_SIZE = 50
MAX_QUERIES_PER_ATTEMPT = 4
MAX_PAGES_PER_QUERY = int(os.getenv("MAX_PAGES_PER_QUERY", "2"))
TARGET_POSTINGS = int(os.getenv("TARGET_POSTINGS", "100"))   # stop paging once an attempt has this many
DATE_WINDOWS = [30, 90, 180]                                 # max_days_old for attempt 1, retry 1, retry 2

# --- analysis ---------------------------------------------------------------
BATCH_SIZE = 100            # postings per skill-extraction LLM call
RECENT_DAYS = 14            # "recent posting" window
MIN_SALARY_POSTINGS = 5     # fewer usable salaries than this: no salary band is stated