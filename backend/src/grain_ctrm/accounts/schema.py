from drf_spectacular.authentication import SessionScheme


# drf-spectacular registers extensions in an untyped __init_subclass__.
class SessionCookieScheme(SessionScheme):  # type: ignore[no-untyped-call]
    """Describes our SessionAuthentication subclass in the OpenAPI schema."""

    target_class = "grain_ctrm.accounts.authentication.SessionAuthentication"
