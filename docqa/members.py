"""텔레그램 사용자 아이디로 묻는 사람의 이름과 역할을 찾는다.

저장소가 공개라서 아이디는 코드에 적지 않고 환경 변수 TELEGRAM_MEMBERS에 둔다.
형식: 아이디=이름,아이디=이름
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Member:
    name: str
    role: str


UNKNOWN = Member("알 수 없음", "알 수 없음")
# 역할은 docs/GUIDE.md의 팀 구성과 같다.
ROLES = {
    "이종연": "엣지·비전",
    "박은서": "오디오·LLM",
    "신경호": "백엔드·통합",
    "황유민": "모션 데이터·ML",
    "김형준": "3D 아바타·PM",
}


def find_member(telegram_id: int | str | None, table: str | None = None) -> Member:
    """표에 없는 아이디면 UNKNOWN을 돌려준다. 표를 잘못 적었으면 ValueError를 낸다."""
    table = os.getenv("TELEGRAM_MEMBERS", "") if table is None else table
    names = {}
    for number, entry in enumerate(filter(str.strip, table.split(",")), 1):
        user_id, _, name = (part.strip() for part in entry.partition("="))
        if not user_id.isdigit() or name not in ROLES:  # 아이디는 오류 글에 적지 않는다
            raise ValueError(f"TELEGRAM_MEMBERS의 {number}번째 항목이 '아이디=팀원 이름' 형식이 아님")
        names[user_id] = name
    name = names.get(str(telegram_id))
    return Member(name, ROLES[name]) if name else UNKNOWN
