from alza_gateway import policy

# Spends money, changes the account, publishes under the owner's name, or
# reopens what the policy closed.
NEVER = {
    "place_order", "web_place_order", "cancel_order", "pay_after_order", "web_pay_after_order",
    "register", "change_password", "two_factor_set", "phone_change", "email_change", "delete_account",
    "address_upsert", "address_delete", "review_submit", "subscription_activate", "upload_attachment",
    "auth_start", "auth_exchange", "set_toolset", "list_toolsets", "mobile_read", "chat_send",
}


def test_dangerous_tools_stay_out():
    assert not NEVER & policy.ALLOWED_TOOLS


def test_publishing_actions_stay_out():
    assert not {"submit_discussion", "send_feedback", "rate_discussion", "gdpr_export"} & policy.ALLOWED_MUTATION_ACTIONS


def test_check_call():
    assert policy.check_call("get_product", {"code": "X"}) is None
    assert policy.check_call("mutate_list", {"action": "coupon_add"}) is None
    assert "not available" in policy.check_call("web_place_order", {})
    assert "not available" in policy.check_call("mutate_list", {"action": "submit_discussion"})
    assert "not available" in policy.check_call("prepare_mutation", None)
