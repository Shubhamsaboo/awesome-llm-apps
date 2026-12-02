from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

import tools


class SearchBudgetTests(unittest.TestCase):
    def test_parallel_tool_calls_share_one_external_search_budget(self):
        responses = []

        def create_agent(**kwargs):
            search = kwargs['tools'][0]

            def invoke(state):
                with ThreadPoolExecutor(max_workers=3) as pool:
                    responses.extend(pool.map(search, ['first', 'second', 'third']))
                return {'messages': [AIMessage(content='A summary of the available source.')]}

            return SimpleNamespace(invoke=invoke)

        found = [{'url': 'https://example.com/source', 'title': 'Source', 'content': 'Evidence'}]
        with patch('deepagents.create_deep_agent', side_effect=create_agent), \
             patch('langchain_openai.ChatOpenAI', return_value=MagicMock()), \
             patch.object(tools, '_do_internet_search', return_value=found) as search:
            result = tools.research.func('topic')

        search.assert_called_once()
        self.assertEqual(sum('error' in response[0] for response in responses), 2)
        self.assertEqual(len(result['sources']), 1)
        self.assertEqual(result['sources'][0]['status'], 'found')
        self.assertEqual(result['summary'], 'A summary of the available source.')

    def test_a_failed_attempt_also_consumes_the_budget(self):
        def create_agent(**kwargs):
            search = kwargs['tools'][0]

            def invoke(state):
                search('first')
                search('retry')
                return {'messages': [AIMessage(content='Search was unavailable.')]}

            return SimpleNamespace(invoke=invoke)

        with patch('deepagents.create_deep_agent', side_effect=create_agent), \
             patch('langchain_openai.ChatOpenAI', return_value=MagicMock()), \
             patch.object(tools, '_do_internet_search', return_value=[{'error': 'unavailable', 'query': 'first'}]) as search:
            result = tools.research.func('topic')

        search.assert_called_once()
        self.assertEqual([source['status'] for source in result['sources']], ['failed'])


if __name__ == '__main__':
    unittest.main()
