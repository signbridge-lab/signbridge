"""테스트가 레포 루트의 avatar 패키지를 불러올 수 있게 경로를 추가한다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
