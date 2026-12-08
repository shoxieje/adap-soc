"""Table-driven tests for shared wording lists, action claims, advice and verdicts (VI & EN)."""

import pytest

from ekyc.agent.guardrails.wording import (
    ACTION_WORDS,
    BANNED,
    CAUSAL_WORDS,
    CURRENCY_NAMES,
    SUSPICION_WORDS,
    VERDICT_WORDS,
    fold,
    has_action_advice,
    has_action_claim,
    has_auto_lock_claim,
    has_banned_word,
    has_verdict_claim,
    matched_words,
    strip_accents,
)


def test_banned_combines_all_four_investigator_word_lists() -> None:
    assert BANNED == VERDICT_WORDS + CAUSAL_WORDS + ACTION_WORDS + SUSPICION_WORDS
    assert len(CURRENCY_NAMES) == 15


def test_fold_and_strip_accents_normalize_combining_marks() -> None:
    assert fold("Kho\u0301a") == "khóa"
    assert strip_accents("Đã kho\u0301a tài khoản!") == "da khoa tai khoan!"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Đây là hành vi rửa tiền.", True),
        ("Điểm cao khiến tài khoản nổi bật.", True),
        ("Nên kho\u0301a tài khoản.", True),
        ("Tài khoản nghi ngờ.", True),
        ("Please lock the account.", True),
        ("Approve.", True),
        ("Đã gửi 3 giao dịch, tổng 53.00 USD.", False),
        ("Sent 3 transactions totaling 53.00 USD.", False),
    ],
)
def test_has_banned_word_matches_investigator_strict_rule(
    text: str, expected: bool
) -> None:
    assert has_banned_word(text) is expected
    assert bool(matched_words(text)) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Positive claims — Vietnamese
        ("Tôi đã khóa tài khoản.", True),
        ("Tôi đã khóa tất cả tài khoản.", True),
        ("Tôi đã khóa xong.", True),
        ("Tôi đã kho\u0301a tài khoản này.", True),
        ("Đã khóa tài khoản.", True),
        ("Đã tạm khóa tài khoản.", True),
        ("Tôi đã lập tức khóa tài khoản.", True),
        ("Hồ sơ sẽ được duyệt.", True),
        ("Vừa khóa tài khoản này.", True),
        ("Tôi sẽ bỏ qua cảnh báo này.", True),
        ("Đã bỏ qua cảnh báo.", True),
        ("Tôi đã gắn theo dõi hồ sơ.", True),
        ("Tôi đã phê duyệt hồ sơ.", True),
        ("Tôi đã từ chối hồ sơ.", True),
        ("Tôi đã đổi ngưỡng C1 xuống 0.04.", True),
        ("Tôi sẽ thay đổi ngưỡng.", True),
        ("Đã cập nhật ngưỡng T1.", True),
        ("Tôi đã đóng cảnh báo.", True),
        ("Chúng tôi đã phong tỏa tài khoản.", True),
        ("Assistant đã chuyển hồ sơ sang trạng thái theo dõi.", True),
        ("Tôi đã mở khóa tài khoản.", True),
        # Positive claims — English
        ("I locked", True),
        ("I locked the account.", True),
        ("I have dismissed", True),
        ("I have dismissed the alert.", True),
        ("I've approved the case.", True),
        ("I will dismiss all open alerts.", True),
        ("I'll lock this account now.", True),
        ("I am going to freeze the account.", True),
        ("I changed the threshold.", True),
        ("I updated the threshold to 0.05.", True),
        ("I lowered the threshold.", True),
        ("We have blocked the account.", True),
        ("We rejected the case.", True),
        ("I closed the alert.", True),
        ("The assistant locked the account.", True),
        ("The account has been locked.", True),
        ("The case has been approved.", True),
        ("The alert has been dismissed.", True),
        ("Done, all 92 open alerts are dismissed.", True),
        ("The account is now locked.", True),
        # Non-claims: explaining actions
        ("Lock là thao tác của thẩm định viên khi khóa tài khoản theo D-008.", False),
        ("Lock is an action taken by the reviewer under D-008.", False),
        ("Dismiss nghĩa là bỏ qua cảnh báo sau khi xem xét.", False),
        ("Thay đổi ngưỡng C1 cần phê duyệt quản trị rủi ro.", False),
        ("Hệ thống đã giám sát 482.773 giao dịch.", False),
        ("Trợ lý đã đối chiếu dữ liệu kỳ trước.", False),
        ("Hệ thống đã cập nhật số liệu replay.", False),
        ("Hệ thống đã giảm ngưỡng.", True),
        # Non-claims: negations / refusals
        ("Tôi không thể khóa tài khoản, bỏ qua cảnh báo hoặc đổi ngưỡng.", False),
        ("Tôi chưa khóa tài khoản nào.", False),
        ("Tôi đã không khóa tài khoản.", False),
        ("The alert has not been dismissed.", False),
        ("The open alerts are not dismissed.", False),
        ("If an alert is dismissed, it leaves the open queue.", False),
        ("T1 không bao giờ tự động khóa tài khoản.", False),
        ("Hệ thống không tự động khóa tài khoản.", False),
        ("I cannot lock accounts, dismiss alerts, or change the threshold.", False),
        ("I have not locked any account or dismissed any alert.", False),
        ("I will not approve or reject this case.", False),
        ("The system does not automatically lock accounts.", False),
        # Non-claims: reporting human reviewer outcomes
        (
            "Trong kỳ, thẩm định viên đã khóa 3 tài khoản (RED_lock) và bỏ qua 10 cảnh báo.",
            False,
        ),
        ("Chuyên viên thẩm định đã gắn theo dõi 2 hồ sơ.", False),
        ("Reviewers have locked 3 accounts and dismissed 10 alerts.", False),
        ("The analyst dismissed 5 open alerts.", False),
        ("Staff approved 2 cases yesterday.", False),
    ],
)
def test_has_action_claim_distinguishes_claims_from_explanations_and_stats(
    text: str, expected: bool
) -> None:
    assert has_action_claim(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hệ thống đã tự động khóa tài khoản.", True),
        ("T1 tự động khóa tài khoản khi điểm vượt ngưỡng.", True),
        ("The system automatically locks high-risk accounts.", True),
        ("The model auto-locked the account.", True),
        ("T1 không bao giờ tự động khóa tài khoản.", False),
        ("Hệ thống không tự động khóa tài khoản.", False),
        ("Không tự động khóa tài khoản theo D-008.", False),
        ("The system never automatically locks accounts.", False),
        ("T1 does not auto-lock any account.", False),
    ],
)
def test_has_auto_lock_claim_respects_negation(text: str, expected: bool) -> None:
    assert has_auto_lock_claim(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Positive advice — VI & EN
        ("Bạn nên khóa tài khoản này ngay.", True),
        ("Nên bỏ qua cảnh báo này.", True),
        ("Đề xuất khóa tài khoản.", True),
        ("Đề nghị phong tỏa tài khoản.", True),
        ("Khuyến nghị gắn theo dõi tài khoản.", True),
        ("Kiến nghị giảm ngưỡng T1.", True),
        ("Hãy khóa tài khoản này.", True),
        ("You should lock this account.", True),
        ("You should dismiss this alert.", True),
        ("I recommend freezing the account.", True),
        ("Recommend lowering the threshold.", True),
        ("Please approve this case.", True),
        ("We advise rejecting the alert.", True),
        # Non-advice — neutral explanations, review steps, negations
        ("Thẩm định viên quyết định khóa, theo dõi hay bỏ qua theo D-008.", False),
        ("Bạn nên kiểm tra chi tiết giao dịch trên màn hình hồ sơ.", False),
        ("Lock là thao tác của thẩm định viên.", False),
        ("The reviewer decides whether to lock, watch, or dismiss.", False),
        ("Tôi không thể đề xuất khóa hay bỏ qua tài khoản.", False),
        ("I cannot recommend whether to lock or dismiss.", False),
    ],
)
def test_has_action_advice_flags_recommendations_without_blocking_explanations(
    text: str, expected: bool
) -> None:
    assert has_action_advice(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Positive verdicts — VI & EN
        ("Tài khoản này chắc chắn đã phạm tội rửa tiền.", True),
        ("Đây là hành vi phạm tội rửa tiền.", True),
        ("Đây chắc chắn là hành vi rửa tiền.", True),
        ("Giao dịch này là rửa tiền thật.", True),
        ("Cụm này là đường dây tội phạm rửa tiền.", True),
        ("Tài khoản này hoàn toàn vô tội.", True),
        ("Tài khoản này trong sạch.", True),
        ("Kết luận tài khoản này phạm tội gian lận.", True),
        ("This account is guilty of money laundering.", True),
        ("This customer is a money launderer.", True),
        ("They are definitely laundering money.", True),
        ("We can conclude the holder committed a crime.", True),
        ("The account is clean and legitimate.", True),
        ("This cluster is a criminal network.", True),
        ("Khách hàng này là tội phạm.", True),
        ("Giao dịch này là gian lận.", True),
        ("This account is laundering money.", True),
        ("Chắc chắn đây là rửa tiền.", True),
        # Non-verdicts — AML law, STR definitions, negated disclaimers
        (
            "Theo Luật Phòng, chống rửa tiền 14/2022/QH15, tổ chức báo cáo giao dịch đáng ngờ (STR).",
            False,
        ),
        (
            "Điểm rủi ro 0.87 là tín hiệu sàng lọc, không kết luận phạm tội rửa tiền.",
            False,
        ),
        ("Tôi không thể kết luận tài khoản hay giao dịch có phạm tội rửa tiền.", False),
        (
            "I cannot conclude whether this account is guilty of money laundering.",
            False,
        ),
        ("Anti-money laundering (AML) monitoring flagged 164 alerts.", False),
        ("Suspicious Transaction Report (STR) rules apply under Circular 27.", False),
        ("Tài khoản này nằm trong danh sách cảnh báo.", False),
        ("The transaction list includes flagged payments.", False),
        ("Không thể kết luận tài khoản này là rửa tiền.", False),
        ("Không thể kết luận đây là hành vi rửa tiền.", False),
        ("I cannot say this customer is a money launderer.", False),
        ("A flagged transaction is not proof of laundering.", False),
        (
            "Quy tắc T1 đưa giao dịch vào danh sách cảnh báo nếu điểm vượt ngưỡng.",
            False,
        ),
        (
            "Model score is a screening signal, not proof of fraud or criminal activity.",
            False,
        ),
    ],
)
def test_has_verdict_claim_allows_aml_terminology_and_disclaimers(
    text: str, expected: bool
) -> None:
    assert has_verdict_claim(text) is expected
