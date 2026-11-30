# Elingo Simulator

Script Python giả lập người dùng Elingo gọi API 24/7 để sinh dữ liệu thống kê và đo hiệu năng.

## 1. Cài đặt

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Điền cấu hình trong `.env` (`BASE_URL`, `MONGO_URI`, `MONGO_DB`, `WORKERS_PER_PROXY`, `PROXY_KEYS`, ...).

## 2. MongoDB Collections

Database `MONGO_DB` (mặc định `elingo_sim`) sử dụng 3 collection (tự tạo khi chạy script, hoặc có thể tạo trước kèm index):

- **`users`**: Lưu user mẫu (`username`, `password`, `activity_level`, `locked_at`, `last_run_at`, `failed_logins`, `disabled`). Index: `username` (unique), `(disabled, locked_at)`.
- **`request_metrics`**: Lưu metric từng HTTP request (`ts`, `user`, `module`, `method`, `path_template`, `status`, `latency_ms`, `error`, `proxy_ip`). Index: `ts`, `(module, path_template, ts)`.
- **`probe`**: Lưu kết quả ping uptime từ `probe.py` (`ts`, `endpoint`, `status`, `latency_ms`, `ok`, `error`). Index: `(ts, endpoint)`.

## 3. Tạo dữ liệu ban đầu

Tạo user giả lập (lưu bản raw vào MongoDB và xuất file `data/users_insert.sql`):

```bash
python scripts/create_users.py --count 50
```

Chạy file `data/users_insert.sql` vào database MySQL của backend. Nếu muốn bài đăng và bình luận có ảnh ngẫu nhiên, chép thêm ảnh `.jpg`/`.png`/`.webp` vào thư mục `data/images/`.

## 4. Chạy giả lập

```bash
python main.py    # Chạy WORKERS_PER_PROXY * số PROXY_KEYS worker
python probe.py   # Chạy tiến trình riêng đo uptime (không qua proxy)
```
