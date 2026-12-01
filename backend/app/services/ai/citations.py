"""Citation marker normalisation.

The prompts ask for "[1]" / "[1, 3]" markers, but some models write them in
other forms — notably gpt-oss (the configured Groq model), trained on
OpenAI's "harmony" format, which writes "【1】", "【1†L3-L8】" or
"【1, 3】". Every parser in the app (invalid-citation stripping, the compare
coverage check, claim verification, benchmark scoring) and the UI expect the
bracket form, so model output is normalised once, right after generation.
Numbering is unchanged: "【4】" becomes "[4]".
"""

from __future__ import annotations

import re

# 【1】, 【1, 3】, 【1†L3-L8】, 【 2 】, full-width comma
_LENTICULAR = re.compile(r"【\s*(\d{1,3}(?:\s*[,，]\s*\d{1,3})*)\s*(?:†[^】]*)?】")


def normalize_citation_markers(text: str) -> str:
    if not text or "【" not in text:
        return text
    return _LENTICULAR.sub(lambda m: "[" + ", ".join(re.split(r"\s*[,，]\s*", m.group(1))) + "]", text)
