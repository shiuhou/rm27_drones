"""Serialize a measured observation without importing replay or native runners."""
from dataclasses import asdict

import numpy as np


def encode(observation):
    return {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in asdict(observation).items()}
