"""docparse.render. 본문 글은 docengine to_markdown으로 만든다. docparse 출력 형식과 같은지는 확인하지 못했다."""

from docengine.api import to_markdown
from docparse.document import OkfDocument


def render_text(document: OkfDocument) -> str:
    """시그니처와 출력 형식(md인지 평문인지)은 추측이다."""
    return to_markdown(document.canonical)
