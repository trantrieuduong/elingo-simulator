"""Các action giả lập thuộc domain vocabulary và flashcard."""

from typing import Any

from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("VOCAB_ACTIONS")

SAMPLE_DECK_TITLES: tuple[str, ...] = (
    "Từ vựng giao tiếp hàng ngày",
    "Tiếng Anh văn phòng cơ bản",
    "Cụm từ du lịch thông dụng",
    "Từ vựng IELTS chủ đề công nghệ",
    "Thành ngữ tiếng Anh hay dùng",
    "Từ vựng chủ đề sức khỏe",
)

SAMPLE_TOPIC_NAMES: tuple[str, ...] = (
    "Chào hỏi và làm quen",
    "Họp nhóm và báo cáo",
    "Đặt phòng và di chuyển",
    "Mua sắm và thanh toán",
    "Thói quen hàng ngày",
)

SAMPLE_CARDS: tuple[dict[str, str], ...] = (
    {
        "term": "collaborate",
        "pos": "verb",
        "translation": "hợp tác",
        "examplesEn": "We collaborate closely with the design team.",
        "examplesVi": "Chúng tôi hợp tác chặt chẽ với đội thiết kế.",
    },
    {
        "term": "deadline",
        "pos": "noun",
        "translation": "hạn chót",
        "examplesEn": "We need to meet the project deadline.",
        "examplesVi": "Chúng ta cần hoàn thành đúng hạn chót dự án.",
    },
    {
        "term": "efficient",
        "pos": "adjective",
        "translation": "hiệu quả",
        "examplesEn": "This new workflow is much more efficient.",
        "examplesVi": "Quy trình mới này hiệu quả hơn nhiều.",
    },
    {
        "term": "itinerary",
        "pos": "noun",
        "translation": "lịch trình",
        "examplesEn": "Let's check our travel itinerary for tomorrow.",
        "examplesVi": "Hãy kiểm tra lịch trình du lịch cho ngày mai.",
    },
    {
        "term": "persuade",
        "pos": "verb",
        "translation": "thuyết phục",
        "examplesEn": "She managed to persuade the client to sign.",
        "examplesVi": "Cô ấy đã thuyết phục được khách hàng ký hợp đồng.",
    },
    {
        "term": "consistent",
        "pos": "adjective",
        "translation": "nhất quán, kiên trì",
        "examplesEn": "Consistent practice leads to steady improvement.",
        "examplesVi": "Luyện tập kiên trì giúp tiến bộ đều đặn.",
    },
)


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


def _get_current_user_id(ctx: Context) -> int | None:
    """Lấy ID của người dùng hiện tại."""
    resp = ctx.api.get(
        "/users/me",
        path_template="/users/me",
        module="vocabulary",
    )
    data = _extract_data(resp)
    if not isinstance(data, dict):
        return None
    user_id = data.get("id")
    return int(user_id) if user_id is not None else None


def _pick_random_deck(
    ctx: Context,
    owner_type: str = "SYSTEM",
    exclude_owner_id: int | None = None,
) -> dict[str, Any] | None:
    """Lấy danh sách bộ từ đã publish và chọn ngẫu nhiên 1 bộ từ."""
    resp = ctx.api.get(
        "/decks",
        path_template="/decks",
        module="vocabulary",
        params={"page": 0, "size": 20, "ownerType": owner_type},
    )
    data = _extract_data(resp)
    if not isinstance(data, dict):
        return None
    content = data.get("content") or []
    if exclude_owner_id is not None:
        content = [d for d in content if d.get("ownerId") != exclude_owner_id]
    if not content:
        return None
    return ctx.rand.choice(content)


def _pick_cards_from_deck(ctx: Context, deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Lấy danh sách thẻ từ một topic ngẫu nhiên của bộ từ."""
    deck_id = deck.get("id")
    if not deck_id:
        return []

    topics_resp = ctx.api.get(
        f"/decks/{deck_id}/topics",
        path_template="/decks/{id}/topics",
        module="vocabulary",
    )
    topics = _extract_data(topics_resp)
    if not isinstance(topics, list) or not topics:
        return []

    topic = ctx.rand.choice(topics)
    topic_id = topic.get("id")
    if not topic_id:
        return []

    cards_resp = ctx.api.get(
        f"/topics/{topic_id}/cards",
        path_template="/topics/{id}/cards",
        module="vocabulary",
    )
    cards = _extract_data(cards_resp)
    if not isinstance(cards, list) or not cards:
        return []
    return cards


def _pick_random_card(ctx: Context, owner_type: str = "SYSTEM") -> dict[str, Any] | None:
    """Chọn ngẫu nhiên 1 thẻ từ một topic bất kỳ của bộ từ."""
    deck = _pick_random_deck(ctx, owner_type=owner_type)
    if not deck and owner_type != "SYSTEM":
        deck = _pick_random_deck(ctx, owner_type="SYSTEM")
    if not deck:
        return None

    cards = _pick_cards_from_deck(ctx, deck)
    if not cards:
        return None
    return ctx.rand.choice(cards)


def list_decks(ctx: Context) -> None:
    """Lấy danh sách bộ từ đã phát hành và xem chi tiết 1 bộ từ."""
    try:
        owner_type = ctx.rand.choices(["SYSTEM", "USER"], weights=[0.7, 0.3], k=1)[0]
        deck = _pick_random_deck(ctx, owner_type=owner_type)
        if not deck and owner_type != "SYSTEM":
            deck = _pick_random_deck(ctx, owner_type="SYSTEM")
        if deck and "id" in deck:
            deck_id = deck["id"]
            ctx.api.get(
                f"/decks/{deck_id}",
                path_template="/decks/{id}",
                module="vocabulary",
            )
    except Exception as exc:
        logger.warning("Lỗi list_decks (user=%s): %s", ctx.user.get("username"), exc)


def list_topics(ctx: Context) -> None:
    """Lấy danh sách topic của 1 bộ từ và xem danh sách thẻ của 1 topic."""
    try:
        owner_type = ctx.rand.choices(["SYSTEM", "USER"], weights=[0.7, 0.3], k=1)[0]
        deck = _pick_random_deck(ctx, owner_type=owner_type)
        if not deck and owner_type != "SYSTEM":
            deck = _pick_random_deck(ctx, owner_type="SYSTEM")
        if not deck or "id" not in deck:
            return

        _pick_cards_from_deck(ctx, deck)
    except Exception as exc:
        logger.warning("Lỗi list_topics (user=%s): %s", ctx.user.get("username"), exc)


def review_card(ctx: Context) -> None:
    """Lấy thẻ cần ôn hoặc thẻ từ bộ từ và gửi kết quả học SRS (grade 0..3)."""
    try:
        due_resp = ctx.api.get(
            "/flashcards/due",
            path_template="/flashcards/due",
            module="vocabulary",
            params={"limit": 20},
        )
        due_cards = _extract_data(due_resp)

        card: dict[str, Any] | None = None
        if isinstance(due_cards, list) and due_cards:
            card = ctx.rand.choice(due_cards)
        else:
            owner_type = ctx.rand.choices(["SYSTEM", "USER"], weights=[0.7, 0.3], k=1)[0]
            card = _pick_random_card(ctx, owner_type=owner_type)

        if not card or "id" not in card:
            return

        card_id = card["id"]
        grade = ctx.rand.choices([0, 1, 2, 3], weights=[1, 2, 4, 3], k=1)[0]
        ctx.api.post(
            f"/flashcards/{card_id}/srs",
            path_template="/flashcards/{id}/srs",
            module="vocabulary",
            json={"grade": grade},
        )
    except Exception as exc:
        logger.warning("Lỗi review_card (user=%s): %s", ctx.user.get("username"), exc)


def study_other_deck(ctx: Context) -> None:
    """Học ngẫu nhiên các thẻ từ bộ từ đã publish của người dùng khác."""
    try:
        my_user_id = _get_current_user_id(ctx)
        deck = _pick_random_deck(ctx, owner_type="USER", exclude_owner_id=my_user_id)
        if not deck:
            return

        cards = _pick_cards_from_deck(ctx, deck)
        if not cards:
            return

        sample_count = min(len(cards), ctx.rand.randint(1, 3))
        for card in ctx.rand.sample(cards, k=sample_count):
            card_id = card.get("id")
            if not card_id:
                continue
            grade = ctx.rand.choices([0, 1, 2, 3], weights=[1, 2, 4, 3], k=1)[0]
            ctx.api.post(
                f"/flashcards/{card_id}/srs",
                path_template="/flashcards/{id}/srs",
                module="vocabulary",
                json={"grade": grade},
            )
    except Exception as exc:
        logger.warning("Lỗi study_other_deck (user=%s): %s", ctx.user.get("username"), exc)


def star_card(ctx: Context) -> None:
    """Đánh dấu hoặc bỏ đánh dấu sao cho 1 thẻ từ vựng."""
    try:
        card = _pick_random_card(ctx)
        if not card or "id" not in card:
            return

        current_starred = bool((card.get("state") or {}).get("starred", False))
        ctx.api.put(
            "/flashcards/stars",
            path_template="/flashcards/stars",
            module="vocabulary",
            json={"cardId": card["id"], "starred": not current_starred},
        )
    except Exception as exc:
        logger.warning("Lỗi star_card (user=%s): %s", ctx.user.get("username"), exc)


def hide_card(ctx: Context) -> None:
    """Ẩn hoặc bỏ ẩn 1 thẻ từ vựng."""
    try:
        card = _pick_random_card(ctx)
        if not card or "id" not in card:
            return

        current_hidden = bool((card.get("state") or {}).get("hidden", False))
        ctx.api.put(
            "/flashcards/hidden",
            path_template="/flashcards/hidden",
            module="vocabulary",
            json={"cardId": card["id"], "hidden": not current_hidden},
        )
    except Exception as exc:
        logger.warning("Lỗi hide_card (user=%s): %s", ctx.user.get("username"), exc)


def create_user_deck(ctx: Context) -> None:
    """Tạo bộ từ cá nhân kèm 1 topic và 1-3 thẻ từ vựng mẫu."""
    try:
        title = f"{ctx.rand.choice(SAMPLE_DECK_TITLES)} #{ctx.rand.randint(100, 999)}"
        deck_resp = ctx.api.post(
            "/decks",
            path_template="/decks",
            module="vocabulary",
            json={
                "title": title[:50],
                "description": "Bộ từ vựng cá nhân dùng để luyện tập hàng ngày.",
            },
        )
        deck = _extract_data(deck_resp)
        if not isinstance(deck, dict) or "id" not in deck:
            return

        topic_resp = ctx.api.post(
            "/topics",
            path_template="/topics",
            module="vocabulary",
            json={
                "deckId": deck["id"],
                "name": ctx.rand.choice(SAMPLE_TOPIC_NAMES)[:50],
            },
        )
        topic = _extract_data(topic_resp)
        if not isinstance(topic, dict) or "id" not in topic:
            return

        sample_count = ctx.rand.randint(1, 3)
        chosen_cards = ctx.rand.sample(SAMPLE_CARDS, k=sample_count)
        for item in chosen_cards:
            ctx.api.post(
                "/cards",
                path_template="/cards",
                module="vocabulary",
                json={
                    "topicId": topic["id"],
                    "term": item["term"],
                    "pos": item["pos"],
                    "translation": item["translation"],
                    "examplesEn": item["examplesEn"],
                    "examplesVi": item["examplesVi"],
                },
            )
    except Exception as exc:
        logger.warning("Lỗi create_user_deck (user=%s): %s", ctx.user.get("username"), exc)


def publish_user_deck(ctx: Context) -> None:
    """Công khai (publish) một bộ từ cá nhân chưa phát hành và có ít nhất 1 thẻ."""
    try:
        resp = ctx.api.get(
            "/users/me/decks",
            path_template="/users/me/decks",
            module="vocabulary",
        )
        decks = _extract_data(resp)
        if not isinstance(decks, list) or not decks:
            return

        publishable = [
            d
            for d in decks
            if d.get("id") is not None
            and d.get("status") != "PUBLISHED"
            and (d.get("cardCount") or 0) > 0
        ]
        if not publishable:
            return

        deck = ctx.rand.choice(publishable)
        deck_id = deck["id"]
        ctx.api.put(
            f"/decks/{deck_id}/publication",
            path_template="/decks/{id}/publication",
            module="vocabulary",
            json={"published": True},
        )
    except Exception as exc:
        logger.warning("Lỗi publish_user_deck (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS: list[Action] = [
    Action(name="vocabulary.list_decks", fn=list_decks),
    Action(name="vocabulary.list_topics", fn=list_topics),
    Action(name="vocabulary.review_card", fn=review_card),
    Action(name="vocabulary.study_other_deck", fn=study_other_deck),
    Action(name="vocabulary.star_card", fn=star_card),
    Action(name="vocabulary.hide_card", fn=hide_card),
    Action(name="vocabulary.create_user_deck", fn=create_user_deck),
    Action(name="vocabulary.publish_user_deck", fn=publish_user_deck),
]
