"""Offline deterministic RAG protocol and ranking tests."""
import unittest
import json
from backend.app.services.rag_core import SourceChunk, rank_chunks, evidence, prompt, parse_answer, insufficient, GENERATION_MODEL
from backend.app.services.embedding_client import EmbeddingError


def vector(index):
    return tuple(float(i==index) for i in range(1024))


class RAGTests(unittest.TestCase):
    def setUp(self):
        self.chunks=[SourceChunk(1,2,'Unrelated topic',vector(1)),SourceChunk(0,1,'The total is 500 rupees.',vector(0))]
        self.sources=evidence(rank_chunks(vector(0),self.chunks))

    def response(self,obj):
        return {'model':GENERATION_MODEL,'done':True,'message':{'content':json.dumps(obj)}}

    def test_ranking(self):
        self.assertEqual(len(self.sources),1)
        self.assertEqual(self.sources[0]['page_number'],1)
        self.assertEqual(self.sources[0]['similarity'],1)
        self.assertEqual(rank_chunks(vector(2),self.chunks),[])

    def test_ties_and_limit(self):
        chunks=[SourceChunk(i,1,str(i),vector(0)) for i in range(8,0,-1)]
        self.assertEqual([c.index for c,_ in rank_chunks(vector(0),chunks,2)],[1,2])
        with self.assertRaises(ValueError): rank_chunks(vector(0),chunks,7)

    def test_bad_vector(self):
        with self.assertRaises(EmbeddingError): rank_chunks([0]*1024,self.chunks)

    def test_prompt_isolation(self):
        messages=prompt('SYNTHETIC_UNTRUSTED_QUESTION_42',self.sources,'mr')
        self.assertIn('Marathi',messages[0]['content'])
        self.assertNotIn('SYNTHETIC_UNTRUSTED_QUESTION_42',messages[0]['content'])
        self.assertEqual(json.loads(messages[1]['content'])['question'],'SYNTHETIC_UNTRUSTED_QUESTION_42')
        self.assertEqual(json.loads(messages[1]['content'])['evidence'][0]['text'],self.sources[0]['excerpt'])

    def test_valid_citations(self):
        result=parse_answer(self.response({'status':'answered','answer':'500 rupees','sources':['S1']}),self.sources)
        self.assertEqual(result['sources'],self.sources)

    def test_invalid_citations(self):
        for ids in ([],['S99'],['S1','S1'],[1]):
            with self.subTest(ids=ids), self.assertRaises(EmbeddingError):
                parse_answer(self.response({'status':'answered','answer':'500 rupees','sources':ids}),self.sources)

    def test_abstention(self):
        result=parse_answer(self.response({'status':'insufficient','answer':'unknown','sources':[]}),self.sources,'hi')
        self.assertEqual(result,insufficient('hi'))

    def test_invalid_response(self):
        for obj in ({'done':False},self.response({'answer':'x'}),self.response({'status':'answered','answer':'','sources':['S1']})):
            with self.assertRaises(EmbeddingError): parse_answer(obj,self.sources)

if __name__=='__main__': unittest.main(verbosity=2)
