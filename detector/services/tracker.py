# BoT-SORT на сессию. Состояние не лежит в общей модели YOLO.
# Слабая рамка может удержать id, но наружу уходит детекция этого кадра, не предсказание фильтра.
# Новый объект после первого кадра сессии виден со второго разбора: так BoT-SORT подтверждает трек.

import numpy as np
from ultralytics.engine.results import Boxes
from ultralytics.trackers.bot_sort import BOTSORT
from ultralytics.utils import YAML, IterableSimpleNamespace
from ultralytics.utils.checks import check_yaml

Detection = tuple[str, float, tuple[float, float, float, float]]
Tracked = tuple[int, str, float, tuple[float, float, float, float]]


class BotSort:
    def __init__(self) -> None:
        cfg = IterableSimpleNamespace(**YAML.load(check_yaml("botsort.yaml")))
        self.low = float(cfg.track_low_thresh)
        self._tracker = BOTSORT(cfg)

    def update(self, frame, items: list[Detection]) -> list[Tracked]:
        """id, класс, уверенность и рамка сети. Порядок id не совпадает с порядком входа."""
        height, width = frame.shape[:2]
        data = (
            np.zeros((0, 6), dtype=np.float32)
            if not items
            else np.array(
                [[*bbox, conf, 0.0] for _cls, conf, bbox in items],
                dtype=np.float32,
            )
        )
        tracks = self._tracker.update(Boxes(data, (height, width)).numpy(), frame)
        if len(tracks) == 0:
            return []
        found: list[Tracked] = []
        for row in tracks:
            cls, conf, bbox = items[int(row[7])]
            found.append((int(row[4]), cls, conf, bbox))
        return found
