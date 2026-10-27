"""What an agent on the other end of this connector may do on the Alza account.

One list, enforced twice: the gateway filters `tools/list` and refuses calls
outside it, and the same lists are handed to the Alza server as
ALZA_TOOLS_ALLOW / ALZA_MUTATION_ACTIONS_ALLOW, which removes the other tools
and refuses the other mutation tokens itself. Either layer alone is enough;
both together survive a bug in one of them.

The line: browse, fill the basket, watch prices, read orders. Nothing that
spends money, changes the account or publishes something under the owner's
name — those stay in the Alza app, where the owner does them by hand.
"""

from __future__ import annotations

ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        # Catalog — read-only, no account needed.
        "search_products",
        "get_product",
        "compare_products",
        "get_product_reviews",
        "recommend_alternatives",
        "find_pickup_points",
        "list_categories",
        "list_category_filters",
        "get_deals",
        "autocomplete",
        # Account status and the one-time token issuer for the writes below.
        # Sign-in (auth_start / auth_exchange) is `make auth-alza`, not a tool:
        # an agent must not be able to switch the server to another account.
        "account_status",
        "prepare_mutation",
        # Basket and pickup point, up to the checkout preview. Placing the
        # order is not here: that is done in the Alza app.
        "cart",
        "add_to_cart",
        "delivery_options",
        "select_pickup_point",
        "checkout_preview",
        "mutate_list",
        "web_add_to_cart",
        "web_cart",
        "web_pickup_places",
        # Price and stock watchdogs ("Hlídací pes").
        "watchdog_list",
        "watchdog_set",
        "watchdog_delete",
        # Order and claim history, read-only.
        "order",
        "order_search",
        "order_archive",
        "claim_detail",
        "complaint_claims",
        # PC builder: reads the catalog only.
        "pc_build_check",
        "pc_build_suggest",
    }
)

# Sign-in, for the gateway's own /alza/login page (login.py), which calls them
# on its backend session. The Alza server keeps them; agents never see them,
# because the gateway's filter uses ALLOWED_TOOLS alone.
GATEWAY_ONLY_TOOLS: frozenset[str] = frozenset({"auth_start", "auth_exchange"})

# `prepare_mutation` actions, i.e. which writes can get a confirmation token.
# `mutate_list` executes the low-risk ones; left out of it on purpose:
# send_feedback, submit_discussion and rate_discussion (they publish under the
# owner's name), set_country, set_isic and gdpr_export.
ALLOWED_MUTATION_ACTIONS: frozenset[str] = frozenset(
    {
        # Shopping lists.
        "create",
        "rename",
        "delete",
        "add",
        "remove",
        "move",
        # Basket.
        "coupon_add",
        "coupon_remove",
        "basket_update",
        "basket_unlock",
        "add_gift",
        "add_order_service",
        # Watchdogs.
        "watchdog_set",
        "watchdog_delete",
    }
)

# Tools whose `action` argument picks the mutation.
ACTION_TOOLS: frozenset[str] = frozenset({"mutate_list", "prepare_mutation"})


def check_call(name: str, arguments: dict | None) -> str | None:
    """Return why the call is refused, or None when it may go through."""
    if name not in ALLOWED_TOOLS:
        return f"Tool {name!r} is not available on this connector."
    if name in ACTION_TOOLS:
        action = (arguments or {}).get("action")
        if action not in ALLOWED_MUTATION_ACTIONS:
            allowed = ", ".join(sorted(ALLOWED_MUTATION_ACTIONS))
            return f"Action {action!r} is not available on this connector (allowed: {allowed})."
    return None
