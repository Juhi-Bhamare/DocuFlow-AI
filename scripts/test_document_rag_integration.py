"""Real PDF -> processing -> BGE-M3 index -> local Qwen3 answer."""
import unittest
from tempfile import TemporaryDirectory
from ipaddress import IPv6Address
from uuid import UUID, uuid4
from unittest.mock import patch
from sqlalchemy import delete
from backend.app.db.model_registry import Document
from backend.app.services.file_storage import FileStorageService
from backend.app.services.embedding_client import EmbeddingClient, EmbeddingError
from scripts import test_login_integration as login, test_registration_integration as registration
from scripts.test_contact_change_integration import ContactIntegrationTests


def make_pdf(pages):
    # Small valid digital-text PDF, no new dependencies.
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>', b'',
             b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    kids=[]
    for lines in pages:
        page_number=len(objects)+1
        content_number=page_number+1
        kids.append(f'{page_number} 0 R')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_number} 0 R >>'.encode('ascii'))
        escaped=[line.replace('\\','\\\\').replace('(','\\(').replace(')','\\)') for line in lines]
        stream=('BT /F1 12 Tf 50 730 Td 16 TL '+ ' T* '.join('('+line+') Tj' for line in escaped)+' ET').encode('ascii')
        objects.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream')
    objects[1]=f'<< /Type /Pages /Kids [{" ".join(kids)}] /Count {len(kids)} >>'.encode()
    pdf=bytearray(b'%PDF-1.4\n')
    offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(pdf)); pdf.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
    xref=len(pdf)
    pdf.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]: pdf.extend(f'{offset:010} 00000 n \n'.encode())
    pdf.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(pdf)


class DocumentRAGIntegrationTests(login.LoginIntegrationTests):
    def test_pdf_to_answer(self):
        codes={}
        def create(fixture):
            with ContactIntegrationTests.capture_email(fixture,codes):
                with patch('builtins.input',side_effect=lambda *_: codes[(fixture.email,'registration')]):
                    fixture.create_verified_account()
        create(self)
        first=self.perform_login(remember_me=True)
        other=login.LoginIntegrationTests('test_complete_login_workflow')
        self.addCleanup(other.doCleanups)
        other.setUp(); create(other)
        second=other.perform_login(remember_me=False)
        tmp=TemporaryDirectory(prefix='docuflow-rag-test-')
        self.addCleanup(tmp.cleanup)
        original=self.application.state.storage
        self.application.state.storage=FileStorageService(tmp.name)
        self.addCleanup(setattr,self.application.state,'storage',original)
        def cleanup_docs():
            with self.database.transaction() as session:
                session.execute(delete(Document).where(Document.user_id==self.user_id))
        self.addCleanup(cleanup_docs)
        base=self.prefix+'/documents'
        def call(method,path,credential,expected,**kwargs):
            headers=dict(self.headers)
            if credential is not None: headers['Authorization']='Bearer '+credential['access_token']
            response=self.client.request(method,base+path,headers=headers,**kwargs)
            self.assert_status(response,expected)
            self.assert_no_store(response)
            return response
        pdf=make_pdf([
            ['ORION COMMUNITY GARDEN PROJECT', 'Project launch date: 17 September 2031.',
             'The Orion community garden opens on 17 September 2031.',
             'Volunteers will prepare planting beds before the official opening.',
             'The garden committee coordinates tools and seed distribution.'],
            ['OCEAN ECOLOGY NOTES', 'The blue whale is a marine mammal.',
             'Ocean currents influence water temperatures and marine habitats.',
             'This page describes marine ecosystems and biodiversity.']])
        docid=UUID(call('POST','/upload',first,201,files={'file':('garden-project.pdf',pdf,'application/pdf')}).json()['document_id'])
        path='/'+str(docid)
        question={'question':'What is the launch date of the Orion community garden project?','limit':3}
        for suffix in ('/search','/ask'):
            call('POST',path+suffix,None,401,json=question)
            call('POST',path+suffix,second,404,json=question)
            call('POST',path+suffix,first,409,json=question)
        call('POST',path+'/search',first,422,json={'question':'  '})
        call('POST',path+'/search',first,422,json={**question,'user_id':str(other.user_id)})
        print('PASS: Authorization, ownership and unindexed-document checks.')
        processed=call('POST',path+'/process',first,200).json()
        self.assertIn(processed['status'],('processed','review_required','unsupported'))
        print('PASS: Real PDF extracted and processed.')
        index=call('POST',path+'/index',first,200).json()
        self.assertEqual(index['indexed_pages'],[1,2])
        print('PASS: Real BGE-M3 embeddings persisted.')
        search=call('POST',path+'/search',first,200,json=question).json()
        self.assertTrue(search['sources'])
        self.assertEqual(search['sources'][0]['page_number'],1)
        self.assertIn('17 September 2031',search['sources'][0]['excerpt'])
        self.assertNotIn('embedding',search['sources'][0])
        print('PASS: Semantic search ranks the relevant page first.')
        with patch.object(EmbeddingClient,'embed',side_effect=EmbeddingError('Synthetic outage')):
            call('POST',path+'/ask',first,503,json=question)
        answer=call('POST',path+'/ask',first,200,json=question).json()
        self.assertEqual(answer['status'],'answered')
        for word in ('17','2031','september'):
            self.assertIn(word,answer['answer'].lower())
        self.assertTrue(answer['sources'])
        self.assertTrue(any(s['page_number']==1 and '17 September 2031' in s['excerpt'] for s in answer['sources']))
        print('PASS: Actual Qwen3 answer contains the expected date and page-one evidence.')
        # Mutating extracted text makes the index stale. No stale context may be returned.
        with self.database.transaction() as session:
            doc=session.get(Document,docid)
            doc.extracted_text+=' Additional test text.'
        call('POST',path+'/search',first,409,json=question)
        call('POST',path+'/ask',first,409,json=question)
        call('DELETE',path,first,200)
        call('POST',path+'/ask',first,404,json=question)
        print('PASS: Stale indexes rejected and deleted documents inaccessible.')

if __name__=='__main__':
    ip=str(IPv6Address(int(IPv6Address('2001:db8::')) | (uuid4().int & ((1<<96)-1))))
    with patch.object(registration,'TEST_CLIENT_IP',ip):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([DocumentRAGIntegrationTests('test_pdf_to_answer')]))
    raise SystemExit(0 if result.wasSuccessful() else 1)
