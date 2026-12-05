"""The configured data resource is not a generic processor URL exemption."""
from datetime import datetime,timedelta,timezone
import pytest
from shared.office_mandates import policy_metadata


def policy(op,target):
    return {'operations':[op],'destinations':{op:target},
        'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()}


@pytest.mark.parametrize('op',['source_metadata','source_bytes','result_read','result_write'])
def test_only_exact_configured_backend_can_be_resource(op):
    backend='https://synthetic-resource.example.invalid'
    assert policy_metadata(policy(op,backend),backend)['destinations'][op]==backend
    with pytest.raises(ValueError):policy_metadata(policy(op,backend))
    with pytest.raises(ValueError):policy_metadata(policy(op,backend+'/other'),backend)


@pytest.mark.parametrize('op',['model','embedding','vector_read','vector_write','ocr'])
def test_backend_configuration_does_not_grant_cloud_processor(op):
    target='https://synthetic-resource.example.invalid'
    with pytest.raises(ValueError):policy_metadata(policy(op,target),target)


def test_fixed_local_engines_are_not_arbitrary_urls():
    assert policy_metadata(policy('decrypt','local:aes256gcm'))
    assert policy_metadata(policy('ocr','local:tesseract'))
    with pytest.raises(ValueError):policy_metadata(policy('ocr','local:other'))
    with pytest.raises(ValueError):policy_metadata(policy('decrypt','local:other'))
