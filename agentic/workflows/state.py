from typing import Literal, TypedDict


class BootstrapState(TypedDict):
    status: Literal["initializing", "ready"]
    message: str
