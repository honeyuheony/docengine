"""PDF 좌표(왼쪽 아래 원점, y 위쪽)를 쪽 좌표(왼쪽 위 원점, y 아래쪽, pt)로 바꾸는 행렬."""

from __future__ import annotations

from typing import NamedTuple


class Matrix(NamedTuple):
    """x' = a·x + c·y + e, y' = b·x + d·y + f(PDF 행렬 표기)."""

    a: float
    b: float
    c: float
    d: float
    e: float
    f: float

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return (self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f)

    def then(self, outer: Matrix) -> Matrix:
        """이 행렬을 먼저 적용하고 outer를 적용하는 행렬."""
        return Matrix(
            self.a * outer.a + self.b * outer.c,
            self.a * outer.b + self.b * outer.d,
            self.c * outer.a + self.d * outer.c,
            self.c * outer.b + self.d * outer.d,
            self.e * outer.a + self.f * outer.c + outer.e,
            self.e * outer.b + self.f * outer.d + outer.f,
        )


def page_matrix(left: float, bottom: float, right: float, top: float, rotation: int) -> Matrix:
    """쪽 상자와 /Rotate(시계 방향 도)로 정한 PDF 좌표 → 쪽 좌표."""
    if rotation == 90:
        return Matrix(0.0, 1.0, 1.0, 0.0, -bottom, -left)
    if rotation == 180:
        return Matrix(-1.0, 0.0, 0.0, 1.0, right, -bottom)
    if rotation == 270:
        return Matrix(0.0, -1.0, -1.0, 0.0, top, right)
    return Matrix(1.0, 0.0, 0.0, -1.0, -left, top)
