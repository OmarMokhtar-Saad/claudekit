"""Find the bot's own marker comment on a PR (never a stranger's copy of the marker)."""
from __future__ import annotations

from typing import Optional

from claudekit.queue.comment_commands import Api, login_of
from claudekit.queue.forge_gh import decode_pages


def find_marker(api: Api, slug: str, pr: int, marker: str, bot: str) -> Optional[int]:
    """The id of the first comment holding ``marker`` whose author login is ``bot``, else None."""
    if not bot:
        return None
    text = api.call(["api", "--paginate", f"repos/{slug}/issues/{pr}/comments"], read=True)
    for page in decode_pages(text):
        for item in page if isinstance(page, list) else []:
            if isinstance(item, dict) and marker in str(item.get("body", "")) \
                    and isinstance(item.get("id"), int) \
                    and login_of(item).casefold() == bot.casefold():
                return item["id"]
    return None
