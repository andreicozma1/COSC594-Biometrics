"""Inference architecture for the original Bag of Tricks ResNet-50 checkpoint.

Matches michuanhaohao/reid-strong-baseline revision
3da7e6f03164a92e696cb6da059b1cd771b0346d, modeling/baseline.py and
modeling/backbones/resnet.py. Features are returned after BNNeck, before L2
normalization. Torchvision supplies the ResNet blocks; weights are loaded locally.
"""

from typing import cast

from torch import Tensor, nn
from torchvision.models import resnet50
from torchvision.models.resnet import Bottleneck

from .configuration import ModelArchitecture


class BoTResNet50(nn.Module):
    """Return pooled, BNNeck-transformed features from the original BoT backbone."""

    def __init__(self) -> None:
        super().__init__()
        self.feature_dim = ModelArchitecture.BOT_RESNET50.embedding_dimensions
        self.base = resnet50(weights=None)
        # The original BoT backbone omits the stem ReLU and keeps layer4 at stride 1.
        self.base.set_submodule("relu", nn.Identity(), strict=True)
        last_block = cast(Bottleneck, self.base.layer4[0])
        last_block.conv2.stride = (1, 1)
        cast(nn.Conv2d, last_block.get_submodule("downsample.0")).stride = (1, 1)
        last_block.stride = 1
        self.base.set_submodule("fc", nn.Identity(), strict=True)
        self.bottleneck = nn.BatchNorm1d(self.feature_dim)
        self.bottleneck.bias.requires_grad_(False)
        self.classifier = nn.Identity()

    def forward(self, images: Tensor) -> Tensor:
        """Return a [batch, 2048] tensor of unnormalized features after BNNeck."""
        return self.bottleneck(self.base(images))
