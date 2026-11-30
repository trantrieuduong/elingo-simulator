"""Script tạo user mẫu ngẫu nhiên, lưu bản raw vào MongoDB và xuất file SQL INSERT cho MySQL."""

import argparse
from datetime import datetime, timezone
import logging
import random
import secrets
import string
import sys
import unicodedata
from pathlib import Path

import bcrypt
from dotenv import load_dotenv
from pymongo import MongoClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config

load_dotenv(ROOT_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("CREATE_USERS")

HO_VIET: tuple[str, ...] = (
    "Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ",
    "Võ", "Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương", "Lý",
)

TEN_DEM: tuple[str, ...] = (
    "Văn", "Thị", "Minh", "Hoàng", "Ngọc", "Quốc", "Thanh", "Gia",
    "Anh", "Đức", "Bảo", "Phương", "Thảo", "Hải", "Tuấn", "Khánh",
)

TEN_CHINH: tuple[str, ...] = (
    "Anh", "Bảo", "Châu", "Dũng", "Dương", "Đạt", "Giang", "Hà",
    "Hải", "Hân", "Hiếu", "Hoàng", "Hùng", "Huy", "Huyền", "Khang",
    "Khánh", "Khoa", "Kiên", "Lâm", "Lan", "Linh", "Long", "Mai",
    "Minh", "My", "Nam", "Nga", "Ngân", "Ngọc", "Nhi", "Nhung",
    "Phong", "Phúc", "Phương", "Quân", "Quang", "Quỳnh", "Sơn", "Tâm",
    "Thảo", "Thịnh", "Thu", "Trang", "Trung", "Tú", "Tuấn", "Tùng",
    "Uyên", "Vân", "Việt", "Vinh", "Vy", "Yến",
)

PASSWORD_ALPHABET: str = string.ascii_letters + string.digits


def strip_accents(text: str) -> str:
    """Chuyển chuỗi tiếng Việt có dấu thành không dấu."""
    text = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def random_vietnamese_name() -> str:
    """Sinh ngẫu nhiên họ tên đầy đủ tiếng Việt."""
    ho = random.choice(HO_VIET)
    dem = random.choice(TEN_DEM)
    ten = random.choice(TEN_CHINH)
    return f"{ho} {dem} {ten}"


def build_username(full_name: str, used_usernames: set[str]) -> str:
    """Tạo username không trùng từ họ tên tiếng Việt."""
    parts = strip_accents(full_name).lower().split()
    base = f"{parts[-1]}_{parts[0]}"
    while True:
        suffix = random.randint(1000, 99999)
        candidate = f"{base}_{suffix}"
        if candidate not in used_usernames:
            used_usernames.add(candidate)
            return candidate


def random_raw_password(length: int = 12) -> str:
    """Sinh mật khẩu ngẫu nhiên gồm chữ hoa, chữ thường và số."""
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(length))


def hash_password_bcrypt(raw_password: str, rounds: int = 10) -> str:
    """Mã hóa mật khẩu bằng BCrypt với strength mặc định 10."""
    salt = bcrypt.gensalt(rounds=rounds)
    return bcrypt.hashpw(raw_password.encode("utf-8"), salt).decode("utf-8")


def sql_str(value: str) -> str:
    """Escape chuỗi cho câu lệnh SQL MySQL."""
    escaped = value.replace("'", "''")
    return f"'{escaped}'"


def write_sql_file(output_path: Path, rows: list[tuple[str, str, str, str, str]]) -> None:
    """Xuất danh sách user thành file SQL chứa các lệnh INSERT cho bảng users."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "-- Script INSERT user mẫu cho Elingo (BCrypt strength 10)",
        "START TRANSACTION;",
        "",
        "INSERT INTO users (",
        "    email, username, password_hash, full_name,",
        "    role, is_verified, is_active, created_at, updated_at",
        ") VALUES",
    ]

    value_lines: list[str] = []
    for email, username, password_hash, full_name, timestamp in rows:
        value_lines.append(
            f"    ({sql_str(email)}, {sql_str(username)}, {sql_str(password_hash)}, "
            f"{sql_str(full_name)}, 'USER', 1, 1, {sql_str(timestamp)}, {sql_str(timestamp)})"
        )

    lines.append(",\n".join(value_lines) + ";")
    lines.append("")
    lines.append("COMMIT;")
    lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")


def create_users(count: int, output_path: Path, skip_mongo: bool = False) -> None:
    """Sinh `count` user, lưu vào MongoDB và xuất file SQL INSERT."""
    used_usernames: set[str] = set()
    mongo_client: MongoClient | None = None
    mongo_users = None

    if not skip_mongo:
        mongo_client = MongoClient(config.MONGO_URI)
        mongo_db = mongo_client[config.MONGO_DB]
        mongo_users = mongo_db["users"]
        mongo_users.create_index("username", unique=True)
        for doc in mongo_users.find({}, {"username": 1}):
            if "username" in doc:
                used_usernames.add(doc["username"])

    try:
        sql_rows: list[tuple[str, str, str, str, str]] = []
        mongo_docs: list[dict[str, object]] = []
        timestamp_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        for _ in range(count):
            full_name = random_vietnamese_name()
            username = build_username(full_name, used_usernames)
            email = f"{username}@sim.elingo.pro"
            raw_password = random_raw_password()
            password_hash = hash_password_bcrypt(raw_password, rounds=10)
            activity_level = round(random.triangular(0.05, 1.0, 0.25), 3)

            sql_rows.append((email, username, password_hash, full_name, timestamp_str))
            mongo_docs.append(
                {
                    "username": username,
                    "password": raw_password,
                    "activity_level": activity_level,
                    "locked_at": None,
                    "last_run_at": None,
                    "failed_logins": 0,
                    "disabled": False,
                }
            )

        write_sql_file(output_path, sql_rows)
        logger.info("Đã xuất %d lệnh INSERT ra file: %s", count, output_path)

        if mongo_users is not None:
            mongo_users.insert_many(mongo_docs)
            logger.info("Đã chèn %d user vào MongoDB (%s.users).", count, config.MONGO_DB)
    finally:
        if mongo_client is not None:
            mongo_client.close()


def parse_args() -> argparse.Namespace:
    """Đọc tham số dòng lệnh."""
    parser = argparse.ArgumentParser(
        description="Tạo user giả lập: lưu MongoDB và xuất file SQL INSERT cho MySQL."
    )
    parser.add_argument(
        "--count",
        type=int,
        default=50,
        help="Số lượng user cần tạo (mặc định: 50).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT_DIR / "data" / "users_insert.sql",
        help="Đường dẫn file SQL đầu ra (mặc định: data/users_insert.sql).",
    )
    parser.add_argument(
        "--skip-mongo",
        action="store_true",
        help="Chỉ xuất file SQL, không ghi vào MongoDB.",
    )
    return parser.parse_args()


def main() -> None:
    """Điểm vào chính của script."""
    args = parse_args()
    if args.count <= 0:
        raise ValueError("Số lượng user (--count) phải lớn hơn 0.")
    create_users(args.count, args.output, skip_mongo=args.skip_mongo)


if __name__ == "__main__":
    main()
