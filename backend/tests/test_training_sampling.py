import pytest


def profile():
    return {'source_manifest_sha256':'a'*64,'datasets':{
        'small':{'splits':{'train':{'records':1,'eligible_flag_true':1,'not_approved':0,'languages':{'py':1}},
                          'test':{'records':1000}}},
        'large':{'splits':{'train':{'records':4,'eligible_flag_true':4,'not_approved':0,'languages':{'java':4}},
                          'test':{'records':1}}},
        'held':{'splits':{'train':{'records':0,'eligible_flag_true':0,'not_approved':0,'languages':{}}}},
    }}


def test_train_only_task_probabilities_and_record_weights():
    from training.training_sampling import build_sampling_plan,example_weight
    result=build_sampling_plan(profile(),seed=42)
    assert result['tasks']['small']['probability']==pytest.approx(1/3)
    assert result['tasks']['large']['probability']==pytest.approx(2/3)
    assert result['tasks']['held']['probability']==0
    assert example_weight(result,'small',{'split':'train','training_ready':True,'metadata':{'lang':'py'}})==pytest.approx(1/3)
    assert example_weight(result,'large',{'split':'train','training_ready':True,'metadata':{'language':'java'}})==pytest.approx(1/6)
    assert result['training_approved'] is False


def test_language_aliases_merge_and_unknown_is_preserved():
    from training.training_sampling import build_sampling_plan
    data=profile();item=data['datasets']['large']['splits']['train']
    item['languages']={'c#':1,'.cs':1,'unknown':2}
    result=build_sampling_plan(data)
    assert result['tasks']['large']['languages']['csharp']['probability']==pytest.approx(.5)
    assert result['tasks']['large']['languages']['unknown']['probability']==pytest.approx(.5)


def test_profile_and_raw_golang_metadata_use_same_bucket():
    from training.training_sampling import build_sampling_plan,example_weight
    data=profile();data['datasets']['large']['splits']['train']['languages']={'go':4}
    plan=build_sampling_plan(data)
    assert example_weight(plan,'large',{'split':'train','training_ready':True,'metadata':{'language':'golang'}})>0


@pytest.mark.parametrize('bad',['unapproved','bad_count','language_mismatch','empty'])
def test_unusable_training_counts_cannot_be_finalized(bad):
    from training.training_sampling import build_sampling_plan
    data=profile()
    if bad=='unapproved':data['datasets']['small']['splits']['train']['not_approved']=1
    if bad=='bad_count':data['datasets']['small']['splits']['train']['records']=True
    if bad=='language_mismatch':data['datasets']['small']['splits']['train']['languages']={'py':2}
    if bad=='empty':data['datasets']={}
    with pytest.raises(ValueError):build_sampling_plan(data)


@pytest.mark.parametrize('split',['validation','test'])
def test_sampler_never_consumes_holdout_examples(split):
    from training.training_sampling import build_sampling_plan,example_weight
    plan=build_sampling_plan(profile())
    with pytest.raises(ValueError):example_weight(plan,'small',{'split':split,'training_ready':True,'metadata':{'lang':'py'}})
