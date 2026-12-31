"""The user's yes or no to a meeting. It comes from a Telegram button or from the website."""
from . import database


def find(token: str):
    """The poll that waits for this answer, or None if it was answered already."""
    return database.fetch_one(
        "SELECT * FROM polls WHERE approval_token = ? AND status = 'approval'", token)


def answer(token: str, is_approved: bool) -> bool:
    """Save the answer. polls.continue_polls() then books or cancels the meeting."""
    poll = find(token)
    if poll is None:
        return False
    database.execute("UPDATE polls SET status = ? WHERE id = ?",
                     "approved" if is_approved else "declined", poll["id"])
    return True
