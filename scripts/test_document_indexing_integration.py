"""Live ownership, atomic persistence, retries and deletion cascade tests."""
import unittest
from tempfile import TemporaryDirectory
from ipaddress import IPv6Address
from uuid import UUID, uuid4
from unittest.mock import patch
from sqlalchemy import select, delete, func
from backend.app.db.model_registry import Document, DocumentChunk
from backend.app.services.file_storage import FileStorageService
from backend.app.services.embedding_client import EmbeddingError, EmbeddingClient
from scripts import test_login_integration as login, test_registration_integration as registration
from scripts.test_contact_change_integration import ContactIntegrationTests


class DocumentIndexIntegrationTests(login.LoginIntegrationTests):
    def test_index_workflow(self):
        codes = {}
        def create(fixture):
            with ContactIntegrationTests.capture_email(fixture,codes):
                with patch("builtins.input", side_effect=lambda *_: codes[(fixture.email,"registration")]):
                    fixture.create_verified_account()
        create(self)
        first=self.perform_login(remember_me=True)
        other=login.LoginIntegrationTests("test_complete_login_workflow")
        self.addCleanup(other.doCleanups)
        other.setUp(); create(other)
        second=other.perform_login(remember_me=False)
        tmp=TemporaryDirectory(prefix="docuflow-index-test-")
        self.addCleanup(tmp.cleanup)
        original=self.application.state.storage
        self.application.state.storage=FileStorageService(tmp.name)
        self.addCleanup(setattr,self.application.state,"storage",original)
        def cleanup_docs():
            with self.database.transaction() as session:
                session.execute(delete(Document).where(Document.user_id==self.user_id))
        self.addCleanup(cleanup_docs)
        base=self.prefix+"/documents"
        def call(method,path,credential,expected,**kwargs):
            headers=dict(self.headers)
            if credential is not None: headers["Authorization"]="Bearer "+credential["access_token"]
            response=self.client.request(method,base+path,headers=headers,**kwargs)
            self.assert_status(response,expected)
            self.assert_no_store(response)
            return response
        # Exercise the actual upload route, then seed the exact existing extractor output format.
        docid=UUID(call("POST","/upload",first,201,files={"file":("index-test.pdf",b"%PDF-1.4\n% synthetic\n%%EOF\n","application/pdf")}).json()["document_id"])
        path="/"+str(docid)+"/index"
        self.assertEqual(call("GET",path,first,200).json()["state"],"text_unavailable")
        call("POST",path,first,409)
        call("GET",path,None,401)
        call("POST",path,None,401)
        call("GET",path,second,404)
        call("POST",path,second,404)
        def seed(text):
            with self.database.transaction() as session:
                doc=session.get(Document,docid)
                doc.extracted_text=text; doc.page_count=2; doc.status="unsupported"; doc.document_type="other"; doc.extraction_method="digital_text"
        original_text="[PAGE 1]\n"+"The invoice total is 500 rupees. "*60+"\n\n[PAGE 2]\nमराठी माहिती आणि हिंदी जानकारी।"
        seed(original_text)
        self.assertEqual(call("GET",path,first,200).json()["state"],"not_indexed")
        result=call("POST",path,first,200).json()
        self.assertEqual(result["state"],"indexed")
        self.assertEqual(result["indexed_pages"],[1,2])
        self.assertGreater(result["chunk_count"],2)
        def snapshot():
            with self.database.session_factory() as session:
                return [(row.chunk_index,row.content,row.source_digest,row.model_digest,row.created_at,len(row.embedding),sum(x*x for x in row.embedding)) for row in session.scalars(select(DocumentChunk).where(DocumentChunk.document_id==docid).order_by(DocumentChunk.chunk_index)).all()]
        saved=snapshot()
        self.assertEqual(len(saved),result["chunk_count"])
        self.assertTrue(all(row[-2]==1024 and abs(row[-1]-1)<1e-5 for row in saved))
        self.assertEqual(call("GET",path,first,200).json(),result)
        with patch.object(EmbeddingClient,"embed",side_effect=AssertionError("Identical index must be reused")):
            self.assertEqual(call("POST",path,first,200).json(),result)
        self.assertEqual(snapshot(),saved)
        # Existing index remains intact on local model failure after extracted text changes.
        seed(original_text+" Additional content.")
        self.assertEqual(call("GET",path,first,200).json()["state"],"stale")
        with patch.object(EmbeddingClient,"embed",side_effect=EmbeddingError("Synthetic failure")):
            call("POST",path,first,503)
        self.assertEqual(snapshot(),saved)
        call("POST",path,first,200)
        self.assertNotEqual(snapshot()[0][2],saved[0][2])
        call("GET",path,second,404)
        call("POST",path,second,404)
        call("DELETE","/"+str(docid),first,200)
        self.assertEqual(snapshot(),[])
        call("GET",path,first,404)
        print("PASS: Actual embeddings persisted, page boundaries verified, ownership enforced, retries atomic, and document deletion cascades to all chunks.")


if __name__ == "__main__":
    ip=str(IPv6Address(int(IPv6Address("2001:db8::")) | (uuid4().int & ((1<<96)-1))))
    with patch.object(registration,"TEST_CLIENT_IP",ip):
        suite=unittest.TestSuite([DocumentIndexIntegrationTests("test_index_workflow")])
        result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
