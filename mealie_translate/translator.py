"""OpenAI translation service for recipe content."""

import asyncio
import re
from collections.abc import Callable
from typing import Any, TypeVar

from openai import AsyncOpenAI, DefaultAsyncHttpx2Client

from .config import Settings
from .logger import get_logger
from .unit_converter import convert_ingredients

T = TypeVar("T")


class IncompleteReplyError(Exception):
    """The LLM's reply is missing part of the translation, so it must not be saved."""


class RecipeTranslator:
    """Handles translation of recipe content using OpenAI ChatGPT."""

    UNIT_CONVERSION_RULES = """
UNIT CONVERSION RULES:
Convert ALL imperial units to metric equivalents and ROUND to the nearest multiple of 5.
CRITICAL: Volume conversions are INGREDIENT-INDEPENDENT - use the same conversion for all ingredients.

VOLUME CONVERSIONS (INGREDIENT-INDEPENDENT):
- cups to ml: 1 cup = 240 ml (regardless of ingredient - flour, sugar, water, etc.)
- liquid ounces (fl oz) to ml: 1 fl oz = 30 ml
- gallons to ml: 1 gallon = 3785 ml (round to nearest 5 ml)
- tablespoons (tbsp) to ml: 1 tbsp = 15 ml (already multiple of 5)
- teaspoons (tsp) to ml: 1 tsp = 5 ml (already multiple of 5)
- pints to ml: 1 pint = 473 ml (round to 475 ml)
- quarts to ml: 1 quart = 946 ml (round to 945 ml)

MASS CONVERSIONS (INGREDIENT-INDEPENDENT):
- pounds (lbs) to g: 1 lb = 454 g (round to 455 g)
- ounces (oz) to g: 1 oz = 28 g (round to 30 g)
- stone to g: 1 stone = 6350 g (already multiple of 5)

TEMPERATURE CONVERSIONS:
- F or Fahrenheit to C: C = (F - 32) × 5/9 (round to nearest 5°C)

CRITICAL VOLUME CONVERSION EXAMPLES:
- 1 cup flour = 240 ml flour (NOT 480 ml)
- 1 cup sugar = 240 ml sugar (NOT 120 ml)
- 1 cup water = 240 ml water
- 2 cups flour = 480 ml flour
- 1/2 cup oil = 120 ml oil

ROUNDING EXAMPLES:
- 227g becomes 225g, 454g becomes 455g, 163°C becomes 165°C, 175°C stays 175°C
- Always round to make measurements practical for home cooking
"""

    TRANSLATION_RULES_BASE = """
TRANSLATION RULES:
1. Only translate text content, preserve all formatting, HTML tags, and special characters
2. Keep the meaning and tone intact
3. If the text is already in {target_language}, keep the translation unchanged
4. Do not add explanations, comments, or additional text
5. Return ONLY the translated and converted text
"""

    SYSTEM_MESSAGE = """You are a professional recipe translator and unit converter specializing in accurate, context-aware translations and imperial to metric conversions.
You must preserve the exact structure and format of the input while translating text content AND converting imperial units to metric equivalents.
Never add explanations, commentary, or modify the format of the response."""

    CONVERSION_EXAMPLES = """
VOLUME CONVERSION EXAMPLES (1 cup = 240 ml for ALL ingredients):
- "1 cup flour" becomes "240 ml flour"
- "1 cup sugar" becomes "240 ml sugar"
- "2 cups flour" becomes "480 ml flour"
- "1/2 cup oil" becomes "120 ml oil"
- "1 tablespoon oil" becomes "15 ml oil"

MASS CONVERSION EXAMPLES:
- "1 pound butter" becomes "455 g butter"
- "8 ounces cream cheese" becomes "225 g cream cheese"

TEMPERATURE CONVERSION EXAMPLES:
- "350°F" becomes "175°C"
- "325°F" becomes "165°C"
"""

    def __init__(self, settings: Settings):
        """Initialize the translator.

        Args:
            settings: Application settings containing API configuration
        """
        # openai v3 only types HTTPX2 clients; this helper keeps the SDK's timeout and pool defaults.
        self.client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            http_client=DefaultAsyncHttpx2Client(http2=True),
        )
        self.target_language = settings.target_language
        self.max_retries = settings.max_retries
        self.retry_delay = settings.retry_delay
        self.model = settings.openai_model
        self.logger = get_logger(__name__)

    async def translate_recipe(self, recipe: dict[str, Any]) -> dict[str, Any]:
        """Translate a complete recipe to the target language.

        Args:
            recipe: Recipe dictionary with content to translate

        Returns:
            Updated recipe dictionary with translated content

        Raises:
            Exception: If translation fails after all retries
        """
        translated_recipe = recipe.copy()

        # The ingredient list is the reply most likely to be rejected. Asking for it first
        # keeps a recipe that fails on every run from paying for all its steps each time.
        if recipe.get("recipeIngredient"):
            translated_recipe["recipeIngredient"] = await self._translate_ingredients(
                recipe["recipeIngredient"]
            )

        if recipe.get("name"):
            translated_recipe["name"] = await self._translate_text(recipe["name"])

        if recipe.get("description"):
            translated_recipe["description"] = await self._translate_text(
                recipe["description"]
            )

        if recipe.get("recipeInstructions"):
            translated_recipe[
                "recipeInstructions"
            ] = await self._translate_instructions(recipe["recipeInstructions"])

        if recipe.get("notes"):
            translated_recipe["notes"] = await self._translate_notes(recipe["notes"])

        return translated_recipe

    def _build_translation_prompt(self, text: str) -> str:
        """Build the translation prompt for a given text.

        Args:
            text: Text to include in the prompt

        Returns:
            Complete prompt string for translation
        """
        translation_rules = self.TRANSLATION_RULES_BASE.format(
            target_language=self.target_language
        )

        return f"""
You are a professional recipe translator and unit converter. Translate the following text to {self.target_language} AND convert imperial units to metric.

{translation_rules}

{self.UNIT_CONVERSION_RULES}

{self.CONVERSION_EXAMPLES}

Text to translate and convert: {text}
"""

    async def _translate_text(self, text: str) -> str:
        """Translate a single text string.

        Args:
            text: Text to translate

        Returns:
            Translated text
        """
        if not text or not text.strip():
            return text

        prompt = self._build_translation_prompt(text)
        return await self._request_translation(prompt, self._require_text)

    async def _translate_instructions(
        self, instructions: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Translate recipe instructions.

        Args:
            instructions: List of instruction dictionaries

        Returns:
            List of translated instruction dictionaries
        """
        if not instructions:
            return instructions

        translated_instructions = []

        for instruction in instructions:
            translated_instruction = instruction.copy()

            if instruction.get("text"):
                translated_instruction["text"] = await self._translate_text(
                    instruction["text"]
                )

            translated_instructions.append(translated_instruction)

        return translated_instructions

    async def _translate_ingredients(
        self, ingredients: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Translate recipe ingredients and convert units.

        This method performs two operations:
        1. Converts structured unit fields (quantity, unit) from imperial to metric
        2. Translates text fields (note, originalText) to the target language

        The unit conversion uses deterministic conversion factors that match
        the LLM prompts, ensuring consistency between structured and text data.

        Args:
            ingredients: List of ingredient dictionaries

        Returns:
            List of translated ingredient dictionaries with converted units
        """
        if not ingredients:
            return ingredients

        converted_ingredients = convert_ingredients(ingredients)

        ingredient_texts = []
        for ingredient in converted_ingredients:
            if ingredient.get("note"):
                ingredient_texts.append(ingredient["note"])
            if ingredient.get("originalText"):
                ingredient_texts.append(ingredient["originalText"])

        if not ingredient_texts:
            return converted_ingredients

        translated_texts = await self._translate_ingredient_batch(ingredient_texts)

        translated_ingredients = []
        text_index = 0

        for ingredient in converted_ingredients:
            translated_ingredient = ingredient.copy()

            if ingredient.get("note"):
                translated_ingredient["note"] = translated_texts[text_index]
                text_index += 1

            if ingredient.get("originalText"):
                translated_ingredient["originalText"] = translated_texts[text_index]
                text_index += 1

            translated_ingredients.append(translated_ingredient)

        return translated_ingredients

    async def _translate_ingredient_batch(self, texts: list[str]) -> list[str]:
        """Translate a batch of ingredient texts.

        Args:
            texts: List of texts to translate

        Returns:
            List of translated texts, in the order of the given ones
        """
        pending = [i for i, text in enumerate(texts) if text.strip()]
        if not pending:
            return texts
        if len(pending) == 1:
            # Models tend to leave out the number of a list with one line.
            translated_texts = [await self._translate_text(texts[pending[0]])]
        else:
            translated_texts = await self._translate_numbered_list(
                [" ".join(texts[i].splitlines()) for i in pending]
            )

        result = list(texts)
        for i, translated_text in zip(pending, translated_texts, strict=True):
            result[i] = translated_text
        return result

    async def _translate_numbered_list(self, texts: list[str]) -> list[str]:
        """Translate single-line texts in one request.

        Args:
            texts: Texts to translate, none of them blank

        Returns:
            One translated text for each given text, in the same order
        """
        numbered_texts = "\n".join(f"{i + 1}. {text}" for i, text in enumerate(texts))

        ingredient_translation_rules = f"""
TRANSLATION RULES:
1. ONLY translate ingredient names and descriptions
2. Preserve any formatting, punctuation, and special characters
3. If an ingredient is already in {self.target_language}, keep the translation unchanged
4. Return translations in the EXACT same numbered format, one per line
5. Do not add explanations or additional text
"""

        ingredient_examples = """
VOLUME CONVERSION EXAMPLES (1 cup = 240 ml for ALL ingredients):
- "1. 1 cup all-purpose flour" becomes "1. 240 ml all-purpose flour"
- "2. 1 cup sugar" becomes "2. 240 ml sugar"
- "3. 2 cups all-purpose flour" becomes "3. 480 ml all-purpose flour"
- "4. 1 tablespoon olive oil" becomes "4. 15 ml olive oil"

MASS CONVERSION EXAMPLES:
- "5. 1 pound ground beef" becomes "5. 455 g ground beef"
- "6. 8 ounces cream cheese" becomes "6. 225 g cream cheese"
"""

        prompt = f"""
You are a professional recipe translator and unit converter. Translate the following ingredient texts to {self.target_language} AND convert imperial units to metric.

{ingredient_translation_rules}

{self.UNIT_CONVERSION_RULES}

{ingredient_examples}

Ingredients to translate and convert:
{numbered_texts}

Return the translations with unit conversions in the same numbered format:
"""

        return await self._request_translation(
            prompt, lambda reply: self._parse_numbered_list(reply, len(texts))
        )

    @staticmethod
    def _require_text(reply: str) -> str:
        """Return the reply, or raise IncompleteReplyError if it is empty."""
        if not reply:
            raise IncompleteReplyError("The LLM's reply is empty")
        return reply

    @staticmethod
    def _parse_numbered_list(reply: str, expected: int) -> list[str]:
        """Return the texts of a list numbered from 1 to `expected`.

        Raises:
            IncompleteReplyError: If a line is missing, added, empty or out of order.
                Texts are matched to ingredients by position, so guessing here would
                give an ingredient the text of another one.
        """
        lines = [line for line in reply.splitlines() if line.strip()]
        matches = [re.fullmatch(r"\s*(\d+)[.)]\s+(.*\S)\s*", line) for line in lines]
        texts = [
            match[2]
            for number, match in enumerate(matches, 1)
            if match and int(match[1]) == number
        ]
        if not len(texts) == len(lines) == expected:
            raise IncompleteReplyError(
                f"The LLM's reply does not match the {expected} ingredient texts sent: "
                f"{len(lines)} lines, {len(texts)} of them numbered as expected"
            )
        return texts

    async def _request_translation(
        self, prompt: str, parse: Callable[[str], T], model: str | None = None
    ) -> T:
        """Ask for a translation until `parse` accepts the reply.

        Args:
            prompt: The prompt to send to OpenAI
            parse: Turns the reply into the result, or raises IncompleteReplyError
            model: Optional model override (for testing different models)

        Returns:
            The parsed reply

        Raises:
            IncompleteReplyError: If no attempt gives a complete reply
        """
        for attempt in range(1, self.max_retries + 1):
            reply = await self._call_openai(prompt, model)
            try:
                return parse(reply)
            except IncompleteReplyError as e:
                self.logger.warning(f"{e} (attempt {attempt}/{self.max_retries})")
                if attempt == self.max_retries:
                    raise

        raise IncompleteReplyError("No translation requested: MAX_RETRIES is below 1")

    async def _translate_notes(
        self, notes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Translate recipe notes.

        Args:
            notes: List of note dictionaries

        Returns:
            List of translated note dictionaries
        """
        if not notes:
            return notes

        translated_notes = []

        for note in notes:
            translated_note = note.copy()

            if note.get("title"):
                translated_note["title"] = await self._translate_text(note["title"])

            if note.get("text"):
                translated_note["text"] = await self._translate_text(note["text"])

            translated_notes.append(translated_note)

        return translated_notes

    async def _call_openai(self, prompt: str, model: str | None = None) -> str:
        """Make a call to OpenAI API with retry logic.

        Args:
            prompt: The prompt to send to OpenAI
            model: Optional model override (for testing different models)

        Returns:
            The response text from OpenAI

        Raises:
            IncompleteReplyError: If the reply was cut off
            Exception: If all retries fail
        """
        model_to_use = model or self.model

        for attempt in range(self.max_retries):
            try:
                response = await self.client.chat.completions.create(
                    model=model_to_use,
                    messages=[
                        {
                            "role": "system",
                            "content": self.SYSTEM_MESSAGE,
                        },
                        {"role": "user", "content": prompt},
                    ],
                )
                choice = response.choices[0]
                break

            except Exception as e:
                self.logger.warning(
                    f"OpenAI API error (attempt {attempt + 1}/{self.max_retries}): {e}"
                )

                if attempt < self.max_retries - 1:
                    await asyncio.sleep(
                        self.retry_delay * (2**attempt)
                    )  # Exponential backoff
                else:
                    raise Exception(
                        f"Failed to translate after {self.max_retries} attempts: {e}"
                    ) from e
        else:
            return ""

        if choice.finish_reason in ("length", "content_filter"):
            # The same request would most likely be cut off again.
            raise IncompleteReplyError(
                f"The LLM's reply was cut off ({choice.finish_reason})"
            )

        return (choice.message.content or "").strip()

    async def translate_text_with_model(
        self, text: str, model: str | None = None
    ) -> str:
        """Translate text with optional model override for testing.

        This method is designed for use by model comparison tools to test
        different models while using the exact same prompt construction logic.

        Args:
            text: Text to translate
            model: Optional model override (for testing different models)

        Returns:
            Translated text
        """
        if not text or not text.strip():
            return text

        prompt = self._build_translation_prompt(text)
        return await self._request_translation(prompt, self._require_text, model)
