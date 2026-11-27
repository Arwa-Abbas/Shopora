from backend.app.services import chat as chat_service


class _Db:
    def __init__(self) -> None:
        self.rows: list = []

    def add(self, row) -> None:
        self.rows.append(row)

    def flush(self) -> None:
        pass


def test_messages_saved_in_one_request_keep_their_order() -> None:
    db = _Db()
    for role in ("user", "assistant", "user", "assistant"):
        chat_service.add_message(db, session_id="s", role=role, content=role)
    stamps = [row.created_at for row in db.rows]
    assert all(stamp is not None for stamp in stamps)
    assert stamps == sorted(stamps) and len(set(stamps)) == len(stamps)
