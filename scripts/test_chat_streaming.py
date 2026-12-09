"""Offline stream parser, final validation and cancellation checks."""
import io
import json
import unittest
from unittest.mock import MagicMock, patch
from backend.app.services import chat_streaming as stream
from backend.app.services.embedding_client import EmbeddingError


class FakeResponse(io.BytesIO):
    def geturl(self):
        return stream.BASE_URL + '/api/chat'


def frames(*contents, done=True):
    result = [{'model':stream.GENERATION_MODEL,'done':False,'message':{'content':c, 'thinking':'NOT AN ANSWER'}} for c in contents]
    if done:
        result.append({'model':stream.GENERATION_MODEL,'done':True,'done_reason':'stop','message':{'content':''}})
    return result


class StreamingTests(unittest.TestCase):
    def client(self, records):
        client=MagicMock()
        response=FakeResponse(b''.join(json.dumps(r).encode()+b'\n' for r in records))
        client.opener.open.return_value=response
        return client,response

    def test_preview_partial(self):
        self.assertEqual(stream.answer_preview('{"status":"answered","answer":"Hello'), 'Hello')
        self.assertEqual(stream.answer_preview('{"answer":"a\\nB\\"C'), 'a\nB"C')
        self.assertEqual(stream.answer_preview('{"answer":"hello\\u00'), 'hello')
        self.assertEqual(stream.answer_preview('{"answer":"hello\\'), 'hello')
        self.assertEqual(stream.answer_preview('{"answer":"\\uD83D'), '')
        self.assertEqual(stream.answer_preview('{"answer":"\\uD83D\\uDE00"'), '😀')

    def test_preview_only_answer(self):
        self.assertEqual(stream.answer_preview('{"sources":["S1"],"nested":{"answer":"secret"},"answer":"actual"}'), 'actual')
        self.assertEqual(stream.answer_preview('{"sources":["answer"]'), '')
        self.assertEqual(stream.answer_preview('not json'), '')

    def test_model_completion_and_citations(self):
        client,response=self.client(frames('{"status":"answered","answer":"2031', '","sources":["S1"]}'))
        it=stream.model_stream(client,[])
        self.assertEqual(stream.answer_preview(next(it)),'2031')
        next(it)
        with self.assertRaises(StopIteration) as completed:
            next(it)
        sources=[{'source_id':'S1','page_number':1}]
        self.assertEqual(stream.parse_answer(completed.exception.value,sources)['sources'],sources)
        self.assertTrue(response.closed)
        body=json.loads(client.opener.open.call_args.args[0].data)
        self.assertTrue(body['stream']); self.assertFalse(body['think'])

    def test_incomplete_stream(self):
        client,response=self.client(frames('{"answer":"partial', done=False))
        it=stream.model_stream(client,[]); next(it)
        with self.assertRaises(EmbeddingError): next(it)
        self.assertTrue(response.closed)

    def test_wrong_model_and_truncation(self):
        for data in ([{'model':'wrong','done':False,'message':{'content':'x'}}],
            [{'model':stream.GENERATION_MODEL,'done':True,'done_reason':'length','message':{'content':'x'}}]):
            client,response=self.client(data)
            with self.assertRaises(EmbeddingError): next(stream.model_stream(client,[]))
            self.assertTrue(response.closed)

    def test_close_releases_upstream(self):
        client,response=self.client(frames('{"answer":"partial'))
        it=stream.model_stream(client,[]); next(it); it.close()
        self.assertTrue(response.closed)

    def test_slot_released_on_disconnect(self):
        with patch.object(stream,'_SLOT') as slot:
            slot.acquire.return_value=True
            it=stream.stream_events(None,None,None,None,None,'question',0,6,((),None))
            self.assertEqual(next(it)[0],'phase')
            it.close()
            slot.release.assert_called_once_with()

    def test_invalid_final_not_committed(self):
        snapshot=('digest','model','en',())
        with patch.object(stream,'_snapshot',return_value=snapshot), patch.object(stream,'EmbeddingClient') as client, patch.object(stream,'rank_chunks'), patch.object(stream,'evidence',return_value=[{'source_id':'S1'}]), patch.object(stream,'prompt'), patch.object(stream,'model_stream') as upstream, patch.object(stream,'commit_chat') as commit:
            client.return_value.model_digest.return_value='model'
            client.return_value.embed.return_value=[[1]]
            def invalid():
                yield '{"answer":"provisional'
                return {'model':stream.GENERATION_MODEL,'done':True,'message':{'content':'invalid json'}}
            upstream.side_effect=lambda *_:invalid()
            events=list(stream.stream_events(None,None,None,None,None,'question',0,6,((),snapshot)))
            self.assertEqual(events[-1][0],'error')
            self.assertEqual(events[-1][1]['status_code'],503)
            commit.assert_not_called()

if __name__=='__main__': unittest.main(verbosity=2)
