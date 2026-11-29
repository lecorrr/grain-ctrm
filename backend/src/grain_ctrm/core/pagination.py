from rest_framework.exceptions import NotFound
from rest_framework.pagination import Cursor, CursorPagination
from rest_framework.request import Request


class CheckedCursorPagination(CursorPagination):
    """CursorPagination that refuses a cursor whose position the ordering column cannot hold.

    DRF passes the position from the cursor to the database unchecked, and a client can
    send any cursor it likes: a doctored one would otherwise fail as a server error.
    """

    def decode_cursor(self, request: Request) -> Cursor | None:
        cursor = super().decode_cursor(request)
        if cursor is None or cursor.position is None:
            return cursor
        # The stubs call the position an int; DRF keeps the client's text as it is.
        if not self.is_valid_position(str(cursor.position)):
            raise NotFound(self.invalid_cursor_message)
        return cursor

    def is_valid_position(self, position: str) -> bool:
        # PostgreSQL text cannot hold a NUL character.
        return "\x00" not in position


class IdCursorPagination(CheckedCursorPagination):
    """Keyset pagination on the primary key, so page 2000 costs the same as page 1."""

    ordering = "-id"
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200

    def is_valid_position(self, position: str) -> bool:
        return position.isascii() and position.isdigit()
