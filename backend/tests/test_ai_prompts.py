from paper_audit.ai_prompts import apply_prompt_placeholders, system_prompt_for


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
