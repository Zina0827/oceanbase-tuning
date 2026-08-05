import numpy as np
import torch
from torch.utils.data import Dataset


class SlidingWindowDataset(Dataset):
    def __init__(self, values: np.ndarray, window_size: int = 16):
        self.values = values.astype("float32")
        self.window_size = window_size

    def __len__(self):
        return max(0, len(self.values) - self.window_size + 1)

    def __getitem__(self, idx):
        return torch.tensor(self.values[idx: idx + self.window_size], dtype=torch.float32)
