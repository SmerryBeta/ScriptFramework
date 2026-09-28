"""素材图缓存：target_image/ 全量载入内存，按 basename 索引。"""
import os

import cv2
import numpy as np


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
                try:
                    # np.fromfile 走缓冲区解码，兼容中文/网络盘路径
                    img = cv2.imdecode(np.fromfile(entry.path, dtype=np.uint8),
                                       cv2.IMREAD_COLOR)
                except (OSError, cv2.error):
                    img = None
                if img is not None:
                    self.images[entry.name] = img
                else:
                    print(f"警告: 无法读取文件 {entry.path}，可能不是有效的图片格式。")
        return len(self.images)

    def reload(self) -> int:
        return self.load(self.folder)

    def get(self, name: str):
        return self.images.get(os.path.basename(name))

    def __contains__(self, name):
        return os.path.basename(name) in self.images

    def __len__(self):
        return len(self.images)
