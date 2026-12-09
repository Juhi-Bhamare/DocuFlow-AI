import unittest
import json
from backend.app.services.rag_core import retrieval_question, prompt

class ConversationContextTests(unittest.TestCase):
    def test_no_history(self):
        self.assertEqual(retrieval_question('When?'),'When?')
    def test_context_bounded(self):
        history=tuple({'question': str(i)*2000, 'answer':'unverified answer'} for i in range(4))
        text=retrieval_question('When?',history)
        self.assertEqual(text,'2'*600+'\n'+'3'*600+'\nWhen?')
        self.assertNotIn('unverified answer',text)
    def test_context_not_evidence(self):
        history=({'question':'When?', 'answer':'unverified answer'},)
        sources=[{'source_id':'S1','page_number':1,'excerpt':'Actual evidence'}]
        messages=prompt('What year?',sources,'en',history=history)
        obj=json.loads(messages[1]['content'])
        self.assertEqual(obj['previous_conversation'],list(history))
        self.assertEqual(obj['evidence'][0]['text'],'Actual evidence')
        self.assertIn('never use it as evidence',messages[0]['content'])

if __name__=='__main__': unittest.main(verbosity=2)
