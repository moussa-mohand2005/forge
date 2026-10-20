"""Hugging Face Trainer sampling hooks for a single-device prepared store.

Use class BoundTrainer(StoreTrainerMixin, transformers.Trainer). This module
does not load weights, choose GPU dependencies, approve data, or start training.
"""
import math

import torch
from torch.utils.data import SequentialSampler, WeightedRandomSampler


class EpochWeightedSampler(WeightedRandomSampler):
    def __init__(self, weights, seed):
        if not weights or any(not math.isfinite(w) or w <= 0 for w in weights):
            raise ValueError('Invalid Train weights')
        self.seed = seed
        super().__init__(weights, len(weights), replacement=True, generator=torch.Generator())
        self.set_epoch(0)

    def set_epoch(self, epoch):
        if type(epoch) is not int or epoch < 0:
            raise ValueError('Invalid epoch')
        self.generator.manual_seed(self.seed + epoch)


class StoreTrainerMixin:
    def _get_train_sampler(self, train_dataset=None):
        if self.args.world_size != 1:
            raise ValueError('Distributed training has not been validated')
        dataset = self.train_dataset if train_dataset is None else train_dataset
        if getattr(dataset, 'split', None) != 'train' or getattr(dataset, 'weights', None) is None:
            raise ValueError('A weighted Train store is required')
        if len(dataset.weights) != len(dataset):
            raise ValueError('Weight count mismatch')
        return EpochWeightedSampler(dataset.weights, self.args.seed)

    def _get_eval_sampler(self, eval_dataset):
        if getattr(eval_dataset, 'split', None) != 'validation':
            raise ValueError('Checkpoint evaluation must use Validation, never Test')
        return SequentialSampler(eval_dataset)
