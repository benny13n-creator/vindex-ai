"""Office synthetic cloud canary policy; never the P private/local mode."""
from dataclasses import dataclass
from shared.ai_provenance import ProcessingPolicy
from shared.office_destination import model_destination,OPENAI_DESTINATION


@dataclass(frozen=True)
class OfficeCloudPolicy(ProcessingPolicy):
    mode:str='OFFICE_SYNTHETIC_CANARY'


def confirmed(policy):
    """A config string alone cannot create a content-processing authority."""
    if not isinstance(policy,OfficeCloudPolicy) or policy.mode!='OFFICE_SYNTHETIC_CANARY':return False
    if policy.classification!='SYNTHETIC' or policy.allowed!=frozenset({('model',OPENAI_DESTINATION)}):return False
    try:
        if model_destination(OPENAI_DESTINATION)!=OPENAI_DESTINATION:return False
        from shared.office_execution import current_source
        from shared.office_source import OfficeSource
        source=current_source()
        if not isinstance(source,OfficeSource) or source.instance.kind!='worker':return False
        if policy.tenant_id!=source.instance.office_id or policy.scope_key!='intake:'+source.source_id or policy.revision!=str(source.revision):return False
        return source.check('model',OPENAI_DESTINATION)['actor_id']==policy.user_id
    except Exception:return False
