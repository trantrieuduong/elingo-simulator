import os
from dotenv import load_dotenv

load_dotenv()

BASE_URL: str = os.getenv("BASE_URL", "https://api.elingo.pro/api/v1")
BACKEND_SRC: str = os.getenv("BACKEND_SRC", "")

MONGO_URI: str = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB: str = os.getenv("MONGO_DB", "elingo_sim")

WORKERS_PER_PROXY: int = max(1, int(os.getenv("WORKERS_PER_PROXY", "1")))
PROXY_KEYS: list[str] = [
    k.strip() for k in os.getenv("PROXY_KEYS", "").split(",") if k.strip()
]
PROXY_ROTATE_URL: str = os.getenv("PROXY_ROTATE_URL", "")
PROXY_ROTATE_COOLDOWN: int = int(os.getenv("PROXY_ROTATE_COOLDOWN", "60"))

SEPAY_WEBHOOK_URL: str = os.getenv("SEPAY_WEBHOOK_URL", "")
SEPAY_SECRET_KEY: str = os.getenv("SEPAY_SECRET_KEY", "")

REQUEST_TIMEOUT: float = 15.0

WEIGHTS: dict[str, float] = {
    "vocabulary.review_card": 0.6,
    "vocabulary.study_other_deck": 0.25,
    "vocabulary.list_decks": 0.5,
    "vocabulary.list_topics": 0.4,
    "vocabulary.star_card": 0.15,
    "vocabulary.hide_card": 0.05,
    "vocabulary.create_user_deck": 0.05,
    "vocabulary.publish_user_deck": 0.05,
    "community.browse_feed": 0.7,
    "community.view_post_detail": 0.6,
    "community.like_post": 0.6,
    "community.comment_post": 0.3,
    "community.reply_comment": 0.2,
    "community.like_comment": 0.35,
    "community.create_post": 0.05,
    "community.update_post": 0.03,
    "community.delete_post": 0.02,
    "community.update_comment": 0.03,
    "community.delete_comment": 0.02,
    "premium.view_plans": 0.15,
    "premium.view_subscription": 0.2,
    "premium.view_transactions": 0.1,
    "premium.create_transaction": 0.01,
    "report.create_report": 0.02,
    "report.list_my_reports": 0.05,
    "gamification.view_levels": 0.25,
    "gamification.view_leaderboard": 0.4,
    "gamification.view_leaderboard_history": 0.1,
    "battle.play_match": 0.1,
    "battle.view_history": 0.2,
    "learning.browse_lessons": 0.4,
    "learning.view_lesson_detail": 0.35,
    "learning.submit_dictation": 0.3,
    "learning.submit_shadowing": 0.2,
    "speaking.browse_rooms": 0.3,
    "speaking.view_history": 0.2,
    "speaking.practice_session": 0.1,
}

SESSION: dict[str, int | float] = {
    "actions_min": 5,
    "actions_max": 20,
    "sleep_min": 5.0,
    "sleep_max": 20.0,
}
