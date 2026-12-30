"""테스트가 motion/data, motion/extract_wilor의 스크립트와 motion.worker 패키지를 불러올 수 있게 경로를 추가한다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extract_wilor"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
