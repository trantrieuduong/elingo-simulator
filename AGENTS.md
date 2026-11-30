# Elingo Simulator – AGENTS.md

Script Python giả lập người dùng Elingo gọi API 24/7 để sinh dữ liệu thống kê và đo hiệu năng.
Đọc toàn bộ file này trước khi viết code. Giữ mọi thứ **đơn giản**, không over-engineer.

## 1. Mục tiêu

- Nhiều worker (thread) chạy song song. **1 worker = 1 proxy = 1 user tại một thời điểm.**
- Vòng đời worker: lấy user từ MongoDB → login → chạy 1 session (các action theo trọng số) → đổi IP proxy → lấy user mới → lặp lại.
- Mọi request đều ghi lại metric (latency phía client, status, ngày thực thi) vào MongoDB.
- Có script riêng: probe uptime (không qua proxy) và phân tích log server.

## 2. Cấu trúc thư mục

```
elingo-simulator/
├── AGENTS.md
├── README.md
├── requirements.txt          # httpx, pymongo, python-dotenv
├── .env.example
├── .gitignore                # .env, logs/, data/metrics.db
├── config.py                 # đọc .env + WEIGHTS + SESSION
├── main.py                   # khởi động N worker thread
├── probe.py                  # chạy riêng, KHÔNG qua proxy: ping uptime
├── core/
│   ├── api_client.py         # httpx.Client + proxy + token + ghi metric
│   ├── proxy.py              # ProxySlot, rotate_ip()
│   ├── user_pool.py          # lấy / khóa / nhả user trong MongoDB
│   ├── worker.py             # vòng lặp của 1 worker
│   ├── session.py            # chạy 1 session cho 1 user
│   ├── metrics.py            # ghi SQLite qua queue + 1 writer thread
│   └── logger.py
├── modules/                  # phản chiếu package backend com.elingo.*
│   ├── base.py               # Action, Context
│   ├── auth/actions.py
│   ├── user/actions.py
│   ├── vocabulary/actions.py
│   ├── learning/actions.py
│   ├── speaking/actions.py
│   ├── battle/actions.py
│   ├── community/actions.py
│   ├── gamification/actions.py
│   ├── notification/actions.py
│   ├── progress/actions.py
│   ├── premium/actions.py    # tạo giao dịch + giả lập webhook
│   └── report/actions.py
├── data/
│   ├── images/
│   ├── videos/
│   ├── posts.json            # nội dung bài đăng mẫu (tiếng Việt/Anh bình thường)
│   └── comments.json
├── scripts/
│   └── create_users.py       # tạo user mẫu, lưu username/password vào MongoDB
└── logs/                     # log chạy (gitignore)
```

Chỉ tạo module nào backend thực sự có endpoint cần dùng. Bắt đầu với: `auth`, `vocabulary`, `community`, `gamification`, `premium`. Các module còn lại thêm sau.

## 3. Nguồn sự thật cho API

- Đọc controller trong source backend (đường dẫn đặt ở `BACKEND_SRC` trong `.env`) để lấy path, method, request/response DTO.
- Context path của server: `/api/v1`. Mọi response bọc dạng `ApiResponse<T>` (`success`, `data`, hoặc `success=false` kèm `errors`).
- Không tự bịa endpoint. Nếu không chắc, đọc lại controller. Auth đi qua JWT (header `Authorization: Bearer ...`), lấy token từ response login.

## 4. Config (đơn giản)

`config.py` đọc `.env` rồi export hằng số. Trọng số là số từ 0 đến 1, dùng bằng `random.random() < weight`.

```python
WEIGHTS = {
    "vocabulary.review_card": 0.9,
    "community.like_post": 0.6,
    "community.comment_post": 0.3,
    "community.create_post": 0.05,
    "premium.create_transaction": 0.02,
    # ...
}

SESSION = {
    "actions_min": 5,        # số lượt "vòng action" tối thiểu trong 1 session
    "actions_max": 20,
    "sleep_min": 1.0,        # giây nghỉ giữa các action
    "sleep_max": 5.0,
}
```

`.env.example`:

```
BASE_URL=https://api.elingo.pro/api/v1
BACKEND_SRC=D:/path/to/backend/src
MONGO_URI=mongodb://localhost:27017
MONGO_DB=elingo_sim
WORKERS=10
PROXY_KEYS=key1,key2                              # mỗi worker một proxy
PROXY_ROTATE_URL=                                 # API đổi IP của nhà cung cấp (nếu có)
PROXY_ROTATE_COOLDOWN=60                          # nhiều nhà cung cấp giới hạn tần suất đổi IP
SEPAY_WEBHOOK_URL=
SEPAY_SECRET_KEY=
```

Không commit `.env`. Không hardcode secret trong code.

## 5. Convention cho action

Mỗi module có `actions.py`. Mỗi action là một hàm nhận `ctx` và trả về `None`:

```python
# modules/community/actions.py
from modules.base import Action, Context

def like_post(ctx: Context) -> None:
    posts = ctx.api.get("/community/posts", params={"page": 0, "size": 10})
    ...

ACTIONS = [
    Action(name="community.like_post", fn=like_post),
]
```

- Tên action theo dạng `module.hanh_dong`, trùng với key trong `WEIGHTS`.
- `Context` chứa: `api` (ApiClient của user hiện tại), `user` (document user từ Mongo), `rand` (module random).
- Action phải tự xử lý dữ liệu rỗng (ví dụ chưa có bài viết thì bỏ qua) và không được ném exception ra ngoài. Lỗi API đã được `ApiClient` ghi lại, action chỉ cần `return`.
- Một action không gọi action khác. Nếu cần dữ liệu từ module khác, gọi thẳng API.
- Mọi request đi qua `ctx.api`, không dùng `httpx` trực tiếp trong action.

## 6. Luồng session

`core/session.py`:

```python
def run_session(user, proxy):
    api = ApiClient(proxy=proxy, user=user)
    if not api.login():
        return
    rounds = random.randint(SESSION["actions_min"], SESSION["actions_max"])
    for _ in range(rounds):
        for action in shuffled(ALL_ACTIONS):
            if random.random() < WEIGHTS.get(action.name, 0):
                action.fn(ctx)
                sleep(random.uniform(SESSION["sleep_min"], SESSION["sleep_max"]))
```

Quy tắc:

- Thứ tự action trong mỗi vòng được xáo trộn.
- Action không có trong `WEIGHTS` coi như trọng số 0.
- Token hết hạn (401): gọi refresh nếu backend có, không thì login lại một lần. Quá 3 lần login lỗi cho cùng một user thì đánh dấu user lỗi trong Mongo và bỏ qua.
- Gặp 429: đợi (backoff tăng dần) rồi thử lại, tối đa 3 lần. Ghi nhận 429 riêng, không tính như lỗi server.

## 7. Worker, proxy và user pool

- `main.py` tạo `WORKERS` thread, thread thứ `i` dùng `PROXY_LIST[i]`.
- Vòng lặp worker: `user = user_pool.acquire()` → `run_session` → `user_pool.release(user)` → `proxy.rotate_ip()` → lặp.
- `user_pool.acquire()` dùng `find_one_and_update` nguyên tử: chọn ngẫu nhiên một user chưa khóa, set `locked_at` để hai worker không bao giờ dùng cùng một user. User bị khóa quá 30 phút coi như hết khóa (phòng worker chết giữa chừng).
- `proxy.rotate_ip()`: gọi `PROXY_ROTATE_URL`, tôn trọng `PROXY_ROTATE_COOLDOWN`, sau đó kiểm tra IP mới. Ghi IP hiện tại vào metric.
- Worker bắt mọi exception ở vòng ngoài, log lỗi, ngủ ngắn rồi chạy tiếp. Không để thread chết.
- Xử lý SIGINT/SIGTERM: dừng nhận user mới, nhả khóa user đang dùng rồi thoát.

## 8. Mongo (user mẫu)

Collection `users`:

```json
{ "username": "...", "password": "...", "activity_level": 0.3,
  "locked_at": null, "last_run_at": null, "failed_logins": 0, "disabled": false }
```

`activity_level` trong khoảng 0 đến 1 do `create_users.py` sinh ra. Khi chọn user, user có `activity_level` cao được chọn thường xuyên hơn (chọn theo xác suất tỉ lệ). Việc này làm biểu đồ XP/streak/retention trông thực tế hơn. Có thể nhân `activity_level` vào trọng số action nếu muốn, nhưng chỉ làm khi cần.

## 9. Metrics

- `ApiClient.request` đo thời gian bằng `time.perf_counter()` và ghi một dòng cho mỗi request vào MongoDB:
  `ts, user, module, method, path_template, status, latency_ms, error, proxy_ip`
- `path_template` dùng path chưa thay id (ví dụ `/community/posts/{id}`) để gom nhóm khi thống kê.
- `probe.py` chạy như tiến trình riêng, không qua proxy, mỗi 60 giây ping health và một vài endpoint công khai, ghi vào bảng `probe`. Dùng cho uptime.

## 10. Thanh toán

- Chỉ giả lập, tuyệt đối không gọi provider thật.
- Luồng: tạo giao dịch qua API (lấy mã giao dịch, số tiền, nội dung chuyển khoản) → chờ ngẫu nhiên vài giây → bắn webhook SePay giả với `SEPAY_SECRET_KEY` đúng định dạng chữ ký backend yêu cầu (đọc code webhook của backend để biết cách ký/header).
- Thỉnh thoảng (ví dụ 20%) không bắn webhook, để có giao dịch `PENDING` bị huỷ do quá hạn.

## 11. Nội dung đăng bài và bình luận

- Lấy ngẫu nhiên từ `data/` (nội dung bình thường, không rác).
- Giữ `community.create_post` ở trọng số thấp vì mỗi bài đi qua moderation (tốn CPU và quota OpenAI).

## 12. Code style

- Python 3.12, type hints cho hàm công khai, `snake_case`, hằng số `UPPER_CASE`.
- Dùng `httpx.Client` đồng bộ (đa luồng), mỗi session một client, timeout 15 giây.
- Dùng `logging` (không `print`). Log kèm tên worker (`UPPER_CASE`), username, action.
- Mỗi file nhỏ, mỗi hàm làm một việc. Không thêm thư viện ngoài danh sách trong `requirements.txt` nếu không cần.
- Không viết test cho script này, nhưng `core/` phải chạy thử được bằng `python main.py` với `WORKERS=1`.
