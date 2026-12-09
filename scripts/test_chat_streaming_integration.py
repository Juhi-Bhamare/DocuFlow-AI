"""Real PDF -> processing -> BGE-M3 index -> local Qwen3 answer."""
import unittest
import json
import socket
import time
from contextlib import contextmanager
from datetime import datetime
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from tempfile import TemporaryDirectory
from ipaddress import IPv6Address
from threading import Event, Thread
from urllib.parse import urlsplit
from uuid import UUID, uuid4
from unittest.mock import patch

import httpx2
import uvicorn
from sqlalchemy import delete, select, func
from backend.app.db.model_registry import DocumentConversation, ConversationTurn
from backend.app.services import document_conversations as chats, chat_streaming
from backend.app.services.auth_browser_security import REFRESH_COOKIE_NAME
from scripts.test_document_rag_integration import make_pdf
from backend.app.db.model_registry import Document
from backend.app.services.file_storage import FileStorageService
from backend.app.services.embedding_client import EmbeddingClient, EmbeddingError
from scripts import test_login_integration as login, test_registration_integration as registration
from scripts.test_contact_change_integration import ContactIntegrationTests


@contextmanager
def loopback_api(app):
    """Serve the initialized test app over an actual HTTP connection."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address, port = listener.getsockname()
        server = uvicorn.Server(uvicorn.Config(
            app, lifespan="off", access_log=False, log_level="critical",
            proxy_headers=False, timeout_graceful_shutdown=10,
        ))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Loopback test API failed to start.")
                time.sleep(0.01)
            yield f"http://{address}:{port}"
        finally:
            server.should_exit = True
            thread.join(15)
            if thread.is_alive():
                raise RuntimeError("Loopback test API failed to stop.")


@contextmanager
def loopback_proxy(upstream_url):
    """Forward the ordinary browser API calls through a separate HTTP hop."""
    upstream = urlsplit(upstream_url)

    class ProxyHandler(BaseHTTPRequestHandler):
        def forward(self):
            length = int(self.headers.get("Content-Length", "0"))
            headers = {
                name: self.headers[name]
                for name in ("Host", "Origin", "Sec-Fetch-Site", "Cookie", "Authorization", "Content-Type")
                if name in self.headers
            }
            connection = HTTPConnection(upstream.hostname, upstream.port, timeout=10)
            try:
                connection.request(self.command, self.path, self.rfile.read(length), headers)
                response = connection.getresponse()
                content = response.read()
                self.send_response(response.status)
                for name, value in response.getheaders():
                    if name.lower() in {"set-cookie", "content-type", "content-disposition", "cache-control"}:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            finally:
                connection.close()

        do_GET = do_POST = forward

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1", 0), ProxyHandler) as proxy:
        thread = Thread(target=proxy.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{proxy.server_port}"
        finally:
            proxy.shutdown()
            thread.join(5)


class StreamingIntegrationTests(login.LoginIntegrationTests):
    def verify_browser_transport(self, path, conversation, pdf, payload):
        disconnected = Event()
        closed = Event()
        advanced = Event()

        async def observe_disconnect(scope, receive, send):
            async def observed_receive():
                message = await receive()
                if message["type"] == "http.disconnect":
                    disconnected.set()
                return message

            await self.application(scope, observed_receive, send)

        def paused_generation(*args):
            try:
                yield '{"answer":"Synthetic provisional answer'
                advanced.set()
                # The observed disconnect releases the upstream read deterministically.
                disconnected.wait(8)
                return {
                    "done": True,
                    "model": chat_streaming.GENERATION_MODEL,
                    "message": {"content": json.dumps({
                        "status": "answered", "answer": "Synthetic answer", "sources": ["S1"],
                    })},
                }
            finally:
                closed.set()

        with loopback_api(observe_disconnect) as backend, loopback_proxy(backend) as origin, httpx2.Client(
            base_url=origin, trust_env=False, timeout=20,
        ) as client, httpx2.Client(base_url=backend, trust_env=False, timeout=20) as wire:
            self.assertEqual(client.get(self.prefix + "/health/ready").status_code, 200)
            browser = {"Origin": origin, "Sec-Fetch-Site": "same-origin"}
            login_response = client.post(self.login_path, headers=browser, json={
                "email": self.email, "password": self.password, "remember_me": True,
            })
            self.assert_status(login_response, 200)
            self.created_session_ids.add(UUID(login_response.json()["session_id"]))
            cookie_header = login_response.headers["set-cookie"].lower()
            for attribute in ("httponly", "samesite=strict", "path=/api/v1/auth"):
                self.assertIn(attribute, cookie_header)
            self.assertIsNotNone(client.cookies.get(REFRESH_COOKIE_NAME))
            refresh = self.prefix + "/auth/refresh"
            self.assert_status(client.post(refresh, headers={"Origin": "https://untrusted.example"}), 403)
            self.assert_status(client.post(refresh, headers={**browser, "Sec-Fetch-Site": "cross-site"}), 403)
            rotated = client.post(refresh, headers=browser)
            self.assert_status(rotated, 200)
            access = {"Authorization": "Bearer " + rotated.json()["access_token"]}
            download = self.prefix + "/documents" + path + "/download"
            self.assert_status(client.get(download), 401)
            downloaded = client.get(download, headers=access)
            self.assert_status(downloaded, 200)
            self.assertTrue(downloaded.content == pdf, "Authenticated download differs from the uploaded PDF.")
            self.assert_no_store(downloaded)

            endpoint = self.prefix + "/documents" + conversation
            stream_url = endpoint + "/turns/stream"
            self.assert_status(wire.post(stream_url, headers={
                **access, "Origin": "https://untrusted.example",
            }, json=payload), 403)
            stream_headers = {**browser, **access, "Host": urlsplit(origin).netloc}
            disconnected.clear()
            with patch.object(chat_streaming, "model_stream", paused_generation):
                with wire.stream("POST", stream_url, headers=stream_headers, json=payload) as response:
                    self.assert_status(response, 200)
                    self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
                    for line in response.iter_lines():
                        if line == "event: preview":
                            break
                    else:
                        self.fail("No provisional SSE event arrived before stream completion.")
                    self.assertTrue(advanced.wait(5), "The model did not pause after the preview.")

                self.assertTrue(disconnected.wait(5), "The server did not observe the HTTP disconnect.")
                self.assertTrue(closed.wait(5), "The upstream stream was not closed after disconnect.")
            self.assertTrue(chat_streaming._SLOT.acquire(timeout=5), "Cancellation leaked the generation slot.")
            chat_streaming._SLOT.release()
            reloaded = client.get(endpoint, headers=access)
            self.assert_status(reloaded, 200)
            self.assertEqual(reloaded.json()["turn_count"], 0)

    def test_streaming(self):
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
        call('POST',cpath+'/turns/stream',None,401,json={'question':'When?', 'expected_turn_count':0})
        call('POST',cpath+'/turns/stream',second,404,json={'question':'When?', 'expected_turn_count':0})
        call('POST',cpath+'/turns/stream',first,409,json={'question':'When?', 'expected_turn_count':0})
        call('POST',path+'/process',first,200)
        call('POST',path+'/index',first,200)
        payload={'question':'What is the launch date of the Orion community garden project?', 'expected_turn_count':0}
        self.verify_browser_transport(path, cpath, pdf, payload)
        def events(response):
            self.assertTrue(response.headers['content-type'].startswith('text/event-stream'))
            result=[]
            for event in response.text.strip().split('\n\n'):
                name, data = event.split('\n',1)
                result.append((name.removeprefix('event: '), json.loads(data.removeprefix('data: '))))
            return result
        with patch.object(EmbeddingClient,'embed',side_effect=EmbeddingError('Synthetic outage')):
            failed=events(call('POST',cpath+'/turns/stream',first,200,json=payload))
        self.assertEqual(failed[-1][0],'error')
        self.assertEqual(failed[-1][1]['status_code'],503)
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
        with patch.object(chat_streaming,'prompt',wraps=chat_streaming.prompt) as wrapped:
            streamed=events(call('POST',cpath+'/turns/stream',new_session,200,json={'question':'What year is that?', 'expected_turn_count':1}))
            self.assertEqual(wrapped.call_args.kwargs['history'][0]['question'],payload['question'])
        self.assertEqual(streamed[-1][0],'final')
        previews=[event for name,event in streamed if name=='preview']
        self.assertTrue(previews, 'Expected actual incremental Ollama answer output.')
        self.assertTrue(all(event['provisional'] is True for event in previews))
        follow=streamed[-1][1]['turn']
        persisted=call('GET',cpath,new_session,200).json()['turns'][-1]
        self.assertEqual(datetime.fromisoformat(persisted['created_at']),datetime.fromisoformat(follow['created_at']))
        self.assertEqual({k:v for k,v in persisted.items() if k!='created_at'},{k:v for k,v in follow.items() if k!='created_at'})
        call('POST',cpath+'/turns/stream',new_session,409,json={'question':'Stale?', 'expected_turn_count':1})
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
        print('PASS: Actual Qwen3 streaming previews, validated final citations, persistent turn, atomic failure, stale-turn rejection, ownership and cascading deletion.')

if __name__=='__main__':
    ip=str(IPv6Address(int(IPv6Address('2001:db8::')) | (uuid4().int & ((1<<96)-1))))
    from backend.app.services import rate_limit_service
    with patch.object(registration,'TEST_CLIENT_IP',ip), patch.object(rate_limit_service,'RATE_LIMIT_CONTEXT','docuflow-integration-'+uuid4().hex):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([StreamingIntegrationTests('test_streaming')]))
    raise SystemExit(0 if result.wasSuccessful() else 1)
