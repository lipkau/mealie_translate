"""Tests for main module."""

from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
import respx
from httpx import Response

from mealie_translate.config import Settings
from mealie_translate.main import async_main, main


@patch("mealie_translate.main.get_settings")
@patch("mealie_translate.main.RecipeProcessor")
@patch("mealie_translate.main.argparse.ArgumentParser.parse_args")
def test_main_help_exit(mock_parse_args, mock_processor_class, mock_get_settings):
    """Test main function with help argument exits cleanly."""
    mock_parse_args.side_effect = SystemExit(0)

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 0


@patch("mealie_translate.main.get_settings")
@patch("mealie_translate.main.RecipeProcessor")
@patch("mealie_translate.main.argparse.ArgumentParser.parse_args")
async def test_async_main_missing_config(
    mock_parse_args, mock_processor_class, mock_get_settings
):
    """Test async_main function with missing configuration."""
    mock_args = Mock()
    mock_args.recipe = None
    mock_args.config = None
    mock_args.skip_organise = False
    mock_args.dry_run = False
    mock_parse_args.return_value = mock_args

    mock_settings = Mock()
    mock_settings.mealie_base_url = None
    mock_get_settings.return_value = mock_settings

    result = await async_main()
    assert result == 1


@patch("mealie_translate.main.RecipeOrganizer")
@patch("mealie_translate.main.get_settings")
@patch("mealie_translate.main.RecipeProcessor")
@patch("mealie_translate.main.argparse.ArgumentParser.parse_args")
async def test_async_main_single_recipe(
    mock_parse_args, mock_processor_class, mock_get_settings, mock_organizer_class
):
    """Test async_main function with single recipe processing."""
    mock_args = Mock()
    mock_args.recipe = "test-recipe"
    mock_args.config = None
    mock_args.skip_organise = True
    mock_args.dry_run = False
    mock_parse_args.return_value = mock_args

    mock_settings = Mock()
    mock_settings.mealie_base_url = "https://test.com"
    mock_settings.openai_api_key = "test-key"
    mock_settings.mealie_api_token = "test-token"
    mock_get_settings.return_value = mock_settings

    mock_processor = MagicMock()
    mock_processor.__aenter__ = AsyncMock(return_value=mock_processor)
    mock_processor.__aexit__ = AsyncMock(return_value=None)
    mock_processor.process_single_recipe = AsyncMock(return_value=True)
    mock_processor_class.return_value = mock_processor

    result = await async_main()
    assert result == 0
    mock_get_settings.assert_called_once_with(None)
    mock_processor.process_single_recipe.assert_called_once_with("test-recipe")


@patch("mealie_translate.main.RecipeOrganizer")
@patch("mealie_translate.main.get_settings")
@patch("mealie_translate.main.RecipeProcessor")
@patch("mealie_translate.main.argparse.ArgumentParser.parse_args")
async def test_async_main_all_recipes(
    mock_parse_args, mock_processor_class, mock_get_settings, mock_organizer_class
):
    """Test async_main function with all recipes processing."""
    mock_args = Mock()
    mock_args.recipe = None
    mock_args.config = None
    mock_args.skip_organise = True
    mock_args.dry_run = False
    mock_parse_args.return_value = mock_args

    mock_settings = Mock()
    mock_settings.mealie_base_url = "https://test.com"
    mock_settings.openai_api_key = "test-key"
    mock_settings.mealie_api_token = "test-token"
    mock_get_settings.return_value = mock_settings

    mock_processor = MagicMock()
    mock_processor.__aenter__ = AsyncMock(return_value=mock_processor)
    mock_processor.__aexit__ = AsyncMock(return_value=None)
    mock_processor.process_all_recipes = AsyncMock(
        return_value={"processed": 5, "failed": 0}
    )
    mock_processor_class.return_value = mock_processor

    result = await async_main()
    assert result == 0
    mock_processor.process_all_recipes.assert_called_once()


@patch("mealie_translate.main.RecipeOrganizer")
@patch("mealie_translate.main.get_settings")
@patch("mealie_translate.main.RecipeProcessor")
@patch("mealie_translate.main.argparse.ArgumentParser.parse_args")
async def test_async_main_uses_custom_config_file(
    mock_parse_args, mock_processor_class, mock_get_settings, mock_organizer_class
):
    """Test async_main forwards the custom env file path to settings loader."""
    mock_args = Mock()
    mock_args.recipe = None
    mock_args.config = "/tmp/custom.env"
    mock_args.skip_organise = True
    mock_args.dry_run = False
    mock_parse_args.return_value = mock_args

    mock_settings = Mock()
    mock_settings.mealie_base_url = "https://test.com"
    mock_settings.openai_api_key = "test-key"
    mock_settings.mealie_api_token = "test-token"
    mock_get_settings.return_value = mock_settings

    mock_processor = MagicMock()
    mock_processor.__aenter__ = AsyncMock(return_value=mock_processor)
    mock_processor.__aexit__ = AsyncMock(return_value=None)
    mock_processor.process_all_recipes = AsyncMock(
        return_value={"processed": 0, "failed": 0}
    )
    mock_processor_class.return_value = mock_processor

    result = await async_main()

    assert result == 0
    mock_get_settings.assert_called_once_with("/tmp/custom.env")


@patch("mealie_translate.main.get_settings")
@patch("sys.argv", ["main.py"])
async def test_async_main_exception_handling(mock_get_settings):
    """Test async_main function handles exceptions properly."""
    mock_get_settings.side_effect = Exception("Test exception")

    result = await async_main()
    assert result == 1


@pytest.mark.parametrize("recipe_args", [[], ["--recipe", "kuchen"]])
@pytest.mark.parametrize(
    ("dry_run_setting", "dry_run_args"), [(True, []), (False, ["--dry-run"])]
)
@respx.mock
async def test_dry_run_only_reads_from_mealie(
    dry_run_setting, dry_run_args, recipe_args
):
    """A dry run changes nothing in Mealie, whether the setting or the flag asks for it."""
    url = "https://test.mealie.com/api"
    recipe = {
        "slug": "kuchen",
        "name": "Kuchen",
        "extras": {},
        "tags": [],
        "recipeCategory": [],
        "recipeIngredient": [
            {"quantity": 1.0, "unit": {"id": "cup-id", "name": "cup"}, "note": "Mehl"}
        ],
    }
    respx.get(f"{url}/recipes").mock(
        return_value=Response(200, json={"items": [recipe]})
    )
    respx.get(f"{url}/recipes/kuchen").mock(return_value=Response(200, json=recipe))
    respx.get(f"{url}/organizers/tags").mock(
        return_value=Response(200, json={"items": []})
    )
    respx.route().mock(return_value=Response(200, json={"name": "written"}))
    settings = Settings(
        mealie_base_url="https://test.mealie.com",
        mealie_api_token="test-token",
        openai_api_key="test-key",
        dry_run=dry_run_setting,
    )

    with (
        patch("sys.argv", ["main.py", *recipe_args, *dry_run_args]),
        patch("mealie_translate.main.get_settings", return_value=settings),
        patch(
            "mealie_translate.translator.RecipeTranslator._call_openai",
            AsyncMock(return_value="dessert"),
        ) as call_openai,
    ):
        assert await async_main() == 0

    assert call_openai.called
    assert {call.request.method for call in respx.calls} == {"GET"}
