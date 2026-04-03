import json
import logging
import re
from pathlib import Path

from openai import OpenAI

logger = logging.getLogger(__name__)
PROMPTS_DIR = Path(__file__).parent / "prompts"


class ClaudeClient:
    def __init__(self, api_key: str, model: str,
                 base_url: str = "https://api.moonshot.cn/v1"):
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def generate_briefing(
        self,
        title: str,
        time_str: str,
        attendees: list,
        description: str,
        docs: list,
        tasks: list,
    ) -> str:
        template = (PROMPTS_DIR / "briefing.txt").read_text()

        docs_text = "\n".join(
            f"- [{d.get('title', '文档')}]({d.get('url', d.get('doc_url', ''))})"
            for d in docs[:3]
        ) or "暂无"

        tasks_text = "\n".join(
            f"- {t.get('summary', t.get('title', ''))}"
            for t in tasks[:5]
        ) or "暂无"

        prompt = template.format(
            title=title,
            time=time_str,
            attendees="、".join(attendees) if attendees else "（未知）",
            description=description or "（无描述）",
            docs=docs_text,
            tasks=tasks_text,
        )

        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content.strip()

    def extract_meeting_data(
        self,
        title: str,
        attendees_with_ids: list,
        ai_summary: str,
        raw_content: str,
        verbatim: str = "",
    ) -> dict:
        template = (PROMPTS_DIR / "extract_minutes.txt").read_text()

        attendees_text = "\n".join(
            f"- {a.get('name', a['open_id'])}: {a['open_id']}"
            for a in attendees_with_ids
        ) or "（未知）"

        prompt = template.format(
            title=title,
            attendees=attendees_text,
            ai_summary=ai_summary or "（无 AI 总结）",
            raw_content=raw_content or "（无原始纪要，请根据会议标题和参会人生成基础模板）",
            verbatim=verbatim or "（无逐字稿）",
        )

        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=4000,
            messages=[{"role": "user", "content": prompt}],
        )

        text = response.choices[0].message.content.strip()
        return self._parse_json(text)

    def _parse_json(self, text: str) -> dict:
        match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
        if match:
            text = match.group(1)

        # Try strict JSON first, then lenient (fix unescaped control chars)
        data = None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # LLM may output real newlines/tabs inside JSON string values,
            # which violates JSON spec. Fix by escaping control chars inside
            # string literals only.
            try:
                fixed = self._fix_json_control_chars(text)
                data = json.loads(fixed)
                logger.info("Parsed LLM JSON after fixing control characters")
            except json.JSONDecodeError as e2:
                logger.error(f"Failed to parse LLM JSON output: {e2}\n{text[:500]}")
                return {
                    "summary": "（解析失败，请查看原始纪要）",
                    "decisions": [],
                    "action_items": [],
                    "doc_markdown": f"## 会议纪要\n\n{text[:2000]}",
                }

        # Fix double-escaped newlines in string values (LLM sometimes returns
        # literal "\\n" instead of real newline characters in JSON strings)
        for key in ("doc_markdown", "summary"):
            if key in data and isinstance(data[key], str):
                data[key] = data[key].replace("\\n", "\n")
        return data

    @staticmethod
    def _fix_json_control_chars(text: str) -> str:
        """Escape unescaped control characters (newlines, tabs) inside JSON string values."""
        result = []
        in_string = False
        escaped = False
        for ch in text:
            if escaped:
                result.append(ch)
                escaped = False
                continue
            if ch == '\\' and in_string:
                result.append(ch)
                escaped = True
                continue
            if ch == '"':
                in_string = not in_string
                result.append(ch)
                continue
            if in_string:
                if ch == '\n':
                    result.append('\\n')
                elif ch == '\r':
                    result.append('\\r')
                elif ch == '\t':
                    result.append('\\t')
                else:
                    result.append(ch)
            else:
                result.append(ch)
        return ''.join(result)
