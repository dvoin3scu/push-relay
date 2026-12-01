"""Discord-compatible webhooks (/hook/discord) for apps that can only post to Discord.

Reads the Discord webhook body: "content" (plain text, Markdown) and/or the first of "embeds"
(title, description, fields, footer, url, color). Packet Slapper (Dispatcharr speedtest plugin)
is the first user; anything else that posts Discord webhooks works the same way.

The action comes from a status emoji at the start of the title or content (❌/🚨 failure,
⚠️ warning, ✅ success), then from the embed colour (red, amber, green), else "info".
A test post ("test message") is action "test".
"""
from __future__ import annotations

import re

from ..model import Event
from ..text import strip_markup
from .base import Context, PayloadError, Source

STATUS = (("❌", "failure"), ("🚨", "failure"), ("⛔", "failure"),
          ("⚠", "warning"), ("✅", "success"), ("☑", "success"))
EMOJI = {"failure": "❌", "warning": "⚠️", "success": "✅"}
LABEL = {"failure": "Failed", "warning": "Alert", "success": "OK", "info": "", "test": "Test"}
_LEAD = re.compile(r"^[\s❌🚨⛔⚠✅☑️]+")


def _md(text) -> str:
    return strip_markup(str(text or ""), "markdown")


def _status(text: str) -> str:
    text = text.lstrip()
    for mark, action in STATUS:
        if text.startswith(mark):
            return action
    return ""


def _from_colour(colour) -> str:
    try:
        value = int(colour)
    except (TypeError, ValueError):
        return ""
    r, g, b = value >> 16 & 255, value >> 8 & 255, value & 255
    if r > 150 and g < 110 and b < 110:
        return "failure"
    if r > 180 and g >= 110 and b < 100:
        return "warning"
    if g > 150 and r < 120 and b < 150:
        return "success"
    return ""


def _lines(text: str) -> list[str]:
    return [line.lstrip("> ").strip() for line in _md(text).splitlines() if line.strip()]


def _fields(fields) -> list[str]:
    """Inline fields share a line ("⬇ Download 572 Mbps · ⏱ Ping 9 ms"); the others get their own."""
    out, row = [], []
    for f in fields if isinstance(fields, list) else []:
        if not isinstance(f, dict):
            continue
        name, value = _md(f.get("name")), " · ".join(_lines(f.get("value")))
        text = f"{name} {value}".strip() if name else value
        if not text:
            continue
        if f.get("inline"):
            row.append(text)
            continue
        if row:
            out.append(" · ".join(row)); row = []
        out.append(f"{name}: {value}" if name and value else text)
    if row:
        out.append(" · ".join(row))
    return out


class DiscordSource(Source):
    name = "discord"

    def parse(self, payload: dict, ctx: Context) -> Event | None:
        content = str(payload.get("content") or "")
        embeds = payload.get("embeds") if isinstance(payload.get("embeds"), list) else []
        embed = embeds[0] if embeds and isinstance(embeds[0], dict) else {}
        if not content.strip() and not embed:
            raise PayloadError("no content or embeds")

        title = str(embed.get("title") or "")
        content_lines = _lines(content)
        action = _status(title) or _status(content) or _from_colour(embed.get("color")) or "info"
        text = " ".join([title, embed.get("description") or "", content]).lower()
        if "test message" in text:
            action = "test"

        if title:
            headline = _LEAD.sub("", _md(title))
            details = content_lines + _lines(embed.get("description")) + _fields(embed.get("fields"))
        else:
            # plain post: status lines (⚠ ...) first, then a bold title line and "> key: value" lines
            titled = [l for l in content_lines if not _status(l)]
            headline = _LEAD.sub("", titled[0]) if titled else _LEAD.sub("", content_lines[0])
            details = [l for l in content_lines if l != (titled[0] if titled else content_lines[0])]
        footer = _md((embed.get("footer") or {}).get("text") if isinstance(embed.get("footer"), dict) else "")
        if footer:
            details.append(footer)

        url = str(embed.get("url") or "")
        return Event(
            self.name, ctx.instance or str(payload.get("username") or "") or self.name,
            kind="generic", action=action, label=LABEL.get(action, ""), summary=headline,
            headline=headline, details=details, emoji=EMOJI.get(action, ""),
            url=url if url.startswith("https://") else "",
        )
