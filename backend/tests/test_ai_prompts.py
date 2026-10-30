from app.ai_prompts import (
    apply_prompt_placeholders,
    default_screening_prompt,
    system_prompt_for,
)


def test_custom_prompt_with_json_braces_does_not_use_str_format():
    json_bit = '{"claims": [{"column": "Problem"}]}'
    overrides = {"extraction": f"Rules here.\n{json_bit}"}
    text = system_prompt_for(overrides, "extraction")
    assert text == overrides["extraction"]
    assert "Problem" in text


def test_column_placeholder_replacement_only():
    overrides = {"column_refresh": 'Focus on "{column}" only.\n{"nested": true}'}
    text = system_prompt_for(overrides, "column_refresh", column="Method")
    assert "Method" in text
    assert "{column}" not in text
    assert '{"nested": true}' in text


def test_default_screening_prompt_uses_version_two_relevance_rubric():
    prompt = default_screening_prompt()
    assert "useful this paper is for designing, justifying, or interpreting" in prompt
    assert "Do NOT require the paper to answer the RQ" in prompt
    assert "3 = Core" in prompt
    assert "2 = Supporting" in prompt
    assert '"relevance_basis": "task"' in prompt


def test_custom_screening_prompt_still_gets_required_relevance_rubric():
    prompt = system_prompt_for({"screening": "Custom venue instructions."}, "screening")
    assert prompt.startswith("Custom venue instructions.")
    assert "Mandatory relevance rubric" in prompt
    assert "3 = Core" in prompt
