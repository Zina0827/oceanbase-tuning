import torch.nn as nn


class TransformerAutoEncoder(nn.Module):
    """A2 baseline：Transformer Encoder + reconstruction error。

    说明：该模型先用于打通 A2 训练/推理链路，后续可替换为完整 AnomalyTransformer。
    """

    def __init__(self, input_dim: int, hidden_dim: int = 64, num_layers: int = 2, num_heads: int = 4, dropout: float = 0.1):
        super().__init__()
        self.input_proj = nn.Linear(input_dim, hidden_dim)
        enc_layer = nn.TransformerEncoderLayer(
            d_model=hidden_dim, nhead=num_heads, dim_feedforward=hidden_dim * 4,
            dropout=dropout, batch_first=True
        )
        self.encoder = nn.TransformerEncoder(enc_layer, num_layers=num_layers)
        self.output_proj = nn.Linear(hidden_dim, input_dim)

    def forward(self, x):
        return self.output_proj(self.encoder(self.input_proj(x)))
