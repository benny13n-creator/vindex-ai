"""Bounded read-only case groups with explicit canonical authority bindings.

Only names in INSTALLED are executable. COLUMNS never discovers exportable
fields from a database; a fixed allowlist may narrow to an older installed
schema, while required identity/filter fields must exist and match readback.
"""
import copy
import asyncio
from fastapi import HTTPException

# Fixed public/business columns proposed from the versioned source contracts.
# No select('*'), runtime information_schema field discovery, or writer.
COLUMNS = {
 'portal_status_log':'id,praceni_predmet_id,user_id,status_tekst,status_datum,created_at',
 'predmet_issue_labels':'id,issue_id,label,izvor,created_at',
 'predmet_contradictions':'id,issue_id,relation_type,state,state_reason,tezina,created_at,updated_at',
 'predmet_contradiction_claims':'id,contradiction_id,dokaz_id,claim_identitet,observed_at,removed_at,removed_reason',
 'klijenti':'id,user_id,ime,prezime,firma,email,tip,status',
 'sef_log':'id,user_id,faktura_id,sef_id,sef_status,xml_bytes,poslato_at',
 'email_log':'id,user_id,faktura_id,poslato_na,status,poslato_at',
 'events':'id,event_type,user_id,predmet_id,payload,created_at,dispatched_at,correlation_id',
 'beni_projection':'id,user_id,predmet_id,task_id,record_type,scope,version,payload,read_version',
 'uploaded_documents':'id,user_id,predmet_id,naziv_fajla,tip_fajla,extracted_text,created_at',
 'vindex_memory':'id,user_id,firma_id,tip,sadrzaj,predmet_tip,ishod,tagovi,predmet_id,created_at',
 'intake_jobs':'id,source,status,predmet_id,kancelarija_id,uploaded_by,created_at,completed_at,finalizing_at,original_filename,mime_type,ocr_language,content_sha256,storage_path,assimilation_complete,beni_office_instance_id,admitted_mandate_id,admitted_revision',
 'intake_audit_log':'id,intake_job_id,event_type,actor,before,after,at',
 'recurring_templates':'id,user_id,klijent_id,predmet_id,naziv,ucestalost,iznos_rsd,opis,pdv_procenat,aktivan,sledeci_datum,created_at,updated_at',
 'notifications':'id,user_id,tip,naslov,poruka,predmet_id,prioritet,procitano,created_at',
 'email_notif_log':'id,user_id,predmet_id,datum_roka,dana_pre,poslato_at',
 'predmet_health_log':'id,predmet_id,health_score,rizik_label,logged_at',
 'decision_log':'id,user_id,predmet_id,akcija,kontekst,alternative,urgentnost,created_at',
 'proactive_alerts':'id,user_id,predmet_id,tip,naslov,opis,urgentnost,procitana,created_at',
 'outcome_log':'id,predmet_id,user_id,ishod,presudni_faktori,tip_spora,trajanje_meseci,vrednost_spora_rsd,komentar,created_at,updated_at,kontekst_poraza,uzroci',
 'recommendation_log':'id,user_id,predmet_id,tip_preporuke,tekst_preporuke,kontekst,prihvacena,ishod_pozitivan,confidence_score,created_at,bila_tacna,confidence_band,izvori_tezina,oblast_prava,valid_until,zastarela,zastarela_razlog',
 'lessons_learned':'id,user_id,predmet_id,tip_spora,lecija,kategorija,vaznost,primenjljivo_na,zastarela,zastarela_razlog,zastarela_at,created_at,broj_predmeta,grupa_id,oblast_prava,period_do,period_od,potvrdio,potvrdjeno_at,pouzdanost,status_lekcije',
 'counterfactual_log':'id,user_id,predmet_id,hipoteza,tip_hipoteze,odgovor,komentar,ai_procena,created_at,disclaimer,tip_odgovora',
 'style_analize':'id,user_id,predmet_id,dokument_naziv,skor,rezultat,profile_id,created_at',
 'ai_corrections':'id,user_id,kancelarija_id,predmet_id,context_type,original_output,edited_output,edit_distance,prompt_summary,tip_dokumenta,processed,created_at,partner_uid,tip_korekcije',
 'memory_graph_edges':'id,kancelarija_id,from_type,from_id,from_naziv,to_type,to_id,to_naziv,relacija,predmet_id,ishod,snaga,kontekst,created_at',
 'memory_entries':'id,kancelarija_id,user_id,entity_type,entity_id,entity_name,tip,sadrzaj,kontekst,vaznost,aktivan,created_at,updated_at,confidence,izvor,potvrde_count,potvrdjeno_od,expires_at,zastarela',
 'workflow_instances':'id,kancelarija_id,predmet_id,template_id,naziv,kreirao_uid,status,current_step,started_at,completed_at,created_at',
 'workflow_steps':'id,workflow_id,kancelarija_id,step_idx,naziv,opis,assigned_uid,status,rok_datum,eskalacija_dana,completed_at,ishod,komentar,created_at,updated_at',
 'twin_simulacije':'id,predmet_id,user_id,scenariji,kljucne_tacke,optimalna_strategija,hipoteza,tip,created_at',
 'user_knowledge':'id,user_id,naslov,sadrzaj,tagovi,predmet_id,created_at,updated_at',
 'simulator_partije':'id,predmet_id,user_id,istorija,status,created_at,updated_at',
 'commander_analize':'id,user_id,predmet_id,analiza,tip,created_at',
 'evidence_grafovi':'id,predmet_id,user_id,podaci,created_at,updated_at',
 'predmet_genome_history':'id,predmet_id,user_id,verzija,genome_data,snaga_procent,trigger_event,created_at',
 'predictor_analize':'id,user_id,predmet_id,tip_postupka,tip_analize,opis,analiza,created_at',
 'hearing_briefovi':'id,user_id,predmet_id,rociste_naziv,datum,brief,created_at',
 'saradnja_audit':'id,predmet_id,user_id,akcija,detalji,created_at',
 'intake_documents':'id,intake_job_id,document_type,classification_confidence,classification_method,ocr_confidence,ocr_used,suggested_filename,created_at,source_review',
 'extracted_entities':'id,document_id,entity_type,value,confidence,extraction_method,reviewed,corrected_value,created_at',
 'intake_review_queue':'id,intake_job_id,document_id,reason,low_confidence_fields,resolved_at,resolved_by,created_at',
 'intake_processing_outcomes':'id,intake_job_id,segment_id,document_type,ocr_confidence,entity_confidence,user_corrected,fields_corrected,correction_reason,error_source,processing_time_ms,created_at',
 'reasoning_graph':'id,predmet_id,user_id,verzija,genome_verzija,trigger_event,status,greska,created_at',
 'reasoning_nodes':'id,graph_id,predmet_id,user_id,node_type,label,detalji,created_from_event_id,created_at',
 'reasoning_edges':'id,graph_id,predmet_id,user_id,edge_type,from_node_id,to_node_id,created_at',
 'reasoning_evidence':'id,node_id,predmet_id,user_id,dokaz_id,dokument_id,napomena,created_at',
 'reasoning_sources':'id,node_id,predmet_id,user_id,zakon,clan,retrieval_score,created_at',
 'reasoning_confidence':'id,node_id,predmet_id,user_id,evidence_coverage,retrieval_agreement,precedent_support,model_certainty,confidence_total,created_at',
 'agent_recommendations':'id,user_id,predmet_id,agent_type,naslov,opis,payload,status,dedup_key,created_at,resolved_at',
 'praceni_predmeti':'id,user_id,predmet_id,naziv,broj_predmeta,sud_naziv,sud_kod,poslednji_status,poslednji_status_datum,poslednja_provera,aktivan,created_at,current_status,last_successful_check_at',
 'intake_job_segments':'id,intake_job_id,segment_index,start_page,end_page,segmentation_reason,segmentation_confidence,segmentation_method,boundary_signals,status,document_id,assimilation_status,attempts,max_attempts,created_at,updated_at',
 'case_intelligence_summaries':'id,predmet_id,event_id,reason,correlation_id,dokumenata_dodato,novi_dokazi,novi_dogadjaji,kontradikcije_pronadjene,rizici_koji_zahtevaju_paznju,novi_rokovi,dokumenti_niska_sigurnost,genome_verzija_pre,genome_verzija_posle,detalji,created_at',
 'predmet_issues':'id,predmet_id,user_id,label,status,merged_into,close_reason,closed_at,created_at,updated_at,initial_claim_fingerprint',
 'autonomy_work_items':'id,user_id,predmet_id,kancelarija_id,agent_type,recommendation_id,reviewed_by,work_type,status,title,summary,reason,trigger_type,quality_state,source_version,case_action_id,queued_at,ready_at,resolved_at,updated_at,trigger_ref,content_json,source_refs,review_note,safe_error_code',
 'email_podsetnik_dogadjaj':'id,user_id,predmet_id,tip,dogadjaj_id,datum_dogadjaja,svrha,stanje,pokusaja,prijavljeno_at,rezervisano_at,azurirano_at',
 'intake_field_applications':'id,job_id,predmet_id,actor_id,source_hash,confirmed,provenance,before_values,after_values,created_at',
}

# Deliberately unresolved: selecting a few harmless columns cannot qualify
# these rows while dropping their business-only payload/decision/history.
BLOCKED_PROJECTIONS = {
 'events':'business payload + nullable actor/case derived through intake parent',
 'intake_audit_log':'reviewed before/after legal changes mixed with operational JSON',
 'beni_projection':'current task/result visibility and read-version metadata; no stale cached truth',
 'uploaded_documents':'missing canonical original identity/reference',
 'vindex_memory':'retired by 075; nonempty surviving content requires provenance',
}

REQUIRED_GUARDS = {
 'recurring_templates':('financial_authority','client_owner','case_owner'),
 'ai_corrections':('case_owner','actor_owner','current_office'),
 'memory_graph_edges':('current_office','memorija_vidljivost.vidljive_veze','all_endpoints_authorized'),
 'memory_entries':('current_office','memorija_vidljivost.vidljive_beleske','case_entity_scope'),
 'workflow_instances':('current_office','case_owner','workflow_steps_complete'),
 'workflow_steps':('authorized_workflow_parent','same_current_office'),
 'intake_documents':('job_uploaded_by','current_intake_case'),
 'extracted_entities':('authorized_document_parent','authorized_intake_job'),
 'intake_review_queue':('authorized_intake_job','document_job_agrees'),
 'intake_processing_outcomes':('authorized_intake_job','segment_job_agrees'),
 'intake_job_segments':('authorized_intake_job','document_job_agrees'),
 'reasoning_nodes':('case_owner','actor_owner','graph_case_owner_agrees'),
 'reasoning_edges':('case_owner','actor_owner','both_nodes_same_authorized_graph'),
 'reasoning_evidence':('case_owner','actor_owner','node_case_agrees','document_evidence_case_agrees'),
 'reasoning_sources':('case_owner','actor_owner','node_case_agrees'),
 'reasoning_confidence':('case_owner','actor_owner','node_case_agrees'),
 'autonomy_work_items':('routers.autonomy._ucitaj_svoj','current_case_access','source_reference_visibility'),
 'intake_field_applications':('case_owner','actor_owner','job_uploaded_by','source_hash_matches'),
}

def qualification_plan():
    """Pure review output; must not be treated as permission to query a table."""
    return {name:{'columns':columns.split(','),
                  'guards':list(REQUIRED_GUARDS.get(name,('case_owner','canonical_module_owner'))),
                  'status':'NOT_VERIFIED'} for name,columns in COLUMNS.items()}


OWNER_GROUP = frozenset(('notifications','email_notif_log','decision_log','proactive_alerts',
 'outcome_log','recommendation_log','lessons_learned','counterfactual_log','style_analize',
 'twin_simulacije','user_knowledge','simulator_partije','commander_analize','evidence_grafovi',
 'predmet_genome_history','predictor_analize','hearing_briefovi','agent_recommendations',
 'praceni_predmeti','predmet_issues','email_podsetnik_dogadjaj'))
CASE_GROUP = frozenset(('predmet_health_log','case_intelligence_summaries'))
OFFICE_GROUP=frozenset(('ai_corrections','workflow_instances','workflow_steps','memory_graph_edges','memory_entries'))
INTAKE_GROUP=frozenset(('intake_jobs','intake_audit_log','intake_documents','extracted_entities',
 'intake_review_queue','intake_processing_outcomes','intake_job_segments','intake_field_applications'))
REASONING_GROUP=frozenset(('reasoning_graph','reasoning_nodes','reasoning_edges','reasoning_evidence','reasoning_sources','reasoning_confidence'))
FINAL_GROUP=frozenset(('recurring_templates','saradnja_audit','autonomy_work_items','events','beni_projection','vindex_memory','uploaded_documents'))
PARENT_HISTORY_GROUP=frozenset(('portal_status_log','predmet_issue_labels','predmet_contradictions','predmet_contradiction_claims'))
INSTALLED = OWNER_GROUP | CASE_GROUP | OFFICE_GROUP | INTAKE_GROUP | REASONING_GROUP | FINAL_GROUP | PARENT_HISTORY_GROUP
SOURCE_RELATIONS=frozenset(('audit_immutable','klijenti','sef_log','email_log'))

# Closed schema policy. These fixed omissions have an operational/credential
# purpose in the cited canonical tables; they are not a wildcard for new fields.
# New business/schema fields stop a complete export until separately reviewed.
OMITTED_COLUMNS={
 'predmet_dokumenti':{'pinecone_namespace'},
 'staging_memory':{'pinecone_indexed','pinecone_namespace','promocija_token','promocija_preuzeta_at'},
 'fakture':{'output10_key','output10_request','billing_request_key','billing_request'},
 'client_portal_uploads':{'token_hash'},
 'events':{'dispatch_attempts','last_error','claimed_at'},
 'intake_jobs':{'idempotency_key','attempts','max_attempts','next_retry_at','last_error','claimed_at',
   'lease_revision','lease_role','lease_until','finished_lease_revision'},
 'reasoning_graph':{'greska'},
 'intake_job_segments':{'last_error'},
 'email_podsetnik_dogadjaj':{'greska'},
 'praceni_predmeti':{'poslednja_greska','last_error'},
 'sef_log':{'greska'},'email_log':{'greska'},
 'autonomy_work_items':{'dedupe_key','cost_class','budget_key','budget_units','reserved_day','claimed_at','lease_owner',
   'lease_expires_at','attempt_count','max_attempts'},
}

def check_columns(table,available,declared):
    known=set(declared.split(','))|{'created_at','updated_at'}|OMITTED_COLUMNS.get(table,set())
    if set(available)-known:
        raise HTTPException(409,'Neklasifikovana polja kategorije spisa: '+table)


def bounded(supa,table,inventory,filters,*,limit=200,page=50,columns=None):
    """Exact pagination and scope readback; no unknown count, duplicate or cap."""
    declared=(columns or COLUMNS[table]+',created_at,updated_at').split(',')
    available=set(inventory[table]['columns'])
    if table not in SOURCE_RELATIONS:check_columns(table,available,COLUMNS[table])
    required={'id'}|{key.split('->>')[0] for key,value in filters}
    if not required<=available:
        raise HTTPException(503,'Identitet ili pravo kategorije nisu potvrđeni: '+table)
    selected=[key for key in declared if key in available]
    # Scope predicates are read back for verification, never accepted solely
    # because a transport returned HTTP 200. They are explicit server bindings.
    for key in sorted(required):
        if key not in selected:selected.append(key)
    result=[];seen=set();total=None
    def query():
        q=supa.table(table).select(','.join(selected),count='exact')
        for key,value in filters:q=q.eq(key,value)
        return q
    from shared.stranicenje import strana_ili_prazna
    for offset in range(0,limit,page):
        r=strana_ili_prazna(lambda:query().order('id').range(offset,offset+page-1).execute(),
            lambda:query().limit(1).execute())
        if not isinstance(r.data,list) or type(r.count) is not int or not 0<=r.count<=limit:
            raise HTTPException(503,'Potpun skup kategorije nije potvrđen: '+table)
        if total is None:total=r.count
        if r.count!=total or len(r.data)!=min(page,max(0,total-offset)):
            raise HTTPException(503,'Kategorija je skraćena ili promenjena: '+table)
        for row in r.data:
            if not isinstance(row,dict) or not row.get('id') or set(row)-set(selected):
                raise HTTPException(503,'Oblik kategorije nije potvrđen: '+table)
            def actual(key):
                if '->>' not in key:return row.get(key)
                field,child=key.split('->>',1);parent=row.get(field)
                return parent.get(child) if isinstance(parent,dict) else None
            if any(str(actual(key))!=str(value) for key,value in filters):
                raise HTTPException(503,'Pripadnost kategorije nije potvrđena: '+table)
            key=str(row['id'])
            if key in seen:raise HTTPException(503,'Ponovljena stranica kategorije: '+table)
            seen.add(key);result.append(copy.deepcopy(row))
        if len(result)==total:return result
    raise HTTPException(503,'Kategorija prelazi potvrđeni limit: '+table)


def read(supa,uid,mid,inventory,base=None):
    """Run after the current canonical case-owner/tombstone guard in scan."""
    result={}
    for table in sorted((OWNER_GROUP|CASE_GROUP) & set(inventory)):
        filters=[('predmet_id',mid)]
        if table in OWNER_GROUP:filters.append(('user_id',uid))
        result[table]=bounded(supa,table,inventory,filters)
    result.update(read_office(supa,uid,mid,inventory))
    result.update(read_intake(supa,uid,mid,inventory))
    result.update(read_reasoning(supa,uid,mid,inventory,base or {}))
    result.update(read_final(supa,uid,mid,inventory,{**(base or {}),**result}))
    result.update(read_related(supa,uid,mid,inventory,{**(base or {}),**result}))
    return result


TECHNICAL_AUDIT=frozenset(('data_export','data_export_failed','predmet_view','dokument_view','dokument_download',
 'login_success','login_failed','logout','password_change','2fa_enable','2fa_disable',
 'admin_access','api_key_rotation','user_role_change','firm_settings_change','account_delete','gdpr_erasure'))

def resource_refs(mid,base):
    mapping={'rok':'predmet_hronologija','hronologija':'predmet_hronologija','rociste':'rocista',
      'staging':'staging_memory','staging_memory':'staging_memory','nacrt':'staging_memory','draft':'staging_memory',
      'dokument':'predmet_dokumenti','predmet_dokument':'predmet_dokumenti','intake_job':'intake_jobs',
      'intake_document':'intake_documents','extracted_entity':'extracted_entities','intake_review':'intake_review_queue',
      'faktura':'fakture','billing_entry':'billing_entries','zadatak':'zadaci','autonomy_work_item':'autonomy_work_items'}
    refs={name:sorted({str(r['id']) for r in base.get(table,[])}) for name,table in mapping.items()}
    refs['predmet']=[mid]
    refs['obaveza']=sorted(['rok:'+r['id'] for r in base.get('predmet_hronologija',[])]+['rociste:'+r['id'] for r in base.get('rocista',[])])
    outputs=base.get('_outputs',[])
    refs['matter_output']=sorted({mid+'/'+str(r['id']) for r in outputs})
    refs['matter_test_draft']=sorted({value for r in outputs for value in (str(r['id']),mid+'/'+str(r['id']))})
    return refs

def read_related(supa,uid,mid,inventory,base):
    result={}
    if 'portal_status_log' in inventory:
        if 'praceni_predmeti' not in inventory:raise HTTPException(503,'Roditelj istorije praćenja nije potvrđen.')
        rows=[]
        for parent in base.get('praceni_predmeti',[]):
            refs=bounded(supa,'portal_status_log',inventory,[('praceni_predmet_id',parent['id'])],
                columns='id,praceni_predmet_id,user_id')
            if any(str(r.get('user_id'))!=uid for r in refs):
                raise HTTPException(403,'Istorija praćenja nema istog ovlašćenog vlasnika.')
            for ref in refs:
                part=bounded(supa,'portal_status_log',inventory,[('id',ref['id']),('praceni_predmet_id',parent['id']),('user_id',uid)])
                if len(part)!=1:raise HTTPException(409,'Istorija praćenja je promenjena.')
                rows.extend(part)
        result['portal_status_log']=union_rows([rows])
    issue_children={'predmet_issue_labels','predmet_contradictions','predmet_contradiction_claims'}&set(inventory)
    if issue_children:
        if 'predmet_issues' not in inventory:raise HTTPException(503,'Roditeljska šema spornih tačaka nije potvrđena.')
        issues=base.get('predmet_issues',[]);issue_ids={str(r['id']) for r in issues}
        if any(r.get('merged_into') and str(r['merged_into']) not in issue_ids for r in issues):
            raise HTTPException(409,'Istorija spajanja sporne tačke nema dozvoljeno poreklo.')
        for table in ('predmet_issue_labels','predmet_contradictions'):
            if table in inventory:
                result[table]=union_rows(bounded(supa,table,inventory,[('issue_id',parent['id'])]) for parent in issues)
        if 'predmet_contradiction_claims' in inventory:
            if 'predmet_contradictions' not in inventory:raise HTTPException(503,'Roditelj članstva tvrdnji nije potvrđen.')
            evidence={str(r['id']) for r in base.get('predmet_dokazi',[])};records=[]
            for parent in result.get('predmet_contradictions',[]):
                refs=bounded(supa,'predmet_contradiction_claims',inventory,[('contradiction_id',parent['id'])],
                    columns='id,contradiction_id,dokaz_id')
                if any(str(r.get('dokaz_id')) not in evidence for r in refs):
                    raise HTTPException(403,'Članstvo tvrdnje upućuje na dokaz izvan dozvoljenog spisa.')
                for ref in refs:
                    part=bounded(supa,'predmet_contradiction_claims',inventory,[('id',ref['id']),
                        ('contradiction_id',parent['id']),('dokaz_id',ref['dokaz_id'])])
                    if len(part)!=1:raise HTTPException(409,'Članstvo tvrdnje je promenjeno.')
                    records.extend(part)
            result['predmet_contradiction_claims']=union_rows([records])
    if 'klijenti' in inventory:
        from shared.ownership import zahtevaj
        records=[]
        for cid in sorted({str(r['klijent_id']) for r in base.get('predmet_klijenti',[])}):
            zahtevaj(supa,'klijenti',cid,uid)
            part=bounded(supa,'klijenti',inventory,[('id',cid),('user_id',uid)])
            if len(part)!=1:raise HTTPException(409,'Stranka spisa je promenjena tokom pripreme.')
            records.extend(part)
        result['case_parties']=records
    for table in ('sef_log','email_log'):
        if table not in inventory:continue
        records=[]
        for invoice in base.get('fakture',[]):
            records.extend(bounded(supa,table,inventory,[('user_id',uid),('faktura_id',invoice['id'])]))
        result[table]=union_rows([records])
    if 'audit_immutable' in inventory:
        from shared.audit_immutable import AUDITABLE_ACTIONS
        refs=resource_refs(mid,base)
        response=supa.rpc('matter_archive_decisions',{'p_actor':uid,'p_matter':mid,'p_refs':refs}).execute()
        value=response.data
        if not isinstance(value,dict) or value.get('projection_version')!=1 or type(value.get('count')) is not int or not isinstance(value.get('rows'),list) or value['count']!=len(value['rows']) or not 0<=value['count']<=200:
            raise HTTPException(503,'Potpuna istorija poslovnih odluka nije potvrđena.')
        records=value['rows'];ids=set();seqs=set()
        fields={'id','seq','user_id','action','resource_type','resource_id','created_at','metadata'}
        for row in records:
            if not isinstance(row,dict) or set(row)-fields or str(row.get('user_id'))!=uid or not row.get('id') or row['id'] in ids or type(row.get('seq')) is not int or row['seq'] in seqs:
                raise HTTPException(503,'Identitet istorije odluka nije potvrđen.')
            if row.get('action') not in AUDITABLE_ACTIONS or row['action'] in TECHNICAL_AUDIT or not isinstance(row.get('metadata'),dict):
                raise HTTPException(409,'Neklasifikovana poslovna audit projekcija.')
            metadata=row['metadata'];bindings=[metadata.get('predmet_id'),metadata.get('matter_id')]
            for path in (('source_binding_v1','row','predmet_id'),('hearing_source_binding_v1','predmet_id')):
                item=metadata
                for key in path:item=item.get(key) if isinstance(item,dict) else None
                bindings.append(item)
            if any(str(value)!=mid for value in bindings if value is not None):
                raise HTTPException(403,'Odluka ima neusaglašeno poreklo predmeta.')
            rid=str(row.get('resource_id') or '')
            scoped=((row.get('resource_type')=='predmet' and rid==mid)
                or rid.startswith((mid+'/',mid+'|'))
                or rid in refs.get(row.get('resource_type'),[])
                or mid in [str(value) for value in bindings if value is not None])
            if not scoped:raise HTTPException(403,'Odluka nema potvrđenu vezu sa spisom.')
            ids.add(row['id']);seqs.add(row['seq'])
            row['metadata']=business_change(row['metadata'])
        result['case_decision_audit']=sorted(records,key=lambda r:r['seq'])
    return result


def current_office(supa,uid):
    from shared.kancelarija_utils import get_kancelarija_id_sync
    value=get_kancelarija_id_sync(supa,uid)
    if not value:raise HTTPException(503,'Aktuelna kancelarijska prava nisu potvrđena.')
    return str(value)


def union_rows(groups):
    found={}
    for rows in groups:
        for row in rows:
            key=str(row['id'])
            if key in found and found[key]!=row:
                raise HTTPException(409,'Veza je promenjena tokom čitanja spisa.')
            found[key]=row
    if len(found)>200:raise HTTPException(413,'Povezani skup prelazi potvrđeni limit.')
    return [found[key] for key in sorted(found)]


def read_office(supa,uid,mid,inventory):
    result={};installed=OFFICE_GROUP&set(inventory)
    if not installed:return result
    # The owner of a personal correction can still read their own content; a
    # non-null office reference additionally requires current membership.
    if 'ai_corrections' in installed:
        refs=bounded(supa,'ai_corrections',inventory,[('predmet_id',mid),('user_id',uid)],
                     columns='id,user_id,predmet_id,kancelarija_id')
        if any(r.get('kancelarija_id') for r in refs):
            kid=current_office(supa,uid)
            if any(r.get('kancelarija_id') not in (None,kid) for r in refs):
                raise HTTPException(403,'Korekcija nije u dozvoljenoj kancelariji.')
        rows=[]
        for ref in refs:
            filters=[('id',ref['id']),('predmet_id',mid),('user_id',uid)]
            if ref.get('kancelarija_id'):filters.append(('kancelarija_id',ref['kancelarija_id']))
            part=bounded(supa,'ai_corrections',inventory,filters)
            if len(part)!=1:raise HTTPException(409,'Korekcija je promenjena tokom pripreme.')
            rows.extend(part)
        result['ai_corrections']=rows
    if not (installed-{'ai_corrections'}):return result
    kid=current_office(supa,uid)
    # An out-of-office case entity cannot silently become an empty export.
    # Resolve metadata before reading other graph body/name fields.
    memory_refs=None
    if 'memory_entries' in installed:
        memory_refs=bounded(supa,'memory_entries',inventory,[('entity_type','predmet'),('entity_id',mid)],
            columns='id,kancelarija_id,entity_type,entity_id')
        if any(str(r.get('kancelarija_id'))!=kid for r in memory_refs):
            raise HTTPException(403,'Predmetna memorija nije u dozvoljenoj kancelariji.')
    if 'workflow_instances' in installed:
        refs=bounded(supa,'workflow_instances',inventory,[('predmet_id',mid)],columns='id,predmet_id,kancelarija_id')
        if any(str(r.get('kancelarija_id'))!=kid for r in refs):
            raise HTTPException(403,'Tok predmeta nije u dozvoljenoj kancelariji; izvoz nije potpun.')
        workflows=bounded(supa,'workflow_instances',inventory,[('predmet_id',mid),('kancelarija_id',kid)])
        if {r['id'] for r in workflows}!={r['id'] for r in refs}:
            raise HTTPException(409,'Tok predmeta je promenjen tokom pripreme.')
        result['workflow_instances']=workflows
        if 'workflow_steps' in installed:
            steps=[]
            for workflow in workflows:
                refs=bounded(supa,'workflow_steps',inventory,[('workflow_id',workflow['id'])],
                             columns='id,workflow_id,kancelarija_id')
                if any(str(r.get('kancelarija_id'))!=kid for r in refs):
                    raise HTTPException(403,'Kancelarija koraka ne odgovara dozvoljenom toku.')
                for ref in refs:
                    part=bounded(supa,'workflow_steps',inventory,[('id',ref['id']),('workflow_id',workflow['id']),('kancelarija_id',kid)])
                    if len(part)!=1:raise HTTPException(409,'Korak je promenjen tokom pripreme.')
                    steps.extend(part)
            if len(steps)>200:raise HTTPException(413,'Koraci prelaze potvrđeni limit.')
            result['workflow_steps']=sorted(steps,key=lambda r:str(r['id']))
    elif 'workflow_steps' in installed:
        raise HTTPException(503,'Roditeljska šema toka nije potvrđena.')
    from shared.memorija_vidljivost import vidljive_veze,vidljive_beleske
    if 'memory_graph_edges' in installed:
        scopes=([('predmet_id',mid)],
                [('from_type','predmet'),('from_id',mid)],
                [('to_type','predmet'),('to_id',mid)])
        refs=union_rows(bounded(supa,'memory_graph_edges',inventory,filters,
            columns='id,kancelarija_id,predmet_id,from_type,from_id,to_type,to_id') for filters in scopes)
        if any(str(r.get('kancelarija_id'))!=kid for r in refs) or len(vidljive_veze(supa,uid,refs))!=len(refs):
            raise HTTPException(403,'Oba kraja predmetne veze nisu dostupna za ovaj izvoz.')
        records=[]
        for ref in refs:
            filters=[(k,ref[k]) for k in ('id','kancelarija_id','from_type','from_id','to_type','to_id')]
            part=bounded(supa,'memory_graph_edges',inventory,filters)
            if len(part)!=1:raise HTTPException(409,'Veza je promenjena tokom pripreme.')
            records.extend(part)
        result['memory_graph_edges']=records
    if 'memory_entries' in installed:
        scopes=[('entity_type','predmet'),('entity_id',mid)]
        refs=memory_refs
        if any(str(r.get('kancelarija_id'))!=kid for r in refs) or len(vidljive_beleske(supa,uid,refs))!=len(refs):
            raise HTTPException(403,'Predmetna memorija nije dostupna za ovaj izvoz.')
        records=[]
        for ref in refs:
            part=bounded(supa,'memory_entries',inventory,[('id',ref['id']),('kancelarija_id',kid),*scopes])
            if len(part)!=1:raise HTTPException(409,'Memorija je promenjena tokom pripreme.')
            records.extend(part)
        result['memory_entries']=records
    return result


def authorize(supa,uid,mid,tables):
    """Current rights at delivery; does not regenerate or mutate case work."""
    if tables.get('billing_entries') or tables.get('fakture'):
        from shared.matter_archive import financial_right
        financial_right(supa,uid,mid)
    office_rows=[r for t in OFFICE_GROUP for r in tables.get(t,[]) if r.get('kancelarija_id')]
    if office_rows:
        kid=current_office(supa,uid)
        if any(str(r['kancelarija_id'])!=kid for r in office_rows):
            raise HTTPException(403,'Pravo kancelarijskog izvoza je promenjeno.')
    from shared.memorija_vidljivost import vidljive_veze,vidljive_beleske
    edges=tables.get('memory_graph_edges',[]);notes=tables.get('memory_entries',[])
    if edges and len(vidljive_veze(supa,uid,edges))!=len(edges):
        raise HTTPException(403,'Pravo na povezani predmet ili klijenta je opozvano.')
    if notes and len(vidljive_beleske(supa,uid,notes))!=len(notes):
        raise HTTPException(403,'Pravo na predmetnu memoriju je opozvano.')
    for table in OWNER_GROUP|REASONING_GROUP|{'ai_corrections','recurring_templates','autonomy_work_items','beni_projection','vindex_memory'}:
        expected={str(r['id']) for r in tables.get(table,[])}
        if not expected:continue
        response=supa.table(table).select('id,user_id,predmet_id',count='exact').eq('user_id',uid).eq('predmet_id',mid).limit(201).execute()
        if not isinstance(response.data,list) or type(response.count) is not int or response.count!=len(response.data) or response.count>200:
            raise HTTPException(503,'Aktuelno modulско pravo nije potvrđeno: '+table)
        if any(str(r.get('user_id'))!=uid or str(r.get('predmet_id'))!=mid for r in response.data):
            raise HTTPException(503,'Aktuelna pripadnost modula nije potvrđena: '+table)
        if not expected<={str(r['id']) for r in response.data}:
            raise HTTPException(403,'Pravo na sačuvani modul je promenjeno: '+table)
    from shared.ownership import zahtevaj
    for party in tables.get('case_parties',[]):
        zahtevaj(supa,'klijenti',party['id'],uid)
    for template in tables.get('recurring_templates',[]):
        if template.get('klijent_id'):zahtevaj(supa,'klijenti',template['klijent_id'],uid)
    jobs=tables.get('intake_jobs',[])
    if jobs:
        result=supa.table('intake_jobs').select('id,uploaded_by,predmet_id',count='exact').eq('uploaded_by',uid).eq('predmet_id',mid).limit(201).execute()
        if not isinstance(result.data,list) or type(result.count) is not int or result.count!=len(result.data) or result.count>200:
            raise HTTPException(503,'Aktuelna prava prijema nisu potvrđena.')
        if any(str(r.get('uploaded_by'))!=uid or str(r.get('predmet_id'))!=mid for r in result.data):
            raise HTTPException(503,'Aktuelna pripadnost prijema nije potvrđena.')
        if not {str(r['id']) for r in jobs}<={str(r['id']) for r in result.data}:
            raise HTTPException(403,'Pravo na izvorni prijem je promenjeno.')


OPERATIONAL_KEYS=frozenset(('error','last_error','lease_owner','lease_expires_at',
 'claim_token','promotion_token','promocija_token','budget_key','reserved_day',
 'provider_request','provider_response','stack_trace','traceback'))

def business_change(value):
    """Typed intake audit JSON: retain legal values, signal technical redaction.

    No filtering of original documents or saved legal text. These keys are the
    operational fields written by the queue; arbitrary legal value keys survive.
    Credential/system metadata is additionally filtered by public_metadata.
    """
    if isinstance(value,list):return [business_change(v) for v in value]
    if not isinstance(value,dict):return value
    result={k:business_change(v) for k,v in value.items() if k not in OPERATIONAL_KEYS}
    hidden=sorted(set(value)&OPERATIONAL_KEYS)
    if hidden:result['omitted_operational_fields']=hidden
    return result


def validate_payload_scope(value,uid,mid,task=None):
    if isinstance(value,list):
        for item in value:validate_payload_scope(item,uid,mid,task)
    elif isinstance(value,dict):
        for key,item in value.items():
            if key=='predmet_id' and item is not None and str(item)!=mid:
                raise HTTPException(403,'Poslovna projekcija upućuje na drugi predmet.')
            if key=='task_id' and task is not None and item is not None and str(item)!=task:
                raise HTTPException(403,'Projekcija upućuje na drugi primarni zadatak.')
            validate_payload_scope(item,uid,mid,task)


def read_final(supa,uid,mid,inventory,base):
    installed=FINAL_GROUP&set(inventory);result={}
    owned=[('predmet_id',mid),('user_id',uid)]
    from shared.ownership import zahtevaj
    if 'recurring_templates' in installed:
        refs=bounded(supa,'recurring_templates',inventory,owned,columns='id,user_id,predmet_id,klijent_id')
        records=[]
        for ref in refs:
            if ref.get('klijent_id'):zahtevaj(supa,'klijenti',ref['klijent_id'],uid)
            part=bounded(supa,'recurring_templates',inventory,[*owned,('id',ref['id'])])
            if len(part)!=1 or part[0].get('klijent_id')!=ref.get('klijent_id'):
                raise HTTPException(409,'Obračunski šablon je promenjen tokom pripreme.')
            records.extend(part)
        result['recurring_templates']=records
    if 'saradnja_audit' in installed:
        # Canonical get_audit_log is case-owner scoped, not actor scoped.
        records=bounded(supa,'saradnja_audit',inventory,[('predmet_id',mid)])
        for record in records:
            if 'detalji' in record:record['detalji']=business_change(record['detalji'])
        result['saradnja_audit']=records
    if 'vindex_memory' in installed:
        # Read-only recovery of retained historical content. 058 owner RLS is
        # retained; 075 retirement must not be interpreted as data deletion.
        result['vindex_memory']=bounded(supa,'vindex_memory',inventory,owned)
    if 'uploaded_documents' in installed:
        records=bounded(supa,'uploaded_documents',inventory,owned)
        if records:
            # 057 has no canonical original reference. Reading this condition is
            # qualified; guessing a match by name/text would not be recovery.
            raise HTTPException(409,'LEGACY_ORIGINAL_UNAVAILABLE (uploaded_documents): sačuvani tekst nema proverljivu vezu sa originalnim fajlom. Potpun izvoz nije napravljen.')
        result['uploaded_documents']=[]
    if 'autonomy_work_items' in installed:
        from routers.autonomy import _ucitaj_svoj,_DETALJ_KOLONE
        refs=bounded(supa,'autonomy_work_items',inventory,owned,columns='id,user_id,predmet_id')
        records=[]
        for ref in refs:
            extra=','.join(k for k in ('kancelarija_id','agent_type','recommendation_id','reviewed_by') if k in inventory['autonomy_work_items']['columns'])
            record=asyncio.run(_ucitaj_svoj(supa,uid,str(ref['id']),_DETALJ_KOLONE+(','+extra if extra else '')))
            if str(record.get('id'))!=str(ref['id']) or str(record.get('predmet_id'))!=mid:
                raise HTTPException(409,'Radni proizvod je promenjen tokom pripreme.')
            validate_payload_scope(record.get('source_refs'),uid,mid)
            # Owner is retained as explicit readback provenance, never a lease
            # or worker identity. Content/notes are the canonical public detail.
            record['user_id']=uid
            records.append(record)
        result['autonomy_work_items']=records
    if 'events' in installed:
        sets=[bounded(supa,'events',inventory,[('predmet_id',mid)])]
        parents={str(j['id']):j for j in base.get('intake_jobs',[])}
        for jid in parents:
            sets.append(bounded(supa,'events',inventory,[('payload->>intake_job_id',jid)]))
        records=union_rows(sets)
        for record in records:
            payload=record.get('payload')
            if not isinstance(payload,dict):raise HTTPException(503,'Poslovni događaj nije čitljiv.')
            jid=payload.get('intake_job_id')
            if jid and str(jid) not in parents:
                raise HTTPException(403,'Događaj nema dozvoljen roditeljski prijem.')
            if record.get('predmet_id') is not None and str(record['predmet_id'])!=mid:
                raise HTTPException(409,'Predmet događaja ne odgovara njegovom izvoru.')
            validate_payload_scope(payload,uid,mid)
            record['payload']=business_change(payload)
        result['events']=records
    if 'beni_projection' in installed:
        from shared.beni_repository import checked_row
        from shared.beni import load
        records=bounded(supa,'beni_projection',inventory,owned);tasks={}
        for record in records:
            checked_row(record,uid)
            task=str(record['task_id']);payload=record.pop('payload')
            validate_payload_scope(payload,uid,mid,task)
            if task not in tasks:tasks[task]=asyncio.run(load(supa,uid,task))
            parent,current=tasks[task]
            if str(parent.get('predmet_id'))!=mid:
                raise HTTPException(403,'Primarni posao projekcije nije u ovom predmetu.')
            record['stored_projection']=business_change(payload)
            record['stored_projection_is_current']=any(item.get('fingerprint')==payload.get('fingerprint') for item in current)
            record['current_authoritative_items']=current
            record['source_observation']='READ_ONLY_PRIMARY_TASK_READBACK'
        result['beni_projection']=records
    return result


def read_intake(supa,uid,mid,inventory):
    installed=INTAKE_GROUP&set(inventory)
    if not installed:return {}
    if 'intake_jobs' not in inventory:
        raise HTTPException(503,'Roditeljska šema prijema nije potvrđena.')
    jobs=bounded(supa,'intake_jobs',inventory,[('predmet_id',mid),('uploaded_by',uid)])
    result={'intake_jobs':jobs}
    for table in installed-{'intake_jobs'}:result[table]=[]
    if 'extracted_entities' in installed and 'intake_documents' not in inventory:
        raise HTTPException(503,'Roditeljska šema izdvojenih podataka nije potvrđena.')
    document_jobs={};entity_jobs={};segment_jobs={}
    for job in jobs:
        jid=str(job['id'])
        documents=bounded(supa,'intake_documents',inventory,[('intake_job_id',jid)]) if 'intake_documents' in installed else []
        if 'intake_documents' in installed:result['intake_documents'].extend(documents)
        for document in documents:
            did=str(document['id']);document_jobs[did]=jid
            if 'extracted_entities' in installed:
                entities=bounded(supa,'extracted_entities',inventory,[('document_id',did)])
                result['extracted_entities'].extend(entities)
                for entity in entities:entity_jobs[str(entity['id'])]=jid
        for table in ('intake_job_segments','intake_review_queue','intake_audit_log','intake_processing_outcomes'):
            if table not in installed:continue
            rows=bounded(supa,table,inventory,[('intake_job_id',jid)])
            for row in rows:
                did=row.get('document_id')
                if did and document_jobs.get(str(did))!=jid:
                    raise HTTPException(403,'Dokument ne pripada dozvoljenom prijemu.')
                if table=='intake_job_segments':segment_jobs[str(row['id'])]=jid
                if table=='intake_audit_log':
                    for field in ('before','after'):row[field]=business_change(row.get(field))
                if table=='intake_processing_outcomes' and row.get('segment_id') and segment_jobs.get(str(row['segment_id']))!=jid:
                    raise HTTPException(403,'Ishod ne pripada segmentu dozvoljenog prijema.')
            result[table].extend(rows)
    if 'intake_field_applications' in installed:
        applications=bounded(supa,'intake_field_applications',inventory,[('predmet_id',mid),('actor_id',uid)])
        parents={str(j['id']):j for j in jobs}
        for row in applications:
            jid=str(row.get('job_id'));job=parents.get(jid)
            if not job or row.get('source_hash')!=job.get('content_sha256'):
                raise HTTPException(403,'Izvor potvrđenih polja nije dostupan u ovom predmetu.')
            for item in row.get('confirmed') or []:
                if not isinstance(item,dict) or entity_jobs.get(str(item.get('id')))!=jid:
                    raise HTTPException(403,'Potvrda polja nema dozvoljeno poreklo.')
            for item in row.get('provenance') or []:
                if not isinstance(item,dict):raise HTTPException(503,'Poreklo potvrde nije čitljivo.')
                if item.get('entity_id') and entity_jobs.get(str(item['entity_id']))!=jid:
                    raise HTTPException(403,'Entitet potvrde nije u dozvoljenom prijemu.')
                if item.get('document_id') and document_jobs.get(str(item['document_id']))!=jid:
                    raise HTTPException(403,'Dokument potvrde nije u dozvoljenom prijemu.')
        result['intake_field_applications']=applications
    for table,records in result.items():
        if len(records)>200 or len({str(r['id']) for r in records})!=len(records):
            raise HTTPException(413,'Povezani prijem prelazi potvrđeni obuhvat.')
        result[table]=sorted(records,key=lambda r:str(r['id']))
    return result


def read_reasoning(supa,uid,mid,inventory,base):
    installed=REASONING_GROUP&set(inventory)
    if not installed:return {}
    if 'reasoning_graph' not in installed:
        raise HTTPException(503,'Roditeljska šema reasoning istorije nije potvrđena.')
    scope=[('predmet_id',mid),('user_id',uid)]
    graphs=bounded(supa,'reasoning_graph',inventory,scope)
    for graph in graphs:
        error=graph.pop('greska',None)
        if error:graph['processing_note']='Sačuvana priprema nije dovršena; sirovi tehnički detalji greške nisu izvezeni.'
    graph_ids={str(r['id']) for r in graphs}
    result={'reasoning_graph':graphs}
    if installed-{'reasoning_graph'} and 'reasoning_nodes' not in installed:
        raise HTTPException(503,'Šema reasoning čvorova nije potvrđena.')
    nodes={}
    if 'reasoning_nodes' in installed:
        refs=bounded(supa,'reasoning_nodes',inventory,scope,columns='id,graph_id,predmet_id,user_id')
        result['reasoning_nodes']=[]
        for ref in refs:
            if str(ref.get('graph_id')) not in graph_ids:
                raise HTTPException(409,'Čvor nema dozvoljenu verziju grafa.')
            part=bounded(supa,'reasoning_nodes',inventory,[*scope,('id',ref['id']),('graph_id',ref['graph_id'])])
            if len(part)!=1:raise HTTPException(409,'Čvor je promenjen tokom pripreme.')
            nodes[str(ref['id'])]=ref
            result['reasoning_nodes'].extend(part)
    if 'reasoning_edges' in installed:
        refs=bounded(supa,'reasoning_edges',inventory,scope,columns='id,graph_id,predmet_id,user_id,from_node_id,to_node_id')
        result['reasoning_edges']=[]
        for ref in refs:
            gid=str(ref.get('graph_id'));left=nodes.get(str(ref.get('from_node_id')));right=nodes.get(str(ref.get('to_node_id')))
            if gid not in graph_ids or not left or not right or str(left['graph_id'])!=gid or str(right['graph_id'])!=gid:
                raise HTTPException(409,'Oba čvora veze moraju pripadati istoj dozvoljenoj verziji grafa.')
            part=bounded(supa,'reasoning_edges',inventory,[*scope,*[(key,ref[key]) for key in ('id','graph_id','from_node_id','to_node_id')]])
            if len(part)!=1:raise HTTPException(409,'Reasoning veza je promenjena tokom pripreme.')
            result['reasoning_edges'].extend(part)
    evidence_ids={str(r['id']) for r in base.get('predmet_dokazi',[])}
    document_ids={str(r['id']) for r in base.get('predmet_dokumenti',[])}
    for table in ('reasoning_evidence','reasoning_sources','reasoning_confidence'):
        if table not in installed:continue
        meta='id,node_id,predmet_id,user_id'+(',dokaz_id,dokument_id' if table=='reasoning_evidence' else '')
        refs=bounded(supa,table,inventory,scope,columns=meta)
        result[table]=[]
        for ref in refs:
            if str(ref.get('node_id')) not in nodes:
                raise HTTPException(409,'Reasoning zapis nema dozvoljen čvor.')
            filters=[*scope,('id',ref['id']),('node_id',ref['node_id'])]
            if table=='reasoning_evidence':
                did=ref.get('dokument_id');eid=ref.get('dokaz_id')
                if not (did or eid) or (did and str(did) not in document_ids) or (eid and str(eid) not in evidence_ids):
                    raise HTTPException(403,'Potpora čvora nije u dozvoljenom predmetnom spisu.')
                if did:filters.append(('dokument_id',did))
                if eid:filters.append(('dokaz_id',eid))
            part=bounded(supa,table,inventory,filters)
            if len(part)!=1:raise HTTPException(409,'Reasoning izvor je promenjen tokom pripreme.')
            result[table].extend(part)
    return result
