"""Quản lý lấy, khóa và nhả user trong MongoDB."""

from datetime import datetime, timedelta, timezone
import random
from typing import Any

from pymongo import MongoClient, ReturnDocument

import config
from core.logger import get_logger

logger = get_logger("USER_POOL")

LOCK_TIMEOUT_MINUTES = 30
MAX_FAILED_LOGINS = 3


class UserPool:
    """Thao tác nguyên tử trên collection users của MongoDB."""

    def __init__(self) -> None:
        self.client: MongoClient = MongoClient(config.MONGO_URI)
        self.collection = self.client[config.MONGO_DB]["users"]
        self.collection.create_index("username", unique=True)
        self.collection.create_index([("disabled", 1), ("locked_at", 1)])

    def _available_filter(self, now: datetime) -> dict[str, Any]:
        """Bộ lọc các user chưa bị vô hiệu hóa và chưa khóa (hoặc khóa quá 30 phút)."""
        expired_at = now - timedelta(minutes=LOCK_TIMEOUT_MINUTES)
        return {
            "disabled": {"$ne": True},
            "$or": [
                {"locked_at": None},
                {"locked_at": {"$lt": expired_at}},
            ],
        }

    def acquire(self) -> dict[str, Any] | None:
        """Chọn theo tỉ lệ activity_level và khóa nguyên tử một user chưa bị khóa."""
        for _ in range(3):
            now = datetime.now(timezone.utc)
            base_filter = self._available_filter(now)
            candidates = list(
                self.collection.find(base_filter, {"_id": 1, "activity_level": 1})
            )
            if not candidates:
                return None

            weights = [max(float(doc.get("activity_level") or 0.1), 0.01) for doc in candidates]
            chosen_id = random.choices(candidates, weights=weights, k=1)[0]["_id"]

            user = self.collection.find_one_and_update(
                {"_id": chosen_id, **base_filter},
                {"$set": {"locked_at": now}},
                return_document=ReturnDocument.AFTER,
            )
            if user is not None:
                return user

        now = datetime.now(timezone.utc)
        return self.collection.find_one_and_update(
            self._available_filter(now),
            {"$set": {"locked_at": now}},
            return_document=ReturnDocument.AFTER,
        )

    def release(self, user: dict[str, Any]) -> None:
        """Nhả khóa user sau khi kết thúc session."""
        now = datetime.now(timezone.utc)
        self.collection.update_one(
            {"_id": user["_id"]},
            {"$set": {"locked_at": None, "last_run_at": now}},
        )

    def reset_failed_logins(self, user: dict[str, Any]) -> None:
        """Đặt lại bộ đếm lỗi đăng nhập về 0 khi đăng nhập thành công."""
        if user.get("failed_logins", 0) > 0:
            self.collection.update_one(
                {"_id": user["_id"]},
                {"$set": {"failed_logins": 0}},
            )

    def mark_failed_login(self, user: dict[str, Any]) -> None:
        """Tăng số lần đăng nhập lỗi và vô hiệu hóa nếu vượt quá 3 lần."""
        updated = self.collection.find_one_and_update(
            {"_id": user["_id"]},
            {"$inc": {"failed_logins": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if updated and int(updated.get("failed_logins", 0)) > MAX_FAILED_LOGINS:
            self.collection.update_one(
                {"_id": user["_id"]},
                {"$set": {"disabled": True, "locked_at": None}},
            )
            logger.warning(
                "Đã vô hiệu hóa user %s do đăng nhập lỗi quá %d lần.",
                user.get("username"),
                MAX_FAILED_LOGINS,
            )

    def close(self) -> None:
        """Đóng kết nối MongoDB."""
        self.client.close()
