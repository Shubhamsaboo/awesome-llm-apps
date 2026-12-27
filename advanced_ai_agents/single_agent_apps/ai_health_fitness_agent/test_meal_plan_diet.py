import unittest
from unittest.mock import patch

import meals as app


class MealPlanDietTests(unittest.TestCase):
    def plan(self, preference="balanced", **kwargs):
        with patch.object(app.random, "choice", side_effect=lambda meals: meals[0]):
            return app.create_meal_plan.entrypoint(preference, **kwargs)

    def test_vegetarian_plan_excludes_meat_and_fish_from_every_day_and_shopping_list(self):
        eligible_names = set()

        def choose_first(meals):
            eligible_names.update(meal["name"] for meal in meals)
            return meals[0]

        with patch.object(app.random, "choice", side_effect=choose_first):
            plan = app.create_meal_plan.entrypoint("vegetarian")
        excluded = {
            "Chicken Caesar Wrap", "Chicken Stir Fry with Brown Rice",
            "Grilled Salmon with Vegetables",
        }
        self.assertFalse(excluded.intersection(eligible_names))
        self.assertEqual(len(plan["meal_plan"]), 7)
        for meals in plan["meal_plan"].values():
            self.assertEqual(set(meals), {"breakfast", "lunch", "dinner"})
            self.assertFalse(excluded.intersection(meal["name"] for meal in meals.values()))
        self.assertNotIn("Chicken breast", plan["shopping_list"])
        self.assertNotIn("Salmon fillets", plan["shopping_list"])

    def test_vegetarian_totals_use_the_selected_meals_and_household_size(self):
        plan = self.plan("vegetarian", people=3, days=2, budget="low")
        self.assertEqual(plan["avg_daily_calories"], 1190)
        self.assertEqual(plan["avg_daily_protein"], 43)
        self.assertEqual(plan["total_weekly_cost"], 51.24)
        self.assertEqual(plan["cost_per_person_per_day"], 8.54)
        self.assertEqual(plan["serves"], 3)
        self.assertEqual(plan["days"], 2)

    def test_preference_accepts_case_and_surrounding_whitespace(self):
        plan = self.plan("  VeGeTaRiAn  ", days=1)
        self.assertEqual(plan["dietary_preference"], "vegetarian")
        self.assertEqual(plan["meal_plan"]["Monday"]["dinner"]["name"],
                         "Vegetable Curry with Quinoa")

    def test_unsupported_restrictions_do_not_produce_a_mislabeled_plan(self):
        for preference in ("vegan", "keto", "low-sodium", "gluten-free", ""):
            with self.subTest(preference=preference), \
                    patch.object(app.random, "choice", side_effect=lambda meals: meals[0]) as choice:
                result = app.create_meal_plan.entrypoint(preference)
                self.assertIn("error", result)
                self.assertNotIn("meal_plan", result)
                self.assertEqual(result["supported_preferences"], ["balanced", "vegetarian"])
                choice.assert_not_called()

    def test_balanced_plan_keeps_the_existing_choices_and_totals(self):
        plan = self.plan(days=1)
        self.assertEqual(plan["meal_plan"]["Monday"]["dinner"]["name"],
                         "Grilled Salmon with Vegetables")
        self.assertEqual(plan["avg_daily_calories"], 1260)
        self.assertEqual(plan["avg_daily_protein"], 63)
        self.assertEqual(plan["total_weekly_cost"], 31.8)
        self.assertEqual(plan["cost_per_person_per_day"], 15.9)


if __name__ == "__main__":
    unittest.main()


def test_shopping_list_uses_ingredients_even_when_absent_from_meal_names():
    with patch.object(app.random, "choice", side_effect=lambda meals: meals[-1]):
        plan = app.create_meal_plan.entrypoint("vegetarian", days=2)
    ingredients = {
        item for day in plan["meal_plan"].values()
        for meal in day.values() for item in meal["ingredients"]
    }
    assert {"Lentils", "Coconut milk", "Granola"} <= ingredients
    assert plan["shopping_list"] == sorted(ingredients)


def test_meal_mode_builds_a_menu_without_any_api_keys(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    ui = AppTest.from_file(str(Path(__file__).with_name("health_agent.py")), default_timeout=30).run()
    ui.radio[0].set_value("Recipes and meal planning").run()
    ui.selectbox[0].set_value("Vegetarian")
    ui.button[0].click().run()
    assert not ui.exception
    assert len(ui.table[0].value) == 7
    assert ui.session_state["weekly_menu"][1]["dietary_preference"] == "vegetarian"
    assert not ui.text_input
