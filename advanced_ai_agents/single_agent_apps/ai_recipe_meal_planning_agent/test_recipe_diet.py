import json
import unittest
from unittest.mock import patch

import requests

import ai_recipe_meal_planning_agent as app


class RecipeDietTests(unittest.TestCase):
    def response(self, payload):
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(payload).encode()
        return response

    def recipe(self, recipe_id, title):
        return {'id': recipe_id, 'title': title, 'usedIngredients': [{'name': 'tomato'}],
                'missedIngredients': [{'name': 'pasta'}]}

    def test_diet_search_uses_the_filtering_endpoint_and_reads_results(self):
        def get(url, params, timeout):
            if url.endswith('/complexSearch'):
                self.assertEqual(params['diet'], 'vegan')
                self.assertEqual(params['includeIngredients'], 'tomato')
                self.assertTrue(params['fillIngredients'])
                return self.response({'results': [self.recipe(1, 'Vegan pasta')]})
            if url.endswith('/findByIngredients'):
                # This endpoint does not filter by diet.
                return self.response([self.recipe(2, 'Cheese pasta')])
            return self.response({'instructions': 'Cook and serve', 'servings': 2})

        with patch.object(app, 'SPOONACULAR_API_KEY', 'test'), patch.object(app.requests, 'get', side_effect=get):
            result = app.search_recipes.entrypoint('tomato', 'vegan')
        self.assertEqual([recipe['title'] for recipe in result['recipes']], ['Vegan pasta'])
        self.assertEqual(result['recipes'][0]['used_ingredients'], ['tomato'])
        self.assertEqual(result['recipes'][0]['missing_ingredients'], ['pasta'])

    def test_empty_filtered_results_do_not_fetch_recipe_details(self):
        with patch.object(app, 'SPOONACULAR_API_KEY', 'test'), \
             patch.object(app.requests, 'get', return_value=self.response({'results': []})) as get:
            result = app.search_recipes.entrypoint('tomato', 'vegan')
        self.assertEqual(result, {'recipes': [], 'total_found': 0})
        get.assert_called_once()

    def test_unfiltered_search_keeps_the_ingredient_ranking_endpoint(self):
        recipe = self.recipe(1, 'Pasta')
        with patch.object(app, 'SPOONACULAR_API_KEY', 'test'), \
             patch.object(app.requests, 'get', side_effect=[self.response([recipe]), self.response({'servings': 2})]) as get:
            result = app.search_recipes.entrypoint('tomato')
        self.assertTrue(get.call_args_list[0].args[0].endswith('/findByIngredients'))
        self.assertEqual(get.call_args_list[0].kwargs['params']['ranking'], 2)
        self.assertEqual(result['total_found'], 1)


if __name__ == '__main__':
    unittest.main()
