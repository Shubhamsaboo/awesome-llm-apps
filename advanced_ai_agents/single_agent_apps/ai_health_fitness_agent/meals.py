import asyncio
import os
import streamlit as st
import random
from textwrap import dedent
from typing import Dict, List, Optional

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools import tool
import requests
from dotenv import load_dotenv
from agno.tools.duckduckgo import DuckDuckGoTools

load_dotenv()

SPOONACULAR_API_KEY = os.getenv("SPOONACULAR_API_KEY")


@tool
def search_recipes(ingredients: str, diet_type: Optional[str] = None) -> Dict:
    """Search for detailed recipes with cooking instructions."""
    if not SPOONACULAR_API_KEY:
        return {"error": "Spoonacular API key not found"}

    url = "https://api.spoonacular.com/recipes/findByIngredients"
    params = {
        "apiKey": SPOONACULAR_API_KEY,
        "ingredients": ingredients,
        "number": 5,
        "ranking": 2,
        "ignorePantry": True
    }
    if diet_type:
        # findByIngredients does not support a diet filter. Complex search does,
        # and fillIngredients preserves the used/missing ingredient response fields.
        url = "https://api.spoonacular.com/recipes/complexSearch"
        params = {
            "apiKey": SPOONACULAR_API_KEY,
            "includeIngredients": ingredients,
            "diet": diet_type,
            "fillIngredients": True,
            "number": 5,
            "ignorePantry": True,
        }

    try:
        response = requests.get(url, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        recipes = data.get('results', []) if diet_type else data

        detailed_recipes = []
        for recipe in recipes[:3]:
            detail_url = f"https://api.spoonacular.com/recipes/{recipe['id']}/information"
            detail_response = requests.get(detail_url, params={"apiKey": SPOONACULAR_API_KEY}, timeout=10)

            if detail_response.status_code == 200:
                detail_data = detail_response.json()
                detailed_recipes.append({
                    "id": recipe['id'],
                    "title": recipe['title'],
                    "ready_in_minutes": detail_data.get('readyInMinutes', 'N/A'),
                    "servings": detail_data.get('servings', 'N/A'),
                    "health_score": detail_data.get('healthScore', 0),
                    "used_ingredients": [i['name'] for i in recipe['usedIngredients']],
                    "missing_ingredients": [i['name'] for i in recipe['missedIngredients']],
                    "instructions": detail_data.get('instructions', 'Instructions not available')
                })

        return {
            "recipes": detailed_recipes,
            "total_found": len(recipes)
        }
    except Exception:
        return {"error": "Recipe search failed"}

@tool
def analyze_nutrition(recipe_name: str) -> Dict:
    """Get nutrition analysis for a recipe by searching for it."""
    if not SPOONACULAR_API_KEY:
        return {"error": "API key not found"}

    # First search for the recipe
    search_url = "https://api.spoonacular.com/recipes/complexSearch"
    search_params = {
        "apiKey": SPOONACULAR_API_KEY,
        "query": recipe_name,
        "number": 1,
        "addRecipeInformation": True,
        "addRecipeNutrition": True
    }

    try:
        search_response = requests.get(search_url, params=search_params, timeout=15)
        search_response.raise_for_status()
        search_data = search_response.json()

        if not search_data.get('results'):
            return {"error": f"No recipe found for '{recipe_name}'"}

        recipe = search_data['results'][0]

        if 'nutrition' not in recipe:
            return {"error": "No nutrition data available for this recipe"}

        nutrients = {n['name']: n['amount'] for n in recipe['nutrition']['nutrients']}
        calories = round(nutrients.get('Calories', 0))
        protein = round(nutrients.get('Protein', 0), 1)
        carbs = round(nutrients.get('Carbohydrates', 0), 1)
        fat = round(nutrients.get('Fat', 0), 1)
        fiber = round(nutrients.get('Fiber', 0), 1)
        sodium = round(nutrients.get('Sodium', 0), 1)

        # Health insights
        health_insights = []
        if protein > 25:
            health_insights.append("✅ High protein - great for muscle building")
        if fiber > 5:
            health_insights.append("✅ High fiber - supports digestive health")
        if sodium < 600:
            health_insights.append("✅ Low sodium - heart-friendly")
        if calories < 400:
            health_insights.append("✅ Low calorie - good for weight management")

        return {
            "recipe_title": recipe.get('title', 'Recipe'),
            "servings": recipe.get('servings', 1),
            "ready_in_minutes": recipe.get('readyInMinutes', 'N/A'),
            "health_score": recipe.get('healthScore', 0),
            "calories": calories,
            "protein": protein,
            "carbs": carbs,
            "fat": fat,
            "fiber": fiber,
            "sodium": sodium,
            "health_insights": health_insights
        }
    except Exception:
        return {"error": "Nutrition analysis failed"}

@tool
def estimate_costs(ingredients: List[str], servings: int = 4) -> Dict:
    """Detailed cost estimation with budget tips."""
    if servings < 1:
        return {"error": "Servings must be positive."}
    prices = {
        "chicken breast": 6.99, "ground beef": 5.99, "salmon": 12.99,
        "rice": 2.99, "pasta": 1.99, "broccoli": 2.99, "tomatoes": 3.99,
        "cheese": 5.99, "onion": 1.49, "garlic": 2.99, "olive oil": 7.99
    }

    cost_breakdown = []
    total_cost = 0

    for ingredient in ingredients:
        ingredient_lower = ingredient.lower().strip()
        cost = 3.99  # default

        for key, price in prices.items():
            if key in ingredient_lower or any(word in ingredient_lower for word in key.split()):
                cost = price
                break

        adjusted_cost = (cost * servings) / 4
        total_cost += adjusted_cost
        cost_breakdown.append({
            "name": ingredient.title(),
            "cost": round(adjusted_cost, 2)
        })

    # Budget tips
    budget_tips = []
    if total_cost > 30:
        budget_tips.append("💡 Consider buying in bulk for better prices")
    if total_cost > 40:
        budget_tips.append("💡 Look for seasonal alternatives to reduce costs")
    budget_tips.append("💡 Shop at local markets for fresher, cheaper produce")

    return {
        "total_cost": round(total_cost, 2),
        "cost_per_serving": round(total_cost / servings, 2),
        "servings": servings,
        "breakdown": cost_breakdown,
        "budget_tips": budget_tips
    }

@tool
def create_meal_plan(dietary_preference: str = "balanced", people: int = 2, days: int = 7, budget: str = "moderate") -> Dict:
    """Create a balanced or vegetarian weekly meal plan (1-7 days) with nutrition and shopping list."""
    if people < 1:
        return {"error": "Household size must be positive."}
    preference = dietary_preference.strip().casefold()
    supported_preferences = ["balanced", "vegetarian"]
    if preference not in supported_preferences:
        return {
            "error": "Weekly meal plans support balanced or vegetarian preferences only. Use recipe search for other dietary restrictions.",
            "supported_preferences": supported_preferences,
        }

    # The plan covers at most one week (day_names below), so clamp days to 1-7.
    # Otherwise days > 7 divides 7 days of totals by days, and days <= 0 divides by zero.
    days = max(1, min(int(days), 7))

    meals = {
        "breakfast": [
            {"name": "Overnight Oats with Berries", "calories": 320, "protein": 12, "cost": 2.50, "vegetarian": True,
             "ingredients": ["Rolled oats", "Berries", "Milk"]},
            {"name": "Veggie Scramble with Toast", "calories": 280, "protein": 18, "cost": 3.20, "vegetarian": True,
             "ingredients": ["Eggs", "Mixed vegetables", "Bread"]},
            {"name": "Greek Yogurt Parfait", "calories": 250, "protein": 15, "cost": 2.80, "vegetarian": True,
             "ingredients": ["Greek yogurt", "Berries", "Granola"]}
        ],
        "lunch": [
            {"name": "Quinoa Buddha Bowl", "calories": 420, "protein": 16, "cost": 4.50, "vegetarian": True,
             "ingredients": ["Quinoa", "Chickpeas", "Mixed vegetables", "Tahini"]},
            {"name": "Chicken Caesar Wrap", "calories": 380, "protein": 25, "cost": 5.20, "vegetarian": False,
             "ingredients": ["Chicken breast", "Tortillas", "Romaine", "Caesar dressing"]},
            {"name": "Lentil Vegetable Soup", "calories": 340, "protein": 18, "cost": 3.80, "vegetarian": True,
             "ingredients": ["Lentils", "Mixed vegetables", "Onions", "Garlic", "Vegetable stock"]}
        ],
        "dinner": [
            {"name": "Grilled Salmon with Vegetables", "calories": 520, "protein": 35, "cost": 8.90, "vegetarian": False,
             "ingredients": ["Salmon fillets", "Mixed vegetables", "Lemon"]},
            {"name": "Chicken Stir Fry with Brown Rice", "calories": 480, "protein": 32, "cost": 6.50, "vegetarian": False,
             "ingredients": ["Chicken breast", "Brown rice", "Mixed vegetables", "Soy sauce"]},
            {"name": "Vegetable Curry with Quinoa", "calories": 450, "protein": 15, "cost": 5.20, "vegetarian": True,
             "ingredients": ["Mixed vegetables", "Quinoa", "Onions", "Garlic", "Coconut milk", "Curry powder"]}
        ]
    }

    if preference == "vegetarian":
        meals = {
            meal_type: [meal for meal in options if meal["vegetarian"]]
            for meal_type, options in meals.items()
        }

    budget_multipliers = {"low": 0.7, "moderate": 1.0, "high": 1.3}
    multiplier = budget_multipliers.get(budget.lower(), 1.0)

    weekly_plan = {}
    shopping_list = set()
    total_weekly_cost = 0
    total_weekly_calories = 0
    total_weekly_protein = 0

    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    for day in day_names[:days]:
        daily_meals = {}
        daily_calories = 0
        daily_protein = 0
        daily_cost = 0

        for meal_type in ["breakfast", "lunch", "dinner"]:
            selected_meal = random.choice(meals[meal_type])
            daily_meals[meal_type] = {
                "name": selected_meal["name"],
                "calories": selected_meal["calories"],
                "protein": selected_meal["protein"],
                "ingredients": selected_meal["ingredients"],
            }

            meal_cost = selected_meal["cost"] * people * multiplier
            daily_calories += selected_meal["calories"]
            daily_protein += selected_meal["protein"]
            daily_cost += meal_cost

            shopping_list.update(selected_meal["ingredients"])

        weekly_plan[day] = daily_meals
        total_weekly_cost += daily_cost
        total_weekly_calories += daily_calories
        total_weekly_protein += daily_protein

    # Generate insights
    avg_daily_calories = round(total_weekly_calories / days)
    avg_daily_protein = round(total_weekly_protein / days, 1)

    insights = []
    if avg_daily_calories < 1800:
        insights.append("⚠️ Consider adding healthy snacks to meet calorie needs")
    elif avg_daily_calories > 2200:
        insights.append("💡 Calorie-dense meals - great for active lifestyles")

    if avg_daily_protein > 80:
        insights.append("✅ Excellent protein intake for muscle maintenance")
    elif avg_daily_protein < 60:
        insights.append("💡 Consider adding more protein sources")

    return {
        "meal_plan": weekly_plan,
        "total_weekly_cost": round(total_weekly_cost, 2),
        "cost_per_person_per_day": round(total_weekly_cost / (people * days), 2),
        "avg_daily_calories": avg_daily_calories,
        "avg_daily_protein": avg_daily_protein,
        "dietary_preference": preference,
        "serves": people,
        "days": days,
        "shopping_list": sorted(shopping_list),
        "insights": insights
    }

def create_agent():
    agent = Agent(
        name="MealPlanningExpert",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        tools=[search_recipes, analyze_nutrition, estimate_costs, create_meal_plan, DuckDuckGoTools()],
        instructions=dedent("""\
            You are an expert meal planning assistant. Provide detailed, helpful responses:

            🔍 **Recipe Searches**: Include cooking time, health scores, ingredient lists, and instructions
            📊 **Nutrition Analysis**: Provide health insights, nutritional breakdowns, and dietary advice
            💰 **Cost Estimation**: Include budget tips and cost per serving breakdowns
            📅 **Meal Planning**: Create detailed weekly plans with nutritional balance and shopping lists

            **Always**:
            - Use create_meal_plan for weekly plans. Keep its ingredient list and label costs as estimates.
            - Do not substitute a balanced plan when the requested diet is unsupported.
            - Use clear headings and bullet points
            - Include practical cooking tips
            - Consider dietary restrictions and budgets
            - Provide actionable next steps
            - Be encouraging and supportive
        """),
        markdown=True
    )
    return agent


def render_meals():
    st.title("🍽️ Recipes and meal planning")
    st.caption("Try a sample menu from the built-in recipes. Costs and nutrition are estimates.")
    diet = st.selectbox("Menu", ["Balanced", "Vegetarian"])
    people = st.number_input("People", min_value=1, value=2)
    days = st.slider("Days", 1, 7, 7)
    budget = st.selectbox("Budget", ["Low", "Moderate", "High"], index=1)
    settings = (diet, people, days, budget)
    if st.button("Build meal plan"):
        plan = create_meal_plan.entrypoint(*settings)
        st.session_state["weekly_menu"] = (settings, plan)

    saved = st.session_state.get("weekly_menu")
    if saved and saved[0] == settings:
        plan = saved[1]
        st.table([
            {"Day": day, **{slot.title(): meal["name"] for slot, meal in menu.items()}}
            for day, menu in plan["meal_plan"].items()
        ])
        st.caption(
            f"Estimated total ${plan['total_weekly_cost']:.2f} for {people} people. "
            f"Per person per day: {plan['avg_daily_calories']} kcal and {plan['avg_daily_protein']} g protein."
        )
        st.subheader("Shopping list")
        st.write(", ".join(plan["shopping_list"]))

    st.subheader("Recipe chat")
    if not os.getenv("OPENAI_API_KEY"):
        st.info("Set OPENAI_API_KEY to enable recipe chat. The menu planner above works offline.")
        return
    if not SPOONACULAR_API_KEY:
        st.caption("Set SPOONACULAR_API_KEY for filtered ingredient searches and nutrition lookups.")
    messages = st.session_state.setdefault("recipe_messages", [])
    for role, message in messages:
        with st.chat_message(role):
            st.markdown(message)
    if question := st.chat_input("Ask about ingredients, nutrition, meal plans or costs"):
        messages.append(("user", question))
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"), st.spinner("Finding recipes..."):
            try:
                response = asyncio.run(create_agent().arun(question))
            except Exception:
                st.error("Could not load recipes. Check the provider settings and try again.")
                return
            st.markdown(response.content)
            messages.append(("assistant", response.content))
