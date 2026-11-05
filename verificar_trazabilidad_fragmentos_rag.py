"""Conservar las fuentes de todos los fragmentos RAG usados de una página."""
from verificar_modo_conteo_simple import *
from verificar_evidencia_sintesis import service as synthesis_service, generation as _generation


def generation(ids, sufficient=True, answer='HIGH: 8 horas.'):
    # La cifra se declara con su procedencia: el texto del primer fragmento citado.
    return _generation(ids, sufficient, answer, claims=[{
        'text': '8', 'source': 'evidence_value',
        'reference': {'evidence_id': ids[0], 'field': 'text'}}] if ids else [])
from verificar_aclaraciones import S
from backend.app.models.synthesis_models import SynthesisSource

PAGE='https://example.invalid/confluence/sla'
def chunk(cid,section,**extra):
    return dict(chunk_id=cid,section=section,page_title='Cobalto - Gestión de SLA',
                web_url=PAGE,text='Evidencia documental: HIGH 8 horas.',content_type='page_text',
                retrieval_method='semantic',**extra)
def facts():
    return {'doc':{'tool':'rag_search','status':'success','domain':'cobalto','result':[
        chunk('confluence_524330_0001','Cálculo'),
        chunk('confluence_524330_0000','SLA objetivo'),
        chunk('unused','Otro contenido'),
    ]}}
class RAGFragmentTraceTests(unittest.TestCase):
    def test_real_synthesis_path_preserves_both_used_chunks(self):
        obj=synthesis_service(generation(['doc_rag_1','doc_rag_2'],answer='HIGH: 8 horas.'))
        result=obj.synthesize('SLA y cálculo',facts())
        self.assertEqual([s.metadata['chunk_id'] for s in result.sources],
                         ['confluence_524330_0001','confluence_524330_0000'])
        self.assertEqual([s.metadata['section'] for s in result.sources],['Cálculo','SLA objetivo'])
        self.assertTrue(all(s.reference==PAGE for s in result.sources))
        self.assertNotIn('unused',str(result.sources))
        obj.client.responses.parse.assert_called_once()
    def test_only_selected_chunk_is_exposed(self):
        obj=synthesis_service(generation(['doc_rag_2']))
        result=obj.synthesize('SLA',facts())
        self.assertEqual(len(result.sources),1)
        self.assertEqual(result.sources[0].metadata['chunk_id'],'confluence_524330_0000')
    def test_duplicate_evidence_ids_do_not_duplicate_chunk(self):
        obj=synthesis_service(generation(['doc_rag_1','doc_rag_1','doc_rag_2']))
        result=obj.synthesize('SLA',facts())
        self.assertEqual(len(result.sources),2)
    def test_same_chunk_retrieved_in_two_steps_is_one_source(self):
        data=facts();data['other']={'tool':'rag_search','status':'success','domain':'cobalto',
                                  'result':[chunk('confluence_524330_0001','Cálculo')]}
        result=synthesis_service(generation(['doc_rag_1','other_rag_1'])).synthesize('SLA',data)
        self.assertEqual(len(result.sources),1)
    def test_attachments_preserve_fragment_specific_locations(self):
        a=chunk('a','Tabla');a['content_type']='attachment_text'
        a['content_metadata']={'attachment_filename':'sla.pdf','attachment_id':'att','page_number':1}
        b=copy.deepcopy(a);b['chunk_id']='b';b['content_metadata']['page_number']=2
        data={'doc':{'tool':'rag_search','status':'success','domain':'cobalto','result':[a,b]}}
        result=synthesis_service(generation(['doc_rag_1','doc_rag_2'])).synthesize('SLA',data)
        self.assertEqual([s.metadata['page_number'] for s in result.sources],[1,2])
    def test_no_chunk_id_keeps_different_sections_and_removes_exact_duplicates(self):
        obj=S['SynthesisService'].__new__(S['SynthesisService'])
        items=[chunk(None,'Umbral'),chunk(None,'Cálculo'),chunk(None,'Umbral')]
        sources=obj._remove_duplicate_sources(obj._extract_rag_sources(items))
        self.assertEqual([s.metadata['section'] for s in sources],['Umbral','Cálculo'])
    def test_other_providers_keep_existing_deduplication(self):
        obj=S['SynthesisService'].__new__(S['SynthesisService'])
        sources=[SynthesisSource(source=provider,title=provider,reference=provider,metadata=metadata)
                 for provider in ['postgresql','monday'] for metadata in [{},{'different':1}]]
        self.assertEqual(len(obj._remove_duplicate_sources(sources)),2)
    def test_source_deduplication_does_not_modify_inputs(self):
        obj=S['SynthesisService'].__new__(S['SynthesisService'])
        sources=obj._extract_rag_sources([chunk('a','Umbral'),chunk('b','Cálculo')])
        before=[s.model_dump() for s in sources]
        obj._remove_duplicate_sources(sources)
        self.assertEqual([s.model_dump() for s in sources],before)
    def test_public_response_accepts_multiple_chunks_from_one_page(self):
        result=synthesis_service(generation(['doc_rag_1','doc_rag_2'])).synthesize('SLA',facts())
        public=QueryResponse(question='SLA',status='success',answer=result.answer,
            sources=result.sources,evidence_sufficient=result.evidence_sufficient,conversation_id='conv')
        data=public.model_dump(mode='json')
        self.assertEqual(len(data['sources']),2)
        self.assertEqual({s['reference'] for s in data['sources']},{PAGE})

if __name__=='__main__':unittest.main(verbosity=2)
