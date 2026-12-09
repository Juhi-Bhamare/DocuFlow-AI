"""Real PDF -> processing -> BGE-M3 index -> local Qwen3 answer."""
import unittest
from tempfile import TemporaryDirectory
from ipaddress import IPv6Address
from uuid import UUID, uuid4
from unittest.mock import patch
from sqlalchemy import delete, select, func
from backend.app.db.model_registry import DocumentConversation, ConversationTurn
from backend.app.services import document_conversations as chats
from scripts.test_document_rag_integration import make_pdf
from backend.app.db.model_registry import Document
from backend.app.services.file_storage import FileStorageService
from backend.app.services.embedding_client import EmbeddingClient, EmbeddingError
from scripts import test_login_integration as login, test_registration_integration as registration
from scripts.test_contact_change_integration import ContactIntegrationTests


class ConversationIntegrationTests(login.LoginIntegrationTests):
    def test_conversations(self):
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
        chatbase=path+'/conversations'
        call('POST',chatbase,None,401,json={'title':'Private chat'})
        call('POST',chatbase,second,404,json={'title':'Private chat'})
        call('POST',chatbase,first,422,json={'title':'  '})
        chat=call('POST',chatbase,first,201,json={'title':'Garden questions'}).json()
        chatid=UUID(chat['id']); cpath=chatbase+'/'+str(chatid)
        self.assertEqual(chat['turn_count'],0)
        self.assertEqual(len(call('GET',chatbase,first,200).json()),1)
        call('GET',cpath,second,404)
        call('PATCH',cpath,second,404,json={'title':'No'})
        call('DELETE',cpath,second,404)
        call('POST',cpath+'/turns',second,404,json={'question':'When?', 'expected_turn_count':0})
        call('POST',cpath+'/turns',first,409,json={'question':'When?', 'expected_turn_count':0})
        call('POST',path+'/process',first,200)
        call('POST',path+'/index',first,200)
        payload={'question':'What is the launch date of the Orion community garden project?', 'expected_turn_count':0}
        with patch.object(EmbeddingClient,'embed',side_effect=EmbeddingError('Synthetic outage')):
            call('POST',cpath+'/turns',first,503,json=payload)
        self.assertEqual(call('GET',cpath,first,200).json()['turn_count'],0)
        answer=call('POST',cpath+'/turns',first,201,json=payload).json()
        self.assertEqual(answer['status'],'answered')
        self.assertIn('2031',answer['answer'])
        self.assertTrue(any(s['page_number']==1 for s in answer['sources']))
        call('POST',cpath+'/turns',first,409,json=payload)
        new_session=self.perform_login(remember_me=False)
        saved=call('GET',cpath,new_session,200).json()
        self.assertEqual(saved['turn_count'],1)
        self.assertEqual(saved['turns'][0]['sources'],answer['sources'])
        with patch.object(chats,'run_rag',wraps=chats.run_rag) as wrapped:
            follow=call('POST',cpath+'/turns',new_session,201,json={'question':'What year is that?', 'expected_turn_count':1}).json()
            self.assertEqual(wrapped.call_args.kwargs['history'][0]['question'],payload['question'])
        self.assertEqual(follow['status'],'answered')
        self.assertIn('2031',follow['answer'])
        renamed=call('PATCH',cpath,new_session,200,json={'title':'Renamed garden chat'}).json()
        self.assertEqual(renamed['title'],'Renamed garden chat')
        page=call('GET',cpath+'?offset=1&limit=1',new_session,200).json()
        self.assertEqual(page['turns'][0]['turn_number'],2)
        call('DELETE',cpath,new_session,200)
        call('GET',cpath,new_session,404)
        with self.database.transaction() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(ConversationTurn).where(ConversationTurn.conversation_id==chatid)),0)
        extra=call('POST',chatbase,first,201,json={'title':'Delete with source'}).json()
        call('DELETE',path,first,200)
        call('GET',chatbase,first,404)
        with self.database.transaction() as session:
            self.assertIsNone(session.get(DocumentConversation,UUID(extra['id'])))
        print('PASS: Private conversation CRUD, actual Qwen3 follow-up, persistent citations, atomic failure, stale-turn rejection and cascading deletion.')

if __name__=='__main__':
    ip=str(IPv6Address(int(IPv6Address('2001:db8::')) | (uuid4().int & ((1<<96)-1))))
    with patch.object(registration,'TEST_CLIENT_IP',ip):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([ConversationIntegrationTests('test_conversations')]))
    raise SystemExit(0 if result.wasSuccessful() else 1)
