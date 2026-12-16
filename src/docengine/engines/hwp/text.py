from docengine.engines.hwp_layout.symbols import plain_text


def plain_paragraph_text(raw: str) -> str:
    """hwp5 문단 글(rea-hwp Paragraph.text에서 문단 끝을 뺀 값)과 같은 규칙으로 원본 글자를 바꾼다."""
    return plain_text(raw).replace("\r", "")
