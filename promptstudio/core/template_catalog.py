"""YAML template catalog loader and safe single-pass renderer."""

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field

from promptstudio.core.config import PROJECT_ROOT
from promptstudio.core.templates import render_single_pass


class PromptTemplateItem(BaseModel):
    id: str
    title: str
    category: str
    description: str
    framework: str
    variables: List[str] = Field(default_factory=list)
    example_variables: Dict[str, str] = Field(default_factory=dict)
    system_prompt: str = ""
    user_prompt: str


class TemplateCatalog:
    def __init__(self, yaml_path: Optional[Path] = None) -> None:
        self._path = yaml_path or (PROJECT_ROOT / "data" / "templates.yaml")
        self._templates = self._load()

    def _load(self) -> Dict[str, PromptTemplateItem]:
        raw = yaml.safe_load(self._path.read_text(encoding="utf-8")) or {}
        items = raw.get("templates", [])
        return {item["id"]: PromptTemplateItem(**item) for item in items}

    def list_templates(self) -> List[Dict[str, Any]]:
        return [t.model_dump() for t in self._templates.values()]

    def get_template(self, template_id: str) -> PromptTemplateItem:
        if template_id not in self._templates:
            raise ValueError(f"Template '{template_id}' not found.")
        return self._templates[template_id]

    def render(
        self,
        template_id: str,
        variables: Optional[Dict[str, str]] = None,
        *,
        escape_delimiters: bool = True,
    ) -> Dict[str, Any]:
        tpl = self.get_template(template_id)
        merged: Dict[str, str] = {}
        provided = variables or {}
        for var in tpl.variables:
            if var in provided and provided[var] != "":
                merged[var] = str(provided[var])
            elif var in tpl.example_variables:
                merged[var] = str(tpl.example_variables[var])
            else:
                merged[var] = f"[{var}]"

        rendered_system = render_single_pass(
            tpl.system_prompt,
            merged,
            escape_delimiters=escape_delimiters,
        )
        rendered_user = render_single_pass(
            tpl.user_prompt,
            merged,
            escape_delimiters=escape_delimiters,
        )
        return {
            "template_id": tpl.id,
            "title": tpl.title,
            "variables_used": merged,
            "escape_delimiters": escape_delimiters,
            "rendered_system_prompt": rendered_system,
            "rendered_user_prompt": rendered_user,
        }
