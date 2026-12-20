"""Server-only model selection for two existing intake purposes.

Defaults preserve current behavior. This does not approve a provider, activate
Office, alter processing policies or qualify model quality/cost.
"""
import os
import re
from shared.ai_provenance import ProcessingDenied

PURPOSES={
    'intake_classification':('VINDEX_MODEL_INTAKE_CLASSIFICATION','gpt-4o-mini'),
    'intake_entities':('VINDEX_MODEL_INTAKE_ENTITIES','gpt-4o-mini'),
}

def model_for(purpose):
    key,default=PURPOSES[purpose]
    value=os.environ.get(key,default).strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}',value):
        raise ProcessingDenied('MODEL_PURPOSE_CONFIGURATION_INVALID')
    return value
