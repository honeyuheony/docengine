"""배포 간격 검사(REQ-VER-006, TH-64): 직전 배포에서 14일이 지나지 않았으면 배포를 거부한다.

쓰는 법: release_gate.py --last-release YYYY-MM-DD [--today YYYY-MM-DD] [--hotfix 사유]
보안 결함·데이터 손실 수정은 --hotfix와 사유를 적어 예외로 한다. 종료 코드: 0 배포 가능, 1 거부, 2 입력 오류.
"""

import argparse
import datetime
import sys

MINIMUM_DAYS = 14


def decide(last_release: datetime.date, today: datetime.date, hotfix_reason: str | None) -> tuple[bool, str]:
    elapsed = (today - last_release).days
    if elapsed >= MINIMUM_DAYS:
        return True, f"직전 배포에서 {elapsed}일 지났다"
    if hotfix_reason is not None and hotfix_reason.strip():
        return True, f"직전 배포에서 {elapsed}일이지만 hotfix로 허용한다: {hotfix_reason.strip()}"
    return False, f"직전 배포에서 {elapsed}일이라 최소 간격 {MINIMUM_DAYS}일에 모자란다"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--last-release", required=True)
    parser.add_argument("--today")
    parser.add_argument("--hotfix")
    args = parser.parse_args()
    try:
        last = datetime.date.fromisoformat(args.last_release)
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    except ValueError as error:
        print(f"날짜를 읽지 못했다: {error}", file=sys.stderr)
        return 2
    allowed, reason = decide(last, today, args.hotfix)
    print(reason)
    return 0 if allowed else 1


if __name__ == "__main__":
    sys.exit(main())
