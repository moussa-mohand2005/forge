import pytest


def test_trainer_hooks_produce_weighted_epoch_sampler_and_natural_validation():
    from training.store_trainer import StoreTrainerMixin
    class Dataset:
        split='train'
        weights=[.1,.2,.7]
        def __len__(self):return 3
    class Args:seed=42;world_size=1
    class Trainer(StoreTrainerMixin):
        args=Args()
        train_dataset=Dataset()
    trainer=Trainer()
    sampler=trainer._get_train_sampler()
    initial=list(sampler)
    sampler.set_epoch(1);second=list(sampler)
    sampler.set_epoch(0)
    assert list(sampler)==initial
    assert second!=initial
    class Val:
        split='validation'
        def __len__(self):return 3
    assert list(trainer._get_eval_sampler(Val()))==[0,1,2]


@pytest.mark.parametrize('bad',['distributed','test','missing_weights'])
def test_trainer_rejects_unsupported_or_holdout_train_input(bad):
    from training.store_trainer import StoreTrainerMixin
    class Dataset:
        split='test' if bad=='test' else 'train'
        weights=None if bad=='missing_weights' else [1.0]
        def __len__(self):return 1
    class Args:seed=42;world_size=2 if bad=='distributed' else 1
    class Trainer(StoreTrainerMixin):args=Args();train_dataset=Dataset()
    with pytest.raises(ValueError):Trainer()._get_train_sampler()


def test_trainer_never_uses_test_for_validation_selection():
    from training.store_trainer import StoreTrainerMixin
    class Test:split='test'
    with pytest.raises(ValueError):StoreTrainerMixin()._get_eval_sampler(Test())
