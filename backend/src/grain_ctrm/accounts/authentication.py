from rest_framework import authentication
from rest_framework.request import Request


class SessionAuthentication(authentication.SessionAuthentication):
    """Session authentication that answers 401, not 403, when nobody is logged in.

    DRF only uses 401 when the first authenticator names a scheme for WWW-Authenticate.
    """

    def authenticate_header(self, request: Request) -> str:
        return 'Session realm="api"'
