"""Local review proposal for the remaining #10 case modules.

This is a specification, NOT an installed export reader. No list below is
automatically appended to matter_archive.TABLES. Qualification requires each
canonical authority, joins and nonempty independently expected readback.
Keeping candidate field lists separate from installed readers prevents an
unreviewed schema column or a documentation update from authorizing disclosure.
"""

# Fixed public/business columns proposed from the versioned source contracts.
# No select('*'), runtime information_schema field discovery, or writer.
COLUMNS = {
 'recurring_templates':'id,user_id,klijent_id,predmet_id,naziv,ucestalost,iznos_rsd,opis,pdv_procenat,aktivan,sledeci_datum,created_at,updated_at',
 'notifications':'id,user_id,tip,naslov,poruka,predmet_id,prioritet,procitano,created_at',
 'email_notif_log':'id,user_id,predmet_id,datum_roka,poslato_at',
 'predmet_health_log':'id,predmet_id,health_score,rizik_label,logged_at',
 'decision_log':'id,user_id,predmet_id,akcija,kontekst,alternative,urgentnost,created_at',
 'proactive_alerts':'id,user_id,predmet_id,tip,naslov,opis,urgentnost,procitana,created_at',
 'outcome_log':'id,predmet_id,user_id,ishod,presudni_faktori,tip_spora,trajanje_meseci,vrednost_spora_rsd,komentar,created_at,updated_at,kontekst_poraza,uzroci',
 'recommendation_log':'id,user_id,predmet_id,tip_preporuke,tekst_preporuke,kontekst,prihvacena,ishod_pozitivan,confidence_score,created_at,bila_tacna,confidence_band,izvori_tezina,oblast_prava,valid_until,zastarela,zastarela_razlog',
 'lessons_learned':'id,user_id,predmet_id,tip_spora,lecija,kategorija,vaznost,primenjljivo_na,zastarela,zastarela_razlog,zastarela_at,created_at,broj_predmeta,grupa_id,oblast_prava,period_do,period_od,potvrdio,potvrdjeno_at,pouzdanost,status_lekcije',
 'counterfactual_log':'id,user_id,predmet_id,hipoteza,tip_hipoteze,odgovor,komentar,ai_procena,created_at,disclaimer,tip_odgovora',
 'style_analize':'id,user_id,predmet_id,dokument_naziv,skor,rezultat,profile_id,created_at',
 'ai_corrections':'id,user_id,kancelarija_id,predmet_id,context_type,original_output,edited_output,edit_distance,tip_dokumenta,created_at,partner_uid,tip_korekcije',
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
 'saradnja_audit':'id,predmet_id,user_id,akcija,created_at',
 'intake_documents':'id,intake_job_id,document_type,classification_confidence,classification_method,ocr_confidence,ocr_used,suggested_filename,created_at,source_review',
 'extracted_entities':'id,document_id,entity_type,value,confidence,extraction_method,reviewed,corrected_value,created_at',
 'intake_review_queue':'id,intake_job_id,document_id,reason,low_confidence_fields,resolved_at,resolved_by,created_at',
 'intake_processing_outcomes':'id,intake_job_id,segment_id,document_type,ocr_confidence,entity_confidence,user_corrected,fields_corrected,correction_reason,error_source,processing_time_ms,created_at',
 'reasoning_graph':'id,predmet_id,user_id,verzija,genome_verzija,trigger_event,status,created_at',
 'reasoning_nodes':'id,graph_id,predmet_id,user_id,node_type,label,detalji,created_from_event_id,created_at',
 'reasoning_edges':'id,graph_id,predmet_id,user_id,edge_type,from_node_id,to_node_id,created_at',
 'reasoning_evidence':'id,node_id,predmet_id,user_id,dokaz_id,dokument_id,napomena,created_at',
 'reasoning_sources':'id,node_id,predmet_id,user_id,zakon,clan,retrieval_score,created_at',
 'reasoning_confidence':'id,node_id,predmet_id,user_id,evidence_coverage,retrieval_agreement,precedent_support,model_certainty,confidence_total,created_at',
 'agent_recommendations':'id,user_id,predmet_id,agent_type,naslov,opis,status,created_at,resolved_at',
 'praceni_predmeti':'id,user_id,predmet_id,naziv,broj_predmeta,sud_naziv,sud_kod,poslednji_status,poslednji_status_datum,poslednja_provera,aktivan,created_at,current_status,last_successful_check_at',
 'intake_job_segments':'id,intake_job_id,segment_index,start_page,end_page,segmentation_reason,segmentation_confidence,segmentation_method,boundary_signals,status,document_id,assimilation_status,created_at,updated_at',
 'case_intelligence_summaries':'id,predmet_id,event_id,reason,correlation_id,dokumenata_dodato,novi_dokazi,novi_dogadjaji,kontradikcije_pronadjene,rizici_koji_zahtevaju_paznju,novi_rokovi,dokumenti_niska_sigurnost,genome_verzija_pre,genome_verzija_posle,detalji,created_at',
 'predmet_issues':'id,predmet_id,user_id,label,status,merged_into,close_reason,closed_at,created_at,updated_at,initial_claim_fingerprint',
 'autonomy_work_items':'id,predmet_id,work_type,status,title,summary,reason,trigger_type,quality_state,source_version,case_action_id,queued_at,ready_at,resolved_at,updated_at,trigger_ref,content_json,source_refs,review_note,safe_error_code',
 'email_podsetnik_dogadjaj':'id,user_id,predmet_id,tip,dogadjaj_id,datum_dogadjaja,svrha,stanje,prijavljeno_at,rezervisano_at,azurirano_at',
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
