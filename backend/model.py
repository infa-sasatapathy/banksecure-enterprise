import numpy as np
import torch
from torch import nn
from pathlib import Path

FEATURES = ['amount', 'transactions_1h', 'distance_km', 'new_device', 'international']
VERSION = 'synthetic-cnp-mlp-v2'
PATH = Path(__file__).with_name('model.pt')

def transform(rows):
    x = np.asarray(rows, dtype=np.float32).copy()
    x[:, :3] = np.log1p(x[:, :3]) / np.array([8, 3, 6], dtype=np.float32)
    return torch.from_numpy(x)

def network():
    return nn.Sequential(nn.Linear(5, 64), nn.ReLU(), nn.Linear(64, 32), nn.ReLU(), nn.Linear(32, 1))

def load(device='cpu'):
    model = network()
    model.load_state_dict(torch.load(PATH, map_location='cpu', weights_only=True))
    return model.to(device).eval()

@torch.inference_mode()
def predict(model, rows, device):
    return torch.sigmoid(model(transform(rows).to(device))).flatten().cpu().tolist()
