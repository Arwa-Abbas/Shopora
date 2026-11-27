from backend.app.core.config import Settings
from backend.app.services.accounts import authenticate_demo, demo_accounts


class FakeDb:
    def __init__(self):
        self.added = []

    def scalars(self, _query):
        return self

    def one_or_none(self):
        return None

    def add(self, user):
        self.added.append(user)

    def flush(self):
        pass


def test_both_accounts_sign_in_and_get_their_own_names() -> None:
    settings = Settings(auth_secret="x" * 40)
    for email, password, name in demo_accounts(settings):
        db = FakeDb()
        user = authenticate_demo(db, settings, email.upper(), password)
        assert user is not None and user.email == email and user.display_name == name
    assert [a[0] for a in demo_accounts(settings)] == ["guestlocal@gmail.com", "arwa@gmail.com"]


def test_passwords_are_not_interchangeable() -> None:
    settings = Settings(auth_secret="x" * 40)
    assert authenticate_demo(FakeDb(), settings, "arwa@gmail.com", "guest1234") is None
    assert authenticate_demo(FakeDb(), settings, "guestlocal@gmail.com", "arwa1234") is None
    assert authenticate_demo(FakeDb(), settings, "nobody@gmail.com", "arwa1234") is None
