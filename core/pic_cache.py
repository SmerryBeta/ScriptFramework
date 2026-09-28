"""素材图缓存：target_image/ 全量载入内存，按 basename 索引。"""
import os

import cv2


class PicCache:
    def __init__(self):
        self.images: dict[str, object] = {}
        self.folder = ""

    def load(self, folder: str) -> int:
        self.folder = folder
        self.images.clear()
        if not os.path.isdir(folder):
            return 0
        for entry in os.scandir(folder):
            if not entry.is_file():
                continue
            if entry.name.lower().endswith((".png", ".jpg", ".jpeg")):
                img = cv2.imdecode(_read_bytes(entry.path), cv2.IMREAD_COLOR)
                if img is not None:
                    self.images[entry.name] = img
        return len(self.images)

    def reload(self) -> int:
        return self.load(self.folder)

    def get(self, name: str):
        return self.images.get(os.path.basename(name))

    def __contains__(self, name):
        return os.path.basename(name) in self.images

    def __len__(self):
        return len(self.images)


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()
