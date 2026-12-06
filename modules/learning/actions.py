"""Các action giả lập thuộc domain learning (lesson, dictation, shadowing)."""

import mimetypes
from pathlib import Path
from typing import Any

from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("LEARNING_ACTIONS")

AUDIOS_DIR = Path(__file__).resolve().parents[2] / "data" / "audios"
ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".m4a"}


def _extract_data(response: Any) -> Any:
    """Trích xuất trường data từ ApiResponse nếu response hợp lệ."""
    if response is None or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    if not isinstance(payload, dict) or not payload.get("success"):
        return None
    return payload.get("data")


def _pick_random_lesson(ctx: Context) -> dict[str, Any] | None:
    """Lấy danh sách bài học đã publish (phân trang 1-based) và chọn ngẫu nhiên 1 bài."""
    page = ctx.rand.randint(1, 3)
    resp = ctx.api.get(
        "/lessons",
        path_template="/lessons",
        module="learning",
        params={"page": page, "size": 9},
    )
    data = _extract_data(resp)
    content = data.get("content") if isinstance(data, dict) else None
    if not content and page > 1:
        resp = ctx.api.get(
            "/lessons",
            path_template="/lessons",
            module="learning",
            params={"page": 1, "size": 9},
        )
        data = _extract_data(resp)
        content = data.get("content") if isinstance(data, dict) else None
    if not content:
        return None
    return ctx.rand.choice(content)


def _get_lesson_segments(ctx: Context, lesson_id: int) -> list[dict[str, Any]]:
    """Lấy danh sách segment của một bài học."""
    resp = ctx.api.get(
        f"/lessons/{lesson_id}/segments",
        path_template="/lessons/{lessonId}/segments",
        module="learning",
    )
    data = _extract_data(resp)
    if not isinstance(data, list):
        return []
    return [seg for seg in data if isinstance(seg, dict) and seg.get("id") is not None]


def _upload_random_audio(ctx: Context) -> str | None:
    """Chọn ngẫu nhiên 1 file audio trong data/audios/, upload qua R2 và verify lấy verifiedFileKey."""
    if not AUDIOS_DIR.exists():
        return None

    audio_files = [
        p
        for p in AUDIOS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in ALLOWED_AUDIO_EXTS
    ]
    if not audio_files:
        return None

    audio_path = ctx.rand.choice(audio_files)
    content_type, _ = mimetypes.guess_type(audio_path.name)
    if not content_type:
        content_type = "audio/wav"

    audio_bytes = audio_path.read_bytes()
    if not audio_bytes:
        return None

    presign_resp = ctx.api.post(
        "/files/presigned-urls",
        path_template="/files/presigned-urls",
        module="file",
        json={"fileType": content_type, "fileSize": len(audio_bytes)},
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
        content=audio_bytes,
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


def _build_words_accuracy(ctx: Context, transcript: str) -> list[dict[str, Any]]:
    """Tạo danh sách wordsAccuracy hợp lệ từ transcriptNormalized của segment."""
    words = [w.strip()[:100] for w in transcript.split() if w.strip()]
    if not words:
        words = ["practice"]
    return [
        {
            "word": word,
            "accuracy": ctx.rand.randint(60, 100),
        }
        for word in words[:100]
    ]


def browse_lessons(ctx: Context) -> None:
    """Duyệt danh sách bài học đã publish."""
    try:
        page = ctx.rand.randint(1, 3)
        ctx.api.get(
            "/lessons",
            path_template="/lessons",
            module="learning",
            params={"page": page, "size": 9},
        )
    except Exception as exc:
        logger.warning("Lỗi browse_lessons (user=%s): %s", ctx.user.get("username"), exc)


def view_lesson_detail(ctx: Context) -> None:
    """Xem chi tiết một bài học và danh sách segment."""
    try:
        lesson = _pick_random_lesson(ctx)
        if not lesson:
            return
        lesson_id = lesson.get("id")
        if lesson_id is None:
            return

        detail_resp = ctx.api.get(
            f"/lessons/{lesson_id}",
            path_template="/lessons/{lessonId}",
            module="learning",
        )
        if _extract_data(detail_resp) is None:
            return

        _get_lesson_segments(ctx, int(lesson_id))
    except Exception as exc:
        logger.warning("Lỗi view_lesson_detail (user=%s): %s", ctx.user.get("username"), exc)


def submit_dictation(ctx: Context) -> None:
    """Nộp kết quả nghe chép chính tả cho một segment ngẫu nhiên."""
    try:
        lesson = _pick_random_lesson(ctx)
        if not lesson:
            return
        lesson_id = lesson.get("id")
        if lesson_id is None:
            return

        segments = _get_lesson_segments(ctx, int(lesson_id))
        if not segments:
            return

        segment = ctx.rand.choice(segments)
        segment_id = segment.get("id")
        if segment_id is None:
            return

        ctx.api.patch(
            f"/lessons/{lesson_id}/segments/{segment_id}/dictation-progress",
            path_template="/lessons/{lessonId}/segments/{segmentId}/dictation-progress",
            module="learning",
            json={
                "attemptCount": ctx.rand.randint(1, 4),
                "hintUsedCount": ctx.rand.randint(0, 3),
            },
        )
    except Exception as exc:
        logger.warning("Lỗi submit_dictation (user=%s): %s", ctx.user.get("username"), exc)


def _pick_shadowing_segment(ctx: Context, segments: list[dict[str, Any]]) -> dict[str, Any]:
    """Ưu tiên chọn ngẫu nhiên segment chưa shadowing, fallback về chọn ngẫu nhiên toàn bộ."""
    unshadowed = [
        seg
        for seg in segments
        if not isinstance(seg.get("userProgress"), dict)
        or (seg["userProgress"].get("shadowingAttemptCount") or 0) == 0
    ]
    pool = unshadowed if unshadowed else segments
    return ctx.rand.choice(pool)


def submit_shadowing(ctx: Context) -> None:
    """Upload audio mẫu và nộp kết quả luyện nói shadowing cho một segment."""
    try:
        lesson = _pick_random_lesson(ctx)
        if not lesson:
            return
        lesson_id = lesson.get("id")
        if lesson_id is None:
            return

        segments = _get_lesson_segments(ctx, int(lesson_id))
        if not segments:
            return

        segment = _pick_shadowing_segment(ctx, segments)
        segment_id = segment.get("id")
        if segment_id is None:
            return

        audio_key = _upload_random_audio(ctx)
        if not audio_key:
            logger.warning(
                "Không upload được audio mẫu cho submit_shadowing (user=%s, lesson_id=%s)",
                ctx.user.get("username"),
                lesson_id,
            )
            return

        transcript = str(segment.get("transcriptNormalized") or segment.get("transcriptOriginal") or "")
        words_accuracy = _build_words_accuracy(ctx, transcript)
        score = ctx.rand.randint(65, 98)

        resp = ctx.api.patch(
            f"/lessons/{lesson_id}/segments/{segment_id}/shadowing-progress",
            path_template="/lessons/{lessonId}/segments/{segmentId}/shadowing-progress",
            module="learning",
            json={
                "attemptCount": ctx.rand.randint(1, 3),
                "score": score,
                "wordsAccuracy": words_accuracy,
                "audioUrl": audio_key,
            },
        )
        if resp is None or resp.status_code >= 400:
            status = resp.status_code if resp is not None else "NETWORK_ERROR"
            logger.warning(
                "Nộp shadowing thất bại (user=%s, lesson_id=%s, segment_id=%s, status=%s)",
                ctx.user.get("username"),
                lesson_id,
                segment_id,
                status,
            )
    except Exception as exc:
        logger.warning("Lỗi submit_shadowing (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS = [
    Action(name="learning.browse_lessons", fn=browse_lessons),
    Action(name="learning.view_lesson_detail", fn=view_lesson_detail),
    Action(name="learning.submit_dictation", fn=submit_dictation),
    Action(name="learning.submit_shadowing", fn=submit_shadowing),
]
