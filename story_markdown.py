"""Render extracted paragraphs with visible gaps, separate from the source text."""

from text_normalization import normalize_extracted_text


def blockquote(text: str) -> str:
    lines = []
    for raw_line in normalize_extracted_text(text).splitlines():
        line = raw_line.rstrip()
        lines.append(f"> {line}" if line else ">")
    return "\n".join(lines)


def story_markdown(story: dict) -> str:
    paragraphs = story.get("paragraphs") or []
    if not paragraphs:
        return blockquote(story.get("text", ""))
    blocks = []
    previous = None
    for paragraph in paragraphs:
        current = paragraph.get("paragraph_index")
        if current is not None:
            current = int(current)
        if previous is not None and current is not None and current > previous + 1:
            gap = current - previous - 1
            blocks.append(
                f"*{gap} intervening source paragraph{'' if gap == 1 else 's'} "
                "omitted; excerpts remain in source order.*"
            )
        blocks.append(blockquote(paragraph["text"]))
        previous = current
    return "\n\n".join(blocks)
