"""Reviewed unqualified categories: refuse nonempty; never silently omit."""
UNQUALIFIED = {'recurring_templates': {'owner': 'user_id', 'scope': 'predmet_id'}, 'notifications': {'owner': 'user_id', 'scope': 'predmet_id'}, 'email_notif_log': {'owner': 'user_id', 'scope': 'predmet_id'}, 'predmet_health_log': {'owner': None, 'scope': 'predmet_id'}, 'decision_log': {'owner': 'user_id', 'scope': 'predmet_id'}, 'proactive_alerts': {'owner': 'user_id', 'scope': 'predmet_id'}, 'outcome_log': {'owner': 'user_id', 'scope': 'predmet_id'}, 'recommendation_log': {'owner': 'user_id', 'scope': 'predmet_id'}, 'lessons_learned': {'owner': 'user_id', 'scope': 'predmet_id'}, 'counterfactual_log': {'owner': 'user_id', 'scope': 'predmet_id'}, 'style_analize': {'owner': 'user_id', 'scope': 'predmet_id'}, 'ai_corrections': {'owner': 'user_id', 'scope': 'predmet_id'}, 'memory_graph_edges': {'owner': None, 'scope': 'predmet_id'}, 'workflow_instances': {'owner': None, 'scope': 'predmet_id'}, 'twin_simulacije': {'owner': 'user_id', 'scope': 'predmet_id'}, 'user_knowledge': {'owner': 'user_id', 'scope': 'predmet_id'}, 'simulator_partije': {'owner': 'user_id', 'scope': 'predmet_id'}, 'commander_analize': {'owner': 'user_id', 'scope': 'predmet_id'}, 'evidence_grafovi': {'owner': 'user_id', 'scope': 'predmet_id'}, 'predmet_genome_history': {'owner': 'user_id', 'scope': 'predmet_id'}, 'predictor_analize': {'owner': 'user_id', 'scope': 'predmet_id'}, 'hearing_briefovi': {'owner': 'user_id', 'scope': 'predmet_id'}, 'uploaded_documents': {'owner': 'user_id', 'scope': 'predmet_id'}, 'saradnja_audit': {'owner': 'user_id', 'scope': 'predmet_id'}, 'vindex_memory': {'owner': 'user_id', 'scope': 'predmet_id'}, 'events': {'owner': 'user_id', 'scope': 'predmet_id'}, 'reasoning_graph': {'owner': 'user_id', 'scope': 'predmet_id'}, 'reasoning_nodes': {'owner': 'user_id', 'scope': 'predmet_id'}, 'reasoning_edges': {'owner': 'user_id', 'scope': 'predmet_id'}, 'reasoning_evidence': {'owner': 'user_id', 'scope': 'predmet_id'}, 'reasoning_sources': {'owner': 'user_id', 'scope': 'predmet_id'}, 'reasoning_confidence': {'owner': 'user_id', 'scope': 'predmet_id'}, 'agent_recommendations': {'owner': 'user_id', 'scope': 'predmet_id'}, 'praceni_predmeti': {'owner': 'user_id', 'scope': 'predmet_id'}, 'case_intelligence_summaries': {'owner': None, 'scope': 'predmet_id'}, 'predmet_issues': {'owner': 'user_id', 'scope': 'predmet_id'}, 'autonomy_work_items': {'owner': 'user_id', 'scope': 'predmet_id'}, 'email_podsetnik_dogadjaj': {'owner': 'user_id', 'scope': 'predmet_id'}, 'beni_projection': {'owner': 'user_id', 'scope': 'predmet_id'}, 'intake_field_applications': {'owner': 'actor_id', 'scope': 'predmet_id'}}
EXCLUDED = {'usage_events': 'technical_usage_telemetry_not_case_work_product', 'client_portal_tokens': 'access_credentials_not_exportable', 'predmet_saradnici': 'access_control_not_case_content', 'predmet_delegiranja': 'access_control_not_case_content', 'privremeni_pristup': 'access_credentials_not_exportable', 'confidence_audit_log': 'technical_model_telemetry_not_case_work_product'}

# Parent-only relations were invisible to 175's direct-case-column catalog.
# These are content obligations, NOT new excluded/system categories. Until their
# full field/version readers are qualified, a nonempty scoped set rejects export.
PARENT_GUARDS = {
 'intake_audit_log':('intake_job_id','jobs'),
 'intake_documents':('intake_job_id','jobs'),
 'extracted_entities':('document_id','documents'),
 'intake_review_queue':('intake_job_id','jobs'),
 'intake_processing_outcomes':('intake_job_id','jobs'),
 'intake_job_segments':('intake_job_id','jobs'),
 'workflow_steps':('workflow_id','workflows'),
 'memory_entries':('entity_id','case_entity'),
}

def reject_unqualified_parent_content(supa,uid,mid,inventory,limit,qualified=()):
    """Read only scoped identities/counts, never raw children or private JSON.

    Uses current case authorization performed by scan before this call. Uploader
    and current office/endpoint guards remain separate. No unknown relationship
    is inferred from a caller-supplied ID or a matching display name.
    """
    from fastapi import HTTPException
    def identities(table,filters):
        q=supa.table(table).select('id',count='exact')
        for key,value in filters:q=q.eq(key,value)
        r=q.limit(limit+1).execute()
        if not isinstance(r.data,list) or type(r.count) is not int or r.count!=len(r.data) or not 0<=r.count<=limit:
            raise HTTPException(503,'Potpun skup povezanih zapisa nije potvrđen: '+table)
        ids=[str(row.get('id') or '') for row in r.data]
        if any(not value for value in ids) or len(ids)!=len(set(ids)):
            raise HTTPException(503,'Identitet povezanih zapisa nije potvrđen: '+table)
        return ids
    parents={}
    def parent_ids(kind):
        if kind in parents:return parents[kind]
        if kind=='jobs':
            if 'intake_jobs' not in inventory:raise HTTPException(503,'Roditelj prijema nije potvrđen.')
            result=identities('intake_jobs',[('uploaded_by',uid),('predmet_id',mid)])
        elif kind=='workflows':
            if 'workflow_instances' not in inventory:raise HTTPException(503,'Roditelj toka nije potvrđen.')
            from shared.kancelarija_utils import get_kancelarija_id_sync
            kid=get_kancelarija_id_sync(supa,uid)
            if not kid:raise HTTPException(503,'Aktuelna kancelarijska prava nisu potvrđena.')
            result=identities('workflow_instances',[('predmet_id',mid),('kancelarija_id',kid)])
        else:
            if 'intake_documents' not in inventory:raise HTTPException(503,'Roditelj izdvojenih podataka nije potvrđen.')
            result=[]
            for jid in parent_ids('jobs'):
                result.extend(identities('intake_documents',[('intake_job_id',jid)]))
            if len(result)>limit or len(result)!=len(set(result)):
                raise HTTPException(503,'Potpun skup roditeljskih dokumenata nije potvrđen.')
        parents[kind]=result;return result
    for table,(key,kind) in PARENT_GUARDS.items():
        if table not in inventory or table in qualified:continue
        if kind=='case_entity':
            # The canonical visibility helper requires BOTH the office and
            # matter ACL. The export already has the current case-owner guard.
            from shared.kancelarija_utils import get_kancelarija_id_sync
            kid=get_kancelarija_id_sync(supa,uid)
            if not kid:raise HTTPException(503,'Aktuelna kancelarijska prava nisu potvrđena.')
            found=identities(table,[('entity_type','predmet'),('entity_id',mid),('kancelarija_id',kid)])
            if found:raise HTTPException(409,'Spis sadrži još nekvalifikovanu kategoriju: '+table+'. Nema potpunog izvoza.')
        else:
            for pid in parent_ids(kind):
                if identities(table,[(key,pid)]):
                    raise HTTPException(409,'Spis sadrži još nekvalifikovanu kategoriju: '+table+'. Nema potpunog izvoza.')
