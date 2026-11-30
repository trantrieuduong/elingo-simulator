"""Các action giả lập thuộc domain report (báo cáo vi phạm và xem danh sách báo cáo)."""

from typing import Any

from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("REPORT_ACTIONS")

REPORT_DESCRIPTIONS: dict[str, tuple[str, ...]] = {
    "POST": (
        "Bài viết có nội dung không phù hợp với chủ đề học tập của nhóm.",
        "Nội dung bài đăng có dấu hiệu spam hoặc lặp lại nhiều lần.",
        "Bài viết chứa liên kết quảng cáo, bán khóa học trái phép.",
        "Chia sẻ tài liệu vi phạm bản quyền hoặc nguồn không rõ ràng.",
        "Tiêu đề và nội dung bài viết gây hiểu lầm, câu tương tác không cần thiết.",
        "Bài đăng chứa thông tin kiến thức sai lệch, dễ gây nhầm lẫn cho người mới học.",
        "Đăng bài sai chuyên mục quy định của cộng đồng.",
    ),
    "COMMENT": (
        "Bình luận chứa nội dung không liên quan đến bài viết hoặc spam.",
        "Ngôn từ trong bình luận chưa phù hợp với môi trường học tập chung.",
        "Bình luận có tính chất công kích cá nhân, thiếu tôn trọng người khác.",
        "Để lại bình luận quảng cáo dịch vụ, kéo nhóm ngoài luồng.",
        "Bình luận tiết lộ đáp án hoặc làm hỏng trải nghiệm tự học của người khác.",
        "Bình luận lặp lại cùng một nội dung ở nhiều bài viết khác nhau.",
    ),
    "DECK": (
        "Một số thẻ trong bộ từ vựng này có lỗi chính tả hoặc nghĩa chưa chính xác.",
        "Bộ từ vựng có nội dung trùng lặp, nhờ quản trị viên kiểm tra lại.",
        "Phiên âm hoặc ví dụ minh họa trong thẻ không khớp với từ vựng.",
        "Bộ thẻ chứa nội dung không phù hợp hoặc từ ngữ phản cảm.",
        "Tệp âm thanh (audio) của nhiều thẻ bị lỗi hoặc phát âm sai.",
        "Bộ từ vựng tạo ra chỉ để spam, không có giá trị học tập thực tế.",
        "Gắn sai nhãn trình độ hoặc chủ đề so với nội dung thực tế của bộ thẻ.",
    ),
}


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


def _pick_target(ctx: Context) -> tuple[str, int] | None:
    """Chọn ngẫu nhiên một đối tượng hợp lệ (POST, COMMENT hoặc DECK) để báo cáo."""
    target_type = ctx.rand.choice(["POST", "COMMENT", "DECK"])

    if target_type == "DECK":
        resp = ctx.api.get(
            "/decks",
            path_template="/decks",
            module="report",
            params={"page": 0, "size": 20, "ownerType": "SYSTEM"},
        )
        data = _extract_data(resp)
        items = (data or {}).get("content") if isinstance(data, dict) else None
        if items:
            deck_id = ctx.rand.choice(items).get("id")
            if deck_id:
                return ("DECK", int(deck_id))
        return None

    posts_resp = ctx.api.get(
        "/posts",
        path_template="/posts",
        module="report",
        params={"limit": 20},
    )
    posts_data = _extract_data(posts_resp)
    posts = (posts_data or {}).get("items") if isinstance(posts_data, dict) else None
    if not posts:
        return None

    post = ctx.rand.choice(posts)
    post_id = post.get("id")
    if not post_id:
        return None

    if target_type == "POST":
        return ("POST", int(post_id))

    comments_resp = ctx.api.get(
        f"/posts/{post_id}/comments",
        path_template="/posts/{id}/comments",
        module="report",
        params={"page": 0, "size": 20},
    )
    comments_data = _extract_data(comments_resp)
    comments = (comments_data or {}).get("content") if isinstance(comments_data, dict) else None
    if comments:
        comment_id = ctx.rand.choice(comments).get("id")
        if comment_id:
            return ("COMMENT", int(comment_id))
    return None


def create_report(ctx: Context) -> None:
    """Gửi báo cáo vi phạm đối với bài viết, bình luận hoặc bộ từ vựng."""
    try:
        target = _pick_target(ctx)
        if target is None:
            return

        target_type, target_id = target
        description = ctx.rand.choice(REPORT_DESCRIPTIONS[target_type])
        ctx.api.post(
            "/reports",
            path_template="/reports",
            module="report",
            json={
                "targetType": target_type,
                "targetId": target_id,
                "description": description,
                "imageUrls": [],
            },
        )
    except Exception as exc:
        logger.warning("Lỗi create_report (user=%s): %s", ctx.user.get("username"), exc)


def list_my_reports(ctx: Context) -> None:
    """Lấy danh sách báo cáo đã gửi của user và xem chi tiết 1 báo cáo nếu có."""
    try:
        resp = ctx.api.get(
            "/reports",
            path_template="/reports",
            module="report",
            params={"page": 0, "size": 10},
        )
        data = _extract_data(resp)
        if not isinstance(data, dict):
            return

        items = data.get("content") or []
        if not items:
            return

        report_id = ctx.rand.choice(items).get("id")
        if report_id:
            ctx.api.get(
                f"/reports/{report_id}",
                path_template="/reports/{id}",
                module="report",
            )
    except Exception as exc:
        logger.warning("Lỗi list_my_reports (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS: list[Action] = [
    Action(name="report.create_report", fn=create_report),
    Action(name="report.list_my_reports", fn=list_my_reports),
]
