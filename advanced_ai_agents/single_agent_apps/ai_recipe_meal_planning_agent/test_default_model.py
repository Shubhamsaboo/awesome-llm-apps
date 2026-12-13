"""Offline check of the model requests the agent sends (no API key, no network)."""

import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx
from agno.models.openai import OpenAIResponses

import ai_recipe_meal_planning_agent as app

TOOL_NAMES = {'search_recipes', 'analyze_nutrition', 'estimate_costs', 'create_meal_plan'}
USAGE = {'input_tokens': 1, 'output_tokens': 1, 'total_tokens': 2,
         'input_tokens_details': {'cached_tokens': 0}, 'output_tokens_details': {'reasoning_tokens': 0}}


def _response(response_id, model, output):
    return {'id': response_id, 'object': 'response', 'created_at': 0, 'status': 'completed', 'model': model,
            'output': output, 'parallel_tool_calls': True, 'tool_choice': 'auto', 'tools': [], 'usage': USAGE}


def _message(text):
    return {'type': 'message', 'id': 'msg_test', 'status': 'completed', 'role': 'assistant',
            'content': [{'type': 'output_text', 'text': text, 'annotations': []}]}


def _tool_call():
    return {'type': 'function_call', 'id': 'fc_test', 'call_id': 'call_test', 'status': 'completed',
            'name': 'search_recipes', 'arguments': json.dumps({'ingredients': 'tomato'})}


class DefaultModelTests(unittest.TestCase):
    def test_agent_uses_the_responses_api_with_the_gpt_5_mini_replacement(self):
        agent = asyncio.run(app.create_agent())
        self.assertIsInstance(agent.model, OpenAIResponses)
        self.assertEqual(agent.model.id, 'gpt-6.1-terra')

    def test_tool_call_round_trip_goes_through_the_responses_endpoint(self):
        sent = []

        def handler(request):
            body = json.loads(request.content)
            sent.append((request.url.path, body))
            if len(sent) == 1:
                return httpx.Response(200, json=_response('resp_1', body['model'], [_tool_call()]))
            return httpx.Response(200, json=_response('resp_2', body['model'], [_message('Here is a plan.')]))

        async def run():
            # The Streamlit app calls agent.arun, so drive the async client.
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                agent = await app.create_agent()
                agent.debug_mode = False
                agent.model.http_client = client
                return await agent.arun('Find a recipe with tomato')

        # No Spoonacular key: search_recipes returns its error dict without a network call.
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'sk-test'}), \
                patch.object(app, 'SPOONACULAR_API_KEY', None), \
                patch.object(app.requests, 'get', side_effect=AssertionError('network call')):
            output = asyncio.run(run())

        self.assertEqual(output.content, 'Here is a plan.')
        self.assertEqual(len(sent), 2)
        for path, body in sent:
            self.assertEqual(path, '/v1/responses')
            self.assertEqual(body['model'], 'gpt-6.1-terra')
            names = {tool.get('name') for tool in body['tools']}
            self.assertTrue(TOOL_NAMES <= names, names)
            self.assertTrue(names - TOOL_NAMES, 'DuckDuckGo search tools are missing')
        outputs = [item for item in sent[1][1]['input']
                   if isinstance(item, dict) and item.get('type') == 'function_call_output']
        self.assertEqual([item['call_id'] for item in outputs], ['call_test'])


if __name__ == '__main__':
    unittest.main()
