import asyncio
import logging
import os
import random
from typing import Dict, List, Optional

import aiohttp
import discord
from discord.ext import commands

logging.basicConfig(level=logging.INFO)

API_BASE_URL = "https://www.themealdb.com/api/json/v1/1"
DUMMY_API_BASE_URL = "https://dummyjson.com"
COMMAND_PREFIX = "!"
INTENTS = discord.Intents.default()
INTENTS.message_content = True  # required for prefix commands to read messages


class RecipeClient:
    """Client for TheMealDB API."""

    def __init__(self) -> None:
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _fetch_json(
        self, endpoint: str, params: Optional[Dict[str, str]] = None, *, absolute: bool = False
    ) -> Dict:
        session = await self._get_session()
        last_exc: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                async with session.get(
                    endpoint if absolute else f"{API_BASE_URL}/{endpoint}",
                    params=params,
                    timeout=15,
                ) as response:
                    response.raise_for_status()
                    return await response.json()
            except aiohttp.ClientResponseError as exc:
                last_exc = exc
                if exc.status >= 500 and attempt < 3:
                    await asyncio.sleep(attempt)
                    continue
                raise
            except aiohttp.ClientError as exc:
                last_exc = exc
                if attempt < 3:
                    await asyncio.sleep(attempt)
                    continue
                raise

        assert last_exc is not None
        raise last_exc

    async def random_recipe_with_ingredient(self, ingredient: str) -> Optional[Dict]:
        ingredient = ingredient.strip()
        if not ingredient:
            return None

        try:
            filtered = await self._fetch_json("filter.php", {"i": ingredient})
            meals = filtered.get("meals") or []
        except aiohttp.ClientResponseError as exc:
            logging.warning(
                "filter endpoint failed (%s): falling back to search for %s",
                exc.status,
                ingredient,
            )
            if exc.status >= 500:
                return await self._fallback_search(ingredient)
            raise

        if not meals:
            return await self._fallback_search(ingredient)

        chosen = random.choice(meals)
        return await self._lookup_meal(chosen["idMeal"])

    async def _lookup_meal(self, meal_id: str) -> Optional[Dict]:
        detailed = await self._fetch_json("lookup.php", {"i": meal_id})
        details = detailed.get("meals") or []
        return details[0] if details else None

    async def _fallback_search(self, keyword: str) -> Optional[Dict]:
        try:
            results = await self._fetch_json("search.php", {"s": keyword})
        except aiohttp.ClientError as exc:
            logging.warning("mealdb search fallback failed: %s", exc)
            return await self._dummyjson_search(keyword)

        meals = results.get("meals") or []
        matches = [meal for meal in meals if self._meal_contains_keyword(meal, keyword)]
        if matches:
            logging.info("Using fallback search result for %s", keyword)
            return random.choice(matches)

        logging.info("No MealDB search results for %s, switching to DummyJSON", keyword)
        return await self._dummyjson_search(keyword)

    async def _dummyjson_search(self, keyword: str) -> Optional[Dict]:
        try:
            results = await self._fetch_json(
                f"{DUMMY_API_BASE_URL}/recipes/search",
                {"q": keyword, "limit": "50"},
                absolute=True,
            )
        except aiohttp.ClientError as exc:
            logging.error("DummyJSON search failed: %s", exc)
            return None

        recipes = results.get("recipes") or []
        if not recipes:
            return None

        chosen = random.choice(recipes)
        logging.info("Using DummyJSON recipe '%s' for %s", chosen.get("name"), keyword)
        return self._normalize_dummy_recipe(chosen)

    @staticmethod
    def _meal_contains_keyword(meal: Dict, keyword: str) -> bool:
        keyword = keyword.lower()
        text_fields = [
            meal.get("strMeal", ""),
            meal.get("strInstructions", ""),
        ]
        for field in text_fields:
            if keyword in field.lower():
                return True

        for idx in range(1, 21):
            ingredient = meal.get(f"strIngredient{idx}", "") or ""
            if keyword in ingredient.lower():
                return True
        return False

    @staticmethod
    def _normalize_dummy_recipe(recipe: Dict) -> Dict:
        instructions = recipe.get("instructions") or ""
        if isinstance(instructions, list):
            instructions = "\n".join(instructions)

        normalized: Dict[str, Optional[str]] = {
            "strMeal": recipe.get("name"),
            "strInstructions": instructions,
            "strMealThumb": recipe.get("image"),
            "strSource": recipe.get("url"),
        }

        for idx, item in enumerate(recipe.get("ingredients") or [], start=1):
            normalized[f"strIngredient{idx}"] = item
            normalized[f"strMeasure{idx}"] = ""

        return normalized


def build_ingredients_list(recipe: Dict) -> List[str]:
    ingredients = []
    for idx in range(1, 21):
        ingredient = recipe.get(f"strIngredient{idx}")
        measure = recipe.get(f"strMeasure{idx}")
        if ingredient and ingredient.strip():
            measure = (measure or "").strip()
            entry = f"{measure} {ingredient}".strip()
            ingredients.append(entry)
    return ingredients


recipe_client = RecipeClient()
bot = commands.Bot(command_prefix=COMMAND_PREFIX, intents=INTENTS, help_command=None)


@bot.event
async def on_ready() -> None:
    logging.info("Logged in as %s (ID: %s)", bot.user, bot.user.id)


@bot.command(name="recipe", help="Get a random recipe containing the provided ingredient keyword")
async def recipe(ctx: commands.Context, *, ingredient: str) -> None:
    async with ctx.typing():
        try:
            recipe_data = await recipe_client.random_recipe_with_ingredient(ingredient)
        except aiohttp.ClientError as exc:
            logging.exception("Failed to fetch recipe: %s", exc)
            await ctx.send("I couldn't reach the recipe service right now. Try again later.")
            return

        if not recipe_data:
            await ctx.send(f"I couldn't find a recipe containing `{ingredient}`.")
            return

        ingredients = build_ingredients_list(recipe_data)
        embed = discord.Embed(
            title=recipe_data.get("strMeal", "Recipe"),
            description=recipe_data.get("strInstructions", "No instructions available."),
            color=discord.Color.green(),
        )
        embed.add_field(name="Ingredients", value="\n".join(ingredients)[:1024], inline=False)
        if recipe_data.get("strMealThumb"):
            embed.set_thumbnail(url=recipe_data["strMealThumb"])
        if recipe_data.get("strSource"):
            embed.add_field(name="Source", value=recipe_data["strSource"], inline=False)
        if recipe_data.get("strYoutube"):
            embed.add_field(name="YouTube", value=recipe_data["strYoutube"], inline=False)

        await ctx.send(embed=embed)


def main() -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN environment variable is required")

    try:
        bot.run(token)
    finally:
        asyncio.run(recipe_client.close())


if __name__ == "__main__":
    main()
