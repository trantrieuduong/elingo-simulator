"""Các action giả lập thuộc domain community (bài viết, bình luận, nhóm, tương tác)."""

import json
import mimetypes
from pathlib import Path
from typing import Any

from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("COMMUNITY_ACTIONS")

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
IMAGES_DIR = DATA_DIR / "images"
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

FALLBACK_POSTS: list[dict[str, str]] = [
    {
        "title": "Chia sẻ kinh nghiệm học từ vựng mỗi ngày",
        "content": "Mình dành 15 phút mỗi sáng ôn flashcard, thấy nhớ từ lâu hơn hẳn.",
    }
]
FALLBACK_COMMENTS: list[str] = [
    "Cảm ơn bạn đã chia sẻ kinh nghiệm hữu ích!",
]


def _load_json_list(path: Path, fallback: list[Any]) -> list[Any]:
    """Đọc danh sách mẫu từ file JSON trong data/, trả về fallback nếu rỗng/lỗi."""
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                return data
    except Exception as exc:
        logger.warning("Không đọc được file dữ liệu %s: %s", path.name, exc)
    return fallback


SAMPLE_POSTS: list[dict[str, str]] = _load_json_list(DATA_DIR / "posts.json", FALLBACK_POSTS)
SAMPLE_COMMENTS: list[str] = _load_json_list(DATA_DIR / "comments.json", FALLBACK_COMMENTS)


def _extract_data(response: Any) -> Any:
    """Trích xuất trường data từ ApiResponse nếu response thành công."""
    if response is None or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    if not isinstance(payload, dict) or not payload.get("success"):
        return None
    return payload.get("data")


def _list_sample_images() -> list[Path]:
    """Liệt kê các file ảnh hợp lệ trong thư mục data/images/."""
    if not IMAGES_DIR.exists():
        return []
    return [
        p
        for p in IMAGES_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in ALLOWED_IMAGE_EXTS
    ]


def _upload_image_file(ctx: Context, image_path: Path) -> str | None:
    """Upload một file ảnh qua R2 và verify lấy verifiedFileKey."""
    content_type, _ = mimetypes.guess_type(image_path.name)
    if not content_type:
        content_type = "image/jpeg"

    image_bytes = image_path.read_bytes()
    if not image_bytes:
        return None

    presign_resp = ctx.api.post(
        "/files/presigned-urls",
        path_template="/files/presigned-urls",
        module="file",
        json={"fileType": content_type, "fileSize": len(image_bytes)},
    )
    presign_data = _extract_data(presign_resp)
    if not isinstance(presign_data, dict):
        return None

    upload_url = presign_data.get("url")
    file_key = presign_data.get("key")
    if not upload_url or not file_key:
        return None

    put_resp = ctx.api.put(
        upload_url,
        path_template="R2_PRESIGNED_PUT",
        module="file",
        _no_auth=True,
        content=image_bytes,
        headers={"Content-Type": content_type},
    )
    if put_resp is None or put_resp.status_code not in (200, 201, 204):
        return None

    verify_resp = ctx.api.post(
        "/files/verifications",
        path_template="/files/verifications",
        module="file",
        json={"fileKey": file_key, "fileType": content_type},
    )
    verify_data = _extract_data(verify_resp)
    if not isinstance(verify_data, dict):
        return None
    return verify_data.get("verifiedFileKey")


def _upload_random_image(ctx: Context) -> str | None:
    """Chọn ngẫu nhiên 1 ảnh trong data/images/, upload qua R2 và verify lấy verifiedFileKey."""
    image_files = _list_sample_images()
    if not image_files:
        return None
    return _upload_image_file(ctx, ctx.rand.choice(image_files))


def _upload_random_images(ctx: Context, min_count: int = 1, max_count: int = 3) -> list[str]:
    """Chọn ngẫu nhiên từ min_count đến max_count ảnh không trùng nhau và upload qua R2."""
    image_files = _list_sample_images()
    if not image_files:
        return []

    target_count = min(ctx.rand.randint(min_count, max_count), len(image_files))
    selected = ctx.rand.sample(image_files, target_count)
    uploaded: list[str] = []
    for image_path in selected:
        key = _upload_image_file(ctx, image_path)
        if key:
            uploaded.append(key)
    return uploaded


def _get_posts(ctx: Context, limit: int = 20, group_id: int | None = None) -> list[dict[str, Any]]:
    """Lấy danh sách bài viết công khai."""
    params: dict[str, Any] = {"limit": limit}
    if group_id is not None:
        params["groupId"] = group_id
    resp = ctx.api.get("/posts", path_template="/posts", module="community", params=params)
    data = _extract_data(resp)
    if not isinstance(data, dict):
        return []
    return data.get("items") or []


def _get_comments(ctx: Context, post_id: int) -> list[dict[str, Any]]:
    """Lấy danh sách bình luận gốc của một bài viết."""
    resp = ctx.api.get(
        f"/posts/{post_id}/comments",
        path_template="/posts/{id}/comments",
        module="community",
        params={"page": 0, "size": 20},
    )
    data = _extract_data(resp)
    if not isinstance(data, dict):
        return []
    return data.get("content") or []


def browse_feed(ctx: Context) -> None:
    """Lướt bảng tin: lấy danh sách nhóm bài viết và lọc bài viết theo nhóm ngẫu nhiên."""
    try:
        groups_resp = ctx.api.get("/post-groups", path_template="/post-groups", module="community")
        groups = _extract_data(groups_resp)
        group_id = None
        if isinstance(groups, list) and groups and ctx.rand.random() < 0.5:
            group = ctx.rand.choice(groups)
            group_id = group.get("id")

        posts = _get_posts(ctx, limit=20, group_id=group_id)
        if not posts:
            return

        post = ctx.rand.choice(posts)
        post_id = post.get("id")
        if post_id:
            ctx.api.get(f"/posts/{post_id}", path_template="/posts/{id}", module="community")
    except Exception as exc:
        logger.warning("Lỗi browse_feed (user=%s): %s", ctx.user.get("username"), exc)


def view_post_detail(ctx: Context) -> None:
    """Xem chi tiết bài viết, bình luận và các phản hồi (replies)."""
    try:
        posts = _get_posts(ctx, limit=20)
        if not posts:
            return

        post = ctx.rand.choice(posts)
        post_id = post.get("id")
        if not post_id:
            return

        ctx.api.get(f"/posts/{post_id}", path_template="/posts/{id}", module="community")
        comments = _get_comments(ctx, post_id)
        if not comments:
            return

        with_replies = [c for c in comments if (c.get("replyCount") or 0) > 0]
        target = ctx.rand.choice(with_replies) if with_replies else ctx.rand.choice(comments)
        comment_id = target.get("id")
        if comment_id:
            ctx.api.get(
                f"/comments/{comment_id}/replies",
                path_template="/comments/{id}/replies",
                module="community",
                params={"page": 0, "size": 20},
            )
    except Exception as exc:
        logger.warning("Lỗi view_post_detail (user=%s): %s", ctx.user.get("username"), exc)


def like_post(ctx: Context) -> None:
    """Thích hoặc bỏ thích một bài viết ngẫu nhiên."""
    try:
        posts = _get_posts(ctx, limit=20)
        if not posts:
            return

        post = ctx.rand.choice(posts)
        post_id = post.get("id")
        if not post_id:
            return

        if post.get("likedByMe"):
            ctx.api.delete(f"/posts/{post_id}/like", path_template="/posts/{id}/like", module="community")
        else:
            ctx.api.post(f"/posts/{post_id}/like", path_template="/posts/{id}/like", module="community")
    except Exception as exc:
        logger.warning("Lỗi like_post (user=%s): %s", ctx.user.get("username"), exc)


def comment_post(ctx: Context) -> None:
    """Bình luận vào một bài viết ngẫu nhiên (30% xác suất đính kèm ảnh nếu có)."""
    try:
        posts = _get_posts(ctx, limit=20)
        if not posts:
            return

        post = ctx.rand.choice(posts)
        post_id = post.get("id")
        if not post_id:
            return

        content = str(ctx.rand.choice(SAMPLE_COMMENTS))[:1000]
        payload: dict[str, Any] = {
            "postId": post_id,
            "content": content,
        }
        if ctx.rand.random() < 0.30:
            image_key = _upload_random_image(ctx)
            if image_key:
                payload["imageUrl"] = image_key

        ctx.api.post("/comments", path_template="/comments", module="community", json=payload)
    except Exception as exc:
        logger.warning("Lỗi comment_post (user=%s): %s", ctx.user.get("username"), exc)


def reply_comment(ctx: Context) -> None:
    """Trả lời một bình luận gốc (20% xác suất đính kèm ảnh nếu có)."""
    try:
        posts = _get_posts(ctx, limit=20)
        if not posts:
            return

        post = ctx.rand.choice(posts)
        post_id = post.get("id")
        if not post_id:
            return

        comments = _get_comments(ctx, post_id)
        if not comments:
            return

        parent = ctx.rand.choice(comments)
        parent_id = parent.get("id")
        if not parent_id:
            return

        content = str(ctx.rand.choice(SAMPLE_COMMENTS))[:1000]
        payload: dict[str, Any] = {
            "postId": post_id,
            "parentCommentId": parent_id,
            "content": content,
        }
        if ctx.rand.random() < 0.20:
            image_key = _upload_random_image(ctx)
            if image_key:
                payload["imageUrl"] = image_key

        ctx.api.post("/comments", path_template="/comments", module="community", json=payload)
    except Exception as exc:
        logger.warning("Lỗi reply_comment (user=%s): %s", ctx.user.get("username"), exc)


def like_comment(ctx: Context) -> None:
    """Thích hoặc bỏ thích một bình luận ngẫu nhiên."""
    try:
        posts = _get_posts(ctx, limit=20)
        if not posts:
            return

        post = ctx.rand.choice(posts)
        post_id = post.get("id")
        if not post_id:
            return

        comments = _get_comments(ctx, post_id)
        if not comments:
            return

        comment = ctx.rand.choice(comments)
        comment_id = comment.get("id")
        if not comment_id:
            return

        if comment.get("likedByMe"):
            ctx.api.delete(
                f"/comments/{comment_id}/like",
                path_template="/comments/{id}/like",
                module="community",
            )
        else:
            ctx.api.post(
                f"/comments/{comment_id}/like",
                path_template="/comments/{id}/like",
                module="community",
            )
    except Exception as exc:
        logger.warning("Lỗi like_comment (user=%s): %s", ctx.user.get("username"), exc)


def create_post(ctx: Context) -> None:
    """Đăng bài viết mới vào một nhóm cộng đồng (40% xác suất đính kèm 1-3 ảnh nếu có)."""
    try:
        groups_resp = ctx.api.get("/post-groups", path_template="/post-groups", module="community")
        groups = _extract_data(groups_resp)
        if not isinstance(groups, list) or not groups:
            return

        group = ctx.rand.choice(groups)
        group_id = group.get("id")
        if not group_id:
            return

        sample = ctx.rand.choice(SAMPLE_POSTS)
        media_urls: list[str] = []
        if ctx.rand.random() < 0.40:
            media_urls = _upload_random_images(ctx, 1, 3)

        ctx.api.post(
            "/posts",
            path_template="/posts",
            module="community",
            json={
                "groupId": group_id,
                "title": str(sample.get("title", "Chia sẻ học tập"))[:255],
                "content": str(sample.get("content", "Cùng luyện tập mỗi ngày nhé!"))[:2000],
                "mediaUrls": media_urls,
            },
        )
    except Exception as exc:
        logger.warning("Lỗi create_post (user=%s): %s", ctx.user.get("username"), exc)


def update_post(ctx: Context) -> None:
    """Cập nhật một bài viết của chính user hiện tại nếu tìm thấy trên bảng tin."""
    try:
        username = ctx.user.get("username")
        posts = _get_posts(ctx, limit=20)
        own_posts = [p for p in posts if (p.get("author") or {}).get("username") == username]
        if not own_posts:
            return

        post = ctx.rand.choice(own_posts)
        post_id = post.get("id")
        if not post_id:
            return

        sample = ctx.rand.choice(SAMPLE_POSTS)
        ctx.api.put(
            f"/posts/{post_id}",
            path_template="/posts/{id}",
            module="community",
            json={
                "title": str(sample.get("title", post.get("title", "Cập nhật bài viết")))[:255],
                "content": str(sample.get("content", post.get("content", "Nội dung đã cập nhật.")))[:2000],
                "mediaUrls": [],
            },
        )
    except Exception as exc:
        logger.warning("Lỗi update_post (user=%s): %s", ctx.user.get("username"), exc)


def delete_post(ctx: Context) -> None:
    """Xóa một bài viết của chính user hiện tại nếu tìm thấy trên bảng tin."""
    try:
        username = ctx.user.get("username")
        posts = _get_posts(ctx, limit=20)
        own_posts = [p for p in posts if (p.get("author") or {}).get("username") == username]
        if not own_posts:
            return

        post = ctx.rand.choice(own_posts)
        post_id = post.get("id")
        if post_id:
            ctx.api.delete(f"/posts/{post_id}", path_template="/posts/{id}", module="community")
    except Exception as exc:
        logger.warning("Lỗi delete_post (user=%s): %s", ctx.user.get("username"), exc)


def update_comment(ctx: Context) -> None:
    """Chỉnh sửa một bình luận của chính user hiện tại nếu tìm thấy."""
    try:
        username = ctx.user.get("username")
        posts = _get_posts(ctx, limit=10)
        for post in posts:
            post_id = post.get("id")
            if not post_id:
                continue
            comments = _get_comments(ctx, post_id)
            own_comments = [
                c for c in comments if (c.get("author") or {}).get("username") == username
            ]
            if own_comments:
                comment = ctx.rand.choice(own_comments)
                comment_id = comment.get("id")
                if comment_id:
                    ctx.api.put(
                        f"/comments/{comment_id}",
                        path_template="/comments/{id}",
                        module="community",
                        json={"content": str(ctx.rand.choice(SAMPLE_COMMENTS))[:1000]},
                    )
                return
    except Exception as exc:
        logger.warning("Lỗi update_comment (user=%s): %s", ctx.user.get("username"), exc)


def delete_comment(ctx: Context) -> None:
    """Xóa một bình luận của chính user hiện tại nếu tìm thấy."""
    try:
        username = ctx.user.get("username")
        posts = _get_posts(ctx, limit=10)
        for post in posts:
            post_id = post.get("id")
            if not post_id:
                continue
            comments = _get_comments(ctx, post_id)
            own_comments = [
                c for c in comments if (c.get("author") or {}).get("username") == username
            ]
            if own_comments:
                comment = ctx.rand.choice(own_comments)
                comment_id = comment.get("id")
                if comment_id:
                    ctx.api.delete(
                        f"/comments/{comment_id}",
                        path_template="/comments/{id}",
                        module="community",
                    )
                return
    except Exception as exc:
        logger.warning("Lỗi delete_comment (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS: list[Action] = [
    Action(name="community.browse_feed", fn=browse_feed),
    Action(name="community.view_post_detail", fn=view_post_detail),
    Action(name="community.like_post", fn=like_post),
    Action(name="community.comment_post", fn=comment_post),
    Action(name="community.reply_comment", fn=reply_comment),
    Action(name="community.like_comment", fn=like_comment),
    Action(name="community.create_post", fn=create_post),
    Action(name="community.update_post", fn=update_post),
    Action(name="community.delete_post", fn=delete_post),
    Action(name="community.update_comment", fn=update_comment),
    Action(name="community.delete_comment", fn=delete_comment),
]
